"""Streams put back where they belong after PulseAudio moved them (switch-on-connect, rescue to the default sink)."""

from test_v33 import FakePactl

from bluetooth_audio_agent.audio_zones import (
    PARKING_SINK,
    ZoneAudioManager,
    is_snapclient_stream,
    parse_sink_inputs,
)
from bluetooth_audio_agent.models import AudioBackend, Zone, ZoneState

GO3 = 'bluez_sink.F8_5C_7D_BA_36_DE.a2dp_sink'
GO = 'bluez_sink.78_44_05_F7_11_6A.a2dp_sink'


def stream(index, sink, **props):
    lines = [f'Sink Input #{index}', '\tDriver: protocol-native.c', f'\tSink: {sink}', '\tProperties:']
    lines += [f'\t\t{k.replace("_", ".")} = "{v}"' for k, v in props.items()]
    return '\n'.join(lines) + '\n'


def zone(name, mac, pid, sink, state=ZoneState.READY):
    return Zone(
        name=name,
        adapter_id='hci1',
        device_mac=mac,
        snapclient_id='bam-' + name,
        snapclient_pid=pid,
        sink_name=sink,
        state=state,
        audio_backend=AudioBackend.PULSE,
    )


def test_parse_sink_inputs_and_exact_matching():
    text = stream(242, 23, application_name='ALSA plug-in [snapclient]', application_process_id='101')
    text += stream(228, 1, application_name='bt-audio-keep-awake', media_name='zone-1')
    first, second = parse_sink_inputs(text)
    assert first == {
        'id': '242',
        'sink': '23',
        'props': {'application.name': 'ALSA plug-in [snapclient]', 'application.process.id': '101'},
    }
    assert second['props']['media.name'] == 'zone-1'
    assert is_snapclient_stream(first, zone('kuchnia', 'F8:5C:7D:BA:36:DE', 101, GO3))
    assert not is_snapclient_stream(first, zone('kuchnia', 'F8:5C:7D:BA:36:DE', 1011, GO3))


async def test_streams_moved_by_pulseaudio_go_back(store):
    kitchen = zone('kuchnia', 'F8:5C:7D:BA:36:DE', 101, GO3)
    living = zone('livingroom', '78:44:05:F7:11:6A', 202, GO, state=ZoneState.UNAVAILABLE)
    pactl = FakePactl(sinks=['sendspin_fallback', PARKING_SINK, GO3])  # indexes 0, 1, 2
    pactl.inputs = (
        stream(10, 0, application_process_id='101')  # kitchen's player rescued to the default sink
        + stream(11, 0, application_process_id='202')  # living room's speaker is off: belongs on the silent output
        + stream(12, 0, application_name='bt-audio-keep-awake', media_name=kitchen.id)  # kitchen's tone, moved away
        + stream(13, 0, application_process_id='999')  # someone else's stream: left alone
    )
    audio = ZoneAudioManager(store)
    audio.cmd = pactl
    moves = await audio.correct_routing([kitchen, living], {kitchen.id: GO3})
    assert moves == [
        {'zone_id': kitchen.id, 'stream': 'snapclient', 'from': 'sendspin_fallback', 'to': GO3},
        {'zone_id': kitchen.id, 'stream': 'keep_awake', 'from': 'sendspin_fallback', 'to': GO3},
        {'zone_id': living.id, 'stream': 'snapclient', 'from': 'sendspin_fallback', 'to': PARKING_SINK},
    ]
    assert ('pactl', 'move-sink-input', '13', GO3) not in pactl.calls


async def test_streams_in_place_are_not_moved(store):
    kitchen = zone('kuchnia', 'F8:5C:7D:BA:36:DE', 101, GO3)
    pactl = FakePactl(sinks=[GO3])
    pactl.inputs = stream(10, 0, application_process_id='101')
    audio = ZoneAudioManager(store)
    audio.cmd = pactl
    assert await audio.correct_routing([kitchen], {}) == []
    assert not [c for c in pactl.calls if c[1] == 'move-sink-input']
