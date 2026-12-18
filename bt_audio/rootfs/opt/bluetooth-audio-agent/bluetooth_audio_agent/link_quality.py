"""Signal of a connected speaker: HCI "Read RSSI" on the ACL connection (what `hcitool rssi` does).

BlueZ reports RSSI over D-Bus only while scanning, so a connected speaker has none. The kernel lets an unprivileged
raw HCI socket send Read RSSI (HCI security filter), so the add-on needs no extra permissions.

For BR/EDR the Bluetooth spec defines the value as the distance from the "Golden Receive Power Range" in dB
(0 = inside the range, negative = too weak); some controllers return absolute dBm instead.
"""

from __future__ import annotations

import socket
import struct
import time

# Linux constants (defined here, not taken from `socket`, so the module imports on any OS for tests).
AF_BLUETOOTH = 31
BTPROTO_HCI = 1
SOL_HCI = 0
HCI_FILTER = 2
HCIGETCONNINFO = 0x800448D5  # _IOR('H', 213, int)
ACL_LINK = 1
HCI_COMMAND_PKT = 0x01
HCI_EVENT_PKT = 0x04
EVT_CMD_COMPLETE = 0x0E
EVT_CMD_STATUS = 0x0F
OPCODE_READ_RSSI = (0x05 << 10) | 0x0005  # OGF status parameters, OCF Read RSSI


ABSOLUTE_BELOW = -30  # a reading at or below this is absolute dBm; above it, the distance from the golden range


class LinkQualityError(RuntimeError):
    pass


def percent_from_dbm(rssi: int) -> int:
    """Absolute RSSI (scan results, some controllers): -100 dBm = 0 %, -55 dBm and stronger = 100 %."""
    return max(0, min(100, round((rssi + 100) * 100 / 45)))


def percent_from_link(rssi: int) -> int:
    """Read RSSI on a connection: 0 dB (inside the golden range) or more = 100 %, -25 dB = 0 %."""
    if rssi <= ABSOLUTE_BELOW:
        return percent_from_dbm(rssi)
    return max(0, min(100, 100 + 4 * rssi))


def label(percent: int) -> str:
    """The same thresholds for every source, so percent, dB and the word always agree."""
    if percent >= 80:
        return 'excellent'
    if percent >= 60:
        return 'good'
    if percent >= 40:
        return 'fair'
    if percent >= 20:
        return 'weak'
    return 'very_weak'


def bdaddr(mac: str) -> bytes:
    """bdaddr_t: the MAC bytes in reverse order."""
    return bytes(int(x, 16) for x in reversed(mac.split(':')))


def conn_info_request(mac: str) -> bytearray:
    """struct hci_conn_info_req (bdaddr, type, padding to 8) followed by room for one struct hci_conn_info (16)."""
    return bytearray(bdaddr(mac) + bytes([ACL_LINK, 0]) + bytes(16))


def conn_handle(buf: bytes) -> int:
    return struct.unpack_from('<H', buf, 8)[0]


def read_rssi_command(handle: int) -> bytes:
    return struct.pack('<BHBH', HCI_COMMAND_PKT, OPCODE_READ_RSSI, 2, handle)


def event_filter() -> bytes:
    """struct hci_ufilter: only event packets, only Command Complete / Status for Read RSSI."""
    events = (1 << EVT_CMD_COMPLETE) | (1 << EVT_CMD_STATUS)
    return struct.pack('<IIIHxx', 1 << HCI_EVENT_PKT, events, 0, OPCODE_READ_RSSI)


def parse_read_rssi(packet: bytes) -> tuple[int, int] | None:
    """(status, rssi) from a Command Complete for Read RSSI; None for any other packet. Status 0 = success."""
    if len(packet) < 3 or packet[0] != HCI_EVENT_PKT:
        return None
    event, length = packet[1], packet[2]
    params = packet[3 : 3 + length]
    if event == EVT_CMD_STATUS and len(params) >= 4 and struct.unpack_from('<H', params, 2)[0] == OPCODE_READ_RSSI:
        return params[0], 0  # the command was rejected (status != 0)
    if event != EVT_CMD_COMPLETE or len(params) < 7:
        return None
    if struct.unpack_from('<H', params, 1)[0] != OPCODE_READ_RSSI:
        return None
    status, _handle, rssi = struct.unpack_from('<BHb', params, 3)
    return status, rssi


def read_link_rssi(adapter_id: str, mac: str, timeout: float = 1.0) -> int:
    """Blocking (call through asyncio.to_thread). Raises OSError (no connection, no access) or LinkQualityError."""
    import fcntl  # Linux only; imported here so the parsing helpers can be tested anywhere

    dev_id = int(adapter_id.removeprefix('hci'))
    with socket.socket(AF_BLUETOOTH, socket.SOCK_RAW, BTPROTO_HCI) as sock:
        sock.bind((dev_id,))
        buf = conn_info_request(mac)
        fcntl.ioctl(sock.fileno(), HCIGETCONNINFO, buf, True)  # ENOENT: no ACL connection to this MAC
        sock.setsockopt(SOL_HCI, HCI_FILTER, event_filter())
        sock.send(read_rssi_command(conn_handle(buf)))
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            sock.settimeout(left)
            result = parse_read_rssi(sock.recv(260))
            if result is None:
                continue
            status, rssi = result
            if status:
                raise LinkQualityError(f'Read RSSI failed with HCI status 0x{status:02x}')
            return rssi
    raise LinkQualityError('no answer to Read RSSI within the timeout')
