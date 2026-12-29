"""A snapclient whose speaker is off must not play on another speaker (PulseAudio's default sink)."""

from test_card_profile import run_zone
from test_v33 import MAC, SINK, FakePactl, FakeZoneAudio, _start_fake_snapclient, wait_until

from bluetooth_audio_agent.audio_zones import PARKING_SINK
from bluetooth_audio_agent.models import AudioBackend, ZoneState
from bluetooth_audio_agent.supervisor import ZoneSupervisor

INPUTS = """Sink Input #211
\tDriver: protocol-native.c
\tSink: 21
\tProperties:
\t\tapplication.name = "ALSA plug-in [snapclient]"
\t\tapplication.process.id = "{pid}"
"""


async def test_snapclient_of_a_switched_off_speaker_starts_on_the_silent_output(store, monkeypatch):
    pactl = FakePactl(sinks=['sendspin_fallback'])  # no sink of our speaker; the default sink is someone else's
    calls = []
    audio, zone, _, _ = await _start_fake_snapclient(store, monkeypatch, calls, pactl, audio_backend=AudioBackend.PULSE)
    assert calls[0][1]['env']['PULSE_SINK'] == PARKING_SINK
    assert audio.spawn_sinks[zone.id] == PARKING_SINK
    assert [c[:4] for c in pactl.calls if c[1] == 'load-module'] == [
        ('pactl', 'load-module', 'module-null-sink', f'sink_name={PARKING_SINK}')
    ]

    pactl.calls.clear()  # the parking sink exists now: not loaded twice
    assert await audio.ensure_parking_sink() == PARKING_SINK
    assert not [c for c in pactl.calls if c[1] == 'load-module']


async def test_park_moves_the_zone_stream_to_the_silent_output(store, monkeypatch):
    pactl = FakePactl()
    audio, zone, process, _ = await _start_fake_snapclient(
        store, monkeypatch, None, pactl, audio_backend=AudioBackend.PULSE
    )
    assert audio.spawn_sinks[zone.id] == SINK
    pactl.inputs = INPUTS.format(pid=zone.snapclient_pid)
    zone.routing_ok = True
    await audio.park(zone)
    assert ('pactl', 'move-sink-input', '211', PARKING_SINK) in pactl.calls
    assert zone.routing_ok is False
    await audio.stop(zone.id)
    assert zone.id not in audio.spawn_sinks


class SpeakerComesBackAudio(FakeZoneAudio):
    """snapclient was started on the silent output while the speaker was off; now the speaker's sink exists."""

    def __init__(self):
        super().__init__()
        self.starts = 0

    async def sink_for(self, mac):
        return SINK

    async def ensure_snapclient(self, zone):
        if not self.alive:
            self.starts += 1
            self.spawn_sinks[zone.id] = PARKING_SINK if self.starts == 1 else SINK
        await super().ensure_snapclient(zone)

    async def stop(self, zone_id):
        self.spawn_sinks.pop(zone_id, None)
        await super().stop(zone_id)


async def test_snapclient_restarts_on_the_speaker_when_its_output_appears(store, monkeypatch):
    audio = SpeakerComesBackAudio()
    announced = []
    monkeypatch.setattr(ZoneSupervisor, 'before_restart', announced.append, raising=False)
    sup, zone = await run_zone(store, audio, monkeypatch)
    assert await wait_until(lambda: zone.state == ZoneState.READY, timeout=4)
    assert announced == [zone]  # so the music that this stops in Music Assistant goes on
    assert audio.starts == 2 and audio.spawn_sinks[zone.id] == SINK
    [event] = [e for e in store.events if e.code == 'snapclient.sink_restart']
    assert event.data == {'old': PARKING_SINK, 'new': SINK}
    await sup.stop(zone.id)


class StoreAudio(FakeZoneAudio):
    def __init__(self, store):
        super().__init__()
        self.store = store

    async def sink_for(self, mac):
        d = self.store.get('hci0', mac)
        return SINK if d and d.connected else None


async def test_disconnected_speaker_is_parked(store, monkeypatch):
    audio = StoreAudio(store)
    sup, zone = await run_zone(store, audio, monkeypatch)
    assert await wait_until(lambda: zone.state == ZoneState.READY, timeout=4)
    store.get('hci0', MAC).connected = False
    sup.bluez.available = False
    await sup.on_connection('hci0', MAC, False)
    assert await wait_until(lambda: audio.parked >= 1, timeout=3)
    await sup.stop(zone.id)
