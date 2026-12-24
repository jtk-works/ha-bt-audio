"""Released speaker ("give it to a phone"): not reconnected, comes back when taken back or when the time is over."""

import asyncio
import time

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import (
    adapters,
    api_devices,
    api_zones,
    context,
)  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import AudioBackend, Device, Settings, Zone, ZoneCreate, ZoneState
from bluetooth_audio_agent.state import StateStore
from bluetooth_audio_agent.supervisor import ZoneSupervisor

MAC = 'F8:5C:7D:BA:36:DE'
SINK = 'bluez_sink.F8_5C_7D_BA_36_DE.a2dp_sink'


async def wait_until(check, timeout=3):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        await asyncio.sleep(0.01)
    return False


class Bluez:
    def __init__(self, store):
        self.store, self.connects, self.disconnects, self.error = store, 0, 0, None

    async def connect(self, adapter_id, mac):
        self.connects += 1
        self.store.get(adapter_id, mac).connected = True

    async def disconnect(self, adapter_id, mac):
        self.disconnects += 1
        if self.error:
            raise RuntimeError(self.error)
        self.store.get(adapter_id, mac).connected = False

    async def refresh_devices(self):
        return []


class Audio:
    def __init__(self):
        self.spawn_sinks, self.alive, self.parked, self.stops = {}, False, 0, 0

    def backend_for(self, zone):
        return AudioBackend.PULSE

    async def ensure_snapclient(self, zone):
        self.alive = True

    async def process_alive(self, zone):
        return self.alive

    async def mixer_arg(self, zone):
        return None

    async def sink_for(self, mac):
        return SINK

    async def route(self, zone):
        zone.routing_ok = True
        return True, SINK

    async def park(self, zone):
        self.parked += 1

    async def stop(self, zone_id):
        self.alive = False
        self.stops += 1


@pytest.fixture
async def rig(store, monkeypatch):
    monkeypatch.setattr(ZoneSupervisor, 'HEALTH_INTERVAL', 0.05)

    async def notify():
        pass

    store.upsert(Device(mac=MAC, adapter_id='hci0', paired=True, trusted=True), True)
    zone = Zone(adapter_id='hci0', device_mac=MAC, snapclient_id='bam-x', snapclient_mixer='software')
    store.zones[zone.id] = zone
    sup = ZoneSupervisor(store, Bluez(store), Audio(), notify)
    yield sup, zone
    await sup.stop(zone.id)


async def test_released_speaker_is_not_connected_and_the_player_stays(rig):
    sup, zone = rig
    zone.manual_disconnect = True
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state_reason == 'manual_disconnect')
    await asyncio.sleep(0.3)
    assert sup.bluez.connects == 0 and sup.audio.alive


async def test_speaker_that_comes_back_by_itself_is_disconnected_again(rig):
    sup, zone = rig
    zone.manual_disconnect = True
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state_reason == 'manual_disconnect')
    device = sup.store.get('hci0', MAC)
    device.connected = True
    await sup.on_connection('hci0', MAC, True)
    assert await wait_until(lambda: not device.connected)
    assert sup.audio.parked and sup.bluez.connects == 0


async def test_failed_disconnect_is_retried_and_reported_once(rig):
    sup, zone = rig
    zone.manual_disconnect = True
    sup.store.get('hci0', MAC).connected = True
    sup.bluez.error = 'org.bluez.Error.Failed'
    sup.start(zone.id)
    assert await wait_until(lambda: sup.bluez.disconnects >= 3)
    assert [e.code for e in sup.store.events].count('release.disconnect_failed') == 1


async def test_speaker_connects_again_when_the_time_is_over(rig):
    sup, zone = rig
    zone.manual_disconnect, zone.released_until = True, time.time() + 0.3
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state_reason == 'manual_disconnect')
    assert sup.bluez.connects == 0
    assert await wait_until(lambda: zone.state == ZoneState.READY)
    assert not zone.manual_disconnect and zone.released_until is None
    assert any(e.code == 'release.expired' for e in sup.store.events)


def test_release_survives_a_restart(store):
    zone = Zone(adapter_id='hci0', device_mac=MAC, manual_disconnect=True, released_until=1234.5)
    store.zones[zone.id] = zone
    store.save()
    loaded = StateStore(str(store.path), str(store.log)).zones[zone.id]
    assert loaded.manual_disconnect and loaded.released_until == 1234.5


@pytest.fixture
async def api(monkeypatch):
    s = context.store
    s.zones.clear()
    s.settings = Settings()
    calls = []

    async def halt(zid):
        calls.append('halt')

    async def action(pid, command, value=None):
        calls.append(command)

    monkeypatch.setattr(context.supervisors, 'halt', halt)
    monkeypatch.setattr(context.supervisors, 'stop', halt)
    monkeypatch.setattr(context.supervisors, 'start', lambda zid: calls.append('start'))
    monkeypatch.setattr(context.ma, 'action', action)
    await context.bluez.init()
    await adapters.refresh_adapters()
    z = Zone(name='Kuchnia', adapter_id='hci0', device_mac=MAC, snapclient_id='bam-k', state=ZoneState.READY)
    s.zones[z.id] = z
    await context.bluez.connect('hci0', MAC)
    yield z, calls
    s.zones.clear()


async def test_release_pauses_the_music_and_disconnects(api, monkeypatch):
    z, calls = api
    player = {'player_id': 'p1', 'playback_state': 'playing'}
    monkeypatch.setattr(context.ma, 'match', lambda zone: player)
    result = await api_zones.release_zone(z.id, minutes=60)
    assert calls == ['halt', 'pause', 'start']
    assert z.manual_disconnect and abs(result['released_until'] - time.time() - 3600) < 5
    assert not context.store.get('hci0', MAC).connected
    assert z.state == ZoneState.UNAVAILABLE and z.state_reason == 'manual_disconnect'


async def test_release_until_taken_back_leaves_a_group_playing(api, monkeypatch):
    z, calls = api
    monkeypatch.setattr(
        context.ma, 'match', lambda zone: {'player_id': 'p1', 'playback_state': 'playing', 'synced_to': 'p2'}
    )
    assert (await api_zones.release_zone(z.id))['released_until'] is None
    assert 'pause' not in calls
    await api_zones.take_back_zone(z.id)
    assert not z.manual_disconnect


async def test_connect_and_repair_take_the_speaker_back(api):
    z, _ = api
    await api_zones.release_zone(z.id)
    await api_devices.connect_device(MAC, 'hci0')
    assert not z.manual_disconnect and context.store.get('hci0', MAC).connected
    await api_zones.release_zone(z.id, minutes=5)
    await api_zones.repair(z.id)
    assert not z.manual_disconnect and z.released_until is None


async def test_saving_speaker_settings_keeps_the_release(api):
    z, _ = api
    await api_zones.release_zone(z.id, minutes=5)
    body = z.model_dump(include=set(ZoneCreate.model_fields))
    kept = await api_zones.update_zone(z.id, ZoneCreate(**{**body, 'latency_ms': 50}))
    assert kept.manual_disconnect and kept.released_until == z.released_until
    off = await api_zones.update_zone(z.id, ZoneCreate(**{**body, 'enabled': False}))
    assert not off.manual_disconnect and off.released_until is None
    with pytest.raises(HTTPException) as e:
        await api_zones.release_zone(z.id)
    assert e.value.detail['code'] == 'zone_disabled'
