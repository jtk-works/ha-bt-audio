from __future__ import annotations
import asyncio
import os
import re
import time
from pathlib import Path
from uuid import uuid4
from dbus_next.errors import DBusError
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from . import __version__
from .audio_zones import ZoneAudioManager
from .bluez import BluezManager, unwrap
from .models import (
    Adapter,
    AudioClassification,
    ConfigFile,
    DiscoveryStatus,
    SettingsUpdate,
    VolumeMode,
    Zone,
    ZoneConfig,
    ZoneCreate,
    ZoneState,
    now_iso,
)
from . import link_quality
from .state import StateStore
from .supervisor import ZoneSupervisor
from .music_assistant import MAError, MusicAssistantClient, ma_player_id, normalize_url, player_state
from .naming import player_name
from .playback_resume import PlaybackResume
from .snapcast_control import SnapcastControl
from .volume_sync import VolumeSync
from .access import IngressOnly
from .adapter_info import adapter_info
from .avrcp_player import decide
from .ha_mqtt import HaMqtt
from .keep_awake import KeepAwake
from .numbering import assign_numbers, set_number
from .chime import Chime, ChimeError

app = FastAPI(title='BT Audio', version=__version__)
STATIC_DIR = Path(__file__).resolve().parent.parent / 'static'
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')
store = StateStore(os.getenv('BT_AUDIO_STATE', '/data/state.json'), os.getenv('BT_AUDIO_LOG', '/data/events.jsonl'))
clients = []
audio = ZoneAudioManager(store)
ma = MusicAssistantClient(store)
discovery_task = None
discovery_lock = asyncio.Lock()
monitor_task = None


def snapcast_control_address():
    return audio.normalize_snapserver(None, None)[0], int(store.settings.snapserver_control_port)


async def _snapcast_volume(client_id, percent, muted):
    await volume_sync.on_snapcast_volume(client_id, percent, muted)


def api_error(status, code, message, **params):
    """HTTP error for the panel: `code` is the i18n key errors.<code>; `message` is English for other API clients."""
    return HTTPException(status, {'code': code, 'message': message, 'params': params})


rejected_clients = set()


def _log_rejected(ip, path):
    if ip not in rejected_clients:  # once per address: LAN scanners must not flood the events
        rejected_clients.add(ip)
        store.event(
            'warning',
            'security',
            'Rejected a connection from outside HA Ingress',
            code='security.rejected',
            ip=ip,
            path=path,
        )


app.add_middleware(IngressOnly, allow_lan=lambda: store.settings.allow_lan_api, on_reject=_log_rejected)
snapcast = SnapcastControl(store, snapcast_control_address, _snapcast_volume)
volume_sync = VolumeSync(store, audio, snapcast)
resume = PlaybackResume(store, ma)
keep_awake = KeepAwake(store, audio)
chime = Chime(audio)


async def broadcast():
    ha_mqtt.changed()
    data = status()
    for ws in list(clients):
        try:
            await ws.send_json({'type': 'status', 'data': data})
        except Exception:
            if ws in clients:
                clients.remove(ws)


bluez = BluezManager(store, broadcast)
supervisors = ZoneSupervisor(store, bluez, audio, broadcast, volume_sync)
bluez.on_connection.append(supervisors.on_connection)
audio.on_exit = supervisors.on_snapclient_exit
bluez.on_transport_volume.append(volume_sync.on_transport_volume)
connected_at = {}  # (adapter, MAC) -> time.monotonic() of the last connection


async def _track_connection(adapter, mac, connected):
    if connected:
        connected_at[(adapter, mac.upper())] = time.monotonic()
        await (
            enforce_single_device()
        )  # a device that connected by itself (e.g. a speaker reconnecting) is caught at once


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
    """Whether any zone on the adapter plays in MA: the state the adapter's AVRCP player reports to speakers."""
    return any(
        (p := ma.match(z)) and player_state(p) == 'playing' for z in store.zones.values() if z.adapter_id == adapter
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


def ha_zones():
    """What Home Assistant shows, by zone number (ha_mqtt.HaMqtt)."""
    out = {}
    for z in store.zones.values():
        d = store.get(z.adapter_id, z.device_mac)
        p = ma.match(z)
        connected = bool(d and d.connected)
        battery = d.battery if connected else None
        out[z.number] = {
            'name': z.name,
            'battery': z.battery_seen,
            'state': {
                'playing': bool(p) and player_state(p) == 'playing',
                'volume': z.volume,
                'battery': battery,
                'connected': connected,
                'released': z.manual_disconnect,
                'available': {
                    'playback': z.enabled and bool(p),
                    'next': z.enabled and bool(p),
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


ha_mqtt = HaMqtt(store, ha_zones, on_ha_command)
ma.on_player_changed.append(ha_mqtt.changed)  # play/pause shows in Home Assistant at once, not at the next tick


bluez.on_connection.append(_track_connection)
bluez.on_avrcp_command = on_avrcp_command


def is_audio(d):
    return d.audio_classification in (AudioClassification.CONFIRMED, AudioClassification.PROBABLE)


def audio_lists(adapter_id=None):
    paired = []
    new = []
    for d in store.devices.values():
        if (not adapter_id or d.adapter_id == adapter_id) and is_audio(d):
            paired.append(d)
    for d in store.discovered.values():
        if (not adapter_id or d.adapter_id == adapter_id) and is_audio(d) and not (d.paired or d.trusted):
            new.append(d)
    paired.sort(key=lambda x: x.name.lower())
    new.sort(key=lambda x: x.name.lower())
    return paired, new


def is_connected_audio(d):
    return d.connected and d.adapter_id and (is_audio(d) or bool(d.audio_profiles))


def shared_adapters():
    """Adapters with 2+ connected audio devices (speakers, headphones, phones): they share the Bluetooth bandwidth,
    which causes dropouts."""
    by_adapter = {}
    for d in store.devices.values():
        if is_connected_audio(d):
            by_adapter.setdefault(d.adapter_id, []).append(d)
    return {a: sorted(ds, key=lambda x: x.mac) for a, ds in by_adapter.items() if len(ds) > 1}


shared_reported = {}  # adapter_id -> MACs already reported, so the event is written once per change


def report_shared_adapters():
    current = shared_adapters()
    for adapter_id, devices in current.items():
        macs = tuple(d.mac for d in devices)
        if shared_reported.get(adapter_id) != macs:
            shared_reported[adapter_id] = macs
            store.event(
                'warning',
                'adapter',
                f'Adapter {adapter_id} is connected to {len(devices)} audio devices; they share the bandwidth',
                code='adapter.shared',
                adapter=adapter_id,
                count=len(devices),
                devices=', '.join(d.alias or d.name for d in devices),
            )
    for adapter_id in [a for a in shared_reported if a not in current]:
        del shared_reported[adapter_id]
        store.event(
            'info',
            'adapter',
            f'Adapter {adapter_id} serves a single audio device again',
            code='adapter.shared_cleared',
            adapter=adapter_id,
        )


LINK_INTERVAL = 15  # s between signal readings of connected devices
link_errors = {}  # adapter_id -> last error, so a failing adapter is reported once and not every cycle


def set_link(d, rssi):
    d.link_rssi = rssi
    d.link_percent = None if rssi is None else link_quality.percent_from_link(rssi)
    d.link_quality = None if rssi is None else link_quality.label(d.link_percent)
    if rssi is not None:
        d.link_updated_at = now_iso()


async def refresh_link_quality():
    """Signal of connected audio devices. A failure is reported once per adapter and hides the value."""
    for d in list(store.devices.values()):
        if not (d.connected and d.adapter_id and (is_audio(d) or d.audio_profiles)):
            set_link(d, None)
            continue
        if bluez.mock:
            set_link(d, -4)
            continue
        try:
            set_link(d, await asyncio.to_thread(link_quality.read_link_rssi, d.adapter_id, d.mac))
            link_errors.pop(d.adapter_id, None)
        except (OSError, link_quality.LinkQualityError) as e:
            set_link(d, None)
            error = f'{type(e).__name__}: {e}'
            if link_errors.get(d.adapter_id) != error:
                link_errors[d.adapter_id] = error
                store.event(
                    'warning',
                    'signal',
                    'Cannot read the signal of a connected device',
                    code='signal.unavailable',
                    adapter=d.adapter_id,
                    error=error,
                )


EXTRA_REPORT_EVERY = 600  # s: a speaker that keeps reconnecting by itself is logged once per 10 minutes
extra_reported = {}  # (adapter, MAC) -> time.monotonic() of the last event


def adapter_taken(adapter_id, exclude_zone=None):
    """With single_device_per_adapter: the enabled zone already on the adapter. Without it, adapters take any number
    of zones (their speakers share the bandwidth)."""
    if not store.settings.single_device_per_adapter:
        return None
    return next(
        (z for z in store.zones.values() if z.enabled and z.adapter_id == adapter_id and z.id != exclude_zone), None
    )


def zones_sharing_adapters(zones):
    """adapter_id -> enabled zones, for adapters with two or more."""
    by_adapter = {}
    for z in zones:
        if z.enabled:
            by_adapter.setdefault(z.adapter_id, []).append(z)
    return {a: zs for a, zs in by_adapter.items() if len(zs) > 1}


def zone_mac(adapter_id):
    z = next((x for x in store.zones.values() if x.adapter_id == adapter_id), None)
    return z.device_mac.upper() if z else None


def adapter_holder(adapter_id, exclude_mac=None):
    """The connected audio device that keeps the adapter: its zone's speaker, otherwise the one connected first."""
    devices = [
        d
        for d in store.devices.values()
        if d.adapter_id == adapter_id and is_connected_audio(d) and d.mac.upper() != (exclude_mac or '').upper()
    ]
    if not devices:
        return None
    zm = zone_mac(adapter_id)
    zone_speaker = next((d for d in devices if d.mac.upper() == zm), None)
    return zone_speaker or min(devices, key=lambda d: connected_at.get((adapter_id, d.mac.upper()), 0.0))


def adapter_blocked_for(adapter_id, mac):
    """With single_device_per_adapter: the device already holding the adapter, unless `mac` is the zone's speaker."""
    if not store.settings.single_device_per_adapter or mac.upper() == zone_mac(adapter_id):
        return None
    return adapter_holder(adapter_id, exclude_mac=mac)


async def enforce_single_device():
    if not store.settings.single_device_per_adapter:
        return
    for adapter_id, devices in shared_adapters().items():
        keep = adapter_holder(adapter_id)
        for d in devices:
            if d is keep:
                continue
            name, kept = d.alias or d.name, keep.alias or keep.name
            try:
                await bluez.disconnect(adapter_id, d.mac)
            except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
                store.event(
                    'warning',
                    'adapter',
                    f'Could not disconnect {name} from {adapter_id}',
                    code='adapter.extra_disconnect_failed',
                    adapter=adapter_id,
                    device=name,
                    error=str(e) or type(e).__name__,
                )
                continue
            key, now = (adapter_id, d.mac.upper()), time.monotonic()
            if now - extra_reported.get(key, -EXTRA_REPORT_EVERY) >= EXTRA_REPORT_EVERY:
                extra_reported[key] = now
                store.event(
                    'warning',
                    'adapter',
                    f'Disconnected {name} from {adapter_id}: the adapter already serves {kept}',
                    code='adapter.extra_disconnected',
                    adapter=adapter_id,
                    device=name,
                    kept=kept,
                )


def update_counts():
    paired, new = audio_lists(store.discovery.adapter_id)
    store.discovery.paired_audio_count = len(paired)
    store.discovery.new_audio_count = len(new)
    if store.discovery.deadline_epoch:
        store.discovery.remaining_seconds = max(0, int(store.discovery.deadline_epoch - time.time()))


def now_playing(p):
    """Title and artist of the MA player's current media (MA Player.current_media), for the card."""
    media = (p or {}).get('current_media') or {}
    title = media.get('title')
    return {'title': title, 'artist': media.get('artist') or None} if title else None


def is_grouped(p):
    """Whether the MA player plays in a group/sync. The field names differ between MA versions."""
    if not p:
        return False
    if p.get('synced_to'):
        return True
    own = p.get('player_id')
    return any(m != own for key in ('group_childs', 'group_members') for m in (p.get(key) or []))


def status():
    update_counts()
    paired, new = audio_lists()
    return {
        'version': __version__,
        'settings': store.settings.public(),
        'adapters': [x.model_dump() for x in store.adapters.values()],
        'paired_audio_devices': [x.model_dump() for x in paired],
        'new_audio_devices': [x.model_dump() for x in new],
        'discovery': store.discovery.model_dump(),
        'shared_adapters': [
            {'adapter': a, 'devices': [{'mac': d.mac, 'name': d.alias or d.name} for d in ds]}
            for a, ds in shared_adapters().items()
        ],
        'zones': [
            {
                **x.model_dump(),
                'player_name': player_name(x, store.zones.values(), store.settings.player_name_suffix),
                'expected_ma_player_id': x.music_assistant_player_id or ma_player_id(x.snapclient_id),
                'music_assistant_match': ma.match_kind(x),
                'now_playing': now_playing(ma.match(x)),
                'grouped': is_grouped(ma.match(x)),
                'snapcast_latency': snapcast.latencies.get(x.snapclient_id),
            }
            for x in store.zones.values()
        ],
        'events': [x.model_dump() for x in store.events[-100:]],
        'services': {
            'music_assistant': {
                'connected': ma.connected,
                'error': ma.last_error,
                'server_version': ma.server_info.get('server_version'),
            },
            'snapcast_control': {'connected': snapcast.connected, 'error': snapcast.last_error},
            'ha_mqtt': ha_mqtt.public(),
        },
    }


async def refresh_adapters():
    current = {}
    if bluez.mock:  # two adapters, like a typical test HAOS: click through the UI locally without hardware
        for i, addr, hw in (
            ('hci0', '00:11:22:33:44:55', None),
            ('hci1', '00:11:22:33:44:66', 'TP-Link UB500 Adapter'),
        ):
            current[i] = Adapter(
                id=i, path='/mock/' + i, address=addr, name='Mock ' + i, hardware=hw, builtin=not hw, powered=True
            )
    for path, ifs in ({} if bluez.mock else await bluez.objects()).items():
        p = unwrap(ifs.get('org.bluez.Adapter1', {})) if isinstance(ifs, dict) else {}
        if p:
            i = path.rsplit('/', 1)[-1]
            hardware, builtin = adapter_info(i)
            current[i] = Adapter(
                hardware=hardware,
                builtin=builtin,
                id=i,
                path=path,
                address=p.get('Address'),
                name=p.get('Name') or i,
                alias=p.get('Alias'),
                powered=bool(p.get('Powered')),
                discovering=bool(p.get('Discovering')),
                pairable=bool(p.get('Pairable')),
                discoverable=bool(p.get('Discoverable')),
            )
    for z in store.zones.values():
        if z.enabled and z.adapter_id in current and not current[z.adapter_id].zone_id:
            current[z.adapter_id].zone_id = z.id
    store.adapters = current
    store.save()
    await bluez.register_media_players(list(current))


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


MONITOR_FIELDS = (
    'battery_seen',
    'streaming',
    'playback_state',
    'music_assistant_available',
    'music_assistant_player_id',
    'volume',
)
monitor_errors = {}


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
    latencies = {z.snapclient_id: z.latency_ms for z in zones if z.snapclient_id and z.latency_ms is not None}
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
        for z in list(store.zones.values()):
            before = tuple(getattr(z, f) for f in MONITOR_FIELDS)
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


@app.on_event('startup')
async def startup():
    global monitor_task
    # Settings live in /data/state.json and are changed in the panel (⚙), not in the add-on configuration.
    await bluez.init()
    await refresh_adapters()
    store.save()
    ma.start()
    snapcast.start()
    ha_mqtt.start()
    for z in store.zones.values():
        supervisors.start(z.id)
    monitor_task = asyncio.create_task(monitor())


@app.on_event('shutdown')
async def shutdown():
    await ha_mqtt.stop()  # marks the entities as unavailable


@app.get('/api/v1/health')
async def health():
    return {'ok': True, 'version': __version__, 'music_assistant': ma.connected, 'snapcast_control': snapcast.connected}


@app.get('/api/v1/status')
async def get_status():
    await bluez.refresh_devices()
    await refresh_adapters()
    return status()


@app.get('/api/v1/devices/audio')
async def get_audio_devices(adapter_id: str | None = None):
    await bluez.refresh_devices()
    p, n = audio_lists(adapter_id)
    return {'paired': [x.model_dump() for x in p], 'new': [x.model_dump() for x in n]}


@app.get('/api/v1/settings')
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
    store.save()
    if (s.music_assistant_url, s.music_assistant_token) != before_ma:
        await ma.restart()
    if (s.snapserver_host, s.snapserver_control_port) != before_snap:
        await snapcast.restart()


@app.put('/api/v1/settings')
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


@app.get('/api/v1/config/export')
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


@app.post('/api/v1/config/import')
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


@app.post('/api/v1/discovery/sessions')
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


@app.delete('/api/v1/discovery/sessions/{sid}')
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


@app.post('/api/v1/devices/{mac}/pair')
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


def clear_release(z):
    z.manual_disconnect, z.released_until = False, None


@app.post('/api/v1/devices/{mac}/connect')
async def connect_device(mac: str, adapter_id: str):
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


@app.post('/api/v1/devices/{mac}/disconnect')
async def disconnect_device(mac: str, adapter_id: str):
    await bluez.disconnect(adapter_id, mac)
    await broadcast()
    return {'ok': True}


@app.post('/api/v1/devices/{mac}/test-sound')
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


@app.post('/api/v1/devices/{mac}/forget/arm')
async def arm_forget(mac: str, adapter_id: str):
    store.remove_armed[store.key(adapter_id, mac)] = time.time() + 30
    return {'ok': True, 'expires_in': 30}


@app.post('/api/v1/devices/{mac}/forget/confirm')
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
    store.remove_armed.pop(key, None)
    await broadcast()
    return {'ok': True, 'removed_zones': related}


@app.get('/api/v1/snapserver/test')
async def test_snapserver(host: str, port: int = 1704):
    return await audio.test_snapserver(host, port)


@app.get('/api/v1/music-assistant/test')
async def test_ma():
    r = await ma.test()
    r['zones'] = {z.name: (ma.match(z) or {}).get('player_id') for z in store.zones.values()}
    r['snapcast_control'] = {'connected': snapcast.connected, 'error': snapcast.last_error}
    return r


@app.get('/api/v1/zones')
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


@app.post('/api/v1/zones')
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


@app.put('/api/v1/zones/{zid}')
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


@app.delete('/api/v1/zones/{zid}')
async def delete_zone(zid: str):
    if zid not in store.zones:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    await supervisors.stop(zid)
    await keep_awake.stop(zid)
    del store.zones[zid]
    store.save()
    await refresh_adapters()
    await broadcast()
    return {'ok': True}


@app.post('/api/v1/zones/{zid}/repair')
async def repair(zid: str):
    z = store.zones.get(zid)
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    clear_release(z)
    await supervisors.stop(zid)
    supervisors.start(zid)
    return {'ok': True}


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


@app.post('/api/v1/zones/{zid}/release')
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


@app.post('/api/v1/zones/{zid}/take-back')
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


@app.post('/api/v1/zones/{zid}/latency/{ms}')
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


@app.post('/api/v1/zones/{zid}/volume/{value}')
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


@app.post('/api/v1/zones/{zid}/playback/{command}')
async def playback(zid: str, command: str):
    z = store.zones.get(zid)
    p = ma.match(z) if z else None
    if not z:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    if not p:
        raise api_error(503, 'ma_player_not_found', 'Music Assistant player not found')
    if command not in ('play', 'pause', 'next', 'previous'):
        raise api_error(400, 'unsupported_command', 'Unsupported command')
    try:
        await ma.action(p['player_id'], command)
    except MAError as e:
        raise api_error(502, 'ma_command_failed', f'Music Assistant rejected the command: {e}', error=str(e)) from e
    return {'ok': True}


@app.get('/api/v1/diagnostics/audio')
async def diag_audio():
    return await audio.diagnostics()


@app.get('/api/v1/diagnostics/bluetooth')
async def diag_bt():
    return {
        'adapters': [x.model_dump() for x in store.adapters.values()],
        'paired': [x.model_dump() for x in store.devices.values()],
        'discovered': [x.model_dump() for x in store.discovered.values()],
    }


@app.get('/api/v1/diagnostics/bundle')
async def bundle():
    return {
        'status': status(),
        'audio': await audio.diagnostics(),
        'music_assistant_players': ma.summary(),
        'secrets_redacted': True,
    }


@app.websocket('/ws')
async def ws(w: WebSocket):
    await w.accept()
    clients.append(w)
    await w.send_json({'type': 'status', 'data': status()})
    try:
        while True:
            await w.receive_text()
    except WebSocketDisconnect:
        if w in clients:
            clients.remove(w)


@app.get('/', response_class=HTMLResponse)
async def ui():
    # ?v=<version> in the app.js/app.css links: after an update the browser does not keep the old UI cached.
    html = (STATIC_DIR / 'index.html').read_text('utf-8')
    return HTMLResponse(html.replace('{{VERSION}}', __version__), headers={'Cache-Control': 'no-cache'})
