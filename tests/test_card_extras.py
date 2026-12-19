"""Speaker card extras: now playing and group detection from the MA player, the latency offset buttons."""

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import main  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import Zone


def test_now_playing_from_current_media():
    p = {'current_media': {'title': 'Song', 'artist': 'Band', 'album': 'X'}}
    assert main.now_playing(p) == {'title': 'Song', 'artist': 'Band'}
    assert main.now_playing({'current_media': {'title': 'Radio 357'}}) == {'title': 'Radio 357', 'artist': None}
    assert main.now_playing({'current_media': None}) is None
    assert main.now_playing({}) is None and main.now_playing(None) is None


def test_is_grouped_across_ma_versions():
    assert main.is_grouped({'player_id': 'a', 'synced_to': 'b'})
    assert main.is_grouped({'player_id': 'a', 'group_childs': ['a', 'b']})
    assert main.is_grouped({'player_id': 'a', 'group_members': ['b']})
    assert not main.is_grouped({'player_id': 'a', 'group_childs': ['a'], 'group_members': [], 'synced_to': None})
    assert not main.is_grouped(None)


@pytest.fixture
def zone():
    main.store.zones.clear()
    z = Zone(adapter_id='hci0', device_mac='AA:BB:CC:DD:EE:01', snapclient_id='bam-test')
    main.store.zones[z.id] = z
    yield z
    main.store.zones.clear()


async def test_latency_endpoint_clamps_and_saves(zone):
    assert (await main.zone_latency(zone.id, 120))['latency_ms'] == 120
    assert zone.latency_ms == 120
    assert (await main.zone_latency(zone.id, -10))['latency_ms'] == 0
    assert (await main.zone_latency(zone.id, 5000))['latency_ms'] == 1000
    card = next(z for z in main.status()['zones'] if z['id'] == zone.id)
    assert card['latency_ms'] == 1000 and card['grouped'] is False and card['now_playing'] is None


async def test_latency_endpoint_unknown_zone(zone):
    with pytest.raises(HTTPException) as e:
        await main.zone_latency('nope', 10)
    assert e.value.status_code == 404
