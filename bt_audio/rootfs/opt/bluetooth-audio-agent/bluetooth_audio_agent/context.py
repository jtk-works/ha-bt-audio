"""The shared objects of the add-on (state, BlueZ, audio, Music Assistant, Snapserver) and how they are connected.

Every other module imports them from here; this one imports none of the modules that use it.
"""

from __future__ import annotations

import os

from fastapi import HTTPException

from .audio_zones import ZoneAudioManager
from .bluez import BluezManager
from .chime import Chime
from .esp_adapters import EspAdapters
from .esp_flash import EspFlash
from .keep_awake import KeepAwake
from .music_assistant import MusicAssistantClient
from .phones import PhoneBridge
from .playback_resume import PlaybackResume
from .snapcast_control import SnapcastControl
from .state import StateStore
from .supervisor import ZoneSupervisor
from .usb_watch import UsbWatch
from .volume_sync import VolumeSync


def api_error(status, code, message, **params):
    """HTTP error for the panel: `code` is the i18n key errors.<code>; `message` is English for other API clients."""
    return HTTPException(status, {'code': code, 'message': message, 'params': params})


class Broadcast:
    """Sends the status to every open panel. main.py sets `status`: status() needs modules that import this one."""

    def __init__(self):
        self.clients = []  # open WebSockets
        self.listeners = []  # called before every send
        self.status = None

    async def __call__(self):
        for changed in self.listeners:
            changed()
        data = self.status()
        for ws in list(self.clients):
            try:
                await ws.send_json({'type': 'status', 'data': data})
            except Exception:
                if ws in self.clients:
                    self.clients.remove(ws)


def snapcast_control_address():
    return audio.normalize_snapserver(None, None)[0], int(store.settings.snapserver_control_port)


async def _snapcast_volume(client_id, percent, muted):
    await volume_sync.on_snapcast_volume(client_id, percent, muted)


store = StateStore(os.getenv('BT_AUDIO_STATE', '/data/state.json'), os.getenv('BT_AUDIO_LOG', '/data/events.jsonl'))
audio = ZoneAudioManager(store)
ma = MusicAssistantClient(store)
snapcast = SnapcastControl(store, snapcast_control_address, _snapcast_volume)
volume_sync = VolumeSync(store, audio, snapcast)
resume = PlaybackResume(store, ma)
keep_awake = KeepAwake(store, audio)
chime = Chime(audio)
broadcast = Broadcast()
bluez = BluezManager(store, broadcast)
supervisors = ZoneSupervisor(store, bluez, audio, broadcast, volume_sync)
bluez.on_connection.append(supervisors.on_connection)
audio.on_exit = supervisors.on_snapclient_exit
supervisors.before_restart = resume.snapclient_restarts
volume_sync.on_outdated = supervisors.wake
bluez.on_transport_volume.append(volume_sync.on_transport_volume)
phones = PhoneBridge(store, bluez, audio, ma, volume_sync, broadcast)
bluez.is_phone = phones.is_phone
bluez.on_media.append(phones.trigger)
bluez.on_transport_volume.append(phones.on_transport_volume)
bluez.on_remote_control = phones.on_remote_control
volume_sync.on_zone_volume = phones.on_zone_volume
esp = EspAdapters(store, broadcast)
esp.on_volume = phones.on_volume_message
phones.on_shortcut = esp.set_shortcuts
esp_flash = EspFlash(store, esp.catalog, esp)
usb_watch = UsbWatch(store)
connected_at = {}  # (adapter, MAC) -> time.monotonic() of the last connection
