"""The steps of a new Bluetooth connection and their times, for the diagnostics: which side makes the other one wait.

Only kinds of messages are kept: no names, numbers or keys. Used by esp_bridge.py, which passes every packet.
"""

from __future__ import annotations

import struct
import threading
import time

SECONDS = 40  # after the connection was made
STEPS = 300
SIGNALS = {2: 'open', 3: 'opened', 4: 'configure', 5: 'configured', 6: 'close', 7: 'closed', 10: 'ask', 11: 'answer'}
SERVICES = {1: 'SDP', 3: 'RFCOMM', 0x17: 'AVCTP', 0x19: 'AVDTP', 0x1B: 'AVCTP browsing'}
EVENTS = {0x06: 'authenticated', 0x08: 'encrypted', 0x12: 'role', 0x17: 'key asked', 0x18: 'key', 0x31: 'pairing asked'}
AVDTP = ('', 'discover', 'capabilities', 'set', 'get', 'reconfigure', 'open', 'start', 'close', 'suspend', 'abort')
AVDTP += ('security', 'all capabilities', 'delay')


class ConnectionTrace:
    """`tell(device=, steps=[[ms, 'from' | 'to', text], ...])` once per connection."""

    def __init__(self, tell, clock=time.monotonic):
        self.tell, self.clock = tell, clock
        self.lock = threading.Lock()
        self.links: dict[int, dict] = {}

    def direction(self, name: str):
        def seen(data, at: int, size: int) -> None:
            if data[at] == 4:
                with self.lock:
                    self._event(data, at, size)
            elif self.links and data[at] == 2 and size >= 9:
                with self.lock:
                    self._acl(name, bytes(data[at + 1 : at + min(size, 64)]))

        return seen

    def _event(self, data, at, size) -> None:
        code = data[at + 1]
        if code == 0x03 and size >= 14 and not data[at + 3] and data[at + 12] == 1:
            device = ':'.join(f'{x:02X}' for x in reversed(data[at + 6 : at + 12]))
            handle = data[at + 4] | (data[at + 5] & 0x0F) << 8
            self.links[handle] = {
                'device': device,
                'since': self.clock(),
                'steps': [[0, 'from', 'connected']],
                'psm': {},
            }
        elif code == 0x05 and size >= 6:
            handle = data[at + 4] | (data[at + 5] & 0x0F) << 8
            self._step(handle, 'from', 'disconnected')
            self._finish(handle)
        elif code in EVENTS and len(self.links) == 1:  # some of them name the address, others the connection
            self._step(next(iter(self.links)), 'from', EVENTS[code])

    def _step(self, handle: int, name: str, text: str) -> None:
        if link := self.links.get(handle):
            link['steps'].append([round((self.clock() - link['since']) * 1000), name, text])

    def _finish(self, handle: int) -> None:
        if link := self.links.pop(handle, None):
            self.tell(device=link['device'], steps=link['steps'])

    def _acl(self, name: str, packet: bytes) -> None:
        handle = packet[0] | (packet[1] & 0x0F) << 8
        link = self.links.get(handle)
        if not link:
            return
        if self.clock() - link['since'] > SECONDS or len(link['steps']) >= STEPS:
            self._finish(handle)
            return
        if packet[1] >> 4 & 3 == 1:  # the rest of a packet
            return
        size, channel = struct.unpack_from('<HH', packet, 4)
        body = packet[8:]
        text = self._signal(link, name, body) if channel == 1 else self._message(link, name, channel, body)
        if text:
            self._step(handle, name, text)

    @staticmethod
    def _signal(link: dict, name: str, body: bytes) -> str | None:
        """L2CAP: a channel is opened with the number of a service; each side then has a number of its own for it."""
        if len(body) < 4 or body[0] not in SIGNALS:
            return None
        text, other = SIGNALS[body[0]], 'to' if name == 'from' else 'from'
        if body[0] == 2 and len(body) >= 8:
            service, mine = struct.unpack_from('<HH', body, 4)
            link['psm'][other, mine] = service  # what goes to the side that asked
            return f'{text} {SERVICES.get(service, hex(service))}'
        if body[0] == 3 and len(body) >= 12:
            theirs, asked, result = struct.unpack_from('<HHH', body, 4)
            if service := link['psm'].get((name, asked)):
                link['psm'][other, theirs] = service
                return f'{text} {SERVICES.get(service, hex(service))} {result}'
        if len(body) >= 6 and body[0] in (4, 6):
            service = link['psm'].get((name, struct.unpack_from('<H', body, 4)[0]))
            return f'{text} {SERVICES.get(service, "")}'.strip()
        return text

    @staticmethod
    def _message(link: dict, name: str, channel: int, body: bytes) -> str | None:
        service = link['psm'].get((name, channel))
        if not service or not body or (service == 0x19 and body[0] == 0x80 and len(body) > 12):  # music
            return None
        text = SERVICES.get(service, hex(service))
        if service == 0x19 and len(body) >= 2:
            kind = ('ask', 'general reject', 'accept', 'reject')[body[0] & 3]
            number = body[1] & 0x3F
            return f'{text} {AVDTP[number] if number < len(AVDTP) else number} {kind}'
        return f'{text} {body[0]:#04x}' if service in (1, 3) else text


# event -> name, where its connection number is
CHANGES = {
    0x03: ('connected', 1),
    0x04: ('asked to connect', None),
    0x05: ('disconnected', 1),
    0x0D: ('quality', 1),
    0x12: ('role', None),
    0x14: ('mode', 1),
    0x1B: ('slots', 0),
    0x1D: ('packet types', 1),
    0x2E: ('sniff', 1),
    0x38: ('timeout', 0),
}


ORDERS = {
    0x0405: ('connect', None),
    0x0406: ('disconnect', 0),
    0x0409: ('accept', None),
    0x040A: ('reject', None),
    0x0C1A: ('listen', None),
}


class LinkChanges:
    """What the radio and the host change on a connection, without addresses."""

    def __init__(self, tell):
        self.tell = tell

    def direction(self, name: str):
        return self._from if name == 'from' else self._to

    def _to(self, data, at: int, size: int) -> None:
        if data[at] != 1 or size < 5 or (order := ORDERS.get(data[at + 1] | data[at + 2] << 8)) is None:
            return
        name, place = order
        if place is None:
            self.tell(order=name, values=bytes((data[at + size - 1],)).hex())
        else:
            self.tell(order=name, handle=data[at + 4] | (data[at + 5] & 0x0F) << 8, values=f'{data[at + 6]:02x}')

    def _from(self, data, at: int, size: int) -> None:
        if data[at] != 4 or size < 5 or data[at + 1] not in CHANGES:
            return
        name, place = CHANGES[data[at + 1]]
        values = bytes(data[at + 3 : at + size])
        if place is None:  # names the address, which does not belong here
            first = b'' if name == 'asked to connect' else values[:1]
            self.tell(change=name, values=(first + values[-1:]).hex())
            return
        handle = struct.unpack_from('<H', values, place)[0] & 0xFFF
        rest = b'' if name == 'connected' else values[place + 2 :]
        self.tell(change=name, handle=handle, status=values[0] if place else 0, values=rest.hex())
