"""Breaks in the music of the other adapters (USB, built-in): the kernel shows a raw HCI socket every packet.

The socket only listens. ACL data needs CAP_NET_RAW, which an add-on has; without it `errors` says so and the panel
gives no warning for these adapters. An ESP32 is watched in its own process (esp_bridge.py).
"""

from __future__ import annotations

import asyncio
import os
import socket
import struct
import time
from collections import deque

from .link_quality import AF_BLUETOOTH, BTPROTO_HCI, HCI_EVENT_PKT, HCI_FILTER, SOL_HCI, weak_phone
from .models import now_iso
from .stream_watch import BreakJudge, StreamWatch, judge

# Linux constants, see link_quality.py.
HCI_DATA_DIR, HCI_TIME_STAMP = 1, 3  # options of the socket
CMSG_DIR, CMSG_TIME = 1, 2  # what they add to every packet
HCIGETDEVINFO = 0x800448D3
DEV_INFO_SIZE, DEV_INFO_ACL_PACKETS = 92, 46  # struct hci_dev_info
HCI_ACL_PKT = 0x02
EVENTS = (0x05, 0x13)  # disconnected, packets sent
PACKET = 2048
AT_ONCE = 200  # packets read before the rest of the add-on gets its turn


def packet_filter() -> bytes:
    """struct hci_ufilter: music and the two events."""
    return struct.pack('<IIIHxx', 1 << HCI_ACL_PKT | 1 << HCI_EVENT_PKT, sum(1 << e for e in EVENTS), 0, 0)


def details(ancillary) -> tuple[str | None, float | None]:
    """(direction, when the kernel saw the packet)"""
    direction = at = None
    for level, kind, data in ancillary:
        if level == SOL_HCI and kind == CMSG_DIR and len(data) >= 4:
            direction = 'from' if struct.unpack_from('i', data)[0] else 'to'
        elif level == SOL_HCI and kind == CMSG_TIME and len(data) >= 16:
            seconds, micros = struct.unpack_from('qq', data)
            at = seconds + micros / 1e6
    return direction, at


class Listener:
    """One adapter."""

    def __init__(self, adapter_id: str):
        self.watch = StreamWatch()
        self.seen = {name: self.watch.direction(name) for name in ('from', 'to')}
        self.judge = BreakJudge()
        self.error = None
        self.sock = self._open(int(adapter_id.removeprefix('hci')))

    def _open(self, number: int) -> socket.socket:
        import fcntl  # Linux only

        sock = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_NONBLOCK, BTPROTO_HCI)
        try:
            info = bytearray(struct.pack('<H', number) + bytes(DEV_INFO_SIZE - 2))
            fcntl.ioctl(sock.fileno(), HCIGETDEVINFO, info, True)
            self.watch.buffers = struct.unpack_from('<H', info, DEV_INFO_ACL_PACKETS)[0]
            sock.setsockopt(SOL_HCI, HCI_FILTER, packet_filter())
            # Without the permission the kernel takes the filter and silently leaves the music out.
            if not struct.unpack_from('<I', sock.getsockopt(SOL_HCI, HCI_FILTER, 16))[0] & 1 << HCI_ACL_PKT:
                raise PermissionError(1, 'no CAP_NET_RAW')
            sock.setsockopt(SOL_HCI, HCI_DATA_DIR, 1)
            sock.setsockopt(SOL_HCI, HCI_TIME_STAMP, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
            sock.bind((number,))
        except BaseException:
            sock.close()
            raise
        return sock

    def read(self) -> None:
        """Called by the event loop when packets wait."""
        try:
            for _ in range(AT_ONCE):
                data, ancillary, _, _ = self.sock.recvmsg(PACKET, 256)
                direction, at = details(ancillary)
                if direction and len(data) > 4:
                    self.seen[direction](data, 0, len(data), at)
        except BlockingIOError:
            pass
        except (OSError, IndexError, ValueError, KeyError) as e:  # the adapter was unplugged, or a mistake of ours
            self.error = f'{type(e).__name__}: {e}'
            self.close()

    def close(self) -> None:
        if self.sock.fileno() >= 0:
            asyncio.get_running_loop().remove_reader(self.sock.fileno())
            self.sock.close()


class UsbWatch:
    def __init__(self, store):
        self.store = store
        self.active = os.getenv('BT_AUDIO_MOCK', 'false').lower() != 'true'
        self.listeners: dict[str, Listener] = {}
        self.errors: dict[str, str] = {}  # adapter -> why it is not watched
        self.history: dict[str, deque] = {}  # adapter -> what was found, for the diagnostics
        self.seconds: dict[str, dict] = {}  # adapter -> direction -> music seen: no breaks in none mean nothing

    def tick(self, adapters: set[str]) -> None:
        """Every 15 s, with the adapters that have a connected device."""
        for adapter_id in [a for a in self.listeners if a not in adapters or self.listeners[a].error]:
            listener = self.listeners.pop(adapter_id)
            if listener.error:
                self.errors[adapter_id] = listener.error
            listener.close()
        for adapter_id in adapters - set(self.listeners) if self.active else ():
            try:
                listener = self.listeners[adapter_id] = Listener(adapter_id)
                asyncio.get_running_loop().add_reader(listener.sock.fileno(), listener.read)
                self.errors.pop(adapter_id, None)
            except (OSError, ImportError, AttributeError, ValueError, NotImplementedError) as e:
                self.listeners.pop(adapter_id, None)
                self.errors[adapter_id] = f'{type(e).__name__}: {e}'
        for adapter_id, listener in self.listeners.items():
            found = listener.watch.take()
            for name, d in found.items():
                seen = self.seconds.setdefault(adapter_id, {})
                seen[name] = round(seen.get(name, 0) + d['seconds'])
            causes = judge(found, self.store.settings.phone_buffer_ms, weak_phone=weak_phone(self.store, adapter_id))
            listener.judge.add(causes, time.monotonic())
            if any(d['breaks'] or d['late'] for d in found.values()):
                history = self.history.setdefault(adapter_id, deque(maxlen=60))
                history.append({'time': now_iso(), 'found': found, 'causes': causes})

    def stop(self) -> None:
        self.tick(set())

    def warnings(self) -> list[dict]:
        return [{'adapter': a, 'cause': x.judge.warning} for a, x in self.listeners.items() if x.judge.warning]

    def diagnostics(self) -> dict:
        return {
            'watched': sorted(self.listeners),
            'errors': self.errors,
            'seconds': self.seconds,
            'history': {a: list(h) for a, h in self.history.items()},
        }
