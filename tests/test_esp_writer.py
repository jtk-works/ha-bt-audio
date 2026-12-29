"""esp_writer.py against the real esptool, so that a new version of it fails here and not at the user's board."""

import inspect
import json
import subprocess
import sys
import zlib
from types import SimpleNamespace

import esptool
import pytest
from esptool import cmds
from esptool.loader import ESPLoader
from esptool.targets import CHIP_DEFS

from bluetooth_audio_agent import esp_writer
from bluetooth_audio_agent.esp_flash import NAMES


def test_esptool_has_what_we_call():
    esp = object()
    for function, args, kwargs in (
        (cmds.detect_chip, ['/dev/ttyUSB0'], {}),
        (cmds.run_stub, [esp], {}),
        (cmds.attach_flash, [esp], {}),
        (cmds.detect_flash_size, [esp], {}),
        (cmds.read_flash, [esp, 0x1F000, 68], {'no_progress': True}),
        (cmds.reset_chip, [esp, 'hard-reset'], {}),
        (cmds.write_flash, [esp, [(0, b'')]], {'compress': True}),
        (ESPLoader.change_baud, [esp, 460800], {}),
        (ESPLoader.erase_flash, [esp], {}),
        (CHIP_DEFS['esp32s3'].get_flash_cap, [esp], {}),
        (CHIP_DEFS['esp32s3'].get_psram_cap, [esp], {}),
    ):
        inspect.signature(function).bind(*args, **kwargs)  # raises TypeError
    assert issubclass(esptool.FatalError, Exception) and hasattr(ESPLoader, '__enter__')
    assert {chip: CHIP_DEFS[chip].CHIP_NAME for chip in NAMES} == NAMES


def test_esptool_still_sends_the_blocks_that_we_count():
    assert 'esp.flash_defl_block(' in inspect.getsource(cmds.write_flash)
    inspect.signature(ESPLoader.flash_defl_block).bind(object(), b'', 0, timeout=3)


def test_the_percentage(monkeypatch):
    told, sent = [], []
    monkeypatch.setattr(esp_writer, 'tell', lambda **message: told.append(message['percent']))
    esp = SimpleNamespace(flash_defl_block=lambda data, seq, timeout: sent.append((seq, timeout)))
    parts = [(0, bytes(range(256)) * 40), (0x10000, b'program' * 900)]
    esp_writer.count(esp, parts)
    for _, data in parts:
        packed = zlib.compress(data, 9)
        for seq, at in enumerate(range(0, len(packed), 16)):
            esp.flash_defl_block(packed[at : at + 16], seq, timeout=3)
    assert told == sorted(set(told)) and told[-1] == 100 and len(told) > 5
    assert sent[0] == (0, 3)


@pytest.mark.parametrize('order', [{'look': [0x1F000, 68], 'chips': ['ESP32']}, {'chip': 'ESP32', 'parts': []}])
def test_a_port_that_does_not_open(order):
    order = {'port': 'COM250' if sys.platform == 'win32' else '/dev/no-such-port', **order}
    process = subprocess.run(
        [sys.executable, '-m', 'bluetooth_audio_agent.esp_writer'],
        input=json.dumps(order) + '\n',
        capture_output=True,
        text=True,
        timeout=60,
        cwd=esp_writer.__file__.rsplit('bluetooth_audio_agent', 1)[0],
    )
    (line,) = process.stdout.splitlines()  # nothing of esptool between our lines
    assert json.loads(line)['error'] == ('silent' if 'look' in order else 'port'), process.stderr
