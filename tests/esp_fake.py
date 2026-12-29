"""An ESP32 with the BT Audio firmware, for tests: the search over UDP and the handshake."""

import hashlib
import json
import os
import socket
import threading

from bluetooth_audio_agent.esp_protocol import proof, seal


class FakeEsp:
    def __init__(self, address='AA:BB:CC:00:32:01', key=None):
        self.address, self.key = address, key
        self.received, self.to_send = b'', []  # HCI bytes from the host, chunks for it
        self.hang_up = False
        self.buffer_ms = 0
        self.network, self.log = None, 'hello'
        self.program, self.damage = None, False  # what an update wrote; spoil the next one
        self.tcp = socket.create_server(('127.0.0.1', 0))
        self.port = self.tcp.getsockname()[1]
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(('127.0.0.1', self.port))
        for run in (self._answer, self._serve):
            threading.Thread(target=run, daemon=True).start()

    def close(self):
        self.tcp.close()
        self.udp.close()

    def info(self):
        return {'id': 'bt-audio-esp', 'address': self.address, 'claimed': bool(self.key), 'version': '9', 'rssi': -55}

    def _answer(self):
        while True:
            try:
                data, source = self.udp.recvfrom(100)
            except ConnectionResetError:
                continue
            except OSError:
                return
            if data == b'BT-AUDIO-ESP?':
                self.udp.sendto(json.dumps(self.info()).encode(), source)

    def _serve(self):
        while True:
            try:
                connection, _ = self.tcp.accept()
            except OSError:
                return
            with connection:
                try:
                    self._session(connection)
                except OSError:
                    pass

    def _session(self, connection):
        nonce = os.urandom(16)
        connection.sendall(b'BTA1' + bytes([bool(self.key)]) + nonce)
        request = b''
        while len(request) < 49:
            part = connection.recv(49 - len(request))
            if not part:
                return
            request += part
        mode, theirs, secret = request[:1], request[1:17], request[17:]
        status = 0
        if mode == b'C':
            if self.key not in (None, secret):
                status = 2
            else:
                self.key = secret
        elif not self.key:
            status = 0 if mode == b'T' else 3
        elif secret != proof(self.key, b'host', mode, nonce, theirs):
            status = 1
        key = self.key or bytes(32)
        connection.sendall(bytes([status]) + (bytes(32) if status else proof(key, b'esp', mode, theirs, nonce)))
        if status:
            return
        if mode == b'R':
            self.key = None
        if mode == b'H':
            for chunk in self.to_send:
                connection.sendall(chunk)
            while not self.hang_up and (data := connection.recv(1000)):
                self.received += data
        if mode == b'S':
            self.buffer_ms = int.from_bytes(connection.recv(2), 'little')
            connection.sendall(b'K')
        if mode == b'T':
            self._speed_test(connection)
        if mode == b'L':
            connection.sendall(len(self.log).to_bytes(4, 'little') + self.log.encode())
        if mode == b'N':
            text = json.dumps([{'ssid': b'Dom'.hex(), 'rssi': -60, 'open': False}]).encode()
            connection.sendall(len(text).to_bytes(4, 'little') + text)
        if mode == b'W':
            self._wifi(connection, nonce, theirs)
        if mode == b'F':
            self._update(connection, nonce + theirs)

    def _wifi(self, connection, nonce, theirs):
        stream = connection.makefile('rb')
        sealed, given = stream.read(100), stream.read(32)
        if given != proof(self.key, b'wifi', b'W', nonce, theirs + sealed):
            connection.sendall(b'P')
            return
        order = seal(self.key, b'W', nonce, theirs, sealed)
        self.network = (order[:1], order[4 : 4 + order[1]], order[36 : 36 + order[2]])
        connection.sendall(b'K')

    def _update(self, connection, nonces):
        stream = connection.makefile('rb')
        order, given = stream.read(36), stream.read(32)
        if given != proof(self.key, b'image', b'F', nonces, order):
            connection.sendall(b'P')
            return
        connection.sendall(b'K')
        left, data = int.from_bytes(order[:4], 'little'), b''
        while left:
            data += (piece := stream.read(min(left, 4096)))
            left -= len(piece)
            connection.sendall(b'K')
        if self.damage or hashlib.sha256(data).digest() != order[4:]:
            connection.sendall(b'I')
            return
        self.program = data
        connection.sendall(b'K')

    @staticmethod
    def _speed_test(connection):
        stream = connection.makefile('rwb')
        while len(request := stream.read(5)) == 5:
            size = int.from_bytes(request[1:], 'little')
            if request[:1] == b'U':
                stream.read(size)
            stream.write({b'P': b'P', b'D': bytes(size), b'U': b'K'}[request[:1]])
            stream.flush()
