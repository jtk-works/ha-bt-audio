"""The version is written only in bt_audio/config.yaml; the changelog has an entry for it and the READMEs do not repeat it."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(r'(?<![\d.])\d+\.\d+\.\d+(?![\d.])')  # not IP addresses
DOCS_WITHOUT_VERSION = (
    *sorted(p.name for p in ROOT.glob('README*.md')),
    'bt_audio/README.md',
    'bt_audio/DOCS.md',
    'CONTRIBUTING.md',
)


def config_version() -> str:
    found = re.search(r'^version:\s*"([^"]+)"', (ROOT / 'bt_audio/config.yaml').read_text('utf-8'), re.M)
    assert found, 'config.yaml has no version field'
    return found.group(1)


def test_changelog_top_entry_matches_config():
    # HA shows the changelog only from the add-on folder.
    top = re.search(r'^## (\S+)', (ROOT / 'bt_audio/CHANGELOG.md').read_text('utf-8'), re.M)
    assert top and top.group(1) == config_version()


def test_readmes_do_not_repeat_version():
    for name in DOCS_WITHOUT_VERSION:
        text = (ROOT / name).read_text('utf-8')
        assert not VERSION_RE.search(text), f'{name} contains a version number; the version lives only in config.yaml'


def test_package_version_is_not_hardcoded():
    init = (ROOT / 'bt_audio/rootfs/opt/bluetooth-audio-agent/bluetooth_audio_agent/__init__.py').read_text('utf-8')
    assert not VERSION_RE.search(init)
