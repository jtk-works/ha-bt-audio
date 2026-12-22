"""What a Bluetooth adapter is, from sysfs: BlueZ knows only `hci0` and the host's name.

A USB dongle has its own name ("TP-Link UB500 Adapter"); an adapter that is not on USB (UART, SDIO) is built in.
"""

from __future__ import annotations

from pathlib import Path

SYSFS = Path('/sys/class/bluetooth')


def _read(path: Path) -> str:
    try:
        return ' '.join(path.read_text('utf-8', errors='ignore').split())
    except OSError:  # USB devices without this string have no such file
        return ''


def describe(device: Path) -> tuple[str | None, bool]:
    """(name or None, built in) for an adapter's sysfs device directory."""
    for path in (device, *device.parents[:3]):
        if (path / 'idVendor').exists():  # the USB device; above it are only hubs
            maker, product = _read(path / 'manufacturer'), _read(path / 'product')
            if product and maker and not product.lower().startswith(maker.lower()):
                product = f'{maker} {product}'
            return product[:40].strip() or None, False
    return None, True


def adapter_info(adapter_id: str) -> tuple[str | None, bool]:
    device = SYSFS / adapter_id / 'device'
    return describe(device.resolve()) if device.exists() else (None, False)
