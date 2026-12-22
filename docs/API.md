# API

Everything is under `/api/v1`, behind the Ingress prefix.

**Access:** only through Home Assistant Ingress (connections from `172.30.32.2`) and locally (`127.0.0.1`).
From the local network (`http://<home-assistant>:8765`) the API answers `403`, unless ⚙ Settings → "API access from
the local network" is on (then without a login). `/api/v1/health` is always open. The full state also arrives over
the WebSocket `/ws` (`{"type": "status", "data": …}` every ~3 s and after every change).

| Method | Path | Description |
|---|---|---|
| GET | `/health` | health check (the Docker `HEALTHCHECK` uses it) |
| GET | `/status` | full state (settings without the Music Assistant token) |
| GET/PUT | `/settings` | BT Audio settings; PUT: omitted fields are unchanged, `music_assistant_token: ""` removes the token; `adapter_names`: `{"<adapter address>": "<name>"}`, replaces all names; 409 `adapter_has_zones` when `single_device_per_adapter: true` while an adapter serves two enabled zones |
| GET | `/devices/audio?adapter_id=hci1` | paired and new audio speakers |
| POST | `/discovery/sessions?adapter_id=hci1[&seconds=30]` | BR/EDR scan (default: `scan_seconds` from the settings) |
| DELETE | `/discovery/sessions/{session_id}` | stop the scan |
| POST | `/devices/{mac}/pair?adapter_id=hci1` | pair, trust and try to connect (`connected: false` when the adapter already serves another audio device) |
| POST | `/devices/{mac}/connect`, `/disconnect` `?adapter_id=` | connect / disconnect (connect: 409 `adapter_in_use` while `single_device_per_adapter` is on) |
| POST | `/devices/{mac}/test-sound?adapter_id=` | play three notes on a connected speaker, without Music Assistant (409 `speaker_not_connected`, 502 `test_sound_failed`) |
| POST | `/devices/{mac}/forget/arm`, `/forget/confirm?remove_zone=true` | forget (two steps; 409 when the speaker has a zone) |
| GET | `/snapserver/test?host=&port=` | TCP test |
| GET | `/music-assistant/test` | Music Assistant connection and player matching |
| GET/POST | `/zones` | zones; POST needs a paired speaker, `name` is optional; 409 `adapter_busy` when the adapter already has an enabled zone and `single_device_per_adapter` is on; 409 `name_taken` when another zone has the same player name |
| PUT/DELETE | `/zones/{id}` | edit (`number`: 1–99, swapped when taken, omitted = unchanged; `adapter_id` + `device_mac`: replace the speaker, 409 `speaker_in_use`; `name`, `ma_name`, `enabled`, `idle_mode`: `keep_awake`/`sleep_after`/`sleep`, `idle_minutes`: 1–480 for `sleep_after`, `latency_ms`: 0–1000 or `null`, …) / delete the zone (the pairing stays) |
| POST | `/zones/{id}/repair` | restart the zone |
| POST | `/zones/{id}/release[?minutes=60]` | give the speaker away: disconnect it and do not reconnect for `minutes` (1–1440), or until `take-back`; 409 `zone_disabled` |
| POST | `/zones/{id}/take-back` | end the release and connect the speaker (`/repair` and `/devices/{mac}/connect` do that too) |
| POST | `/zones/{id}/latency/{0-1000}` | latency offset in ms (the card's −10/+10 buttons), applied in Snapserver at once |
| POST | `/zones/{id}/volume/{0-100}` | volume through Music Assistant (through Snapserver without it) |
| POST | `/zones/{id}/playback/{play,pause,next,previous}` | Music Assistant control |
| GET | `/diagnostics/audio`, `/diagnostics/bluetooth`, `/diagnostics/bundle` | diagnostics (the token is never included); the bundle lists the Music Assistant players (`music_assistant_players`) |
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

## Player name

The Music Assistant player name (`player_name` in a zone): `ma_name`, otherwise "<name> <player_name_suffix>"
(default "Kitchen BT"), and without a name "BT Audio", "BT Audio 2"… BT Audio sets it in Snapserver with
`Client.SetName`. The player id is `ma_` + the snapclient id without special characters
(`bam-kitchen` → `ma_bamkitchen`).
