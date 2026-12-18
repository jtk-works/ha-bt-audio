"""Matching a zone to its Music Assistant player (Play/Pause, volume and resume depend on it)."""

from test_v33 import MAC

from bluetooth_audio_agent.models import Zone
from bluetooth_audio_agent.music_assistant import MusicAssistantClient, ma_player_id, normalize_url


def client(store, *players):
    c = MusicAssistantClient(store)
    c.connected = True
    c.players = {p['player_id']: p for p in players}
    return c


def zone(snapclient_id, **kw):
    return Zone(name='Kuchnia', adapter_id='hci1', device_mac=MAC, snapclient_id=snapclient_id, **kw)


def test_ma_player_id_follows_music_assistant_rule():
    # MA: "ma_" + re.sub(r"\W+", "", snap_client.identifier)
    assert ma_player_id('bam-kuchnia') == 'ma_bamkuchnia'
    assert ma_player_id('bam-kuchnia-2') == 'ma_bamkuchnia2'


def test_match_by_ma_id_regardless_of_player_name(store):
    p = {'player_id': 'ma_bamkuchnia', 'name': 'Kuchnia BT'}  # the name does not contain the snapclient_id
    assert client(store, p).match(zone('bam-kuchnia')) is p


def test_no_false_match_on_similar_ids(store):
    other = {'player_id': 'ma_bamkuchnia2', 'name': 'Kuchnia 2 BT'}
    assert client(store, other).match(zone('bam-kuchnia')) is None


def test_manual_player_id_wins(store):
    auto = {'player_id': 'ma_bamkuchnia', 'name': 'Kuchnia BT'}
    manual = {'player_id': 'up_kuchnia', 'name': 'Group'}
    c = client(store, auto, manual)
    assert c.match(zone('bam-kuchnia', music_assistant_player_id='up_kuchnia')) is manual
    assert c.match(zone('bam-kuchnia', music_assistant_player_id='missing')) is auto


def test_no_match_when_disconnected(store):
    c = client(store, {'player_id': 'ma_bamkuchnia'})
    c.connected = False
    assert c.match(zone('bam-kuchnia')) is None


def test_normalize_url():
    assert normalize_url('') == 'http://127.0.0.1:8095'
    assert normalize_url(None) == 'http://127.0.0.1:8095'
    assert normalize_url('homeassistant.local:8095') == 'http://homeassistant.local:8095'
    assert normalize_url(' https://ma.example/ ') == 'https://ma.example'
