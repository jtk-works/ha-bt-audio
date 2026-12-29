"""Breaks in the music, found in its packets (stream_watch.py), and the cause the panel names."""

import random
import struct

import pytest

from bluetooth_audio_agent import usb_watch
from bluetooth_audio_agent.link_quality import weak_phone
from bluetooth_audio_agent.models import Device
from bluetooth_audio_agent.stream_watch import BreakJudge, StreamWatch, growth, judge, merge

STEP = 640 / 44100  # s of music in a packet: 5 SBC frames


def acl(payload, handle=0x81, channel=0x43, flags=2):
    l2cap = struct.pack('<HH', len(payload), channel) + payload
    return struct.pack('<BHH', 2, handle | flags << 12, len(l2cap)) + l2cap


def music(number, stamp, codec=b'\x05\x9c\xbd', **where):
    return acl(struct.pack('>BBHII', 0x80, 96, number & 0xFFFF, stamp & 0xFFFFFFFF, 1) + codec + bytes(600), **where)


def signal(code, handle=0x81):
    return acl(bytes([0x10, code, 4]), handle, 0x41)


class Player:
    """Sends music through a StreamWatch; the time is ours."""

    def __init__(self, name='from', watch=None, **where):
        self.watch, self.where = watch or StreamWatch(), where
        self.seen = self.watch.direction(name)
        self.now, self.number, self.stamp = 1000.0, 65000, 2**32 - 200_000  # both wrap around on the way
        self.random = random.Random(1)

    def send(self, packet, now=None):
        self.seen(packet, 0, len(packet), self.now if now is None else now)

    def play(self, seconds, arrival=lambda at: at, lost=(), codec=b'\x05\x9c\xbd', speed=1.0):
        """`arrival`: when a packet arrives that was made `at` seconds after the start."""
        start = self.now
        for i in range(round(seconds / STEP)):
            at = i * STEP * speed
            if i not in lost:
                self.send(music(self.number, self.stamp, codec, **self.where), start + arrival(at))
            self.number, self.stamp = self.number + 1, self.stamp + 640
        self.now = start + seconds * speed
        return self

    def breaks(self):
        return [(b['kind'], b['ms']) for d in self.watch.take().values() for b in d['breaks']]


def test_good_music_has_no_breaks():
    player = Player()
    for _ in range(40):  # a radio repeats packets, so they come in small bursts and up to 80 ms late

        def arrival(at):
            return max(at, (at // 0.06) * 0.06 + player.random.random() * 0.02 + 0.06 * (player.random.random() < 0.02))

        assert player.play(15, arrival).breaks() == []


@pytest.mark.parametrize('ppm', [-200, 200])
def test_clocks_that_differ_are_not_a_break(ppm):
    player = Player().play(1800, speed=1 + ppm / 1e6)
    found = player.watch.take()['from']
    assert found['breaks'] == [] and found['late'] == 0 and 1795 < found['seconds'] < 1801


@pytest.mark.parametrize('pause', [0.3, 0.8, 2.5, 20])
@pytest.mark.parametrize('kind', ['suspend', 'clock stops', 'clock runs', 'starts again', 'other song'])
def test_a_pause_or_another_song_is_not_a_break(pause, kind):
    player = Player().play(20)
    for _ in range(5):
        if kind == 'suspend':
            player.send(signal(9))
        player.now += pause
        if kind == 'suspend':
            player.send(signal(7))
        elif kind == 'clock runs':
            player.stamp += int(max(pause, 1.1) * 44100)
        elif kind == 'starts again':
            player.number, player.stamp = 0, 0
        elif kind == 'other song':
            player.stamp += 123_456_789
        player.play(20)
    assert player.breaks() == []


def test_music_that_was_held_up_is_a_break_when_all_of_it_comes_later():
    held = Player().play(30, lambda at: 10.7 if 10 <= at < 10.7 else at)
    [(kind, ms)] = held.breaks()
    assert kind == 'stalled' and 680 <= ms <= 700
    slow = Player().play(30, lambda at: max(at, 10.7 + (at - 10) / 5) if at >= 10 else at)  # caught up slowly
    [(kind, ms)] = slow.breaks()
    assert kind == 'stalled' and 600 <= ms <= 700


def test_lost_music():
    assert Player().play(30, lost=[1000]).breaks() == [('missing', 15)]
    assert Player().play(30, lost=range(1000, 1010)).breaks() == [('missing', 145)]
    assert Player().play(30, lost=[1000, 1003, 1010]).breaks() == [('missing', 15)]  # heard as one
    assert len(Player().play(30, lost=[1000, 1200, 1400]).breaks()) == 3
    player = Player().play(10)
    player.stamp += 6400  # thrown away before it got a number
    assert player.play(10).breaks() == [('skipped', 145)]


def test_other_codecs_and_senders_are_only_watched_for_lost_packets():
    aac = b'\x47\xfc\x00'
    assert Player().play(30, lambda at: 10.7 if 10 <= at < 10.7 else at, codec=aac).breaks() == []
    assert Player().play(30, lost=[1000], codec=aac).breaks() == [('missing', 0)]
    player = Player()
    for _ in range(2000):  # its time has another unit
        player.send(music(player.number, player.stamp))
        player.number, player.stamp, player.now = player.number + 1, player.stamp + 15, player.now + STEP
    assert player.breaks() == []


def test_what_is_not_music_is_left_alone():
    player = Player()
    for packet in (
        b'\x02\x81\x20\x00\x00',
        acl(b''),
        acl(b'\x80'),
        acl(b'\x80\x60' + bytes(30), flags=1),
        acl(b'\x80\x60' + bytes(30), channel=1),
        b'\x04\x13\x01\x02',
        b'\x04\x0e\x01\x00',
        b'\x04\x05\x04\x00\x81\x00\x13',
        b'\x01\x03\x0c\x00',
    ):
        player.send(packet)
    assert player.watch.take() == {}


def completed(handle, count):
    return struct.pack('<BBBBHH', 4, 0x13, 5, 1, handle, count)


def test_a_speaker_that_takes_the_music_slowly_is_told_from_a_busy_computer():
    watch = StreamWatch()
    back, player = watch.direction('from'), Player('to', watch, handle=0x05)
    buffers = b'\x04\x0e\x0b\x01\x05\x10\x00' + struct.pack('<HBHH', 1021, 64, 8, 0)
    back(buffers, 0, len(buffers))
    assert watch.buffers == 8

    def play(seconds, taken=True):
        for _ in range(round(seconds / STEP)):
            player.play(STEP)
            if taken:
                packet = completed(5, 1)
                back(packet, 0, len(packet))

    play(10)
    player.stamp += 6400
    play(5)
    assert [b['full'] for b in watch.take()['to']['breaks']] == [False]
    play(0.2, taken=False)
    player.stamp += 6400
    packet = completed(5, 20)
    back(packet, 0, len(packet))
    play(5)
    found = watch.take()
    assert [b['full'] for b in found['to']['breaks']] == [True]
    assert judge(found, 500) == ['bluetooth']


def test_music_that_wifi_held_up_is_not_blamed_on_the_computer():
    watch = StreamWatch()
    player = Player('to', watch, handle=0x05).play(10)
    watch.held(player.now)
    player.stamp += 6400
    player.play(5)
    first = watch.take()
    assert judge(first, 500, NEW, 200) == ['wifi']
    player.stamp += 6400
    player.play(5)
    assert judge(watch.take(), 500, NEW, 200) == ['computer']


def found(name='from', *breaks, streams=1, late=0):
    kinds = [{'kind': kind, 'ms': ms, 'full': False} for kind, ms in breaks]
    return {name: {'seconds': 15.0, 'streams': streams, 'late': late, 'breaks': kinds}}


NEW = {'dropped': 0, 'lost_events': 0, 'late': 0, 'slow': 0, 'wifi_stalls': 0, 'radio_lost': 0}
OLD = {'dropped': 0, 'lost_events': 0, 'late': 0, 'radio_lost': 0}  # firmware before 0.5.6


@pytest.mark.parametrize(
    'music, board, causes',
    [
        (found('from', ('missing', 20)), {**NEW, 'dropped': 3}, ['wifi']),
        (found('from', ('missing', 20)), {**NEW, 'radio_lost': 1}, ['wires']),
        (found('from', ('missing', 20)), NEW, ['bluetooth']),
        (found('from', ('missing', 20)), {}, ['wifi']),  # the board did not even answer
        (found('from', ('missing', 20)), None, ['bluetooth']),  # an adapter on USB
        (found('from', ('stalled', 600)), {**NEW, 'wifi_stalls': 1}, ['wifi']),
        (found('from', ('stalled', 600)), NEW, ['bluetooth']),
        (found('from', ('stalled', 600)), OLD, ['wifi']),
        (found('from', ('stalled', 300)), NEW, []),  # the buffer for phones covers it
        (found('from', ('missing', 20)), {**NEW, 'late': 2}, ['bluetooth']),  # `late` is about speakers
        (found('to'), {**NEW, 'late': 9}, ['wifi']),  # it counts packets
        (found('to', late=400), {**NEW, 'late': 2}, ['computer']),
        (found('from', ('skipped', 4), ('stalled', 450)), NEW, []),  # nobody hears that
        (found('to'), {**NEW, 'late': 2, 'slow': 1}, ['bluetooth']),
        (found('to', ('stalled', 400)), NEW, []),  # the board says that it was not heard
        (found('to', ('stalled', 400)), None, ['computer']),
        (found('to', ('skipped', 50)), {**NEW, 'late': 1}, ['computer']),  # the same break seen twice
        ({**found('from', ('missing', 20)), **found('to')}, {**NEW, 'dropped': 9}, ['busy']),
        (found('from', ('missing', 20), streams=2), None, ['busy']),
        ({}, {**NEW, 'late': 5}, []),
    ],
)
def test_cause(music, board, causes):
    assert judge(music, 500, board, 200) == causes


def test_a_phone_with_a_weak_signal_is_not_blamed_on_two_streams(store):
    music = {**found('from', ('missing', 20)), **found('to')}
    assert judge(music, 500, NEW, 200) == ['busy'] and judge(music, 500, NEW, 200, True) == ['bluetooth']
    assert judge(music, 500, {**NEW, 'dropped': 3}, 200, True) == ['busy']  # Wi-Fi lost it, not the phone
    phone = Device(
        mac='AA:BB:CC:00:00:01', name='Phone', adapter_id='hci2', paired=True, connected=True, link_percent=20
    )
    store.upsert(phone, True)
    assert not weak_phone(store, 'hci2')  # a speaker
    store.phones[store.key('hci2', phone.mac)] = phone
    assert weak_phone(store, 'hci2') and not weak_phone(store, 'hci1')
    phone.link_percent = 90
    assert not weak_phone(store, 'hci2')


def test_counters_of_a_board_after_its_restart():
    assert growth({'uptime': 50, 'late': 7}, {'uptime': 60, 'late': 9}) == {'late': 2}
    assert growth({'uptime': 50, 'late': 7}, {'uptime': 5, 'late': 1}) == {'late': 1}
    assert growth({}, {'uptime': 5}) == {}


def test_warning_needs_three_breaks_in_a_minute_and_goes_after_two_quiet_ones():
    judged = BreakJudge()
    assert judged.add(['wifi'], 0) is None and judged.add(['wifi'], 45) is None
    assert judged.add(['wifi'], 90) is None  # three, but not within a minute
    assert judged.add(['bluetooth'] * 4, 100) == 'bluetooth'
    assert judged.add([], 205) == 'bluetooth' and judged.add([], 221) is None


def test_parts_of_a_quarter_of_a_minute_are_added():
    total = {}
    for part in (found('from', ('missing', 20)), found('to', late=30), found('from', ('stalled', 200), late=200)):
        merge(total, part)
    assert total['from']['seconds'] == 30 and total['from']['late'] == 200 and len(total['from']['breaks']) == 2
    assert total['to']['late'] == 30


# ---------------------------------------------------------------------- adapters that are not an ESP32


class Socket:
    """What the kernel gives a raw HCI socket."""

    def __init__(self):
        self.packets, self.closed = [], False

    def recvmsg(self, *_):
        if not self.packets:
            raise BlockingIOError
        packet, incoming, at = self.packets.pop(0)
        seconds, part = divmod(at, 1)
        times = struct.pack('qq', int(seconds), int(part * 1e6))
        return packet, [(0, 1, struct.pack('i', incoming)), (0, 2, times)], 0, None

    def fileno(self):
        return -1 if self.closed else 5

    def close(self):
        self.closed = True


async def test_adapters_on_usb(store, monkeypatch):
    sock, readers = Socket(), {}
    monkeypatch.setattr(usb_watch.Listener, '_open', lambda self, number: sock)
    loop = usb_watch.asyncio.get_running_loop()
    monkeypatch.setattr(loop, 'add_reader', lambda fd, read: readers.update({fd: read}))
    monkeypatch.setattr(loop, 'remove_reader', lambda fd: readers.pop(fd, None))
    watch = usb_watch.UsbWatch(store)
    watch.active = True
    watch.tick({'hci1'})
    for i in range(3000):
        if i % 500 != 250:  # six packets are lost
            sock.packets.append((music(i, i * 640), 1, 5000 + i * STEP))
    while sock.packets:
        readers[5]()
    watch.tick({'hci1'})
    assert watch.warnings() == [{'adapter': 'hci1', 'cause': 'bluetooth'}]
    assert watch.diagnostics()['history']['hci1'][0]['causes'] == ['bluetooth'] * 6
    assert watch.diagnostics()['seconds']['hci1']['from'] > 30

    def unplugged(*_):
        raise OSError(19, 'No such device')

    sock.recvmsg = unplugged
    readers[5]()
    assert sock.closed and not readers
    monkeypatch.setattr(usb_watch.Listener, '_open', unplugged)
    watch.tick({'hci1'})
    assert watch.warnings() == [] and 'No such device' in watch.diagnostics()['errors']['hci1']
    watch.stop()


def test_kernel_structures():
    assert usb_watch.packet_filter() == struct.pack('<IIIHH', 0b10100, 1 << 5 | 1 << 19, 0, 0, 0)
    assert usb_watch.details([(1, 1, b'\0' * 4)]) == (None, None)
