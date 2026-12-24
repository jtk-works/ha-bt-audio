"""Speaker card extras: now playing and group detection from the MA player, the latency offset buttons."""

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import (
    api_zones,
    context,
    music_assistant,
    status,
)  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import Zone


def test_now_playing_from_current_media():
    p = {'current_media': {'title': 'Song', 'artist': 'Band', 'album': 'X'}}
    assert music_assistant.now_playing(p) == {'title': 'Song', 'artist': 'Band'}
    assert music_assistant.now_playing({'current_media': {'title': 'Radio 357'}}) == {
        'title': 'Radio 357',
        'artist': None,
    }
    assert music_assistant.now_playing({'current_media': None}) is None
    assert music_assistant.now_playing({}) is None and music_assistant.now_playing(None) is None


def test_is_grouped_across_ma_versions():
    assert music_assistant.is_grouped({'player_id': 'a', 'synced_to': 'b'})
    assert music_assistant.is_grouped({'player_id': 'a', 'group_childs': ['a', 'b']})
    assert music_assistant.is_grouped({'player_id': 'a', 'group_members': ['b']})
    assert not music_assistant.is_grouped(
        {'player_id': 'a', 'group_childs': ['a'], 'group_members': [], 'synced_to': None}
    )
    assert not music_assistant.is_grouped(None)


@pytest.fixture
def zone():
    context.store.zones.clear()
    z = Zone(adapter_id='hci0', device_mac='AA:BB:CC:DD:EE:01', snapclient_id='bam-test')
    context.store.zones[z.id] = z
    yield z
    context.store.zones.clear()


async def test_latency_endpoint_clamps_and_saves(zone):
    assert (await api_zones.zone_latency(zone.id, 120))['latency_ms'] == 120
    assert zone.latency_ms == 120
    assert (await api_zones.zone_latency(zone.id, -10))['latency_ms'] == 0
    assert (await api_zones.zone_latency(zone.id, 5000))['latency_ms'] == 1000
    card = next(z for z in status.status()['zones'] if z['id'] == zone.id)
    assert card['latency_ms'] == 1000 and card['grouped'] is False and card['now_playing'] is None


async def test_latency_endpoint_unknown_zone(zone):
    with pytest.raises(HTTPException) as e:
        await api_zones.zone_latency('nope', 10)
    assert e.value.status_code == 404
