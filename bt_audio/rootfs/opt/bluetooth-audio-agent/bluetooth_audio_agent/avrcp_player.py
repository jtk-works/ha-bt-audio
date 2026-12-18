"""AVRCP player (MPRIS) registered in BlueZ: Play/Pause/Next/Previous buttons on the speaker -> Music Assistant.

BlueZ forwards AVRCP commands from the speaker only to a player registered with
`org.bluez.Media1.RegisterPlayer` on that adapter. Without it a Play press goes nowhere.
Every zone has its own adapter, so one player per adapter identifies the zone.

The speaker picks Play or Pause from the PlaybackStatus we report. Not every speaker tracks that state,
so every Play/Pause/PlayPause is treated as a toggle (playing -> pause, not playing -> play).
Exception: Play within CONNECT_GRACE s of connecting only starts playback and never pauses
(some speakers send Play automatically after connecting).
"""

import asyncio

from dbus_next.service import PropertyAccess, ServiceInterface, dbus_property, method

CONNECT_GRACE = 5.0


def decide(command: str, playing: bool, seconds_since_connect: float | None) -> str | None:
    """Speaker command -> Music Assistant action (play/pause/next/previous) or None."""
    if command in ('next', 'previous'):
        return command
    if command == 'stop':
        return 'pause' if playing else None
    if command == 'play' and seconds_since_connect is not None and seconds_since_connect < CONNECT_GRACE:
        return None if playing else 'play'
    if command in ('play', 'pause', 'play_pause'):
        return 'pause' if playing else 'play'
    return None


class MprisPlayer(ServiceInterface):
    def __init__(self, adapter_id: str, on_command):
        super().__init__('org.mpris.MediaPlayer2.Player')
        self.adapter_id = adapter_id
        self.on_command = on_command  # async callback(adapter_id, command)
        self._status = 'Paused'

    def _command(self, command: str) -> None:
        asyncio.get_running_loop().create_task(self.on_command(self.adapter_id, command))

    @method()
    def Play(self):
        self._command('play')

    @method()
    def Pause(self):
        self._command('pause')

    @method()
    def PlayPause(self):
        self._command('play_pause')

    @method()
    def Stop(self):
        self._command('stop')

    @method()
    def Next(self):
        self._command('next')

    @method()
    def Previous(self):
        self._command('previous')

    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> 's':
        return self._status

    @dbus_property(access=PropertyAccess.READ)
    def LoopStatus(self) -> 's':
        return 'None'

    @dbus_property(access=PropertyAccess.READ)
    def Shuffle(self) -> 'b':
        return False

    @dbus_property(access=PropertyAccess.READ)
    def Position(self) -> 'x':
        return 0

    @dbus_property(access=PropertyAccess.READ)
    def Metadata(self) -> 'a{sv}':
        return {}

    @dbus_property(access=PropertyAccess.READ)
    def CanControl(self) -> 'b':
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanPlay(self) -> 'b':
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanPause(self) -> 'b':
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanGoNext(self) -> 'b':
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanGoPrevious(self) -> 'b':
        return True

    def set_playing(self, playing: bool) -> None:
        """Reports the playback state to the speaker (AVRCP PLAYBACK_STATUS_CHANGED)."""
        status = 'Playing' if playing else 'Paused'
        if status != self._status:
            self._status = status
            self.emit_properties_changed({'PlaybackStatus': status})

    def registration_properties(self) -> dict:
        from dbus_next import Variant

        return {
            'PlaybackStatus': Variant('s', self._status),
            'LoopStatus': Variant('s', 'None'),
            'Shuffle': Variant('b', False),
            'Position': Variant('x', 0),
            'Metadata': Variant('a{sv}', {}),
            'Identity': Variant('s', 'BT Audio'),
            'CanControl': Variant('b', True),
            'CanPlay': Variant('b', True),
            'CanPause': Variant('b', True),
            'CanGoNext': Variant('b', True),
            'CanGoPrevious': Variant('b', True),
            'CanSeek': Variant('b', False),
        }
