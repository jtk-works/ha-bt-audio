"""ESP32 boards that serve as Bluetooth adapters over Wi-Fi: search, add, remove, and one bridge process per board."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections import deque

from . import esp_protocol
from .esp_catalog import PROTOCOL, CatalogError, EspCatalog, newer
from .esp_protocol import EspError
from .link_quality import weak_phone
from .models import EspAdapter, EspExpected, now_iso
from .naming import board_name
from .report import Trial, boards, form, report
from .stream_watch import BreakJudge, growth, judge, merge

RETRY = (2, 5, 10, 30)  # s between attempts, the last one repeats
INFO_EVERY = 15  # s between questions about the signal and the losses
BITPOOL = {'high': 0, 'medium': 35, 'low': 25}  # SBC joint stereo 44.1 kHz: 328 (what devices choose), 229, 174 kbit/s

MOCK_BOARD = {'address': 'AA:BB:CC:00:32:00', 'name': 'bt-audio-3200', 'ip': '192.168.1.32', 'version': 'mock'}
MOCK_BOARD |= {'build': 'esp32s3-wifi', 'protocol': 2}

MOCK_INFO = {'version': '0.0.1', 'rssi': -58, 'buffer_ms': 200, 'build': 'esp32s3-wifi', 'protocol': 2}
MOCK_INFO |= {
    'chip': 'esp32s3',
    'about': {'board': 'esp32s3-devkit-42', 'revision': 2, 'package': 0, 'flash_mb': 16, 'psram_mb': 8},
    'about_radio': {'board': '', 'revision': 301, 'package': 1, 'flash_mb': 4, 'psram_mb': 0},
}
MOCK_OPTIONS = [
    {'id': 'bt_power', 'name': 'Bluetooth power', 'unit': 'dBm', 'values': [-12, -9, -6, -3, 0, 3, 6, 9], 'default': 9},
    {'id': 'wifi_power', 'name': 'Wi-Fi power', 'unit': 'dBm', 'values': [2, 5, 7, 11, 13, 15, 18, 20], 'default': 11},
]
MOCK_NETWORKS = [
    {'ssid': 'Home', 'rssi': -52, 'open': False},
    {'ssid': 'Garden ☕', 'rssi': -67, 'open': False},
    {'ssid': 'Guests', 'rssi': -74, 'open': True},
]

RESTART = 3  # s until an updated board has really gone down
OLD_KEYS = 10  # kept
RESTART_LIMIT = 120  # s: a board of two also writes the program of the other one, over the wires
OPTION_WAIT, OPTION_LIMIT = 3, 45  # s until a changed setting is confirmed; the board takes it back after 30
WIFI_LIMIT = 600  # s: a board has given up a new network long before
EXPECT_EVERY = (2, 30)  # s between questions about a board from USB: in the first minutes, and later
EXPECT_DAYS = 30


def build_of(info: dict) -> str:
    """Which program the board runs. Firmware before 0.5.0 told only the chip."""
    return info.get('build') or ('esp32-single' if info.get('chip', 'esp32') == 'esp32' else f'{info["chip"]}-wifi')


def checked_options(options: list) -> list[dict]:
    """The settings that a board offers, only in the form we expect: a choice of whole numbers."""
    found = []
    for o in options[:32]:
        numbers = [o.get('default'), o.get('value'), *(o.get('values') or [])]
        if isinstance(o.get('id'), str) and len(numbers) > 2 and all(type(n) is int for n in numbers):
            texts = {'name': str(o.get('name', o['id']))[:60], 'unit': str(o.get('unit', ''))[:10]}
            found.append({'id': o['id'], **texts, 'values': numbers[2:], 'default': numbers[0], 'value': numbers[1]})
    return found


def two_boards(info: dict) -> bool:
    """With a second ESP32 as the Bluetooth radio: Wi-Fi and Bluetooth do not share the air time of one chip."""
    return build_of(info) != 'esp32-single'


def needs_cable(info: dict) -> bool:
    """Older firmware has another layout of the flash, which cannot be changed over Wi-Fi."""
    return (info.get('protocol') or 1) < PROTOCOL


class EspAdapters:
    def __init__(self, store, broadcast, catalog=None):
        self.store, self.broadcast = store, broadcast
        self.catalog = catalog or EspCatalog(store)
        self.mock = os.getenv('BT_AUDIO_MOCK', 'false').lower() == 'true'
        self.tasks: dict[str, asyncio.Task] = {}
        self.processes: dict[str, asyncio.subprocess.Process] = {}
        self.updates: dict[str, asyncio.Task] = {}  # boards that get a new program right now
        self.shortcuts: dict[str, tuple | None] = {}  # address -> what its process was told
        self.shortcut_history: dict[str, deque] = {}
        self.connections: dict[str, deque] = {}  # the steps of the last ones, for the diagnostics
        self.link_changes: dict[str, deque] = {}
        self.live: dict[str, dict] = {}  # address -> state, adapter_id, error, info, progress
        self.changing: dict[str, float] = {}  # boards that try another network -> since when
        self.delays: dict[str, tuple[str, int]] = {}  # address -> (adapter_id, ms the board holds the music back)
        self.volumes: dict[str, deque] = {}  # address -> AVRCP volume messages, for the diagnostics
        self.sound: dict[str, dict] = {}  # address -> StreamWatch.take() since the last answer of the board
        self.judges: dict[str, BreakJudge] = {}
        self.sound_history: dict[str, deque] = {}  # address -> breaks and their causes, for the diagnostics
        self.trials: dict[str, Trial] = {}
        self.options: dict[str, list[dict]] = {}  # address -> settings of the radio that the board offers
        self.on_change = None  # async; main.py: an adapter appeared or went away
        self.on_volume = lambda adapter_id, message: None  # an AVRCP volume message passed
        self.command = [sys.executable, '-m', 'bluetooth_audio_agent.esp_bridge']
        self.mock_networks = MOCK_NETWORKS
        self.waiting: dict[str, dict] = {}  # expected boards that answered: name -> answer
        self.expecting: asyncio.Task | None = None
        self.expect_soon = 0.0  # time.monotonic() until which we ask often

    def offer(self, info: dict) -> str | None:
        """The version we have when the board has an older one."""
        program = self.catalog.program(build_of(info))
        return program['version'] if program and newer(program['version'], info.get('version')) else None

    # ------------------------------------------------------------------ what the panel sees

    def public(self) -> list[dict]:
        """Without the keys."""
        out = []
        for address, board in self.store.esp_adapters.items():
            live = self.live.get(address, {})
            info = live.get('info') or {}
            out.append(
                {
                    'address': address,
                    'name': board.name,
                    'label': board.title,
                    'host': board.host,
                    'state': live.get('state', 'connecting'),
                    'error': live.get('error'),
                    'adapter_id': live.get('adapter_id'),
                    'version': info.get('version'),
                    'wifi_dbm': info.get('rssi') or None,
                    'dropped': (info.get('dropped') or 0) + (info.get('lost_events') or 0),
                    'late': info.get('late') or 0,
                    'buffer_ms': board.buffer_ms,
                    'quality': board.quality,
                    'options': self.options.get(address, []) if live.get('state') == 'connected' else [],
                    'two_boards': two_boards(info),
                    'progress': live.get('progress'),
                    'shortcut': (live.get('shortcut') or {}).get('on', False),
                    'new_version': self.offer(info) if info else None,
                    'needs_cable': bool(info) and needs_cable(info),
                    'wire_errors': info.get('wire_errors') or 0,
                    'wait_wire': info.get('wait_wire', True),
                    'build': build_of(info) if info else None,
                    'boards': boards(info, self.catalog.index['boards']) if info else [],
                    'trial': self.trials[address].public() if address in self.trials else None,
                    'radio': live.get('radio'),  # why the Wi-Fi board has no Bluetooth board; None = it has
                }
            )
        return out

    def expected(self) -> list[dict]:
        """Boards from USB that are not adapters yet. Without the keys."""
        return [
            {
                'name': name,
                'host': self.waiting.get(name, {}).get('ip') or board.host,
                'answers': name in self.waiting,
                'radio': self.waiting.get(name, {}).get('radio'),
            }
            for name, board in self.store.esp_expected.items()
        ]

    def diagnostics(self) -> list[dict]:
        return [
            {
                **b,
                'info': self.live.get(b['address'], {}).get('info'),
                'network': self.live.get(b['address'], {}).get('network'),
                'shortcut': self.live.get(b['address'], {}).get('shortcut'),
                'shortcut_history': list(self.shortcut_history.get(b['address'], ())),
                'connections': list(self.connections.get(b['address'], ())),
                'link_changes': list(self.link_changes.get(b['address'], ())),
                'volume_messages': list(self.volumes.get(b['address'], ())),
                'sound': list(self.sound_history.get(b['address'], ())),
            }
            for b in self.public()
        ]

    # ------------------------------------------------------------------ breaks in the sound, test of a board

    def warnings(self) -> list[dict]:
        """Adapters with breaks in the sound, for the top of the panel."""
        return [
            {'adapter': live['adapter_id'], 'cause': self.judges[address].warning}
            for address, live in self.live.items()
            if live.get('adapter_id') and address in self.judges and self.judges[address].warning
        ]

    def _listen(self, address: str, board: EspAdapter, before: dict, info: dict | None) -> None:
        """Every 15 s. `info` None: the board did not answer."""
        found = self.sound.pop(address, {})
        grown = growth(before, info) if info else {}
        weak = weak_phone(self.store, self.live.get(address, {}).get('adapter_id'))
        causes = judge(found, self.store.settings.phone_buffer_ms, grown, board.buffer_ms, weak)
        self.judges.setdefault(address, BreakJudge()).add(causes, time.monotonic())
        if causes or any(d['breaks'] or d['late'] for d in found.values()):
            history = self.sound_history.setdefault(address, deque(maxlen=60))
            history.append({'time': now_iso(), 'found': found, 'board': grown, 'causes': causes})
        if trial := self.trials.get(address):
            trial.add(found, causes, grown, info)

    def start_trial(self, address: str) -> None:
        self.sound.pop(address, None)
        self.trials[address] = Trial()
        if self.mock:
            self.trials[address].seconds['from'] = 195
            self.judges[address] = BreakJudge()
            self.judges[address].add(['wifi'] * 3, time.monotonic())

    async def report(self, address: str) -> dict:
        """The text for an issue and the address of its form."""
        board = next(b for b in self.diagnostics() if b['address'] == address)
        names = [
            board['name'],
            board['label'],
            self.store.esp_adapters[address].label,
            board['host'],
            *self.store.settings.adapter_names.values(),
        ]
        for device in [*self.store.devices.values(), *self.store.discovered.values()]:
            names += [device.name, device.alias, device.mac]
        names += [zone.name for zone in self.store.zones.values()]
        log = (await self.logs(address)).get(address, '')
        trial = self.trials.get(address)
        return {
            'text': report(trial, board, log, names),
            'url': form(board['boards'], board['version'] or '?'),
        }

    def delay(self, adapter_id: str | None) -> int:
        """How much later a speaker on this adapter plays because of the sound buffer. Known also while the board is
        away for a moment, so the zone's latency does not jump."""
        away = (adapter_id or '').replace('_', ':')  # adapters.away_id()
        return next((ms for address, (known, ms) in self.delays.items() if known == adapter_id or address == away), 0)

    # ------------------------------------------------------------------ search, add, remove

    async def search(self, host: str | None = None) -> list[dict]:
        """Boards that are not ours yet. `host`: ask only there."""
        if self.mock:
            found = [{**MOCK_BOARD, 'claimed': False, 'rssi': -58}]
        else:
            found = await asyncio.to_thread(esp_protocol.search, [host] if host else None)
            for b in found:  # a board that we removed while it was off can be added like a new one
                if b.get('claimed') and b['address'] not in self.store.esp_adapters and await self._old_key(b['ip']):
                    b['claimed'] = False
        return [
            {
                'address': b['address'],
                'host': b['ip'],
                'version': b.get('version'),
                'claimed': bool(b.get('claimed')),
                'two_boards': two_boards(b),
                'wifi_dbm': b.get('rssi') or None,
                'radio': None if b['address'] else b.get('radio', 'search'),
            }
            for b in found
            if b['address'] not in self.store.esp_adapters
            and (b['address'] or b.get('name') not in {x.name for x in self.store.esp_adapters.values()})
            and b.get('name') not in self.store.esp_expected
        ]

    async def add(self, host: str) -> EspAdapter:
        """Makes the board ours; raises EspError."""
        board = next((b for b in await self.search(host) if b['address']), None)
        if not board:
            raise EspError('unreachable', f'No new BT Audio ESP32 answers at {host}')
        old = None if self.mock else await self._old_key(board['host'])
        key = bytes.fromhex(old) if old else esp_protocol.new_key()
        if not self.mock and not old:
            try:
                await asyncio.to_thread(esp_protocol.claim, board['host'], key)
            except EspError as e:
                if e.code != 'unreachable':
                    raise
                await asyncio.to_thread(esp_protocol.claim, board['host'], key)  # the answer may have been lost
        return await self._added(board['address'], board['host'], key.hex(), board['two_boards'])

    async def _old_key(self, host: str) -> str | None:
        """The key of a board that still has one of ours."""
        for key in reversed(self.store.esp_old_keys):
            try:
                await asyncio.to_thread(esp_protocol.read_log, host, bytes.fromhex(key))
                return key
            except EspError as e:
                if e.code != 'bad_key':
                    return None
        return None

    def _keep_key(self, key: str) -> None:
        """The board did not hear that it is free, so without this key only its BOOT button would help."""
        self.store.esp_old_keys = [*(k for k in self.store.esp_old_keys if k != key), key][-OLD_KEYS:]
        self.store.save()

    async def _added(self, address: str, host: str, key: str, two: bool, name: str = '') -> EspAdapter:
        quality = 'high' if two else 'medium'
        label = self._free_name()
        adapter = EspAdapter(address=address, name=name, label=label, host=host, key=key, quality=quality)
        self.store.esp_adapters[adapter.address] = adapter
        self.store.esp_old_keys = [k for k in self.store.esp_old_keys if k != key]
        self.store.save()
        self.store.event('info', 'esp', 'ESP32 added', code='esp.added', address=adapter.address, host=adapter.host)
        self.start_one(adapter.address)
        if self.mock:
            await self._changed()
        return adapter

    def _free_name(self) -> str:
        given = self.store.settings.adapter_names.values()
        return board_name([*given, *(b.label for b in self.store.esp_adapters.values())])

    # ------------------------------------------------------------------ boards set up over USB (esp_flash.py)

    def key_for(self, info: dict) -> str:
        """The key a board on USB gets: its old one when it is ours, so an erased board takes its old place."""
        name, address = info.get('name') or '', (info.get('address') or '').upper()
        for board in self.store.esp_adapters.values():
            if board.address == address or (name and board.name == name):
                return board.key
        if name in self.store.esp_expected:
            return self.store.esp_expected[name].key
        return esp_protocol.new_key().hex()

    def expect(self, info: dict, host: str, key: str) -> None:
        """The board becomes an adapter as soon as it shows its Bluetooth address in the network. One of two boards does
        that only when the wires are connected, which may be tomorrow."""
        name = info.get('name') or ''
        if any(b.name == name and b.key == key for b in self.store.esp_adapters.values()):
            return  # it is one already
        self.store.esp_expected[name] = EspExpected(name=name, host=host, key=key, since=time.time())
        self.waiting.pop(name, None)
        self.store.save()
        self.expect_soon = time.monotonic() + 600
        if not self.expecting or self.expecting.done():
            self.expecting = asyncio.create_task(self._expect())

    async def forget_expected(self, name: str) -> None:
        board = self.store.esp_expected.pop(name, None)
        self.waiting.pop(name, None)
        if board and all(b.key != board.key for b in self.store.esp_adapters.values()):
            self._keep_key(board.key)
        self.store.save()
        await self.broadcast()

    async def _expect(self) -> None:
        while self.store.esp_expected:
            for name, board in list(self.store.esp_expected.items()):
                if time.time() - board.since > EXPECT_DAYS * 24 * 3600:
                    await self.forget_expected(name)
                    continue
                info = await self._expected_answer(board)
                if name not in self.store.esp_expected:  # forgotten meanwhile
                    continue
                before = self.waiting.get(name, {})
                if not info:
                    self.waiting.pop(name, None)
                elif not info['address']:
                    self.waiting[name] = info
                else:
                    await self._arrived(name, board, info)
                if before.get('radio') != self.waiting.get(name, {}).get('radio'):
                    await self.broadcast()
            await asyncio.sleep(EXPECT_EVERY[time.monotonic() > self.expect_soon])

    async def _expected_answer(self, board: EspExpected) -> dict | None:
        if self.mock:
            age = time.time() - board.since
            address = MOCK_BOARD['address'][:-2] + '01' if age > 3 else ''
            return {**MOCK_BOARD, 'address': address, 'name': board.name, 'radio': 'wires' if age < 1.5 else 'search'}
        for hosts in ([[board.host]] if board.host else []) + [None]:
            for info in await asyncio.to_thread(esp_protocol.search, hosts):
                if info.get('name') == board.name:
                    return info
        return None

    async def _arrived(self, name: str, board: EspExpected, info: dict) -> None:
        del self.store.esp_expected[name]
        self.waiting.pop(name, None)
        known = self.store.esp_adapters.get(info['address'])
        if known:  # it belonged to another BT Audio, or was known without its name
            if known.key != board.key:  # the same Bluetooth board, now on another Wi-Fi board
                self._keep_key(known.key)
            known.key, known.host, known.name = board.key, info['ip'], name
            self.store.save()
            await self.stop_one(known.address)
            self.start_one(known.address)
        else:
            await self._added(info['address'], info['ip'], board.key, two_boards(info), name)

    async def update(self, address: str, buffer_ms: int | None = None, quality: str | None = None) -> None:
        """The buffer changes at once, the quality with the next connection of the phone."""
        board = self.store.esp_adapters[address]
        if buffer_ms is not None:
            board.buffer_ms = buffer_ms
        if quality is not None:
            board.quality = quality
            if process := self.processes.get(address):
                process.stdin.write(self._bitpool(board))
        self.store.save()
        await self._configure(address, self.live.get(address, {}).get('info'))
        await self.broadcast()

    def set_shortcuts(self, wanted: dict[str, tuple[str, str]]) -> None:
        """`wanted`: adapter -> (phone, speaker) that may play without the way through this computer (esp_shortcut.py)."""
        for address, process in self.processes.items():
            live = self.live.get(address, {})
            pair = wanted.get(live.get('adapter_id')) if (live.get('info') or {}).get('relay') else None
            if live.get('state') == 'connected' and self.shortcuts.get(address) != pair:
                self.shortcuts[address] = pair
                process.stdin.write(' '.join(('shortcut', *(pair or ()))).encode() + b'\n')

    @staticmethod
    def _bitpool(board: EspAdapter) -> bytes:
        return b'%d\n' % BITPOOL[board.quality]

    async def _configure(self, address: str, info: dict | None) -> None:
        """Sends the buffer when the board has another one. A failure is repeated by _watch()."""
        board = self.store.esp_adapters[address]
        if self.mock or not info or info.get('buffer_ms', board.buffer_ms) == board.buffer_ms:
            return
        wanted = board.buffer_ms
        try:
            await asyncio.to_thread(esp_protocol.configure, board.host, bytes.fromhex(board.key), wanted)
        except EspError:
            return
        info['buffer_ms'] = wanted
        if address in self.delays:
            self.delays[address] = (self.delays[address][0], wanted)

    async def remove(self, address: str) -> None:
        board = self.store.esp_adapters.pop(address)
        self.store.save()
        await self.stop_one(address)
        self.live.pop(address, None)
        self.delays.pop(address, None)
        for kept in (
            self.options,
            self.volumes,
            self.sound,
            self.judges,
            self.sound_history,
            self.shortcut_history,
            self.connections,
            self.link_changes,
            self.trials,
        ):
            kept.pop(address, None)
        self.changing.pop(address, None)
        released = True
        if not self.mock:
            try:
                await asyncio.to_thread(esp_protocol.release, board.host, bytes.fromhex(board.key))
            except EspError:  # off, or erased
                released = False
                self._keep_key(board.key)
        self.store.event(
            'info' if released else 'warning',
            'esp',
            'ESP32 removed'
            if released
            else 'ESP32 removed, but it did not answer, so it still belongs to this BT Audio',
            code='esp.removed' if released else 'esp.removed_offline',
            address=address,
        )
        await self._changed()

    # ------------------------------------------------------------------ new program over Wi-Fi

    def install(self, address: str) -> bool:
        """Starts the update; False = there is none, or it runs already."""
        info = self.live.get(address, {}).get('info') or {}
        if address in self.updates or address in self.changing or needs_cable(info) or not self.offer(info):
            return False
        task = self.updates[address] = asyncio.create_task(self._install(address, info))
        task.add_done_callback(lambda _: self.updates.pop(address, None))
        return True

    async def _install(self, address: str, info: dict) -> None:
        board, program = self.store.esp_adapters[address], self.catalog.program(build_of(info))
        version = program['version']
        self.store.event('info', 'esp', 'ESP32 update started', code='esp.updating', address=address, version=version)
        await self.stop_one(address)
        live = self.live[address] = {'state': 'updating', 'progress': 0, 'info': info}
        await self._changed()
        failed = None
        try:
            image = b'' if self.mock else await asyncio.to_thread((await self.catalog.file(program['app'])).read_bytes)
            transfer = asyncio.create_task(asyncio.to_thread(self._upload, board, image, live))
            while not transfer.done():
                shown = live['progress']
                await asyncio.wait([transfer], timeout=1)
                if live['progress'] != shown:
                    await self.broadcast()
            await transfer
            live.update(state='restarting', progress=None)
            await self.broadcast()
            now = {'version': version} if self.mock else await self._restarted(board)
            if not now:
                failed = 'no answer after the restart'
            elif now.get('version') != version:
                failed = 'the board went back to its previous program'
        except (EspError, CatalogError, OSError) as e:
            failed = str(e)
        self.store.event(
            'warning' if failed else 'info',
            'esp',
            'ESP32 not updated' if failed else 'ESP32 updated',
            code='esp.update_failed' if failed else 'esp.updated',
            address=address,
            version=version,
            **({'error': failed} if failed else {}),
        )
        if self.mock:
            self.live[address] = {'state': 'connected', 'adapter_id': 'hci2', 'info': {**info, 'version': version}}
            await self._changed()
        else:
            self.start_one(address)  # the board keeps the new program once we are connected

    def _upload(self, board: EspAdapter, image: bytes, live: dict) -> None:
        def progress(percent):
            live['progress'] = percent

        if self.mock:
            for percent in range(0, 101, 20):
                progress(percent)
                time.sleep(0.5)
            return
        esp_protocol.upload(board.host, bytes.fromhex(board.key), image, progress)

    async def _restarted(self, board: EspAdapter) -> dict | None:
        await asyncio.sleep(RESTART)
        end = time.monotonic() + RESTART_LIMIT
        while time.monotonic() < end:
            info = await self._find(board)
            if info and info['address']:  # the Wi-Fi board answers before it has written the other one
                return info
            await asyncio.sleep(0.1)
        return None

    # ------------------------------------------------------------------ another Wi-Fi

    async def change_wifi(self, address: str, ssid: str, password: str, later: bool) -> None:
        """Raises EspError. The board tries the network and returns to the old one when we do not connect to it there."""
        board = self.store.esp_adapters[address]
        if not self.mock:
            await asyncio.to_thread(
                esp_protocol.change_wifi, board.host, bytes.fromhex(board.key), ssid.encode(), password.encode(), later
            )
        if later:
            self.store.event('info', 'esp', 'ESP32: the other Wi-Fi is saved', code='esp.wifi_saved', address=address)
        else:
            self.changing[address] = time.monotonic()
            self.store.event('info', 'esp', 'ESP32 tries another Wi-Fi', code='esp.wifi_changing', address=address)
            if self.mock:
                asyncio.get_running_loop().call_later(3, self._wifi_result, address, {'wifi_change': 'ok'})
            else:
                await self.stop_one(address)  # its old connection would only be noticed as broken after 10 s
                self.live[address] = {'state': 'changing_wifi'}
                self.start_one(address)
        await self._changed()

    def _wifi_result(self, address: str, info: dict) -> None:
        """Tells how the change ended, once the board knows it."""
        since = self.changing.get(address)
        result = info.get('wifi_change')
        if since is None or (result in (None, '', 'trying', 'saved') and time.monotonic() - since < WIFI_LIMIT):
            return
        del self.changing[address]
        if result == 'ok':
            self.store.event('info', 'esp', 'ESP32 uses the new Wi-Fi', code='esp.wifi_changed', address=address)
        else:
            self.store.event(
                'warning',
                'esp',
                f'ESP32: the new Wi-Fi does not work ({result})',
                code={
                    'password': 'esp.wifi_password',
                    'not_found': 'esp.wifi_not_found',
                    'no_ip': 'esp.wifi_no_ip',
                    'no_host': 'esp.wifi_no_host',
                }.get(result, 'esp.wifi_failed'),
                address=address,
            )

    async def networks(self, address: str) -> list[dict]:
        """The Wi-Fi networks the board hears, the strongest first. Raises EspError."""
        if self.mock:
            return MOCK_NETWORKS
        board = self.store.esp_adapters[address]
        return await asyncio.to_thread(esp_protocol.networks, board.host, bytes.fromhex(board.key))

    async def logs(self, only: str | None = None) -> dict[str, str]:
        """What each board remembers, for the diagnostics."""
        out = {}
        for address, board in list(self.store.esp_adapters.items()):
            if only and address != only:
                continue
            info = self.live.get(address, {}).get('info')
            if self.mock or not info or needs_cable(info):
                continue
            try:
                out[address] = await asyncio.to_thread(esp_protocol.read_log, board.host, bytes.fromhex(board.key))
            except EspError as e:
                out[address] = f'({e})'
        return out

    # ------------------------------------------------------------------ bridge processes

    def start(self) -> None:
        self.catalog.start()
        for address, board in self.store.esp_adapters.items():
            board.label = board.label or self._free_name()
            self.start_one(address)
        if self.store.esp_expected:
            self.expecting = asyncio.create_task(self._expect())

    def start_one(self, address: str) -> None:
        if self.mock:
            self.live[address] = {'state': 'connected', 'adapter_id': 'hci2', 'info': MOCK_INFO}
            self.options[address] = checked_options([{**o, 'value': o['default']} for o in MOCK_OPTIONS])
        elif address not in self.tasks or self.tasks[address].done():
            self.tasks[address] = asyncio.create_task(self._run(address))

    async def stop(self) -> None:
        await self.catalog.stop()
        for task in [*self.updates.values(), *([self.expecting] if self.expecting else [])]:
            task.cancel()
        for address in list(self.tasks):
            await self.stop_one(address)

    async def stop_one(self, address: str) -> None:
        task = self.tasks.pop(address, None)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _changed(self) -> None:
        if self.on_change:
            await self.on_change()
        await self.broadcast()

    async def _run(self, address: str) -> None:
        failures, reported = 0, None
        while True:
            try:
                error, text, was_connected = await self._session(address)
            except Exception as e:  # the task must not die; reported below, once
                error, text, was_connected = 'failed', f'{type(e).__name__}: {e}', False
            self.live[address] = {
                'state': 'offline' if error in ('unreachable', 'lost', 'radio') else 'error',
                'error': error,
                'radio': text if error == 'radio' else None,
            }
            failures = 0 if was_connected else failures + 1
            if was_connected and address in self.trials:
                self.trials[address].disconnected()
            if address in self.changing:  # away for a moment is what we asked for
                self.live[address], failures = {'state': 'changing_wifi'}, 1
                self._wifi_result(address, {})
            elif error == 'radio' and failures < 3:
                pass  # after every start the board looks for the other one for a moment
            elif was_connected or error != reported:
                reported = error
                self.store.event(
                    'warning',
                    'esp',
                    f'ESP32 not connected: {error}',
                    code={'unreachable': 'esp.offline', 'lost': 'esp.offline', 'radio': 'esp.no_radio'}.get(
                        error, 'esp.failed'
                    ),
                    address=address,
                    host=self.store.esp_adapters[address].host,
                    error=text,
                )
            await self._changed()
            await asyncio.sleep(RETRY[min(failures, len(RETRY) - 1)])

    async def _find(self, board: EspAdapter) -> dict | None:
        """The board's answer. Its address in the network may have changed, so then the whole network is asked."""
        for hosts in ([board.host], None):
            for info in await asyncio.to_thread(esp_protocol.search, hosts):
                if info['address'] == board.address or (not info['address'] and board.name == info.get('name') != ''):
                    if info['ip'] != board.host:
                        board.host = info['ip']
                        self.store.save()
                    return info
        return None

    async def _session(self, address: str) -> tuple[str, str, bool]:
        """Runs the bridge until it ends: (error code, text, was connected)."""
        board = self.store.esp_adapters[address]
        self.live[address] = {
            **self.live.get(address, {}),
            'state': 'changing_wifi' if address in self.changing else 'connecting',
        }
        info = await self._find(board)
        if not info:
            return 'unreachable', 'no answer in the network', False
        if not info['address']:
            return 'radio', str(info.get('radio')), False
        if info.get('name', '') != board.name:
            board.name = info.get('name', '')
            self.store.save()
        self._wifi_result(address, info)
        await self._configure(address, info)
        process = await asyncio.create_subprocess_exec(
            *self.command,
            board.host,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        self.processes[address] = process
        self.shortcuts.pop(address, None)
        connected = False
        watch = None
        try:
            process.stdin.write(board.key.encode() + b'\n' + self._bitpool(board))
            await process.stdin.drain()
            error, text = 'failed', 'the bridge ended'
            while line := await process.stdout.readline():
                message = json.loads(line)
                if 'hci' in message:
                    connected = True
                    adapter_id = f'hci{message["hci"]}'
                    self.live[address] = {'state': 'connected', 'adapter_id': adapter_id, 'info': info}
                    # The number may have belonged to another board before.
                    self.delays = {
                        a: ('' if known == adapter_id else known, ms) for a, (known, ms) in self.delays.items()
                    }
                    self.delays[address] = (adapter_id, info.get('buffer_ms', 0))
                    self.store.event(
                        'info', 'esp', 'ESP32 connected', code='esp.connected', address=address, adapter=adapter_id
                    )
                    await self._changed()
                    watch = asyncio.create_task(self._watch(address, board))
                elif 'volume' in message:
                    self.volumes.setdefault(address, deque(maxlen=100)).append({'time': now_iso(), **message['volume']})
                    if adapter_id := self.live[address].get('adapter_id'):
                        self.on_volume(adapter_id, message['volume'])
                elif 'stream' in message:
                    merge(self.sound.setdefault(address, {}), message['stream'])
                elif 'network' in message:
                    self.live[address]['network'] = message['network']
                elif 'connection' in message:
                    kept = self.connections.setdefault(address, deque(maxlen=6))
                    kept.append({'time': now_iso(), **message['connection']})
                elif 'link' in message:
                    kept = self.link_changes.setdefault(address, deque(maxlen=200))
                    kept.append({'time': now_iso(), **message['link']})
                elif 'shortcut' in message:
                    self.live[address]['shortcut'] = message['shortcut']
                    history = self.shortcut_history.setdefault(address, deque(maxlen=30))
                    history.append({'time': now_iso(), **message['shortcut']})
                    await self.broadcast()
                else:
                    error, text = message['error'], message.get('text', '')
            return error, text, connected
        finally:
            if watch:
                watch.cancel()
            self.processes.pop(address, None)
            if process.returncode is None:
                process.kill()
            await process.wait()

    async def _read_options(self, address: str, board: EspAdapter, info: dict) -> None:
        self.options.pop(address, None)  # another program may have others
        if info.get('options'):
            try:
                self.options[address] = await self._options(board)
            except EspError:
                return  # asked again with the next answer of the board
            await self.broadcast()

    @staticmethod
    async def _options(board: EspAdapter, name: str = '', value: int = 0) -> list[dict]:
        options, confirm = await asyncio.to_thread(
            esp_protocol.options, board.host, bytes.fromhex(board.key), name, value
        )
        if confirm:  # with a value that cuts the board off it goes back by itself, unless we still reach it
            end = time.monotonic() + OPTION_LIMIT
            await asyncio.sleep(OPTION_WAIT)
            while True:
                try:
                    return await EspAdapters._options(board)
                except EspError:
                    if time.monotonic() > end:
                        raise
                    await asyncio.sleep(1)
        return checked_options(options)

    async def set_option(self, address: str, name: str, value: int) -> bool:
        """A setting of the radio. False: the board lost the connection with it and went back. Raises EspError."""
        if self.mock:
            options = [{**o, 'value': value} if o['id'] == name else o for o in self.options.get(address, [])]
        else:
            options = await self._options(self.store.esp_adapters[address], name, value)
        self.options[address] = options
        await self.broadcast()
        return any(o['id'] == name and o['value'] == value for o in options)

    async def _watch(self, address: str, board: EspAdapter) -> None:
        await self._read_options(address, board, self.live[address].get('info') or {})
        while True:
            await asyncio.sleep(INFO_EVERY)
            answers = await asyncio.to_thread(esp_protocol.search, [board.host])
            info = next((i for i in answers if i['address'] == address), None)
            if address not in self.live:
                continue
            before = self.live[address].get('info') or {}
            self._listen(address, board, before, info)
            if info:
                self.live[address]['info'] = info
                self._wifi_result(address, info)
                await self._configure(address, info)  # not there: it did not answer, or it restarted
                if address not in self.options:
                    await self._read_options(address, board, info)
                lost = info.get('dropped', 0) + info.get('lost_events', 0)
                lost_before = before.get('dropped', 0) + before.get('lost_events', 0)
                if lost > lost_before and not self.live[address].get('losses_reported'):
                    self.live[address]['losses_reported'] = True  # once per connection
                    self.store.event(
                        'warning',
                        'esp',
                        'The Wi-Fi of the ESP32 is too slow: sound was lost',
                        code='esp.sound_lost',
                        address=address,
                        count=lost - lost_before,
                    )
