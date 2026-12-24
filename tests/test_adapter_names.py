"""Adapter names: from the hardware (adapter_info.py) and given in ⚙ Settings."""

import pytest

from bluetooth_audio_agent import api_settings, context  # conftest.py sets mock mode and the state paths
from bluetooth_audio_agent.adapter_info import adapter_info, describe
from bluetooth_audio_agent.models import Settings, SettingsUpdate


def usb(tmp_path, **strings):
    """hub (a USB device too) / dongle / interface, like /sys/devices/…/usb1/1-2/1-2:1.0"""
    interface = tmp_path / 'usb1' / '1-2' / 'interface'
    interface.mkdir(parents=True)
    for folder, values in ((tmp_path / 'usb1', {'product': 'xHCI Host Controller'}), (interface.parent, strings)):
        (folder / 'idVendor').write_text('2357\n')
        for name, value in values.items():
            (folder / name).write_text(value + '\n')
    return interface


@pytest.mark.parametrize(
    'strings, name',
    [
        ({'manufacturer': 'TP-Link', 'product': 'UB500 Adapter'}, 'TP-Link UB500 Adapter'),
        ({'manufacturer': 'TP-Link ', 'product': 'TP-Link  UB500 Adapter'}, 'TP-Link UB500 Adapter'),
        ({'product': 'CSR8510 A10'}, 'CSR8510 A10'),
        ({'manufacturer': 'Intel'}, None),  # no product name, and never the hub's
    ],
)
def test_usb_adapter_is_named_by_its_product(tmp_path, strings, name):
    assert describe(usb(tmp_path, **strings)) == (name, False)


def test_adapter_that_is_not_on_usb_is_built_in(tmp_path):
    uart = tmp_path / 'soc' / 'serial' / 'serial0-0'
    uart.mkdir(parents=True)
    assert describe(uart) == (None, True)


def test_missing_sysfs_is_neither():
    assert adapter_info('hci99') == (None, False)


async def test_given_names_are_cleaned_and_exported():
    context.store.settings = Settings()
    names = {'00:11:22:33:44:aa': ' Okno ', '00:11:22:33:44:BB': '  '}
    try:
        out = await api_settings.put_settings(SettingsUpdate(adapter_names=names))
        assert out['adapter_names'] == {'00:11:22:33:44:AA': 'Okno'}
        await api_settings.put_settings(SettingsUpdate(scan_seconds=20))  # omitted = unchanged
        assert (await api_settings.export_config())['settings']['adapter_names'] == {'00:11:22:33:44:AA': 'Okno'}
        out = await api_settings.put_settings(SettingsUpdate(adapter_names={}))
        assert out['adapter_names'] == {}
    finally:
        context.store.settings = Settings()
