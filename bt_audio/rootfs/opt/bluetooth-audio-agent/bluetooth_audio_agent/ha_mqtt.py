"""Home Assistant entities of the zones, over MQTT discovery.

Entities belong to a zone *number* (`switch.bt_audio_zone_1_playback`), not to a zone name or a speaker.
The broker's address and password come from the Supervisor (`services: mqtt:want`), so there is nothing to set up.

Topics: `bt_audio/status` (online/offline, last will), `bt_audio/zone/<n>/state` (one JSON per zone, retained),
`bt_audio/zone/<n>/<command>/set` (commands), `homeassistant/<component>/bt_audio_zone_<n>_<entity>/config`. The phone pairing switch belongs to no zone:
`bt_audio/phone_pairing/state` and `/set`, on a device of its own ("BT Audio").
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import ssl

import aiohttp

from . import __version__

BASE = 'bt_audio'
STATUS_TOPIC = f'{BASE}/status'
BIRTH_TOPIC = 'homeassistant/status'
SERVICE_URL = 'http://supervisor/services/mqtt'
SUPPORT_URL = 'https://github.com/jtk-works/ha-bt-audio'

# entity -> component; the order is the one on the device page in Home Assistant
ENTITIES = {
    'playback': 'switch',
    'next': 'button',
    'volume': 'number',
    'battery': 'sensor',
    'connected': 'binary_sensor',
    'released': 'switch',
}
COMMANDS = ('playback', 'next', 'volume', 'released')
PAIRING_STATE = f'{BASE}/phone_pairing/state'
PAIRING_SET = f'{BASE}/phone_pairing/set'
PAIRING_CONFIG = 'homeassistant/switch/bt_audio_phone_pairing/config'


class NoBroker(RuntimeError):
    """The Supervisor has no MQTT service: no broker add-on is installed."""


def state_topic(number: int) -> str:
    return f'{BASE}/zone/{number}/state'


def config_topic(number: int, entity: str) -> str:
    return f'homeassistant/{ENTITIES[entity]}/bt_audio_zone_{number}_{entity}/config'


def parse_command(topic: str) -> tuple[int, str] | None:
    """'bt_audio/zone/1/playback/set' -> (1, 'playback')"""
    parts = topic.split('/')
    if len(parts) == 5 and parts[:2] == [BASE, 'zone'] and parts[4] == 'set':
        if parts[2].isdigit() and parts[3] in COMMANDS:
            return int(parts[2]), parts[3]
    return None


def on_off(field: str) -> str:
    return "{{ 'ON' if value_json.%s else 'OFF' }}" % field


def entity_config(number: int, zone_name: str, entity: str) -> dict:
    topic = state_topic(number)
    unique_id = f'bt_audio_zone_{number}_{entity}'
    available = "{{ 'online' if value_json.available.%s else 'offline' }}" % entity
    config = {
        'unique_id': unique_id,
        'default_entity_id': f'{ENTITIES[entity]}.{unique_id}',
        'availability_mode': 'all',
        'availability': [{'topic': STATUS_TOPIC}, {'topic': topic, 'value_template': available}],
        'device': {
            'identifiers': [f'bt_audio_zone_{number}'],
            'name': f'BT Audio zone {number}' + (f' ({zone_name})' if zone_name else ''),
            'manufacturer': 'BT Audio',
            'model': 'Bluetooth speaker zone',
            'sw_version': __version__,
        },
        'origin': {'name': 'BT Audio', 'sw_version': __version__, 'support_url': SUPPORT_URL},
    }
    if entity in COMMANDS:
        config['command_topic'] = f'{BASE}/zone/{number}/{entity}/set'
    config.update(
        {
            'playback': {
                'name': 'Playback',
                'icon': 'mdi:play-pause',
                'state_topic': topic,
                'value_template': on_off('playing'),
            },
            'next': {'name': 'Next track', 'icon': 'mdi:skip-next'},
            'volume': {
                'name': 'Volume',
                'icon': 'mdi:volume-high',
                'state_topic': topic,
                'value_template': '{{ value_json.volume }}',
                'min': 0,
                'max': 100,
                'step': 1,
                'unit_of_measurement': '%',
            },
            'battery': {
                'name': 'Battery',
                'device_class': 'battery',
                'state_class': 'measurement',
                'state_topic': topic,
                'value_template': '{{ value_json.battery }}',
                'unit_of_measurement': '%',
            },
            'connected': {
                'name': 'Speaker connected',
                'device_class': 'connectivity',
                'state_topic': topic,
                'value_template': on_off('connected'),
            },
            'released': {
                'name': 'Speaker released',
                'icon': 'mdi:cellphone-sound',
                'state_topic': topic,
                'value_template': on_off('released'),
            },
        }[entity]
    )
    return config


def pairing_config() -> dict:
    return {
        'unique_id': 'bt_audio_phone_pairing',
        'default_entity_id': 'switch.bt_audio_phone_pairing',
        'name': 'Phone pairing',
        'icon': 'mdi:cellphone-link',
        'availability_mode': 'all',
        'availability': [
            {'topic': STATUS_TOPIC},
            {'topic': PAIRING_STATE, 'value_template': "{{ 'online' if value_json.available else 'offline' }}"},
        ],
        'state_topic': PAIRING_STATE,
        'value_template': on_off('pairing'),
        'command_topic': PAIRING_SET,
        'json_attributes_topic': PAIRING_STATE,
        'json_attributes_template': '{{ value_json.attributes | tojson }}',
        'device': {
            'identifiers': ['bt_audio'],
            'name': 'BT Audio',
            'manufacturer': 'BT Audio',
            'model': 'Bluetooth audio add-on',
            'sw_version': __version__,
        },
        'origin': {'name': 'BT Audio', 'sw_version': __version__, 'support_url': SUPPORT_URL},
    }


async def supervisor_broker() -> dict:
    """The MQTT service from the Supervisor: host, port, ssl, username, password."""
    token = os.getenv('SUPERVISOR_TOKEN')
    if not token:
        raise NoBroker('Not running as a Home Assistant add-on')
    timeout = aiohttp.ClientTimeout(total=10)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(SERVICE_URL, headers={'Authorization': f'Bearer {token}'}) as response:
            data = await response.json(content_type=None)
            broker = (data or {}).get('data') or {}
            if response.status != 200 or not broker.get('host'):
                raise NoBroker((data or {}).get('message') or f'Supervisor: HTTP {response.status}')
            return broker


async def reachable_host(host: str, port: int) -> str:
    """`core-mosquitto` is a name on the add-on network, but BT Audio runs on the host network. When the name does not
    resolve there, the broker add-on is reached through its port on the host."""
    try:
        await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        return host
    except socket.gaierror:
        return '127.0.0.1'


async def broker_client():
    import aiomqtt

    broker = await supervisor_broker()
    port = int(broker.get('port') or 1883)
    return aiomqtt.Client(
        hostname=await reachable_host(broker['host'], port),
        port=port,
        username=broker.get('username') or None,
        password=broker.get('password') or None,
        tls_context=ssl.create_default_context() if broker.get('ssl') else None,
        will=aiomqtt.Will(STATUS_TOPIC, 'offline', qos=1, retain=True),
    )


class HaMqtt:
    RETRY = (5, 10, 30, 60)  # s
    NO_BROKER_RETRY = 60  # s

    def __init__(self, store, zones, on_command, connect=broker_client, pairing=None, on_pairing=None):
        self.store = store
        self.zones = zones  # () -> {number: {'name', 'battery', 'state'}}: what Home Assistant should show
        self.on_command = on_command  # async callback(number, command, payload)
        self.connect = connect
        self.pairing = pairing  # () -> {'pairing', 'available', 'attributes'}: the phone pairing switch
        self.on_pairing = on_pairing  # async callback(payload)
        self.state = 'connecting'  # off / connecting / connected / no_broker / error (for the panel)
        self.error: str | None = None
        self.sent: dict[str, str] = {}  # topic -> payload published in this session
        self._changed = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._commands: set[asyncio.Task] = set()

    def changed(self) -> None:
        """The zones or settings may have changed; only differences are published."""
        self._changed.set()

    def start(self) -> None:
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def _set_state(self, state: str, error: str | None = None) -> None:
        self.state, self.error = state, error

    async def _run(self) -> None:
        failures, reported = 0, None
        while True:
            if not self.store.settings.ha_entities and not self.store.mqtt_numbers and not self.store.mqtt_hub:
                self._set_state('off')
                self._changed.clear()
                await self._changed.wait()
                continue
            try:
                await self._session(await self.connect())
                failures, reported = 0, None
                continue  # entities switched off in the settings and removed
            except NoBroker as exc:
                self._set_state('no_broker', str(exc))
                delay = self.NO_BROKER_RETRY
            except Exception as exc:  # broker away, wrong password…: the entities must come back by themselves
                if self.state == 'connected':
                    failures, reported = 0, None
                error = str(exc) or type(exc).__name__
                self._set_state('error', error)
                if reported != error:  # once per error, not on every retry
                    reported = error
                    self.store.event(
                        'warning', 'mqtt', 'No connection to the MQTT broker', code='mqtt.unreachable', error=error
                    )
                delay = self.RETRY[min(failures, len(self.RETRY) - 1)]
                failures += 1
            await asyncio.sleep(delay)

    async def _session(self, client) -> None:
        self.sent = {}
        async with client:
            reader = None
            try:
                await client.subscribe(f'{BASE}/zone/+/+/set', qos=1)
                await client.subscribe(PAIRING_SET, qos=1)
                await client.subscribe(BIRTH_TOPIC)
                await client.publish(STATUS_TOPIC, 'online', qos=1, retain=True)
                reader = asyncio.create_task(self._read(client))
                self._set_state('connected')
                self.store.event(
                    'info', 'mqtt', 'Connected to the MQTT broker', code='mqtt.connected', zones=len(self.zones())
                )
                while True:
                    self._changed.clear()
                    await self._sync(client)
                    if not self.store.settings.ha_entities:
                        return
                    waiter = asyncio.create_task(self._changed.wait())
                    try:
                        await asyncio.wait({reader, waiter}, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        waiter.cancel()
                    if reader.done():
                        reader.result()  # raises the connection error
                        raise ConnectionError('MQTT connection closed')
            finally:
                if reader:
                    reader.cancel()
                try:  # a clean disconnect does not trigger the last will
                    await asyncio.wait_for(client.publish(STATUS_TOPIC, 'offline', qos=1, retain=True), 3)
                except Exception:  # the connection is gone already: the broker publishes the last will
                    pass

    async def _read(self, client) -> None:
        async for message in client.messages:
            topic = str(message.topic)
            payload = (message.payload or b'').decode(errors='ignore')
            if topic == BIRTH_TOPIC:
                if payload == 'online':  # Home Assistant (re)started: describe everything again
                    self.sent = {}
                    self.changed()
                continue
            if message.retain:  # a retained command would run again on every connection
                continue
            command = parse_command(topic)
            if command:
                task = asyncio.create_task(self.on_command(*command, payload))
            elif topic == PAIRING_SET and self.on_pairing:
                task = asyncio.create_task(self.on_pairing(payload))
            else:
                continue
            self._commands.add(task)
            task.add_done_callback(self._commands.discard)

    async def _publish(self, client, topic: str, payload: str) -> None:
        if self.sent.get(topic) != payload:
            await client.publish(topic, payload, qos=1, retain=True)
            self.sent[topic] = payload

    async def _sync(self, client) -> None:
        zones = self.zones() if self.store.settings.ha_entities else {}
        # Remembered in state.json before publishing, so a zone deleted while the broker is away is cleaned up later.
        known = set(self.store.mqtt_numbers)
        if not set(zones) <= known:
            self.store.mqtt_numbers = sorted(known | set(zones))
            self.store.save()
        for number, zone in zones.items():
            await self._publish(client, state_topic(number), json.dumps(zone['state']))
            for entity in ENTITIES:
                if entity != 'battery' or zone['battery']:
                    config = entity_config(number, zone['name'], entity)
                    await self._publish(client, config_topic(number, entity), json.dumps(config, ensure_ascii=False))
        gone = known - set(zones)
        for number in sorted(gone):
            for entity in ENTITIES:
                await self._publish(client, config_topic(number, entity), '')  # removes the entity
            await self._publish(client, state_topic(number), '')
        if gone:
            self.store.mqtt_numbers = sorted(zones)
            self.store.save()

        await self._sync_pairing(client)

    async def _sync_pairing(self, client) -> None:
        wanted = bool(self.pairing) and self.store.settings.ha_entities
        if wanted != self.store.mqtt_hub:
            if wanted:
                self.store.mqtt_hub = True  # before publishing, like mqtt_numbers
                self.store.save()
            else:
                await self._publish(client, PAIRING_CONFIG, '')
                await self._publish(client, PAIRING_STATE, '')
                self.store.mqtt_hub = False
                self.store.save()
        if wanted:
            await self._publish(client, PAIRING_STATE, json.dumps(self.pairing(), ensure_ascii=False))
            await self._publish(client, PAIRING_CONFIG, json.dumps(pairing_config(), ensure_ascii=False))

    def public(self) -> dict:
        return {'state': self.state, 'error': self.error}
