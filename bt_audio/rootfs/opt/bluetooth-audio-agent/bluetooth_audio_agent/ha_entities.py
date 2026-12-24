"""Zones as Home Assistant entities: what they show and what their commands do (transport: ha_mqtt.py)."""

from __future__ import annotations


from fastapi import HTTPException

from .context import broadcast, ma, phones, snapcast, store
from .music_assistant import player_state
from .api_zones import playback, release_zone, take_back_zone, volume
from .ha_mqtt import HaMqtt


def ha_zones():
    """What Home Assistant shows, by zone number (ha_mqtt.HaMqtt)."""
    out = {}
    for z in store.zones.values():
        d = store.get(z.adapter_id, z.device_mac)
        p = ma.match(z)
        phone = phones.holder(z.id)
        connected = bool(d and d.connected)
        battery = d.battery if connected else None
        out[z.number] = {
            'name': z.name,
            'battery': z.battery_seen,
            'state': {
                'playing': phones.is_playing(phone) if phone else bool(p) and player_state(p) == 'playing',
                'volume': z.volume,
                'battery': battery,
                'connected': connected,
                'released': z.manual_disconnect,
                'available': {
                    'playback': z.enabled and bool(p or phone),
                    'next': z.enabled and bool(p or phone),
                    'volume': z.enabled and (bool(p) or snapcast.connected),
                    'battery': z.enabled and battery is not None,
                    'connected': z.enabled,
                    'released': z.enabled,
                },
            },
        }
    return out


async def on_ha_command(number, command, payload):
    """A command from a Home Assistant entity of zone `number`."""
    z = next((z for z in store.zones.values() if z.number == number), None)
    if not z:
        return
    try:
        if command == 'playback':
            await playback(z.id, 'play' if payload == 'ON' else 'pause')
        elif command == 'next':
            await playback(z.id, 'next')
        elif command == 'volume':
            await volume(z.id, round(float(payload)))
        elif command == 'released':
            await (release_zone(z.id) if payload == 'ON' else take_back_zone(z.id))
    except Exception as e:  # nobody sees the exception of an MQTT command, so it goes to the events
        detail = e.detail if isinstance(e, HTTPException) and isinstance(e.detail, dict) else {}
        store.event(
            'warning',
            'mqtt',
            'A command from Home Assistant failed',
            code='mqtt.command_failed',
            zone_id=z.id,
            command=command,
            error=detail.get('message') or str(e) or type(e).__name__,
        )
    await broadcast()  # also after a failure: the entity goes back to the real state


def ha_pairing():
    """The phone pairing switch: Home Assistant users without access to the panel add their phones with it."""
    p = phones.pairing_status()
    return {
        'pairing': p['running'],
        'available': bool(p['adapter_id']),
        'attributes': {
            'visible_as': p['visible_as'],
            'visible_seconds': store.settings.phone_pairing_seconds,
            'last_paired': p['last_paired'],
        },
    }


async def on_ha_pairing(payload):
    try:
        await (phones.start_pairing() if payload == 'ON' else phones.stop_pairing())
    except RuntimeError as e:
        store.event(
            'warning',
            'mqtt',
            'A command from Home Assistant failed',
            code='mqtt.command_failed',
            command='phone_pairing',
            error=str(e),
        )
    await broadcast()


ha_mqtt = HaMqtt(store, ha_zones, on_ha_command, pairing=ha_pairing, on_pairing=on_ha_pairing)
