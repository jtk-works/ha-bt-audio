"""API: scanning, pairing, connecting and forgetting Bluetooth devices."""

from __future__ import annotations

import asyncio
import time
from uuid import uuid4

from dbus_next.errors import DBusError
from fastapi import APIRouter

from .context import api_error, audio, bluez, broadcast, chime, phones, store, supervisors
from .chime import ChimeError
from .models import DiscoveryStatus, VolumeMode
from .adapters import adapter_blocked_for, audio_lists, is_audio, take_over_zone, update_counts
from .api_zones import clear_release, delete_zone

router = APIRouter()
discovery_task = None
discovery_lock = asyncio.Lock()


async def discovery_loop(seconds, adapter_id):
    async with discovery_lock:
        for key in [k for k, d in store.discovered.items() if d.adapter_id == adapter_id]:
            store.discovered.pop(key, None)
        store.discovery = DiscoveryStatus(
            running=True,
            session_id=str(uuid4()),
            adapter_id=adapter_id,
            started_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            deadline_epoch=time.time() + seconds,
            remaining_seconds=seconds,
        )
        try:
            await bluez.start_scan(adapter_id)
            store.event(
                'info',
                'discovery',
                'BR/EDR scan started',
                code='discovery.started',
                adapter_id=adapter_id,
                seconds=seconds,
            )
            await broadcast()
            while time.time() < (store.discovery.deadline_epoch or 0):
                await asyncio.sleep(1)
                await bluez.refresh_devices()
                update_counts()
                await broadcast()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            store.discovery.error = str(e)
            store.event(
                'error', 'discovery', 'Scan failed', code='discovery.failed', adapter_id=adapter_id, error=str(e)
            )
        finally:
            try:
                await bluez.stop_scan(adapter_id)
            except Exception as e:
                store.event(
                    'warning', 'discovery', 'Could not stop the scan', code='discovery.stop_failed', error=str(e)
                )
            store.discovery.running = False
            store.discovery.remaining_seconds = 0
            store.discovery.deadline_epoch = None
            await bluez.refresh_devices()
            await broadcast()


@router.post('/api/v1/discovery/sessions')
async def start_discovery(seconds: int | None = None, adapter_id: str | None = None):
    global discovery_task
    if not adapter_id:
        adapter_id = next(
            (a.id for a in store.adapters.values() if a.powered and not a.zone_id), next(iter(store.adapters), None)
        )
    if not adapter_id or adapter_id not in store.adapters:
        raise api_error(400, 'no_adapter', 'No adapter available')
    if discovery_task and not discovery_task.done():
        return {'ok': True, 'session_id': store.discovery.session_id, 'message': 'A scan is already running'}
    seconds = max(5, min(seconds or store.settings.scan_seconds, 120))
    discovery_task = asyncio.create_task(discovery_loop(seconds, adapter_id))
    await asyncio.sleep(0)
    return {'ok': True, 'session_id': store.discovery.session_id, 'adapter_id': adapter_id, 'seconds': seconds}


@router.delete('/api/v1/discovery/sessions/{sid}')
async def stop_discovery(sid: str):
    global discovery_task
    if sid != store.discovery.session_id:
        raise api_error(404, 'session_not_found', 'Scan session not found')
    if discovery_task and not discovery_task.done():
        discovery_task.cancel()
    return {'ok': True}


async def stop_discovery_on(adapter_id):
    """BlueZ pairs and connects more reliably without a running discovery on that adapter."""
    if discovery_task and not discovery_task.done() and store.discovery.adapter_id == adapter_id:
        discovery_task.cancel()
        try:
            await discovery_task
        except asyncio.CancelledError:
            pass


@router.get('/api/v1/devices/audio')
async def get_audio_devices(adapter_id: str | None = None):
    await bluez.refresh_devices()
    p, n = audio_lists(adapter_id)
    return {'paired': [x.model_dump() for x in p], 'new': [x.model_dump() for x in n]}


@router.post('/api/v1/devices/{mac}/pair')
async def pair_device(mac: str, adapter_id: str):
    d = store.get(adapter_id, mac)
    if not d or not is_audio(d):
        raise api_error(404, 'speaker_not_found', 'No audio speaker found on this adapter; start a scan')
    await stop_discovery_on(adapter_id)
    store.event('info', 'pairing', 'Pairing', code='pairing.started', adapter_id=adapter_id, mac=mac)
    try:
        await bluez.pair(adapter_id, mac)
    except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
        store.event(
            'warning', 'pairing', 'Pairing failed', code='pairing.failed', adapter_id=adapter_id, mac=mac, error=str(e)
        )
        error = str(e) or type(e).__name__
        raise api_error(
            502,
            'pairing_failed',
            f'Pairing failed ({error}). Put the speaker in pairing mode and try again.',
            error=error,
        ) from e
    take_over_zone(adapter_id, mac)
    connected = True
    holder = adapter_blocked_for(adapter_id, mac)
    if holder:
        connected = False  # paired; the speaker connects once the adapter is free (or with a zone on it)
        store.event(
            'info',
            'pairing',
            'Paired; not connected because the adapter already serves another audio device',
            code='pairing.connect_skipped',
            adapter=adapter_id,
            name=holder.alias or holder.name,
        )
        await broadcast()
        return {'ok': True, 'connected': False}
    try:
        await bluez.connect(adapter_id, mac)
    except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
        connected = False  # paired; connects later (zone supervisor or the Connect button)
        store.event(
            'warning',
            'pairing',
            'Paired, but the connection failed',
            code='pairing.connect_failed',
            adapter_id=adapter_id,
            mac=mac,
            error=str(e),
        )
    await broadcast()
    return {'ok': True, 'connected': connected}


@router.post('/api/v1/devices/{mac}/connect')
async def connect_device(mac: str, adapter_id: str):
    if phones.is_phone(adapter_id, mac):
        try:
            await bluez.connect_phone(adapter_id, mac)
        except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
            error = str(e) or type(e).__name__
            raise api_error(502, 'phone_connect_failed', f'The phone did not connect: {error}', error=error) from e
        await broadcast()
        return {'ok': True}
    holder = adapter_blocked_for(adapter_id, mac)
    if holder:
        name = holder.alias or holder.name
        raise api_error(
            409,
            'adapter_in_use',
            f'{adapter_id} already serves {name}; one audio device per adapter (Settings)',
            adapter=adapter_id,
            name=name,
        )
    # Connecting a released speaker takes it back, otherwise its zone would disconnect it again.
    released = [
        z
        for z in store.zones.values()
        if z.manual_disconnect and z.adapter_id == adapter_id and z.device_mac.upper() == mac.upper()
    ]
    for z in released:
        clear_release(z)
    if released:
        store.save()
    try:
        await bluez.connect(adapter_id, mac)
    finally:
        for z in released:
            supervisors.wake(z.id)
    await broadcast()
    return {'ok': True}


@router.post('/api/v1/devices/{mac}/disconnect')
async def disconnect_device(mac: str, adapter_id: str):
    await bluez.disconnect(adapter_id, mac)
    await broadcast()
    return {'ok': True}


@router.post('/api/v1/devices/{mac}/test-sound')
async def play_test_sound(mac: str, adapter_id: str):
    """Three notes straight on the speaker, without Music Assistant and Snapcast; it needs no zone."""
    d = store.get(adapter_id, mac)
    sink = None
    if d and d.connected:
        sink = 'mock' if bluez.mock else await audio.sink_for(mac)
    if not sink:
        raise api_error(409, 'speaker_not_connected', 'The speaker is not connected')
    z = next((z for z in store.zones.values() if z.adapter_id == adapter_id and z.device_mac == mac.upper()), None)
    # Software volume scales only snapclient's stream (the sink stays at 100%), so apply the zone's volume here too.
    percent = z.volume if z and z.effective_volume_mode == VolumeMode.SOFTWARE else None
    if bluez.mock:
        return {'ok': True}
    try:
        await chime.play(sink, percent)
    except ChimeError as e:
        store.event(
            'warning',
            'audio',
            'Test sound failed',
            code='audio.test_sound_failed',
            zone_id=z.id if z else None,
            sink=sink,
            error=str(e),
        )
        raise api_error(502, 'test_sound_failed', f'Test sound failed: {e}', error=str(e)) from e
    return {'ok': True}


@router.post('/api/v1/devices/{mac}/forget/arm')
async def arm_forget(mac: str, adapter_id: str):
    store.remove_armed[store.key(adapter_id, mac)] = time.time() + 30
    return {'ok': True, 'expires_in': 30}


@router.post('/api/v1/devices/{mac}/forget/confirm')
async def confirm_forget(mac: str, adapter_id: str, remove_zone: bool = False):
    key = store.key(adapter_id, mac)
    if store.remove_armed.get(key, 0) < time.time():
        raise api_error(400, 'confirmation_expired', 'Confirmation expired')
    related = [z.id for z in store.zones.values() if z.adapter_id == adapter_id and z.device_mac.upper() == mac.upper()]
    if related and not remove_zone:
        raise api_error(409, 'speaker_has_zone', 'The speaker is used by a zone; confirm removing the zone')
    for zid in related:
        await delete_zone(zid)
    await bluez.remove(adapter_id, mac)
    await phones.forget(adapter_id, mac)
    store.remove_armed.pop(key, None)
    await broadcast()
    return {'ok': True, 'removed_zones': related}
