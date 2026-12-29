"""Music Assistant stops a player whose snapclient goes away. After a restart by BT Audio the music has to go on."""

import asyncio

import pytest
from test_v33 import make_zone, wait_until

from bluetooth_audio_agent.playback_resume import PlaybackResume


class FakeMA:
    def __init__(self, state='playing', **player):
        self.player = {'player_id': 'p1', 'playback_state': state, 'available': True, **player}
        self.on_connected, self.on_disconnected, self.on_core_state = [], [], []
        self.actions, self.obeys, self.error = [], True, None

    def match(self, zone):
        return self.player

    async def action(self, player_id, action):
        self.actions.append(action)
        if self.error:
            raise self.error
        if self.obeys:
            self.player = {**self.player, 'playback_state': 'playing'}


@pytest.fixture
def play(store, monkeypatch):
    for name, value in {'STEP': 0.01, 'STOP_SEEN': 0.15, 'RESTART_WAIT': 10}.items():
        monkeypatch.setattr(PlaybackResume, name, value)

    def make(**player):
        ma = FakeMA(**player)
        resume = PlaybackResume(store, ma)
        resume.frozen = False
        return ma, resume, make_zone(store)

    return make


def codes(store):
    return [e.code for e in store.events if e.type == 'resume']


async def test_music_stopped_by_the_restart_goes_on(store, play):
    ma, resume, zone = play()
    resume.snapclient_restarts(zone)
    await asyncio.sleep(0.03)
    ma.player = {**ma.player, 'playback_state': 'idle', 'available': False}
    await asyncio.sleep(0.05)
    assert ma.actions == []  # the new snapclient is not there yet
    ma.player = {**ma.player, 'available': True}
    assert await wait_until(lambda: codes(store) == ['resume.after_snapclient'])
    assert ma.actions == ['play']


async def test_music_that_did_not_stop_is_left_alone(store, play):
    ma, resume, zone = play()
    resume.snapclient_restarts(zone)
    await resume._restarts[zone.id]
    ma.player = {**ma.player, 'playback_state': 'paused'}  # by the owner, later
    await asyncio.sleep(0.05)
    assert ma.actions == [] and codes(store) == []


@pytest.mark.parametrize('player', [{'state': 'idle'}, {'state': 'paused'}, {'synced_to': 'leader'}])
async def test_nothing_starts_that_did_not_play_by_itself(store, play, player):
    ma, resume, zone = play(**player)
    resume.snapclient_restarts(zone)
    assert not resume._restarts


async def test_a_player_that_does_not_start_is_reported_once(store, play):
    ma, resume, zone = play()
    ma.obeys = False
    resume.snapclient_restarts(zone)
    ma.player = {**ma.player, 'playback_state': 'idle'}
    await resume._restarts[zone.id]
    assert ma.actions == ['play'] * PlaybackResume.PLAY_ATTEMPTS
    assert codes(store) == ['resume.after_snapclient_failed']
