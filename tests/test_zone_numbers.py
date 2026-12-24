"""Zone numbers (numbering.py) and replacing a zone's speaker: what automations rely on stays the same."""

import json

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import (
    adapters,
    api_settings,
    api_zones,
    context,
)  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import (
    AudioClassification,
    ConfigFile,
    Device,
    Settings,
    VolumeMode,
    Zone,
    ZoneCreate,
    ZoneState,
)
from bluetooth_audio_agent.numbering import assign_numbers, set_number
from bluetooth_audio_agent.state import StateStore

OLD, NEW, THIRD = 'F8:5C:7D:BA:36:DE', 'AA:BB:CC:00:11:22', 'AA:BB:CC:00:11:33'


def zone(created, number=None, **kw):
    return Zone(adapter_id='hci0', device_mac=OLD, created_at=created, number=number, **kw)


def test_missing_and_duplicate_numbers_get_the_lowest_free_one_oldest_first():
    a, b, c, d = zone('2026-01-03'), zone('2026-01-01'), zone('2026-01-02', 1), zone('2026-01-04', 1)
    assign_numbers([a, b, c, d])
    assert (b.number, c.number, a.number, d.number) == (2, 1, 3, 4)


def test_taking_a_used_number_swaps_the_two_zones():
    a, b = zone('2026-01-01', 1), zone('2026-01-02', 2)
    set_number([a, b], a, 2)
    assert (a.number, b.number) == (2, 1)
    set_number([a, b], a, 7)
    assert (a.number, b.number) == (7, 1)


def test_state_from_an_older_version_gets_numbers(tmp_path):
    zones = [zone(f'2026-01-0{n}').model_dump(mode='json') for n in (2, 1)]
    for z in zones:
        del z['number']
    path = tmp_path / 'state.json'
    path.write_text(json.dumps({'zones': zones}), 'utf-8')
    store = StateStore(str(path), str(tmp_path / 'events.jsonl'))
    assert {z.created_at: z.number for z in store.zones.values()} == {'2026-01-01': 1, '2026-01-02': 2}


@pytest.fixture
async def api(monkeypatch):
    s = context.store
    s.zones.clear()
    s.devices.clear()
    s.settings = Settings()

    async def nothing(*args):
        pass

    monkeypatch.setattr(context.supervisors, 'start', lambda zid: None)
    monkeypatch.setattr(context.supervisors, 'stop', nothing)
    monkeypatch.setattr(context.ma, 'restart', nothing)
    monkeypatch.setattr(context.snapcast, 'restart', nothing)
    await context.bluez.init()
    await adapters.refresh_adapters()
    for mac, adapter in ((NEW, 'hci1'), (THIRD, 'hci0')):
        s.upsert(
            Device(
                mac=mac,
                name=mac,
                adapter_id=adapter,
                paired=True,
                audio_classification=AudioClassification.CONFIRMED,
            )
        )
    yield s
    s.zones.clear()
    s.devices.clear()


def edit(z, **changes):
    return ZoneCreate(**{**z.model_dump(include=set(ZoneCreate.model_fields)), **changes})


async def test_deleting_frees_the_number_and_editing_keeps_it(api):
    first = await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=OLD))
    second = await api_zones.create_zone(ZoneCreate(name='Taras', adapter_id='hci1', device_mac=NEW))
    assert (first.number, second.number) == (1, 2)
    assert (await api_zones.update_zone(first.id, edit(first, name='Salon', number=None))).number == 1
    changed = await api_zones.update_zone(second.id, edit(second, number=1))
    assert changed.number == 1 and context.store.zones[first.id].number == 2
    await api_zones.delete_zone(second.id)
    again = await api_zones.create_zone(ZoneCreate(name='Taras', adapter_id='hci1', device_mac=NEW))
    assert again.number == 1


async def test_replacing_the_speaker_keeps_the_zone_and_disconnects_the_old_one(api):
    z = await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=OLD))
    await context.bluez.connect('hci0', OLD)
    z.effective_volume_mode, z.battery_seen, z.manual_disconnect = VolumeMode.ABSOLUTE, True, True
    z.state = ZoneState.READY
    new = await api_zones.update_zone(z.id, edit(z, adapter_id='hci1', device_mac=NEW))
    assert (new.device_mac, new.adapter_id) == (NEW, 'hci1')
    assert (new.id, new.number, new.snapclient_id, new.name) == (z.id, 1, 'bam-kuchnia', 'Kuchnia')
    assert new.effective_volume_mode is None and new.battery_seen and not new.manual_disconnect
    assert not context.store.get('hci0', OLD).connected
    assert any(e.code == 'zone.speaker_replaced' for e in context.store.events)


async def test_replacing_refuses_a_used_or_unpaired_speaker(api):
    api.settings.single_device_per_adapter = False
    first = await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=OLD))
    await api_zones.create_zone(ZoneCreate(name='Taras', adapter_id='hci0', device_mac=THIRD))
    with pytest.raises(HTTPException) as e:
        await api_zones.update_zone(first.id, edit(first, device_mac=THIRD))
    assert e.value.detail['code'] == 'speaker_in_use' and first.device_mac == OLD
    with pytest.raises(HTTPException) as e:
        await api_zones.update_zone(first.id, edit(first, device_mac='00:00:00:00:00:01'))
    assert e.value.detail['code'] == 'not_audio'


async def test_import_keeps_numbers_and_fills_in_missing_ones(api):
    await api_zones.create_zone(ZoneCreate(name='Kuchnia', number=5, adapter_id='hci0', device_mac=OLD))
    await api_zones.create_zone(ZoneCreate(name='Taras', adapter_id='hci1', device_mac=NEW))
    exported = await api_settings.export_config()
    assert [z['number'] for z in exported['zones']] == [5, 1]
    await api_settings.import_config(ConfigFile(**exported))
    assert [z.number for z in context.store.zones.values()] == [5, 1]
    for z in exported['zones']:
        del z['number']  # a file from 4.6.0 or older
    await api_settings.import_config(ConfigFile(**exported))
    assert [z.number for z in context.store.zones.values()] == [1, 2]


async def test_battery_from_before_a_reconnect_is_forgotten(api):
    device = context.store.get('hci0', OLD)
    device.battery = 15
    await context.bluez._connection_changed('hci0', OLD, True)
    assert context.store.get('hci0', OLD).battery is None
