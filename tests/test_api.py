"""API endpoints in mock mode (no BlueZ/MA/Snapserver): settings, pairing, a zone without a name."""

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import (
    adapters,
    api_devices,
    api_settings,
    api_zones,
    context,
    main,
    status,
)  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import Settings, SettingsUpdate, ZoneCreate, ZoneState

NEW_MAC = 'AA:BB:CC:00:11:22'  # the speaker that the mock scan 'finds'


@pytest.fixture
async def api(monkeypatch):
    """Fresh state of the main module; client restarts and supervisors are only recorded."""
    s = context.store
    s.zones.clear()
    s.devices.clear()
    s.discovered.clear()
    s.settings = Settings()
    calls = []

    async def restart_ma():
        calls.append('ma')

    async def restart_snap():
        calls.append('snapcast')

    monkeypatch.setattr(context.ma, 'restart', restart_ma)
    monkeypatch.setattr(context.snapcast, 'restart', restart_snap)
    monkeypatch.setattr(context.supervisors, 'start', lambda zid: calls.append('start:' + zid))
    await context.bluez.init()
    await adapters.refresh_adapters()
    return calls


async def test_settings_token_never_leaves_api(api):
    out = await api_settings.put_settings(SettingsUpdate(music_assistant_token=' secret ', scan_seconds=15))
    assert 'music_assistant_token' not in out and out['music_assistant_token_set'] is True
    assert context.store.settings.music_assistant_token == 'secret'
    assert 'secret' not in str(status.status())
    assert api == ['ma']

    await api_settings.put_settings(SettingsUpdate(snapserver_host='192.168.1.5'))  # token omitted = unchanged
    assert context.store.settings.music_assistant_token == 'secret'
    assert api == ['ma', 'snapcast']


async def test_settings_validation():
    with pytest.raises(ValueError):
        SettingsUpdate(reconnect_interval=1)


async def test_scan_pair_and_enable_unnamed_speaker(api):
    await context.bluez.start_scan('hci1')
    paired, new = adapters.audio_lists('hci1')
    assert [d.mac for d in new] == [NEW_MAC]

    with pytest.raises(HTTPException) as e:  # a zone only for a paired speaker
        await api_zones.create_zone(ZoneCreate(adapter_id='hci1', device_mac=NEW_MAC))
    assert e.value.status_code == 400

    assert (await api_devices.pair_device(NEW_MAC, 'hci1'))['ok']
    paired, new = adapters.audio_lists('hci1')
    assert [d.mac for d in paired] == [NEW_MAC] and new == []

    z = await api_zones.create_zone(ZoneCreate(adapter_id='hci1', device_mac=NEW_MAC))
    assert z.snapserver_port is None  # uses the Snapserver from the BT Audio settings
    zone = next(x for x in status.status()['zones'] if x['id'] == z.id)
    assert zone['player_name'] == 'BT Audio'
    assert context.store.adapters['hci1'].zone_id == z.id


async def test_disable_zone(api):
    await context.bluez.start_scan('hci1')
    await api_devices.pair_device(NEW_MAC, 'hci1')
    z = await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci1', device_mac=NEW_MAC))
    body = ZoneCreate(**{**z.model_dump(include=set(ZoneCreate.model_fields)), 'enabled': False})
    z2 = await api_zones.update_zone(z.id, body)
    assert z2.enabled is False and z2.state == ZoneState.DISABLED
    assert z2.snapclient_id == 'bam-kuchnia' and z2.created_at == z.created_at


async def test_ui_served_with_version_cache_buster():
    html = (await main.ui()).body.decode()
    assert '{{VERSION}}' not in html and f'static/app.js?v={main.__version__}-' in html
    assert (main.STATIC_DIR / 'app.js').exists() and (main.STATIC_DIR / 'app.css').exists()


def test_panel_version_follows_the_files(tmp_path):
    (tmp_path / 'i18n').mkdir()
    (tmp_path / 'app.js').write_text('one', 'utf-8')
    (tmp_path / 'i18n/pl.json').write_text('{}', 'utf-8')
    first = main.panel_version(tmp_path)
    assert first == main.panel_version(tmp_path) and first.startswith(f'{main.__version__}-')
    (tmp_path / 'i18n/pl.json').write_text('{"a": "b"}', 'utf-8')  # a rebuild with the same version number
    assert main.panel_version(tmp_path) != first


async def test_suffix_and_ma_url_settings(api):
    await context.bluez.start_scan('hci1')
    await api_devices.pair_device(NEW_MAC, 'hci1')
    z = await api_zones.create_zone(ZoneCreate(name='Kuchnia', adapter_id='hci1', device_mac=NEW_MAC))
    zone = lambda: next(x for x in status.status()['zones'] if x['id'] == z.id)  # noqa: E731
    assert zone()['player_name'] == 'Kuchnia BT'
    assert zone()['expected_ma_player_id'] == 'ma_bamkuchnia'

    out = await api_settings.put_settings(
        SettingsUpdate(player_name_suffix='Bluetooth', music_assistant_url='homeassistant.local:8095')
    )
    assert zone()['player_name'] == 'Kuchnia Bluetooth'
    assert out['music_assistant_url'] == 'http://homeassistant.local:8095'

    out = await api_settings.put_settings(SettingsUpdate(music_assistant_url=''))
    assert out['music_assistant_url'] == 'http://127.0.0.1:8095'
