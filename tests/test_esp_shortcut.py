"""Music that the ESP32 sends from the phone to the speaker by itself (esp_shortcut.py)."""

import struct

import pytest

from bluetooth_audio_agent.esp_bridge import SoundQuality, follow, watchers
from bluetooth_audio_agent.esp_shortcut import AGAIN, REFUSED, SILENT, Shortcut, order

PHONE, SPEAKER, OTHER = 'AA:AA:AA:AA:AA:01', 'BB:BB:BB:BB:BB:02', 'CC:CC:CC:CC:CC:03'
STEP = 0.02


def music(handle, number, channel=0x41, form=0xBD, bitpool=35, frames=5, first=2):
    frame = bytes([0x9C, form, bitpool]) + bytes(77)
    rtp = struct.pack('>BBHII', 0x80, 96, number, number * 640, 7) + bytes([frames]) + frame * frames
    payload = struct.pack('<HH', len(rtp), channel) + rtp
    return struct.pack('<BHH', 2, handle | first << 12, len(payload)) + payload


def told(on=1, packets=50, missing=0, ms=0, no_room=0):
    return b'\x04\xff\x0dBTRL' + struct.pack('<BHHHH', on, packets, missing, ms, no_room)


class Rig:
    def __init__(self):
        self.now, self.number = 100.0, 0
        self.answers, self.said = [], []
        self.cut = Shortcut(
            {1: PHONE, 2: SPEAKER, 3: OTHER}, self.answers.append, lambda **m: self.said.append(m), lambda: self.now
        )
        self.streams = {name: SoundQuality().stream(watchers(name, self.cut)) for name in ('from', 'to')}
        self.board = self.tells = False

    def send(self, name, packet):
        return self.streams[name](packet)

    def play(self, count, **speaker):
        """Both sides play; the music of the phone comes here only while the board does not take it."""
        out = b''
        for _ in range(count):
            self.now += STEP
            self.number += 1
            if not self.cut.active:
                self.send('from', music(1, self.number))
            elif self.tells and self.now - self.cut.told_at > 1:
                assert self.send('from', told()) == b''
            out = self.send('to', music(2, self.number + 500, **speaker))
        return out


@pytest.fixture
def rig():
    r = Rig()
    r.tells = True
    return r


def started(rig):
    rig.cut.want(PHONE, SPEAKER)
    rig.play(30)
    assert rig.cut.active
    return rig


def test_nothing_changes_until_it_is_wanted(rig):
    packet = rig.play(40)
    assert packet == music(2, rig.number + 500) and not rig.answers and not rig.said


def test_the_order_and_what_happens_to_the_music_from_here(rig):
    rig.cut.want(PHONE, SPEAKER)
    rig.play(19)
    assert not rig.cut.active
    out = rig.play(1)
    n, size = rig.number + 500, 12 + 1 + 5 * 80
    assert out == order(True, 0xBD, size, (1, 0x41), (2, 0x41), (n + 1, (n + 1) * 640, 7, 96))
    assert len(out) == 4 + 27 and out[:8] == b'\x01\xfd\xff\x1bBTRL'
    assert rig.answers == [b'\x04\x13\x05\x01\x02\x00\x01\x00']  # the kernel thinks that the adapter has sent it
    assert rig.play(100) == b'' and len(rig.answers) == 101
    assert rig.said == [{'on': True, 'reason': None}]
    # The rest of a long packet goes too; commands and the talk about the stream do not.
    rest = music(2, 1, first=1)
    assert rig.send('to', rest) == b'' and len(rig.answers) == 102
    talk = b'\x02\x02\x20\x06\x00\x02\x00\x42\x00\x10\x07'
    assert rig.send('to', talk) == talk
    assert rig.send('to', rest) == rest  # belongs to that one
    assert rig.send('to', music(3, 5)) == music(3, 5)
    assert rig.send('to', b'\x01\x03\x0c\x00') == b'\x01\x03\x0c\x00'


def test_it_ends_before_the_next_packet_when_it_is_not_wanted_any_more(rig):
    started(rig).cut.want(None, None)
    talk = b'\x02\x02\x20\x06\x00\x02\x00\x42\x00\x10\x07'
    assert rig.send('to', talk) == order(False) + talk
    assert rig.play(1) == music(2, rig.number + 500)
    assert rig.said[-1] == {'on': False, 'reason': None}


def test_another_speaker_is_another_shortcut(rig):
    started(rig).cut.want(PHONE, OTHER)
    assert rig.play(1) == order(False) + music(2, rig.number + 500)
    rig.play(400)
    assert not rig.cut.active  # the other speaker does not play


def test_a_board_that_says_nothing_is_not_trusted(rig):
    started(rig).tells = False
    before = len(rig.answers)
    rig.play(round(SILENT / STEP) + 2)
    assert not rig.cut.active and rig.said[-1] == {'on': False, 'reason': 'silent'}
    assert len(rig.answers) < before + SILENT / STEP + 2
    rig.play(round((REFUSED - 2) / STEP))
    assert not rig.cut.active
    rig.play(round(4 / STEP))
    assert rig.said[-1]['on']


def test_the_board_gives_up_or_a_device_leaves(rig):
    started(rig)
    rig.send('from', told(on=0))  # about an earlier order
    assert rig.cut.active
    rig.send('from', told())
    assert rig.send('from', told(on=0)) == b''
    assert rig.said[-1] == {'on': False, 'reason': 'refused'}
    assert rig.play(1) == music(2, rig.number + 500)

    rig = started(Rig())
    gone = b'\x04\x05\x04\x00\x02\x00\x13'
    assert rig.send('from', gone) == gone
    assert not rig.cut.active and not rig.cut.speakers and rig.said[-1]['reason'] == 'gone'


def test_old_music_that_wifi_held_up_does_not_end_it(rig):
    started(rig).tells = False
    for i in range(200):  # 4 s
        rig.now += STEP
        assert rig.send('from', music(1, i)) == music(1, i)
        assert rig.send('to', music(2, i)) == b''
    rig.send('from', told())
    assert rig.play(10) == b'' and rig.cut.active


def test_a_new_stream_of_the_phone_or_the_speaker_ends_it(rig):
    started(rig).play(100)
    packet = music(1, 9, channel=0x45)
    assert rig.send('from', packet) == packet
    assert rig.play(1).startswith(order(False)) and rig.said[-1]['reason'] == 'changed'
    rig.play(round(AGAIN / STEP) + 60)
    assert rig.cut.active  # and is tried again
    out = rig.play(1, channel=0x47)
    assert out == order(False) + music(2, rig.number + 500, channel=0x47)


@pytest.mark.parametrize('speaker, reason', [({'form': 0xFD}, 'format'), ({'bitpool': 30}, 'quality')])
def test_only_sound_that_the_speaker_expects(rig, speaker, reason):
    rig.cut.want(PHONE, SPEAKER)
    rig.play(100, **speaker)
    assert not rig.cut.active and rig.said == [{'on': False, 'reason': reason}]


def test_a_paused_phone_does_not_start_or_end_it(rig):
    started(rig)
    rig.send('from', told(packets=0))
    rig.tells = False  # no packets from Bluetooth, so nothing to tell with
    assert rig.play(500) == b''
    assert rig.cut.active and rig.cut.take() == {}
    rig.send('from', told(packets=2))
    assert rig.cut.take()['from']['seconds'] == 1.5


def test_breaks_that_the_board_tells(rig):
    started(rig)
    rig.now = rig.cut.told_at + 1
    rig.send('from', told(missing=3, ms=44, no_room=2))
    found = rig.cut.take()
    assert found['from'] == {
        'seconds': 1.0,
        'streams': 1,
        'late': 0,
        'breaks': [{'kind': 'missing', 'ms': 44, 'full': False}],
    }
    assert found['to']['breaks'] == [{'kind': 'skipped', 'ms': 40, 'full': True}]
    assert rig.cut.take() == {}


def test_lines_of_the_agent():
    cut, quality = Shortcut(), SoundQuality()
    follow([f'shortcut {PHONE} {SPEAKER}\n', '35\n'], quality, cut)
    assert cut.wanted == (PHONE, SPEAKER) and quality.bitpool == 35
    follow(['shortcut\n'], quality, cut)
    assert cut.wanted is None
