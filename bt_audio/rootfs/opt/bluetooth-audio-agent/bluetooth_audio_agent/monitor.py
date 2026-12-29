"""The loop that runs every 3 s: zone state, routing, player names, signal."""

from __future__ import annotations

import asyncio
import time


from .context import audio, bluez, broadcast, esp, esp_flash, keep_awake, ma, phones, resume, snapcast, store, usb_watch
from .models import now_iso
from .music_assistant import player_state
from .naming import player_name
from .adapters import LINK_INTERVAL, enforce_single_device, refresh_link_quality, report_shared_adapters
from .speaker_buttons import adapter_playing


MONITOR_FIELDS = (
    'battery_seen',
    'streaming',
    'playback_state',
    'music_assistant_available',
    'music_assistant_player_id',
    'volume',
)


monitor_errors = {}
esp_latency: set[str] = set()  # snapclients whose latency we set only because of an ESP32


def wanted_latencies(zones) -> dict[str, int]:
    """The zone's own offset plus the sound buffer of its ESP32, so the speaker stays in time with the others."""
    out = {}
    for z in zones:
        if not z.snapclient_id:
            continue
        delay = esp.delay(z.adapter_id)
        if z.latency_ms is not None or delay:
            out[z.snapclient_id] = (z.latency_ms or 0) + delay
        elif z.snapclient_id in esp_latency:
            out[z.snapclient_id] = 0
        if delay:
            esp_latency.add(z.snapclient_id)
    return out


async def sync_snapcast_clients():
    """Client name in Snapserver = player name in MA (without it MA shows the container hostname), and the latency
    offset from the speaker settings. Repeated every monitor tick, so a reconnected snapclient gets both again."""
    zones = list(store.zones.values())
    suffix = store.settings.player_name_suffix
    wanted = {z.snapclient_id: player_name(z, zones, suffix) for z in zones if z.snapclient_id}
    try:
        for client_id in await snapcast.sync_names(wanted):
            store.event(
                'info',
                'snapcast_control',
                'Player name set',
                code='snapcast.name_set',
                client_id=client_id,
                name=wanted[client_id],
            )
    except (ConnectionError, RuntimeError, asyncio.TimeoutError) as e:
        if monitor_errors.get('names') != str(e):
            store.event(
                'warning',
                'snapcast_control',
                'Could not set the player name',
                code='snapcast.name_failed',
                error=str(e),
            )
        monitor_errors['names'] = str(e)
    latencies = wanted_latencies(zones)
    try:
        for client_id in await snapcast.sync_latencies(latencies):
            store.event(
                'info',
                'snapcast_control',
                'Latency offset set',
                code='snapcast.latency_set',
                client_id=client_id,
                latency_ms=latencies[client_id],
            )
        monitor_errors.pop('latency', None)
    except (ConnectionError, RuntimeError, asyncio.TimeoutError) as e:
        if monitor_errors.get('latency') != str(e):
            store.event(
                'warning',
                'snapcast_control',
                'Could not set the latency offset',
                code='snapcast.latency_failed',
                error=str(e),
            )
        monitor_errors['latency'] = str(e)


async def monitor():
    next_link = 0.0
    while True:
        changed = False
        if time.monotonic() >= next_link:
            next_link = time.monotonic() + LINK_INTERVAL
            await refresh_link_quality()
            await esp_flash.tick()
            boards = {b['adapter_id'] for b in esp.public()}
            usb_watch.tick({d.adapter_id for d in store.devices.values() if d.connected and d.adapter_id} - boards)
        for z in list(store.zones.values()):
            before = tuple(getattr(z, f) for f in MONITOR_FIELDS)
            was_streaming = z.streaming
            try:
                st = await audio.stream_status(z)
                z.streaming = bool(st['streaming'])
                z.playback_state = st['state']
                p = ma.match(z)
                if p:
                    z.music_assistant_available = True
                    z.music_assistant_player_id = p.get('player_id')
                    state = player_state(p)
                    z.playback_state = state
                    z.streaming = state == 'playing'
                    z.volume = int(p['volume_level']) if p.get('volume_level') is not None else z.volume
                else:
                    z.music_assistant_available = False
                if z.streaming and not was_streaming and not z.phone:
                    z.last_played_at = now_iso()
                d = store.get(z.adapter_id, z.device_mac)
                if d and d.connected and d.battery is not None:
                    z.battery_seen = True
                resume.observe(z, p)
                monitor_errors.pop(z.id, None)
                player = bluez.media_players.get(z.adapter_id)
                if player and p:
                    player.set_playing(adapter_playing(z.adapter_id))  # state for the speaker (AVRCP)
            except Exception as e:  # the monitor must not die; the error is logged once, not every 3 s
                if monitor_errors.get(z.id) != str(e):
                    store.event(
                        'warning',
                        'monitor',
                        'Zone monitor error',
                        code='monitor.error',
                        zone_id=z.id,
                        error=f'{type(e).__name__}: {e}',
                    )
                monitor_errors[z.id] = str(e)
            changed = changed or before != tuple(getattr(z, f) for f in MONITOR_FIELDS)
        try:
            await keep_awake.reconcile(list(store.zones.values()))
            monitor_errors.pop('keep_awake', None)
        except Exception as e:  # the monitor must not die; logged once, not every 3 s
            if monitor_errors.get('keep_awake') != str(e):
                store.event(
                    'warning', 'monitor', 'Zone monitor error', code='monitor.error', error=f'{type(e).__name__}: {e}'
                )
            monitor_errors['keep_awake'] = str(e)
        try:
            await phones.reconcile()
            monitor_errors.pop('phones', None)
        except Exception as e:  # the monitor must not die; logged once, not every 3 s
            if monitor_errors.get('phones') != str(e):
                store.event(
                    'warning', 'monitor', 'Zone monitor error', code='monitor.error', error=f'{type(e).__name__}: {e}'
                )
            monitor_errors['phones'] = str(e)
        try:
            for move in await audio.correct_routing(list(store.zones.values()), keep_awake.sinks):
                store.event(
                    'info',
                    'audio',
                    'Stream moved back to its output',
                    code='audio.stream_moved_back',
                    zone_id=move.pop('zone_id'),
                    **move,
                )
            monitor_errors.pop('routing', None)
        except Exception as e:  # the monitor must not die; logged once, not every 3 s
            if monitor_errors.get('routing') != str(e):
                store.event(
                    'warning', 'monitor', 'Zone monitor error', code='monitor.error', error=f'{type(e).__name__}: {e}'
                )
            monitor_errors['routing'] = str(e)
        if changed:
            store.save()  # write only after a change (SD card)
        await enforce_single_device()
        report_shared_adapters()
        await sync_snapcast_clients()  # a snapclient may have just (re)connected to Snapserver
        await broadcast()
        await asyncio.sleep(3)
