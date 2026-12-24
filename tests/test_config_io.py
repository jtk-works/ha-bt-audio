"""Settings export/import (⚙ Settings → Backup and diagnostics)."""

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import adapters, api_settings, context  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import ConfigFile, IdleMode, Settings, Zone, ZoneState


@pytest.fixture
async def api(monkeypatch):
    s = context.store
    s.zones.clear()
    s.settings = Settings(music_assistant_token='secret', allow_lan_api=True, player_name_suffix='Głośnik')
    started = []

    async def nothing():
        pass

    monkeypatch.setattr(context.ma, 'restart', nothing)
    monkeypatch.setattr(context.snapcast, 'restart', nothing)
    monkeypatch.setattr(context.supervisors, 'start', started.append)
    await context.bluez.init()
    await adapters.refresh_adapters()
    yield started
    s.zones.clear()
    s.settings = Settings()


def add_zone(adapter='hci0', mac='AA:BB:CC:DD:EE:01', **kw):
    z = Zone(adapter_id=adapter, device_mac=mac, snapclient_id=f'bam-{adapter}', **kw)
    context.store.zones[z.id] = z
    return z


async def test_export_has_zone_identity_but_no_secrets_or_runtime_state(api):
    z = add_zone(
        name='Kuchnia', idle_mode=IdleMode.SLEEP_AFTER, idle_minutes=45, latency_ms=80, state=ZoneState.READY, volume=40
    )
    out = await api_settings.export_config()
    assert out['format'] == 'bt-audio-config' and out['format_version'] == 1
    assert 'music_assistant_token' not in out['settings'] and 'allow_lan_api' not in out['settings']
    assert out['settings']['player_name_suffix'] == 'Głośnik'
    [zone] = out['zones']
    assert zone['id'] == z.id and zone['snapclient_id'] == 'bam-hci0'
    assert zone['idle_mode'] == 'sleep_after' and zone['idle_minutes'] == 45 and zone['latency_ms'] == 80
    assert not {'state', 'volume', 'sink_name', 'snapclient_pid'} & set(zone)


async def test_import_replaces_zones_and_keeps_token_and_lan_access(api):
    kept = add_zone(name='Kuchnia', latency_ms=80)
    exported = await api_settings.export_config()
    context.store.zones.clear()
    add_zone(adapter='hci1', mac='AA:BB:CC:DD:EE:02', name='Inna')
    context.store.settings.player_name_suffix = 'X'

    result = await api_settings.import_config(ConfigFile(**exported))
    assert result == {'ok': True, 'zones': 1}
    [zone] = context.store.zones.values()
    assert (zone.id, zone.snapclient_id, zone.name, zone.latency_ms) == (kept.id, 'bam-hci0', 'Kuchnia', 80)
    assert zone.created_at == kept.created_at
    assert context.store.settings.player_name_suffix == 'Głośnik'
    assert context.store.settings.music_assistant_token == 'secret' and context.store.settings.allow_lan_api is True
    assert api == [kept.id]
    assert any(e.code == 'config.imported' for e in context.store.events)


async def test_import_never_applies_token_or_lan_access_from_the_file(api):
    exported = await api_settings.export_config()
    exported['settings'].update(music_assistant_token='other', allow_lan_api=False)
    await api_settings.import_config(ConfigFile(**exported))
    assert context.store.settings.music_assistant_token == 'secret' and context.store.settings.allow_lan_api is True


async def test_import_rejects_two_enabled_zones_on_one_adapter_and_changes_nothing(api):
    add_zone(name='A')
    exported = await api_settings.export_config()
    second = dict(exported['zones'][0], id='other', snapclient_id='bam-other', device_mac='AA:BB:CC:DD:EE:09')
    exported['zones'].append(second)
    before = set(context.store.zones)
    with pytest.raises(HTTPException) as e:
        await api_settings.import_config(ConfigFile(**exported))
    assert e.value.status_code == 400 and e.value.detail['code'] == 'import_invalid'
    assert set(context.store.zones) == before and api == []


def test_wrong_file_format_fails_validation():
    with pytest.raises(ValueError):
        ConfigFile(format='something-else', format_version=1)
    with pytest.raises(ValueError):
        ConfigFile(format='bt-audio-config', format_version=1, zones=[{'adapter_id': 'hci0', 'device_mac': 'AA'}])
