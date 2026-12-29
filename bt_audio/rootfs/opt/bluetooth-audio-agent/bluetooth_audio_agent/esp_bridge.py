"""One ESP32 as a Bluetooth adapter of this computer: ESP32 <- TCP -> this process <- pseudo-terminal -> kernel (hciN).

HAOS has no virtual HCI driver on every board, but it has the one for Bluetooth chips on a serial port (hci_uart); a
pseudo-terminal is a serial port to it. The adapter exists as long as this process runs.

A process of its own, started by esp_adapters.py, so the work of the panel cannot hold up the music:
`python -m bluetooth_audio_agent.esp_bridge <host>`, on stdin the key in hex and then the highest SBC bitpool (0 = no
limit; a new line changes it) and `shortcut <phone> <speaker>` (addresses; without them it ends, see esp_shortcut.py).
On stdout JSON lines: the adapter ({"hci": 2}), what devices and BlueZ tell each other about the volume
({"volume": {...}}, for the diagnostics), the music that passed and its breaks ({"stream": {...}}, StreamWatch.take()),
whether the music of a phone goes the short way ({"shortcut": {"on": ..., "reason": ...}}), the steps of a new connection
({"connection": {...}}), what the radio changed on one ({"link": {...}}, both connection_trace.py) and the reason of the
end ({"error": code, "text": ...}).
"""

from __future__ import annotations

import json
import os
import socket
import struct
import sys
import threading
import time

from . import esp_protocol
from .connection_trace import ConnectionTrace, LinkChanges
from .esp_shortcut import Shortcut
from .stream_watch import StreamWatch, merge

# Linux constants, defined here so the module can be imported anywhere (tests).
N_HCI = 15
HCIUARTSETPROTO = 0x400455C8
HCIUARTGETDEVICE = 0x800455CA
HCIUARTSETFLAGS = 0x400455CB
PROTOCOL_H4 = 0
RESET_ON_INIT = 1 << 1
TCP_THIN_LINEAR_TIMEOUTS = 16

CHUNK = 4096
HELD = 0.05  # s that Wi-Fi needs to take a piece of music before it may be heard
TELL_EVERY = 5  # s between messages about the music


class SoundQuality:
    """Lowers the highest bitpool (the bitrate of SBC) in what a phone, a speaker and BlueZ tell each other about their
    capabilities. The one that plays then encodes with less data, which leaves more air time to Wi-Fi."""

    def __init__(self):
        self.bitpool = 0  # 0 = as the devices want

    def stream(self, seen=None):
        """A function for one direction: takes bytes as they come, returns whole packets. `seen(data, at, size)` gets
        each of them and may return bytes that go in its place."""
        waiting = bytearray()
        broken = False

        def feed(data: bytes) -> bytes:
            nonlocal broken
            waiting.extend(data)
            at, out = 0, bytearray()
            while not broken and (size := packet_size(waiting, at)) and at + size <= len(waiting):
                self._limit(waiting, at, size)
                instead = seen(waiting, at, size) if seen else None
                out += waiting[at : at + size] if instead is None else instead
                at += size
            broken = broken or size is None  # not H4: copied as it is, the receiver decides what to do
            if broken:
                out += waiting[at:]
                at = len(waiting)
            del waiting[:at]
            return bytes(out)

        return feed

    def _limit(self, data: bytearray, at: int, size: int) -> None:
        """AVDTP "these are my capabilities": signals 2 and 12, accepted, in one packet."""
        end = at + size
        if not self.bitpool or data[at] != 2 or size < 19 or data[at + 9] & 0x0F != 2 or data[at + 10] not in (2, 12):
            return
        if int.from_bytes(data[at + 5 : at + 7], 'little') != size - 9:
            return
        fields, item = [], at + 11
        while item + 2 <= end:
            fields.append(item)
            item += 2 + data[item + 1]
        if item != end:
            return
        for item in fields:
            if data[item : item + 4] == b'\x07\x06\x00\x00':  # media codec: audio, SBC
                data[item + 7] = max(data[item + 6], min(data[item + 7], self.bitpool))


class VolumeTrace:
    """AVRCP messages about the volume: without them nobody can tell whether a phone that does not follow the slider
    was not told, or did not listen."""

    KINDS = {0: 'control', 1: 'status', 3: 'notify', 8: 'not_implemented', 9: 'accepted', 10: 'rejected'}
    KINDS |= {12: 'stable', 13: 'changed', 15: 'interim'}
    VOLUME_CHANGED = 13

    def __init__(self, tell):
        self.tell = tell
        self.devices: dict[int, str] = {}  # connection handle -> address

    def direction(self, name: str):
        def seen(data: bytearray, at: int, size: int) -> None:
            if data[at] == 4 and data[at + 1] == 3 and size >= 12 and not data[at + 3]:  # connection complete
                address = ':'.join(f'{b:02X}' for b in reversed(data[at + 6 : at + 12]))
                self.devices[data[at + 4] | (data[at + 5] & 0x0F) << 8] = address
            elif data[at] == 2 and 23 <= size <= 64:
                packet = bytes(data[at : at + size])
                if packet[10:12] == b'\x11\x0e' and packet[13:18] == b'\x48\x00\x00\x19\x58':
                    self._message(name, packet)

        return seen

    def _message(self, direction: str, p: bytes) -> None:
        pdu, values = p[18], p[22:]
        if pdu == 0x50:
            what, value = 'set', values[0]
        elif pdu == 0x31 and p[12] in (8, 10):  # an error code in place of the event
            what, value = 'events', values[0]
        elif pdu == 0x31 and values[0] == self.VOLUME_CHANGED:
            what, value = 'events', values[1] if p[12] in (13, 15) and len(values) > 1 else None
        elif pdu == 0x10 and values[0] == 3 and p[12] == 12:  # the events a side can tell about
            what, value = 'can_tell', self.VOLUME_CHANGED in values[2:]
        else:
            return
        device = self.devices.get(p[1] | (p[2] & 0x0F) << 8)
        kind = self.KINDS.get(p[12], p[12])
        self.tell(device=device, direction=direction, what=what, kind=kind, value=value)


def packet_size(data: bytearray, at: int) -> int | None:
    """0 = the header is not complete yet, None = not H4."""
    if at >= len(data):
        return 0
    header = {1: 4, 2: 5, 3: 4, 4: 3}.get(data[at])
    if not header:
        return None
    if at + header > len(data):
        return 0
    return header + (int.from_bytes(data[at + 3 : at + 5], 'little') if data[at] == 2 else data[at + header - 1])


def attach() -> tuple[int, int, int]:
    """(our end, the kernel's end, number of the new hci device). OSError: EPERM = no NET_ADMIN, EINVAL = no driver."""
    import fcntl
    import termios
    import tty

    ours, kernels = os.openpty()
    tty.setraw(kernels)
    fcntl.ioctl(kernels, termios.TIOCSETD, struct.pack('i', N_HCI))
    fcntl.ioctl(kernels, HCIUARTSETFLAGS, RESET_ON_INIT)
    fcntl.ioctl(kernels, HCIUARTSETPROTO, PROTOCOL_H4)
    return ours, kernels, fcntl.ioctl(kernels, HCIUARTGETDEVICE, 0)


def watchers(name: str, *watching):
    """One `seen` for several; when one takes the packet, the next ones do not see it. A mistake in them must not stop the
    music."""
    active = [w.direction(name) for w in watching]

    def seen(data: bytearray, at: int, size: int) -> bytes | None:
        for watcher in active:
            try:
                if (instead := watcher(data, at, size)) is not None:
                    return instead
            except (IndexError, ValueError, KeyError, struct.error) as e:
                active.remove(watcher)
                print(f'{type(watcher).__name__}: {type(e).__name__} {e}', file=sys.stderr)
                return None
        return None

    return seen


def pump(
    sock: socket.socket,
    fd: int,
    done: threading.Event,
    quality: SoundQuality,
    tell=lambda **_: None,
    shortcut: Shortcut | None = None,
) -> list[str]:
    """Copies both ways until one side ends; returns why."""
    volume, music = VolumeTrace(lambda **message: tell(volume=message)), StreamWatch()
    writing = threading.Lock()  # both directions answer the kernel

    def to_terminal(data: bytes) -> None:
        left = memoryview(data)
        with writing:
            while left:
                left = left[os.write(fd, left) :]

    shortcut = shortcut or Shortcut()
    shortcut.devices, shortcut.answer = volume.devices, to_terminal
    shortcut.tell = lambda **message: tell(shortcut=message)
    steps = ConnectionTrace(lambda **message: tell(connection=message))
    changes = LinkChanges(lambda **message: tell(link=message))
    to_kernel = quality.stream(watchers('from', volume, shortcut, music, steps, changes))
    to_radio = quality.stream(watchers('to', shortcut, volume, music, steps, changes))
    reasons: list[str] = []

    def run(copy):
        try:
            while not done.is_set() and copy():
                pass
            reasons.append('closed')
        except OSError as e:
            reasons.append(str(e) or type(e).__name__)
        done.set()

    def from_board():
        data = sock.recv(CHUNK)
        to_terminal(to_kernel(data))
        return data

    def to_board():
        data = os.read(fd, CHUNK)
        packets, started = to_radio(data), time.monotonic()
        sock.sendall(packets)
        if time.monotonic() - started > HELD:
            music.held()
        return data

    for copy in (from_board, to_board):
        threading.Thread(target=run, args=(copy,), daemon=True).start()
    while not done.wait(TELL_EVERY):
        played = music.take()
        merge(played, shortcut.take())
        if played:
            tell(stream=played)
            if state := network_state(sock):
                tell(network=state)
    return reasons


def keep_alive(sock: socket.socket) -> None:
    """A board without power is noticed after ~10 s instead of hours."""
    sock.settimeout(None)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    if sys.platform == 'linux':  # after a loss: try again at a steady pace, do not wait twice as long every time
        sock.setsockopt(socket.IPPROTO_TCP, TCP_THIN_LINEAR_TIMEOUTS, 1)
    for name, value in (('TCP_KEEPIDLE', 4), ('TCP_KEEPINTVL', 2), ('TCP_KEEPCNT', 3), ('TCP_USER_TIMEOUT', 10_000)):
        if hasattr(socket, name):
            sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, name), value)


def network_state(sock: socket.socket) -> dict | None:
    """How the packets to the board get through: struct tcp_info of Linux. `again` = packets sent again since the start."""
    if not hasattr(socket, 'TCP_INFO'):
        return None
    try:
        info = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 104)
    except OSError:
        return None
    if len(info) < 104:
        return None
    numbers = struct.unpack_from('24I', info, 8)
    return {
        'waits_ms': numbers[0] // 1000,  # before a packet is sent again
        'on_the_way': numbers[4],
        'round_trip_ms': numbers[15] // 1000,
        'varies_ms': numbers[16] // 1000,
        'window': numbers[18],
        'again': numbers[23],
    }


def report(**line) -> None:
    sys.stdout.write(json.dumps(line) + '\n')  # one write: both directions report
    sys.stdout.flush()


def follow(lines, quality: SoundQuality, shortcut: Shortcut | None = None) -> None:
    for line in lines:
        if line.startswith('shortcut'):
            shortcut.want(*(line.split()[1:] or (None, None)))
        else:
            quality.bitpool = int(line)


def main(host: str, key: bytes, settings=()) -> int:
    quality, shortcut = SoundQuality(), Shortcut()
    threading.Thread(target=follow, args=(settings, quality, shortcut), daemon=True).start()
    try:
        sock = esp_protocol.connect(host, esp_protocol.HCI, key)
    except esp_protocol.EspError as e:
        report(error=e.code, text=str(e))
        return 1
    keep_alive(sock)
    try:
        ours, _kernels, number = attach()
    except OSError as e:
        report(error='driver', text=str(e))
        return 1
    report(hci=number)
    reasons = pump(sock, ours, threading.Event(), quality, report, shortcut)
    report(error='lost', text='; '.join(reasons))
    return 1


if __name__ == '__main__':
    code = main(sys.argv[1], bytes.fromhex(sys.stdin.readline().strip()), sys.stdin)
    sys.stdout.flush()
    os._exit(code)  # the other thread is still reading; the exit closes the terminal and with it the adapter
