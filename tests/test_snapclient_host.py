"""What snapclient tells Snapserver about its host: Music Assistant shows it as "Bluetooth Audio"."""

import os
import shutil
import subprocess

import pytest

from bluetooth_audio_agent.audio_zones import SNAPCLIENT_BIN, snapclient_env

SH = shutil.which('sh')


def test_snapclient_finds_our_arch_and_lsb_release_first():
    env = snapclient_env({'PATH': '/usr/bin', 'HOME': '/root'}, 'unix:/run/audio/native', 'bluez_sink.X.a2dp_sink')
    assert env['PATH'].split(os.pathsep) == [str(SNAPCLIENT_BIN), '/usr/bin']
    assert env['PULSE_SERVER'] == 'unix:/run/audio/native' and env['PULSE_SINK'] == 'bluez_sink.X.a2dp_sink'
    assert env['HOME'] == '/root'
    assert 'PULSE_SINK' not in snapclient_env({}, 'unix:x', None)


def test_scripts_are_lf_shell_scripts():
    for name in ('arch', 'lsb_release'):
        data = (SNAPCLIENT_BIN / name).read_bytes()
        assert data.startswith(b'#!/bin/sh\n') and b'\r' not in data


@pytest.mark.skipif(not SH, reason='no sh')
def test_scripts_print_bluetooth_audio():
    def run(name, *args):
        return subprocess.run([SH, str(SNAPCLIENT_BIN / name), *args], capture_output=True, text=True)

    assert run('arch').stdout.strip() == 'Bluetooth'
    # snapclient takes the text after ':' of `lsb_release -d`
    assert run('lsb_release', '-d').stdout.split(':', 1)[1].strip() == 'Audio'
