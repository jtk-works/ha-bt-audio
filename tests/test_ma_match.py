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


def test_new_ma_id_found_through_device_info_identifiers(store):
    # Newer MA: a new Snapcast player gets an id like p109384292881b; the snapclient id is an identifier.
    pairs = {
        'player_id': 'p109384292881b',
        'name': 'Somebody renamed it',
        'device_info': {'model': 'Audio', 'identifiers': [['ip_address', '127.0.0.1'], ['uuid', 'bam-kuchnia']]},
    }
    as_dict = {**pairs, 'device_info': {'identifiers': {'uuid': 'bam-kuchnia', 'ip_address': '127.0.0.1'}}}
    for p in (pairs, as_dict):
        c = client(store, p)
        assert c.match(zone('bam-kuchnia')) is p
        assert c.match_kind(zone('bam-kuchnia')) == 'snapcast'


def test_new_ma_id_found_through_protocol_field(store):
    p = {'player_id': 'p1', 'name': 'X', 'output_protocols': [{'protocol_id': 'ma_bamkuchnia', 'provider': 'snapcast'}]}
    assert client(store, p).match(zone('bam-kuchnia')) is p


def test_identity_search_is_exact(store):
    other = {'player_id': 'p2', 'name': 'Y', 'device_info': {'identifiers': [['uuid', 'bam-kuchnia-2']]}}
    assert client(store, other).match(zone('bam-kuchnia')) is None


def test_grouped_partner_is_not_taken(store):
    # The partner lists our player in its group fields: that is not identity.
    partner = {
        'player_id': 'p3',
        'name': 'Salon BT',
        'group_members': ['p3', 'ma_bamkuchnia', 'bam-kuchnia'],
        'synced_to': 'ma_bamkuchnia',
    }
    assert client(store, partner).match(zone('bam-kuchnia')) is None


def test_found_by_unique_player_name(store):
    z = zone('bam-kuchnia')
    store.zones[z.id] = z
    p = {'player_id': 'p4', 'name': 'Kuchnia BT'}
    c = client(store, p, {'player_id': 'p5', 'name': 'Salon BT'})
    assert c.match(z) is p
    assert c.match_kind(z) == 'name'
    assert client(store, {'player_id': 'p6', 'name': 'MA name', 'display_name': 'Kuchnia BT'}).match(z) is not None


def test_two_players_with_the_same_name_are_not_guessed(store):
    z = zone('bam-kuchnia')
    store.zones[z.id] = z
    c = client(store, {'player_id': 'p7', 'name': 'Kuchnia BT'}, {'player_id': 'p8', 'name': 'Kuchnia BT'})
    assert c.match(z) is None
    assert c.match_kind(z) is None


def test_manual_id_wins_over_identity_and_name(store):
    z = zone('bam-kuchnia', music_assistant_player_id='manual')
    store.zones[z.id] = z
    by_identity = {'player_id': 'p9', 'name': 'Kuchnia BT', 'device_info': {'identifiers': [['uuid', 'bam-kuchnia']]}}
    manual = {'player_id': 'manual', 'name': 'Other'}
    assert client(store, by_identity, manual).match(z) is manual


def test_summary_keeps_identity_fields_only(store):
    p = {
        'player_id': 'p1',
        'name': 'Kuchnia BT',
        'device_info': {'model': 'Audio'},
        'output_protocols': ['ma_bamkuchnia'],
        'current_media': {'title': 'Song'},
        'group_members': [],
    }
    assert client(store, p).summary() == [
        {
            'player_id': 'p1',
            'name': 'Kuchnia BT',
            'device_info': {'model': 'Audio'},
            'output_protocols': ['ma_bamkuchnia'],
        }
    ]


def test_normalize_url():
    assert normalize_url('') == 'http://127.0.0.1:8095'
    assert normalize_url(None) == 'http://127.0.0.1:8095'
    assert normalize_url('homeassistant.local:8095') == 'http://homeassistant.local:8095'
    assert normalize_url(' https://ma.example/ ') == 'https://ma.example'
