"""API: settings, their export and import, connection tests."""

from __future__ import annotations


from fastapi import APIRouter

from . import __version__
from .context import api_error, audio, broadcast, keep_awake, ma, phones, snapcast, store, supervisors
from .models import ConfigFile, SettingsUpdate, Zone, ZoneConfig, ZoneState, now_iso
from .music_assistant import normalize_url
from .naming import player_name
from .numbering import assign_numbers
from .adapters import name_adapters, refresh_adapters, zones_sharing_adapters
from .monitor import sync_snapcast_clients


router = APIRouter()


@router.get('/api/v1/settings')
async def get_settings():
    return store.settings.public()


async def apply_settings(p: SettingsUpdate):
    """Omitted fields stay unchanged; MA / Snapserver control reconnect when their address changed."""
    s = store.settings
    before_ma = (s.music_assistant_url, s.music_assistant_token)
    before_snap = (s.snapserver_host, s.snapserver_control_port)
    for field, value in p.model_dump(exclude_none=True).items():
        setattr(s, field, value.strip() if isinstance(value, str) else value)
    s.music_assistant_url = normalize_url(s.music_assistant_url)  # empty -> default, no scheme -> http://
    await name_adapters()
    store.save()
    await phones.reconcile()  # a phone that plays follows the new speaker choice and buffer at once
    if (s.music_assistant_url, s.music_assistant_token) != before_ma:
        await ma.restart()
    if (s.snapserver_host, s.snapserver_control_port) != before_snap:
        await snapcast.restart()


@router.put('/api/v1/settings')
async def put_settings(p: SettingsUpdate):
    shared = zones_sharing_adapters(store.zones.values())
    if p.single_device_per_adapter and shared:
        adapter, zones = next(iter(shared.items()))
        names = ', '.join(player_name(z, store.zones.values(), store.settings.player_name_suffix) for z in zones)
        raise api_error(
            409,
            'adapter_has_zones',
            f'{adapter} serves several zones ({names}); disable or move them first',
            adapter=adapter,
            names=names,
        )
    await apply_settings(p)
    store.event('info', 'settings', 'BT Audio settings saved', code='settings.saved')
    await sync_snapcast_clients()  # e.g. a changed suffix: the new name shows in MA at once
    await broadcast()
    return store.settings.public()


# Never exported or imported: the token stays in this install, and a file must not open the API to the LAN.
CONFIG_PRIVATE = {'music_assistant_token', 'allow_lan_api'}


@router.get('/api/v1/config/export')
async def export_config():
    settings = store.settings.model_dump(mode='json', include=set(SettingsUpdate.model_fields) - CONFIG_PRIVATE)
    zones = [z.model_dump(mode='json', include=set(ZoneConfig.model_fields)) for z in store.zones.values()]
    return {
        'format': 'bt-audio-config',
        'format_version': 1,
        'version': __version__,
        'exported_at': now_iso(),
        'settings': settings,
        'zones': zones,
    }


@router.post('/api/v1/config/import')
async def import_config(cfg: ConfigFile):
    """Replaces the zones and settings with the file's (the panel confirms first)."""
    single = cfg.settings.single_device_per_adapter
    if single is None:
        single = store.settings.single_device_per_adapter
    shared = single and zones_sharing_adapters(cfg.zones)
    ids = [z.id for z in cfg.zones]
    client_ids = [z.snapclient_id for z in cfg.zones]
    if shared or len(set(ids)) < len(ids) or len(set(client_ids)) < len(client_ids):
        raise api_error(400, 'import_invalid', 'Invalid file: two enabled zones on one adapter, or duplicate zones')
    for zid in list(store.zones):
        await supervisors.stop(zid)
        await keep_awake.stop(zid)
    store.zones.clear()
    await phones.reconcile()  # gives back the zones a phone plays on
    await apply_settings(cfg.settings.model_copy(update=dict.fromkeys(CONFIG_PRIVATE)))
    for zc in cfg.zones:
        z = Zone(**zc.model_dump(exclude_none=True))
        if not z.enabled:
            z.state, z.state_reason = ZoneState.DISABLED, 'disabled_by_user'
        store.zones[z.id] = z
    assign_numbers(store.zones.values())  # files from versions before 4.6.1 have no numbers
    store.save()
    store.event('info', 'settings', 'Settings imported', code='config.imported', zones=len(cfg.zones))
    await refresh_adapters()
    for zid in store.zones:
        supervisors.start(zid)
    await sync_snapcast_clients()
    await broadcast()
    return {'ok': True, 'zones': len(cfg.zones)}


@router.get('/api/v1/snapserver/test')
async def test_snapserver(host: str, port: int = 1704):
    return await audio.test_snapserver(host, port)


@router.get('/api/v1/music-assistant/test')
async def test_ma():
    r = await ma.test()
    r['zones'] = {z.name: (ma.match(z) or {}).get('player_id') for z in store.zones.values()}
    r['snapcast_control'] = {'connected': snapcast.connected, 'error': snapcast.last_error}
    return r
