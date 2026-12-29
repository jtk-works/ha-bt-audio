"""ESP32 boards on a USB port of the Home Assistant computer: writing their program, their Wi-Fi, their key.

Opening a port resets what is behind it, and a Zigbee or Z-Wave stick has the same USB chips. So looking for boards only
reads /sys, and a port that was there before the window opened is used only after the user has confirmed it. A stick that
is known as another radio is never used: some have an ESP32-S3 inside, so looking at the chip would not save them.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time

from .esp_catalog import CatalogError, EspCatalog, fitting
from .esp_protocol import BOARD_AT, board_tag

CHIPS = {0x10C4: 'CP210x', 0x1A86: 'CH340', 0x0403: 'FTDI', 0x303A: 'Espressif'}  # USB vendors on ESP32 boards
# With the names from homeassistant/generated/usb.py.
OTHER_RADIO = re.compile(
    r'zig-?bee|zigstar|zigate|z-?wave|sonoff|skyconnect|nabu casa|zbt-?\d|zwa-?\d|conbee|raspbee|zbdongle|slzb|tubeszb|2652'
    r'|bv 2010/10|thread|enocean|rainforest|rflink|rfxcom',
    re.I,
)
NAMES = {'esp32': 'ESP32', 'esp32s3': 'ESP32-S3'}
BAUDS = (460800, 115200)
RADIO_WAIT = {'wires': 15, 'writing': 180}  # s, else 60: how long the Wi-Fi board may need for the other one
IDLE = 600  # s: a console nobody uses is closed
AWAY = 3  # s: a board that restarts is gone for a moment; one that was unplugged stays away longer
MOCK_PORT = {'port': '/dev/ttyUSB0', 'name': 'CP2102N USB to UART Bridge Controller', 'new': True, 'other_radio': False}
MOCK_RADIO = {'port': '/dev/ttyUSB1', 'name': 'Sonoff Zigbee 3.0 USB Dongle Plus V2', 'new': False, 'other_radio': True}


def foreign(device: str) -> bool:
    """The USB of an ESP32 with the program of another maker: a finished product, or a board after some project. Only
    303a:1001 is the USB that every ESP32-S3 has by itself."""
    return device.startswith('303a:') and not device.startswith('303a:1001|')


class FlashError(RuntimeError):
    """`code`: a key of the panel, settings `esp_flash.error_<code>`."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


class Console:
    """The commands of the board (firmware/main/setup.c). Blocking: called in a thread."""

    def __init__(self, find):
        self.find = find  # path of the port now: the USB of an ESP32-S3 goes away while it restarts
        self.serial = None

    def open(self, seconds: float = 12) -> None:
        import serial

        end = time.monotonic() + seconds
        while True:
            port = serial.Serial()
            port.port, port.baudrate, port.timeout, port.write_timeout = self.find() or '', 115200, 0.2, 5
            port.dtr = port.rts = False  # both set would keep the chip in reset
            try:
                port.open()
                self.serial = port
                return
            except (OSError, ValueError) as e:  # SerialException is an OSError
                if time.monotonic() > end:
                    raise FlashError('port') from e
                time.sleep(0.5)

    def close(self) -> None:
        if self.serial:
            self.serial.close()
        self.serial = None

    def command(self, line: str, seconds: float = 5) -> dict | None:
        """The answer, or None. `line` may hold a password or a key: it must not get into a log."""
        try:
            if not self.serial:
                self.open()
            self.serial.reset_input_buffer()
            self.serial.write(line.encode() + b'\n')
            end, data = time.monotonic() + seconds, b''
            while time.monotonic() < end:
                data += self.serial.read(512)
                *lines, data = data.split(b'\n')
                for found in lines:
                    at = found.find(b'@{')  # the rest of a line of the log may stand before it
                    if at >= 0:
                        try:
                            return json.loads(found[at + 1 :])
                        except ValueError:  # cut off by a restart
                            continue
        except OSError:
            self.close()
            time.sleep(0.3)
        return None

    def info(self, mode: str | None = None, seconds: float = 20) -> dict:
        """The answer to @info; with `mode` waits until the board has restarted into it."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            answer = self.command('@info', 1.5)
            if answer and isinstance(answer.get('info'), dict) and mode in (None, answer.get('mode')):
                return answer
        raise FlashError('no_answer')


class MockConsole:
    def __init__(self, networks):
        self.mode, self.networks = 'setup', networks
        self.radio = ['search', 'search', 'writing', 'writing', 'ready']

    def close(self):
        pass

    def command(self, line, seconds=5):
        name, *rest = line.split(' ')
        if name == '@scan':
            time.sleep(0.3)
            return {'networks': [{**n, 'ssid': n['ssid'].encode().hex()} for n in self.networks]}
        if name == '@wifi':
            time.sleep(0.3)
            if rest[1] == b'wrongpassword'.hex():
                return {'error': 'password'}
            self.mode = 'normal'
            return {'ip': '192.168.1.33'}
        return {'ok': True}

    def info(self, mode=None, seconds=20):
        info = {'name': 'bt-audio-3201', 'address': '', 'build': 'esp32s3-wifi', 'claimed': False}
        info['radio'] = self.radio.pop(0) if len(self.radio) > 1 else self.radio[0]
        return {'mode': self.mode, 'wifi_saved': False, 'info': info}


class EspFlash:
    """One board at a time. The panel asks for public() while its window is open."""

    def __init__(self, store, catalog: EspCatalog, esp):
        self.store, self.catalog, self.esp = store, catalog, esp
        self.mock = os.getenv('BT_AUDIO_MOCK', 'false').lower() == 'true'
        self.old: set[str] = set()  # ports that were there before the window opened
        self.ours: set[str] = set()  # ports where an ESP32 has answered us
        self.looked: dict[str, float] = {}  # ports we have looked at -> time.monotonic() when they were there last
        self.number = 0  # of the looks, so the panel uses every answer once
        self.watching = False  # the window is open
        self.task: asyncio.Task | None = None
        self.console = None
        self.used = 0.0  # time.monotonic() of the last sign of the panel
        self.info: dict = {}  # last answer of the board to @info
        self.state: dict = {'step': 'idle'}
        self.command = [sys.executable, '-m', 'bluetooth_audio_agent.esp_writer']

    # ------------------------------------------------------------------ ports

    @staticmethod
    def _ports() -> dict[str, dict]:
        """Identity of the device -> its port. Opens nothing."""
        from serial.tools import list_ports

        found = {}
        for p in list_ports.comports():
            if p.vid in CHIPS:
                name = ' '.join(x for x in (p.manufacturer, p.product) if x) or CHIPS[p.vid]
                found[f'{p.vid:04x}:{p.pid:04x}|{p.serial_number}|{p.location}'] = {'port': p.device, 'name': name}
        return found

    async def ports(self) -> list[dict]:
        if self.mock:
            return [MOCK_PORT, MOCK_RADIO]
        found = await asyncio.to_thread(self._ports)
        self.old &= set(found)  # unplugged: it counts as new when it comes back
        shown = []
        for key, p in found.items():
            radio = bool(OTHER_RADIO.search(p['name']))
            new = not radio and (key in self.ours or (key not in self.old and not foreign(key)))
            shown.append({**p, 'new': new, 'other_radio': radio})
        return shown

    async def _allowed(self, port: str, confirmed: bool) -> str:
        """Identity of the device on the port. Raises FlashError."""
        shown = next((p for p in await self.ports() if p['port'] == port), None)
        if not shown:
            raise FlashError('gone')
        if shown['other_radio']:
            raise FlashError('radio')
        if not shown['new'] and not confirmed:
            raise FlashError('confirm')
        if self.mock:
            return port
        return next(key for key, p in (await asyncio.to_thread(self._ports)).items() if p['port'] == port)

    # ------------------------------------------------------------------ the window of the panel

    @property
    def busy(self) -> bool:
        return bool(self.task) and not self.task.done()

    async def open(self) -> None:
        """What is plugged in now is not ours. A job that still runs goes on."""
        self.used = time.monotonic()
        self.watching = True
        if self.busy:
            return
        await self.close()
        self.watching = True
        if not self.mock:
            self.old = set(await asyncio.to_thread(self._ports))
        self.ours.clear()
        self.looked.clear()

    async def close(self) -> None:
        self.watching = False
        if self.busy:
            return  # half a program would leave the board without one
        if self.console:
            if self.state['step'] == 'choose' and self.info.get('wifi_saved'):
                await asyncio.to_thread(self.console.command, '@normal', 2)  # it keeps the Wi-Fi it has
            await self._close_console()
        self.state, self.info = {'step': 'idle'}, {}

    async def stop(self) -> None:
        if self.busy:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self._close_console()

    async def _close_console(self) -> None:
        if self.console:
            await asyncio.to_thread(self.console.close)
        self.console = None

    async def tick(self) -> None:
        """Called by the monitor: the window was closed together with the browser."""
        if self.console and not self.busy and time.monotonic() - self.used > IDLE:
            await self.close()

    async def public(self) -> dict:
        self.used = time.monotonic()
        ports = await self.ports()
        await self._look_at_new(ports)
        return {'ports': ports, 'busy': self.busy, **self.state}

    # ------------------------------------------------------------------ which board is it

    async def _look_at_new(self, ports: list[dict]) -> None:
        """A board that was plugged in while the window is open, before anything else is done with it."""
        now = time.monotonic()
        keys = {MOCK_PORT['port']: MOCK_PORT['port']} if self.mock else {}
        if not self.mock:
            keys = {p['port']: key for key, p in (await asyncio.to_thread(self._ports)).items()}
        self.looked = {
            key: now if key in keys.values() else seen
            for key, seen in self.looked.items()
            if key in keys.values() or now - seen < AWAY
        }
        new = [keys[p['port']] for p in ports if p['new'] and p['port'] in keys]
        # Two at once: it is not known which one the user means.
        if (
            self.watching
            and not self.busy
            and self.state['step'] == 'idle'
            and len(new) == 1
            and new[0] not in self.looked
        ):
            self.looked[new[0]] = now
            self._start(self._look(new[0]))
            self.state['step'] = 'looking'

    async def _look(self, device: str) -> None:
        await asyncio.sleep(0.2 if self.mock else 1)  # Linux needs a moment for a new port
        order = {'chips': list(NAMES.values()), 'look': [BOARD_AT, len(board_tag(''))]}
        try:
            if self.mock:
                seen = {'chip': 'ESP32-S3', 'flash': '16MB', 'psram': 8, 'tag': ''}
            else:
                async with asyncio.timeout(40):
                    seen = await self._process(device, order)
            if 'chip' not in seen:
                raise FlashError('silent')
            found = self._recognised(seen, device.startswith('303a:'))
        except (FlashError, TimeoutError, OSError, ValueError):
            found = {'boards': [], 'chip': '', 'certain': False, 'radio': ''}  # the user chooses, that is no failure
        else:
            self.ours.add(device)
        self.number += 1
        self.state = {'step': 'idle', 'found': {'number': self.number, **found}}

    def _recognised(self, seen: dict, native: bool) -> dict:
        boards = self.catalog.index['boards']
        chip = next((c for c, name in NAMES.items() if name == seen['chip']), '')
        tag = bytes.fromhex(seen.get('tag') or '')
        names = [tag[at : at + 32].split(b'\0')[0].decode('ascii', 'replace') for at in (4, 36)]
        mine, radio = names if tag.startswith(b'BTB1') else ('', '')
        memory = ''
        if chip == 'esp32s3':
            flash = str(seen.get('flash') or '').removesuffix('MB')
            memory = f'{"in" if seen.get("inside") else ""}{flash}/{seen.get("psram", 0)}'
        ids, certain = fitting(boards, chip, native, memory, mine) if chip else ([], False)
        paired = certain and 'radio' in boards.get(radio, {}).get('roles', ())
        return {'boards': ids, 'chip': str(seen['chip']), 'certain': certain, 'radio': radio if paired else ''}

    # ------------------------------------------------------------------ jobs

    def _start(self, job, **state) -> None:
        if self.busy:
            job.close()
            raise FlashError('busy')
        self.state = {'step': 'connecting', **state}
        self.task = asyncio.create_task(self._run(job))

    async def _run(self, job) -> None:
        try:
            await job
        except (FlashError, CatalogError) as e:
            self._failed(e.code if isinstance(e, FlashError) else 'download', getattr(e, 'params', {}))
        except Exception as e:  # the panel must not wait forever; without the text, which may hold what was sent
            self._failed('failed', {'text': type(e).__name__})
        if self.state['step'] != 'choose':
            await self._close_console()

    def _failed(self, code: str, params: dict) -> None:
        self.state = {**self.state, 'step': 'failed', 'error': code, 'params': params}
        self.store.event('warning', 'esp', f'ESP32 on USB: {code}', code='esp.usb_failed', error=code)

    async def write(
        self, port: str, role: str, board: str, erase=False, slow=False, confirmed=False, radio: str = ''
    ) -> None:
        """`role`: radio, wifi, or single; `radio`: the Bluetooth board chosen for this Wi-Fi board. Raises FlashError; how
        it goes on is in public()."""
        chosen = self.catalog.index['boards'].get(board)
        if not chosen or role not in chosen['roles']:
            raise FlashError('board')
        build = f'{chosen["chip"]}-{role}'
        program = self.catalog.program(build)
        if not program:
            raise FlashError('no_program')
        device = await self._allowed(port, confirmed)
        paired = role == 'wifi' and 'radio' in self.catalog.index['boards'].get(radio, {}).get('roles', ())
        tag = board_tag(board, radio if paired else '')
        self._start(self._write(device, role, program, tag, erase, slow), role=role)

    async def set_up(self, port: str, confirmed=False) -> None:
        """Only the Wi-Fi of a board that has the program."""
        device = await self._allowed(port, confirmed)
        self._start(self._set_up(device, written=False), role='wifi')

    async def _write(self, device: str, role: str, program: dict, tag: bytes, erase: bool, slow: bool) -> None:
        await self._close_console()
        if self.mock:
            for percent in range(0, 101, 10):
                self.state.update(step='writing', percent=percent)
                await asyncio.sleep(0.05)
        else:
            parts = [[p['at'], str(await self.catalog.file(p))] for p in program['parts']]
            for baud in BAUDS[1:] if slow else BAUDS:
                try:
                    await self._writer(device, program, parts, tag, baud, erase)
                    break
                except FlashError as e:
                    if e.code != 'broken' or baud == BAUDS[-1]:
                        raise
                    self.state.update(step='connecting', percent=None)
                    await asyncio.sleep(3)  # a weak cable: again, slower. The port needs a moment to come back
            self.ours.add(device)
        self.store.event(
            'info',
            'esp',
            'ESP32 written over USB',
            code='esp.usb_written',
            build=program['build'],
            version=program['version'],
        )
        if role == 'radio':
            self.state.update(step='done', percent=None)
        else:
            await self._set_up(device, written=True)

    async def _writer(self, device: str, program: dict, parts: list, tag: bytes, baud: int, erase: bool) -> None:
        order = {'chip': NAMES.get(program['chip'], '?'), 'baud': baud, 'erase': erase, 'parts': parts}
        order['tag'] = [BOARD_AT, tag.hex()]
        result = await self._process(device, order)
        if not result.get('done'):
            raise FlashError(result.get('error', 'broken'), found=result.get('found', ''), wanted=order['chip'])

    async def _process(self, device: str, order: dict) -> dict:
        """The last line of esp_writer.py."""
        port = (await asyncio.to_thread(self._ports)).get(device, {}).get('port')
        if not port:
            raise FlashError('gone')
        order = {'port': port, **order}
        process = await asyncio.create_subprocess_exec(
            *self.command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        result = {}
        try:
            process.stdin.write(json.dumps(order).encode() + b'\n')
            await process.stdin.drain()
            while line := await process.stdout.readline():
                result = json.loads(line)
                self.state.update({k: result[k] for k in ('step', 'percent') if k in result})
        finally:
            if process.returncode is None:
                process.kill()
            await process.wait()
        return result

    # ------------------------------------------------------------------ Wi-Fi and the key

    async def _set_up(self, device: str, written: bool) -> None:
        self.state = {'step': 'starting', 'role': self.state['role']}
        await self._close_console()
        self.console = (
            MockConsole(self.esp.mock_networks)
            if self.mock
            else Console(lambda: self._ports().get(device, {}).get('port'))
        )
        info = self.info = await asyncio.to_thread(self.console.info)
        self.ours.add(device)
        saved = bool(info.get('wifi_saved'))
        self.state['wifi_saved'] = saved
        if written and self.state['role'] == 'wifi':
            await self._radio()
        if written and saved and info.get('mode') == 'normal':
            await self._own()
        else:
            await self._search()

    async def _radio(self) -> None:
        """The board on the wires gets its program now. Without it Wi-Fi is set up all the same: the wires may come later."""
        start = time.monotonic()
        while True:
            radio = (await asyncio.to_thread(self.console.info))['info'].get('radio', 'ready')
            if radio == 'ready' or time.monotonic() - start > RADIO_WAIT.get(radio, 60):
                return
            self.state.update(step='radio', radio=radio)
            await asyncio.sleep(0.7)

    async def _search(self) -> None:
        self.state.update(step='scanning', error=None)
        if self.info.get('mode') != 'setup':
            await asyncio.to_thread(self.console.command, '@setup')
            await asyncio.sleep(1)
            self.info = {
                **await asyncio.to_thread(self.console.info, 'setup'),
                'wifi_saved': self.info.get('wifi_saved'),
            }
        for attempt in range(4):  # a board that has just started may be busy with a search of its own
            if attempt:
                await asyncio.sleep(2)
            answer = await asyncio.to_thread(self.console.command, '@scan', 40) or {}
            if answer.get('networks'):
                break
        best = {}
        for n in sorted(answer.get('networks', []), key=lambda n: -n['rssi']):
            ssid = bytes.fromhex(n['ssid']).decode('utf-8', 'replace')
            if '\ufffd' not in ssid:  # it could not be sent back as it is
                best.setdefault(ssid, {'ssid': ssid, 'rssi': n['rssi'], 'open': bool(n['open'])})
        self.state.update(step='choose', networks=list(best.values()))

    def _choosing(self) -> dict:
        if self.state['step'] != 'choose' or not self.console:
            raise FlashError('no_board')
        return {k: v for k, v in self.state.items() if k in ('role', 'networks', 'wifi_saved')}

    async def search_again(self) -> None:
        state = self._choosing()
        self._start(self._search(), **state)

    async def keep_wifi(self) -> None:
        state = self._choosing()
        self._start(self._keep(), **state)

    async def _keep(self) -> None:
        await asyncio.to_thread(self.console.command, '@normal')
        await self._own()

    async def join(self, ssid: str, password: str) -> None:
        state = self._choosing()
        self._start(self._join(ssid, password), **state)

    async def _join(self, ssid: str, password: str) -> None:
        self.state['step'] = 'joining'
        line = f'@wifi {ssid.encode().hex()} {password.encode().hex() or "-"}'
        answer = await asyncio.to_thread(self.console.command, line, 90) or {}
        if not answer.get('ip'):
            error = answer.get('error')
            known = error in ('password', 'not_found', 'no_ip')
            self.state.update(step='choose', error=f'wifi_{error}' if known else 'wifi_failed')
            return
        await self._own(str(answer['ip']))

    async def _own(self, ip: str = '') -> None:
        """The key goes over the cable, so nobody in the network sees it. The rest is up to EspAdapters.expect()."""
        self.state.update(step='saving', error=None)
        await asyncio.sleep(0 if self.mock else 1)
        info = (await asyncio.to_thread(self.console.info, 'normal'))['info']
        key = self.esp.key_for(info)
        answer = await asyncio.to_thread(self.console.command, f'@key {key}') or {}
        if not answer.get('ok'):
            raise FlashError('no_answer')
        self.esp.expect(info, ip, key)
        self.state.update(step='done', board=str(info.get('name', '')), ip=ip, networks=None)
