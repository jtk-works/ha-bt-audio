"""The connection to an ESP32 (esp_protocol.py) and the bridge process that turns it into an adapter (esp_bridge.py)."""

import json
import os
import socket
import struct
import threading

import pytest
from esp_fake import FakeEsp

from bluetooth_audio_agent import esp_bridge, esp_protocol
from bluetooth_audio_agent.esp_protocol import HCI, RELEASE, TEST, EspError

KEY, OTHER = b'k' * 32, b'o' * 32


@pytest.fixture
def board():
    fake = FakeEsp()
    yield fake
    fake.close()


def code(call, *args, **kwargs):
    with pytest.raises(EspError) as e:
        call(*args, **kwargs)
    return e.value.code


def test_claim_then_only_the_owner_gets_in(board):
    assert code(esp_protocol.connect, '127.0.0.1', HCI, KEY, port=board.port) == 'unclaimed'
    esp_protocol.claim('127.0.0.1', KEY, board.port)
    esp_protocol.claim('127.0.0.1', KEY, board.port)  # repeated, because the first answer got lost
    assert code(esp_protocol.claim, '127.0.0.1', OTHER, board.port) == 'claimed'
    assert code(esp_protocol.connect, '127.0.0.1', HCI, OTHER, port=board.port) == 'bad_key'
    assert code(esp_protocol.connect, '127.0.0.1', RELEASE, OTHER, port=board.port) == 'bad_key'
    assert board.key == KEY
    esp_protocol.connect('127.0.0.1', HCI, KEY, port=board.port).close()
    esp_protocol.release('127.0.0.1', KEY, board.port)
    assert board.key is None


def test_a_device_that_does_not_know_the_key_is_not_taken_for_the_board(board, monkeypatch):
    board.key = KEY
    monkeypatch.setattr('esp_fake.proof', lambda key, who, *rest: esp_protocol.proof(KEY, b'host', *rest))
    assert code(esp_protocol.connect, '127.0.0.1', HCI, KEY, port=board.port) == 'bad_key'


def test_something_else_on_the_port():
    with socket.create_server(('127.0.0.1', 0)) as server:
        threading.Thread(
            target=lambda: server.accept()[0].sendall(b'HTTP/1.1 400 Bad Request\r\n\r\n'), daemon=True
        ).start()
        assert code(esp_protocol.connect, '127.0.0.1', HCI, KEY, port=server.getsockname()[1]) == 'protocol'
        port = server.getsockname()[1]
    assert code(esp_protocol.connect, '127.0.0.1', HCI, KEY, 3, port) == 'unreachable'  # closed by now


def test_search_finds_boards_and_ignores_other_answers(board):
    found = esp_protocol.search(['127.0.0.1'], 2, board.port)
    assert [(b['address'], b['ip'], b['claimed']) for b in found] == [(board.address, '127.0.0.1', False)]
    for data in (b'', b'\xff\xfe', b'[]', b'{"id": "other", "address": "x"}', b'{"id": "bt-audio-esp", "address": 5}'):
        assert esp_protocol.parse_info(data, '1.2.3.4') is None


def test_speed_test(board):
    result = esp_protocol.speed_test('127.0.0.1', size=200_000, pings=5, port=board.port)
    assert result['from_esp'] > 1000 and result['to_esp'] > 1000 and result['ping'] <= result['ping_slow']
    board.key = KEY
    assert code(esp_protocol.connect, '127.0.0.1', TEST, port=board.port) == 'claimed'


@pytest.fixture
def terminal(monkeypatch):
    """Two pipes in the place of the pseudo-terminal, which Windows does not have: (kernel reads, kernel writes)."""
    kernel_reads, bridge_writes = os.pipe()
    bridge_reads, kernel_writes = os.pipe()
    read, write = os.read, os.write

    class FakeOs:
        read = staticmethod(lambda fd, n: read(bridge_reads, n))
        write = staticmethod(lambda fd, data: write(bridge_writes, data[:7]))  # a terminal takes only a part

    monkeypatch.setattr(esp_bridge, 'os', FakeOs)
    monkeypatch.setattr(esp_bridge, 'attach', lambda: (99, 98, 2))
    return kernel_reads, kernel_writes


def test_bridge_copies_both_ways_and_ends_with_the_connection(board, terminal, monkeypatch, capsys):
    kernel_reads, kernel_writes = terminal
    board.key, board.to_send = KEY, [b'\x04\x0e', b'\x04\x01\x03\x0c\x00' + b'\x02\x01\x20\x01\x00x' * 30]
    monkeypatch.setattr(esp_protocol.connect, '__defaults__', (None, 8, board.port))
    result = []
    thread = threading.Thread(target=lambda: result.append(esp_bridge.main('127.0.0.1', KEY)))
    thread.start()
    got = b''
    while len(got) < 187:
        got += os.read(kernel_reads, 1000)
    assert got == b''.join(board.to_send)
    board.hang_up = True
    orders = b'\x01\x03\x0c\x00' + b'\x01\x1a\x0c\x01\x02'
    os.write(kernel_writes, orders)
    thread.join(10)
    assert result == [1] and board.received == orders
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines[0] == {'hci': 2} and lines[-1]['error'] == 'lost'
    assert {'link': {'order': 'listen', 'values': '02'}} in lines


def test_bridge_says_why_it_cannot_start(board, monkeypatch, capsys):
    monkeypatch.setattr(esp_protocol.connect, '__defaults__', (None, 8, board.port))
    board.key = OTHER
    assert esp_bridge.main('127.0.0.1', KEY) == 1

    def denied():
        raise PermissionError(1, 'Operation not permitted')

    board.key = KEY
    monkeypatch.setattr(esp_bridge, 'attach', denied)
    assert esp_bridge.main('127.0.0.1', KEY) == 1
    assert [json.loads(line)['error'] for line in capsys.readouterr().out.splitlines()] == ['bad_key', 'driver']


def capabilities(top, handle=1, signal=0x0C, kind=2, codec=0):
    """A speaker or a phone says what it can play: AVDTP in L2CAP in an ACL packet."""
    avdtp = bytes([0x10 | kind, signal, 1, 0, 7, 6, 0, codec, 0xFF, 0xFF, 2, top, 8, 0])
    l2cap = len(avdtp).to_bytes(2, 'little') + b'\x41\x00' + avdtp
    return bytes([2, handle, 0x20]) + len(l2cap).to_bytes(2, 'little') + l2cap


@pytest.mark.parametrize('step', [1, 3, 1000])
def test_quality_limit_changes_only_the_sbc_capabilities(step):
    quality = esp_bridge.SoundQuality()
    quality.bitpool = 35
    event, music = b'\x04\x0e\x04\x01\x03\x0c\x00', b'\x02\x01\x20\x30\x00' + b'\x07\x06\x00\x00\xff\xff\x02\x35' * 6
    others = [capabilities(53, kind=0), capabilities(53, signal=3), capabilities(53, codec=2), capabilities(25)]
    data = b''.join([event, music, capabilities(53), capabilities(53, signal=2), *others, event])
    feed = quality.stream()
    out = b''.join(feed(data[i : i + step]) for i in range(0, len(data), step))
    assert out == b''.join([event, music, capabilities(35), capabilities(35, signal=2), *others, event])


def test_quality_limit_is_off_by_default_and_changes_while_running():
    quality = esp_bridge.SoundQuality()
    feed = quality.stream()
    assert feed(capabilities(53)) == capabilities(53)
    esp_bridge.follow(['25\n', '35\n'], quality)
    assert feed(capabilities(53)) == capabilities(35)


def test_what_is_not_hci_is_copied_as_it_is():
    feed = esp_bridge.SoundQuality().stream()
    assert feed(b'\x04\x0e') == b''
    assert feed(b'\x01\x00\x99abc') == b'\x04\x0e\x01\x00\x99abc'
    assert feed(b'\x02') == b'\x02'


def test_sound_buffer_is_sent_to_the_board(board):
    board.key = KEY
    esp_protocol.configure('127.0.0.1', KEY, 300, board.port)
    assert board.buffer_ms == 300
    assert code(esp_protocol.configure, '127.0.0.1', OTHER, 100, board.port) == 'bad_key'


def avrcp(kind, pdu, values, handle=0x81):
    """An AVRCP message in AVCTP in L2CAP in an ACL packet."""
    body = b'\x00\x11\x0e' + bytes([kind, 0x48, 0]) + b'\x00\x19\x58' + bytes([pdu, 0, 0, len(values), *values])
    l2cap = len(body).to_bytes(2, 'little') + b'\x42\x00' + body
    return bytes([2, handle, 0x20]) + len(l2cap).to_bytes(2, 'little') + l2cap


def test_volume_messages_are_reported_with_the_device():
    told = []
    trace = esp_bridge.VolumeTrace(lambda **message: told.append(tuple(message.values())))
    quality = esp_bridge.SoundQuality()
    from_device, to_device = quality.stream(trace.direction('from')), quality.stream(trace.direction('to'))
    phone = '2C:B3:01:00:00:01'
    connected = b'\x04\x03\x0b\x00\x81\x00' + bytes.fromhex('01000001b32c') + b'\x01\x00'
    music = b'\x02\x81\x20\x30\x00' + b'\x48\x00\x00\x19\x58\x50\x00\x00' * 6
    from_device(connected + music + avrcp(3, 0x31, [13, 0, 0, 0, 0]) + avrcp(3, 0x31, [1, 0, 0, 0, 0]))
    to_device(avrcp(12, 0x10, [3, 2, 1, 13]) + avrcp(12, 0x10, [3, 1, 1]) + avrcp(15, 0x31, [13, 40]))
    from_device(avrcp(0, 0x50, [64]) + avrcp(10, 0x31, [4]) + avrcp(0, 0x50, [1], handle=0x82))
    assert told == [
        (phone, 'from', 'events', 'notify', None),
        (phone, 'to', 'can_tell', 'stable', True),
        (phone, 'to', 'can_tell', 'stable', False),
        (phone, 'to', 'events', 'interim', 40),
        (phone, 'from', 'set', 'control', 64),
        (phone, 'from', 'events', 'rejected', 4),
        (None, 'from', 'set', 'control', 1),
    ]


def test_new_program_arrives_whole_or_not_at_all(board, monkeypatch):
    esp_protocol.claim('127.0.0.1', KEY, board.port)
    image, seen = os.urandom(3 * esp_protocol.PIECE + 5), []
    esp_protocol.upload('127.0.0.1', KEY, image, seen.append, board.port)
    assert board.program == image and seen == sorted(seen) and seen[-1] == 100
    board.program, board.damage = None, True
    assert code(esp_protocol.upload, '127.0.0.1', KEY, image, port=board.port) == 'update'
    assert code(esp_protocol.upload, '127.0.0.1', OTHER, image, port=board.port) == 'bad_key'
    # An order that the owner of the key did not write.
    genuine = esp_protocol.proof
    monkeypatch.setattr(esp_protocol, 'proof', lambda k, who, *a: bytes(32) if who == b'image' else genuine(k, who, *a))
    assert code(esp_protocol.upload, '127.0.0.1', KEY, image, port=board.port) == 'update'
    assert board.program is None


def test_wifi_and_log(board):
    board.key = key = KEY
    esp_protocol.change_wifi('127.0.0.1', key, 'Dom ☕'.encode(), b'x' * 64, port=board.port)
    assert board.network == (b'T', 'Dom ☕'.encode(), b'x' * 64)
    esp_protocol.change_wifi('127.0.0.1', key, b'Open', b'', True, board.port)
    assert board.network == (b'L', b'Open', b'')
    assert esp_protocol.read_log('127.0.0.1', key, board.port) == 'hello'
    assert esp_protocol.networks('127.0.0.1', key, board.port) == [{'ssid': 'Dom', 'rssi': -60, 'open': False}]


def test_how_packets_get_through_to_the_board(monkeypatch):
    class Linux:
        def getsockopt(self, *_):
            numbers = [0] * 24
            for place, number in ((0, 208_000), (4, 3), (15, 46_500), (16, 12_000), (18, 10), (23, 71)):
                numbers[place] = number
            return struct.pack('8B24I', *range(8), *numbers)

    monkeypatch.setattr(socket, 'TCP_INFO', 11, raising=False)
    found = {'waits_ms': 208, 'on_the_way': 3, 'round_trip_ms': 46, 'varies_ms': 12, 'window': 10, 'again': 71}
    assert esp_bridge.network_state(Linux()) == found
    monkeypatch.delattr(socket, 'TCP_INFO')
    assert esp_bridge.network_state(Linux()) is None
