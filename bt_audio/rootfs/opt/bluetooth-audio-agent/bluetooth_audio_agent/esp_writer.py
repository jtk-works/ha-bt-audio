"""Writes a program to an ESP32 on USB, or looks what it is: a process of its own, because esptool blocks and takes a lot of memory.

One line of JSON on stdin: port, chip ("ESP32" or "ESP32-S3"), baud, erase, parts [[address, file], …], tag [address, hex].
With look [address, size] it only reads: the answer has chip, flash, inside (the flash is in the chip), psram and tag (hex).
Lines of JSON on stdout: {"chip", "flash"}, {"step": "erasing" or "writing"}, {"percent": 0-100}, and at the end
{"done": true} or {"error": code, "text", "found"}; codes: port, silent, chip, flash_size, broken.
"""

from __future__ import annotations

import json
import sys
import zlib
from contextlib import redirect_stdout

SMALL = ('256KB', '512KB', '1MB', '2MB')  # 4 MB are needed


def tell(**message) -> None:
    print(json.dumps(message), file=sys.__stdout__, flush=True)


def count(esp, parts: list[tuple[int, bytes]]) -> None:
    """Tells the percentage. Its interface for loggers changes between versions of esptool, the blocks do not."""
    total = sum(len(zlib.compress(data, 9)) for _, data in parts)
    send, sent, shown = esp.flash_defl_block, 0, -1

    def block(data, *args, **kwargs):
        nonlocal sent, shown
        send(data, *args, **kwargs)
        sent += len(data)
        percent = min(100, sent * 100 // total)
        if percent != shown:
            shown = percent
            tell(percent=percent)

    esp.flash_defl_block = block


def look(order: dict) -> dict:
    """What the board is, without changing anything on it. It restarts afterwards."""
    from esptool import FatalError
    from esptool.cmds import attach_flash, detect_chip, detect_flash_size, read_flash, reset_chip, run_stub
    from serial import SerialException

    try:
        with detect_chip(order['port']) as esp:
            found = {'chip': esp.CHIP_NAME}
            if esp.CHIP_NAME in order['chips']:
                esp = run_stub(esp)
                attach_flash(esp)
                found['flash'] = detect_flash_size(esp)
                if esp.CHIP_NAME == 'ESP32-S3':
                    found['inside'] = bool(esp.get_flash_cap())
                    found['psram'] = {1: 8, 2: 2, 3: 16, 4: 4}.get(esp.get_psram_cap(), 0)
                found['tag'] = read_flash(esp, *order['look'], no_progress=True).hex()
            reset_chip(esp, 'hard-reset')
    except (FatalError, SerialException, OSError) as e:
        return {'error': 'silent', 'text': str(e)}
    return {'done': True, **found}


def write(order: dict) -> dict:
    from esptool import FatalError
    from esptool.cmds import attach_flash, detect_chip, detect_flash_size, reset_chip, run_stub, write_flash
    from serial import SerialException

    parts = []
    for at, file in order['parts']:
        with open(file, 'rb') as f:
            parts.append((at, f.read()))
    if order.get('tag'):
        parts.append((order['tag'][0], bytes.fromhex(order['tag'][1])))
    try:
        esp = detect_chip(order['port'])
    except (FatalError, SerialException, OSError) as e:
        busy = isinstance(e, (SerialException, OSError)) or 'open' in str(e)
        return {'error': 'port' if busy else 'silent', 'text': str(e)}
    writing = False
    try:
        with esp:
            if esp.CHIP_NAME != order['chip']:
                reset_chip(esp, 'hard-reset')
                return {'error': 'chip', 'found': esp.CHIP_NAME}
            esp = run_stub(esp)
            attach_flash(esp)
            flash = detect_flash_size(esp)
            tell(chip=esp.CHIP_NAME, flash=flash)
            if flash in SMALL:
                reset_chip(esp, 'hard-reset')
                return {'error': 'flash_size', 'found': flash}
            if order['baud'] != 115200:
                esp.change_baud(order['baud'])
            writing = True
            tell(step='erasing' if order['erase'] else 'writing')
            if order['erase']:
                esp.erase_flash()
                tell(step='writing')
            count(esp, parts)
            write_flash(esp, parts, compress=True)
            reset_chip(esp, 'hard-reset')
    except (FatalError, SerialException, OSError) as e:
        return {'error': 'broken' if writing else 'silent', 'text': str(e)}
    return {'done': True}


if __name__ == '__main__':
    request = json.loads(sys.stdin.readline())
    with redirect_stdout(sys.stderr):
        result = look(request) if 'look' in request else write(request)
    tell(**result)
