"""The steps of a new connection in the diagnostics (connection_trace.py)."""

import struct

import pytest

from bluetooth_audio_agent.connection_trace import SECONDS, ConnectionTrace, LinkChanges

CONNECTED = b'\x04\x03\x0b\x00\x81\x00\x06\x05\x04\x03\x02\x01\x01\x00'


def acl(channel, body, handle=0x81, first=2):
    payload = struct.pack('<HH', len(body), channel) + body
    return struct.pack('<BHH', 2, handle | first << 12, len(payload)) + payload


def signal(code, *numbers):
    return acl(1, struct.pack(f'<BBH{len(numbers)}H', code, 1, 2 * len(numbers), *numbers))


@pytest.fixture
def trace():
    told, now = [], [10.0]
    t = ConnectionTrace(lambda **m: told.append(m), lambda: now[0])
    seen = {name: t.direction(name) for name in ('from', 'to')}

    def send(name, packet, after=0.1):
        now[0] += after
        seen[name](b'xx' + packet, 2, len(packet))

    return send, told


def test_steps_have_names_and_times(trace):
    send, told = trace
    send('to', signal(2, 0x19, 0x40))  # before a connection: nothing to belong to
    send('from', CONNECTED)
    send('from', signal(2, 0x19, 0x50))
    send('to', signal(3, 0x60, 0x50, 0, 0))
    send('from', acl(0x60, b'\x10\x01'))
    send('to', acl(0x50, b'\x12\x01\x04\x08'))
    send('from', acl(0x60, b'\x80\x60' + bytes(20)))  # music
    send('from', acl(0x70, b'\x10\x01'))  # opened before we listened
    send('to', signal(2, 0x03, 0x41))
    send('from', b'\x04\x05\x04\x00\x81\x00\x13')
    assert told == [
        {
            'device': '01:02:03:04:05:06',
            'steps': [
                [0, 'from', 'connected'],
                [100, 'from', 'open AVDTP'],
                [200, 'to', 'opened AVDTP 0'],
                [300, 'from', 'AVDTP discover ask'],
                [400, 'to', 'AVDTP discover accept'],
                [700, 'to', 'open RFCOMM'],
                [800, 'from', 'disconnected'],
            ],
        }
    ]


def test_it_ends_by_itself(trace):
    send, told = trace
    send('from', CONNECTED)
    send('to', signal(2, 0x01, 0x41), after=SECONDS + 1)
    assert len(told) == 1 and len(told[0]['steps']) == 1
    send('to', signal(2, 0x01, 0x41))
    assert len(told) == 1


def test_changes_of_a_connection_without_addresses():
    told = []
    seen = LinkChanges(lambda **m: told.append(m)).direction('from')
    for packet in (
        CONNECTED,
        b'\x04\x14\x06\x00\x81\x00\x02\x20\x03',  # sniff
        b'\x04\x12\x08\x00\x06\x05\x04\x03\x02\x01\x01',
        b'\x04\x1b\x03\x81\x00\x05',
        b'\x04\x13\x05\x01\x81\x00\x01\x00',  # packets sent: all the time
        acl(1, b'\x01'),
        b'\x04\x04\x0a\x06\x05\x04\x03\x02\x01\x00\x01\x02\x01',
    ):
        seen(b'xx' + packet, 2, len(packet))
    assert told == [
        {'change': 'connected', 'handle': 0x81, 'status': 0, 'values': ''},
        {'change': 'mode', 'handle': 0x81, 'status': 0, 'values': '022003'},
        {'change': 'role', 'values': '0001'},
        {'change': 'slots', 'handle': 0x81, 'status': 0, 'values': '05'},
        {'change': 'asked to connect', 'values': '01'},
    ]


def test_orders_of_the_host():
    told = []
    seen = LinkChanges(lambda **m: told.append(m)).direction('to')
    for packet in (
        b'\x01\x06\x04\x03\x81\x00\x13',
        b'\x01\x1a\x0c\x01\x02',
        b'\x01\x09\x04\x07\x06\x05\x04\x03\x02\x01\x00',
        b'\x01\x05\x14\x02\x81\x00',  # Read RSSI: every 15 s
        acl(1, b'\x01'),
    ):
        seen(b'xx' + packet, 2, len(packet))
    assert told == [
        {'order': 'disconnect', 'handle': 0x81, 'values': '13'},
        {'order': 'listen', 'values': '02'},
        {'order': 'accept', 'values': '00'},
    ]
