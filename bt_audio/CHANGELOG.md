# Changelog

## 5.0.1

- **Zigbee and Z-Wave sticks are safe from the window for writing an ESP32.** Home Assistant Connect ZBT-2 and ZWA-2 have an ESP32-S3
  inside, so BT Audio took one that was plugged in while the window was open for a board. The sticks that Home Assistant knows are now
  grey in the list and cannot be written, not even after a confirmation. BT Audio also does not open an unknown device with an
  ESP32-S3 by itself any more.
- **Fixed versions of the Python packages.** The add-on is built on your device. It now installs exactly the versions that were
  tested and checks that the files were not changed. Security fixes of these packages come with updates of BT Audio.

## 5.0.0

- **An ESP32 as a Bluetooth adapter over Wi-Fi.** A board on a charger in another room plays music to a
  speaker there, or takes the music from a phone. Two boards connected with six wires (ESP32-S3 + ESP32, or two ESP32) play
  in high quality; one ESP32 alone works too. The music of a phone that plays on a speaker of the same ESP32 does not cross
  Wi-Fi: the board passes it on. ⚙ Settings → **Adapters** → **Write an ESP32 over USB** writes the
  firmware, sets up Wi-Fi, shows the wires for your boards and adds the adapter. Later firmware and another Wi-Fi need no
  cable. Each board has its **Sound buffer for the speaker**, **Sound quality**, and the power of Bluetooth and Wi-Fi there. Tested boards, instructions and a page that
  writes a board at any computer: [the repository of the firmware](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).
- **Adapters are easier to tell apart.** ⚙ Settings → **Adapters** is now one list; a click on an adapter opens its settings. Each ESP32
  gets a name by itself, such as "Luna ESP32 Wi-Fi", and you can still give your own.
- **One adapter for several devices is your choice.** The texts now say clearly what **One audio device per adapter** does, and what to expect when
  several speakers, or a speaker and a phone, share an adapter.
- **Breaks in the sound are explained.** When the music breaks 3 times in a minute, the top of the panel names the
  adapter, the likely cause (Wi-Fi, Bluetooth, wires, two streams at once, a busy computer) and what to do. This works for
  every adapter.
- **Board test result.** 10 minutes of music through an ESP32 give a short report that you can attach to an issue on GitHub, so
  that your boards get on the list of tested ones. The boards tell their model and chip themselves. The report holds nothing
  personal, and BT Audio sends nothing by itself.
- **Speakers and phones stay with their adapter.** When `hci0` and `hci1` changed places after a restart, a zone looked
  for its speaker on the wrong adapter. A zone whose adapter is unplugged now shows **Adapter offline**.
- **Music goes on when a speaker is switched on again.** Sometimes BT Audio restarted the player of the zone at that
  moment, and Music Assistant then stopped the music. BT Audio now starts it again.
- **Volume of a speaker that reports it late.** Such a speaker sometimes kept its own volume, apart from the slider, until
  it was switched off and on again, or played very quietly. BT Audio now waits for the volume, and connects the speaker once again
  when it does not come.
- **Volume of a phone connected through an ESP32.** A phone that started to play right after connecting sometimes did not
  use the shared volume. BT Audio now notices it and connects the phone's remote control again; the music goes on.
- The add-on now has the `NET_ADMIN` permission, which the system requires to add a Bluetooth adapter, and access to USB serial
  ports, for writing an ESP32. It opens a port only while the window for writing is open: one that you choose, or a board that you
  plug in then, to recognise it.
- As long as an ESP32 is added, BT Audio asks GitHub once a day whether there is new firmware for it.

## 4.7.0

- **Play music from a phone.** Pair a phone with **＋ Add phone** and start, for example, YouTube Music: the phone takes
  over the speaker that Music Assistant was playing on. Music Assistant is muted meanwhile, and 2 seconds after the phone
  stops the speaker goes back to it: the music fades in to its previous volume within a second. ⚙ Settings → **Phones**
  changes both times, or pauses Music Assistant instead of muting it. The phone's volume buttons move the zone's slider,
  and phone calls stay on the phone. The speaker's card shows the title and artist if the app on the phone
  announces them.
- **Choose the speaker for a phone.** Give each phone its own speaker on its card. ⚙ Settings → **Phones** sets where
  other phones play: on the speaker that played last, on all playing speakers, or always on one zone.
- **Phone pairing from Home Assistant.** The new switch `switch.bt_audio_phone_pairing` makes the Bluetooth adapter
  visible for 60 seconds (⚙ changes the time), so users without access to the panel can add a phone. By default
  the phone gets a different adapter than the speaker it would play on, if there is one.
- **Sound buffer for phones.** ⚙ Settings → **Advanced** → **Sound buffer** (500 ms) can be raised when the sound from the
  phone cuts out. A change is heard at once.
- **Idle phones are disconnected.** A phone that has played nothing here for 5 minutes (⚙ changes the time, 0 = never) is
  disconnected, so the music does not jump to the speaker when headphones are switched off. Tap the adapter in the
  phone's Bluetooth list to play here again.
- **Adapter names on phones.** Phones and other Bluetooth devices see "Homeassistant - UGREEN BT5.4 Adapter" instead of
  "homeassistant #2", with your own name from ⚙ Settings → **Adapters** if you gave one.
- **Simpler settings.** ⚙ Settings opens with a short list of categories: General, Phones, Adapters, Home Assistant,
  Connection, Advanced, Backup and help. The options are the same; the technical ones are under **Advanced**, and
  **Connection** shows at once whether Music Assistant and the Snapserver are connected.
- Fixed: after a change of the panel's language the header said "Connecting…" although the panel was connected.

## 4.6.4

- New icon and logo, also in the panel header.

## 4.6.3

- The speaker cards no longer show the speaker's Bluetooth address. It is still in the speaker settings (**Speaker**)
  and in the list of found devices.

## 4.6.2

- **Adapter names instead of `hci0` and `hci1`.** The panel shows a USB dongle by its own name and an internal adapter
  as "Built-in Bluetooth". Give them your own names in ⚙ Settings → **Adapters**; a name stays with its adapter even
  when `hci0` and `hci1` change places after a restart.

## 4.6.1

- **Zones in Home Assistant.** Every zone now has a number and is a device in Home Assistant: play/pause, next track,
  volume, battery, speaker connected and speaker released. Automations use the number
  (`switch.bt_audio_zone_1_playback`), so renaming the zone or replacing its speaker does not break them. It needs the
  Mosquitto broker add-on and the MQTT integration; BT Audio finds the broker by itself. The battery appears only for
  speakers that report it. Examples are in the Documentation tab.
- **Zone number** in the speaker settings: change it by hand, for example after a reinstall. A number another zone has
  is swapped with it. **Export settings** saves it.
- **Replace a zone's speaker.** Speaker settings → **Speaker** switches the zone to another paired speaker and keeps
  its number, name and Music Assistant player.

## 4.6.0

- **Give the speaker to a phone.** **⋮ → Release for an hour** or **Release until I take it back** disconnects the
  speaker and stops BT Audio from connecting to it, so you can play on it from a phone without disabling the zone.
  **Take the speaker back** on the card ends it early.
- **Sleep after a set time.** Speaker settings → **When playback stops** has a third choice: keep the speaker on for
  20 minutes after the music (or 1–480), then let it switch itself off. It saves the battery of portable speakers.
- **Test sound.** The 🔔 button on a connected speaker's card plays three short notes straight on that speaker,
  without Music Assistant: you see at once which speaker it is and whether its sound works.

## 4.5.6

- **Connecting a second speaker no longer takes the first one's music.** Home Assistant's audio system moves every
  stream to a Bluetooth speaker that has just connected. BT Audio now moves each speaker's player and its
  keep-awake tone back to its own speaker within 3 seconds (event `audio.stream_moved_back`).

## 4.5.5

- **Scanning no longer gets stuck on "Operation already in progress".** After several quick scans the adapter kept
  an old scan open and every new one failed until the add-on restarted. A new scan now takes it over.
- **Pairing a device that does not answer is cancelled after 50 s** (for example a TV waiting for a confirmation
  on its screen), so the adapter is free again. The message says what happened instead of being empty.
- **A speaker's adapter that was switched off is switched on again** (for example after a USB reset of the
  dongle). Before, the speaker stayed "off" until the host restarted.

## 4.5.4

- **A switched-off speaker no longer plays on another speaker.** When a speaker was off, its player's sound went
  to Home Assistant's default audio output, often another Bluetooth speaker, which then played both players at
  once. It now goes to a silent output (`bt_audio_parking`) until the speaker is back, and then straight to the
  speaker.
- **No "Error – retrying" while nothing plays.** A speaker that connected while Music Assistant was not playing
  showed "snapclient stream not found", because snapclient opens its audio stream only when playback starts. The
  speaker is now ready, and its stream goes to the speaker as soon as playback starts.
- **No two speakers with the same name.** Two players with the same name in Music Assistant cannot be told apart,
  so a speaker name another speaker already uses is refused with a message.

## 4.5.3

- **A connected speaker without sound plays again.** Home Assistant's audio system (PulseAudio) applies a
  speaker's last profile on every connection. If another Bluetooth add-on had switched it off, the zone stayed on
  "A2DP sink unavailable". BT Audio now switches the speaker back to A2DP by itself.
- **Download diagnostics** lists the Bluetooth cards in Home Assistant's audio system and their profiles.

## 4.5.2

- **New speakers are found in Music Assistant again.** Newer Music Assistant versions give a new Snapcast player an
  id like `p109384292881b` instead of `ma_<client id>`, so the card of a newly added speaker said "Player not found"
  and Play/Pause, volume and resume did not work. BT Audio now also finds the player by its Snapcast client id and
  by its name. **Download diagnostics** lists the Music Assistant players.
- **Two speakers on one adapter.** With ⚙ Settings → **One audio device per adapter** off, one adapter can now serve
  several speakers that play at the same time (they share its bandwidth). Speaker buttons go to the speaker that is
  playing, otherwise to the one switched on last. The option cannot be switched back on while an adapter serves two
  speakers.
- **"Bluetooth Audio" in Music Assistant** instead of "x86_64 Debian GNU/Linux …" as the player's device. Music
  Assistant may show the new text only after it restarts.

## 4.5.1

- ⚙ Settings → Backup and diagnostics: the note under **Download diagnostics** no longer touches the buttons.
- New screenshots in the README.

## 4.5.0

- **Settings backup.** ⚙ Settings → **Backup and diagnostics** → **Export settings** saves the settings and
  speakers (zones) to a file. **Import settings** replaces them with the file's, for example after a reinstall.
  Music Assistant keeps the same players. The Music Assistant token and local network access are never in the
  file.
- **Download diagnostics and Report a problem** in the same section. A bug report no longer needs local network
  API access, and the report form opens with the version filled in.
- **Tune two speakers by ear.** The card of a speaker in a Music Assistant group shows its latency offset with
  **−10** / **+10** buttons, applied at once.
- **Now playing**: the card shows the title and artist from Music Assistant.
- **AppArmor profile.** BT Audio no longer runs with AppArmor disabled, so its security rating goes up and the
  AppArmor badge is no longer red. The profile allows only what the add-on uses (BlueZ over D-Bus, PulseAudio,
  the network, `/data`). This release runs it in complain mode: nothing is blocked, and anything the profile misses
  shows in the host log as `apparmor="ALLOWED"`. A later release enforces it.

## 4.4.0

- **The speaker stays on between songs.** When nothing played, Home Assistant's audio system suspended the Bluetooth
  stream and many speakers switched themselves off after a few minutes. New speaker setting **When playback stops**:
  **Keep the speaker on** (the default) plays an inaudible 2 Hz tone to the speaker while it is connected;
  **Let the speaker sleep** keeps the old behaviour.
- **Two speakers playing the same, in sync.** Group their players in Music Assistant. Bluetooth speakers delay the
  sound by different amounts, so the speaker settings have a **Latency offset (ms)** under Advanced (the Snapcast
  client latency). Empty leaves the value in Snapserver unchanged.
- The speaker card shows the Bluetooth codec and the audio stream state, e.g. "SBC · stream active".

## 4.3.3

- **Fix: playback stopping right after Play/Pause or a station change.** snapclient 0.35.0 still crashed in its
  own PulseAudio player whenever the stream went silent and came back. BT Audio now plays through ALSA's PulseAudio
  plugin (`--player alsa --soundcard pulse`), which avoids that code. The speaker's sink is set for the stream
  from the start (`PULSE_SINK`).
- snapclient's log (stdout) is captured too, so a crash in the event log comes with its last log lines.

## 4.3.2

- **Fix: "player unavailable" in Music Assistant after Play/Pause or switching stations.** The snapclient from
  Debian bookworm (0.26.0) crashed (SIGSEGV) with the PulseAudio player whenever Music Assistant paused or changed
  the stream, so the player dropped out of Music Assistant for several seconds. BT Audio now ships snapclient
  0.35.0 from the Snapcast release (the PulseAudio build).
- When snapclient stops on its own, BT Audio restarts it at once instead of at the next health check (up to 10 s),
  and the event log shows "snapclient crashed" with the exit code and its last error lines.

## 4.3.1

- The watchdog is now a Docker health check (`/api/v1/health` every 30 s), as the Home Assistant add-on
  linter requires; the Supervisor restarts the add-on when it stops responding and the watchdog is on.
- `config.yaml` no longer lists options with default values.

## 4.3.0

- **One audio device per adapter**, on by default (⚙ Settings). A second speaker, headphones or a phone on the same
  adapter would share its bandwidth and cause dropouts, so BT Audio no longer allows it: **Connect** is refused with
  a message, pairing leaves the new device disconnected, and a device that connects by itself is disconnected
  again. The speaker of the adapter's zone always has priority. Switch the option off to connect two devices
  anyway; the 4.2.0 warning banner then tells you about it.
- The README is available in all 15 panel languages. English is the master; a test checks that every translation
  follows it.

## 4.2.0

- **Signal strength of connected speakers.** BlueZ reports the signal only while scanning, so the card had no
  signal for a playing speaker. BT Audio now reads it from the adapter every 15 seconds (HCI Read RSSI, no extra
  add-on permissions) and shows it on the card. ⚙ Settings → **Show signal strength as**: percent, dB or a
  description (excellent … very weak). A weak signal is highlighted, because it can cause dropouts.
- **Warning when one adapter serves two audio devices.** A second speaker, headphones or a phone connected to the
  same adapter shares its bandwidth and causes dropouts. BT Audio now shows a banner and a note on the card, and
  writes an `adapter` event when it starts and when it is resolved.
- Documentation: setting up Snapcast in Music Assistant step by step, signal strength, and a dropout checklist.
- `transport_state` of a disconnected speaker is `none` (was a Polish word).

## 4.1.0

Published on GitHub: add the repository with the **Add repository** button in the README, or by hand at
`https://github.com/jtk-works/ha-bt-audio`. A copy installed by hand into `/addons` keeps working and keeps its
settings; switching between the two is described under "Install source and migration" in the Documentation tab.

- **The panel speaks your language**: it follows the language of your Home Assistant profile (15 European
  languages: Czech, Danish, Dutch, English, Finnish, French, German, Hungarian, Italian, Polish, Portuguese, Romanian,
  Slovak, Spanish, Swedish), with English as the fallback. Override it in ⚙ Settings → **Language**. Translations
  other than English and Polish are machine-made; corrections are welcome.
- **New look**: square cards with a status stripe on the left edge (green = playing / connected, orange =
  connecting, red = error), flat square controls, and technical data (MAC, adapter, ids) in a monospace font.
- **Documentation tab and changelog in Home Assistant**: setup, volume modes, resume, security, troubleshooting and
  migration are now in the add-on's Documentation tab, and this changelog appears in the update dialog.
- Events and error messages are translated too. The API returns errors as `{code, message, params}` and events
  carry a `code`; `message` stays in English for logs and other clients (see `docs/API.md`).
- Speaker signal quality is reported in English (`excellent`, `good`, `fair`, `weak`, `very_weak`).
- Icon and logo in the add-on store.
- License: GPL-3.0.

## 4.0.2

- **Security: the panel and API are served only through Home Assistant.** The add-on runs on the host network, so
  until now the API on port 8765 answered anyone on the local network without a login (for example, anyone could
  forget or pair a speaker). Now only connections from HA Ingress (Supervisor, `172.30.32.2`) and local ones are
  accepted; everything else gets 403 and the attempt is logged as a `security` event. `/api/v1/health` stays open
  for the watchdog.
- New option ⚙ → Security → **API access from the local network** (off by default), for diagnostics or automations.
- uvicorn runs without `--proxy-headers`, so an `X-Forwarded-For` header cannot impersonate Ingress.

## 4.0.1

- **Fixed: Play/Pause, speaker buttons, volume and resume after a Music Assistant restart.** BT Audio did not find
  its own player in Music Assistant: MA builds the player id as `ma_` + the snapclient id without special characters
  (`bam-kuchnia` → `ma_bamkuchnia`), while the old matching looked for `bam-kuchnia` in the id or in the name, which
  4.0.0 had changed to "Kuchnia …". Matching now follows MA's rule exactly (or uses the manual "Player ID" from the
  speaker settings).
- When MA is connected but the player is missing, the speaker card shows a warning with the expected id.
- The player name suffix now defaults to **"BT"** ("Kitchen BT"); change it in ⚙ Settings → "Player name suffix".
- Music Assistant address: an empty field means the default `http://127.0.0.1:8095`; an address without `http://`
  (e.g. `homeassistant.local:8095`) is completed automatically.

## 4.0.0

New name: **BT Audio** (slug `bt_audio`). For Home Assistant this is a new add-on – see "Migration".

- **Player name in Music Assistant** instead of the container hostname ("local-bluetooth-audio-manager"):
  "<zone name> Bluetooth" by default, "BT Audio", "BT Audio 2"… without a zone name; a custom name in the speaker
  settings. Set in Snapserver (`Client.SetName`).
- **New panel** built around speaker cards: an **＋ Add speaker** tile (scan and pair on a chosen adapter), a card with
  state, battery, signal, volume and controls, a ⋮ menu (Settings, Connect/Disconnect, Repair, Forget),
  **Enable in Snapcast / Music Assistant** for a paired speaker, an Events view and a dark mode.
- **Speaker settings**: zone name, name in MA, enable/disable, volume mode, snapclient policy, Snapserver and MA player.
- **BT Audio settings in the panel (⚙)** instead of the add-on configuration: Snapserver, Music Assistant (URL, token),
  reconnecting, resume after an MA restart, scan duration, adapter list. Changes apply without a restart.
  The MA token is never sent to the browser.
- A zone no longer needs a name; a zone's Snapserver defaults to the global settings.
- Security: Bluetooth device names are escaped in the panel (before, a device in range could inject HTML via its name).
- The version lives only in `config.yaml` (Supervisor passes it to the image); the panel and the Info tab show the
  same version.
- Removed the unused `autoconnect` option (behaviour is set by "Zone enabled").

### Migration from Bluetooth Audio Manager for Snapcast 3.x

Uninstall the old add-on, install BT Audio, fill in ⚙ Settings, then on the speaker card click
**Enable in Snapcast** with the same zone name (e.g. "Kitchen"). Details: the Documentation tab.

## 3.3.1

- **The Play/Pause button on the speaker controls Music Assistant.** BAM registers an AVRCP player in BlueZ (MPRIS,
  `org.bluez.Media1.RegisterPlayer`) on every adapter. Play/Pause/PlayPause toggles the zone's playback in MA
  (playing → pause, not playing → play), Next/Previous changes the track. Play within 5 s of connecting only starts
  playback. The speaker is told the current state (Playing/Paused). Button presses show up as `avrcp` events.

## 3.3.0

In-place update from 3.2.2 (same schema_version=5, no clean install needed).

- **Volume – one knob.** Zone mode `auto`/`absolute`/`software`. When the PulseAudio sink has `HW_VOLUME_CTRL`
  (AVRCP Absolute Volume), snapclient runs with `--mixer none`, the MA slider drives the speaker's hardware volume
  and the speaker's buttons move the MA slider (via Snapserver JSON-RPC, port 1705). Without Absolute Volume the sink
  is set to 100% and the MA slider attenuates in software.
- Removed double attenuation: the panel slider no longer sets the sink and the MA volume separately.
- **Resume after a Music Assistant restart/update** (option `resume_after_ma_restart`, on by default): zones that were
  playing before MA (or BAM/HAOS) restarted get `players/cmd/play`.
- **Music Assistant:** one persistent WebSocket connection, authentication with the `auth` command (MA does not read
  the Authorization header on /ws), new `players/cmd/...` command names with a fallback to the old ones.
- **Reconnecting:** fixed device lookup in the supervisor (adapter|MAC key). A switched-off speaker is polled every
  `reconnect_interval` s (5 by default) without a growing backoff; the BlueZ `Connected` event wakes the zone at once.
  No re-routing every 3 s in the READY state. A partial connection gets `ConnectProfile(A2DP)`.
  Discovery while connecting only when BlueZ does not know the device.
- snapclient policy `always` unchanged: MA streams all the time, so the speaker plays as soon as it is switched on.
- Watchdog `/api/v1/health`, panel warnings when MA/Snapserver is unreachable, A2DP transport diagnostics
  (Volume, codec, HW_VOLUME_CTRL), monitor errors as events, fewer `state.json` writes, `events.jsonl` rotation.
- Image without unused packages (bluez, pipewire, wireplumber): the host BlueZ (D-Bus) and HA's PulseAudio are used.
- Hardware-free tests: `tests/test_v33.py`.

## 3.2.2

- Restored the strict audio device filter.
- Removed non-audio devices from the panel and the counters.
- Added a persistent list of paired audio speakers per adapter.
- A paired speaker is found even when it is missing from the current scan results.
- Added a list of new audio speakers.
- Devices are keyed by `adapter_id + MAC`.
- Added Connect, Forget, and a confirmation before removing the zone that uses the device.
- Discovery refreshes the list every second and reacts to InterfacesAdded/Removed.
- Updated API, documentation and diagnostics.

## 3.x – fully inside Home Assistant

The bridge became a Home Assistant OS add-on: it uses the host's BlueZ (D-Bus) and HA's PulseAudio, has an Ingress
panel, and runs one snapclient per adapter ("zone"), each a separate player in Music Assistant. Versions before 3.2.2
were not published.

## 2.x – native adapter support in Home Assistant

A newer Home Assistant OS kernel added support for the USB Bluetooth adapter, so the Ubuntu host was no longer needed
and the adapter worked directly in Home Assistant.

## 1.x – external Ubuntu bridge

It started with a USB Bluetooth adapter that Home Assistant could not detect because of its older kernel. The fix was
a separate Ubuntu machine with the newest kernel: it received audio from Snapcast and sent it to the speaker through
that adapter.
