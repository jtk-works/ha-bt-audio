"""How to talk to an ESP32 with the BT Audio firmware: search, handshake, speed test, settings, update.

Blocking sockets and only the standard library. The same file is in two repositories: in the firmware
(jtk-works/ha-bt-audio-esp32-bluetooth-adapter, tools/, with the description of the messages in PROTOCOL.md) and in the
BT Audio add-on. Change both.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import socket
import struct
import time

PORT = 8767  # TCP for the connection, UDP for the search
QUESTION = b'BT-AUDIO-ESP?'
MAGIC = b'BTA1'
NONCE = 16
KEY_LEN = 32

HCI, CLAIM, RELEASE, TEST, SETTINGS, UPDATE, WIFI, LOG = b'H', b'C', b'R', b'T', b'S', b'F', b'W', b'L'
NETWORKS, OPTIONS = b'N', b'O'
ERRORS = {1: 'bad_key', 2: 'claimed', 3: 'unclaimed'}
PIECE = 4096  # of a new program
BOARD_AT = 0x1F000  # flash outside of every partition: which board this is, written together with the program
UPDATE_ERRORS = {
    b'P': 'the board did not accept the key',
    b'S': 'the program does not fit into the board',
    b'F': 'the flash of the board did not take it',
    b'I': 'damaged on the way, or a program for another board',
}


class EspError(RuntimeError):
    """`code`: bad_key, claimed, unclaimed, protocol (not our firmware), update or option (refused), or
    unreachable."""

    def __init__(self, code: str, text: str = ''):
        super().__init__(text or code)
        self.code = code


def new_key() -> bytes:
    return os.urandom(KEY_LEN)


def board_tag(board: str, radio: str = '') -> bytes:
    """For BOARD_AT. Ids of boards/, `radio`: the Bluetooth board chosen for a Wi-Fi board."""
    return b'BTB1' + b''.join(x.encode()[:31].ljust(32, b'\0') for x in (board, radio))


def proof(key: bytes, who: bytes, mode: bytes, first: bytes, second: bytes) -> bytes:
    return hmac.new(key, who + mode + first + second, hashlib.sha256).digest()


def receive(sock: socket.socket, size: int) -> bytes:
    data = b''
    while len(data) < size:
        part = sock.recv(size - len(data))
        if not part:
            raise EspError('protocol', 'the board closed the connection')
        data += part
    return data


def connect(host: str, mode: bytes, key: bytes | None = None, timeout: float = 8, port: int = PORT) -> socket.socket:
    """An open connection after the handshake. TEST works without a key while the board belongs to nobody."""
    return handshake(host, mode, key, timeout, port)[0]


def handshake(host, mode, key, timeout, port) -> tuple[socket.socket, bytes, bytes]:
    """(connection, nonce of the board, our nonce)"""
    try:
        sock = socket.create_connection((host, port), timeout)
    except OSError as e:
        raise EspError('unreachable', str(e) or type(e).__name__) from e
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        hello = receive(sock, len(MAGIC) + 1 + NONCE)
        if not hello.startswith(MAGIC):
            raise EspError('protocol', 'not a BT Audio ESP32')
        claimed, theirs, ours = bool(hello[4]), hello[5:], os.urandom(NONCE)
        if mode == TEST and claimed and not key:
            raise EspError('claimed')
        secret = key or bytes(KEY_LEN)
        sock.sendall(mode + ours + (secret if mode == CLAIM else proof(secret, b'host', mode, theirs, ours)))
        reply = receive(sock, 1 + 32)
        if reply[0]:
            raise EspError(ERRORS.get(reply[0], 'protocol'))
        if not claimed and mode == TEST:
            secret = bytes(KEY_LEN)
        # Without this check any device on the board's address could pretend to be a Bluetooth adapter.
        if not hmac.compare_digest(reply[1:], proof(secret, b'esp', mode, ours, theirs)):
            raise EspError('bad_key')
        return sock, theirs, ours
    except EspError:
        sock.close()
        raise
    except OSError as e:
        sock.close()
        raise EspError('unreachable', str(e) or type(e).__name__) from e


def claim(host: str, key: bytes, port: int = PORT) -> None:
    """The board belongs to this BT Audio from now on. Safe to repeat with the same key."""
    connect(host, CLAIM, key, port=port).close()


def release(host: str, key: bytes, port: int = PORT) -> None:
    connect(host, RELEASE, key, port=port).close()


def configure(host: str, key: bytes, buffer_ms: int, port: int = PORT) -> None:
    """Sets the sound buffer; the board keeps it until it restarts. Works while music plays. Firmware 0.2.0 or newer."""
    with connect(host, SETTINGS, key, port=port) as sock:
        try:
            sock.sendall(struct.pack('<H', buffer_ms))
            receive(sock, 1)
        except OSError as e:
            raise EspError('unreachable', str(e) or type(e).__name__) from e


def upload(host: str, key: bytes, image: bytes, progress=lambda percent: None, port: int = PORT) -> None:
    """Writes a new program. The board restarts with it, and goes back to the old one when we do not connect to it."""
    sock, theirs, ours = handshake(host, UPDATE, key, 8, port)
    with sock:
        sock.settimeout(20)  # it ends its Bluetooth connections first
        try:
            order = struct.pack('<I', len(image)) + hashlib.sha256(image).digest()
            sock.sendall(order + proof(key, b'image', UPDATE, theirs, ours + order))
            _accepted(sock)
            for at in range(0, len(image), PIECE):
                sock.sendall(image[at : at + PIECE])
                _accepted(sock)
                progress(min(100, (at + PIECE) * 100 // len(image)))
            _accepted(sock)
        except OSError as e:
            raise EspError('unreachable', str(e) or type(e).__name__) from e


def seal(key: bytes, mode: bytes, theirs: bytes, ours: bytes, data: bytes) -> bytes:
    """For a Wi-Fi password: the connection itself is not encrypted. The nonces make every pad a new one."""
    pad = b''.join(proof(key, b'pad%d' % i, mode, theirs, ours) for i in range((len(data) + 31) // 32))
    return bytes(a ^ b for a, b in zip(data, pad))  # noqa: B905


def change_wifi(host: str, key: bytes, ssid: bytes, password: bytes, later: bool = False, port: int = PORT) -> None:
    """Another network. The board returns to the old one when it does not work, or when we do not connect to it there;
    how it ended is `wifi_change` in its answer to a search. `later`: only saved, for the day the old one is gone."""
    sock, theirs, ours = handshake(host, WIFI, key, 8, port)
    with sock:
        try:
            order = struct.pack('<4s32s64s', bytes([b'TL'[later], len(ssid), len(password), 0]), ssid, password)
            sealed = seal(key, WIFI, theirs, ours, order)
            sock.sendall(sealed + proof(key, b'wifi', WIFI, theirs, ours + sealed))
            if receive(sock, 1) != b'K':
                raise EspError('protocol', 'the board refused the network')
        except OSError as e:
            raise EspError('unreachable', str(e) or type(e).__name__) from e


def read_log(host: str, key: bytes, port: int = PORT) -> str:
    """The last few KB, also from before a restart. Without the name of the network and without passwords."""
    return _text(host, LOG, key, port)


def networks(host: str, key: bytes, port: int = PORT) -> list[dict]:
    """What the board hears (`ssid`, `rssi`, `open`), the strongest first. Takes about 3 s; music goes on."""
    best = {}  # several access points may share a name
    try:
        for n in sorted(json.loads(_text(host, NETWORKS, key, port)), key=lambda n: -n['rssi']):
            ssid = bytes.fromhex(n['ssid']).decode('utf-8', 'replace')
            if '\ufffd' not in ssid:  # it could not be sent back as it is
                best.setdefault(ssid, {'ssid': ssid, 'rssi': n['rssi'], 'open': bool(n['open'])})
    except (ValueError, KeyError, TypeError) as e:
        raise EspError('protocol', 'the board sent no list of networks') from e
    return list(best.values())


def options(host: str, key: bytes, name: str = '', value: int = 0, port: int = PORT) -> tuple[list[dict], bool]:
    """The settings of the radio, after a change of `name` when it is given. Boards that have them tell `options` in their
    answer to a search. True = the change stays only when the list is asked for again within 30 s."""
    sock, theirs, ours = handshake(host, OPTIONS, key, 8, port)
    with sock:
        try:
            order = struct.pack('<24si', name.encode()[:23], value)
            sock.sendall(order + proof(key, b'option', OPTIONS, theirs, ours + order))
            size = struct.unpack('<I', receive(sock, 4))[0]
            answer = json.loads(receive(sock, min(size, 65536)))
            if answer['error']:
                raise EspError('option', str(answer['error']))
            return [o for o in answer['options'] if isinstance(o, dict)], bool(answer['confirm'])
        except OSError as e:
            raise EspError('unreachable', str(e) or type(e).__name__) from e
        except (ValueError, KeyError, TypeError) as e:
            raise EspError('protocol', 'the board sent no settings') from e


def _text(host, mode, key, port) -> str:
    with connect(host, mode, key, port=port) as sock:
        try:
            size = struct.unpack('<I', receive(sock, 4))[0]
            return receive(sock, min(size, 65536)).decode('utf-8', 'replace')
        except OSError as e:
            raise EspError('unreachable', str(e) or type(e).__name__) from e


def _accepted(sock: socket.socket) -> None:
    answer = receive(sock, 1)
    if answer != b'K':
        raise EspError('update', UPDATE_ERRORS.get(answer, 'unknown answer'))


def parse_info(data: bytes, ip: str) -> dict | None:
    try:
        info = json.loads(data)
        if info.get('id') != 'bt-audio-esp' or not isinstance(info.get('address'), str):
            return None
    except (ValueError, AttributeError):
        return None
    # Empty address: the Wi-Fi board of two, which waits for the Bluetooth board (`radio` tells why).
    return {**info, 'address': info['address'].upper(), 'ip': ip}


def broadcast_addresses() -> list[str]:
    """255.255.255.255 leaves only through one interface, so also the /24 of every address of this computer."""
    found = {'255.255.255.255'}
    try:
        for *_, address in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(str(ipaddress.ip_network(address[0] + '/24', strict=False).broadcast_address))
    except OSError:
        pass
    try:  # the address used for the home network; nothing is sent
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.168.0.1', 9))
            found.add(str(ipaddress.ip_network(probe.getsockname()[0] + '/24', strict=False).broadcast_address))
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith('127.'))


def search(hosts: list[str] | None = None, timeout: float = 2.0, port: int = PORT) -> list[dict]:
    """Boards that answer: in the whole network, or only on `hosts`. Asked again every 0.5 s, because UDP gets lost."""
    found: dict[str, dict] = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        end = time.monotonic() + timeout
        ask_at = 0.0
        while (now := time.monotonic()) < end:
            if now >= ask_at:
                ask_at = now + 0.5
                for host in hosts or broadcast_addresses():
                    try:
                        sock.sendto(QUESTION, (host, port))
                    except OSError:  # no route, or a name that does not exist
                        pass
            sock.settimeout(max(0.01, min(ask_at, end) - now))
            try:
                data, source = sock.recvfrom(2048)
            except OSError:  # nothing yet; Windows also reports a closed port here
                continue
            info = parse_info(data, source[0])
            if info:
                found[info['address'] or info.get('name', source[0])] = info
                if hosts and len(found) == len(hosts):
                    break
    return sorted(found.values(), key=lambda i: i['address'])


def set_power(host: str, key: bytes | None, power: int, save: bool = False, port: int = PORT) -> None:
    """How strongly the board sends over Wi-Fi, in quarters of dBm. More is not better on a board with a weak supply."""
    with connect(host, TEST, key, port=port) as sock:
        try:
            sock.sendall(bytes([ord('W'), power, save, 0, 0]))
            receive(sock, 1)
        except OSError as e:
            raise EspError('unreachable', str(e) or type(e).__name__) from e


def speed_test(host: str, key: bytes | None = None, size: int = 400_000, pings: int = 100, port: int = PORT) -> dict:
    """kbit/s in both directions and the round trip in ms (median and the slowest 5 %)."""
    with connect(host, TEST, key, port=port) as sock:
        sock.settimeout(20)
        try:
            trips = []
            for _ in range(pings):
                start = time.perf_counter()
                sock.sendall(b'P' + bytes(4))
                receive(sock, 1)
                trips.append((time.perf_counter() - start) * 1000)
                time.sleep(0.02)
            start = time.perf_counter()
            sock.sendall(b'D' + struct.pack('<I', size))
            receive(sock, size)
            download = size * 8 / 1000 / (time.perf_counter() - start)
            start = time.perf_counter()
            sock.sendall(b'U' + struct.pack('<I', size) + bytes(size))
            receive(sock, 1)
            upload = size * 8 / 1000 / (time.perf_counter() - start)
        except OSError as e:
            raise EspError('unreachable', str(e) or type(e).__name__) from e
    trips.sort()
    return {
        'from_esp': round(download),
        'to_esp': round(upload),
        'ping': round(trips[len(trips) // 2], 1),
        'ping_slow': round(trips[int(len(trips) * 0.95)], 1),
    }
