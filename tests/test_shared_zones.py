"""Several zones on one adapter: allowed only with "One audio device per adapter" off."""

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import (
    adapters,
    api_settings,
    api_zones,
    context,
    speaker_buttons,
    status,
)  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import (
    AudioClassification,
    ConfigFile,
    Device,
    Settings,
    SettingsUpdate,
    Zone,
    ZoneCreate,
)

GO3 = 'F8:5C:7D:BA:36:DE'  # paired on hci0 by the mock BlueZ
GO = '78:44:05:F7:11:6A'


@pytest.fixture
async def api(monkeypatch):
    s = context.store
    s.zones.clear()
    s.devices.clear()
    s.settings = Settings()

    async def nothing():
        pass

    monkeypatch.setattr(context.ma, 'restart', nothing)
    monkeypatch.setattr(context.snapcast, 'restart', nothing)
    monkeypatch.setattr(context.supervisors, 'start', lambda zid: None)
    await context.bluez.init()
    s.upsert(
        Device(
            mac=GO,
            name='JBL GO',
            adapter_id='hci0',
            paired=True,
            trusted=True,
            audio_classification=AudioClassification.CONFIRMED,
            audio_profiles=['A2DP Sink'],
        ),
        True,
    )
    await adapters.refresh_adapters()
    yield
    s.zones.clear()
    s.settings = Settings()


def limit(on):
    context.store.settings.single_device_per_adapter = on


async def test_second_zone_on_adapter_refused_with_the_limit_on(api):
    await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=GO3))
    with pytest.raises(HTTPException) as e:
        await api_zones.create_zone(ZoneCreate(name='Salon', adapter_id='hci0', device_mac=GO))
    assert e.value.status_code == 409 and e.value.detail['code'] == 'adapter_busy'


async def test_second_zone_on_adapter_allowed_with_the_limit_off(api):
    limit(False)
    a = await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=GO3))
    b = await api_zones.create_zone(ZoneCreate(name='Salon', adapter_id='hci0', device_mac=GO))
    assert {a.id, b.id} == set(context.store.zones)
    assert context.store.adapters['hci0'].zone_id == a.id


async def test_enabling_a_zone_on_a_busy_adapter_refused_with_the_limit_on(api):
    await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=GO3))
    off = await api_zones.create_zone(ZoneCreate(name='Salon', adapter_id='hci0', device_mac=GO, enabled=False))
    body = ZoneCreate(**{**off.model_dump(include=set(ZoneCreate.model_fields)), 'enabled': True})
    with pytest.raises(HTTPException) as e:
        await api_zones.update_zone(off.id, body)
    assert e.value.detail['code'] == 'adapter_busy'
    limit(False)
    assert (await api_zones.update_zone(off.id, body)).enabled is True


async def test_turning_the_limit_on_refused_while_an_adapter_serves_two_zones(api):
    limit(False)
    await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=GO3))
    await api_zones.create_zone(ZoneCreate(name='Salon', adapter_id='hci0', device_mac=GO))
    with pytest.raises(HTTPException) as e:
        await api_settings.put_settings(SettingsUpdate(single_device_per_adapter=True))
    assert e.value.status_code == 409 and e.value.detail['code'] == 'adapter_has_zones'
    assert e.value.detail['params'] == {'adapter': 'hci0', 'names': 'Kuchnia BT, Salon BT'}
    assert context.store.settings.single_device_per_adapter is False
    await api_settings.put_settings(SettingsUpdate(scan_seconds=20))  # other settings still save


async def test_import_two_zones_on_one_adapter_with_the_limit_off(api):
    limit(False)
    await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=GO3))
    await api_zones.create_zone(ZoneCreate(name='Salon', adapter_id='hci0', device_mac=GO))
    exported = await api_settings.export_config()
    assert exported['settings']['single_device_per_adapter'] is False
    assert (await api_settings.import_config(ConfigFile(**exported)))['zones'] == 2


def zone(name, mac, adapter_id='hci0', **kw):
    return Zone(name=name, adapter_id=adapter_id, device_mac=mac, snapclient_id='bam-' + name, **kw)


def test_avrcp_one_zone_goes_to_it():
    z = zone('a', GO3)
    assert speaker_buttons.avrcp_targets([z, zone('b', GO, adapter_id='hci1')], {}, {}, 'hci0') == [z]


def test_avrcp_goes_to_the_playing_zones_once_per_group():
    a, b, c = zone('a', GO3), zone('b', GO), zone('c', 'AA:BB:CC:DD:EE:03')
    players = {
        a.id: {'player_id': 'pa', 'playback_state': 'playing', 'group_childs': ['pa', 'pb']},
        b.id: {'player_id': 'pb', 'playback_state': 'playing', 'synced_to': 'pa'},
        c.id: {'player_id': 'pc', 'playback_state': 'paused'},
    }
    assert speaker_buttons.avrcp_targets([a, b, c], players, {}, 'hci0') == [a]
    players[a.id] = {'player_id': 'pa', 'playback_state': 'playing'}  # not grouped: both get the button
    players[b.id] = {'player_id': 'pb', 'playback_state': 'playing'}
    assert speaker_buttons.avrcp_targets([a, b, c], players, {}, 'hci0') == [a, b]


def test_avrcp_nothing_playing_goes_to_the_speaker_connected_last():
    a, b = zone('a', GO3), zone('b', GO)
    players = {a.id: {'player_id': 'pa', 'playback_state': 'idle'}, b.id: None}
    connected = {('hci0', GO3): 10.0, ('hci0', GO): 20.0}
    assert speaker_buttons.avrcp_targets([a, b], players, connected, 'hci0') == [b]
    disabled = zone('b', GO, enabled=False)
    assert speaker_buttons.avrcp_targets([a, disabled], players, connected, 'hci0') == [a]


async def test_two_speakers_cannot_get_the_same_player_name(api):
    limit(False)
    await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci0', device_mac=GO3))
    with pytest.raises(HTTPException) as e:
        await api_zones.create_zone(ZoneCreate(name='kuchnia', adapter_id='hci0', device_mac=GO))
    assert e.value.status_code == 409 and e.value.detail['code'] == 'name_taken'
    assert e.value.detail['params'] == {'name': 'kuchnia BT'}
    salon = await api_zones.create_zone(ZoneCreate(name='Salon', adapter_id='hci0', device_mac=GO))
    body = ZoneCreate(**{**salon.model_dump(include=set(ZoneCreate.model_fields)), 'ma_name': 'Kuchnia BT'})
    with pytest.raises(HTTPException) as e:
        await api_zones.update_zone(salon.id, body)
    assert e.value.detail['code'] == 'name_taken'
    same = ZoneCreate(**{**salon.model_dump(include=set(ZoneCreate.model_fields)), 'volume_mode': 'software'})
    assert (await api_zones.update_zone(salon.id, same)).name == 'Salon'  # keeping its own name is fine


async def test_unnamed_speakers_get_distinct_automatic_names(api):
    limit(False)
    await api_zones.create_zone(ZoneCreate(adapter_id='hci0', device_mac=GO3))
    await api_zones.create_zone(ZoneCreate(adapter_id='hci0', device_mac=GO))
    assert sorted(z['player_name'] for z in status.status()['zones']) == ['BT Audio', 'BT Audio 2']
