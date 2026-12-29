"""The ESP32 boards, drawings and programs that the firmware repository publishes (index.json: tools/catalog.py there).

New firmware and new boards need no new version of BT Audio. What was downloaded once works without the internet.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from pathlib import Path

import aiohttp

PAGE = 'https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/'
# The same files for trials before they are published: `tools/esp.ps1 -Export` of the firmware repository, not in git.
LOCAL = Path(__file__).resolve().parents[1] / 'firmware'
FORMAT = 1
PROTOCOL = 2  # newest one we understand; older boards cannot be updated over Wi-Fi
AGE = 600  # s: an index this fresh is not asked for again
DAY = 24 * 3600
MAX_INDEX, MAX_FILE = 1_000_000, 4 * 1024 * 1024
ROLES = ('wifi', 'radio', 'single')
NAME = re.compile(r'[a-z0-9]+(-[a-z0-9]+)*')
FILE = re.compile(r'[\w-][\w.-]*(/[\w-][\w.-]*)*', re.ASCII)
VERSION = re.compile(r'\d{1,4}(\.\d{1,4}){1,3}', re.ASCII)

MOCK = {
    'boards': {
        'esp32s3-devkit-42': {
            'name': 'ESP32-S3 DevKit, 42 pins',
            'chip': 'esp32s3',
            'usb': ['uart', 'native'],
            'roles': ['wifi'],
            'tested': ['wifi'],
        },
        'xiao-esp32s3': {
            'name': 'Seeed Studio XIAO ESP32S3',
            'chip': 'esp32s3',
            'usb': ['native'],
            'roles': ['wifi'],
            'tested': [],
        },
        'esp32-devkit-30': {
            'name': 'ESP32 DevKit V1, 30 pins',
            'chip': 'esp32',
            'usb': ['uart'],
            'roles': list(ROLES),
            'tested': ['radio'],
            'looks': '30 pins, two rows of 15, no pin 0',
        },
        'esp32-devkitc': {
            'name': 'ESP32-DevKitC',
            'chip': 'esp32',
            'usb': ['uart'],
            'roles': list(ROLES),
            'tested': [],
            'boot': True,
        },
    },
    'programs': [
        {'build': b, 'chip': b.split('-')[0], 'version': '9.9.9', 'channel': 'stable', 'protocol': PROTOCOL}
        for b in ('esp32-single', 'esp32-wifi', 'esp32s3-wifi', 'esp32-radio')
    ],
    'options': {'bt_power': {'name': {'en': 'Bluetooth power', 'pl': 'Moc Bluetooth'}, 'hint': {}, 'values': {}}},
}
MOCK_DRAWING = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 120"><path d="M20 60h360" stroke="#1a73e8"/></svg>'
)


class CatalogError(RuntimeError):
    """`code`: offline, format (a newer BT Audio is needed) or damaged."""

    def __init__(self, code: str, text: str = ''):
        super().__init__(text or code)
        self.code = code


def number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split('.'))


def newer(version: str, than: str | None) -> bool:
    return bool(VERSION.fullmatch(than or '')) and number(version) > number(than)


def _file(part: dict) -> dict:
    file, digest, size = part['file'], part['sha256'], part['size']
    if not FILE.fullmatch(file) or not re.fullmatch('[0-9a-f]{64}', digest) or not 0 < int(size) <= MAX_FILE:
        raise ValueError(f'wrong file: {file}')
    return {'file': file, 'sha256': digest, 'size': int(size), **({'at': int(part['at'])} if 'at' in part else {})}


def _texts(texts) -> dict[str, str]:
    """Language -> text."""
    return {str(code)[:5]: str(text)[:400] for code, text in texts.items()}


def checked(index: dict) -> dict:
    """Only what we know, with the types we expect. Raises CatalogError."""
    if not isinstance(index, dict) or index.get('format') != FORMAT:
        raise CatalogError('format', 'the list of boards has another format')
    try:
        boards = {}
        for name, board in index['boards'].items():
            if not NAME.fullmatch(name):
                raise ValueError(f'wrong name of a board: {name}')
            boards[name] = {
                'name': str(board['name']),
                'looks': str(board.get('looks', '')),
                'chip': str(board['chip']),
                'usb': [str(x) for x in board.get('usb', [])],
                'memory': [str(x) for x in board.get('memory', [])],
                'roles': [r for r in ROLES if r in board['roles']],
                'tested': [r for r in ROLES if r in board['tested']],
                'boot': bool(board.get('boot')),
            }
        programs = []
        for p in index['programs']:
            if not NAME.fullmatch(p['build']) or not VERSION.fullmatch(p['version']):
                raise ValueError(f'wrong program: {p["build"]} {p["version"]}')
            programs.append(
                {
                    'build': p['build'],
                    'chip': str(p['chip']),
                    'version': p['version'],
                    'protocol': int(p['protocol']),
                    'channel': 'stable' if p['channel'] == 'stable' else 'beta',
                    'app': _file(p['app']),
                    'parts': [_file(x) for x in p['parts']],
                }
            )
        # Texts for the settings that the boards offer (esp_adapters.options); the boards know only the English name.
        options = {
            str(name): {
                'name': _texts(about['name']),
                'hint': _texts(about.get('hint', {})),
                'values': {str(value): _texts(texts) for value, texts in about.get('values', {}).items()},
            }
            for name, about in index.get('options', {}).items()
        }
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        raise CatalogError('damaged', f'the list of boards is damaged: {e}') from e
    return {'boards': boards, 'programs': programs, 'options': options}


def fitting(boards: dict, chip: str, native: bool, memory: str, tag: str) -> tuple[list[str], bool]:
    """The boards of the list that this can be, and whether that is certain. The web page does the same: site/board.js.

    `memory`: flash/PSRAM in MB, "in" before it = the flash is inside the chip; `tag`: the model a board was written as."""
    if boards.get(tag, {}).get('chip') == chip:
        return [tag], True
    kind = 'native' if native else 'uart'
    alike = [name for name, b in boards.items() if b['chip'] == chip and kind in b.get('usb', ())]
    exact = [
        name
        for name in alike
        if (memory in boards[name]['memory'] if boards[name].get('memory') else not memory.startswith('in'))
    ]
    return exact or alike, False


class EspCatalog:
    def __init__(self, store):
        self.store = store
        self.mock = os.getenv('BT_AUDIO_MOCK', 'false').lower() == 'true'
        self.folder = store.path.parent / 'esp'  # the index and the files we have used
        self.error = None
        self.asked = None  # time.monotonic() of the last try
        self.task = None
        self.lock = asyncio.Lock()
        self.index = {'boards': {}, 'programs': []}
        self.local = LOCAL if (LOCAL / 'index.json').is_file() else None
        if self.mock and not self.local:
            self.index = MOCK
            return
        try:
            self.index = checked(json.loads(((self.local or self.folder) / 'index.json').read_text('utf-8')))
        except (OSError, ValueError, CatalogError):
            pass  # nothing downloaded yet

    @property
    def fixed(self) -> bool:
        return self.mock or bool(self.local)

    # ------------------------------------------------------------------ the list

    def start(self) -> None:
        self.task = asyncio.create_task(self._daily())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _daily(self) -> None:
        """Nothing is asked for as long as nobody uses an ESP32."""
        while True:
            if self.store.esp_adapters:
                await self.refresh()
            await asyncio.sleep(DAY if self.store.esp_adapters and not self.error else 3600)

    async def refresh(self) -> None:
        """A failure leaves the list we have; `error` tells why."""
        async with self.lock:
            if self.fixed or (self.asked is not None and not self.error and time.monotonic() - self.asked < AGE):
                return
            self.asked = time.monotonic()
            try:
                data = await self._download('index.json', MAX_INDEX)
                try:
                    self.index = checked(json.loads(data))
                except ValueError as e:
                    raise CatalogError('damaged', str(e)) from e
                self.error = None
            except CatalogError as e:
                self.error = e.code
                return
            await asyncio.to_thread(self._keep, data)

    def _keep(self, data: bytes) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        wanted = {'index.json'} | {x['sha256'] for p in self.index['programs'] for x in (p['app'], *p['parts'])}
        for path in self.folder.iterdir():
            if path.name not in wanted:  # programs of older versions, and drawings: they may have changed
                path.unlink(missing_ok=True)
        self._write('index.json', data)

    def _write(self, name: str, data: bytes) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / f'{name}.tmp'
        temporary.write_bytes(data)
        return temporary.replace(self.folder / name)

    async def _download(self, file: str, limit: int) -> bytes:
        try:
            async with (
                aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60, connect=10)) as session,
                session.get(PAGE + file) as answer,
            ):
                if answer.status != 200:
                    raise CatalogError('offline', f'{file}: HTTP {answer.status}')
                data = await answer.content.read(limit + 1)
                while len(data) <= limit and (more := await answer.content.read(limit + 1 - len(data))):
                    data += more
        except (aiohttp.ClientError, TimeoutError, OSError) as e:
            raise CatalogError('offline', f'{file}: {e or type(e).__name__}') from e
        if len(data) > limit:
            raise CatalogError('damaged', f'{file} is too large')
        return data

    # ------------------------------------------------------------------ what it holds

    def public(self) -> dict:
        program = self.program('esp32-radio')
        return {
            'boards': self.index['boards'],
            'options': self.index.get('options', {}),
            'version': program and program['version'],
            'trial': bool(program) and program['channel'] == 'beta',
            'page': PAGE,
            'error': self.error if not self.index['boards'] or not program else None,
        }

    def program(self, build: str) -> dict | None:
        """The newest one we can talk to. Trial versions only for those who want them."""
        found = [
            p
            for p in self.index['programs']
            if p['build'] == build
            and p['protocol'] <= PROTOCOL
            and (p['channel'] == 'stable' or self.store.settings.esp_beta)
        ]
        return max(found, key=lambda p: number(p['version']), default=None)

    async def file(self, part: dict) -> Path:
        """A verified file of a program on our disk. Raises CatalogError."""
        path = self.local / part['file'] if self.local else self.folder / part['sha256']
        try:
            data = await asyncio.to_thread(path.read_bytes)
        except OSError:
            data = b''
        if hashlib.sha256(data).hexdigest() == part['sha256']:
            return path
        if self.local:
            raise CatalogError('damaged', f'{part["file"]} is damaged')
        data = await self._download(part['file'], part['size'])
        if hashlib.sha256(data).hexdigest() != part['sha256']:
            raise CatalogError('damaged', f'{part["file"]} is damaged')
        return await asyncio.to_thread(self._write, part['sha256'], data)

    async def drawing(self, board: str, radio: str = '') -> str:
        """SVG with the wires between two boards, or of one that works alone."""
        boards = self.index['boards']
        wanted = [(board, 'wifi'), (radio, 'radio')] if radio else [(board, 'single')]
        if any(role not in boards.get(name, {}).get('roles', ()) for name, role in wanted):
            raise CatalogError('damaged', 'no such boards')
        if self.mock and not self.local:
            return MOCK_DRAWING
        name = f'{board}--{radio}.svg' if radio else f'{board}.svg'
        path = self.local / 'wiring' / name if self.local else self.folder / name
        try:
            return await asyncio.to_thread(path.read_text, 'utf-8')
        except OSError:
            if self.local:
                raise CatalogError('damaged', f'{name} is missing') from None
        data = await self._download(f'wiring/{name}', MAX_INDEX)
        await asyncio.to_thread(self._write, name, data)
        return data.decode('utf-8', 'replace')
