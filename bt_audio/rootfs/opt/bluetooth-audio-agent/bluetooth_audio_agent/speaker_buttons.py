"""Speaker buttons (AVRCP) -> Music Assistant."""

from __future__ import annotations

import asyncio
import time

from dbus_next.errors import DBusError

from .context import bluez, connected_at, ma, phones, store
from .avrcp_player import decide
from .music_assistant import MAError, player_state


def group_leader(p, players):
    """MA player id that leads `p`'s sync group (its own id when not grouped)."""
    if p.get('synced_to'):
        return p['synced_to']
    for q in players:
        if q is not p and p.get('player_id') in (q.get('group_childs') or q.get('group_members') or []):
            return q.get('player_id')
    return p.get('player_id')


def avrcp_targets(zones, players, connected_at, adapter):
    """Zones a speaker button on `adapter` goes to. BlueZ does not say which speaker sent it, so with several zones
    on the adapter: the zones whose MA player plays (one per MA sync group: the leader passes it on), otherwise the
    zone whose speaker connected last (the speaker just switched on). `players`: zone id -> MA player or None."""
    zones = [z for z in zones if z.adapter_id == adapter]
    if len(zones) <= 1:
        return zones
    zones = [z for z in zones if z.enabled] or zones
    playing = [z for z in zones if players.get(z.id) and player_state(players[z.id]) == 'playing']
    if playing:
        out, leaders = [], set()
        for z in playing:
            leader = group_leader(players[z.id], [players[x.id] for x in playing])
            if leader not in leaders:
                leaders.add(leader)
                out.append(z)
        return out
    return [max(zones, key=lambda z: connected_at.get((adapter, z.device_mac.upper()), 0.0))]


def adapter_playing(adapter):
    """Whether any zone on the adapter plays (MA or a phone): the state its AVRCP player reports to speakers."""
    return any(
        (key and phones.is_playing(key)) or (not key and (p := ma.match(z)) and player_state(p) == 'playing')
        for z in store.zones.values()
        if z.adapter_id == adapter
        for key in [phones.holder(z.id)]
    )


async def button_to_phone(z, key, command):
    """The zone plays a phone's music, so its speaker's buttons control the phone."""
    t = connected_at.get((z.adapter_id, z.device_mac.upper()))
    action = decide(command, phones.is_playing(key), time.monotonic() - t if t else None)
    if not action:
        return
    try:
        await phones.command(key, action)
    except (DBusError, RuntimeError, asyncio.TimeoutError) as e:
        store.event(
            'warning',
            'phone',
            'The phone rejected the command from the speaker',
            code='phone.command_failed',
            zone_id=z.id,
            action=action,
            error=str(e) or type(e).__name__,
        )


async def on_avrcp_command(adapter, command):
    # Speaker button (AVRCP) -> Music Assistant.
    zones = [x for x in store.zones.values() if x.adapter_id == adapter]
    if not zones:
        store.event(
            'info',
            'avrcp',
            'Speaker button on an adapter without a zone',
            code='avrcp.no_zone',
            adapter_id=adapter,
            command=command,
        )
        return
    held = {phones.holder(z.id): z for z in zones if phones.holder(z.id)}  # one zone per phone
    if held:
        for key, z in held.items():
            await button_to_phone(z, key, command)
        return
    players = {z.id: ma.match(z) for z in zones}
    for z in avrcp_targets(zones, players, connected_at, adapter):
        await avrcp_to_zone(adapter, z, players[z.id], command)


async def avrcp_to_zone(adapter, z, p, command):
    if not p:
        store.event(
            'warning',
            'avrcp',
            'Speaker button: no Music Assistant player',
            code='avrcp.no_player',
            zone_id=z.id,
            command=command,
        )
        return
    playing = player_state(p) == 'playing'
    t = connected_at.get((adapter, z.device_mac.upper()))
    action = decide(command, playing, time.monotonic() - t if t else None)
    store.event(
        'info',
        'avrcp',
        'Speaker button',
        code='avrcp.button',
        zone_id=z.id,
        command=command,
        action=action,
        ma_state=player_state(p),
    )
    if not action:
        return
    try:
        await ma.action(p['player_id'], action)
    except (MAError, ConnectionError, asyncio.TimeoutError) as e:
        store.event(
            'warning',
            'avrcp',
            'Music Assistant rejected the command from the speaker',
            code='avrcp.ma_rejected',
            zone_id=z.id,
            action=action,
            error=str(e),
        )
        return
    if action in ('play', 'pause'):  # optimistic, so a quick second press toggles back
        p['playback_state'] = p['state'] = 'playing' if action == 'play' else 'paused'
        player = bluez.media_players.get(adapter)
        if player:
            player.set_playing(adapter_playing(adapter))
