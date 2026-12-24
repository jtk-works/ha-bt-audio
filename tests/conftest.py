"""Shared test setup: the add-on package path and a fresh StateStore in a temporary directory."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Before `main` is imported (it creates its state on import): mock mode and state in a temp directory, never /data.
_tmp = tempfile.mkdtemp(prefix='bt-audio-test-')
os.environ['BT_AUDIO_MOCK'] = 'true'
os.environ['BT_AUDIO_STATE'] = os.path.join(_tmp, 'state.json')
os.environ['BT_AUDIO_LOG'] = os.path.join(_tmp, 'events.jsonl')

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bt_audio/rootfs/opt/bluetooth-audio-agent'))

from bluetooth_audio_agent import main  # noqa: E402, F401  (connects the modules, e.g. the status to broadcast)
from bluetooth_audio_agent.state import StateStore  # noqa: E402


@pytest.fixture
def store(tmp_path):
    return StateStore(str(tmp_path / 'state.json'), str(tmp_path / 'events.jsonl'))
