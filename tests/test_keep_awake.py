"""Keep-awake stream (keep_awake.py): when it runs, how it follows the sink, and the tone it plays."""

import asyncio
import json
from array import array

from bluetooth_audio_agent.keep_awake import LEVEL, RATE, KeepAwake, tone_buffer
from bluetooth_audio_agent.models import AudioBackend, IdleMode, Zone, ZoneState
from bluetooth_audio_agent.state import StateStore

SINK = 'bluez_sink.F8_5C_7D_BA_36_DE.a2dp_sink'


class FakeStdin:
    def __init__(self):
        self.written = 0
        self.closed = False

    def write(self, data):
        if self.closed:
            raise BrokenPipeError
        self.written += len(data)

    async def drain(self):
        await asyncio.sleep(0.01)


class FakeStderr:
    def __init__(self, text=b''):
        self.text = text

    async def read(self):
        return self.text


class FakeProcess:
    def __init__(self, command):
        self.command = command
        self.returncode = None
        self.stdin = FakeStdin()
        self.stderr = FakeStderr()
        self.terminated = False

    def die(self, code, stderr=b''):
        self.returncode = code
        self.stderr = FakeStderr(stderr)
        self.stdin.closed = True

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.returncode = -9

    async def wait(self):
        return self.returncode


class FakeAudio:
    def backend_for(self, zone):
        return zone.audio_backend

    def pulse_server(self):
        return 'unix:/run/audio/pulse.sock'


def make(store):
    keep = KeepAwake(store, FakeAudio())
    keep.started = []

    async def spawn(*command, **kwargs):
        process = FakeProcess(list(command))
        keep.started.append(process)
        return process

    keep.spawn = spawn
    return keep


def ready_zone(store, **kw):
    z = Zone(
        adapter_id='hci0',
        device_mac='F8:5C:7D:BA:36:DE',
        audio_backend=AudioBackend.PULSE,
        state=ZoneState.READY,
        sink_name=SINK,
        **kw,
    )
    store.zones[z.id] = z
    return z


def test_wanted_only_for_a_ready_pulse_zone_with_keep_awake(store):
    keep = make(store)
    z = ready_zone(store)
    assert keep.wanted(z)
    for change in (
        {'idle_mode': IdleMode.SLEEP},
        {'state': ZoneState.UNAVAILABLE},
        {'enabled': False},
        {'sink_name': None},
        {'audio_backend': AudioBackend.ALSA},
    ):
        assert not keep.wanted(z.model_copy(update=change)), change


async def test_reconcile_starts_on_the_sink_and_stops_after_switching_to_sleep(store):
    keep = make(store)
    z = ready_zone(store)
    await keep.reconcile([z])
    assert len(keep.started) == 1
    command = keep.started[0].command
    assert command[0] == 'pacat' and f'--device={SINK}' in command and '--format=s16le' in command
    await asyncio.sleep(0.05)
    assert keep.started[0].stdin.written >= len(keep.buffer)  # the writer feeds the tone
    await keep.reconcile([z])
    assert len(keep.started) == 1  # running and on the same sink: left alone
    z.idle_mode = IdleMode.SLEEP
    await keep.reconcile([z])
    assert keep.started[0].terminated and not keep.procs


async def test_reconcile_follows_a_sink_change_and_stops_deleted_zones(store):
    keep = make(store)
    z = ready_zone(store)
    await keep.reconcile([z])
    z.sink_name = SINK + '.2'
    await keep.reconcile([z])
    assert keep.started[0].terminated
    assert f'--device={SINK}.2' in keep.started[1].command
    await keep.reconcile([])  # zone deleted
    assert keep.started[1].terminated and not keep.procs and not keep.writers


async def test_dead_stream_is_restarted_and_reported_once(store):
    keep = make(store)
    z = ready_zone(store)
    await keep.reconcile([z])
    for n in range(2):
        keep.started[-1].die(1, b'Stream error: No such entity')
        await keep.reconcile([z])
        assert len(keep.started) == n + 2
    failed = [e for e in store.events if e.code == 'keep_awake.failed']
    assert len(failed) == 1 and 'No such entity' in failed[0].data['error']


async def test_missing_pacat_is_reported_not_raised(store):
    keep = make(store)

    async def missing(*command, **kwargs):
        raise FileNotFoundError('pacat')

    keep.spawn = missing
    z = ready_zone(store)
    await keep.reconcile([z])
    await keep.reconcile([z])
    assert [e.code for e in store.events].count('keep_awake.failed') == 1
    assert not keep.procs


async def test_sleep_after_keeps_the_speaker_on_for_the_set_time_after_music(store):
    keep = make(store)
    now = [1000.0]
    keep.clock = lambda: now[0]
    z = ready_zone(store, idle_mode=IdleMode.SLEEP_AFTER, idle_minutes=20, streaming=True)
    for _ in range(3):  # a long album: the countdown does not run while music plays
        now[0] += 3600
        await keep.reconcile([z])
        assert keep.procs
    z.streaming = False
    now[0] += 20 * 60 - 1
    await keep.reconcile([z])
    assert keep.procs
    now[0] += 1
    await keep.reconcile([z])
    assert not keep.procs
    z.streaming = True  # music again: the tone is back
    await keep.reconcile([z])
    assert keep.procs


async def test_sleep_after_counts_from_the_moment_the_speaker_connects(store):
    keep = make(store)
    now = [1000.0]
    keep.clock = lambda: now[0]
    z = ready_zone(store, idle_mode=IdleMode.SLEEP_AFTER, idle_minutes=2)
    await keep.reconcile([z])
    assert keep.procs
    now[0] += 121
    await keep.reconcile([z])
    assert not keep.procs
    z.state = ZoneState.UNAVAILABLE  # the speaker switched itself off…
    await keep.reconcile([z])
    z.state = ZoneState.READY  # …and was switched on again
    await keep.reconcile([z])
    assert keep.procs


def test_tone_is_one_second_of_a_quiet_whole_period_sine():
    samples = array('h', tone_buffer())
    assert len(samples) == RATE
    assert samples[0] == 0 and abs(samples[-1]) < 5  # ends where it starts: no click when looped
    assert max(samples) == round(32767 * LEVEL) and min(samples) == -round(32767 * LEVEL)


def test_zone_from_older_state_keeps_the_speaker_awake(tmp_path):
    state = tmp_path / 'state.json'
    zone = Zone(adapter_id='hci0', device_mac='AA:BB:CC:DD:EE:FF').model_dump(mode='json')
    del zone['idle_mode']
    state.write_text(json.dumps({'zones': [zone]}), 'utf-8')
    store = StateStore(str(state), str(tmp_path / 'events.jsonl'))
    assert next(iter(store.zones.values())).idle_mode == IdleMode.KEEP_AWAKE
