"""hci0, hci1… may change places: zones, phones and speakers stay with their adapter, known by its address."""

import pytest

from bluetooth_audio_agent import adapters, api_devices, context
from bluetooth_audio_agent.adapters import adapter_moves
from bluetooth_audio_agent.models import Adapter, AudioClassification, Device, Phone, Settings, Zone
from bluetooth_audio_agent.state import StateStore

A, B, ESP = 'AA:00:00:00:00:0A', 'BB:00:00:00:00:0B', 'EE:00:00:00:00:0E'
AWAY = 'EE_00_00_00_00_0E'
GO, PHONE = '78:44:05:F7:11:6A', '2C:B3:01:00:00:01'


def present(**numbers):
    return {i: Adapter(id=i, path=f'/org/bluez/{i}', address=address) for i, address in numbers.items()}


def moves(known, **numbers):
    """Only the ones that change something: every present adapter also has an entry for coming back."""
    return {old: new for old, new in adapter_moves(known, present(**numbers).values()).items() if '_' not in old}


def test_numbers_that_stay_move_nothing():
    known = {}
    assert moves(known, hci0=A, hci1=B) == {} and known == {'hci0': A, 'hci1': B}
    assert moves(known, hci0=A) == {}  # hci1 is away, nobody has its number
    assert known == {'hci0': A, 'hci1': B}
    twins = {'hci0': A, 'hci1': A}  # cheap dongles with the same address
    assert moves(twins, hci0=A, hci1=A) == {}


def test_numbers_change_places():
    known = {'hci0': A, 'hci1': B}
    assert moves(known, hci0=B, hci1=A) == {'hci0': 'hci1', 'hci1': 'hci0'}
    assert known == {'hci0': B, 'hci1': A}


def test_adapter_comes_back_with_another_number():
    known = {'hci0': A, 'hci2': ESP}
    assert moves(known, hci0=A, hci3=ESP) == {'hci2': 'hci3'}
    assert known == {'hci0': A, 'hci3': ESP}


def test_number_of_an_absent_adapter_goes_to_another_one():
    known = {'hci2': ESP}
    assert moves(known, hci2=B) == {'hci2': AWAY}
    assert adapter_moves(known, present(hci2=B, hci3=ESP).values())[AWAY] == 'hci3'


@pytest.fixture
def world(monkeypatch):
    s = context.store
    s.zones.clear()
    s.phones.clear()
    s.devices.clear()
    s.settings = Settings()
    in_bluez = set()  # keys

    async def refresh_devices():
        for key, d in s.devices.items():
            d.available = d.connected = key in in_bluez

    monkeypatch.setattr(context.bluez, 'refresh_devices', refresh_devices)
    yield s, in_bluez
    s.zones.clear()
    s.phones.clear()
    s.devices.clear()
    s.adapter_addresses.clear()


def speaker(adapter_id, **more):
    return Device(
        mac=GO,
        name='GO',
        adapter_id=adapter_id,
        paired=True,
        audio_classification=AudioClassification.CONFIRMED,
        **more,
    )


async def test_zone_phone_and_speaker_follow_the_adapter(world):
    s, in_bluez = world
    s.adapter_addresses = {'hci0': A, 'hci2': ESP}
    zone = s.zones['z'] = Zone(id='z', adapter_id='hci2', device_mac=GO)
    s.phones['hci2|' + PHONE] = Phone(mac=PHONE, adapter_id='hci2', zone_id='z')
    s.upsert(speaker('hci2', connected=True, hw_volume=True))

    s.adapters = present(hci0=A, hci2=B)  # the ESP32 is off and a new dongle took its number
    await adapters.follow_adapters()
    assert zone.adapter_id == AWAY and list(s.phones) == [f'{AWAY}|{PHONE}']
    assert list(s.devices) == [f'{AWAY}|{GO}'] and not s.get(AWAY, GO).connected

    s.adapters = present(hci0=A, hci2=B, hci3=ESP)
    in_bluez.add('hci3|' + GO)
    s.upsert(speaker('hci3', connected=True))  # BlueZ was quicker
    await adapters.follow_adapters()
    assert zone.adapter_id == 'hci3' and s.phones['hci3|' + PHONE].adapter_id == 'hci3'
    assert list(s.devices) == ['hci3|' + GO]
    assert s.get('hci3', GO).connected and s.get('hci3', GO).hw_volume  # what was known about it stays


async def test_a_speaker_paired_with_both_adapters_that_change_places(world):
    s, in_bluez = world
    s.adapter_addresses = {'hci0': A, 'hci1': B}
    zone = s.zones['z'] = Zone(id='z', adapter_id='hci0', device_mac=GO)
    for i in ('hci0', 'hci1'):
        s.upsert(speaker(i))
        in_bluez.add(f'{i}|{GO}')
    s.adapters = present(hci0=B, hci1=A)
    await adapters.follow_adapters()
    assert zone.adapter_id == 'hci1' and sorted(s.devices) == ['hci0|' + GO, 'hci1|' + GO]


async def test_pairing_again_brings_a_zone_without_an_adapter_back(world, monkeypatch):
    s, _ = world

    async def paired(adapter_id, mac):
        pass

    monkeypatch.setattr(context.bluez, 'pair', paired)
    monkeypatch.setattr(context.bluez, 'connect', paired)
    s.adapters = present(hci0=A)
    s.upsert(speaker('hci0'))
    gone = s.zones['z'] = Zone(id='z', adapter_id=AWAY, device_mac=GO)
    await api_devices.pair_device(GO, 'hci0')
    assert gone.adapter_id == 'hci0'
    s.adapters = present(hci0=A, hci1=B)
    s.upsert(speaker('hci1'))
    await api_devices.pair_device(GO, 'hci1')
    assert gone.adapter_id == 'hci0'  # its adapter works


def test_addresses_are_saved_and_known_from_an_older_version(tmp_path):
    s = StateStore(str(tmp_path / 'state.json'), str(tmp_path / 'log'))
    s.adapters = present(hci0=A)
    s.save()
    text = s.path.read_text('utf-8')
    s.path.write_text(text.replace('"adapter_addresses"', '"unknown"'), 'utf-8')
    assert StateStore(str(s.path), str(s.log)).adapter_addresses == {'hci0': A}
    s.adapter_addresses = {'hci0': A, 'hci2': ESP}
    s.save()
    assert StateStore(str(s.path), str(s.log)).adapter_addresses == {'hci0': A, 'hci2': ESP}
