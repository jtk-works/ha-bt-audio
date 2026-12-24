"""Test sound (chime.py): the right speaker and volume, and errors that reach the panel."""

from array import array

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import api_devices, context  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import VolumeMode, Zone
from bluetooth_audio_agent.chime import LEAD_IN, LEVEL, RATE, Chime, ChimeError, notes_buffer

MAC = 'F8:5C:7D:BA:36:DE'
SINK = 'bluez_sink.F8_5C_7D_BA_36_DE.a2dp_sink'


class FakeAudio:
    def pulse_server(self):
        return 'unix:/run/audio/pulse.sock'


class FakeProcess:
    def __init__(self, code, stderr):
        self.returncode, self.stderr_text, self.input = code, stderr, None

    async def communicate(self, data):
        self.input = data
        return None, self.stderr_text


def make(code=0, stderr=b''):
    sound = Chime(FakeAudio())
    sound.started = []

    async def spawn(*command, **kwargs):
        process = FakeProcess(code, stderr)
        sound.started.append((list(command), process))
        return process

    sound.spawn = spawn
    return sound


def test_buffer_starts_silent_is_audible_and_does_not_clip():
    samples = array('h', notes_buffer())
    lead = int(RATE * LEAD_IN)
    assert not any(samples[:lead])
    assert 0.9 * LEVEL * 32767 < max(samples) <= LEVEL * 32767 + 1
    assert 1.4 < len(samples) / RATE < 2


async def test_plays_on_the_given_sink_at_the_zone_volume():
    sound = make()
    await sound.play(SINK, 50)
    command, process = sound.started[0]
    assert f'--device={SINK}' in command and '--volume=32768' in command
    assert process.input == notes_buffer()
    await sound.play(SINK, 0)  # still audible with the slider at zero
    assert '--volume=19661' in sound.started[1][0]
    await sound.play(SINK)
    assert '--volume=65536' in sound.started[2][0] and not sound.playing


async def test_errors_carry_the_pacat_message():
    with pytest.raises(ChimeError, match='No such entity'):
        await make(1, b'Stream error: No such entity\n').play(SINK)
    sound = make()

    async def missing(*command, **kwargs):
        raise FileNotFoundError('pacat')

    sound.spawn = missing
    with pytest.raises(ChimeError, match='pacat'):
        await sound.play(SINK)
    assert not sound.playing


@pytest.fixture
async def api(monkeypatch):
    context.store.zones.clear()
    await context.bluez.init()
    context.store.get('hci0', MAC).connected = True
    monkeypatch.setattr(context.bluez, 'mock', False)
    sinks, played = {MAC: SINK}, []

    async def sink_for(mac):
        return sinks.get(mac)

    async def play(sink, percent=None):
        played.append((sink, percent))

    monkeypatch.setattr(context.audio, 'sink_for', sink_for)
    monkeypatch.setattr(context.chime, 'play', play)
    yield sinks, played
    context.store.zones.clear()
    context.store.get('hci0', MAC).connected = False


async def test_endpoint_works_without_a_zone_and_follows_software_volume(api):
    _, played = api
    assert (await api_devices.play_test_sound(MAC, 'hci0'))['ok']
    z = Zone(adapter_id='hci0', device_mac=MAC, volume=40, effective_volume_mode=VolumeMode.SOFTWARE)
    context.store.zones[z.id] = z
    await api_devices.play_test_sound(MAC, 'hci0')
    z.effective_volume_mode = VolumeMode.ABSOLUTE
    await api_devices.play_test_sound(MAC, 'hci0')
    assert played == [(SINK, None), (SINK, 40), (SINK, None)]


async def test_endpoint_errors(api, monkeypatch):
    sinks, _ = api

    async def fail(sink, percent=None):
        raise ChimeError('boom')

    monkeypatch.setattr(context.chime, 'play', fail)
    with pytest.raises(HTTPException) as e:
        await api_devices.play_test_sound(MAC, 'hci0')
    assert e.value.status_code == 502 and e.value.detail['params'] == {'error': 'boom'}
    sinks.clear()  # connected, but no audio output yet
    with pytest.raises(HTTPException) as e:
        await api_devices.play_test_sound(MAC, 'hci0')
    assert e.value.detail['code'] == 'speaker_not_connected'
    with pytest.raises(HTTPException) as e:
        await api_devices.play_test_sound('00:00:00:00:00:00', 'hci0')
    assert e.value.status_code == 409
