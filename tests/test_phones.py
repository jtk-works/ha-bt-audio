"""A phone plays on a zone's speaker over Bluetooth and the speaker goes back to Music Assistant (phones.py)."""

import asyncio
from types import SimpleNamespace

import pytest
from dbus_next import Variant
from dbus_next.errors import DBusError
from test_routing import stream

from bluetooth_audio_agent import adapters, api_phones, api_zones, context, speaker_buttons
from bluetooth_audio_agent.audio_zones import PARKING_SINK, PHONE_ZONE, ZoneAudioManager
from bluetooth_audio_agent.bluez import (
    A2DP_SINK_UUID,
    A2DP_SOURCE_UUID,
    BluezManager,
    TitleCheck,
    active_players,
    plays_audio_to_us,
    track_info,
)
from bluetooth_audio_agent.models import (
    Adapter,
    AudioBackend,
    AudioClassification,
    Device,
    Phone,
    Settings,
    VolumeMode,
    Zone,
    ZoneState,
)
from bluetooth_audio_agent.naming import visible_name
from bluetooth_audio_agent.phones import PhoneBridge, choose_zones
from bluetooth_audio_agent.volume_sync import VolumeSync

GO3, FLIP = 'F8:5C:7D:BA:36:DE', '78:44:05:F7:11:6A'
MAGIC, OTHER = 'AA:BB:CC:00:00:01', 'AA:BB:CC:00:00:02'
SOURCE = 'bluez_source.AA_BB_CC_00_00_01.a2dp_source'


def sink(mac):
    return f'bluez_sink.{mac.replace(":", "_")}.a2dp_sink'


class FakePulse:
    """pactl with the sinks of two speakers, the sources and cards of phones, streams and modules."""

    def __init__(self):
        self.sinks = ['fallback', PARKING_SINK, sink(GO3), sink(FLIP)]
        self.sources = []  # a phone's source appears only with its card on a2dp_source
        self.cards = [MAGIC, OTHER]
        self.streams = {}  # id -> [sink name, props, volume]
        self.modules = {}
        self.source_volumes = {}
        self.sink_volumes = {}
        self.calls = []
        self.next = 900

    async def __call__(self, *args, timeout=15):
        self.calls.append(args)
        command = args[1:]
        if command == ('list', 'short', 'sinks'):
            return 0, ''.join(f'{i}\t{n}\tx\n' for i, n in enumerate(self.sinks)), ''
        if command == ('list', 'short', 'sources'):
            return 0, ''.join(f'{i}\t{n}\tx\n' for i, n in enumerate(self.sources)), ''
        if command == ('list', 'short', 'modules'):
            return 0, '1\tmodule-loopback\tsource=x\n' + ''.join(f'{i}\t{m}\n' for i, m in self.modules.items()), ''
        if command == ('list', 'sink-inputs'):
            text = ''.join(
                stream(i, self.sinks.index(s)) + ''.join(f'\t\t{k} = "{v}"\n' for k, v in p.items())
                for i, (s, p, _) in self.streams.items()
            )
            return 0, text, ''
        if command == ('list', 'cards'):
            cards = ''
            for i, mac in enumerate(self.cards):
                cards += f'Card #{i}\n\tName: bluez_card.{mac.replace(":", "_")}\n\tProfiles:\n'
                cards += '\t\ta2dp_source: High Fidelity (sinks: 0, sources: 1, priority: 20, available: yes)\n'
                cards += '\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)\n\tActive Profile: off\n'
            return 0, cards, ''
        if command[0] == 'set-card-profile':
            self.sources.append(f'bluez_source.{command[1].removeprefix("bluez_card.")}.a2dp_source')
        elif command[0] == 'load-module':
            self.next += 1
            self.modules[str(self.next)] = ' '.join(command[1:])
            zone_id = command[-1].split(f'{PHONE_ZONE}=')[1].rstrip('"')
            target = next(a for a in command if a.startswith('sink=')).removeprefix('sink=')
            self.streams[str(self.next)] = [target, {PHONE_ZONE: zone_id}, 100]
            return 0, f'{self.next}\n', ''
        elif command[0] == 'unload-module':
            self.modules.pop(command[1], None)
            self.streams.pop(command[1], None)
        elif command[0] == 'move-sink-input':
            self.streams[command[1]][0] = command[2]
        elif command[0] == 'set-sink-input-volume':
            self.streams[command[1]][2] = int(command[2].rstrip('%'))
        elif command[0] == 'set-source-volume':
            self.source_volumes[command[1]] = int(command[2].rstrip('%'))
        elif command[0] == 'set-sink-volume':
            self.sink_volumes[command[1]] = int(command[2].rstrip('%'))
        return 0, '', ''


class FakeMa:
    def __init__(self):
        self.players, self.calls = {}, []

    def match(self, zone):
        return self.players.get(zone.id)

    async def action(self, pid, action, value=None):
        self.calls.append((pid, action))
        for p in self.players.values():
            if p['player_id'] == pid and action in ('play', 'pause'):
                p['playback_state'] = 'playing' if action == 'play' else 'idle'


class FakeSnapcast:
    connected = True

    def __init__(self):
        self.volumes = {}

    async def set_volume(self, client_id, percent):
        self.volumes[client_id] = percent


@pytest.fixture
def rig(store, monkeypatch):
    monkeypatch.setattr('bluetooth_audio_agent.audio_zones.shutil.which', lambda name: '/usr/bin/' + name)
    pulse, ma, snapcast, now, commands = FakePulse(), FakeMa(), FakeSnapcast(), [1000.0], []
    audio = ZoneAudioManager(store)
    audio.cmd = pulse

    async def notify():
        pass

    async def player_command(adapter, mac, command):
        commands.append((mac, command))

    volume = VolumeSync(store, audio, snapcast)
    bluez = BluezManager(store)
    bluez.player_command = player_command
    phones = PhoneBridge(store, bluez, audio, ma, volume, notify)
    phones.clock = lambda: now[0]
    phones.sleep = lambda seconds: asyncio.sleep(0)
    phones.trigger = lambda: None  # the tests call reconcile() themselves
    bluez.is_phone = phones.is_phone
    volume.on_zone_volume = phones.on_zone_volume
    r = SimpleNamespace(
        store=store, pulse=pulse, ma=ma, snapcast=snapcast, now=now, commands=commands,
        audio=audio, volume=volume, bluez=bluez, phones=phones,
    )  # fmt: skip
    r.go3 = add_zone(r, 'go3', GO3, 101, played='2026-01-01', volume=30)
    r.flip = add_zone(r, 'flip', FLIP, 102, played='2026-01-02', volume=60)
    add_phone(r, MAGIC, 'Magic6 Pro')
    return r


def add_zone(r, name, mac, pid, played, volume, mode=VolumeMode.ABSOLUTE):
    z = Zone(
        name=name, adapter_id='hci0', device_mac=mac, snapclient_id='bam-' + name, snapclient_pid=pid,
        sink_name=sink(mac), state=ZoneState.READY, audio_backend=AudioBackend.PULSE, volume=volume,
        effective_volume_mode=mode, last_played_at=played,
    )  # fmt: skip
    r.store.zones[z.id] = z
    r.pulse.streams[str(pid)] = [sink(mac), {'application.process.id': str(pid)}, 100]
    r.ma.players[z.id] = {'player_id': name, 'playback_state': 'idle'}
    return z


def add_phone(r, mac, name, remote_volume=True):
    d = Device(
        mac=mac, name=name, adapter_id='hci1', paired=True, connected=True, transport_state='idle', player_status='',
        transport_volume_supported=remote_volume, raw={'uuids': [A2DP_SOURCE_UUID]},
    )  # fmt: skip
    r.store.upsert(d)
    r.store.phones[r.store.key('hci1', mac)] = Phone(mac=mac, adapter_id='hci1', name=name)


async def play(r, mac=MAGIC, status='playing'):
    d = r.store.get('hci1', mac)
    d.transport_state, d.player_status = 'active', status
    await r.phones.reconcile()


async def stop(r, mac=MAGIC, seconds=4):
    r.store.get('hci1', mac).transport_state = 'idle'
    await r.phones.reconcile()
    r.now[0] += seconds
    await r.phones.reconcile()


def loopbacks(r):
    """zone id -> (sink, volume) of the phone streams."""
    return {p[PHONE_ZONE]: (s, v) for s, p, v in r.pulse.streams.values() if PHONE_ZONE in p}


def music(r, zone):
    """The sink the zone's snapclient plays to."""
    return r.pulse.streams[str(zone.snapclient_pid)][0]


# ---------------------------------------------------------------- which zone


def test_choice_of_zones():
    def zone(zid, played):
        return Zone(id=zid, adapter_id='hci0', device_mac=GO3, last_played_at=played)

    a, b, c = zone('a', '2026-01-01'), zone('b', '2026-01-03'), zone('c', None)
    free, own = Phone(mac=MAGIC, adapter_id='hci1'), Phone(mac=MAGIC, adapter_id='hci1', zone_id='c')
    last, every, fixed = Settings(), Settings(phone_target='all'), Settings(phone_target='zone', phone_zone_id='c')

    def ids(phone, settings, zones, playing=()):
        return [z.id for z in choose_zones(phone, settings, zones, set(playing))]

    assert ids(free, last, [a, b, c]) == ['b']  # nothing plays: the last one
    assert ids(free, last, [a, b, c], {'a'}) == ['a']  # the one playing now
    assert ids(free, last, [a, b, c], {'a', 'b'}) == ['b']  # several: the one that started last
    assert ids(free, every, [a, b, c], {'a', 'c'}) == ['a', 'c']
    assert ids(free, every, [a, b, c]) == ['b']
    assert ids(free, fixed, [a, b, c], {'a'}) == ['c']
    assert ids(free, fixed, [a, b], {'a'}) == ['a']  # the fixed speaker is off
    assert ids(own, every, [a, b, c], {'a'}) == ['c']  # the phone's own zone wins
    assert ids(own, last, [a, b], {'a'}) == ['a']  # its speaker is off
    assert ids(free, last, []) == []


# ---------------------------------------------------------------- taking over and giving back


async def test_phone_takes_the_playing_speaker_and_gives_it_back(rig):
    rig.store.settings.phone_ma_mode = 'pause'
    rig.ma.players[rig.go3.id]['playback_state'] = 'playing'
    await play(rig)
    assert list(loopbacks(rig)) == [rig.go3.id] and loopbacks(rig)[rig.go3.id][0] == sink(GO3)
    assert music(rig, rig.go3) == PARKING_SINK and music(rig, rig.flip) == sink(FLIP)
    assert rig.ma.calls == [('go3', 'pause')] and rig.go3.phone == 'Magic6 Pro'
    await rig.phones.reconcile()  # the monitor tick: nothing is started twice
    assert len(rig.pulse.modules) == 1
    await stop(rig)
    assert not loopbacks(rig) and music(rig, rig.go3) == sink(GO3) and rig.go3.phone is None
    assert rig.ma.calls == [('go3', 'pause'), ('go3', 'play')]


async def test_music_assistant_is_only_muted_by_default(rig):
    rig.ma.players[rig.go3.id]['playback_state'] = 'playing'
    await play(rig)
    assert list(loopbacks(rig)) == [rig.go3.id] and music(rig, rig.go3) == PARKING_SINK
    await stop(rig)
    assert music(rig, rig.go3) == sink(GO3) and rig.go3.volume == 30
    assert rig.ma.calls == [] and rig.ma.players[rig.go3.id]['playback_state'] == 'playing'


def music_volumes(rig, since=0):
    """Volumes set on the stream of Go 3's snapclient, in order."""
    calls = [c for c in rig.pulse.calls[since:] if c[1:3] == ('set-sink-input-volume', '101')]
    return [int(c[3].rstrip('%')) for c in calls]


async def test_music_assistant_fades_in_after_the_phone(rig):
    assert rig.store.settings.phone_fade_seconds == 1
    rig.store.settings.phone_fade_seconds = 3
    rig.ma.players[rig.go3.id]['playback_state'] = 'playing'
    await play(rig)
    await stop(rig)
    calls = [c[1:] for c in rig.pulse.calls]
    quiet, moved = ('set-sink-input-volume', '101', '20%'), ('move-sink-input', '101', sink(GO3))
    assert calls.index(quiet) < calls.index(moved)  # quiet before it is heard
    await asyncio.gather(*rig.phones.fades.values())
    volumes = music_volumes(rig)
    assert volumes == sorted(volumes) and volumes[-1] == 100 and len(volumes) > 20
    assert rig.go3.volume == 30 and not rig.phones.fades


async def test_no_fade_when_it_is_switched_off(rig):
    rig.store.settings.phone_fade_seconds = 0
    await play(rig)
    await stop(rig)
    assert not rig.phones.fades and rig.pulse.streams['102'][2] == 100


async def test_a_phone_that_plays_again_ends_the_fade(rig):
    rig.store.settings.phone_fade_seconds = 3
    rig.ma.players[rig.go3.id]['playback_state'] = 'playing'
    await play(rig)
    await stop(rig)
    for _ in range(20):
        await asyncio.sleep(0)
    assert rig.pulse.streams['101'][2] < 100
    await play(rig)
    assert not rig.phones.fades and rig.pulse.streams['101'][2] == 100 and music(rig, rig.go3) == PARKING_SINK
    await stop(rig)  # the fade may end before its first step, too
    await rig.phones.cleanup()
    assert not rig.phones.fades and rig.pulse.streams['101'][2] == 100


async def test_a_paused_player_fades_in_with_its_new_stream(rig):
    rig.store.settings.phone_ma_mode = 'pause'
    rig.ma.players[rig.go3.id]['playback_state'] = 'playing'
    await play(rig)
    old = rig.pulse.streams.pop('101')  # snapclient closes its stream after 5 s without music
    await stop(rig)
    for _ in range(20):
        await asyncio.sleep(0)
    assert rig.phones.fades
    rig.pulse.streams['555'] = [sink(GO3), old[1], 100]
    await asyncio.gather(*rig.phones.fades.values())
    volumes = [int(c[3].rstrip('%')) for c in rig.pulse.calls if c[1:3] == ('set-sink-input-volume', '555')]
    assert volumes[0] == 20 and volumes == sorted(volumes) and volumes[-1] == 100


async def test_the_speaker_goes_back_after_the_chosen_time(rig):
    assert rig.store.settings.phone_return_seconds == 2
    for seconds in (2, 10):
        rig.store.settings.phone_return_seconds = seconds
        await play(rig)
        rig.now[0] += 2.9  # nothing looked at the phone since: the time counts from the stop, not from the last look
        await stop(rig, seconds=seconds - 0.1)
        assert loopbacks(rig)
        rig.now[0] += 0.2
        await rig.phones.reconcile()
        assert not loopbacks(rig)
    rig.store.settings.phone_return_seconds = 0
    await play(rig)
    await stop(rig, seconds=0)
    assert not loopbacks(rig)


async def test_a_short_gap_between_songs_changes_nothing(rig):
    rig.store.settings.phone_ma_mode = 'pause'
    rig.ma.players[rig.go3.id]['playback_state'] = 'playing'
    await play(rig)
    await stop(rig, seconds=1)
    await play(rig)
    assert loopbacks(rig) and rig.ma.calls == [('go3', 'pause')]


async def test_music_assistant_is_resumed_only_when_the_phone_paused_it(rig):
    rig.store.settings.phone_ma_mode = 'pause'
    await play(rig)
    await stop(rig)
    assert rig.ma.calls == []


async def test_a_group_keeps_playing_without_this_speaker(rig):
    rig.store.settings.phone_ma_mode = 'pause'
    rig.ma.players[rig.go3.id].update(playback_state='playing', group_members=['go3', 'flip'])
    await play(rig)
    assert loopbacks(rig) and music(rig, rig.go3) == PARKING_SINK and rig.ma.calls == []
    await stop(rig)
    assert music(rig, rig.go3) == sink(GO3) and rig.ma.calls == []


async def test_zone_loop_and_monitor_leave_a_held_zone_on_the_silent_output(rig):
    await play(rig)
    assert await rig.audio.route(rig.flip) == (True, sink(FLIP))
    assert music(rig, rig.flip) == PARKING_SINK
    assert await rig.audio.correct_routing([rig.go3, rig.flip], {}) == []
    assert loopbacks(rig)[rig.flip.id][0] == sink(FLIP)


async def test_notifications_and_strangers_do_not_take_a_speaker(rig):
    await play(rig, status='paused')
    assert not loopbacks(rig)
    await play(rig, status='stopped')  # an app without a player: only when the sound lasts
    assert not loopbacks(rig)
    rig.now[0] += 6
    await rig.phones.reconcile()
    assert loopbacks(rig)
    await stop(rig)
    rig.store.phones.clear()  # paired, but not with "Add phone"
    await play(rig)
    assert not loopbacks(rig)


async def test_speaker_switched_off_meanwhile_waits_and_comes_back(rig):
    await play(rig)
    rig.flip.state = ZoneState.UNAVAILABLE
    await rig.phones.reconcile()
    assert not loopbacks(rig)  # and it does not jump to the other room
    rig.flip.state = ZoneState.READY
    await rig.phones.reconcile()
    assert list(loopbacks(rig)) == [rig.flip.id]


async def test_two_phones_the_later_one_wins_then_the_first_comes_back(rig):
    add_phone(rig, OTHER, 'Tablet')
    await play(rig)
    rig.now[0] += 1
    await play(rig, OTHER)
    assert rig.flip.phone == 'Tablet' and len(loopbacks(rig)) == 1
    await stop(rig, OTHER)
    assert rig.flip.phone == 'Magic6 Pro' and len(loopbacks(rig)) == 1
    assert SOURCE in next(iter(rig.pulse.modules.values()))


async def test_no_ready_speaker_is_reported_once_and_tried_again(rig):
    rig.go3.state = rig.flip.state = ZoneState.UNAVAILABLE
    for _ in range(3):
        await play(rig)
    assert [e.code for e in rig.store.events] == ['phone.no_zone']
    rig.go3.state = ZoneState.READY
    await rig.phones.reconcile()
    assert list(loopbacks(rig)) == [rig.go3.id]


async def test_without_a_source_music_assistant_keeps_playing(rig):
    rig.pulse.cards.clear()
    rig.ma.players[rig.go3.id]['playback_state'] = 'playing'
    for _ in range(2):
        await play(rig)
    assert rig.ma.calls == [] and music(rig, rig.go3) == sink(GO3) and rig.go3.phone is None
    assert [e.code for e in rig.store.events] == ['phone.audio_failed']


async def test_changed_buffer_is_used_at_once(rig):
    await play(rig)
    assert 'latency_msec=500' in next(iter(rig.pulse.modules.values()))
    rig.store.settings.phone_buffer_ms = 1000
    await rig.phones.reconcile()
    assert ['latency_msec=1000' in m for m in rig.pulse.modules.values()] == [True]
    assert len(loopbacks(rig)) == 1 and music(rig, rig.flip) == PARKING_SINK


async def test_deleted_zone_and_leftover_loopbacks_are_cleaned_up(rig):
    await play(rig)
    del rig.store.zones[rig.flip.id]
    await stop(rig)
    assert not rig.pulse.modules and rig.audio.held == set()
    await rig.audio.start_loopback('old', SOURCE, sink(GO3), 500)
    await rig.phones.cleanup()
    assert not rig.pulse.modules and ('pactl', 'unload-module', '1') not in rig.pulse.calls  # someone else's


# ---------------------------------------------------------------- volume: one knob


@pytest.mark.parametrize('mode', [VolumeMode.ABSOLUTE, VolumeMode.SOFTWARE])
async def test_phone_buttons_and_the_slider_are_one_knob(rig, mode):
    z = rig.flip
    z.effective_volume_mode = mode

    def heard():
        """What is left of the sound: phone x loopback x speaker, in %."""
        speaker = rig.pulse.sink_volumes.get(sink(FLIP), 60) if mode == VolumeMode.ABSOLUTE else 100
        return round(rig.pulse.source_volumes[SOURCE] * loopbacks(rig)[z.id][1] * speaker / 10000)

    await play(rig)
    assert rig.pulse.source_volumes[SOURCE] == 60 and abs(heard() - 60) <= 1  # the phone starts at the zone's volume

    await rig.phones.on_transport_volume('hci1', MAGIC, 57)  # echo: the phone rounded our 60 to its own step
    assert z.volume == 60
    rig.now[0] += 5
    rig.pulse.source_volumes[SOURCE] = 80  # PulseAudio follows the phone's buttons by itself
    await rig.phones.on_transport_volume('hci1', MAGIC, 80)
    assert z.volume == 80 and rig.snapcast.volumes['bam-flip'] == 80 and abs(heard() - 80) <= 1

    await rig.volume.on_snapcast_volume('bam-flip', 40, False)  # the slider in Music Assistant
    assert rig.pulse.source_volumes[SOURCE] == 40 and abs(heard() - 40) <= 1

    await stop(rig)
    assert z.volume == 60 and rig.snapcast.volumes['bam-flip'] == 60
    if mode == VolumeMode.ABSOLUTE:
        assert rig.pulse.sink_volumes[sink(FLIP)] == 60


async def test_phone_without_remote_volume_keeps_its_own(rig):
    rig.store.get('hci1', MAGIC).transport_volume_supported = False
    await play(rig)
    await rig.volume.on_snapcast_volume('bam-flip', 40, False)
    assert rig.pulse.source_volumes[SOURCE] == 100 and loopbacks(rig)[rig.flip.id][1] == 100
    assert rig.pulse.sink_volumes[sink(FLIP)] == 40


async def test_several_zones_move_by_the_same_step(rig):
    rig.store.settings.phone_target = 'all'
    for p in rig.ma.players.values():
        p['playback_state'] = 'playing'
    await play(rig)
    assert set(loopbacks(rig)) == {rig.go3.id, rig.flip.id} and rig.pulse.source_volumes[SOURCE] == 30
    rig.now[0] += 5
    await rig.phones.on_transport_volume('hci1', MAGIC, 50)
    assert (rig.go3.volume, rig.flip.volume) == (50, 80)


# ---------------------------------------------------------------- calls, pairing, adapter limit


def test_calls_stay_on_the_phone(rig):
    path = '/org/bluez/hci1/dev_' + MAGIC.replace(':', '_')
    speaker = '/org/bluez/hci0/dev_' + GO3.replace(':', '_')
    tail = '-0000-1000-8000-00805f9b34fb'
    for uuid in ('0000111f', '0000111e', '00001112', '00001108'):
        assert not rig.bluez.service_allowed(path, uuid + tail)
        assert rig.bluez.service_allowed(speaker, uuid + tail)
    for uuid in ('0000110d', '0000110e', '0000110a'):
        assert rig.bluez.service_allowed(path, uuid + tail)
    assert [e.code for e in rig.store.events] == ['phone.calls_refused']


@pytest.fixture
async def app(monkeypatch):
    """The real wiring (context.py) in mock mode."""
    s = context.store
    for group in (s.zones, s.devices, s.phones, s.discovered):
        group.clear()
    s.settings = Settings()
    s.events.clear()
    monkeypatch.setattr(context.supervisors, 'start', lambda zid: None)
    await adapters.refresh_adapters()
    yield s
    await context.phones.stop_pairing()
    for group in (s.zones, s.devices, s.phones, context.phones.holds):
        group.clear()


async def test_pairing_window_adopts_only_a_phone_and_closes(app, monkeypatch):
    visible, trusted = [], []

    async def set_discoverable(adapter, seconds):
        visible.append((adapter, seconds))

    async def trust(adapter, mac, value=True):
        trusted.append((mac, value))

    monkeypatch.setattr(context.bluez, 'set_discoverable', set_discoverable)
    monkeypatch.setattr(context.bluez, 'trust', trust)
    old = Device(mac=OTHER, name='Old', adapter_id='hci1', paired=True, raw={'uuids': [A2DP_SOURCE_UUID]})
    app.upsert(old)
    app.zones['z'] = Zone(id='z', adapter_id='hci0', device_mac=GO3)
    assert context.phones.pairing_choice() == 'hci1'  # not the adapter of the only speaker
    app.settings.phone_adapter = '00:11:22:33:44:55'
    assert context.phones.pairing_choice() == 'hci0'
    app.settings.phone_adapter = ''
    r = await api_phones.start_pairing()
    assert r['running'] and r['visible_as'] == 'Homeassistant - TP-Link UB500 Adapter' and visible == [('hci1', 60)]

    app.upsert(Device(mac=FLIP, adapter_id='hci1', paired=True, raw={'uuids': [A2DP_SINK_UUID]}))  # a speaker
    both = [A2DP_SOURCE_UUID, A2DP_SINK_UUID]
    assert plays_audio_to_us(Device(mac=OTHER, raw={'uuids': both, 'icon': 'computer'}))
    assert not plays_audio_to_us(Device(mac=OTHER, raw={'uuids': both, 'icon': 'audio-card'}))
    assert not await context.phones._adopt()  # nor the phone that was paired before and did not connect
    app.upsert(Device(mac=MAGIC, name='Magic6 Pro', adapter_id='hci1', paired=True, raw={'uuids': [A2DP_SOURCE_UUID]}))
    for _ in range(30):
        await asyncio.sleep(0.1)
        if not context.phones.pairing_adapter:
            break
    assert [p.name for p in app.phones.values()] == ['Magic6 Pro'] and trusted == [(MAGIC, False)]
    assert visible[-1] == ('hci1', 0) and not context.phones.pairing_status()['running']
    assert context.phones.pairing_status()['last_paired'] == 'Magic6 Pro'

    await api_phones.update_phone(MAGIC, 'hci1', api_phones.PhoneUpdate(zone_id='z'))
    assert type(app)(app.path, app.log).phones[app.key('hci1', MAGIC)].zone_id == 'z'  # saved in state.json
    await api_zones.delete_zone('z')
    assert app.phones[app.key('hci1', MAGIC)].zone_id is None


async def test_a_phone_does_not_count_for_the_adapter_limit(app):
    def add(mac, profiles, **kw):
        app.upsert(Device(mac=mac, adapter_id='hci1', paired=True, connected=True, audio_profiles=profiles, **kw))

    add(GO3, ['A2DP Sink'], audio_classification=AudioClassification.CONFIRMED)
    add(MAGIC, ['Advanced Audio'], audio_classification=AudioClassification.CONFIRMED)
    assert adapters.shared_adapters()
    app.phones[app.key('hci1', MAGIC)] = Phone(mac=MAGIC, adapter_id='hci1')
    assert not adapters.shared_adapters()
    await adapters.enforce_single_device()
    assert app.get('hci1', MAGIC).connected
    assert [d.mac for d in adapters.audio_lists()[0]] == [GO3]  # and it is not in the list of speakers


async def test_speaker_buttons_and_the_card_control_the_phone(app, monkeypatch):
    sent = []

    async def player_command(adapter, mac, command):
        if command == 'previous':
            raise DBusError('org.bluez.Error.Failed', 'Failed')
        sent.append((mac, command))

    monkeypatch.setattr(context.bluez, 'player_command', player_command)
    app.zones['z'] = Zone(id='z', adapter_id='hci0', device_mac=GO3)
    key = app.key('hci1', MAGIC)
    app.phones[key] = Phone(mac=MAGIC, adapter_id='hci1')
    app.upsert(Device(mac=MAGIC, adapter_id='hci1', paired=True, connected=True, transport_state='active'))
    context.phones.holds['z'] = SimpleNamespace(phone=key)
    assert speaker_buttons.adapter_playing('hci0')
    await speaker_buttons.on_avrcp_command('hci0', 'play')
    await speaker_buttons.on_avrcp_command('hci0', 'next')
    await api_zones.playback('z', 'pause')
    assert sent == [(MAGIC, 'pause'), (MAGIC, 'next'), (MAGIC, 'pause')]
    await speaker_buttons.on_avrcp_command('hci0', 'previous')
    assert app.events[-1].code == 'phone.command_failed'


def test_automatic_adapter_avoids_the_speaker_the_phone_plays_on(rig):
    s, go3, flip, choice = rig.store, rig.go3, rig.flip, rig.phones.pairing_choice
    s.adapters = {i: Adapter(id=i, path='/' + i, powered=True) for i in ('hci0', 'hci1')}
    flip.adapter_id = 'hci1'
    for z in (go3, flip):
        s.upsert(Device(mac=z.device_mac, adapter_id=z.adapter_id, connected=True))

    assert choice() == 'hci0'  # one zone on each adapter, Flip played last
    rig.ma.players[go3.id]['playback_state'] = 'playing'
    assert choice() == 'hci1'  # playing now comes before played last

    s.settings.phone_target, s.settings.phone_zone_id = 'zone', flip.id
    flip.state = ZoneState.BACKOFF
    assert choice() == 'hci0'  # the fixed speaker counts also while it is off

    s.settings.phone_target, flip.state = 'all', ZoneState.READY
    rig.ma.players[flip.id]['playback_state'] = 'playing'
    assert choice() == 'hci0'  # a phone would play on both, and nothing else differs
    s.get('hci0', GO3).connected = False
    s.get('hci1', FLIP).connected = True
    assert choice() == 'hci0'
    s.get('hci0', GO3).connected, s.get('hci1', FLIP).connected = True, False
    assert choice() == 'hci1'  # the adapter with fewer connected speakers

    s.adapters['hci0'].powered = False
    assert choice() == 'hci1'  # the only one left
    s.adapters['hci0'].powered = True
    s.zones.clear()
    assert choice() == 'hci0'


def test_track_info():
    assert track_info({'Title': ' Feel Good Inc. ', 'Artist': 'Gorillaz'}) == {
        'title': 'Feel Good Inc.',
        'artist': 'Gorillaz',
    }
    assert track_info({'Title': 'Podcast', 'Artist': ''}) == {'title': 'Podcast', 'artist': None}
    assert track_info({'Title': 'Not Provided', 'Artist': 'Not Provided'}) is None  # Android without a title
    assert track_info({'Duration': 1000}) is None and track_info(None) is None


async def test_zone_shows_the_title_from_the_phone(rig):
    shown = []

    async def notify():
        shown.append(rig.phones.now_playing(rig.flip.id))

    def track(title):
        path = f'/org/bluez/hci1/dev_{MAGIC.replace(":", "_")}/player0'
        body = ['org.bluez.MediaPlayer1', {'Track': Variant('a{sv}', {'Title': Variant('s', title)})}, []]
        rig.bluez._on_message(
            SimpleNamespace(
                member='PropertiesChanged', interface='org.freedesktop.DBus.Properties', path=path, body=body
            )
        )

    rig.phones.notify = notify
    track('One')
    assert rig.phones.now_playing(rig.flip.id) is None  # the phone does not play on the zone yet
    await play(rig)
    await rig.phones._reconcile_and_notify()
    track('Two')
    await rig.phones._reconcile_and_notify()  # the next song is sent to the panel at once
    await rig.phones._reconcile_and_notify()  # and nothing when nothing changed
    assert [m['title'] for m in shown] == ['One', 'Two']
    assert rig.phones.now_playing(rig.go3.id) is None
    await stop(rig)
    assert rig.phones.now_playing(rig.flip.id) is None


async def test_changed_speaker_choice_works_while_the_phone_plays(rig):
    rig.store.settings.phone_ma_mode = 'pause'
    ma = {z.id: rig.ma.players[z.id] for z in (rig.go3, rig.flip)}
    ma[rig.flip.id]['playback_state'] = 'playing'
    await play(rig)
    assert set(loopbacks(rig)) == {rig.flip.id}

    ma[rig.go3.id]['playback_state'] = 'playing'  # started later: it keeps playing Music Assistant
    await rig.phones.reconcile()
    assert set(loopbacks(rig)) == {rig.flip.id}

    rig.store.settings.phone_target = 'all'
    await rig.phones.reconcile()
    assert set(loopbacks(rig)) == {rig.go3.id, rig.flip.id}  # Flip stays, although its MA player is paused now
    assert ma[rig.go3.id]['playback_state'] == 'idle'

    next(iter(rig.store.phones.values())).zone_id = rig.go3.id
    await rig.phones.reconcile()
    assert set(loopbacks(rig)) == {rig.go3.id}
    assert ma[rig.flip.id]['playback_state'] == 'playing'  # back with Music Assistant


def test_the_player_in_use_is_followed(rig):
    device = f'/org/bluez/hci1/dev_{MAGIC.replace(":", "_")}'
    one, two, key = device + '/player0', device + '/player1', ('hci1', MAGIC)

    def players(first, second, control=None):
        objects = {device: {'org.bluez.MediaControl1': {'Player': control} if control else {}}}
        for path, status in ((one, first), (two, second)):
            objects[path] = {'org.bluez.MediaPlayer1': {'Status': status}}
        return active_players(objects)

    assert players('playing', 'paused', one) == {key: one}
    assert players('paused', 'playing', one) == {key: one}
    assert players('playing', 'paused') == {key: one}  # not named: the one that plays
    assert players('paused', 'paused') == {key: two}
    assert active_players({device: {'org.bluez.Device1': {}}}) == {}

    def track(path, title):
        body = ['org.bluez.MediaPlayer1', {'Track': {'Title': title}}, []]
        interface = 'org.freedesktop.DBus.Properties'
        rig.bluez._on_message(SimpleNamespace(member='PropertiesChanged', interface=interface, path=path, body=body))

    rig.bluez.players[key] = one
    track(one, 'Song')
    track(two, 'Video in the background')
    assert rig.bluez.tracks[key]['title'] == 'Song' and len(rig.bluez.player_log) == 2


def test_a_title_of_an_earlier_song_is_not_shown():
    def player(title, position, **more):
        return {'Track': {'Title': title, 'Duration': 327000}, 'Position': position, **more}

    check = TitleCheck()
    assert not check.update(player('One', 60000), 100)
    assert not check.update(player('One', 63000), 103)
    assert not check.update(player('One', 66000), 107)
    assert not check.update(player('One', 30000), 110)  # moved back within the song
    assert check.update(player('One', 1500), 113)  # from the start, and no new title came
    assert check.update(player('One', 4500), 116)
    assert not check.update(player('Two', 7500), 119)  # a new title is right again
    assert not check.update(player('Two', 500), 122)  # its position came a moment later
    assert check.update(player('Two', 330000), 460)  # longer than the song
    assert not TitleCheck().update(player('One', 0), 100)

    check = TitleCheck()
    check.update(player('One', 320000, Repeat='singletrack'), 100)
    assert not check.update(player('One', 1000, Repeat='singletrack'), 110)  # the same song again


async def test_volume_the_phone_remembers_is_not_taken_over(rig):
    await play(rig)
    path, player = f'/org/bluez/hci1/dev_{MAGIC.replace(":", "_")}/avrcp/player0', {'org.bluez.MediaPlayer1': {}}
    rig.bluez.on_remote_control = rig.phones.on_remote_control
    rig.now[0] += 60
    for connected in (False, True):  # the remote control was away for a moment
        rig.bluez._player_seen(path, player, connected)
        rig.pulse.source_volumes[SOURCE] = 95
        await rig.phones.on_transport_volume('hci1', MAGIC, 95)
        assert rig.flip.volume == 60 and rig.pulse.source_volumes[SOURCE] == 60  # the phone gets ours back
    rig.now[0] += 4
    await rig.phones.on_transport_volume('hci1', MAGIC, 70)  # its buttons work again
    assert rig.flip.volume == 70


def test_name_on_phones():
    def adapter(number, hardware=None, builtin=False):
        path, address = f'/hci{number}', f'00:00:00:00:AB:0{number}'
        name = f'homeassistant #{number + 1}'
        return Adapter(id=path[1:], path=path, address=address, name=name, hardware=hardware, builtin=builtin)

    usb, plain, inside = adapter(0, 'UGREEN BT5.4 Adapter'), adapter(1), adapter(2, builtin=True)
    three = [usb, plain, inside]
    assert visible_name(usb, three, {}) == 'Homeassistant - UGREEN BT5.4 Adapter'
    assert visible_name(plain, three, {}) == 'Homeassistant - Bluetooth adapter'
    assert visible_name(inside, three, {}) == 'Homeassistant - Built-in Bluetooth'
    assert visible_name(plain, three, {plain.address: 'Salon'}) == 'Homeassistant - Salon'
    twin = adapter(3, 'UGREEN BT5.4 Adapter')
    assert visible_name(twin, [usb, twin], {}) == 'Homeassistant - UGREEN BT5.4 Adapter AB03'
    long = visible_name(usb, three, {usb.address: 'ż' * 40})
    assert len(long.encode()) <= 48 and long.endswith('ż')  # no half of a letter


async def test_adapters_are_named_for_phones(app, monkeypatch):
    given = []

    async def set_alias(adapter, name):
        if name.endswith('Broken'):
            raise DBusError('org.bluez.Error.Failed', 'no')
        given.append((adapter, name))

    monkeypatch.setattr(context.bluez, 'set_alias', set_alias)
    one, two = app.adapters['hci0'], app.adapters['hci1']
    one.alias, two.alias = one.name, 'Living room PC'  # the second one was named by somebody else
    app.adapter_aliases = {}
    await adapters.name_adapters()
    await adapters.name_adapters()
    assert given == [('hci0', 'Homeassistant - Built-in Bluetooth')] and two.alias == 'Living room PC'
    app.settings.adapter_names = {one.address: 'Salon'}
    await adapters.name_adapters()
    assert one.alias == 'Homeassistant - Salon' == app.adapter_aliases[one.address]
    app.settings.adapter_names = {one.address: 'Broken'}
    await adapters.name_adapters()
    await adapters.name_adapters()
    assert [e.code for e in app.events].count('adapter.name_failed') == 1 and one.alias == 'Homeassistant - Salon'


async def test_idle_phone_is_disconnected(rig):
    gone, phones, d = [], rig.phones, rig.store.get('hci1', MAGIC)

    async def disconnect(adapter, mac):
        if rig.store.settings.phone_idle_minutes == 7:
            raise RuntimeError('busy')
        gone.append(mac)
        d.connected = False

    async def wait(minutes):
        rig.now[0] += minutes * 60
        await phones.reconcile()
        await asyncio.gather(*phones.tasks)

    rig.bluez.disconnect = disconnect
    await play(rig)
    await wait(30)  # it plays
    assert not gone
    await stop(rig)
    await wait(4)
    phones.pairing_adapter = 'hci1'
    await wait(4)
    phones.pairing_adapter = None
    await wait(0)  # the time starts again after the pairing window
    await wait(4)
    assert not gone
    await wait(1)
    assert gone == [MAGIC] and rig.store.events[-1].code == 'phone.idle_disconnected'

    d.connected = True  # connected again: it gets the whole time again
    await wait(0)
    await wait(4)
    assert len(gone) == 1
    rig.store.settings.phone_idle_minutes = 0
    await wait(600)
    assert len(gone) == 1  # never
    rig.store.settings.phone_idle_minutes = 7
    await wait(0)
    await wait(7)
    assert rig.store.events[-1].code == 'phone.idle_failed'


# ---------------------------------------------------------------- a phone that does not use our volume


@pytest.fixture
def silent_phone(rig, monkeypatch):
    rig.renewed = []

    async def renew(adapter_id, mac):
        rig.renewed.append((adapter_id, mac))

    monkeypatch.setattr(rig.bluez, 'renew_remote_control', renew)

    async def tell(what, kind, seconds=0.0, direction='from'):
        rig.phones.on_volume_message('hci1', {'device': MAGIC, 'direction': direction, 'what': what, 'kind': kind})
        rig.now[0] += seconds
        await rig.phones.reconcile()
        await asyncio.sleep(0.01)

    rig.tell = tell
    return rig


async def test_silent_phone_gets_its_remote_control_again_once(silent_phone):
    r = silent_phone
    await r.tell('events', 'notify', 60)
    assert not r.renewed  # it plays somewhere else, so it has no reason to tell its volume here
    await play(r)
    await r.tell('events', 'interim', 1, direction='to')
    assert not r.renewed
    r.now[0] += 4
    await r.phones.reconcile()
    await asyncio.sleep(0.01)
    assert r.renewed == [('hci1', MAGIC)] and r.store.events[-1].code == 'phone.volume_renewed'
    await r.tell('events', 'notify', 60)
    assert len(r.renewed) == 1  # it did not help: not again and again
    r.store.get('hci1', MAGIC).connected = False
    await r.phones.reconcile()
    r.store.get('hci1', MAGIC).connected = True
    await play(r)
    await r.tell('events', 'notify', 5)
    assert len(r.renewed) == 2


async def test_phone_that_tells_its_volume_is_left_alone(silent_phone):
    r = silent_phone
    await play(r)
    await r.tell('events', 'notify')
    await r.tell('set', 'control', 60)
    await r.tell('events', 'notify', 60)  # after every change of ours
    assert not r.renewed


async def test_failed_renewal_is_reported(silent_phone, monkeypatch):
    r = silent_phone

    async def broken(adapter_id, mac):
        raise RuntimeError('gone')

    monkeypatch.setattr(r.bluez, 'renew_remote_control', broken)
    await play(r)
    await r.tell('events', 'notify', 5)
    assert r.store.events[-1].code == 'phone.volume_renew_failed' and r.store.events[-1].data['error'] == 'gone'


async def test_a_shortcut_only_for_one_speaker_on_the_same_adapter(rig):
    told = []
    rig.phones.on_shortcut = told.append
    await play(rig)
    assert told[-1] == {}  # another adapter
    rig.flip.adapter_id = 'hci1'
    await rig.phones.reconcile()
    assert told[-1] == {'hci1': (MAGIC, FLIP)}
    rig.flip.effective_volume_mode = VolumeMode.SOFTWARE  # the phone would play at full volume
    await rig.phones.reconcile()
    assert told[-1] == {}
    rig.flip.effective_volume_mode = VolumeMode.ABSOLUTE
    await rig.phones.reconcile()
    assert told[-1]

    route = rig.audio.route

    async def routed(zone):
        assert told[-1] == {}  # before Music Assistant plays there again
        told.append('routed')
        await route(zone)

    rig.audio.route = routed
    await stop(rig)
    assert 'routed' in told and told[-1] == {}
