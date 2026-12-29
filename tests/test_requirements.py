"""Every user gets the packages that were tested: exact versions with hashes, made from requirements.in."""

import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

FOLDER = Path(__file__).resolve().parents[1] / 'bt_audio/rootfs/opt/bluetooth-audio-agent'


def test_the_list_is_exact_and_follows_requirements_in():
    text = (FOLDER / 'requirements.txt').read_text('utf-8').replace('\\\n', ' ')
    exact = {}
    for line in text.splitlines():
        if line and not line.lstrip().startswith('#'):
            package = re.fullmatch(r'(\S+)==(\S+)(?: *;[^#]*?)?((?: +--hash=sha256:[0-9a-f]{64})+) *', line)
            assert package, line[:80]
            exact[canonicalize_name(package[1].split('[')[0])] = package[2]
    wanted = [Requirement(x) for x in (FOLDER / 'requirements.in').read_text('utf-8').splitlines() if x[0] != '#']
    assert len(wanted) > 5 and len(exact) > len(wanted)
    for need in wanted:
        assert need.specifier.contains(exact[canonicalize_name(need.name)]), need
