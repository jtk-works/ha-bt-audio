"""Player name in Music Assistant (naming.py, Client.SetName) and the latency offset (Client.SetLatency)."""

from test_v33 import MAC, FakeSnapserver, wait_until

from bluetooth_audio_agent.models import Zone, ZoneCreate
from bluetooth_audio_agent.naming import player_name
from bluetooth_audio_agent.snapcast_control import SnapcastControl


def zone(name='', ma_name=None, created_at='2026-01-01T00:00:00', **kw):
    return Zone(name=name, ma_name=ma_name, adapter_id='hci0', device_mac=MAC, created_at=created_at, **kw)


def test_named_zone_gets_bt_suffix():
    z = zone('Kuchnia')
    assert player_name(z, [z]) == 'Kuchnia BT'


def test_manual_name_wins():
    z = zone('Kuchnia', ma_name='  Radio w kuchni ')
    assert player_name(z, [z]) == 'Radio w kuchni'


def test_unnamed_zones_are_numbered_by_creation_order():
    first = zone(created_at='2026-01-01T00:00:00')
    named = zone('Salon', created_at='2026-01-01T00:00:01')
    second = zone(created_at='2026-01-02T00:00:00')
    zones = [second, named, first]
    assert player_name(first, zones) == 'BT Audio'
    assert player_name(second, zones) == 'BT Audio 2'
    assert player_name(named, zones) == 'Salon BT'


def test_zone_create_blank_names_are_auto():
    p = ZoneCreate(name='  ', ma_name='   ', adapter_id='hci0', device_mac=MAC.lower())
    assert p.name == '' and p.ma_name is None and p.device_mac == MAC


async def test_sync_names_sets_only_changed_known_clients(store):
    snap = FakeSnapserver()
    await snap.start()

    async def on_vol(cid, pct, muted):
        pass

    control = SnapcastControl(store, lambda: ('127.0.0.1', snap.port), on_vol)
    control.start()
    assert await wait_until(lambda: control.connected and 'bam-salon' in control.names)
    assert control.names['bam-salon'] == ''  # snapclient without a name: MA would show the hostname

    changed = await control.sync_names({'bam-salon': 'Salon BT', 'bam-nieznany': 'X'})
    assert changed == ['bam-salon']
    set_name = [r for r in snap.requests if r['method'] == 'Client.SetName']
    assert set_name == [
        {
            'id': set_name[0]['id'],
            'jsonrpc': '2.0',
            'method': 'Client.SetName',
            'params': {'id': 'bam-salon', 'name': 'Salon BT'},
        }
    ]

    assert await control.sync_names({'bam-salon': 'Salon BT'}) == []  # idempotent, no second SetName


async def test_sync_latencies_sets_only_changed_known_clients(store):
    snap = FakeSnapserver()
    await snap.start()

    async def on_vol(cid, pct, muted):
        pass

    control = SnapcastControl(store, lambda: ('127.0.0.1', snap.port), on_vol)
    control.start()
    assert await wait_until(lambda: control.connected and 'bam-salon' in control.latencies)
    assert control.latencies['bam-salon'] == 0  # no config.latency from the server = 0

    assert await control.sync_latencies({'bam-salon': 0}) == []  # equal: nothing sent
    assert await control.sync_latencies({'bam-salon': 120, 'bam-nieznany': 50}) == ['bam-salon']
    sent = [r['params'] for r in snap.requests if r['method'] == 'Client.SetLatency']
    assert sent == [{'id': 'bam-salon', 'latency': 120}]
    assert await control.sync_latencies({'bam-salon': 120}) == []  # idempotent


def test_latency_offset_is_optional_and_bounded():
    p = ZoneCreate(adapter_id='hci0', device_mac=MAC)
    assert p.latency_ms is None  # None = the value in Snapserver (e.g. set in Snapweb) is left alone
    for bad in (-1, 1001):
        try:
            ZoneCreate(adapter_id='hci0', device_mac=MAC, latency_ms=bad)
        except ValueError:
            continue
        raise AssertionError(f'latency_ms={bad} accepted')


def test_suffix_is_configurable():
    z = zone('Kuchnia')
    assert player_name(z, [z], 'Bluetooth') == 'Kuchnia Bluetooth'
    assert player_name(z, [z], '') == 'Kuchnia'
