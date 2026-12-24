"""API: zones, their playback, volume and releasing the speaker."""

from __future__ import annotations

import asyncio
import re
import time
from uuid import uuid4

from dbus_next.errors import DBusError
from fastapi import APIRouter

from .context import api_error, bluez, broadcast, keep_awake, ma, phones, snapcast, store, supervisors, volume_sync
from .models import Zone, ZoneCreate, ZoneState
from .music_assistant import MAError, is_grouped, player_state
from .naming import player_name
from .numbering import assign_numbers, set_number
from .adapters import adapter_taken, is_audio, refresh_adapters
from .monitor import sync_snapcast_clients

router = APIRouter()


def check_name_free(p: ZoneCreate, zid=None):
    """Two players with the same name in Music Assistant cannot be told apart: refuse a name another zone uses.
    Unnamed zones get unique automatic names ("BT Audio", "BT Audio 2"…), so only given names are checked."""
    zones = store.zones.values()
    suffix = store.settings.player_name_suffix
    wanted = (p.ma_name or '').strip() or (
        f'{p.name.strip()} {(suffix or "").strip()}'.strip() if p.name.strip() else ''
    )
    if not wanted:
        return
    for z in zones:
        if z.id != zid and player_name(z, zones, suffix).casefold() == wanted.casefold():
            raise api_error(409, 'name_taken', f'Another speaker is already called "{wanted}"', name=wanted)


def new_snapclient_id(name):
    """Stable Snapcast client id (= MA player id), unique across zones. The `bam-` prefix is kept from 3.x."""
    base = 'bam-' + (re.sub('[^a-z0-9]+', '-', name.lower()).strip('-') or str(uuid4())[:8])
    used = {z.snapclient_id for z in store.zones.values()}
    candidate, n = base, 2
    while candidate in used:
        candidate, n = f'{base}-{n}', n + 1
    return candidate


@router.get('/api/v1/zones')
async def zones():
    return [x.model_dump() for x in store.zones.values()]


def check_speaker(p: ZoneCreate, zid=None):
    """The zone's speaker: a paired audio device that no other zone uses."""
    d = store.get(p.adapter_id, p.device_mac)
    if not d or not is_audio(d):
        raise api_error(400, 'not_audio', 'No confirmed audio speaker found')
    if not d.paired:
        raise api_error(400, 'pair_first', 'Pair the speaker first (＋ Add speaker)')
    zones = store.zones.values()
    for z in zones:
        if z.id != zid and z.adapter_id == p.adapter_id and z.device_mac.upper() == p.device_mac:
            name = player_name(z, zones, store.settings.player_name_suffix)
            raise api_error(409, 'speaker_in_use', f'The zone "{name}" already uses this speaker', name=name)


@router.post('/api/v1/zones')
async def create_zone(p: ZoneCreate):
    if p.adapter_id not in store.adapters:
        raise api_error(400, 'adapter_not_found', 'Adapter not found')
    if p.enabled and adapter_taken(p.adapter_id):
        raise api_error(409, 'adapter_busy', 'The adapter is used by another zone')
    check_name_free(p)
    check_speaker(p)
    # No connect() here: the zone supervisor connects, so a switched-off speaker does not block creating the zone.
    z = Zone(**p.model_dump(), snapclient_id=new_snapclient_id(p.name))
    store.zones[z.id] = z
    assign_numbers(store.zones.values())
    store.save()
    await sync_snapcast_clients()
    await refresh_adapters()
    supervisors.start(z.id)
    await broadcast()
    return z


async def disconnect_replaced(z):
    """The zone got another speaker: let the old one go, so it does not take the adapter's bandwidth."""
    d = store.get(z.adapter_id, z.device_mac)
    if not d or not d.connected:
        return
    try:
        await bluez.disconnect(z.adapter_id, z.device_mac)
    except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
        name = d.alias or d.name
        store.event(
            'warning',
            'adapter',
            f'Could not disconnect {name} from {z.adapter_id}',
            code='adapter.extra_disconnect_failed',
            adapter=z.adapter_id,
            device=name,
            error=str(e) or type(e).__name__,
        )


@router.put('/api/v1/zones/{zid}')
async def update_zone(zid: str, p: ZoneCreate):
    old = store.zones.get(zid)
    if not old:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    moved_in = p.enabled and (not old.enabled or old.adapter_id != p.adapter_id)
    if moved_in and adapter_taken(p.adapter_id, exclude_zone=zid):
        raise api_error(409, 'adapter_busy', 'The adapter is used by another zone')
    check_name_free(p, zid)
    replaced = (p.adapter_id, p.device_mac) != (old.adapter_id, old.device_mac.upper())
    if replaced:
        check_speaker(p, zid)
    await supervisors.stop(zid)
    if replaced:
        await keep_awake.stop(zid)
        await disconnect_replaced(old)
    released = p.enabled and not replaced and old.manual_disconnect
    z = Zone(
        **p.model_dump(exclude={'number'}),
        id=zid,
        snapclient_id=old.snapclient_id,
        ma_was_playing=old.ma_was_playing,
        ma_snapshot_at=old.ma_snapshot_at,
        created_at=old.created_at,
        effective_volume_mode=old.effective_volume_mode if old.volume_mode == p.volume_mode and not replaced else None,
        manual_disconnect=released,
        released_until=old.released_until if released else None,
        number=old.number,
        battery_seen=old.battery_seen,
        last_played_at=old.last_played_at,
        phone=old.phone,
    )
    if not z.enabled:
        z.state, z.state_reason = ZoneState.DISABLED, 'disabled_by_user'
    store.zones[zid] = z
    if p.number:
        set_number(store.zones.values(), z, p.number)
    store.save()
    if replaced:
        d = store.get(z.adapter_id, z.device_mac)
        store.event(
            'info',
            'zone',
            'The zone has another speaker',
            code='zone.speaker_replaced',
            zone_id=zid,
            name=d.alias or d.name,
        )
    await sync_snapcast_clients()
    supervisors.start(zid)
    await refresh_adapters()
    await broadcast()
    return z


@router.delete('/api/v1/zones/{zid}')
async def delete_zone(zid: str):
    if zid not in store.zones:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    await supervisors.stop(zid)
    await keep_awake.stop(zid)
    del store.zones[zid]
    for phone in store.phones.values():
        if phone.zone_id == zid:
            phone.zone_id = None
    store.save()
    await phones.reconcile()
    await refresh_adapters()
    await broadcast()
    return {'ok': True}


@router.post('/api/v1/zones/{zid}/repair')
async def repair(zid: str):
    z = store.zones.get(zid)
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    clear_release(z)
    await supervisors.stop(zid)
    supervisors.start(zid)
    return {'ok': True}


def clear_release(z):
    z.manual_disconnect, z.released_until = False, None


async def pause_released(z):
    """Pause the zone's music in MA, so it does not run into the silent output. A group keeps playing elsewhere."""
    p = ma.match(z)
    if not p or player_state(p) != 'playing' or is_grouped(p):
        return
    try:
        await ma.action(p['player_id'], 'pause')
    except (MAError, ConnectionError, asyncio.TimeoutError) as e:
        store.event(
            'warning',
            'release',
            'Could not pause the music of the released speaker',
            code='release.pause_failed',
            zone_id=z.id,
            error=str(e) or type(e).__name__,
        )


@router.post('/api/v1/zones/{zid}/release')
async def release_zone(zid: str, minutes: int | None = None):
    """Give the speaker away (e.g. to a phone) for `minutes`, or until it is taken back."""
    z = store.zones.get(zid)
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    if not z.enabled:
        raise api_error(409, 'zone_disabled', 'The zone is disabled')
    z.released_until = time.time() + 60 * max(1, min(minutes, 1440)) if minutes is not None else None
    z.manual_disconnect = True
    store.save()
    await supervisors.halt(zid)  # the loop may be connecting right now
    try:
        await supervisors.transition(z, ZoneState.UNAVAILABLE, 'manual_disconnect')
        await pause_released(z)
        await keep_awake.stop(zid)
        await supervisors.disconnect_released(z)
    finally:
        supervisors.start(zid)
    store.event(
        'info',
        'release',
        'Speaker released',
        code='release.started',
        zone_id=zid,
        minutes=minutes,
        until=z.released_until,
    )
    await broadcast()
    return {'ok': True, 'released_until': z.released_until}


@router.post('/api/v1/zones/{zid}/take-back')
async def take_back_zone(zid: str):
    z = store.zones.get(zid)
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    if z.manual_disconnect:
        clear_release(z)
        store.save()
        store.event('info', 'release', 'Speaker taken back', code='release.taken_back', zone_id=zid)
        supervisors.start(zid)
        supervisors.wake(zid)
        await broadcast()
    return {'ok': True}


@router.post('/api/v1/zones/{zid}/latency/{ms}')
async def zone_latency(zid: str, ms: int):
    """Latency offset from the card's -10/+10 buttons: applied in Snapserver at once."""
    z = store.zones.get(zid)
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    z.latency_ms = max(0, min(1000, ms))
    store.save()
    await sync_snapcast_clients()
    await broadcast()
    return {'ok': True, 'latency_ms': z.latency_ms}


@router.post('/api/v1/zones/{zid}/volume/{value}')
async def volume(zid: str, value: int):
    z = store.zones.get(zid)
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    # One path: MA -> Snapcast -> (absolute mode) speaker. No second set_sink_volume (double attenuation).
    value = max(0, min(100, value))
    p = ma.match(z)
    if p:
        await ma.action(p['player_id'], 'volume', value)
        via = 'music_assistant'
    elif snapcast.connected:
        await snapcast.set_volume(z.snapclient_id, value)
        await volume_sync.on_snapcast_volume(z.snapclient_id, value, False)
        via = 'snapcast'
    else:
        raise api_error(503, 'no_volume_path', 'No connection to Music Assistant or Snapserver control')
    z.volume = value
    store.save()
    return {'ok': True, 'via': via}


@router.post('/api/v1/zones/{zid}/playback/{command}')
async def playback(zid: str, command: str):
    z = store.zones.get(zid)
    p = ma.match(z) if z else None
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    phone = phones.holder(zid)
    if not p and not phone:
        raise api_error(503, 'ma_player_not_found', 'Music Assistant player not found')
    if command not in ('play', 'pause', 'next', 'previous'):
        raise api_error(400, 'unsupported_command', 'Unsupported command')
    if phone:  # the buttons control what is heard
        try:
            await phones.command(phone, command)
        except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
            error = str(e) or type(e).__name__
            raise api_error(502, 'phone_command_failed', f'The phone rejected the command: {error}', error=error) from e
        return {'ok': True}
    try:
        await ma.action(p['player_id'], command)
    except MAError as e:
        raise api_error(502, 'ma_command_failed', f'Music Assistant rejected the command: {e}', error=str(e)) from e
    return {'ok': True}
