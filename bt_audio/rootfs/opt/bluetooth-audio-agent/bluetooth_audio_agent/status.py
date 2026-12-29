"""The status sent to the panel: /api/v1/status and every WebSocket message."""

from __future__ import annotations


from . import __version__
from .context import esp, ma, phones, snapcast, store, usb_watch
from .link_quality import all_near
from .music_assistant import is_grouped, ma_player_id, now_playing
from .naming import player_name
from .adapters import audio_lists, shared_adapters, update_counts
from .ha_entities import ha_mqtt


def status():
    update_counts()
    paired, new = audio_lists()
    return {
        'version': __version__,
        'settings': store.settings.public(),
        'adapters': [x.model_dump() for x in store.adapters.values()],
        'adapter_addresses': store.adapter_addresses,  # also of adapters that are away now
        'paired_audio_devices': [x.model_dump() for x in paired],
        'new_audio_devices': [x.model_dump() for x in new],
        'discovery': store.discovery.model_dump(),
        'shared_adapters': [
            {'adapter': a, 'devices': [{'mac': d.mac, 'name': d.alias or d.name} for d in ds]}
            for a, ds in shared_adapters().items()
        ],
        'sound_breaks': [  # adapters with breaks in the sound, and why
            {**w, 'cause': 'radio'} if w['cause'] == 'bluetooth' and all_near(store, w['adapter']) else w
            for w in esp.warnings() + usb_watch.warnings()
        ],
        'esp_adapters': esp.public(),
        'esp_expected': esp.expected(),
        'phones': phones.public(),
        'phone_pairing': phones.pairing_status(),
        'zones': [
            {
                **x.model_dump(),
                'player_name': player_name(x, store.zones.values(), store.settings.player_name_suffix),
                'expected_ma_player_id': x.music_assistant_player_id or ma_player_id(x.snapclient_id),
                'music_assistant_match': ma.match_kind(x),
                'now_playing': phones.now_playing(x.id) if phones.holder(x.id) else now_playing(ma.match(x)),
                'grouped': is_grouped(ma.match(x)),
                'snapcast_latency': snapcast.latencies.get(x.snapclient_id),
            }
            for x in store.zones.values()
        ],
        'events': [x.model_dump() for x in store.events[-100:]],
        'services': {
            'music_assistant': {
                'connected': ma.connected,
                'error': ma.last_error,
                'server_version': ma.server_info.get('server_version'),
            },
            'snapcast_control': {'connected': snapcast.connected, 'error': snapcast.last_error},
            'ha_mqtt': ha_mqtt.public(),
        },
    }
