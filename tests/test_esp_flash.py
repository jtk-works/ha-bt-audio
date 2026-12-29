"""An ESP32 on USB: which ports are touched, writing, Wi-Fi, the key, and how the board becomes an adapter."""

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest
import serial
from fastapi import HTTPException

from bluetooth_audio_agent import api_esp, context, esp_adapters, esp_catalog, esp_flash, status
from bluetooth_audio_agent.esp_flash import OTHER_RADIO, EspFlash, FlashError
from bluetooth_audio_agent.esp_protocol import board_tag
from test_esp_adapters import ADDRESS, Network, catalog, codes, until
from test_esp_adapters import esp as esp_fixture

NAME = 'bt-audio-3201'
WRITER = """
import json, sys
order = json.loads(sys.stdin.readline())
with open(sys.argv[1], 'a') as f: f.write(json.dumps(order) + '\\n')
for line in open(sys.argv[2]).read().splitlines(): print(line, flush=True)
"""
GOOD = ['{"chip": "ESP32-S3", "flash": "16MB"}', '{"step": "writing"}', '{"percent": 40}', '{"done": true}']
esp = esp_fixture


class Port:
    """serial.Serial with firmware/main/setup.c behind it."""

    board = None

    def __init__(self):
        self.port = self.data = None

    def open(self):
        self.board['opened'].append(self.port)
        self.data = b'I (12) boot: noise\n'

    def close(self):
        self.data = None

    def reset_input_buffer(self):
        pass

    def read(self, size):
        part, self.data = self.data[:size], self.data[size:]
        return part

    def write(self, line):
        b = self.board
        name, *rest = line.decode().split()
        b['lines'].append((name, *rest))
        info = {'name': NAME, 'address': b['address'], 'build': 'esp32s3-wifi'}
        if b['radio']:
            info['radio'] = b['radio'].pop(0) if len(b['radio']) > 1 else b['radio'][0]
        answer = {'ok': True}
        if name == '@info':
            answer = {'mode': b['mode'], 'wifi_saved': b['saved'], 'hotspot': 'BT-Audio-3201'}
            answer['info'] = info
        elif name == '@setup':
            b['mode'] = 'setup'
        elif name == '@normal':
            b['mode'] = 'normal'
        elif name == '@scan':
            heard = [('Dom', -70, 0), ('Dom', -50, 0), ('Goście ☕', -60, 1)]
            answer = {'networks': [{'ssid': s.encode().hex(), 'rssi': r, 'open': o} for s, r, o in heard]}
        elif name == '@wifi':
            answer = {'error': 'password'}
            if rest[1] in ('-', b'dobrehaslo'.hex()):
                b.update(mode='normal', saved=True)
                answer = {'ip': '10.0.0.5'}
        elif name == '@key':
            b['key'] = rest[0]
        self.data = f'I (99) wifi: cut off@{json.dumps(answer)}\n'.encode()


@pytest.fixture
def board(monkeypatch):
    b = {'mode': 'setup', 'saved': False, 'address': '', 'opened': [], 'lines': [], 'key': None, 'radio': []}
    monkeypatch.setattr(Port, 'board', b)
    monkeypatch.setattr(serial, 'Serial', Port)
    return b


@pytest.fixture
async def usb(store, esp, tmp_path, monkeypatch, board):
    folder = tmp_path / 'firmware'
    folder.mkdir()
    catalog(folder)
    monkeypatch.setattr(esp_catalog, 'LOCAL', folder)
    monkeypatch.setattr(esp_adapters, 'EXPECT_EVERY', (0.02, 0.02))
    esp.catalog = esp_catalog.EspCatalog(store)
    esp.catalog.mock = False
    u = EspFlash(store, esp.catalog, esp)
    u.mock = False
    u.plugged = {'esp|1': {'port': '/dev/ttyUSB1', 'name': 'CP2102N'}}
    u._ports = lambda: dict(u.plugged)
    u.orders, u.result = tmp_path / 'orders', tmp_path / 'result'
    u.result.write_text('\n'.join(GOOD))
    u.command = [sys.executable, '-c', WRITER, str(u.orders), str(u.result)]
    quick = asyncio.sleep
    monkeypatch.setattr(esp_flash.asyncio, 'sleep', lambda s: quick(min(s, 0.02)))
    yield u
    await u.stop()


async def plug_in(usb):
    here, usb.plugged = usb.plugged, {}
    await usb.open()
    usb.plugged = here


async def ended(usb):
    async with asyncio.timeout(10):
        await usb.task
    return usb.state


async def test_a_port_that_was_there_is_not_touched_without_a_confirmation(usb, board):
    usb.plugged['zigbee'] = {'port': '/dev/ttyUSB0', 'name': 'Itead Sonoff Zigbee 3.0 USB Dongle Plus V2'}
    await usb.open()
    assert [p['new'] for p in await usb.ports()] == [False, False]
    for job in (usb.write('/dev/ttyUSB1', 'wifi', 's3'), usb.set_up('/dev/ttyUSB1')):
        with pytest.raises(FlashError) as e:
            await job
        assert e.value.code == 'confirm'
    await refused(usb, '/dev/ttyUSB0')
    # Unplugged and plugged in again: the ESP32 is recognised, another radio is not.
    here, usb.plugged = usb.plugged, {}
    assert await usb.ports() == []
    usb.plugged = here
    assert {p['port']: (p['new'], p['other_radio']) for p in await usb.ports()} == {
        '/dev/ttyUSB1': (True, False),
        '/dev/ttyUSB0': (False, True),
    }
    assert not board['opened'] and not usb.orders.exists()
    with pytest.raises(FlashError) as e:
        await usb.write('/dev/ttyUSB7', 'wifi', 's3', confirmed=True)
    assert e.value.code == 'gone'


async def refused(usb, port):
    """Another radio: a confirmation does not help."""
    for job in (usb.write(port, 'wifi', 's3', confirmed=True), usb.set_up(port, confirmed=True)):
        with pytest.raises(FlashError) as e:
            await job
        assert e.value.code == 'radio'
    assert not usb.busy and not usb.orders.exists()


@pytest.mark.parametrize(
    'name',
    [
        # manufacturer and product; what Home Assistant looks for: homeassistant/generated/usb.py
        'Nabu Casa ZBT-2',
        'Nabu Casa ZWA-2',
        'Nabu Casa Home Assistant Connect ZBT-1',
        'Nabu Casa SkyConnect v1.0',
        'Itead Sonoff Zigbee 3.0 USB Dongle Plus V2',
        'SONOFF SONOFF Dongle Max CC2674P10',
        'SONOFF SONOFF Dongle Lite MG21',
        'SONOFF SONOFF ZWave Dongle',
        'dresden elektronik ConBee III',
        'SMLIGHT SMLIGHT SLZB-07',
        'Silicon Labs slae.sh cc2652rb stick',
        'TubesZB TubesZB-CC',
        'zigstar.com ZigStar LAN',
        'FTDI ZiGate',
        'Silicon Labs HubZ Smart Home Controller Z-Wave',
        'Silicon Labs BV 2010/10',
        'EnOcean GmbH EnOcean USB 300 DB',
        'Rainforest Automation, Inc. RFA-Z105-2 HW2.7.3 EMU-2 RAVEn',
    ],
)
def test_the_sticks_that_home_assistant_knows_are_other_radios(name):
    assert OTHER_RADIO.search(name)


@pytest.mark.parametrize(
    'name',
    [
        'Silicon Labs CP2102 USB to UART Bridge Controller',
        'Silicon Labs CP2102N USB to UART Bridge Controller',
        'QinHeng Electronics USB Serial',
        'USB Single Serial',
        'FTDI FT232R USB UART',
        'Espressif USB JTAG/serial debug unit',
        'CH340',
    ],
)
def test_the_usb_chips_of_boards_are_not_other_radios(name):
    assert not OTHER_RADIO.search(name)


async def test_a_stick_with_an_esp32_inside_is_not_opened(usb, board):
    # ESP32-S3 inside: esptool would find the right chip and write it.
    usb.plugged = {}
    await usb.open()
    usb.plugged = {'303a:831a|x|1': {'port': '/dev/ttyACM0', 'name': 'Nabu Casa ZBT-2'}}
    assert (await usb.public())['ports'][0] | {'port': ''} == {
        'port': '',
        'name': 'Nabu Casa ZBT-2',
        'new': False,
        'other_radio': True,
    }
    await refused(usb, '/dev/ttyACM0')

    # A name we have never heard of: not opened by itself, but it may be a board after another project.
    for number in ('4001', '831a'):
        usb.plugged = {f'303a:{number}|x|1': {'port': '/dev/ttyACM0', 'name': 'Somebody Something'}}
        shown = (await usb.public())['ports'][0]
        assert (shown['new'], shown['other_radio'], usb.state['step']) == (False, False, 'idle')
        with pytest.raises(FlashError) as e:
            await usb.write('/dev/ttyACM0', 'wifi', 's3')
        assert e.value.code == 'confirm'
    assert not usb.orders.exists() and not board['opened']

    usb.plugged = {'303a:1001|x|1': {'port': '/dev/ttyACM0', 'name': 'Espressif USB JTAG/serial debug unit'}}
    assert (await usb.public())['ports'][0]['new'] and usb.state['step'] == 'looking'


async def test_from_an_empty_board_to_an_adapter(usb, esp, store, board, monkeypatch):
    network = Network(monkeypatch)
    network.more = {'name': NAME, 'address': '', 'radio': 'wires', 'build': 'esp32s3-wifi'}
    await plug_in(usb)
    await usb.write('/dev/ttyUSB1', 'wifi', 's3', erase=True)
    state = await ended(usb)
    order = json.loads(usb.orders.read_text())
    assert (order['port'], order['chip'], order['erase'], order['baud']) == ('/dev/ttyUSB1', 'ESP32-S3', True, 460800)
    assert order['parts'][0][0] == 0x20000 and state['step'] == 'choose'
    assert order['tag'] == [0x1F000, board_tag('s3').hex()]
    assert state['networks'] == [
        {'ssid': 'Dom', 'rssi': -50, 'open': False},
        {'ssid': 'Goście ☕', 'rssi': -60, 'open': True},
    ]

    await usb.join('Dom', 'zlehaslo')
    assert (await ended(usb))['step'] == 'choose' and usb.state['error'] == 'wifi_password' and usb.state['networks']
    await usb.join('Dom', 'dobrehaslo')
    assert (await ended(usb))['step'] == 'done' and usb.console is None

    # The wires are missing: the panel sees it, and the board waits also after a restart of BT Audio.
    await until(lambda: esp.expected()[0]['radio'] == 'wires')
    assert not store.esp_adapters and store.esp_expected[NAME].key == board['key']
    assert NAME in type(store)(str(store.path), str(store.log)).esp_expected
    assert await esp.search() == []  # not offered for adding meanwhile
    network.more |= {'address': ADDRESS, 'radio': 'ready'}
    await until(lambda: ADDRESS in store.esp_adapters)
    adapter = store.esp_adapters[ADDRESS]
    assert (adapter.key, adapter.host, adapter.quality) == (board['key'], '10.0.0.5', 'high')
    assert not esp.expected() and 'claim' not in [c[0] for c in network.calls]  # the key went over the cable
    await until(lambda: esp.public()[0]['state'] == 'connected' and adapter.name == NAME)

    secrets = ('dobrehaslo', b'dobrehaslo'.hex(), board['key'])
    shown = store.log.read_text('utf-8') + str(esp.public()) + str(esp.expected()) + str(await usb.public())
    assert not [s for s in secrets if s in shown] and 'dobrehaslo' not in store.path.read_text('utf-8')


async def test_an_erased_board_takes_its_old_place(usb, esp, store, board, monkeypatch):
    network = Network(monkeypatch)
    network.more = {'name': NAME, 'build': 'esp32s3-wifi'}
    await esp.add('10.0.0.5')
    await until(lambda: store.esp_adapters[ADDRESS].name == NAME)
    key = store.esp_adapters[ADDRESS].key
    await plug_in(usb)
    await usb.write('/dev/ttyUSB1', 'wifi', 's3', erase=True)
    await ended(usb)
    await usb.join('Goście ☕', '')
    assert (await ended(usb))['step'] == 'done' and board['key'] == key
    assert not store.esp_expected and list(store.esp_adapters) == [ADDRESS]


async def test_a_board_of_another_bt_audio_gets_a_new_key(usb, esp, store, board, monkeypatch):
    network = Network(monkeypatch)
    network.more = {'name': NAME, 'build': 'esp32s3-wifi'}
    await esp.add('10.0.0.5')
    await until(lambda: store.esp_adapters[ADDRESS].name == NAME)
    store.esp_adapters[ADDRESS].name = 'renamed'  # known without the name it has now
    old = store.esp_adapters[ADDRESS].key
    board.update(mode='normal', saved=True)
    await plug_in(usb)
    await usb.write('/dev/ttyUSB1', 'wifi', 's3')
    assert (await ended(usb))['step'] == 'done'  # it knew its Wi-Fi
    assert '@scan' not in [line[0] for line in board['lines']]
    await until(lambda: not store.esp_expected)
    assert store.esp_adapters[ADDRESS].key == board['key'] != old


async def test_both_boards_are_written_in_one_go(usb, board, monkeypatch):
    shown, wait = [], esp_flash.asyncio.sleep

    async def look(seconds):
        shown.append((usb.state['step'], usb.state.get('radio')))
        await wait(seconds)

    monkeypatch.setattr(esp_flash.asyncio, 'sleep', look)
    board['radio'] = ['search', 'search', 'button', 'writing', 'ready']  # the first answer is the one of the start
    await plug_in(usb)
    await usb.write('/dev/ttyUSB1', 'wifi', 's3', radio='n4')
    assert (await ended(usb))['step'] == 'choose'
    assert [radio for step, radio in shown if step == 'radio'] == ['search', 'button', 'writing']


async def test_without_the_wires_wifi_is_set_up_all_the_same(usb, board, monkeypatch):
    monkeypatch.setitem(esp_flash.RADIO_WAIT, 'wires', 0.1)
    board['radio'] = ['wires']
    await plug_in(usb)
    await usb.write('/dev/ttyUSB1', 'wifi', 's3', radio='n4')
    assert (await ended(usb))['step'] == 'choose' and usb.state['networks']


async def test_the_bluetooth_board_is_only_written(usb, board):
    await plug_in(usb)
    await usb.write('/dev/ttyUSB1', 'radio', 'n4')
    assert (await ended(usb))['step'] == 'done' and not board['opened']
    assert json.loads(usb.orders.read_text())['chip'] == 'ESP32'


def seen(**more):
    return json.dumps({'done': True, 'chip': 'ESP32-S3', 'flash': '16MB', 'psram': 8, 'tag': 'ff' * 68, **more})


async def test_a_board_that_is_plugged_in_is_recognised_once(usb, board, store, monkeypatch):
    index = usb.catalog.index['boards']
    index['s3'].update(usb=['uart', 'native'], memory=[])
    index['zero'] = {**index['s3'], 'usb': ['native'], 'memory': ['in4/2']}
    index['n4'].update(usb=['uart'], memory=[])
    here, now = usb.plugged, [100.0]
    monkeypatch.setattr(esp_flash, 'time', SimpleNamespace(monotonic=lambda: now[0]))  # asyncio keeps the real one
    usb.result.write_text(seen(tag=board_tag('s3', 'n4').hex()))
    await usb.public()
    assert not usb.busy  # the window is closed
    await usb.open()
    await usb.public()
    assert not usb.busy  # it was there before
    usb.plugged = {}
    await usb.public()

    async def plugged():
        usb.plugged = here
        assert (await usb.public())['step'] == 'looking'
        await ended(usb)
        shown = await usb.public()
        assert not usb.busy and shown['step'] == 'idle'  # not again
        return shown['found']

    assert await plugged() == {'number': 1, 'boards': ['s3'], 'chip': 'ESP32-S3', 'certain': True, 'radio': 'n4'}
    order = json.loads(usb.orders.read_text())
    assert order['look'] == [0x1F000, 68] and 'parts' not in order and order['port'] == '/dev/ttyUSB1'
    usb.plugged = {}  # the USB of an ESP32-S3 goes away while it restarts
    await usb.public()
    usb.plugged = here
    await usb.public()
    assert not usb.busy

    async def next_board(text):
        usb.plugged = {}
        await usb.public()
        now[0] += 5
        await usb.public()
        usb.result.write_text(text)
        return await plugged()

    found = await next_board(seen(chip='ESP32', tag=''))
    assert (found['number'], found['boards'], found['certain']) == (2, ['n4'], False)
    here = {'303a:1001|x|1': {'port': '/dev/ttyACM0', 'name': 'USB JTAG'}}
    assert (await next_board(seen(flash='4MB', psram=2, inside=True)))['boards'] == ['zero']
    assert (await next_board(seen()))['boards'] == ['s3']
    assert (await next_board(seen(chip='ESP32-C3')))['chip'] == 'ESP32-C3' and not usb.state['found']['boards']
    assert (await next_board('{"error": "silent"}'))['chip'] == '' and 'esp.usb_failed' not in codes(store)
    here = {**here, 'esp|1': {'port': '/dev/ttyUSB1', 'name': 'CP2102N'}}
    usb.plugged = {}
    now[0] += 5
    await usb.public()
    now[0] += 5
    usb.plugged = here
    await usb.public()
    assert not usb.busy  # two at once: which one is meant?


async def test_failures_are_told(usb, store):
    await plug_in(usb)
    usb.result.write_text('{"error": "chip", "found": "ESP32"}')
    await usb.write('/dev/ttyUSB1', 'wifi', 's3')
    state = await ended(usb)
    assert (state['step'], state['error'], state['params']) == (
        'failed',
        'chip',
        {'found': 'ESP32', 'wanted': 'ESP32-S3'},
    )
    assert len(usb.orders.read_text().splitlines()) == 1 and codes(store)[-1] == 'esp.usb_failed'
    usb.result.write_text('{"percent": 30}\n{"error": "broken", "text": "x"}')
    await usb.write('/dev/ttyUSB1', 'wifi', 's3')
    assert (await ended(usb))['error'] == 'broken'
    assert [json.loads(x)['baud'] for x in usb.orders.read_text().splitlines()[1:]] == [460800, 115200]  # again, slower
    for wrong in (('radio', 's3'), ('wifi', 'nothing')):
        with pytest.raises(FlashError):
            await usb.write('/dev/ttyUSB1', *wrong)


async def test_a_closed_window_leaves_the_wifi_as_it_was(usb, board, monkeypatch):
    board.update(mode='normal', saved=True)
    await plug_in(usb)
    await usb.set_up('/dev/ttyUSB1')
    assert (await ended(usb))['step'] == 'choose' and board['mode'] == 'setup'
    monkeypatch.setattr(esp_flash, 'IDLE', -1)
    await usb.tick()
    assert board['mode'] == 'normal' and usb.console is None and usb.state == {'step': 'idle'}
    with pytest.raises(FlashError) as e:
        await usb.join('Dom', 'dobrehaslo')
    assert e.value.code == 'no_board'


async def test_through_the_api(monkeypatch):
    monkeypatch.setattr(context.store, 'esp_adapters', {})
    monkeypatch.setattr(context.store, 'esp_expected', {})
    shown = await api_esp.esp_catalog()
    s3 = next(k for k, b in shown['boards'].items() if b['chip'] == 'esp32s3')
    n4 = next(k for k, b in shown['boards'].items() if 'radio' in b['roles'])
    drawing = await api_esp.esp_wiring(s3, n4)
    assert drawing.media_type == 'image/svg+xml' and 'sandbox' in drawing.headers['content-security-policy']
    assert (await api_esp.esp_wiring(n4)).media_type == 'image/svg+xml'
    with pytest.raises(HTTPException) as e:
        await api_esp.esp_wiring(n4, s3)
    assert e.value.status_code == 404

    usb = context.esp_flash
    shown = await api_esp.open_usb()
    port = shown['ports'][0]['port']
    assert (shown['step'], shown['busy']) == ('looking', True)
    found = (await ended(usb))['found']
    assert found['chip'] == 'ESP32-S3' and s3 in found['boards'] and not found['certain']
    with pytest.raises(HTTPException) as e:
        await api_esp.usb_wifi(api_esp.EspWifi(ssid='Dom', password='haslohaslo'))
    assert (e.value.status_code, e.value.detail['code']) == (409, 'esp_usb_gone')
    await api_esp.write_usb(api_esp.UsbWrite(port=port, role='wifi', board=s3))
    with pytest.raises(HTTPException) as e:
        await api_esp.set_up_usb(api_esp.UsbPort(port=port))
    assert e.value.detail['code'] == 'esp_usb_busy'
    assert (await ended(usb))['step'] == 'choose'
    await api_esp.usb_wifi(api_esp.EspWifi(ssid='Dom', password='haslohaslo'))
    assert (await ended(usb))['step'] == 'done'
    (waiting,) = status.status()['esp_expected']
    assert waiting['name'] == NAME and 'key' not in waiting
    assert (await api_esp.close_usb())['step'] == 'idle'
    await api_esp.forget_expected_esp(NAME)
    assert not status.status()['esp_expected']
    context.esp.expecting.cancel()
