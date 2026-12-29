# API

Everything is under `/api/v1`, behind the Ingress prefix.

**Access:** only through Home Assistant Ingress (connections from `172.30.32.2`) and locally (`127.0.0.1`).
From the local network (`http://<home-assistant>:8765`) the API answers `403`, unless ⚙ Settings → Advanced → "API access from
the local network" is on (then without a login). `/api/v1/health` is always open. The full state also arrives over
the WebSocket `/ws` (`{"type": "status", "data": …}` every ~3 s and after every change).

| Method | Path | Description |
|---|---|---|
| GET | `/health` | health check (the Docker `HEALTHCHECK` uses it) |
| GET | `/status` | full state (settings without the Music Assistant token) |
| GET/PUT | `/settings` | BT Audio settings; PUT: omitted fields are unchanged, `music_assistant_token: ""` removes the token; `adapter_names`: `{"<adapter address>": "<name>"}`, replaces all names; phones: `phone_target` (`last`/`all`/`zone`), `phone_zone_id`, `phone_adapter` (an adapter address, empty = automatic), `phone_pairing_seconds` (30–300), `phone_ma_mode` (`mute`/`pause`), `phone_return_seconds` (0–60), `phone_fade_seconds` (0–30, 0 = at once), `phone_idle_minutes` (0–240, 0 = never), `phone_buffer_ms` (100–2000); 409 `adapter_has_zones` when `single_device_per_adapter: true` while an adapter serves two enabled zones |
| GET | `/devices/audio?adapter_id=hci1` | paired and new audio speakers |
| POST | `/discovery/sessions?adapter_id=hci1[&seconds=30]` | BR/EDR scan (default: `scan_seconds` from the settings) |
| DELETE | `/discovery/sessions/{session_id}` | stop the scan |
| POST | `/devices/{mac}/pair?adapter_id=hci1` | pair, trust and try to connect (`connected: false` when the adapter already serves another audio device) |
| POST | `/devices/{mac}/connect`, `/disconnect` `?adapter_id=` | connect / disconnect (connect: 409 `adapter_in_use` while `single_device_per_adapter` is on) |
| POST | `/devices/{mac}/test-sound?adapter_id=` | play three notes on a connected speaker, without Music Assistant (409 `speaker_not_connected`, 502 `test_sound_failed`) |
| POST | `/devices/{mac}/forget/arm`, `/forget/confirm?remove_zone=true` | forget (two steps; 409 when the speaker has a zone) |
| POST | `/phones/pairing[?adapter_id=hci1]` | make an adapter visible to phones for `phone_pairing_seconds` (default adapter: `phone_adapter`, otherwise one that does not serve the speaker the phone would play on, then the one with the fewest connected speakers, then the fewest zones); returns `visible_as`; 502 `phone_pairing_failed` |
| DELETE | `/phones/pairing` | hide the adapter again |
| PUT | `/phones/{mac}?adapter_id=` | `{"zone_id": "…"}`: the phone's own zone, `null` = none; phones connect, disconnect and are forgotten with `/devices/{mac}/…` |
| GET | `/esp/catalog` | ESP32 boards that can be written: `boards` (`name`, `looks`, `chip`, `roles`, `tested`, `boot`), `version` of the firmware, `trial`, `page` (the web page that writes them), `error` (`offline`, `format`, `damaged`, otherwise `null`) |
| GET | `/esp/wiring/{wifi}/{radio}.svg`, `/esp/wiring/{board}.svg` | drawing of the wires between two boards of the catalog, or of one that works alone |
| POST/GET/DELETE | `/esp/usb` | start, follow and end the work with a board on a USB port of this computer, see below |
| POST | `/esp/usb/write` | `{"port": "/dev/ttyUSB0", "role": "wifi", "board": "xiao-esp32s3", "radio": "esp32-devkitc", "erase": false, "slow": false, "confirmed": false}`: write the firmware (`role`: `radio`, `wifi`, or `single` for one board alone; both models are saved in the board); 409 `esp_usb_confirm`, `esp_usb_radio`, `esp_usb_busy`, `esp_usb_gone`, 404 `esp_no_program` |
| POST | `/esp/usb/setup` | `{"port": "/dev/ttyUSB0"}`: only the Wi-Fi of a board that has the firmware |
| POST | `/esp/usb/wifi`, `/esp/usb/networks`, `/esp/usb/keep-wifi` | `{"ssid": "…", "password": "…"}` / search again / leave the Wi-Fi as it is |
| DELETE | `/esp/expected/{name}` | do not wait for a board that was set up over USB |
| GET | `/esp/search` | ESP32 boards in the network that are not added yet: `found` (`address`, `host`, `version`, `claimed`, `two_boards`, `wifi_dbm`, `radio`: like `status.esp_adapters`) |
| POST | `/esp` | `{"host": "192.168.1.32"}`: add a board as an adapter; 409 `esp_claimed`, 502 `esp_unreachable` |
| PATCH/DELETE | `/esp/{address}` | `buffer_ms` (0–300), `quality` (`high`/`medium`/`low`) / remove the board and release its key |
| POST | `/esp/{address}/update` | write newer firmware to the board over Wi-Fi; 409 `esp_no_update` |
| POST | `/esp/{address}/trial` | start counting 10 minutes of music, from zero |
| GET | `/esp/{address}/report` | what the trial found: `text` without personal data, `url` of the GitHub form with the models and versions. Nothing is sent |
| GET | `/esp/{address}/networks` | Wi-Fi networks the board hears, about 3 s: `networks` (`ssid`, `rssi`, `open`) |
| POST | `/esp/{address}/wifi` | `{"ssid": "…", "password": "…", "later": false}`: another network (`later`: only save it); 409 `esp_needs_cable`, 502 `esp_no_answer` |
| GET | `/snapserver/test?host=&port=` | TCP test |
| GET | `/music-assistant/test` | Music Assistant connection and player matching |
| GET/POST | `/zones` | zones; POST needs a paired speaker, `name` is optional; 409 `adapter_busy` when the adapter already has an enabled zone and `single_device_per_adapter` is on; 409 `name_taken` when another zone has the same player name |
| PUT/DELETE | `/zones/{id}` | edit (`number`: 1–99, swapped when taken, omitted = unchanged; `adapter_id` + `device_mac`: replace the speaker, 409 `speaker_in_use`; `name`, `ma_name`, `enabled`, `idle_mode`: `keep_awake`/`sleep_after`/`sleep`, `idle_minutes`: 1–480 for `sleep_after`, `latency_ms`: 0–1000 or `null`, …) / delete the zone (the pairing stays) |
| POST | `/zones/{id}/repair` | restart the zone |
| POST | `/zones/{id}/release[?minutes=60]` | give the speaker away: disconnect it and do not reconnect for `minutes` (1–1440), or until `take-back`; 409 `zone_disabled` |
| POST | `/zones/{id}/take-back` | end the release and connect the speaker (`/repair` and `/devices/{mac}/connect` do that too) |
| POST | `/zones/{id}/latency/{0-1000}` | latency offset in ms (the card's −10/+10 buttons), applied in Snapserver at once |
| POST | `/zones/{id}/volume/{0-100}` | volume through Music Assistant (through Snapserver without it) |
| POST | `/zones/{id}/playback/{play,pause,next,previous}` | Music Assistant control; controls the phone while one plays on the zone (502 `phone_command_failed`) |
| GET | `/diagnostics/audio`, `/diagnostics/bluetooth`, `/diagnostics/bundle` | diagnostics (the token is never included); the bundle lists the Music Assistant players (`music_assistant_players`) and, for each ESP32, its counters (`info`) and the last volume messages between devices and BlueZ (`volume_messages`) |
| GET | `/config/export` | settings and zones as a file (`format: bt-audio-config`, no token, no `allow_lan_api`) |
| POST | `/config/import` | replace settings and zones with an exported file (400 `import_invalid`: two enabled zones on one adapter while `single_device_per_adapter` is on, or duplicates) |

## Errors

Errors raised by BT Audio return:

```json
{"detail": {"code": "speaker_has_zone", "message": "The speaker is used by a zone; confirm removing the zone", "params": {}}}
```

`code` is stable (the panel translates it as `errors.<code>`), `message` is English, `params` fills the
placeholders. Request validation errors keep FastAPI's usual format (`detail` is a list).

## Events

Entries in `status.events` and the event log carry `level`, `type`, an English `message`, an optional `zone_id`,
`data`, and `code` (translated by the panel as `events.<code>`). Entries written by older versions have no `code`.

## Home Assistant entities (MQTT)

With `ha_entities` on (the default) and an MQTT broker from the Supervisor, every zone is published by its `number`:
`bt_audio/zone/<n>/state` (retained JSON), commands on `bt_audio/zone/<n>/{playback,next,volume,released}/set`
(`ON`/`OFF`, `PRESS`, `0`–`100`, `ON`/`OFF`), and `bt_audio/status` (`online`/`offline`). `status.services.ha_mqtt.state`
is `off`, `connecting`, `connected`, `no_broker` or `error`. `status.zones[].number` is the zone number.

The phone pairing switch belongs to no zone: `bt_audio/phone_pairing/state` (JSON with `pairing` and `attributes`) and
`bt_audio/phone_pairing/set` (`ON`/`OFF`).

## Phones

`status.phones` lists the added phones (`mac`, `adapter_id`, `name`, `zone_id`, `connected`, `playing_on`: zone ids),
`status.phone_pairing` the pairing window (`running`, `adapter_id`, `visible_as`, `remaining_seconds`, `last_paired`).
`status.zones[].phone` is the name of the phone playing on the zone, or `null`; `now_playing` (`title`, `artist`) then comes
from the phone, and is `null` when its app does not announce the song.

## Breaks in the sound

`status.sound_breaks` lists the adapters whose music breaks at the moment: `adapter` and `cause` (`wifi`, `bluetooth`, `wires`, `busy`:
two streams at once, `computer`). It takes 3 breaks in a minute, and ends after 2 minutes without one. The measurements behind it
are in `/diagnostics/bundle`: `sound_usb`, and `sound` of every ESP32. `links` holds the signal of every connection 
(every 15 s; `central`: the adapter sets its pace, `channels`: how many of the 79 are not disturbed).

## ESP32 adapters

`status.esp_adapters` lists the added boards: `address`, `label` (its name, such as "Luna ESP32 Wi-Fi"), `host`, `state` (`connecting`, `connected`, `offline`, `error`,
`updating`, `restarting`, `changing_wifi`), `error`, `adapter_id`, `version`, `wifi_dbm`, `dropped`, `late`, `buffer_ms`, `quality`,
`two_boards`, `progress` (%, while `updating`), `new_version` (newer firmware for the board, otherwise
`null`), `needs_cable` (firmware before 0.5.0: no update and no change of Wi-Fi over Wi-Fi), `wire_errors` (wrong bytes in the
test of the wires between two boards, must be 0), `wait_wire` (their "wait" wire works), `name`, `build` (which program), `radio` (why
the Wi-Fi board has no Bluetooth board: `wires`, `search`, `button`, `writing`; `null` = it has). The key of a board never leaves the add-on.
`boards` is what the boards tell about themselves: `role` (`wifi`, `radio`, `single`), `name` (the model saved when it was written over USB) and
`chip`, `null` = not known. `trial` is `null` or `seconds` of music so far, `total`, `breaks`, `disconnects`, `done`, `good`.
`options` are the settings that the board itself offers (`id`, `name`, `unit`, `values`, `default`, `value`; empty = older firmware). `POST /esp/{address}/option`
(`id`, `value`) changes one; the error `esp_option_back` means that the board lost the connection with it and went back. `GET /esp/catalog` has their
texts in all languages (`options`).
`POST /esp/{address}/wifi` returns before the board tries the network: `esp.wifi_changed`, or `esp.wifi_password`,
`esp.wifi_not_found`, `esp.wifi_no_ip`, `esp.wifi_no_host`, `esp.wifi_failed` tell how it ended.
`POST /esp/{address}/update` starts the update and returns at once; the events `esp.updated` or `esp.update_failed` tell how
it ended.

A board on USB: `POST /esp/usb` remembers the ports that are there; they need `confirmed: true`, because opening a port resets
the device behind it. Every answer has `ports` (`port`, `name`, `new`, `other_radio`: a Zigbee or Z-Wave stick by its name, always refused with 409 `esp_usb_radio`), `busy`,
`step` (`idle`, `looking`, `connecting`, `erasing`, `writing`, `starting`, `radio` (the board on the wires is being written, `radio` tells how far it is), `scanning`, `choose`, `joining`, `saving`, `done`, `failed`), `percent`,
`error`, `params`, and `networks` while a network has to be chosen. The board gets its key over the cable.
A board that is plugged in after `POST /esp/usb` is recognised once: `found` has `number` (of the look), `boards` (ids it can be), `certain`
(it was written as this model), `radio` (the Bluetooth board chosen for it) and `chip`; empty `boards` = not recognised.
It then waits in `status.esp_expected` (`name`, `host`, `answers`, `radio`) until its Bluetooth address is known, and becomes an adapter by itself.

## Adapter ids

`adapter_id` is `hci0`, `hci1`… `status.adapter_addresses` tells which adapter had each number last. While an adapter is
away and another one has its number, its zones, phones and speakers carry its address instead, as in `EE_00_00_00_00_0E`.

## Player name

The Music Assistant player name (`player_name` in a zone): `ma_name`, otherwise "<name> <player_name_suffix>"
(default "Kitchen BT"), and without a name "BT Audio", "BT Audio 2"… BT Audio sets it in Snapserver with
`Client.SetName`. The player id is `ma_` + the snapclient id without special characters
(`bam-kitchen` → `ma_bamkitchen`).
