"""Signal of a connected speaker: HCI Read RSSI packets (synthetic bytes) and the monitor's handling of errors."""

import errno
import struct

import pytest

from bluetooth_audio_agent import link_quality as lq
from bluetooth_audio_agent import adapters, context  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.models import AudioClassification, Device

MAC = 'F8:5C:7D:BA:36:DE'


def test_conn_info_request_layout():
    buf = lq.conn_info_request(MAC)
    assert len(buf) == 8 + 16
    assert bytes(buf[:6]) == bytes([0xDE, 0x36, 0xBA, 0x7D, 0x5C, 0xF8])  # bdaddr_t is reversed
    assert buf[6] == lq.ACL_LINK
    buf[8:10] = struct.pack('<H', 0x0B2C)  # what the kernel writes into hci_conn_info.handle
    assert lq.conn_handle(buf) == 0x0B2C


def test_read_rssi_command():
    assert lq.read_rssi_command(0x000C) == bytes([0x01, 0x05, 0x14, 0x02, 0x0C, 0x00])


def test_event_filter_size_and_opcode():
    f = lq.event_filter()
    assert len(f) == 16  # struct hci_ufilter with padding
    assert struct.unpack_from('<H', f, 12)[0] == 0x1405


def complete(rssi, status=0, opcode=0x1405):
    params = bytes([1]) + struct.pack('<H', opcode) + struct.pack('<BHb', status, 0x000C, rssi)
    return bytes([0x04, 0x0E, len(params)]) + params


def test_parse_read_rssi():
    assert lq.parse_read_rssi(complete(-7)) == (0, -7)
    assert lq.parse_read_rssi(complete(0)) == (0, 0)
    assert lq.parse_read_rssi(complete(-7, status=0x02)) == (0x02, -7)
    assert lq.parse_read_rssi(complete(-7, opcode=0x0C14)) is None  # another command
    assert lq.parse_read_rssi(bytes([0x02, 0x00])) is None  # ACL data, not an event
    status_event = bytes([0x04, 0x0F, 4, 0x0C, 1]) + struct.pack('<H', 0x1405)
    assert lq.parse_read_rssi(status_event) == (0x0C, 0)


@pytest.fixture
def speaker():
    s = context.store
    s.devices.clear()
    s.events.clear()
    adapters.link_errors.clear()
    d = Device(
        mac=MAC,
        name='JBL Go 3',
        adapter_id='hci1',
        paired=True,
        connected=True,
        audio_classification=AudioClassification.CONFIRMED,
        audio_profiles=['A2DP Sink'],
    )
    s.upsert(d, True)
    yield d
    s.devices.clear()
    adapters.link_errors.clear()


async def test_mock_reading_and_disconnect_clears(speaker):
    await adapters.refresh_link_quality()
    assert speaker.link_rssi == -4 and speaker.link_updated_at
    speaker.connected = False
    await adapters.refresh_link_quality()
    assert speaker.link_rssi is None


async def test_error_reported_once_per_adapter(speaker, monkeypatch):
    monkeypatch.setattr(context.bluez, 'mock', False)

    def no_access(adapter_id, mac):
        raise PermissionError(errno.EPERM, 'Operation not permitted')

    monkeypatch.setattr(lq, 'read_link_rssi', no_access)
    speaker.link_rssi = -3
    for _ in range(3):
        await adapters.refresh_link_quality()
    events = [e for e in context.store.events if e.code == 'signal.unavailable']
    assert len(events) == 1 and events[0].data['adapter'] == 'hci1' and 'PermissionError' in events[0].data['error']
    assert speaker.link_rssi is None

    monkeypatch.setattr(lq, 'read_link_rssi', lambda adapter_id, mac: -9)
    await adapters.refresh_link_quality()
    assert speaker.link_rssi == -9 and 'hci1' not in adapters.link_errors


def test_percent_and_label_scales():
    assert lq.percent_from_link(0) == 100 and lq.percent_from_link(3) == 100  # inside / above the golden range
    assert lq.percent_from_link(-10) == 60 and lq.percent_from_link(-25) == 0 and lq.percent_from_link(-29) == 0
    assert lq.percent_from_link(-64) == lq.percent_from_dbm(-64) == 80  # controllers that report absolute dBm
    assert lq.percent_from_dbm(-100) == 0 and lq.percent_from_dbm(-40) == 100
    assert [lq.label(p) for p in (100, 80, 79, 60, 40, 20, 19, 0)] == [
        'excellent',
        'excellent',
        'good',
        'good',
        'fair',
        'weak',
        'very_weak',
        'very_weak',
    ]


async def test_reading_sets_percent_and_label(speaker, monkeypatch):
    monkeypatch.setattr(context.bluez, 'mock', False)
    monkeypatch.setattr(lq, 'read_link_rssi', lambda adapter_id, mac: -12)
    await adapters.refresh_link_quality()
    assert (speaker.link_rssi, speaker.link_percent, speaker.link_quality) == (-12, 52, 'fair')


def test_signal_unit_setting():
    from bluetooth_audio_agent.models import Settings, SettingsUpdate

    assert Settings().signal_unit == 'percent'
    assert SettingsUpdate(signal_unit='label').signal_unit == 'label'
    with pytest.raises(ValueError):
        SettingsUpdate(signal_unit='bars')
