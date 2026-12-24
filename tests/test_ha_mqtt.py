"""Home Assistant entities over MQTT (ha_mqtt.py), with a fake broker."""

import asyncio
import json
import socket
import time
from types import SimpleNamespace

import pytest

from bluetooth_audio_agent import context, ha_entities, ha_mqtt  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.ha_mqtt import HaMqtt, NoBroker, config_topic, entity_config, state_topic
from bluetooth_audio_agent.models import Adapter, Device, Settings, Zone

MAC = 'F8:5C:7D:BA:36:DE'


async def wait_until(check, timeout=3):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        await asyncio.sleep(0.01)
    return False


class FakeBroker:
    """Keeps retained messages between connections, like a real one."""

    def __init__(self):
        self.retained, self.log, self.queue, self.connections = {}, [], None, 0

    async def connect(self):
        return self

    async def __aenter__(self):
        self.queue, self.connections = asyncio.Queue(), self.connections + 1
        return self

    async def __aexit__(self, *exc):
        return False

    async def subscribe(self, topic, qos=0):
        pass

    async def publish(self, topic, payload, qos=0, retain=False):
        assert retain
        self.log.append(topic)
        if payload:
            self.retained[topic] = payload
        else:
            self.retained.pop(topic, None)

    @property
    def messages(self):
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        message = await self.queue.get()
        if message is None:
            raise ConnectionError('connection lost')
        return message

    def send(self, topic, payload, retain=False):
        self.queue.put_nowait(SimpleNamespace(topic=topic, payload=payload.encode(), retain=retain))


def shown(name='Kuchnia', battery=False, **state):
    return {'name': name, 'battery': battery, 'state': {'playing': False, **state}}


@pytest.fixture
async def rig(store, monkeypatch):
    monkeypatch.setattr(HaMqtt, 'RETRY', (0.01,))
    broker, zones, commands = FakeBroker(), {1: shown()}, []

    async def on_command(*command):
        commands.append(command)

    mqtt = HaMqtt(store, lambda: dict(zones), on_command, broker.connect)
    mqtt.start()
    assert await wait_until(lambda: state_topic(1) in broker.retained and mqtt.state == 'connected')
    await asyncio.sleep(0.02)
    yield SimpleNamespace(mqtt=mqtt, broker=broker, zones=zones, commands=commands, store=store)
    await mqtt.stop()


async def test_entity_ids_depend_only_on_the_number(rig):
    before = {t: json.loads(p) for t, p in rig.broker.retained.items() if t.startswith('homeassistant/')}
    assert before[config_topic(1, 'playback')]['default_entity_id'] == 'switch.bt_audio_zone_1_playback'
    assert before[config_topic(1, 'playback')]['device']['name'] == 'BT Audio zone 1 (Kuchnia)'
    rig.zones[1] = shown('Salon')
    rig.mqtt.changed()
    await asyncio.sleep(0.05)
    after = {t: json.loads(p) for t, p in rig.broker.retained.items() if t.startswith('homeassistant/')}
    assert set(after) == set(before)
    for topic, config in after.items():
        assert config['unique_id'] == before[topic]['unique_id']
        assert config['device']['identifiers'] == ['bt_audio_zone_1']
        assert config['device']['name'] == 'BT Audio zone 1 (Salon)'


async def test_battery_entity_only_after_a_speaker_reported_it(rig):
    assert config_topic(1, 'battery') not in rig.broker.retained
    rig.zones[1] = shown(battery=True)
    rig.mqtt.changed()
    assert await wait_until(lambda: config_topic(1, 'battery') in rig.broker.retained)


async def test_only_changes_are_published_and_a_ha_restart_gets_everything(rig):
    rig.broker.log.clear()
    rig.mqtt.changed()
    await asyncio.sleep(0.05)
    assert rig.broker.log == []
    rig.zones[1] = shown(playing=True)
    rig.mqtt.changed()
    await asyncio.sleep(0.05)
    assert rig.broker.log == [state_topic(1)]
    rig.broker.send('homeassistant/status', 'online')
    assert await wait_until(lambda: config_topic(1, 'playback') in rig.broker.log)


async def test_commands_reach_the_zone_but_retained_and_unknown_ones_do_not(rig):
    rig.broker.send('bt_audio/zone/1/playback/set', 'ON', retain=True)
    rig.broker.send('bt_audio/zone/1/unknown/set', 'ON')
    rig.broker.send('bt_audio/zone/1/playback/set', 'ON')
    rig.broker.send('bt_audio/zone/2/volume/set', '35')
    assert await wait_until(lambda: len(rig.commands) == 2)
    assert rig.commands == [(1, 'playback', 'ON'), (2, 'volume', '35')]


async def test_removed_number_is_cleaned_up_even_after_a_broker_outage(rig):
    assert rig.store.mqtt_numbers == [1]
    rig.broker.queue.put_nowait(None)  # connection lost
    rig.zones.clear()
    rig.zones[3] = shown('Taras')
    assert await wait_until(lambda: state_topic(3) in rig.broker.retained and state_topic(1) not in rig.broker.retained)
    assert not [t for t in rig.broker.retained if 'zone_1_' in t]
    assert rig.store.mqtt_numbers == [3] and rig.broker.connections == 2
    assert [e.code for e in rig.store.events].count('mqtt.unreachable') == 1


async def test_switching_the_option_off_removes_the_entities_and_on_brings_them_back(rig):
    rig.store.settings.ha_entities = False
    rig.mqtt.changed()
    assert await wait_until(lambda: rig.mqtt.state == 'off')
    assert rig.broker.retained == {'bt_audio/status': 'offline'} and rig.store.mqtt_numbers == []
    rig.store.settings.ha_entities = True
    rig.mqtt.changed()
    assert await wait_until(lambda: config_topic(1, 'playback') in rig.broker.retained)


async def test_stopping_the_add_on_marks_the_entities_unavailable(rig):
    assert rig.broker.retained['bt_audio/status'] == 'online'
    await rig.mqtt.stop()
    assert rig.broker.retained['bt_audio/status'] == 'offline'
    assert config_topic(1, 'playback') in rig.broker.retained  # kept: only unavailable, not removed


async def test_missing_broker_is_a_state_not_an_event(store):
    async def connect():
        raise NoBroker('Service not enabled')

    mqtt = HaMqtt(store, dict, None, connect)
    mqtt.start()
    assert await wait_until(lambda: mqtt.state == 'no_broker')
    assert mqtt.public() == {'state': 'no_broker', 'error': 'Service not enabled'} and store.events == []
    await mqtt.stop()


async def test_broker_name_that_does_not_resolve_on_the_host_network_falls_back_to_localhost(monkeypatch):
    async def fail(*args, **kwargs):
        raise socket.gaierror

    assert await ha_mqtt.reachable_host('127.0.0.1', 1883) == '127.0.0.1'
    monkeypatch.setattr(asyncio.get_running_loop(), 'getaddrinfo', fail)
    assert await ha_mqtt.reachable_host('core-mosquitto', 1883) == '127.0.0.1'


async def test_without_the_supervisor_there_is_no_broker(monkeypatch):
    monkeypatch.delenv('SUPERVISOR_TOKEN', raising=False)
    with pytest.raises(NoBroker):
        await ha_mqtt.supervisor_broker()


def test_every_entity_has_two_availability_conditions():
    for entity in ha_mqtt.ENTITIES:
        config = entity_config(2, '', entity)
        assert config['availability_mode'] == 'all' and len(config['availability']) == 2
        assert config['default_entity_id'].endswith(f'.bt_audio_zone_2_{entity}')
        assert config['device']['name'] == 'BT Audio zone 2'


@pytest.fixture
async def api(monkeypatch):
    s = context.store
    s.zones.clear()
    s.devices.clear()
    s.settings = Settings()
    calls = []

    async def action(pid, command, value=None):
        calls.append((command, value))

    async def nothing(*args):
        pass

    monkeypatch.setattr(context.ma, 'action', action)
    monkeypatch.setattr(context.ma, 'match', lambda z: {'player_id': 'p1', 'playback_state': 'paused'})
    monkeypatch.setattr(context.supervisors, 'start', lambda zid: None)
    monkeypatch.setattr(context.supervisors, 'halt', nothing)
    s.upsert(Device(mac=MAC, adapter_id='hci0', paired=True, connected=True, battery=15), True)
    z = Zone(number=1, name='Kuchnia', adapter_id='hci0', device_mac=MAC, snapclient_id='bam-k', battery_seen=True)
    s.zones[z.id] = z
    yield z, calls
    s.zones.clear()
    s.devices.clear()


async def test_commands_use_the_same_paths_as_the_panel(api):
    z, calls = api
    await ha_entities.on_ha_command(1, 'playback', 'ON')
    await ha_entities.on_ha_command(1, 'playback', 'OFF')
    await ha_entities.on_ha_command(1, 'next', 'PRESS')
    await ha_entities.on_ha_command(1, 'volume', '35.0')
    assert calls == [('play', None), ('pause', None), ('next', None), ('volume', 35)]
    await ha_entities.on_ha_command(1, 'released', 'ON')
    assert z.manual_disconnect and z.released_until is None
    await ha_entities.on_ha_command(1, 'released', 'OFF')
    assert not z.manual_disconnect
    await ha_entities.on_ha_command(9, 'playback', 'ON')  # no such zone: ignored
    assert len(calls) == 4


async def test_failed_command_is_an_event(api, monkeypatch):
    monkeypatch.setattr(context.ma, 'match', lambda z: None)
    await ha_entities.on_ha_command(1, 'playback', 'ON')
    await ha_entities.on_ha_command(1, 'volume', 'loud')
    failed = [e for e in context.store.events if e.code == 'mqtt.command_failed'][-2:]
    assert failed[0].data['error'] == 'Music Assistant player not found' and 'loud' in failed[1].data['error']


async def test_battery_is_available_only_while_the_speaker_is_connected(api):
    z, _ = api
    zone = ha_entities.ha_zones()[1]
    assert zone['state']['battery'] == 15 and zone['state']['available']['battery'] and zone['battery']
    context.store.get('hci0', MAC).connected = False
    zone = ha_entities.ha_zones()[1]
    assert zone['state']['battery'] is None and not zone['state']['available']['battery'] and zone['battery']
    z.enabled = False
    assert not any(ha_entities.ha_zones()[1]['state']['available'].values())


async def test_phone_pairing_switch(store):
    broker, shown_pairing, commands = FakeBroker(), {'pairing': False, 'available': True, 'attributes': {}}, []

    async def on_pairing(payload):
        commands.append(payload)

    mqtt = HaMqtt(store, dict, None, broker.connect, pairing=lambda: dict(shown_pairing), on_pairing=on_pairing)
    mqtt.start()
    assert await wait_until(lambda: ha_mqtt.PAIRING_CONFIG in broker.retained)
    config = json.loads(broker.retained[ha_mqtt.PAIRING_CONFIG])
    assert config['default_entity_id'] == 'switch.bt_audio_phone_pairing' and len(config['availability']) == 2
    broker.send(ha_mqtt.PAIRING_SET, 'ON', retain=True)
    broker.send(ha_mqtt.PAIRING_SET, 'ON')
    assert await wait_until(lambda: commands) and commands == ['ON']
    shown_pairing['pairing'] = True
    mqtt.changed()
    assert await wait_until(lambda: json.loads(broker.retained[ha_mqtt.PAIRING_STATE])['pairing'])
    store.settings.ha_entities = False  # without any zone the switch must still be removed
    mqtt.changed()
    assert await wait_until(lambda: mqtt.state == 'off')
    assert broker.retained == {'bt_audio/status': 'offline'} and not store.mqtt_hub
    await mqtt.stop()


async def test_phone_pairing_from_home_assistant_opens_the_window(api, monkeypatch):
    context.store.adapters['hci0'] = Adapter(id='hci0', path='/x', alias='homeassistant', powered=True)
    context.store.settings.phone_pairing_seconds = 45
    await ha_entities.on_ha_pairing('ON')
    shown = ha_entities.ha_pairing()
    assert shown['pairing'] and shown['attributes']['visible_as'] and shown['attributes']['visible_seconds'] == 45
    await ha_entities.on_ha_pairing('OFF')
    assert not ha_entities.ha_pairing()['pairing']
