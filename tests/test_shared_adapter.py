"""Warning when one adapter is connected to more than one audio device (shared bandwidth = dropouts)."""

import pytest
from fastapi import HTTPException

from bluetooth_audio_agent import (
    adapters,
    api_devices,
    context,
    status,
)  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import AudioClassification, Device


@pytest.fixture
def store():
    s = context.store
    s.devices.clear()
    s.events.clear()
    adapters.shared_reported.clear()
    yield s
    s.devices.clear()
    adapters.shared_reported.clear()


def add(store, mac, adapter='hci1', connected=True, audio=True, name=None):
    d = Device(
        mac=mac,
        name=name or mac,
        adapter_id=adapter,
        paired=True,
        connected=connected,
        audio_classification=AudioClassification.CONFIRMED if audio else AudioClassification.NOT_AUDIO,
        audio_profiles=['A2DP Sink'] if audio else [],
    )
    store.upsert(d, True)
    return d


def shared_events(store, code='adapter.shared'):
    return [e for e in store.events if e.code == code]


def test_single_device_is_fine(store):
    add(store, 'AA:00:00:00:00:01')
    add(store, 'AA:00:00:00:00:02', connected=False)
    add(store, 'AA:00:00:00:00:03', adapter='hci0')
    assert adapters.shared_adapters() == {}


def test_non_audio_device_is_not_counted(store):
    add(store, 'AA:00:00:00:00:01')
    add(store, 'AA:00:00:00:00:02', audio=False)  # e.g. a keyboard
    assert adapters.shared_adapters() == {}


def test_two_audio_devices_reported_once_then_cleared(store):
    add(store, 'AA:00:00:00:00:01', name='JBL Go 3')
    phone = add(store, 'AA:00:00:00:00:02', name='Phone')
    assert list(adapters.shared_adapters()) == ['hci1']
    assert status.status()['shared_adapters'] == [
        {
            'adapter': 'hci1',
            'devices': [
                {'mac': 'AA:00:00:00:00:01', 'name': 'JBL Go 3'},
                {'mac': 'AA:00:00:00:00:02', 'name': 'Phone'},
            ],
        }
    ]

    for _ in range(3):  # monitor cycles
        adapters.report_shared_adapters()
    events = shared_events(store)
    assert len(events) == 1 and events[0].level == 'warning'
    assert events[0].data == {'adapter': 'hci1', 'count': 2, 'devices': 'JBL Go 3, Phone'}

    phone.connected = False
    adapters.report_shared_adapters()
    adapters.report_shared_adapters()
    assert len(shared_events(store, 'adapter.shared_cleared')) == 1
    assert status.status()['shared_adapters'] == []


# ---------------------------------------------------------------- single_device_per_adapter (on by default)


@pytest.fixture
def single(store):
    context.store.zones.clear()
    context.connected_at.clear()
    adapters.extra_reported.clear()
    context.store.settings.single_device_per_adapter = True
    yield store
    context.store.zones.clear()
    context.store.settings.single_device_per_adapter = True


def zone_on(adapter, mac):
    from bluetooth_audio_agent.models import Zone

    z = Zone(name='Kitchen', adapter_id=adapter, device_mac=mac, snapclient_id='bam-kitchen')
    context.store.zones[z.id] = z
    return z


async def test_zone_speaker_keeps_the_adapter(single):
    zone_on('hci1', 'AA:00:00:00:00:02')
    phone = add(single, 'AA:00:00:00:00:01', name='Phone')
    speaker = add(single, 'AA:00:00:00:00:02', name='JBL Go 3')
    context.connected_at[('hci1', phone.mac)] = 1.0  # the phone was first, the zone speaker still wins
    context.connected_at[('hci1', speaker.mac)] = 2.0
    await adapters.enforce_single_device()
    assert speaker.connected and not phone.connected
    events = shared_events(single, 'adapter.extra_disconnected')
    assert len(events) == 1 and events[0].data == {'adapter': 'hci1', 'device': 'Phone', 'kept': 'JBL Go 3'}


async def test_without_zone_the_first_connected_stays(single):
    first = add(single, 'AA:00:00:00:00:05', name='First')
    second = add(single, 'AA:00:00:00:00:01', name='Second')
    context.connected_at[('hci1', first.mac)] = 1.0
    context.connected_at[('hci1', second.mac)] = 2.0
    await adapters.enforce_single_device()
    assert first.connected and not second.connected


async def test_reconnecting_device_logged_once(single):
    zone_on('hci1', 'AA:00:00:00:00:02')
    add(single, 'AA:00:00:00:00:02', name='JBL Go 3')
    for _ in range(3):  # the extra speaker keeps connecting by itself
        add(single, 'AA:00:00:00:00:01', name='JBL GO')
        await adapters.enforce_single_device()
    assert len(shared_events(single, 'adapter.extra_disconnected')) == 1


async def test_connect_refused_but_zone_speaker_allowed(single):
    zone_on('hci1', 'AA:00:00:00:00:02')
    add(single, 'AA:00:00:00:00:01', name='Phone')
    add(single, 'AA:00:00:00:00:03', connected=False, name='JBL GO')
    with pytest.raises(HTTPException) as e:
        await api_devices.connect_device('AA:00:00:00:00:03', 'hci1')
    assert e.value.status_code == 409 and e.value.detail['code'] == 'adapter_in_use'
    assert e.value.detail['params'] == {'adapter': 'hci1', 'name': 'Phone'}
    assert adapters.adapter_blocked_for('hci1', 'AA:00:00:00:00:02') is None  # the zone speaker may always connect


async def test_pairing_on_busy_adapter_does_not_connect(single):
    await adapters.refresh_adapters()
    add(single, 'AA:00:00:00:00:01', adapter='hci0', name='JBL Go 3')
    new = add(single, 'AA:00:00:00:00:09', adapter='hci0', connected=False, name='JBL Flip')
    new.paired = False
    out = await api_devices.pair_device(new.mac, 'hci0')
    assert out == {'ok': True, 'connected': False} and not new.connected and new.paired
    assert shared_events(single, 'pairing.connect_skipped')


async def test_option_off_allows_two_devices(single):
    context.store.settings.single_device_per_adapter = False
    a = add(single, 'AA:00:00:00:00:01')
    b = add(single, 'AA:00:00:00:00:02')
    await adapters.enforce_single_device()
    assert a.connected and b.connected
    assert adapters.adapter_blocked_for('hci1', 'AA:00:00:00:00:03') is None
    adapters.report_shared_adapters()
    assert shared_events(single) and not shared_events(single, 'adapter.extra_disconnected')
