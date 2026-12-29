"""Finds breaks in the music that passes an adapter, and names their cause.

`StreamWatch` looks at every Bluetooth packet (in esp_bridge.py for an ESP32, in usb_watch.py for the others) and must
stay light: one of them carries the music. A2DP music numbers its packets and tells its own time, so lost packets and
packets that come late are seen without decoding anything. A pause, a seek or another song is not a break.

`BreakJudge` collects what was found over the last minutes and decides whether the panel warns.
"""

from __future__ import annotations

import threading
import time
from collections import deque

PAUSE = 3.0  # s without music: whatever comes next is a new start
SETTLE = 2.0  # s after a start in which nothing counts: both sides still fill their buffers
STALL = 0.1  # s behind before it is looked at; what may be heard is decided by BreakJudge
CATCH_UP = 3.0  # s in which music that was only held up arrives in a burst; otherwise it was a pause
DRIFT = 0.0005  # the clock of a phone and ours may differ by this much
SAME = 1.0  # s: breaks closer together are heard as one
MANY = 250  # packets (~4 s): a larger jump in the numbers is a new start
TRUSTED = 50  # packets whose time fits before a jump in the time means lost sound
FULL = 1.5  # s after the queue of the adapter was full in which a break is blamed on it
KEEP = 50  # breaks told at once, at most

RATES = (16000, 32000, 44100, 48000)
AVDTP_NEW_START = (6, 7, 8, 9, 10)  # open, start, close, suspend, abort
READ_BUFFER_SIZE = b'\x05\x10'


def sbc_samples(data, at: int, end: int) -> tuple[int, int] | None:
    """(samples, samples per second) of one packet with SBC; `at` = after the RTP header."""
    if at + 3 > end:
        return None
    if data[at + 1] != 0x9C:  # one more byte in front with copy protection
        at += 1
        if at + 3 > end or data[at + 1] != 0x9C:
            return None
    form = data[at + 2]
    blocks = 4 * ((form >> 4 & 3) + 1)
    return (data[at] & 0x0F) * blocks * (8 if form & 1 else 4), RATES[form >> 6]


class Stream:
    """The music of one connection in one direction."""

    def __init__(self):
        self.last = None  # time of the last packet

    def _start(self, now: float) -> None:
        self.started, self.position, self.base = now, 0.0, now
        self.fits = 0
        self.peak, self.peak_at = 0.0, now

    def packet(self, now: float, number: int, stamp: int, sound) -> tuple[str, float] | None:
        """Returns a break: ('missing' | 'skipped' | 'stalled', seconds)."""
        found = None
        if self.last is None or now - self.last > PAUSE:
            self._start(now)
        else:
            found = self._next(now, number, stamp)
        self.last, self.number, self.stamp, self.sound = now, number, stamp, sound
        return found if found and now - self.started > SETTLE else None

    def _next(self, now, number, stamp):
        missing = (number - self.number - 1) & 0xFFFF
        if missing > MANY:
            self._start(now)
            return None
        if not self.sound or not self.sound[0]:  # not SBC: only the numbers can be trusted
            return ('missing', 0.0) if missing else None
        samples, rate = self.sound
        expected = samples * (1 + missing)
        skipped = ((stamp - self.stamp) & 0xFFFFFFFF) - expected
        self.position += expected / rate
        found = None
        if missing:
            found = ('missing', missing * samples / rate)
        elif not skipped:
            self.fits += 1
        elif self.fits >= TRUSTED:
            if not 0 < skipped < rate:
                self._start(now)
                return None
            self.position += skipped / rate
            found = ('skipped', skipped / rate)
        else:
            self.fits = 0  # this sender counts the time in another way
        return self._late(now) or found

    def _late(self, now):
        """The music came late, and then all of it."""
        offset = now - self.position
        self.base = min(offset, self.base + DRIFT * (now - self.last))
        late = offset - self.base
        if late > STALL and late > self.peak:
            self.peak, self.peak_at = late, now
        elif self.peak and late < self.peak / 2:
            stalled, self.peak = self.peak, 0.0
            return 'stalled', stalled
        elif self.peak and now - self.peak_at > CATCH_UP:
            self.base, self.peak = offset, 0.0
        return None


class StreamWatch:
    """Both directions of one adapter: 'from' = music of a phone, 'to' = music for a speaker."""

    def __init__(self, buffers: int = 0):
        self.lock = threading.Lock()  # each direction has its own thread in esp_bridge.py
        self.streams: dict[tuple, Stream] = {}
        self.buffers = buffers  # packets the adapter takes at once
        self.waiting: dict[int, int] = {}  # connection -> packets the adapter has not sent yet
        self.full_at = None
        self.held_at = None
        self.last_break: dict[str, float] = {}
        self._clear()

    def _clear(self) -> None:
        self.found = {'from': self._nothing(), 'to': self._nothing()}

    @staticmethod
    def _nothing() -> dict:
        return {'seconds': 0.0, 'streams': set(), 'late': 0.0, 'breaks': []}

    def take(self) -> dict:
        """What was found since the last call, per direction with music."""
        with self.lock:
            found = self.found
            self._clear()
        return {
            name: {
                'seconds': round(d['seconds'], 1),
                'streams': len(d['streams']),
                'late': round(d['late'] * 1000),  # ms, the most
                'breaks': d['breaks'],
            }
            for name, d in found.items()
            if d['streams']
        }

    def held(self, now: float | None = None) -> None:
        """Wi-Fi did not take the music at once: what comes late now is not the fault of this computer."""
        self.held_at = time.monotonic() if now is None else now

    def direction(self, name: str):
        def seen(data, at: int, size: int, now: float | None = None) -> None:
            kind = data[at]
            if kind == 4:
                if name == 'from':
                    self._event(data, at, size)
            elif kind == 2 and size >= 9:
                now = time.monotonic() if now is None else now
                with self.lock:
                    self._acl(name, data, at, at + size, now)

        return seen

    def _event(self, data, at, size) -> None:
        code = data[at + 1]
        with self.lock:
            if code == 0x13 and size >= 4 + 4 * data[at + 3]:  # packets that were sent
                for i in range(at + 4, at + 4 + 4 * data[at + 3], 4):
                    handle = data[i] | (data[i + 1] & 0x0F) << 8
                    left = self.waiting.get(handle, 0) - (data[i + 2] | data[i + 3] << 8)
                    self.waiting[handle] = max(0, left)
            elif code == 0x05 and size >= 6:  # disconnected
                self._forget(data[at + 4] | (data[at + 5] & 0x0F) << 8)
            elif code == 0x0E and size >= 12 and data[at + 4 : at + 6] == READ_BUFFER_SIZE and not data[at + 6]:
                self.buffers = data[at + 10] | data[at + 11] << 8

    def _forget(self, handle: int) -> None:
        self.waiting.pop(handle, None)
        for key in [k for k in self.streams if k[1] == handle]:
            del self.streams[key]

    def _acl(self, name, data, at, end, now) -> None:
        handle = data[at + 1] | (data[at + 2] & 0x0F) << 8
        if name == 'to':
            self.waiting[handle] = self.waiting.get(handle, 0) + 1
            if self.buffers and sum(self.waiting.values()) >= self.buffers:
                self.full_at = now
        channel = data[at + 7] | data[at + 8] << 8
        if data[at + 2] >> 4 & 3 == 1 or channel < 0x40:  # the rest of a longer packet; a channel of the system
            return
        size = end - at
        if 11 <= size < 13 and data[at + 10] in AVDTP_NEW_START:
            # Something else may look like this; then we only watch from a new start.
            for key in [k for k in self.streams if k[1] == handle]:
                del self.streams[key]
        elif size >= 25 and data[at + 9] & 0xF0 == 0x80 and 96 <= data[at + 10] & 0x7F:
            self._music(name, (name, handle, channel), data, at + 9, end, now)

    def _music(self, name, key, data, at, end, now) -> None:
        stream = self.streams.get(key)
        if not stream:
            stream = self.streams[key] = Stream()
        found, before = self.found[name], stream.last
        number, stamp = data[at + 2] << 8 | data[at + 3], int.from_bytes(data[at + 4 : at + 8], 'big')
        sound = sbc_samples(data, at + 12 + 4 * (data[at] & 0x0F), end)
        result = stream.packet(now, number, stamp, sound)
        found['streams'].add(key)
        if before is not None and now - before < PAUSE:
            found['seconds'] += now - before
        found['late'] = max(found['late'], stream.peak)
        if result and len(found['breaks']) < KEEP:
            kind, length = result
            full = name == 'to' and self.full_at is not None and now - self.full_at < FULL
            held = name == 'to' and self.held_at is not None and now - self.held_at < FULL
            again = now - self.last_break.get(name, -SAME) < SAME and found['breaks']
            self.last_break[name] = now
            if again:
                last = found['breaks'][-1]
                last['ms'], last['full'] = max(last['ms'], round(length * 1000)), last['full'] or full
                if held:
                    last['held'] = True
            else:
                found['breaks'].append(
                    {'kind': kind, 'ms': round(length * 1000), 'full': full, **({'held': True} if held else {})}
                )


# ---------------------------------------------------------------------- what the panel is told

WARN = 3  # breaks in a minute
MINUTE = 60
QUIET = 120  # s without a break until the warning goes away
CAUSES = ('wires', 'busy', 'wifi', 'bluetooth', 'computer')  # when equally many: the first one
TINY = 10  # ms: PulseAudio skips 2-4 ms now and then to stay in time, which nobody hears
SPEAKER_BUFFER = 200  # ms of music a speaker has ready, roughly
COUNTERS = ('dropped', 'lost_events', 'late', 'slow', 'wifi_stalls', 'radio_lost')


def merge(found: dict, more: dict) -> None:
    """Adds one StreamWatch.take() to another."""
    for name, new in more.items():
        old = found.setdefault(name, {'seconds': 0.0, 'streams': 0, 'late': 0, 'breaks': []})
        old['seconds'] += new['seconds']
        old['streams'], old['late'] = max(old['streams'], new['streams']), max(old['late'], new['late'])
        old['breaks'] = (old['breaks'] + new['breaks'])[:KEEP]


def growth(before: dict, now: dict) -> dict:
    """What the counters of a board grew by. After its restart they begin again."""
    if now.get('uptime', 0) < before.get('uptime', 0):
        before = {}
    return {name: max(0, now.get(name, 0) - before.get(name, 0)) for name in COUNTERS if name in now}


def heard(found: dict, phone_buffer: int) -> list[dict]:
    """Breaks that the sound kept ready does not cover."""
    enough = {'from': phone_buffer, 'to': SPEAKER_BUFFER}
    return [
        {**b, 'direction': name}
        for name, d in found.items()
        for b in d['breaks']
        if (b['ms'] >= enough[name] if b['kind'] == 'stalled' else b['kind'] == 'missing' or b['ms'] >= TINY)
    ]


def judge(
    found: dict, phone_buffer: int, board: dict | None = None, buffer_ms: int = 0, weak_phone: bool = False
) -> list[str]:
    """The cause of every break. `board`: growth of the counters of an ESP32, {} = it did not answer, None = no ESP32."""
    causes = []
    late = (board or {}).get('late', 0)
    breaks = heard(found, phone_buffer)
    if board is not None:  # the board has a buffer of its own; what it does not cover is in its counters
        breaks = [b for b in breaks if b['direction'] == 'from' or b['kind'] != 'stalled']
    for b in breaks:
        if b['direction'] == 'to':
            causes.append('wifi' if b.get('held') else 'bluetooth' if b['full'] else 'computer')
        elif board is None:
            causes.append('bluetooth')
        elif board.get('radio_lost'):
            causes.append('wires')
        elif board.get('dropped') or board.get('wifi_stalls') or not board:
            causes.append('wifi')
        elif b['kind'] == 'stalled' and 'wifi_stalls' not in board:
            causes.append('wifi')  # firmware before 0.5.6 cannot tell; it is the more frequent one
        else:
            causes.append('bluetooth')
    if board and 'to' in found:
        told = sum(b['direction'] == 'to' for b in breaks)
        if (slow := board.get('slow', 0)) > told:
            causes += ['bluetooth'] * (slow - told)
        elif late and not told:  # it counts packets, so many of them are one break
            if any(b.get('held') for b in found['to']['breaks']):
                causes.append('wifi')
            elif any(b['full'] for b in found['to']['breaks']):
                causes.append('bluetooth')
            else:
                causes.append('computer' if found['to']['late'] > max(buffer_ms, 100) else 'wifi')
    if sum(d['streams'] for d in found.values()) > 1:
        # A phone with a weak signal also breaks alone: moving the other device away would not help.
        near = ('wifi',) if weak_phone else ('wifi', 'bluetooth')
        causes = ['busy' if c in near else c for c in causes]
    return causes


class BreakJudge:
    """The breaks of one adapter in the last minutes."""

    def __init__(self):
        self.breaks: deque[tuple[float, str]] = deque(maxlen=500)
        self.warning = None

    def add(self, causes: list[str], now: float) -> str | None:
        """Returns the cause to warn about, or None."""
        self.breaks.extend((now, c) for c in causes)
        while self.breaks and now - self.breaks[0][0] > QUIET:
            self.breaks.popleft()
        recent = [c for at, c in self.breaks if now - at < MINUTE]
        if len(recent) >= WARN:
            self.warning = max(CAUSES, key=recent.count)
        elif not self.breaks:
            self.warning = None
        return self.warning
