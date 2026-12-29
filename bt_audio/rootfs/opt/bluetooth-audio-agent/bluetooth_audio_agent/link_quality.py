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
HCI_LM_MASTER = 1
HCI_COMMAND_PKT = 0x01
HCI_EVENT_PKT = 0x04
EVT_CMD_COMPLETE = 0x0E
EVT_CMD_STATUS = 0x0F
OPCODE_READ_RSSI = (0x05 << 10) | 0x0005  # OGF status parameters, OCF Read RSSI
OPCODE_READ_QUALITY = (0x05 << 10) | 0x0003  # 0-255, 255 = no errors; how it is counted is up to the controller
OPCODE_READ_CHANNELS = (0x05 << 10) | 0x0006  # the channel map: which of the 79 are not left out as disturbed
OPCODE_READ_POWER = (0x03 << 10) | 0x002D  # dBm our adapter sends with; the power of the other device cannot be read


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


def is_central(buf: bytes) -> bool:
    """hci_conn_info.link_mode: our adapter sets the pace of this connection. If not, the other device does."""
    return bool(struct.unpack_from('<I', buf, 20)[0] & HCI_LM_MASTER)


def command(handle: int, opcode: int = OPCODE_READ_RSSI) -> bytes:
    more = b'\0' if opcode == OPCODE_READ_POWER else b''  # 0 = the power now, not the highest one
    return struct.pack('<BHBH', HCI_COMMAND_PKT, opcode, 2 + len(more), handle) + more


def event_filter(opcode: int = OPCODE_READ_RSSI) -> bytes:
    """struct hci_ufilter: only event packets, only Command Complete / Status for this command."""
    events = (1 << EVT_CMD_COMPLETE) | (1 << EVT_CMD_STATUS)
    return struct.pack('<IIIHxx', 1 << HCI_EVENT_PKT, events, 0, opcode)


def parse_reply(packet: bytes, opcode: int = OPCODE_READ_RSSI) -> tuple[int, bytes] | None:
    """(status, what follows the handle) from a Command Complete; None for any other packet. Status 0 = success."""
    if len(packet) < 3 or packet[0] != HCI_EVENT_PKT:
        return None
    event, length = packet[1], packet[2]
    params = packet[3 : 3 + length]
    if event == EVT_CMD_STATUS and len(params) >= 4 and struct.unpack_from('<H', params, 2)[0] == opcode:
        return params[0], b''  # the command was rejected (status != 0)
    if event != EVT_CMD_COMPLETE or len(params) < 7:
        return None
    if struct.unpack_from('<H', params, 1)[0] != opcode:
        return None
    return params[3], params[6:]


def ask(sock: socket.socket, handle: int, opcode: int, timeout: float) -> bytes:
    sock.setsockopt(SOL_HCI, HCI_FILTER, event_filter(opcode))
    sock.send(command(handle, opcode))
    deadline = time.monotonic() + timeout
    while (left := deadline - time.monotonic()) > 0:
        sock.settimeout(left)
        reply = parse_reply(sock.recv(260), opcode)
        if reply is None:
            continue
        status, data = reply
        if status or not data:
            raise LinkQualityError(f'HCI command 0x{opcode:04x} failed with status 0x{status:02x}')
        return data
    raise LinkQualityError(f'no answer to HCI command 0x{opcode:04x} within the timeout')


def read_link(adapter_id: str, mac: str, timeout: float = 1.0) -> dict:
    """`rssi`, `central` (is_central()), and when the controller tells them `quality`, `channels` (of 79) and `power` (dBm).

    Blocking (call through asyncio.to_thread). Raises OSError (no connection, no access) or LinkQualityError."""
    import fcntl  # Linux only; imported here so the parsing helpers can be tested anywhere

    dev_id = int(adapter_id.removeprefix('hci'))
    with socket.socket(AF_BLUETOOTH, socket.SOCK_RAW, BTPROTO_HCI) as sock:
        sock.bind((dev_id,))
        buf = conn_info_request(mac)
        fcntl.ioctl(sock.fileno(), HCIGETCONNINFO, buf, True)  # ENOENT: no ACL connection to this MAC
        handle = conn_handle(buf)
        rssi = struct.unpack('b', ask(sock, handle, OPCODE_READ_RSSI, timeout)[:1])[0]
        found = {'rssi': rssi, 'central': is_central(buf)}
        try:
            found['quality'] = ask(sock, handle, OPCODE_READ_QUALITY, timeout)[0]
            found['channels'] = channels(ask(sock, handle, OPCODE_READ_CHANNELS, timeout))
            found['power'] = struct.unpack('b', ask(sock, handle, OPCODE_READ_POWER, timeout)[:1])[0]
        except (OSError, LinkQualityError):
            pass  # only the diagnostics miss them
        return found


def channels(reply: bytes) -> int:
    """Read AFH Channel Map: the mode (0 = off), then one bit for each channel."""
    return sum(b.bit_count() for b in reply[1:11]) if reply[0] else 79


def all_near(store, adapter_id: str | None) -> bool:
    """Every device on this adapter had a good signal at the last reading, so moving it closer would not help."""
    here = [d.link_percent for d in store.devices.values() if d.connected and d.adapter_id == adapter_id]
    return bool(here) and all(percent is not None and percent >= 60 for percent in here)


def weak_phone(store, adapter_id: str | None) -> bool:
    """A phone on this adapter had a weak signal at the last reading: that breaks its music, whatever else goes on."""
    return any(
        d.connected and d.adapter_id == adapter_id and d.link_percent is not None and d.link_percent < 60
        for d in (store.devices.get(key) for key in store.phones)
        if d
    )
