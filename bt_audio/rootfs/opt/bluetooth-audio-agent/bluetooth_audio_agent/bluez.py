from __future__ import annotations
import asyncio
import os
import re
from typing import Any
from . import link_quality
from .models import AudioClassification, Device, now_iso

AUDIO_UUIDS = {
    '0000110b': 'A2DP Sink',
    '0000110d': 'Advanced Audio',
    '0000110e': 'AVRCP',
    '0000110c': 'AVRCP Target',
    '0000111e': 'Handsfree',
}


def unwrap(v: Any) -> Any:
    if hasattr(v, 'value'):
        return unwrap(v.value)
    if isinstance(v, dict):
        return {unwrap(k): unwrap(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [unwrap(x) for x in v]
    return v


A2DP_SINK_UUID = '0000110b-0000-1000-8000-00805f9b34fb'


def adapter_from_path(path):
    m = re.search(r'/org/bluez/(hci\d+)/', path)
    return m.group(1) if m else None


def device_from_path(path):
    """'/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF/sep1/fd0' -> ('hci0', 'AA:BB:CC:DD:EE:FF')"""
    m = re.search(r'/org/bluez/(hci\d+)/dev_([0-9A-Fa-f]{2}(?:_[0-9A-Fa-f]{2}){5})', path or '')
    return (m.group(1), m.group(2).replace('_', ':').upper()) if m else (None, None)


def avrcp_to_percent(raw):
    return max(0, min(100, round(int(raw) * 100 / 127)))


def signal_quality(r):
    if r is None:
        return None, None
    pct = link_quality.percent_from_dbm(int(r))
    return pct, link_quality.label(pct)


def classify(props, previous=None):
    uuids = [str(x).lower() for x in props.get('UUIDs', []) or []]
    profiles = []
    reasons = []
    for u in uuids:
        for key, label in AUDIO_UUIDS.items():
            if key in u and label not in profiles:
                profiles.append(label)
    cls = props.get('Class')
    major = ((int(cls) >> 8) & 0x1F) if cls is not None else None
    icon = str(props.get('Icon') or '').lower()
    if 'A2DP Sink' in profiles or 'Advanced Audio' in profiles:
        return AudioClassification.CONFIRMED, profiles, ['A2DP UUID']
    if major == 4:
        reasons.append('Audio/Video device class')
    if any(x in icon for x in ('audio', 'headset', 'headphone', 'speaker')):
        reasons.append('BlueZ audio icon')
    if previous and previous.audio_classification == AudioClassification.CONFIRMED:
        return AudioClassification.CONFIRMED, previous.audio_profiles or profiles, ['previously confirmed audio']
    if reasons:
        return AudioClassification.PROBABLE, profiles, reasons
    return (
        (AudioClassification.NOT_AUDIO if uuids or major is not None else AudioClassification.UNKNOWN),
        profiles,
        ['no audio profile'],
    )


async def timed(coro, t=15):
    return await asyncio.wait_for(coro, t)


def in_progress(e: Exception) -> bool:
    """org.bluez.Error.InProgress: dbus_next keeps the error name in `.type`; str(e) is only "Operation already in
    progress"."""
    return 'InProgress' in str(getattr(e, 'type', '') or '') or 'in progress' in str(e).lower()


class BluezManager:
    PAIR_TIMEOUT = 50  # s

    def __init__(self, store, notify=None):
        self.store = store
        self.notify = notify
        self.mock = os.getenv('BT_AUDIO_MOCK', 'false').lower() == 'true'
        self.bus = None
        self.discovery_owned = set()
        self.agent = None
        self.obj_iface = None
        # Event listeners: on_connection(adapter, mac, connected) and on_transport_volume(adapter, mac, percent).
        self.on_connection = []
        self.on_transport_volume = []
        # AVRCP players (MPRIS) per adapter: Play/Pause/Next buttons on the speaker. on_avrcp_command(adapter, command).
        self.media_players = {}
        self.on_avrcp_command = None

    async def init(self):
        if self.mock:
            self.store.upsert(
                Device(
                    mac='F8:5C:7D:BA:36:DE',
                    name='JBL Go 3',
                    adapter_id='hci0',
                    paired=True,
                    trusted=True,
                    available=True,
                    audio_classification=AudioClassification.CONFIRMED,
                    audio_profiles=['A2DP Sink', 'AVRCP'],
                    audio_reasons=['A2DP UUID'],
                ),
                True,
            )
            return
        from dbus_next.aio import MessageBus
        from dbus_next.constants import BusType

        self.bus = await timed(MessageBus(bus_type=BusType.SYSTEM).connect())
        await self.register_agent()
        await self.subscribe()
        await self.refresh_devices()

    async def register_agent(self):
        try:
            from dbus_next.service import ServiceInterface, method

            class Agent(ServiceInterface):
                def __init__(self):
                    super().__init__('org.bluez.Agent1')

                @method()
                def Release(self):
                    return

                @method()
                def RequestPinCode(self, device: 'o') -> 's':
                    return '0000'

                @method()
                def DisplayPinCode(self, device: 'o', pincode: 's'):
                    return

                @method()
                def RequestPasskey(self, device: 'o') -> 'u':
                    return 0

                @method()
                def DisplayPasskey(self, device: 'o', passkey: 'u', entered: 'q'):
                    return

                @method()
                def RequestConfirmation(self, device: 'o', passkey: 'u'):
                    return

                @method()
                def RequestAuthorization(self, device: 'o'):
                    return

                @method()
                def AuthorizeService(self, device: 'o', uuid: 's'):
                    return

                @method()
                def Cancel(self):
                    return

            self.agent = Agent()
            self.bus.export('/com/bam/agent', self.agent)
            intro = await self.bus.introspect('org.bluez', '/org/bluez')
            mgr = self.bus.get_proxy_object('org.bluez', '/org/bluez', intro).get_interface('org.bluez.AgentManager1')
            await mgr.call_register_agent('/com/bam/agent', 'NoInputNoOutput')
            try:
                await mgr.call_request_default_agent('/com/bam/agent')
            except Exception:
                pass
        except Exception as e:
            self.store.event(
                'warning', 'bluez_agent', 'Agent registration failed', code='bluez.agent_failed', error=str(e)
            )

    def _media_removed(self, path, ifs):
        # The adapter disappeared or bluetoothd restarted: the player registration is gone, so redo it.
        adapter = path.rsplit('/', 1)[-1]
        if 'org.bluez.Media1' in ifs and adapter in self.media_players:
            self.media_players.pop(adapter)
            self.bus.unexport(f'/com/bam/player/{adapter}')

    async def register_media_players(self, adapter_ids):
        if self.mock or not self.bus or not self.on_avrcp_command:
            return
        from .avrcp_player import MprisPlayer

        for adapter in adapter_ids:
            if adapter in self.media_players or not re.fullmatch(r'hci\d+', adapter):
                continue
            path = f'/org/bluez/{adapter}'
            player_path = f'/com/bam/player/{adapter}'
            player = MprisPlayer(adapter, self.on_avrcp_command)
            self.bus.export(player_path, player)
            try:
                intro = await timed(self.bus.introspect('org.bluez', path))
                media = self.bus.get_proxy_object('org.bluez', path, intro).get_interface('org.bluez.Media1')
                await timed(media.call_register_player(player_path, player.registration_properties()))
            except Exception as e:
                self.bus.unexport(player_path)
                self.store.event(
                    'warning',
                    'avrcp',
                    'AVRCP player registration failed – the Play/Pause buttons on the speaker will not work',
                    code='avrcp.register_failed',
                    adapter_id=adapter,
                    error=str(e),
                )
                continue
            self.media_players[adapter] = player
            self.store.event(
                'info',
                'avrcp',
                'AVRCP player registered (speaker buttons)',
                code='avrcp.registered',
                adapter_id=adapter,
            )

    async def subscribe(self):
        try:
            intro = await self.bus.introspect('org.bluez', '/')
            obj = self.bus.get_proxy_object('org.bluez', '/', intro)
            self.obj_iface = obj.get_interface('org.freedesktop.DBus.ObjectManager')
            self.obj_iface.on_interfaces_added(
                lambda path, ifs: asyncio.create_task(self._signal_refresh('interfaces_added', path))
            )
            self.obj_iface.on_interfaces_removed(
                lambda path, ifs: (
                    self._media_removed(path, ifs),
                    asyncio.create_task(self._signal_refresh('interfaces_removed', path)),
                )
            )
            self.obj_iface.on_interfaces_added(
                lambda path, ifs: (
                    asyncio.create_task(self.register_media_players([path.rsplit('/', 1)[-1]]))
                    if 'org.bluez.Media1' in ifs
                    else None
                )
            )
        except Exception as e:
            self.store.event(
                'warning',
                'bluez_signal',
                'Subscribing to BlueZ signals failed',
                code='bluez.signals_failed',
                error=str(e),
            )
        try:
            # PropertiesChanged for all BlueZ objects: Device1.Connected and MediaTransport1.Volume/State.
            from dbus_next import Message

            rule = "type='signal',sender='org.bluez',interface='org.freedesktop.DBus.Properties',member='PropertiesChanged'"
            await timed(
                self.bus.call(
                    Message(
                        destination='org.freedesktop.DBus',
                        path='/org/freedesktop/DBus',
                        interface='org.freedesktop.DBus',
                        member='AddMatch',
                        signature='s',
                        body=[rule],
                    )
                )
            )
            self.bus.add_message_handler(self._on_message)
        except Exception as e:
            self.store.event(
                'warning',
                'bluez_signal',
                'Subscribing to PropertiesChanged failed; disconnects are noticed only by polling',
                code='bluez.properties_failed',
                error=str(e),
            )

    def _on_message(self, msg):
        # A dbus_next handler must be synchronous and return None (it does not consume the message).
        if msg.member != 'PropertiesChanged' or msg.interface != 'org.freedesktop.DBus.Properties' or not msg.body:
            return None
        iface, changed = msg.body[0], unwrap(msg.body[1]) if len(msg.body) > 1 else {}
        adapter, mac = device_from_path(msg.path)
        if not mac:
            return None
        if iface == 'org.bluez.Device1' and 'Connected' in changed:
            asyncio.get_running_loop().create_task(self._connection_changed(adapter, mac, bool(changed['Connected'])))
        elif iface == 'org.bluez.MediaTransport1':
            d = self.store.get(adapter, mac)
            if d:
                if 'Volume' in changed:
                    d.transport_volume = avrcp_to_percent(changed['Volume'])
                    d.transport_volume_supported = True
                if 'State' in changed:
                    d.transport_state = str(changed['State'])
            if 'Volume' in changed:
                for cb in self.on_transport_volume:
                    asyncio.get_running_loop().create_task(cb(adapter, mac, avrcp_to_percent(changed['Volume'])))
        return None

    async def _connection_changed(self, adapter, mac, connected):
        d = self.store.get(adapter, mac)
        if d:
            d.connected = connected
            if connected:
                d.battery = None  # upsert() keeps the last value: do not show one from before the speaker was off
        self.store.event(
            'info',
            'bluetooth',
            'Speaker connected' if connected else 'Speaker disconnected',
            code='bluetooth.connected' if connected else 'bluetooth.disconnected',
            adapter_id=adapter,
            mac=mac,
        )
        for cb in self.on_connection:
            await cb(adapter, mac, connected)
        if self.notify:
            await self.notify()

    async def _signal_refresh(self, event, path):
        await asyncio.sleep(0.1)
        await self.refresh_devices()
        self.store.event('debug', event, 'BlueZ change', code='bluez.changed', path=path)
        if self.notify:
            await self.notify()

    async def objects(self):
        if self.obj_iface:
            return unwrap(await timed(self.obj_iface.call_get_managed_objects()))
        intro = await timed(self.bus.introspect('org.bluez', '/'))
        obj = self.bus.get_proxy_object('org.bluez', '/', intro)
        return unwrap(await obj.get_interface('org.freedesktop.DBus.ObjectManager').call_get_managed_objects())

    async def refresh_devices(self):
        if self.mock:
            return list(self.store.devices.values())
        seen = set()
        objects = await self.objects()
        transports = {}
        for path, ifs in objects.items():
            t = unwrap(ifs.get('org.bluez.MediaTransport1', {})) if isinstance(ifs, dict) else {}
            if t:
                transports[device_from_path(path)] = t
        for path, ifs in objects.items():
            props = unwrap(ifs.get('org.bluez.Device1', {})) if isinstance(ifs, dict) else {}
            if not props.get('Address'):
                continue
            adapter = adapter_from_path(path)
            mac = str(props['Address']).upper()
            key = self.store.key(adapter, mac)
            old = self.store.devices.get(key) or self.store.discovered.get(key)
            kind, profiles, reasons = classify(props, old)
            bat = unwrap(ifs.get('org.bluez.Battery1', {}))
            r = props.get('RSSI')
            pct, q = signal_quality(r)
            d = Device(
                mac=mac,
                name=str(props.get('Name') or props.get('Alias') or mac),
                alias=props.get('Alias'),
                adapter_id=adapter,
                paired=bool(props.get('Paired')),
                trusted=bool(props.get('Trusted')),
                connected=bool(props.get('Connected')),
                available=True,
                currently_discovered=bool(r is not None),
                battery=bat.get('Percentage'),
                rssi=r,
                signal_percent=pct,
                signal_quality=q,
                signal_updated_at=now_iso() if r is not None else (old.signal_updated_at if old else None),
                audio_classification=kind,
                audio_profiles=profiles,
                audio_reasons=reasons,
                last_seen=now_iso(),
                last_connected=now_iso() if props.get('Connected') else (old.last_connected if old else None),
                raw={
                    'path': path,
                    'uuids': props.get('UUIDs', []),
                    'icon': props.get('Icon'),
                    'class': props.get('Class'),
                },
            )
            t = transports.get((adapter, mac))
            if t:
                # Volume is optional: present only when BlueZ knows the speaker's AVRCP volume.
                d.transport_volume_supported = 'Volume' in t
                d.transport_volume = avrcp_to_percent(t['Volume']) if 'Volume' in t else None
                d.transport_state = str(t.get('State'))
                d.codec = t.get('Codec')
            else:
                d.transport_state = 'none'
            self.store.upsert(d, d.paired or d.trusted)
            seen.add(key)
        for key, d in list(self.store.devices.items()):
            if key not in seen:
                d.available = False
                d.currently_discovered = False
        return list(self.store.devices.values()) + list(self.store.discovered.values())

    async def power_on(self, adapter_id):
        """Adapter1.Powered = true (the zone's adapter was switched off, e.g. after a USB reset)."""
        if self.mock:
            return
        iface = await self.adapter_iface(adapter_id)
        await timed(iface.set_powered(True), 10)

    async def adapter_iface(self, adapter_id):
        path = '/org/bluez/' + adapter_id
        intro = await timed(self.bus.introspect('org.bluez', path))
        return self.bus.get_proxy_object('org.bluez', path, intro).get_interface('org.bluez.Adapter1')

    async def start_scan(self, adapter_id):
        if self.mock:  # a mock scan "finds" one new speaker, so pairing can be clicked through
            self.store.upsert(
                Device(
                    mac='AA:BB:CC:00:11:22',
                    name='JBL Flip 6 (mock)',
                    adapter_id=adapter_id,
                    available=True,
                    currently_discovered=True,
                    rssi=-58,
                    signal_percent=70,
                    signal_quality='good',
                    audio_classification=AudioClassification.CONFIRMED,
                    audio_profiles=['A2DP Sink', 'AVRCP'],
                    audio_reasons=['A2DP UUID'],
                )
            )
            return
        iface = await self.adapter_iface(adapter_id)
        try:
            from dbus_next import Variant

            await iface.call_set_discovery_filter({'Transport': Variant('s', 'bredr')})
        except Exception as e:
            self.store.event(
                'warning',
                'discovery_filter',
                'BR/EDR filter rejected; using the default',
                code='discovery.filter_rejected',
                adapter_id=adapter_id,
                error=str(e),
            )
        try:
            await iface.call_start_discovery()
        except Exception as e:
            if not in_progress(e):
                raise
            # BlueZ keeps one discovery session per D-Bus client: ours from an earlier scan was not stopped
            # (e.g. scans started quickly one after another). Stop it and start again, so this scan owns it.
            try:
                await iface.call_stop_discovery()
            except Exception as stop_error:
                if in_progress(stop_error):
                    raise
            await iface.call_start_discovery()
        self.discovery_owned.add(adapter_id)

    async def stop_scan(self, adapter_id):
        if self.mock:
            return
        if adapter_id not in self.discovery_owned:
            return
        try:
            await (await self.adapter_iface(adapter_id)).call_stop_discovery()
        except Exception as e:
            if not any(x in str(e) for x in ('Failed', 'NotReady', 'No discovery')):
                raise
        finally:
            self.discovery_owned.discard(adapter_id)

    async def device_path(self, adapter_id, mac):
        for path, ifs in (await self.objects()).items():
            p = unwrap(ifs.get('org.bluez.Device1', {})) if isinstance(ifs, dict) else {}
            if adapter_from_path(path) == adapter_id and str(p.get('Address', '')).upper() == mac.upper():
                return path
        return None

    async def device_iface(self, adapter_id, mac):
        path = await self.device_path(adapter_id, mac)
        if not path:
            raise RuntimeError(f'{mac} not found on {adapter_id}')
        intro = await timed(self.bus.introspect('org.bluez', path))
        return self.bus.get_proxy_object('org.bluez', path, intro).get_interface('org.bluez.Device1'), path

    async def trust(self, adapter_id, mac, value=True):
        if self.mock:
            return
        _, path = await self.device_iface(adapter_id, mac)
        intro = await timed(self.bus.introspect('org.bluez', path))
        props = self.bus.get_proxy_object('org.bluez', path, intro).get_interface('org.freedesktop.DBus.Properties')
        from dbus_next import Variant

        await props.call_set('org.bluez.Device1', 'Trusted', Variant('b', value))

    async def pair(self, adapter_id, mac):
        if self.mock:
            d = self.store.get(adapter_id, mac)
            d.paired = d.trusted = True
            self.store.upsert(d, True)
            return
        iface, _ = await self.device_iface(adapter_id, mac)
        try:
            await timed(iface.call_pair(), self.PAIR_TIMEOUT)
        except asyncio.TimeoutError as e:
            # BlueZ keeps waiting (e.g. for a confirmation on a TV) and the adapter stays busy: cancel it.
            try:
                await timed(iface.call_cancel_pairing(), 5)
            except Exception as cancel_error:
                self.store.event(
                    'warning',
                    'pairing',
                    'Could not cancel the pairing',
                    code='pairing.cancel_failed',
                    adapter_id=adapter_id,
                    mac=mac,
                    error=str(cancel_error) or type(cancel_error).__name__,
                )
            raise RuntimeError(f'No answer from the device within {self.PAIR_TIMEOUT} s; pairing cancelled') from e
        except Exception as e:
            if 'AlreadyExists' not in str(e) and 'AlreadyExists' not in str(getattr(e, 'type', '')):
                raise
        await self.trust(adapter_id, mac, True)
        await self.refresh_devices()

    async def connect(self, adapter_id, mac):
        if self.mock:
            d = self.store.get(adapter_id, mac)
            d.connected = d.paired = d.trusted = True
            self.store.upsert(d, True)
            return
        if not await self.device_path(adapter_id, mac):
            # BlueZ does not know the device object (e.g. after an adapter restart): short BR/EDR discovery until it shows up.
            await self.start_scan(adapter_id)
            try:
                for _ in range(16):
                    await asyncio.sleep(0.5)
                    if await self.device_path(adapter_id, mac):
                        break
            finally:
                await self.stop_scan(adapter_id)
        # A paired speaker needs no scan: a switched-off one fails fast with page timeout, and the supervisor loop retries.
        iface, _ = await self.device_iface(adapter_id, mac)
        try:
            await timed(iface.call_connect(), 35)
        except Exception as e:
            if 'AlreadyConnected' not in str(e):
                raise
        await self.refresh_devices()

    async def connect_a2dp(self, adapter_id, mac):
        """Connects just the A2DP profile when the device is partly connected (e.g. AVRCP only) and the sink is missing."""
        if self.mock:
            return
        iface, _ = await self.device_iface(adapter_id, mac)
        try:
            await timed(iface.call_connect_profile(A2DP_SINK_UUID), 20)
        except Exception as e:
            if 'AlreadyConnected' not in str(e):
                raise

    async def disconnect(self, adapter_id, mac):
        if self.mock:
            d = self.store.get(adapter_id, mac)
            if d:
                d.connected = False
                self.store.upsert(d, True)
            return
        iface, _ = await self.device_iface(adapter_id, mac)
        try:
            await timed(iface.call_disconnect(), 20)
        except Exception as e:
            if 'NotConnected' not in str(e):
                raise
        await self.refresh_devices()

    async def remove(self, adapter_id, mac):
        if self.mock:
            self.store.forget(adapter_id, mac)
            return
        path = await self.device_path(adapter_id, mac)
        if path:
            await (await self.adapter_iface(adapter_id)).call_remove_device(path)
        self.store.forget(adapter_id, mac)
