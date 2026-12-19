"""Recovering a stuck adapter: a stale discovery session, a pairing nobody answers, an adapter switched off."""

import asyncio

import pytest
from test_card_profile import run_zone
from test_v33 import MAC, FakeBluez, FakeZoneAudio, wait_until

from bluetooth_audio_agent.bluez import BluezManager, in_progress
from bluetooth_audio_agent.models import ZoneState


class DBusLikeError(Exception):
    """dbus_next DBusError: the error name in `.type`, the text in str()."""

    def __init__(self, type_, text):
        super().__init__(text)
        self.type = type_


IN_PROGRESS = ('org.bluez.Error.InProgress', 'Operation already in progress')


class FakeAdapter:
    def __init__(self, stale_session=True):
        self.discovering = stale_session
        self.calls = []

    async def call_set_discovery_filter(self, f):
        self.calls.append('filter')

    async def call_start_discovery(self):
        self.calls.append('start')
        if self.discovering:
            raise DBusLikeError(*IN_PROGRESS)
        self.discovering = True

    async def call_stop_discovery(self):
        self.calls.append('stop')
        if not self.discovering:
            raise DBusLikeError('org.bluez.Error.Failed', 'No discovery started')
        self.discovering = False


def manager(store, adapter=None, device=None):
    m = BluezManager(store)
    m.mock = False

    async def adapter_iface(adapter_id):
        return adapter

    async def device_iface(adapter_id, mac):
        return device, '/org/bluez/hci0/dev_X'

    m.adapter_iface = adapter_iface
    m.device_iface = device_iface
    return m


def test_in_progress_reads_the_dbus_error_name():
    assert in_progress(DBusLikeError(*IN_PROGRESS))
    assert in_progress(RuntimeError('Operation already in progress'))
    assert not in_progress(DBusLikeError('org.bluez.Error.NotReady', 'Resource Not Ready'))


async def test_scan_takes_over_a_stale_discovery_session(store):
    adapter = FakeAdapter(stale_session=True)
    m = manager(store, adapter=adapter)
    await m.start_scan('hci0')
    assert adapter.calls == ['filter', 'start', 'stop', 'start'] and adapter.discovering
    assert 'hci0' in m.discovery_owned
    await m.stop_scan('hci0')
    assert not adapter.discovering


async def test_scan_still_fails_when_the_adapter_is_busy_otherwise(store):
    class BusyAdapter(FakeAdapter):
        async def call_start_discovery(self):
            self.calls.append('start')
            raise DBusLikeError(*IN_PROGRESS)  # e.g. busy pairing: stopping our (absent) session does not help

    m = manager(store, adapter=BusyAdapter())
    with pytest.raises(DBusLikeError):
        await m.start_scan('hci0')
    assert 'hci0' not in m.discovery_owned


async def test_pairing_without_an_answer_is_cancelled(store, monkeypatch):
    class SilentDevice:
        cancelled = False

        async def call_pair(self):
            await asyncio.sleep(10)  # e.g. a TV waiting for a confirmation on its screen

        async def call_cancel_pairing(self):
            SilentDevice.cancelled = True

    monkeypatch.setattr(BluezManager, 'PAIR_TIMEOUT', 0.05)
    m = manager(store, device=SilentDevice())
    with pytest.raises(RuntimeError, match='No answer from the device'):
        await m.pair('hci0', MAC)
    assert SilentDevice.cancelled


class OffAdapterBluez(FakeBluez):
    """hci0 is switched off until power_on; then the speaker connects."""

    def __init__(self, store):
        super().__init__(store, available=True)
        self.powered = False
        self.power_calls = 0

    async def connect(self, adapter_id, mac):
        self.connect_calls += 1
        if not self.powered:
            raise RuntimeError('br-connection-adapter-not-powered')
        self.store.get(adapter_id, mac).connected = True

    async def power_on(self, adapter_id):
        self.power_calls += 1
        self.powered = True


async def test_supervisor_switches_on_the_zone_adapter(store, monkeypatch):
    audio = FakeZoneAudio()
    sup, zone = await run_zone(store, audio, monkeypatch)
    await sup.stop(zone.id)
    store.get('hci0', MAC).connected = False
    bluez = OffAdapterBluez(store)
    sup.bluez = bluez
    audio.store_device = store.get('hci0', MAC)
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state == ZoneState.READY, timeout=4)
    assert bluez.power_calls == 1
    assert [e.data for e in store.events if e.code == 'adapter.powered_on'] == [{'adapter': 'hci0'}]
    await sup.stop(zone.id)


async def test_adapter_that_stays_off_is_not_switched_on_in_a_loop(store, monkeypatch):
    audio = FakeZoneAudio()
    sup, zone = await run_zone(store, audio, monkeypatch)
    await sup.stop(zone.id)
    store.get('hci0', MAC).connected = False

    class StaysOff(OffAdapterBluez):
        async def power_on(self, adapter_id):
            self.power_calls += 1  # "succeeds", but the adapter does not come on

    bluez = StaysOff(store)
    sup.bluez = bluez
    audio.store_device = store.get('hci0', MAC)
    store.settings.reconnect_interval = 2
    monkeypatch.setattr('bluetooth_audio_agent.supervisor.random.random', lambda: -1.95)  # 0.05 s between tries
    sup.start(zone.id)
    assert await wait_until(lambda: bluez.connect_calls >= 5, timeout=4)
    assert bluez.power_calls == 1
    await sup.stop(zone.id)
