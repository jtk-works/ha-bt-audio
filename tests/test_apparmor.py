"""AppArmor profile (bt_audio/apparmor.txt): its shape, since a broken profile stops the add-on from installing."""

import re
from pathlib import Path

ADDON = Path(__file__).resolve().parents[1] / 'bt_audio'
PROFILE = (ADDON / 'apparmor.txt').read_text('utf-8')


def rules():
    for line in PROFILE.splitlines():
        line = line.split('#', 1)[0].strip() if not line.strip().startswith('#include') else ''
        if line:
            yield line


def test_one_top_level_profile_named_after_the_slug():
    # The Supervisor replaces the name on the single top-level `profile` line with the add-on id.
    assert re.findall(r'^profile (\S+) ', PROFILE, re.M) == ['bt_audio']
    assert 'slug: bt_audio' in (ADDON / 'config.yaml').read_text('utf-8')


def test_braces_balance_and_every_rule_ends_with_a_comma():
    assert PROFILE.count('{') == PROFILE.count('}') == 2  # the profile and tty{USB,ACM}
    for line in rules():
        assert line.endswith((',', '{', '}')), line


def test_config_does_not_disable_apparmor():
    assert not re.search(r'^apparmor:\s*false', (ADDON / 'config.yaml').read_text('utf-8'), re.M)


def test_profile_covers_what_the_add_on_uses():
    for needed in (
        'dbus send bus=system,',
        'dbus receive bus=system,',
        '/run/dbus/system_bus_socket rw,',
        'network bluetooth,',
        '/run/audio/** rw,',
        '/data/** rwk,',
        '/usr/bin/** ix,',
        'capability net_admin,',  # esp_bridge.py
        '/dev/ptmx rw,',
        '/dev/pts/** rw,',
        '/dev/tty{USB,ACM}* rwk,',  # esp_flash.py
    ):
        assert needed in PROFILE, needed


def test_the_add_on_may_attach_and_write_an_esp32():
    assert re.search(r'^uart: true$', (ADDON / 'config.yaml').read_text('utf-8'), re.M)
    assert re.search(r'^privileged: \[NET_ADMIN\]$', (ADDON / 'config.yaml').read_text('utf-8'), re.M)
