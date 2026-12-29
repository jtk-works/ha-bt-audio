"""Adapters and the audio devices on them: lists, signal, the one-device limit."""

from __future__ import annotations

import asyncio
import time
from collections import deque

from dbus_next.errors import DBusError

from . import link_quality
from .context import bluez, connected_at, esp, phones, store
from .adapter_info import adapter_info
from .bluez import unwrap
from .models import Adapter, AudioClassification, now_iso
from .naming import visible_name


def is_audio(d):
    """A speaker or headphones; phones that play on the zones have their own list (phones.py)."""
    return not phones.is_phone(d.adapter_id, d.mac) and d.audio_classification in (
        AudioClassification.CONFIRMED,
        AudioClassification.PROBABLE,
    )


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


def update_counts():
    paired, new = audio_lists(store.discovery.adapter_id)
    store.discovery.paired_audio_count = len(paired)
    store.discovery.new_audio_count = len(new)
    if store.discovery.deadline_epoch:
        store.discovery.remaining_seconds = max(0, int(store.discovery.deadline_epoch - time.time()))


def is_connected_audio(d):
    # Our phones share the adapter on purpose: they are not limited to it and never disconnected.
    if not d.connected or not d.adapter_id or phones.is_phone(d.adapter_id, d.mac):
        return False
    return is_audio(d) or bool(d.audio_profiles)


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


link_errors = {}  # (adapter, MAC) -> last error, so it is reported once and not every cycle
ghosts = set()  # (adapter, MAC) that BlueZ calls connected and the kernel does not know, at the last reading


link_history = deque(maxlen=720)  # an hour or more of readings, for the diagnostics


def set_link(d, rssi, central=None, **more):
    d.link_rssi, d.link_central = rssi, central
    d.link_percent = None if rssi is None else link_quality.percent_from_link(rssi)
    d.link_quality = None if rssi is None else link_quality.label(d.link_percent)
    if rssi is not None:
        d.link_updated_at = now_iso()
        phone = phones.is_phone(d.adapter_id, d.mac)
        link_history.append(
            {'time': now_iso(), 'adapter': d.adapter_id, 'phone': phone, 'rssi': rssi, 'central': central, **more}
        )


async def end_ghost(d):
    """The kernel sometimes gives up a connection without telling BlueZ. The device then looks connected and cannot come
    back. At the second reading in a row, because one may fall between two changes."""
    key = (d.adapter_id, d.mac)
    if key not in ghosts:
        ghosts.add(key)
        return
    ghosts.discard(key)
    try:
        await bluez.disconnect(*key)
    except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
        if link_errors.get(key) != str(e):
            link_errors[key] = str(e)
            store.event(
                'warning',
                'signal',
                'Cannot read the signal of a connected device',
                code='signal.unavailable',
                adapter=d.adapter_id,
                error=str(e),
            )
        return
    store.event(
        'warning',
        'bluetooth',
        'A device counted as connected although it was gone',
        code='bluetooth.ghost',
        name=d.alias or d.name or d.mac,
    )


async def refresh_link_quality():
    """Signal of connected audio devices. A failure is reported once per adapter and hides the value."""
    for d in list(store.devices.values()):
        if not (
            d.connected and d.adapter_id and (is_audio(d) or d.audio_profiles or phones.is_phone(d.adapter_id, d.mac))
        ):
            set_link(d, None)
            continue
        if bluez.mock:
            set_link(d, -4)
            continue
        try:
            set_link(d, **await asyncio.to_thread(link_quality.read_link, d.adapter_id, d.mac))
            link_errors.pop((d.adapter_id, d.mac), None)
            ghosts.discard((d.adapter_id, d.mac))
        except FileNotFoundError:
            set_link(d, None)
            await end_ghost(d)
        except (OSError, link_quality.LinkQualityError) as e:
            set_link(d, None)
            error = f'{type(e).__name__}: {e}'
            if link_errors.get((d.adapter_id, d.mac)) != error:
                link_errors[d.adapter_id, d.mac] = error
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


async def track_connection(adapter, mac, connected):
    if connected:
        connected_at[(adapter, mac.upper())] = time.monotonic()
        await (
            enforce_single_device()
        )  # a device that connected by itself (e.g. a speaker reconnecting) is caught at once


alias_errors = {}  # adapter address -> last error, so a failure is reported once


async def name_adapters():
    """Phones see the names of the panel. A name somebody else gave the adapter stays."""
    for a in store.adapters.values():
        address = (a.address or '').upper()
        name = visible_name(a, store.adapters.values(), store.settings.adapter_names)
        if a.alias == name or a.alias not in (None, '', a.name, store.adapter_aliases.get(address)):
            continue
        try:
            await bluez.set_alias(a.id, name)
        except (DBusError, asyncio.TimeoutError, RuntimeError) as e:
            error = str(e) or type(e).__name__
            if alias_errors.get(address) != error:
                alias_errors[address] = error
                store.event(
                    'warning',
                    'adapter',
                    'Could not name the adapter for phones',
                    code='adapter.name_failed',
                    adapter=a.id,
                    error=error,
                )
            continue
        alias_errors.pop(address, None)
        a.alias = store.adapter_aliases[address] = name


def away_id(address):
    """In the place of hciN while an adapter is away and its number belongs to another one. Valid in a D-Bus path."""
    return address.replace(':', '_')


def adapter_moves(known, adapters):
    """Old adapter id -> the one to use now. `known`: number -> address of its last adapter; brought up to date."""
    current = {a.id: a.address.upper() for a in adapters if a.address}
    numbers = {address: i for i, address in current.items()}
    moves = {away_id(address): i for address, i in numbers.items()}
    for i, address in list(known.items()):
        if current.get(i, address) == address and (i in current or address not in numbers):
            continue
        moves[i] = numbers.get(address) or away_id(address)
        del known[i]
    known.update(current)
    return moves


async def follow_adapters():
    """Zones and phones stay with their adapter: the numbers may change places after a restart, or when an ESP32 goes
    away and comes back. The pairing keys belong to the adapter, so with another one nothing would connect."""
    moves = adapter_moves(store.adapter_addresses, store.adapters.values())
    for z in store.zones.values():
        z.adapter_id = moves.get(z.adapter_id, z.adapter_id)
    if any(p.adapter_id in moves for p in store.phones.values()):
        for p in store.phones.values():
            p.adapter_id = moves.get(p.adapter_id, p.adapter_id)
        store.phones = {store.key(p.adapter_id, p.mac): p for p in store.phones.values()}
    if not any(d.adapter_id in moves for d in store.devices.values()):
        return
    await bluez.refresh_devices()  # what BlueZ has now is right already; only the rest is left from before
    for key, d in list(store.devices.items()):
        if d.adapter_id in moves and not d.available:
            del store.devices[key]
            d.adapter_id, d.connected = moves[d.adapter_id], False
            fresh = store.devices.setdefault(store.key(d.adapter_id, d.mac), d)
            fresh.hw_volume = fresh.hw_volume or d.hw_volume


def take_over_zone(adapter_id, mac):
    """The speaker was paired again on this adapter, because the adapter of its zone is gone."""
    for z in store.zones.values():
        if z.device_mac.upper() == mac.upper() and z.adapter_id not in store.adapters and not adapter_taken(adapter_id):
            z.adapter_id = adapter_id
            store.save()


async def refresh_adapters():
    current = {}
    if bluez.mock:  # two adapters, like a typical test HAOS: click through the UI locally without hardware
        for i, addr, hw in (
            ('hci0', '00:11:22:33:44:55', None),
            ('hci1', '00:11:22:33:44:66', 'TP-Link UB500 Adapter'),
        ):
            current[i] = Adapter(
                id=i,
                path='/mock/' + i,
                address=addr,
                name='homeassistant #' + str(int(i[3:]) + 1),
                hardware=hw,
                builtin=not hw,
                powered=True,
            )
        for board in esp.public():
            if board['adapter_id']:
                i = board['adapter_id']
                current[i] = Adapter(
                    id=i,
                    path='/mock/' + i,
                    address=board['address'],
                    name='homeassistant #3',
                    hardware=board['label'],
                    powered=True,
                )
    for path, ifs in ({} if bluez.mock else await bluez.objects()).items():
        p = unwrap(ifs.get('org.bluez.Adapter1', {})) if isinstance(ifs, dict) else {}
        if p:
            i = path.rsplit('/', 1)[-1]
            hardware, builtin = adapter_info(i)
            if board := store.esp_adapters.get((p.get('Address') or '').upper()):
                hardware = board.title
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
    store.adapters = current
    await follow_adapters()
    for z in store.zones.values():
        if z.enabled and z.adapter_id in current and not current[z.adapter_id].zone_id:
            current[z.adapter_id].zone_id = z.id
    await name_adapters()
    store.save()
    await bluez.register_media_players(list(current))


async def esp_adapters_changed():
    """An ESP32 connected or went away. BlueZ needs a few seconds for a new adapter, and may leave it switched off."""
    wanted = {
        live['adapter_id'] for live in esp.live.values() if live.get('state') == 'connected' and 'adapter_id' in live
    }
    for _ in range(10):
        try:
            await refresh_adapters()
        except (DBusError, asyncio.TimeoutError):  # BlueZ is busy with the new adapter
            await asyncio.sleep(1)
            continue
        off = [a for a in wanted if a in store.adapters and not store.adapters[a].powered]
        if wanted <= store.adapters.keys() and not off:
            return
        for adapter_id in off:
            try:
                await bluez.power_on(adapter_id)
            except (DBusError, asyncio.TimeoutError, RuntimeError):  # still starting: the next round tries again
                pass
        await asyncio.sleep(1)
