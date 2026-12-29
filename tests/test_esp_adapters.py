"""ESP32 boards in the add-on: adding, removing, the supervised bridge, and the key that must not get out."""

import asyncio
import hashlib
import json
import sys

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import (
    adapters,
    api_esp,
    api_settings,
    context,
    esp_adapters,
    esp_catalog,
    main,
    monitor,
    status,
)
from bluetooth_audio_agent.esp_adapters import EspAdapters
from bluetooth_audio_agent.esp_protocol import EspError
from bluetooth_audio_agent.naming import BOARD_NAMES, board_name
from bluetooth_audio_agent.state import StateStore

ADDRESS = 'AA:BB:CC:00:32:01'
BRIDGE = """
import sys, time
print('{"hci": 2}' if sys.stdin.readline().strip() else '', flush=True)
print('{"volume": {"what": "set", "value": 64}}', flush=True)
time.sleep(float(sys.argv[1]))
print('{"error": "lost", "text": "closed"}', flush=True)
"""


class Network:
    """In the place of esp_protocol: one board at `ip`."""

    def __init__(self, monkeypatch, ip='10.0.0.5'):
        self.ip, self.claimed, self.calls, self.fail_claims = ip, False, [], 0
        self.buffer_ms = None  # None = firmware 0.1.0
        self.more = {}
        monkeypatch.setattr(esp_adapters.esp_protocol, 'configure', self.configure)
        monkeypatch.setattr(esp_adapters.esp_protocol, 'search', self.search)
        monkeypatch.setattr(esp_adapters.esp_protocol, 'claim', self.claim)
        monkeypatch.setattr(
            esp_adapters.esp_protocol, 'release', lambda host, key: self.calls.append(('release', host))
        )

    def search(self, hosts=None, timeout=2):
        self.calls.append(('search', hosts))
        if not self.ip or (hosts and self.ip not in hosts):
            return []
        info = {'address': ADDRESS, 'ip': self.ip, 'claimed': self.claimed, 'version': '1', 'rssi': -60, **self.more}
        return [info if self.buffer_ms is None else {**info, 'buffer_ms': self.buffer_ms}]

    def configure(self, host, key, buffer_ms):
        self.calls.append(('configure', buffer_ms))
        self.buffer_ms = buffer_ms

    def claim(self, host, key):
        self.calls.append(('claim', host, key))
        if self.fail_claims:
            self.fail_claims -= 1
            raise EspError('unreachable')


@pytest.fixture
def network(monkeypatch):
    return Network(monkeypatch)


@pytest.fixture
async def esp(store, monkeypatch, request):
    if 'firmware' in request.fixturenames:
        request.getfixturevalue('firmware')

    async def nothing():
        pass

    monkeypatch.setattr(esp_adapters, 'RETRY', (0.01,))
    e = EspAdapters(store, nothing)
    e.mock, e.command = False, [sys.executable, '-c', BRIDGE, '30']
    yield e
    await e.stop()


async def until(condition, seconds=10):
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


def codes(store):
    return [e.code for e in store.events]


async def test_added_board_becomes_an_adapter_and_survives_a_restart(esp, store, network):
    changes = []

    async def changed():
        changes.append(esp.public()[0]['adapter_id'])

    esp.on_change = changed
    network.fail_claims = 1  # the answer to the first claim got lost: repeated with the same key
    await esp.add('10.0.0.5')
    claims = [c for c in network.calls if c[0] == 'claim']
    assert len(claims) == 2 and claims[0] == claims[1]
    await until(lambda: esp.public()[0]['state'] == 'connected' and changes)
    assert esp.public()[0] | {'version': '1', 'adapter_id': 'hci2', 'wifi_dbm': -60, 'dropped': 0} == esp.public()[0]
    assert changes == ['hci2'] and codes(store) == ['esp.added', 'esp.connected']
    await until(lambda: esp.diagnostics()[0]['volume_messages'])
    assert esp.diagnostics()[0]['volume_messages'][0]['value'] == 64 and 'volume_messages' not in esp.public()[0]

    again = StateStore(str(store.path), str(store.log))
    assert again.esp_adapters[ADDRESS].key == claims[0][2].hex()


async def test_every_board_gets_a_name_of_its_own(esp, store, network):
    store.settings.adapter_names = {'00:11:22:33:44:55': 'luna'}  # a name the user gave comes first
    await esp.add('10.0.0.5')
    assert esp.public()[0]['label'] == 'Atlas ESP32 Wi-Fi'
    assert StateStore(str(store.path), str(store.log)).esp_adapters[ADDRESS].label == 'Atlas'
    store.esp_adapters[ADDRESS].label = ''  # added before there were names
    esp.start()
    await esp.stop()
    assert store.esp_adapters[ADDRESS].label == 'Atlas'


def test_names_of_boards():
    names = []
    for _ in range(53):
        names.append(board_name(names))
    assert names[:50] == list(BOARD_NAMES) and names[50:] == ['51', '52', '53']
    assert len({n.casefold() for n in BOARD_NAMES}) == 50 and all(n.isascii() and len(n) < 9 for n in BOARD_NAMES)
    assert board_name(names[1:]) == names[0]


async def test_two_boards_start_with_high_quality(esp, store, network, monkeypatch):
    await esp.add('10.0.0.5')
    assert store.esp_adapters[ADDRESS].quality == 'medium' and not esp.public()[0]['two_boards']
    await esp.remove(ADDRESS)
    search = network.search
    info = {'build': 'esp32-wifi', 'chip': 'esp32'}
    monkeypatch.setattr(esp_adapters.esp_protocol, 'search', lambda *a, **k: [{**b, **info} for b in search(*a, **k)])
    await esp.add('10.0.0.5')
    assert store.esp_adapters[ADDRESS].quality == 'high'
    await until(lambda: esp.public()[0]['two_boards'])


def test_buffer_is_known_while_another_adapter_has_the_number(esp):
    esp.delays = {ADDRESS: ('', 200)}
    assert esp.delay(ADDRESS.replace(':', '_')) == 200 and esp.delay('hci2') == 0


async def test_search_leaves_out_our_own_boards(esp, network):
    assert [b['host'] for b in await esp.search()] == ['10.0.0.5']
    await esp.add('10.0.0.5')
    assert await esp.search() == []


async def test_bridge_is_restarted_and_a_new_network_address_is_found(esp, store, network):
    esp.command[-1] = '0.1'
    await esp.add('10.0.0.5')
    await until(lambda: 'esp.offline' in codes(store))
    network.ip = '10.0.0.77'
    await until(lambda: store.esp_adapters[ADDRESS].host == '10.0.0.77' and codes(store).count('esp.connected') >= 2)


async def test_a_board_that_stays_away_is_reported_once(esp, store, network):
    await esp.add('10.0.0.5')
    await until(lambda: 'esp.connected' in codes(store))
    network.ip = None
    esp.processes[ADDRESS].kill()
    await until(lambda: len([c for c in network.calls if c == ('search', None)]) > 5)
    assert codes(store).count('esp.offline') <= 2  # the lost connection, then "does not answer"
    assert esp.public()[0]['state'] in ('offline', 'connecting')


async def test_a_missing_bluetooth_board_is_told(esp, store, network):
    network.more = {'name': 'bt-audio-3201'}
    await esp.add('10.0.0.5')
    await until(lambda: store.esp_adapters[ADDRESS].name == 'bt-audio-3201')
    network.more |= {'address': '', 'radio': 'wires'}  # the Wi-Fi board answers, but it has no address to show
    esp.processes[ADDRESS].kill()
    await until(lambda: 'esp.no_radio' in codes(store))
    await until(lambda: esp.public()[0]['radio'] == 'wires')
    await until(lambda: esp.public()[0]['state'] == 'offline')  # between two tries it is 'connecting'
    assert await esp.search() == []
    del network.more['address'], network.more['radio']
    await until(lambda: esp.public()[0]['state'] == 'connected' and not esp.public()[0]['radio'])
    network.more['name'], network.more['address'] = 'bt-audio-77', ''  # somebody else's board without its wires
    assert [(b['address'], b['radio']) for b in await esp.search()] == [('', 'search')]


async def test_remove_releases_the_board_and_stops_the_bridge(esp, store, network):
    await esp.add('10.0.0.5')
    await until(lambda: ADDRESS in esp.processes and esp.public()[0]['state'] == 'connected')
    process = esp.processes[ADDRESS]
    await esp.remove(ADDRESS)
    assert process.returncode is not None and ('release', '10.0.0.5') in network.calls
    assert not store.esp_adapters and not esp.public() and not esp.tasks


async def test_a_board_removed_while_it_was_off_can_be_added_again(esp, store, network, monkeypatch):
    def refuse(host, key):
        raise EspError('unreachable')

    def read_log(host, key):
        if key.hex() != on_board:
            raise EspError('bad_key')
        return ''

    monkeypatch.setattr(esp_adapters.esp_protocol, 'read_log', read_log)
    await esp.add('10.0.0.5')
    on_board = store.esp_adapters[ADDRESS].key
    monkeypatch.setattr(esp_adapters.esp_protocol, 'release', refuse)
    await esp.remove(ADDRESS)
    assert codes(store)[-1] == 'esp.removed_offline'
    assert type(store)(str(store.path), str(store.log)).esp_old_keys == [on_board]

    network.claimed = True
    esp._keep_key('77' * 32)  # of yet another board
    assert [b['claimed'] for b in await esp.search()] == [False]
    claims = len([c for c in network.calls if c[0] == 'claim'])
    await esp.add('10.0.0.5')
    assert store.esp_adapters[ADDRESS].key == on_board and store.esp_old_keys == ['77' * 32]
    assert len([c for c in network.calls if c[0] == 'claim']) == claims

    await esp.remove(ADDRESS)
    on_board = '55' * 32  # somebody else's by now
    assert [b['claimed'] for b in await esp.search()] == [True]


async def test_key_never_leaves_through_the_api(monkeypatch):
    s = context.store
    monkeypatch.setattr(s, 'esp_adapters', {})
    found = (await api_esp.search_esp())['found']
    await api_esp.add_esp(api_esp.EspAdd(host=found[0]['host']))
    (board,) = s.esp_adapters.values()
    assert len(board.key) == 64
    for out in (status.status(), await main.bundle(), await api_settings.export_config()):
        assert board.key not in str(out)
    assert status.status()['esp_adapters'][0]['state'] == 'connected'
    await api_esp.remove_esp(board.address.lower())
    with pytest.raises(HTTPException) as e:
        await api_esp.remove_esp(board.address)
    assert e.value.detail['code'] == 'esp_not_found'


async def test_claimed_by_another_and_not_there(monkeypatch):
    for code, status_code, api_code in (('claimed', 409, 'esp_claimed'), ('unreachable', 502, 'esp_unreachable')):

        async def refuse(host, code=code):
            raise EspError(code)

        monkeypatch.setattr(context.esp, 'add', refuse)
        with pytest.raises(HTTPException) as e:
            await api_esp.add_esp(api_esp.EspAdd(host='10.0.0.5'))
        assert (e.value.status_code, e.value.detail['code']) == (status_code, api_code)


async def test_new_adapter_is_switched_on(monkeypatch):
    seen, rounds = context.store.adapters, []

    async def refresh():
        rounds.append(1)
        found = {} if len(rounds) < 2 else {'hci2': type('A', (), {'powered': len(rounds) > 2})}
        monkeypatch.setattr(context.store, 'adapters', {**seen, **found})

    async def power_on(adapter_id):
        rounds.append(adapter_id)

    async def no_wait(_):
        pass

    monkeypatch.setattr(adapters, 'refresh_adapters', refresh)
    monkeypatch.setattr(context.bluez, 'power_on', power_on)
    monkeypatch.setattr(adapters.asyncio, 'sleep', no_wait)
    monkeypatch.setattr(context.esp, 'live', {ADDRESS: {'state': 'connected', 'adapter_id': 'hci2'}})
    await adapters.esp_adapters_changed()
    assert rounds == [1, 1, 'hci2', 1]


async def test_buffer_and_quality(esp, store, network, monkeypatch):
    monkeypatch.setattr(esp_adapters, 'INFO_EVERY', 0.05)
    esp.command[2] = (
        'import sys; key = sys.stdin.readline(); print(\'{"hci": 2}\', flush=True)\n'
        'for line in sys.stdin:\n with open(sys.argv[1], "a") as f: f.write(line)'
    )
    seen = store.path.parent / 'bitpool.txt'
    esp.command[-1] = str(seen)
    network.buffer_ms = 0
    await esp.add('10.0.0.5')
    await until(lambda: esp.public()[0]['state'] == 'connected')
    assert network.buffer_ms == esp.delay('hci2') == 200 and esp.delay('hci0') == 0 and esp.delay(None) == 0

    await esp.update(ADDRESS, buffer_ms=300, quality='high')
    assert network.buffer_ms == esp.delay('hci2') == 300
    await until(lambda: seen.exists() and seen.read_text().split() == ['35', '0'])
    board = StateStore(str(store.path), str(store.log)).esp_adapters[ADDRESS]
    assert (board.buffer_ms, board.quality) == (300, 'high')

    network.buffer_ms = 0  # the board restarted: it gets the buffer again
    await until(lambda: network.buffer_ms == 300)
    await esp.remove(ADDRESS)
    assert esp.delay('hci2') == 0


async def test_a_board_is_told_which_music_may_go_the_short_way(esp, store, network):
    esp.command[2] = (
        'import sys; key = sys.stdin.readline(); print(\'{"hci": 2}\', flush=True)\n'
        'for line in sys.stdin:\n with open(sys.argv[1], "a") as f: f.write(line)\n'
        ' if "shortcut" in line: print(\'{"shortcut": {"on": %s, "reason": null}}\' % str(" " in line).lower(), flush=True)'
    )
    seen = store.path.parent / 'told.txt'
    esp.command[-1] = str(seen)
    network.more = {'relay': True}
    await esp.add('10.0.0.5')
    await until(lambda: esp.public()[0]['state'] == 'connected')
    assert not esp.public()[0]['shortcut']
    for _ in range(3):  # told once
        esp.set_shortcuts({'hci2': (ADDRESS, 'AA:BB'), 'hci1': ('1', '2')})
    await until(lambda: esp.public()[0]['shortcut'])
    assert esp.diagnostics()[0]['shortcut'] == {'on': True, 'reason': None}
    assert esp.diagnostics()[0]['shortcut_history'][-1]['on']
    esp.set_shortcuts({})
    await until(lambda: not esp.public()[0]['shortcut'])
    assert seen.read_text().splitlines()[1:] == [f'shortcut {ADDRESS} AA:BB', 'shortcut']
    esp.live[ADDRESS]['info'] = {}  # firmware that cannot, or two boards
    esp.set_shortcuts({'hci2': (ADDRESS, 'AA:BB')})
    assert esp.shortcuts[ADDRESS] is None


def catalog(folder, version='9.8.7', builds=('esp32-single', 'esp32s3-wifi', 'esp32-radio'), **more):
    """What `tools/catalog.py site` writes."""
    programs = []
    for build in builds:
        path = folder / 'programs' / version / build
        path.mkdir(parents=True, exist_ok=True)
        data = f'{version} {build}'.encode()
        (path / 'program.bin').write_bytes(data)
        part = {'file': f'programs/{version}/{build}/program.bin', 'size': len(data)}
        part['sha256'] = hashlib.sha256(data).hexdigest()
        program = {'build': build, 'chip': build.split('-')[0], 'version': version, 'channel': 'stable', 'protocol': 2}
        programs.append({**program, 'app': part, 'parts': [{**part, 'at': 0x20000}], **more})
    board = {'name': 'S3', 'chip': 'esp32s3', 'roles': ['wifi'], 'tested': []}
    radio = {'name': 'N4', 'chip': 'esp32', 'roles': ['radio', 'single'], 'tested': ['radio']}
    index = {'format': 1, 'boards': {'s3': board, 'n4': radio}, 'programs': programs}
    (folder / 'index.json').write_text(json.dumps(index), 'utf-8')
    return index


@pytest.fixture
def firmware(tmp_path, monkeypatch):
    """Programs of version 9.8.7 for every board."""
    folder = tmp_path / 'firmware'
    folder.mkdir()
    catalog(folder)
    monkeypatch.setattr(esp_catalog, 'LOCAL', folder)


def test_only_an_older_board_of_the_same_kind_is_offered_an_update(firmware, store):
    offer, newer = EspAdapters(store, None).offer, esp_catalog.newer
    assert offer({'chip': 'esp32s3', 'version': '0.3.0'}) == '9.8.7' and offer({'version': '0.1.0'}) == '9.8.7'
    assert not offer({'build': 'esp32s3-wifi', 'version': '9.8.7'}) and not offer({'version': '99.0.0'})
    assert not offer({'build': 'esp32-wifi', 'chip': 'esp32', 'version': '0.1.0'}) and not offer({'version': 'x'})
    assert newer('0.10.0', '0.9.1') and not newer('0.9.1', '0.10.0')


async def test_old_firmware_gets_no_settings(esp, network, firmware):
    network.more['version'] = '0.1.0'
    await esp.add('10.0.0.5')
    await until(lambda: esp.public()[0]['state'] == 'connected')
    await esp.update(ADDRESS, buffer_ms=300)
    assert esp.public()[0]['needs_cable'] and esp.public()[0]['new_version'] and esp.delay('hci2') == 0
    assert not esp.install(ADDRESS)
    assert 'configure' not in [c[0] for c in network.calls]


@pytest.fixture
async def updatable(esp, network, monkeypatch, firmware):
    monkeypatch.setattr(esp_adapters, 'RESTART', 0)
    monkeypatch.setattr(esp_adapters, 'RESTART_LIMIT', 0.3)
    network.buffer_ms = 200
    network.more = {'protocol': 2, 'version': '0.0.1', 'build': 'esp32s3-wifi'}
    await esp.add('10.0.0.5')
    await until(lambda: esp.public()[0]['state'] == 'connected')
    return esp


async def test_update_over_wifi(updatable, store, network, monkeypatch):
    version, image = '9.8.7', b'9.8.7 esp32s3-wifi'
    states = []

    def upload(host, key, program, progress):
        assert (host, key, program) == ('10.0.0.5', bytes.fromhex(store.esp_adapters[ADDRESS].key), image)
        assert ADDRESS not in updatable.processes  # the bridge has let the board go
        progress(50)
        states.append(updatable.public()[0])
        network.more['version'] = version

    monkeypatch.setattr(esp_adapters.esp_protocol, 'upload', upload, raising=False)
    assert updatable.public()[0]['new_version'] == version
    assert updatable.install(ADDRESS) and not updatable.install(ADDRESS)  # a second click
    await until(lambda: codes(store)[-1] == 'esp.connected' and 'esp.updated' in codes(store))
    assert (states[0]['state'], states[0]['progress']) == ('updating', 50)
    shown = updatable.public()[0]
    assert (shown['version'], shown['new_version'], shown['progress']) == (version, None, None)
    assert not updatable.updates and not updatable.install(ADDRESS)


@pytest.mark.parametrize('failure', ['refused', 'went back', 'silent'])
async def test_failed_update_leaves_a_working_adapter(updatable, store, network, monkeypatch, failure):
    def upload(host, key, program, progress):
        if failure == 'refused':
            raise EspError('update', 'damaged on the way')
        network.ip = None if failure == 'silent' else network.ip

    monkeypatch.setattr(esp_adapters.esp_protocol, 'upload', upload, raising=False)
    assert updatable.install(ADDRESS)
    await until(lambda: 'esp.update_failed' in codes(store))
    network.ip = '10.0.0.5'
    await until(lambda: updatable.public()[0]['state'] == 'connected')
    assert updatable.public()[0]['new_version'] and 'esp.updated' not in codes(store)


async def test_update_through_the_api(monkeypatch, firmware):
    monkeypatch.setattr(context.store, 'esp_adapters', {})
    monkeypatch.setattr(esp_adapters.time, 'sleep', lambda seconds: None)
    await api_esp.add_esp(api_esp.EspAdd(host='192.168.1.32'))
    (address,) = context.store.esp_adapters
    await api_esp.install_esp(address.lower())
    with pytest.raises(HTTPException) as e:
        await api_esp.remove_esp(address)
    assert e.value.detail['code'] == 'esp_updating'
    await until(lambda: not context.esp.updates)
    assert context.esp.public()[0]['new_version'] is None
    with pytest.raises(HTTPException) as e:
        await api_esp.install_esp(address)
    assert e.value.detail['code'] == 'esp_no_update'
    with pytest.raises(HTTPException):
        await api_esp.install_esp('AA:AA:AA:AA:AA:AA')


@pytest.fixture
async def changeable(esp, store, network, monkeypatch):
    orders = []
    monkeypatch.setattr(esp_adapters.esp_protocol, 'change_wifi', lambda *order: orders.append(order), raising=False)
    monkeypatch.setattr(esp_adapters, 'INFO_EVERY', 0.05)
    network.buffer_ms, network.more = 200, {'protocol': 2, 'version': '0.5.0'}
    await esp.add('10.0.0.5')
    await until(lambda: esp.public()[0]['state'] == 'connected')
    esp.orders = orders
    return esp


async def test_the_board_changes_its_wifi(changeable, store, network):
    network.ip, network.more['wifi_change'] = None, 'trying'
    await changeable.change_wifi(ADDRESS, 'Dom ☕', 'tajnehaslo', False)
    assert changeable.orders[0][2:] == ('Dom ☕'.encode(), b'tajnehaslo', False)
    await asyncio.sleep(0.1)
    assert changeable.public()[0]['state'] == 'changing_wifi' and not changeable.install(ADDRESS)
    network.ip = '10.0.0.77'  # the new router gave it another address
    await until(lambda: changeable.public()[0]['state'] == 'connected')
    network.more['wifi_change'] = 'ok'  # the board is sure only once we are connected
    await until(lambda: 'esp.wifi_changed' in codes(store))
    assert codes(store)[-3:] == ['esp.wifi_changing', 'esp.connected', 'esp.wifi_changed']  # nothing alarming between
    assert not changeable.changing and changeable.public()[0]['host'] == '10.0.0.77'
    assert 'tajnehaslo' not in store.path.read_text() + store.log.read_text()


@pytest.mark.parametrize(
    'why, code', [('password', 'esp.wifi_password'), ('no_host', 'esp.wifi_no_host'), ('?', 'esp.wifi_failed')]
)
async def test_the_board_returns_to_its_old_wifi(changeable, store, network, why, code):
    network.more['wifi_change'] = why
    await changeable.change_wifi(ADDRESS, 'Dom', 'zlehaslo', False)
    await until(lambda: changeable.public()[0]['state'] == 'connected')
    assert code in codes(store) and not changeable.changing


async def test_a_board_that_never_comes_back_is_reported(changeable, store, network, monkeypatch):
    monkeypatch.setattr(esp_adapters, 'WIFI_LIMIT', 0.1)
    network.ip = None
    await changeable.change_wifi(ADDRESS, 'Dom', 'haslohaslo', False)
    await until(lambda: 'esp.offline' in codes(store))
    assert 'esp.wifi_failed' in codes(store)


async def test_a_network_for_later(changeable, store):
    await changeable.change_wifi(ADDRESS, 'Nowy router', 'haslohaslo', True)
    assert changeable.orders[0][4] and codes(store)[-1] == 'esp.wifi_saved'
    assert changeable.public()[0]['state'] == 'connected'


async def test_wifi_through_the_api(monkeypatch):
    monkeypatch.setattr(context.store, 'esp_adapters', {})
    await api_esp.add_esp(api_esp.EspAdd(host='192.168.1.32'))
    (address,) = context.store.esp_adapters
    heard = (await api_esp.esp_networks(address.lower()))['networks']
    assert {'ssid', 'rssi', 'open'} == set(heard[0]) and heard == sorted(heard, key=lambda n: -n['rssi'])
    await api_esp.change_esp_wifi(address.lower(), api_esp.EspWifi(ssid='Dom', password='haslohaslo'))
    context.esp._wifi_result(address, {'wifi_change': 'ok'})
    context.esp.live[address]['info'] = {'version': '0.3.0'}
    with pytest.raises(HTTPException) as e:
        await api_esp.change_esp_wifi(address, api_esp.EspWifi(ssid='Dom'))
    assert e.value.detail['code'] == 'esp_needs_cable'
    with pytest.raises(HTTPException) as e:
        await api_esp.esp_networks(address)
    assert e.value.detail['code'] == 'esp_needs_cable'
    for wrong in ({'ssid': 'ż' * 17}, {'ssid': 'Dom', 'password': 'krotkie'}, {'ssid': ''}):
        with pytest.raises(ValueError):
            api_esp.EspWifi(**wrong)


async def test_volume_messages_reach_the_phones(esp, network):
    seen = []
    esp.on_volume = lambda *message: seen.append(message)
    await esp.add('10.0.0.5')
    await until(lambda: seen)
    assert seen == [('hci2', {'what': 'set', 'value': 64})]


def test_speaker_on_an_esp_stays_in_time_with_the_others(monkeypatch):
    def zone(client, adapter_id, latency_ms):
        return type('Z', (), {'snapclient_id': client, 'adapter_id': adapter_id, 'latency_ms': latency_ms})

    monkeypatch.setattr(monitor, 'esp_latency', set())
    monkeypatch.setattr(context.esp, 'delays', {ADDRESS: ('hci2', 200)})
    zones = [zone('a', 'hci2', None), zone('b', 'hci2', 50), zone('c', 'hci0', 50), zone('d', 'hci0', None)]
    assert monitor.wanted_latencies(zones) == {'a': 200, 'b': 250, 'c': 50}
    monkeypatch.setattr(context.esp, 'delays', {})
    assert monitor.wanted_latencies(zones) == {'a': 0, 'b': 50, 'c': 50}  # 'd' was never ours


async def test_settings_through_the_api(monkeypatch):
    monkeypatch.setattr(context.store, 'esp_adapters', {})
    await api_esp.add_esp(api_esp.EspAdd(host='192.168.1.32'))
    (address,) = context.store.esp_adapters
    await api_esp.update_esp(address.lower(), api_esp.EspUpdate(buffer_ms=150, quality='low'))
    shown = status.status()['esp_adapters'][0]
    assert (shown['buffer_ms'], shown['quality'], shown['needs_cable']) == (150, 'low', False)
    with pytest.raises(HTTPException):
        await api_esp.update_esp('AA:AA:AA:AA:AA:AA', api_esp.EspUpdate())
    with pytest.raises(ValueError):
        api_esp.EspUpdate(buffer_ms=301)


async def test_settings_that_the_board_offers(esp, store, network, monkeypatch):
    """Whatever a board tells: its firmware may be newer than BT Audio."""
    monkeypatch.setattr(esp_adapters, 'OPTION_WAIT', 0.01)
    saved, silent, asked = {'bt_power': 9, 'new_thing': 0}, [0], []

    def options(host, key, name='', value=0):
        asked.append(name)
        if silent[0]:
            silent[0] -= 1
            raise EspError('unreachable')
        if name == 'bt_power' and value > 9:
            raise EspError('option', 'value')
        back = silent[0] = 1 if (name, value) == ('new_thing', 1) else 0
        if name and not back:
            saved[name] = value
        listed = [
            {'id': k, 'name': k.upper(), 'unit': '', 'values': [0, 1, 9], 'default': 0, 'value': v}
            for k, v in saved.items()
        ]
        return [*listed, {'id': 'odd', 'values': ['x'], 'default': 0, 'value': 0}], bool(name)

    monkeypatch.setattr(esp_adapters.esp_protocol, 'options', options)
    silent[0] = 1  # the first question got lost
    monkeypatch.setattr(esp_adapters, 'INFO_EVERY', 0.02)
    network.more = {'options': True}
    await esp.add('10.0.0.5')
    await until(lambda: esp.public()[0]['options'])
    shown = esp.public()[0]['options']
    assert [(o['id'], o['name'], o['value'], o['values']) for o in shown] == [
        ('bt_power', 'BT_POWER', 9, [0, 1, 9]),
        ('new_thing', 'NEW_THING', 0, [0, 1, 9]),
    ]
    monkeypatch.setattr(context, 'esp', esp)
    monkeypatch.setattr(api_esp, 'esp', esp)
    monkeypatch.setattr(api_esp, 'store', store)
    asked.clear()
    assert await api_esp.set_esp_option(ADDRESS.lower(), api_esp.EspOption(id='bt_power', value=1)) == {'ok': True}
    assert asked == ['bt_power', ''] and esp.public()[0]['options'][0]['value'] == 1
    for value, status_code, code in ((1, 409, 'esp_option_back'), (9, 400, 'esp_option')):
        name = 'new_thing' if value == 1 else 'bt_power'
        with pytest.raises(HTTPException) as e:
            await api_esp.set_esp_option(ADDRESS, api_esp.EspOption(id=name, value=value if value == 1 else 10))
        assert (e.value.status_code, e.value.detail['code']) == (status_code, code)


async def test_older_firmware_is_not_asked_for_settings(esp, network, monkeypatch):
    monkeypatch.setattr(esp_adapters.esp_protocol, 'options', lambda *a: pytest.fail('asked'))
    await esp.add('10.0.0.5')
    await until(lambda: esp.public()[0]['state'] == 'connected')
    assert esp.public()[0]['options'] == []
