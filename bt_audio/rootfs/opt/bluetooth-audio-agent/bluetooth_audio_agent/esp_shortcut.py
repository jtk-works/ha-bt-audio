"""A phone and its speaker on the same ESP32: the board sends the music from one to the other by itself.

On the way through this computer the music crosses Wi-Fi twice, and a board with one radio has no air time for that. The
connections, the volume and all commands stay here. PulseAudio is not told: it goes on playing (silence) to the speaker,
and this module takes that music out and answers in the place of the adapter. So the long way works again at once
whenever the short one ends.

Used by esp_bridge.py; the side of the board is firmware/main/relay_core.c. The orders travel between the packets for the
adapter, so what comes before and after them is certain.
"""

from __future__ import annotations

import struct
import threading
import time
from dataclasses import dataclass

COMMAND = 0xFFFD
MAGIC = b'BTRL'
LEARN = 20  # packets for the speaker that show what it takes
FRESH = 1.0  # s: both play now
SILENT = 8.0  # s after the order without a word from the board. Later it is silent as long as the phone pauses
AGAIN = 5.0  # s until the next try
REFUSED = 60.0  # s: the board gave up, so it would again


@dataclass
class Music:
    """An SBC stream of one connection, as its packets show it."""

    channel: int
    form: int  # second byte of a frame: sample rate, blocks, stereo mode, subbands
    bitpool: int = 0  # the highest one so far
    size: int = 0  # the longest packet so far, without the header of L2CAP
    count: int = 0
    seen: float = 0
    rest: tuple = ()  # number, time, source, type of the next packet


def music_in(data, at: int, size: int) -> tuple | None:
    """(channel, form, bitpool, size, (number, time, source, type of the next packet)); None = not SBC in one piece."""
    if size < 26 or data[at + 2] >> 4 & 3 == 1 or data[at + 9] != 0x80 or data[at + 10] & 0x7F < 96:
        return None
    if data[at + 22] != 0x9C or data[at + 21] & 0xF0:
        return None
    number, stamp, source = struct.unpack_from('>HII', data, at + 11)
    form = data[at + 23]
    samples = (data[at + 21] & 0x0F) * 4 * ((form >> 4 & 3) + 1) * (8 if form & 1 else 4)
    after = (number + 1 & 0xFFFF, stamp + samples & 0xFFFFFFFF, source, data[at + 10] & 0x7F)
    return data[at + 7] | data[at + 8] << 8, form, data[at + 24], data[at + 5] | data[at + 6] << 8, after


def order(on: bool, form=0, limit=0, phone=(0, 0), speaker=(0, 0), rest=(0, 0, 0, 0)) -> bytes:
    data = struct.pack('<4sBBHHHHHHIIB', MAGIC, on, form, limit, *phone, *speaker, *rest)
    return struct.pack('<BHB', 1, COMMAND, len(data)) + data


class Shortcut:
    """`devices`: connection -> address. `answer(bytes)`: an event for the kernel. `tell(on=, reason=)`: for the panel."""

    def __init__(self, devices=None, answer=lambda _: None, tell=lambda **_: None, clock=time.monotonic):
        self.devices: dict[int, str] = {} if devices is None else devices
        self.answer, self.tell, self.clock = answer, tell, clock
        self.lock = threading.Lock()  # each direction has its own thread
        self.wanted: tuple[str, str] | None = None  # addresses of the phone and the speaker
        self.phones: dict[int, Music] = {}
        self.speakers: dict[int, Music] = {}
        self.active: tuple | None = None  # (wanted, connection of the phone, connection and channel of the speaker)
        self.confirmed = False  # by the board
        self.failed: str | None = None  # why it has to end; the order goes with the next packet
        self.dropping: set[int] = set()  # connections whose last packet was taken out; the rest of it goes too
        self.since = self.told_at = self.again = 0.0
        self.said = None
        self.found: dict = {}

    def want(self, phone: str | None, speaker: str | None) -> None:
        with self.lock:
            self.wanted = (phone, speaker) if phone and speaker else None

    def direction(self, name: str):
        look = self._from if name == 'from' else self._to

        def seen(data, at: int, size: int) -> bytes | None:
            """None = the packet stays, otherwise what goes in its place."""
            with self.lock:
                return look(data, at, size, self.clock())

        return seen

    @staticmethod
    def _learn(streams: dict, handle: int, found: tuple, now: float) -> Music:
        channel, form, bitpool, size, rest = found
        stream = streams.get(handle)
        if not stream or (stream.channel, stream.form) != (channel, form):
            stream = streams[handle] = Music(channel, form)
        stream.bitpool, stream.size = max(stream.bitpool, bitpool), max(stream.size, size)
        stream.count, stream.seen, stream.rest = stream.count + 1, now, rest
        return stream

    def _from(self, data, at, size, now) -> bytes | None:
        if data[at] == 4:
            if size == 16 and data[at + 1] == 0xFF and data[at + 3 : at + 7] == MAGIC:
                self._told(*struct.unpack_from('<BHHHH', data, at + 7), now)
                return b''
            if data[at + 1] == 5 and size >= 6 and not data[at + 3]:  # disconnected
                handle = data[at + 4] | (data[at + 5] & 0x0F) << 8
                self.phones.pop(handle, None)
                self.speakers.pop(handle, None)
                if self.active and handle in self.active[1:3]:
                    self._end('gone', AGAIN, now)  # the board has noticed it too
        elif data[at] == 2 and (found := music_in(data, at, size)):
            handle = data[at + 1] | (data[at + 2] & 0x0F) << 8
            self._learn(self.phones, handle, found, now)
            # The board confirms behind the packets that it had sent before, and Wi-Fi may hold those up for seconds.
            if self.active and handle == self.active[1] and self.confirmed:
                self.failed = 'changed'  # the phone opened another stream, which the board does not know
        return None

    def _to(self, data, at, size, now) -> bytes | None:
        if data[at] != 2:
            return self._stop(now) + bytes(data[at : at + size]) if self._over(now) else None
        handle = data[at + 1] | (data[at + 2] & 0x0F) << 8
        found = music_in(data, at, size)
        if found:
            speaker = self._learn(self.speakers, handle, found, now)
            if self.active and handle == self.active[2] and speaker.channel != self.active[3]:
                self.failed = 'changed'
        before = self._stop(now) if self._over(now) else b''
        if data[at + 2] >> 4 & 3 == 1 and handle in self.dropping:
            return before + self._take(handle)
        self.dropping.discard(handle)
        if found and self.active and handle == self.active[2]:
            return self._take(handle)
        if found and self.wanted and not self.active and now >= self.again and (start := self._start(handle, now)):
            return before + start + self._take(handle)
        return before + bytes(data[at : at + size]) if before else None

    def _take(self, handle: int) -> bytes:
        self.dropping.add(handle)
        self.answer(struct.pack('<BBBBHH', 4, 0x13, 5, 1, handle, 1))  # "one packet was sent"
        return b''

    def _start(self, handle: int, now: float) -> bytes | None:
        speaker = self.speakers[handle]
        phone = next((h for h, m in self.phones.items() if self.devices.get(h) == self.wanted[0]), None)
        if self.devices.get(handle) != self.wanted[1] or phone is None or speaker.count < LEARN:
            return None
        music = self.phones[phone]
        if now - music.seen > FRESH:
            return None
        if music.form != speaker.form or music.bitpool > speaker.bitpool:  # the speaker expects something else
            self._say(False, 'format' if music.form != speaker.form else 'quality')
            return None
        self.active = (self.wanted, phone, handle, speaker.channel)
        self.since = self.told_at = now
        self.failed, self.confirmed = None, False
        self._say(True)
        return order(True, music.form, speaker.size, (phone, music.channel), (handle, speaker.channel), speaker.rest)

    def _over(self, now: float) -> bool:
        if self.active and not self.confirmed and now - self.since > SILENT:
            self.failed = 'silent'
        return bool(self.active) and (bool(self.failed) or self.active[0] != self.wanted)

    def _stop(self, now: float) -> bytes:
        self._end(self.failed, REFUSED if self.failed == 'silent' else AGAIN, now)
        return order(False)

    def _end(self, reason: str | None, wait: float, now: float) -> None:
        self.active = self.failed = None
        self.again = now + wait
        self.phones.clear()  # it must be heard here again before the next try
        self._say(False, reason)

    def _say(self, on: bool, reason: str | None = None) -> None:
        if self.said != (on, reason):
            self.said = (on, reason)
            self.tell(on=on, reason=reason)

    def _told(self, on, packets, missing, missing_ms, no_room, now) -> None:
        if not self.active:
            return
        if not on and not self.confirmed:
            return  # still about the order before
        seconds, self.told_at, self.confirmed = min(now - self.told_at, 1.5), now, True
        if not on:
            self._end('refused', REFUSED, now)
            return
        if not packets:
            return
        for name in ('from', 'to'):
            found = self.found.setdefault(name, {'seconds': 0.0, 'streams': 1, 'late': 0, 'breaks': []})
            found['seconds'] = round(found['seconds'] + seconds, 1)
        if missing:
            self.found['from']['breaks'].append({'kind': 'missing', 'ms': missing_ms, 'full': False})
        if no_room:
            self.found['to']['breaks'].append({'kind': 'skipped', 'ms': 20 * no_room, 'full': True})

    def take(self) -> dict:
        """Like StreamWatch.take(): this music does not pass it."""
        with self.lock:
            found, self.found = self.found, {}
        return found
