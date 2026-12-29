"""The text about a board test: it is public, so nothing that belongs to the user may get into it."""

from urllib.parse import parse_qs, urlparse

import pytest
from test_esp_adapters import ADDRESS, Network, esp, network, until  # noqa: F401  (fixtures)

from bluetooth_audio_agent import api_esp, esp_adapters, status
from bluetooth_audio_agent.models import Device
from bluetooth_audio_agent.report import SECONDS, Trial, boards, clean_log, form, report

SECRETS = {
    'network': 'Kowalski-5G',
    'password': 'hunter2hunter2',
    'phone': 'Telefon Ani',
    'address': '2C:B3:01:00:00:01',
    'song': 'Bohemian Rhapsody',
    'key': 'ab' * 32,
    'ip': '192.168.7.31',
    'board': 'bt-audio-3201',
}
LOG = f"""Program d5f434696 0.5.6
Last crash: program abc, task to_host, pc 0x40081234, assert failed
Backtrace: 0x40081234 0x40085678
I (488) log: ---- start, reason 1, version 0.5.6
I (539) wifi: connected with {SECRETS['network']}, aid = 1
I (540) wifi:password {SECRETS['password']}
I (1350) radio: Bluetooth {SECRETS['address']}
I (1351) radio: Bluetooth {SECRETS['address'].replace(':', '-').lower()}
E (1352) radio: 42 6f 68 65 6d 69 61 6e 20 52 68 61 70 73 6f 64 79
I (4483) net: address {SECRETS['ip']}
I (4484) net: hotspot {SECRETS['board']}
I (4485) auth: key {SECRETS['key']}
I (5000) bridge: {SECRETS['phone'].upper()} plays {SECRETS['song']}
{SECRETS['song']}
I (18055) bridge: host connected
"""


def test_log_without_anything_of_the_user():
    lines = clean_log(LOG, [SECRETS['phone'], SECRETS['song'], '', None, 'to'])
    text = '\n'.join(lines).lower()
    assert not [name for name, secret in SECRETS.items() if secret.lower() in text]
    assert '42 6f' not in text and '2c-b3' not in text
    assert 'I (18055) bridge: host connected' in lines and lines[0].startswith('Program')
    assert 'task to_host' in lines[1] and lines[2].startswith('Backtrace: 0x40081234')
    assert 'I (1350) radio: Bluetooth <address>' in lines and 'I (4483) net: address <ip>' in lines
    assert len(clean_log('I (1) net: x\n' * 500)) == 80


def heard(seconds, *breaks, name='from'):
    kinds = [{'kind': kind, 'ms': ms, 'full': False} for kind, ms in breaks]
    return {name: {'seconds': seconds, 'streams': 1, 'late': 0, 'breaks': kinds}}


def test_trial_counts_only_music_and_ends_by_itself():
    trial = Trial()
    trial.add({}, [], {'late': 0}, {'rssi': -60})  # nothing plays yet
    assert trial.public()['seconds'] == 0 and not trial.done
    for _ in range(39):
        trial.add(heard(15), [], {'dropped': 0}, {'rssi': -60})
    assert not trial.good
    trial.add(heard(15, ('missing', 40)), ['wifi'], {'dropped': 2}, None)
    assert trial.done and trial.good and trial.public()['seconds'] == SECONDS
    trial.add(heard(15), ['wifi'] * 9, {}, None)  # after the end
    trial.disconnected()
    assert trial.breaks == 1 and trial.disconnects == 0 and trial.no_answer == 1


@pytest.mark.parametrize('causes, disconnected, good', [(2, 0, True), (3, 0, False), (0, 1, False)])
def test_what_a_good_trial_is(causes, disconnected, good):
    trial = Trial()
    for _ in range(disconnected):
        trial.disconnected()
    trial.add(heard(SECONDS), ['wifi'] * causes, {}, None)
    assert trial.good == good


S3 = {'board': 'xiao', 'revision': 2, 'package': 0, 'flash_mb': 8, 'psram_mb': 8}
N4 = {'board': 'devkit', 'revision': 301, 'package': 1, 'flash_mb': 4, 'psram_mb': 0}
PAIR = {'build': 'esp32s3-wifi', 'chip': 'esp32s3', 'about': S3, 'about_radio': N4, 'chosen_radio': 'other'}
KNOWN = {'xiao': {'name': 'XIAO & co'}, 'devkit': {'name': 'DevKit'}, 'other': {'name': 'Other'}}


def test_boards_tell_themselves_what_they_are():
    assert boards(PAIR, KNOWN) == [
        {'role': 'wifi', 'name': 'XIAO & co', 'chip': 'ESP32-S3 rev 0.2, flash 8 MB, PSRAM 8 MB'},
        {'role': 'radio', 'name': 'DevKit', 'chip': 'ESP32-D0WD rev 3.1, flash 4 MB'},
    ]
    by_wire = {**PAIR, 'about_radio': {**N4, 'board': ''}}  # it was written through the wires
    assert boards(by_wire, KNOWN)[1]['name'] == 'Other'
    old = boards({'build': 'esp32-single', 'chip': 'esp32'}, KNOWN)  # firmware before 0.5.7
    assert old == [{'role': 'single', 'name': None, 'chip': None}]
    new = boards(
        {**PAIR, 'about': {**S3, 'board': 'not-in-the-catalog'}, 'about_radio': None, 'chosen_radio': ''}, KNOWN
    )
    assert [b['name'] for b in new] == ['not-in-the-catalog', None] and new[1]['chip'] is None


def test_what_a_board_tells_is_not_trusted():
    strange = {'board': 'Kowalski 5G', 'revision': 'x\ny', 'package': [], 'flash_mb': -1, 'psram_mb': True}
    [wifi, radio] = boards({**PAIR, 'about': strange, 'about_radio': 'text', 'chosen_radio': {'a': 1}}, KNOWN)
    assert wifi == {'role': 'wifi', 'name': None, 'chip': 'ESP32-S3 rev 0.0, flash 0 MB'}
    assert radio['name'] is None and radio['chip'] is None


BOARD = {'buffer_ms': 200, 'quality': 'high', 'state': 'connected', 'boards': boards(PAIR, KNOWN)}


def test_only_known_fields_get_into_the_text():
    trial = Trial()
    trial.add(heard(300, ('missing', 40), ('stalled', 700)), ['wifi', 'wifi'], {'dropped': 2}, {'rssi': -61})
    secrets = {f'secret_{name}': secret for name, secret in SECRETS.items()}
    info = {
        'version': '0.5.6',
        'build': 'esp32s3-wifi',
        'uptime': 5,
        'heap_failed': 7,
        'radio': 'wires\nfrom ' + SECRETS['network'],
    }
    text = report(trial, {**BOARD, **secrets, 'info': {**info, **secrets}}, LOG, [SECRETS['phone'], SECRETS['song']])
    assert not [name for name, secret in SECRETS.items() if secret.lower() in text.lower()]
    for line in (
        'Wi-Fi board: XIAO & co',
        '  chip: ESP32-D0WD rev 3.1, flash 4 MB',
        'Firmware: 0.5.6 (esp32s3-wifi)',
        'Result: not finished',
        'Music: 5.0 min from a phone',
        'Breaks: 2 (wifi 2), longest 700 ms',
        'Wi-Fi signal: -61 to -61 dBm, average -61',
    ):
        assert line in text.splitlines()
    assert 'uptime 5' in text and 'heap_failed 7' in text and 'radio ?' in text
    empty = report(None, {**BOARD, 'boards': [], 'info': None}, '')
    assert 'Result: no trial' in empty and empty.endswith('(none)\n')


def test_form_gets_only_the_models_and_versions():
    url = urlparse(form(boards(PAIR, KNOWN), '0.5.6'))
    fields = {name: values[0] for name, values in parse_qs(url.query).items()}
    assert (url.netloc, fields.pop('template')) == ('github.com', 'board_test.yml')
    assert fields.pop('versions').startswith('Firmware 0.5.6, BT Audio ')
    assert fields == {'title': 'Board test: XIAO & co + DevKit', 'board': 'XIAO & co', 'other': 'DevKit'}
    unknown = form(boards({**PAIR, 'about': {**S3, 'board': ''}}, KNOWN), '0.5.6')  # the user has to enter it
    assert 'title=Board+test%3A+ESP32-S3+%2B+DevKit' in unknown and '&board=' not in unknown


async def test_breaks_and_the_trial_reach_the_panel(esp, store, network, monkeypatch):  # noqa: F811
    monkeypatch.setattr(esp_adapters, 'INFO_EVERY', 0.05)
    monkeypatch.setattr(status, 'store', store)
    for module in (api_esp, status):
        monkeypatch.setattr(module, 'esp', esp)
    monkeypatch.setattr(api_esp, 'store', store)
    message = '{"stream": {"from": {"seconds": 5, "streams": 1, "late": 0, "breaks": [%s]}}}'
    network_line = '{"network": {"again": 7}}'
    lost = ', '.join(['{"kind": "missing", "ms": 20, "full": false}'] * 4)
    esp.command[2] = esp.command[2].replace(
        'time.sleep', f"print('{message % lost}', flush=True)\nprint('{network_line}', flush=True)\ntime.sleep"
    )
    network.more = {'build': 'esp32s3-wifi', 'uptime': 9, 'dropped': 0, 'wifi_stalls': 0, 'name': SECRETS['board']}
    monkeypatch.setattr(esp_adapters.esp_protocol, 'read_log', lambda host, key: LOG)
    store.devices['x'] = Device(adapter_id='hci2', mac=SECRETS['address'], name=SECRETS['phone'], alias=SECRETS['song'])
    await esp.add('10.0.0.5')
    await api_esp.start_esp_trial(ADDRESS.lower())
    await until(lambda: esp.warnings())
    assert status.status()['sound_breaks'] == [{'adapter': 'hci2', 'cause': 'bluetooth'}]
    store.devices['x'].connected, store.devices['x'].link_percent = True, 90
    assert status.status()['sound_breaks'] == [{'adapter': 'hci2', 'cause': 'radio'}]
    store.devices['x'].connected = False
    [board] = esp.public()
    assert board['trial']['breaks'] == 4 and board['trial']['seconds'] == 5 and not board['trial']['done']
    assert esp.diagnostics()[0]['sound'][0]['causes'] == ['bluetooth'] * 4
    assert esp.diagnostics()[0]['network'] == {'again': 7}

    answer = await api_esp.esp_report(ADDRESS)
    assert (
        'Breaks: 4 (bluetooth 4), longest 20 ms' in answer['text'] and 'model not saved in the board' in answer['text']
    )
    secrets = [*SECRETS.values(), ADDRESS, '10.0.0.5', store.esp_adapters[ADDRESS].key]
    assert not [s for s in secrets if s.lower() in (answer['text'] + answer['url']).lower()]
    await esp.remove(ADDRESS)
    assert esp.warnings() == [] and not esp.trials
