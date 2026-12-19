"""Supervisor audio checks: a card switched back to A2DP, and a snapclient that has no stream yet."""

import asyncio

from test_v33 import MAC, SINK, FakeBluez, FakeZoneAudio, make_zone, wait_until

from bluetooth_audio_agent.audio_zones import a2dp_profile, parse_cards
from bluetooth_audio_agent.models import Device, ZoneState
from bluetooth_audio_agent.supervisor import ZoneSupervisor

PACTL_CARDS = """Card #3
\tName: bluez_card.F8_5C_7D_BA_36_DE
\tDriver: module-bluez5-device.c
\tOwner Module: 30
\tProperties:
\t\tdevice.description = "JBL Go 3"
\t\tdevice.string = "F8:5C:7D:BA:36:DE"
\tProfiles:
\t\ta2dp_sink_sbc: High Fidelity Playback (A2DP Sink, codec SBC) (sinks: 1, sources: 0, priority: 18, available: yes)
\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)
\tActive Profile: a2dp_sink_sbc
\tPorts:
\t\tspeaker-output: Speaker (type: Speaker, priority: 0, latency offset: 0 usec, available)
Card #7
\tName: bluez_card.78_44_05_F7_11_6A
\tDriver: module-bluez5-device.c
\tProperties:
\t\tdevice.description = "JBL GO"
\tProfiles:
\t\ta2dp_sink_sbc: High Fidelity Playback (A2DP Sink, codec SBC) (sinks: 1, sources: 0, priority: 18, available: yes)
\t\ta2dp_sink_aac: High Fidelity Playback (A2DP Sink, codec AAC) (sinks: 1, sources: 0, priority: 19, available: no)
\t\thandsfree_head_unit: Handsfree Head Unit (HFP) (sinks: 1, sources: 1, priority: 30, available: yes)
\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)
\tActive Profile: off
\tPorts:
\t\theadset-output: Headset (type: Headset, priority: 0, latency offset: 0 usec, available)
"""


def test_parse_cards():
    go3, go = parse_cards(PACTL_CARDS)
    assert go3['name'] == 'bluez_card.F8_5C_7D_BA_36_DE' and go3['active_profile'] == 'a2dp_sink_sbc'
    assert [p['name'] for p in go3['profiles']] == ['a2dp_sink_sbc', 'off']
    assert go['active_profile'] == 'off'
    assert go['profiles'][1] == {'name': 'a2dp_sink_aac', 'priority': 19, 'available': False}
    assert len(go['profiles']) == 4, 'port lines are not profiles'


def test_a2dp_profile_picks_the_best_available_one():
    go3, go = parse_cards(PACTL_CARDS)
    assert a2dp_profile(go) == 'a2dp_sink_sbc'  # AAC has a higher priority but is unavailable; HFP is not A2DP
    assert a2dp_profile(go3) is None  # already on A2DP
    go['profiles'] = [p for p in go['profiles'] if not p['name'].startswith('a2dp_sink_sbc')]
    assert a2dp_profile(go) is None


class CardOffAudio(FakeZoneAudio):
    """The speaker is connected, but its card is on `off` until ensure_a2dp_profile switches it."""

    def __init__(self, fail=None):
        super().__init__()
        self.profile = 'off'
        self.fail = fail

    async def sink_for(self, mac):
        return SINK if self.profile.startswith('a2dp_sink') else None

    async def ensure_a2dp_profile(self, mac):
        if self.fail:
            raise RuntimeError(self.fail)
        if self.profile.startswith('a2dp_sink'):
            return None
        old, self.profile = self.profile, 'a2dp_sink_sbc'
        return 'bluez_card.F8_5C_7D_BA_36_DE', old, self.profile


async def run_zone(store, audio, monkeypatch):
    monkeypatch.setattr(ZoneSupervisor, 'HEALTH_INTERVAL', 0.05)
    monkeypatch.setattr(ZoneSupervisor, 'SINK_WAIT_STEPS', 1)
    monkeypatch.setattr(ZoneSupervisor, 'BACKOFF', [0.05])
    monkeypatch.setattr('bluetooth_audio_agent.supervisor.random.random', lambda: 0.0)
    store.upsert(Device(mac=MAC, adapter_id='hci0', paired=True, trusted=True, connected=True), True)

    async def notify():
        pass

    sup = ZoneSupervisor(store, FakeBluez(store, available=True), audio, notify)
    zone = make_zone(store)
    sup.start(zone.id)
    return sup, zone


async def test_supervisor_switches_the_card_and_gets_ready(store, monkeypatch):
    audio = CardOffAudio()
    sup, zone = await run_zone(store, audio, monkeypatch)
    assert await wait_until(lambda: zone.state == ZoneState.READY, timeout=3)
    [event] = [e for e in store.events if e.code == 'audio.card_profile_set']
    assert event.data == {'card': 'bluez_card.F8_5C_7D_BA_36_DE', 'old': 'off', 'new': 'a2dp_sink_sbc'}
    await sup.stop(zone.id)


async def test_supervisor_logs_a_failing_switch_once(store, monkeypatch):
    audio = CardOffAudio(fail='Failure: No such entity')
    sup, zone = await run_zone(store, audio, monkeypatch)
    assert await wait_until(lambda: zone.retry_count >= 3, timeout=6)
    await asyncio.sleep(0.1)
    assert len([e for e in store.events if e.code == 'audio.card_profile_failed']) == 1
    assert zone.state != ZoneState.READY
    await sup.stop(zone.id)


class NoStreamYetAudio(FakeZoneAudio):
    """snapclient runs, but has no PulseAudio stream until playback starts."""

    def __init__(self):
        super().__init__()
        self.playing = False

    async def sink_for(self, mac):
        return SINK

    async def route(self, zone):
        self.route_calls += 1
        zone.routing_ok = self.playing
        return self.playing, SINK


async def test_running_snapclient_without_a_stream_is_ready_and_routed_on_playback(store, monkeypatch):
    audio = NoStreamYetAudio()
    sup, zone = await run_zone(store, audio, monkeypatch)
    assert await wait_until(lambda: zone.state == ZoneState.READY, timeout=4)
    assert zone.state_reason == 'waiting_for_playback'
    assert not [e for e in store.events if e.code == 'supervisor.error']
    audio.playing = True  # MA starts playing: snapclient opens its stream, the health check routes it
    assert await wait_until(lambda: zone.state_reason == 'ready', timeout=3)
    assert zone.routing_ok
    await sup.stop(zone.id)


async def test_no_stream_and_no_snapclient_is_still_an_error(store, monkeypatch):
    audio = NoStreamYetAudio()

    async def dead(zone):
        return False

    audio.process_alive = dead
    sup, zone = await run_zone(store, audio, monkeypatch)
    assert await wait_until(lambda: zone.state_reason == 'snapclient stream not found', timeout=4)
    await sup.stop(zone.id)
