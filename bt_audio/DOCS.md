# BT Audio

BT Audio connects Bluetooth (A2DP) speakers to Music Assistant. Each speaker with a zone gets its own snapclient,
which Music Assistant shows as a player.

```
Music Assistant ── Snapserver ── snapclient (one per zone) ── PulseAudio ── Bluetooth adapter ── speaker
```

## Requirements

- Home Assistant OS or Supervised.
- Music Assistant with the **Snapcast** player provider. Its built-in Snapserver is fine.
- A Bluetooth adapter. **One for each speaker that plays at the same time** gives the steadiest sound, but one adapter can
  also serve several speakers, or a speaker and a phone: see [One audio device per adapter](#one-audio-device-per-adapter).
- A speaker with A2DP. For the shared volume knob it also needs AVRCP Absolute Volume (most current speakers have it).

## Music Assistant: Snapcast

BT Audio plays what Music Assistant sends to its Snapcast server, so Music Assistant needs the Snapcast provider:

1. Music Assistant → **Settings → Players → Player support → Add player support** → **Snapcast**. This starts
   Music Assistant's built-in Snapserver.
2. Leave **Use existing Snapserver** (visible with Show Advanced Settings) switched off. The defaults are fine
   (buffer 1000 ms, FLAC).
3. You do not need Snapweb, Snapdroid or port 1780: BT Audio runs the snapclients, and Music Assistant shows each
   one as a player.

BT Audio's defaults match the built-in Snapserver when Music Assistant is an add-on on the same Home Assistant:
host `127.0.0.1`, audio port `1704`, control port `1705`. If Music Assistant runs on another machine, use that
machine's address. An external Snapserver must be version 0.27 or newer, and not 0.30 (Music Assistant's
requirement).

Good to know:

- Play, pause and skip take about a second to be heard: that is the Snapserver buffer (1000 ms by default).
- If a speaker is out of sync or goes silent after being unmuted, enable **Send audio to muted clients** in the
  Snapcast provider settings.
- Music Assistant emulates pause with stop/resume, so a Snapcast player never shows "paused".

## First setup

1. Open **BT Audio** from the sidebar (enable **Show in sidebar** on the page of BT Audio in Settings → Apps, called Add-ons before Home Assistant 2026.2).
2. **⚙ Settings → Connection**
   - **Snapserver**: for Music Assistant's built-in Snapserver use host `127.0.0.1`, audio port `1704`,
     control port `1705`. **Test connection** checks it.
   - **Music Assistant**: leave the address empty for Music Assistant as an add-on on the same machine
     (`http://127.0.0.1:8095`). Enter a **token**: in Music Assistant open your user profile and create a
     long-lived access token. Without it, Play/Pause, speaker buttons, the shared volume and resume do not work.

   **⚙ Settings → Advanced → Player name suffix**: zone "Kitchen" → player "Kitchen BT". Empty = the zone name only.
3. **＋ Add speaker**: choose a free adapter, put the speaker in pairing mode (usually hold the Bluetooth button
   until the light blinks fast) and disconnect it from your phone. Click **Scan**, then **Pair**.
4. On the speaker card click **Enable in Snapcast / Music Assistant** and enter a zone name, for example "Kitchen".
   The player "Kitchen BT" appears in Music Assistant within a few seconds.
5. In Music Assistant choose the player **Kitchen BT** and play something.

The header shows the connection to Music Assistant and Snapcast (green = connected) and **Live** when the panel
receives updates.

## Speaker settings

Open them from the speaker card: **⋮ → ⚙ Settings**.

| Setting | Meaning |
|---|---|
| Zone number | Home Assistant automations control the zone by it, see [Zones in Home Assistant](#zones-in-home-assistant). New zones get the lowest free number. A number another zone has is swapped with it. |
| Speaker | Replace the zone's speaker with another paired speaker that has no zone (pair a new one with **＋ Add speaker** first). The zone keeps its number, name and Music Assistant player. |
| Zone name | Used for the player name and the snapclient id (`bam-<zone name>`). Keep it when you reinstall, so Music Assistant recognises the same player. |
| Name in Music Assistant | Empty = automatic ("<zone name> <suffix>", or "BT Audio", "BT Audio 2"… without a zone name). Each speaker needs its own name. A name changed in Music Assistant itself wins. |
| Zone enabled | Off = no snapclient and no automatic connection; the speaker stays paired. |
| Volume | See [Volume modes](#volume-modes). |
| Snapclient | **Always** (default): the player stays in Music Assistant and plays as soon as the speaker is switched on. **Only while the speaker is connected**: the player is unavailable in Music Assistant while the speaker is off. |
| When playback stops | **Keep the speaker on** (default), **Let the speaker sleep after a set time** (20 minutes unless you change it) or **Let the speaker sleep**. See [Keeping the speaker on](#keeping-the-speaker-on). |
| Advanced | A different Snapserver for this zone, a manual Music Assistant player id (for example a group), and the latency offset (see [Two speakers playing the same](#two-speakers-playing-the-same)). |

**Delete zone** removes only the player; the speaker stays paired. **Forget speaker** removes the pairing.

## Volume modes

| Mode | How it works |
|---|---|
| Automatic (recommended) | Hardware when the speaker reports AVRCP Absolute Volume, otherwise software. Chosen after the speaker connects. |
| Hardware | One knob: the Music Assistant slider sets the speaker volume, and the speaker buttons move the slider. |
| Software | The speaker is set to 100% on every connection and Music Assistant scales the audio. The speaker buttons work on their own. |

The speaker card shows the active mode.

## Signal strength

The speaker card shows the signal of the live connection (📶). ⚙ Settings → **General** → **Show signal strength as** chooses
**Percent**, **dB** or a **Description** (excellent, good, fair, weak, very weak); all three use the same scale.
Below 40 % the badge turns orange: a weak signal can cause dropouts.

BlueZ reports signal strength only while scanning, so BT Audio asks the Bluetooth adapter directly (HCI Read RSSI)
every 15 seconds. Per the Bluetooth specification the value is the distance from the receiver's ideal range in dB:
0 dB = ideal (100 %), each dB below lowers the percentage by 4, and -25 dB or less is 0 %. Some adapters report
absolute dBm instead (-55 dBm or stronger = 100 %, -100 dBm = 0 %); BT Audio detects that from the value. In the
scan list the signal comes from the scan itself, in dBm. If an adapter cannot be read, a `signal` event says why
and the card shows no badge.

## Adapter names

The panel shows adapters by name instead of `hci0` and `hci1`: a USB dongle by what it calls itself (for example
"TP-Link UB500 Adapter"), an adapter inside the computer as "Built-in Bluetooth". Give them your own names, such as
"Dongle by the window", in ⚙ Settings → **Adapters**; an empty name is automatic again. A name belongs to the adapter's
address, so it stays right when `hci0` and `hci1` change places. So do speakers and phones: they stay with their adapter.
The id is still shown in ⚙ Settings, in diagnostics and when you point at the name on a card.

Each ESP32 gets a name by itself, such as "Luna ESP32 Wi-Fi" or "Atlas ESP32 Wi-Fi", so that ten boards in a house can be told apart. There are 50 such names;
further boards get a number. Your own name in ⚙ Settings comes first.

A zone whose adapter is unplugged or without power shows **Adapter offline** and goes on by itself once the adapter is
back. If you replaced the adapter for good, pair the speaker again on the new one: its zone moves there.

Phones see the same name after the name of the computer, for example "Homeassistant - TP-Link UB500 Adapter" instead of
"homeassistant #2"; ⚙ Settings → **Adapters** shows it. It has at most 48 bytes, because a phone that searches receives no
more, so a longer name is cut. A name that you gave the adapter outside BT Audio stays. A phone paired earlier may show
the old name until it is paired again.

## One audio device per adapter

One adapter can serve one device or several; you decide. A Bluetooth adapter has one radio, and it carries only a limited amount of data. A second
speaker, headphones or a phone on the same adapter share it, so the sound may cut out; how easily depends on the adapter, the
distance and the Wi-Fi around. That is why ⚙ Settings → **Adapters** → **One audio device per adapter** is on by default:

- **Connect** on a speaker whose adapter already serves another audio device is refused with a message.
- After **Pair** on such an adapter the speaker stays paired but is not connected.
- A device that connects by itself (for example a speaker that reconnects when switched on) is disconnected again.
  The speaker of the adapter's zone always has priority; without a zone the device that connected first stays.
  The `adapter` event names both devices, at most once every 10 minutes per device.

Phones added with [＋ Add phone](#playing-from-a-phone) are the exception: they may share an adapter with a speaker. The
phone's card then warns that the sound may cut out.

Switch the option off to let one adapter serve several speakers (zones) that play at the same time. A banner and a note on
the card then remind you that they share the bandwidth. If the sound cuts out, lower the load: one speaker less, or another adapter. The option cannot be switched back on while an adapter serves
two zones: disable one of them or move it to another adapter first.

## Adapter over Wi-Fi (ESP32)

An ESP32 on a phone charger works as a Bluetooth adapter in a room that the adapters of the Home Assistant computer do not
reach. It can serve a speaker, a phone, or both.

- **Two boards (recommended): ESP32-S3 + ESP32, or two ESP32.** One takes care of Wi-Fi, the other of Bluetooth, so the music plays in
  high quality. Six wires connect them.
- **One ESP32.** No wires, but Wi-Fi and Bluetooth share one antenna. A phone that plays on a speaker of the same board does not need Wi-Fi
  for its music. Music from Home Assistant crosses Wi-Fi and may break off, above all far from the router. It starts with medium quality; try high.
- An ESP32-S3, C3 or C6 alone does not work: they have only Bluetooth LE.

**The firmware** is written once over USB; later versions come over Wi-Fi. There are two ways:

- **In BT Audio**, with the board in a USB port of the Home Assistant computer: ⚙ Settings → **Adapters** → **Write an ESP32 over USB**.
  Plug in a board, still without wires: BT Audio recognises it, or says which ones it can be, because many boards are the same inside. A
  board that was written before is always recognised. Then connect the wires as in the drawing, and plug the Wi-Fi board into USB. One click writes both boards; then you
  choose the Wi-Fi, and BT Audio adds the board by itself. You may connect the wires later: the board waits in ⚙ Settings → **Adapters** until then.
- **On a web page**, with the board at any other computer: open
  [the page of the firmware](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/) in Chrome, Edge, Brave, Opera or Firefox 151
  and newer, then add the board as described below.

Never plug USB into the Bluetooth board while its 5V wire is connected. A Zigbee or Z-Wave stick has the same USB chip as an ESP32.
BT Audio therefore opens a USB port by itself only for a board that you plug in while the window is open, and asks before it uses one that
was plugged in before. Sticks that it knows by their name, such as Sonoff, ConBee, SkyConnect, ZBT-2 and ZWA-2, are grey in the list and
cannot be chosen. A stick without a name of its own cannot be told from a board, so do not plug one in while the window is open.
If a real board is blocked because of its name, write it on the web page.
[The full instructions](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter#readme) list the tested boards and say what to do when writing
fails.

To add a board that already has the firmware, plug it into the charger and click ⚙ Settings → **Adapters** → **Search for ESP32** → **Add**. If it is
not found, enter its IP address (shown in the router). After a moment it is one of the adapters: pair speakers and phones
with it like with any other. Its IP address may change later; BT Audio finds it again in the same network.

⚙ Settings → **Adapters** lists all adapters; click an ESP32 to open its settings:

- **Sound buffer for the speaker** (200 ms): the music for a speaker waits that long in the board, so a short pause of Wi-Fi is not
  heard. A change works at once. BT Audio corrects the delay in Snapserver, so grouped speakers stay in time.
- **Sound quality**: lower it when a larger buffer does not help. The phone uses the new quality after it connects
  again; a speaker has to be forgotten and paired again.
- **Bluetooth power**: the most that the board may use; the highest is standard. The board and the speaker or the phone agree on less by themselves when they are close, up to 9 dB. The speaker and the phone use another one after they connect again. It does not change how strongly
  the phone itself sends.
- **Wi-Fi power**: some boards lose data, or the whole connection, with full power, so 11 dBm is standard. BT Audio checks for 3 seconds whether it still reaches the board; otherwise the board
  returns to the previous value within half a minute.

The last two come from the board itself; when they are missing, update its firmware. Later firmware may add more of them, without a new version of BT Audio.

**Lost packets** and **Gaps in the sound** count since the board started. A few in an hour are normal; when they grow, move
the board closer to the router (the signal should be above −70 dBm).

**A phone that plays on a speaker of the same board** does not send its music through Wi-Fi to Home Assistant and back: the board passes it
straight to the speaker; the settings then say **Music goes straight to the speaker**. The volume,
the buttons and the choice of the speaker work as before. The long way is still used when the phone plays on several speakers, when
the speaker has no volume control of its own, and when the phone and the speaker use different sound settings.

**Change Wi-Fi** moves the board to another network without a cable. The list shows the networks that the board itself hears
(2.4 GHz only); **Another network** takes the name of a hidden one. When the new one does not work, or BT Audio does not
reach the board there, it returns to the old one within a few minutes, and **Events** tell why. Before you replace the
router, enter its network as **Another network** with **Only save it**: the board then finds the new router by itself.

When there is new firmware, ⚙ Settings → **Adapters** shows **Update** next to the ESP32: click it and leave the board on its
charger. It goes over Wi-Fi in about a minute, also to the second board on the wires. Wi-Fi and the pairing with BT Audio stay. If the new firmware does not start or does not connect, the board goes back to the previous one by itself.

**Board test result** tells the authors of the firmware how your boards work: that is how a board gets on the list of tested ones.
Start the test and play music for 10 minutes. BT Audio counts the breaks and writes a short report, which you can read there.
It has no addresses, names, passwords or song titles. You do not choose the boards: the chips tell what they are, and the model was saved in
the board when it was written over USB. If it was not, enter it in the form. Save the report, open the form on GitHub and drag the file into it. BT Audio
sends nothing by itself. A test that went wrong, or that you did not finish, can be reported too.

If Home Assistant offers the new adapter for its own **Bluetooth** integration, ignore it: an ESP32 with this firmware does
not receive Bluetooth LE sensors.

## Keeping the speaker on

When nothing plays, Home Assistant's audio system suspends the Bluetooth stream, and many speakers switch themselves
off after a few minutes without sound. With **When playback stops → Keep the speaker on** (the default) BT Audio plays
an inaudible 2 Hz tone at a very low level to the speaker while it is connected, so it stays on and the start of the
next song is not cut off.

The card shows the stream state next to the codec: **stream active** the whole time with the speaker kept on, and
**stream idle** a few seconds after the music stops with **Let the speaker sleep**. A battery speaker kept on uses its
battery as if it were playing quietly.

For a battery speaker choose **Let the speaker sleep after a set time**: BT Audio keeps it on for 20 minutes (1–480) after
the music stops, and then the speaker's own timer may switch it off, usually another 5–20 minutes later. The countdown
starts again whenever music plays and when the speaker is switched on. **Let the speaker sleep** skips the wait. If a
speaker still switches itself off, report it with the **Events** log: some speakers may ignore such a low tone.

## Test sound

**🔔 Test sound** on the card of a connected speaker plays three short notes straight on that speaker, without Music
Assistant and Snapcast. Use it to see which speaker a card belongs to, for example after replacing one, and to find
where a problem is:

- You hear the notes, but no music: Bluetooth and Home Assistant's audio work; check Music Assistant and Snapserver.
- You hear nothing: check the volume on the speaker itself, then the **Events** log.

With hardware volume the notes play at the speaker's current volume, with software volume at the zone's volume but not
below 30%.

## Playing from a phone

A phone can play on the speakers through Home Assistant: start music on it, for example in YouTube Music, and it takes
over the speaker that Music Assistant was playing on. When it stops, the speaker goes back to Music Assistant.

```
phone ── Bluetooth adapter ── PulseAudio ── Bluetooth adapter ── speaker
```

### Adding a phone

1. Click **＋ Add phone** in the panel and choose the adapter. If you can, take a different one than the adapter of the
   speaker the phone will play on: on one adapter both share the bandwidth.
2. Click **Make visible**. The adapter can be found for 60 seconds.
3. Open the Bluetooth settings on the phone and choose the name shown in the window. The phone appears under **Phones**.

Without access to the panel, switch on `switch.bt_audio_phone_pairing` in Home Assistant (device **BT Audio**, see
[Zones in Home Assistant](#zones-in-home-assistant)). Its attribute `visible_as` is the name to choose on the phone. The
switch goes off by itself after the time or once a phone is paired.

The name consists of the computer and the adapter, for example "Homeassistant - UGREEN BT5.4 Adapter", see
[Adapter names](#adapter-names).

Only phones added this way play on the speakers. One paired with Home Assistant earlier has to be added too: connect to
Home Assistant from the phone while the adapter is visible.

**Automatic** in ⚙ Settings → **Advanced** → **Adapter for phones** picks the adapter in this order:

1. not the one of the speaker the phone would play on (see [Which speaker](#which-speaker)),
2. the one with the fewest connected speakers,
3. the one with the fewest zones.

The choice is made when pairing starts, and the phone then stays with that adapter. To move it, forget the phone and pair
it again. The name in `visible_as` can therefore change between two pairings when another speaker plays.

### What happens while the phone plays

- Music Assistant is muted on that speaker and plays on in the background. The speaker goes back to it 2 seconds after the
  phone stops. In ⚙ Settings → **Phones**:
  - **Music Assistant while a phone plays**: **Mute** (default) or **Pause**. Paused music continues where it stopped. A
    speaker in a Music Assistant group is always only muted, because the group keeps playing on the other speakers.
  - **Back after (s)** (0–60). With a very short time Music Assistant may be heard between two songs of the phone.
  - **Fade in (s)** (0–30, 1 by default): Music Assistant comes back quietly and gets louder. The zone's slider does not move
    meanwhile. With 0 the music is at its full volume at once.
- **Volume is one knob.** The phone starts at the zone's volume. Its volume buttons move the zone's slider, and the
  slider or the speaker's buttons move the phone's volume. Afterwards the zone returns to its Music Assistant volume.
  A phone without AVRCP Absolute Volume changes only its own loudness.
- Play/Pause, Next and Previous on the speaker, on the card and in Home Assistant control the phone.
- Phone calls stay on the phone: BT Audio refuses the hands-free profile.
- The speaker's card shows the title and artist from the phone, if the app on the phone announces them. Android does not
  announce a new song for some apps; the card then shows only the name of the phone.
- Notification sounds do not take the speaker over while the phone's player is paused.
- Music started in Music Assistant on that speaker meanwhile is heard only after the phone stops.
- If the speaker switches off, the phone waits for it and does not move to another room.
- When two phones play on one speaker, the one that started later is heard.

### Headphones and the phone's own speaker

When headphones are switched off, Android moves the music to any other connected audio device, so it would continue on the
speaker. BT Audio cannot tell this from Play on the phone. That is why it disconnects a phone that has played nothing
here for 5 minutes; the music then stays on the phone, and Android usually pauses it.

- To play on the speaker again, tap the adapter in the phone's Bluetooth list, or **Connect** on the phone's card.
- ⚙ Settings → **Phones** → **Disconnect a phone that plays nothing here for (min)** changes the time (0–240). With 0 the
  phone stays connected, and it is enough to start music on it.
- Headphones switched off before that time has passed still move the music to the speaker.

### Which speaker

| Where | Setting |
|---|---|
| Phone's card → **Speaker for this phone** | This phone always plays there. If that speaker is off, the setting below decides. |
| ⚙ Settings → **Phones** → **A phone plays on** | **The speaker that played last** (default; a speaker playing now comes first), **All speakers that are playing**, or **Always** one zone. If the chosen speaker is off, the one that played last is used. |

The speakers are chosen when the phone starts to play. A changed setting takes effect at once, also while it plays; a
speaker that Music Assistant starts later keeps playing Music Assistant.

Several speakers playing from one phone are not synchronised with each other as precisely as a Music Assistant group.

⚙ Settings → **Phones** also sets the time after which an idle phone is disconnected. ⚙ Settings → **Advanced** has the
**Adapter for phones**, how long it stays visible (30–300 s) and the **Sound buffer for phones**, see [Dropouts](#troubleshooting).

## Giving the speaker to a phone

This connects the phone straight to the speaker, without Home Assistant. To play through Home Assistant instead, see
[Playing from a phone](#playing-from-a-phone).


BT Audio connects to a zone's speaker again whenever it disconnects, so a phone cannot take it over. To play on the
speaker from a phone, open **⋮** on its card and choose **Release for an hour** or **Release until I take it back**:

- BT Audio pauses the zone's music (unless the player is in a Music Assistant group), disconnects the speaker and
  stops connecting to it. If the speaker connects to Home Assistant by itself, it is disconnected again.
- The card shows **Released** and the time it ends. **Take the speaker back** connects it at once.
- The player stays in Music Assistant. Music started there meanwhile is not heard.
- After the hour BT Audio connects by itself. Most speakers accept one device at a time, so a speaker still
  connected to the phone comes back when the phone disconnects.

## Zones in Home Assistant

Each zone is a device **BT Audio zone N** in Home Assistant. Its entities belong to the zone *number*, so automations
keep working when you rename the zone or replace its speaker.

| Entity | What it does |
|---|---|
| `switch.bt_audio_zone_1_playback` | on = plays; switch it to play or pause |
| `button.bt_audio_zone_1_next` | next track |
| `number.bt_audio_zone_1_volume` | volume, 0–100 |
| `sensor.bt_audio_zone_1_battery` | battery in %; it appears once a speaker of this zone reports its battery (🔋 on the card), which many speakers do not |
| `binary_sensor.bt_audio_zone_1_connected` | the speaker is switched on and connected |
| `switch.bt_audio_zone_1_released` | on = the speaker is [given to a phone](#giving-the-speaker-to-a-phone) until switched off |

The device **BT Audio** belongs to no zone. Its `switch.bt_audio_phone_pairing` makes the Bluetooth adapter visible, so a
phone can be [added](#adding-a-phone); users without administrator rights can use it from a dashboard.

**Requirements:** the **Mosquitto broker** add-on and the **MQTT** integration (Settings → Devices & services), and
Home Assistant 2025.10 or newer for these entity ids. There is nothing to enter in BT Audio: it gets the broker's
address and password from Home Assistant. ⚙ Settings → **Home Assistant** shows the connection and switches the
entities off, which also removes them.

Good to know:

- Playback, next track and volume are unavailable while Music Assistant is not connected, and the battery while the
  speaker is off. All entities are unavailable while BT Audio is stopped or the zone is disabled.
- After a reinstall give the zones their old numbers (or import your settings), and the automations work again.
- Deleting a zone removes its entities. Before you uninstall BT Audio, switch the entities off in
  ⚙ Settings → **Home Assistant**, otherwise they stay in Home Assistant as unavailable.
- "Turn off all switches" also pauses the music, because playback is a switch.

A wall button that plays and pauses zone 1 (replace the trigger with your button's):

```yaml
triggers:
  - trigger: state
    entity_id: event.wall_button
    not_from: unavailable
actions:
  - action: switch.toggle
    target:
      entity_id: switch.bt_audio_zone_1_playback
```

A charger that switches on when the speaker's battery in zone 1 drops below 20%:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.bt_audio_zone_1_battery
    below: 20
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.speaker_charger
```

## Two speakers playing the same

Each speaker is a separate Snapcast player in Music Assistant, so two speakers play the same music in sync when you
group their players in Music Assistant (sync the players, or create a group player).

1. Give each speaker its own Bluetooth adapter (see [One audio device per adapter](#one-audio-device-per-adapter)).
   Two speakers on one adapter also work with that option off, but they share its bandwidth and may cut out.
2. In Music Assistant, group the two BT Audio players and play something on the group.
3. Bluetooth speakers delay the sound by different amounts (often 100–250 ms). If one speaker plays behind the other,
   open its **⋮ → ⚙ Settings → Advanced → Latency offset (ms)** and raise it in steps of 10–50 ms until both sound
   together. BT Audio sets it as the Snapcast client latency; an empty field leaves the value in Snapserver (for
   example from Snapweb) unchanged.
4. Fine-tune by ear while the music plays: the card of a grouped speaker shows **Latency offset** with **−10** and
   **+10** buttons. **+10** makes that speaker play 10 ms earlier (use it on the one that plays behind), **−10**
   later. Each press applies at once.

## Resume after a Music Assistant restart

When Music Assistant restarts or updates, it stops its queues. With ⚙ Settings → **General** → **Resume playback after a
Music Assistant restart or update** enabled (the default), BT Audio starts the zones again that were playing. The same
happens after a Home Assistant restart. Conditions:

- a valid Music Assistant token;
- the zone was playing for more than 15 seconds before the restart (stopping the music yourself is remembered);
- the zone's player appears in Music Assistant within 3 minutes.

The **Events** log (☰ in the header) shows each `resume` decision.

## Speaker buttons

Play/Pause, Next and Previous on the speaker control the zone's Music Assistant player. Many speakers send Play
right after connecting; BT Audio ignores it, so switching the speaker on does not pause the music.

The adapter does not tell which speaker a button press came from. With several speakers on one adapter the press
goes to the speakers that are playing (once per Music Assistant group), otherwise to the speaker switched on last.

## Backup and help

⚙ Settings → **Backup and help**:

- **Export settings** saves a JSON file with the BT Audio settings and every speaker (zone): its number, name, adapter and
  speaker, volume mode, idle mode, latency offset and the snapclient id that keeps the same Music Assistant player.
  The Music Assistant token and **API access from the local network** are never in the file.
- **Import settings** replaces all zones and settings with the file's, after a confirmation. The token and local
  network access stay as they are. Pairings are kept by Home Assistant's Bluetooth, so the imported zones find their
  speakers; a speaker that is no longer paired needs **＋ Add speaker** again.
- **Download diagnostics** saves the full state for a bug report: settings without the token, adapters, speakers,
  zones, the last events and the audio diagnostics. It contains speaker names, MAC addresses and local network
  addresses.
- **Report a problem** opens the bug report form on GitHub with your version filled in; drag the diagnostics file
  into it.

## Security and local network access

The add-on runs on the host network, but the panel and API answer only through Home Assistant (Ingress, behind the
HA login). Requests from the local network to port 8765 get `403` and are logged as `security` events.
`/api/v1/health` stays open for health checks.

⚙ Settings → **Advanced** → **API access from the local network** opens the API on `http://<home-assistant>:8765`
**without a login**. Use it only for diagnostics or automations, and switch it off afterwards.

**AppArmor.** BT Audio has its own AppArmor profile: it may use BlueZ over D-Bus, PulseAudio, the network and its
`/data` folder, and never changes kernel settings. For now it runs in complain mode, so nothing is blocked. If you
see lines with `apparmor="ALLOWED"` and `bt_audio` in Settings → System → Logs → **Host**, please report them.

## Troubleshooting

Start with the **Events** log (☰ in the header): scanning, pairing, connecting, Music Assistant and Snapserver all
report there. The log of the app is under Settings → Apps → BT Audio → **Log** (Settings → Add-ons in older versions of Home Assistant).

**Dropouts (the sound cuts out).** The most common cause is one adapter serving two audio devices at once: a second
speaker or headphones. They share the adapter's bandwidth.
With [One audio device per adapter](#one-audio-device-per-adapter) on (the default) BT Audio prevents that; with
it off, it shows a warning banner and a note on the card, and writes an `adapter` event. Disconnect the extra
device or move it to another adapter. Other causes: a weak signal (see
[Signal strength](#signal-strength)), USB 3 ports or Wi-Fi on 2.4 GHz next to the adapter (a short USB extension
cable helps).

**"The sound breaks because…" at the top of the panel.** BT Audio looks at the music that passes each adapter. After 3
breaks in a minute it names the adapter and the most likely cause:

- Wi-Fi is too slow or gets interrupted (ESP32 only): move the board closer to the router, or lower its **Sound quality**;
- the Bluetooth connection is weak: move the phone or the speaker closer to the adapter;
- the wires between the two boards lose data (ESP32 only): shorter wires, firmly connected;
- two streams of music at once through one adapter: move one device to another adapter;
- the Home Assistant computer does not keep up: look for what loads it.

The message goes away after 2 minutes without a break. A pause or another song does not count.

**The sound from a phone cuts out.** Two Bluetooth streams run at once, so try these in turn:

1. Raise ⚙ Settings → **Advanced** → **Sound buffer for phones** from 500 ms to 1000 or 1500 ms while the phone plays; the change
   is heard at once. It bridges short gaps, but the sound reacts later and lags behind the picture in videos.
2. Pair the phone with a different adapter than the one of the speaker it plays on.
3. If the phone's adapter has another speaker, set that speaker's **When playback stops** to **Let the speaker sleep**.
   The inaudible tone that keeps it on takes the same bandwidth as music.
4. Home Assistant's own **Bluetooth** integration searches for sensors with the same adapters. Set it to passive
   scanning, or disable the adapter there if you do not use Bluetooth sensors (or use a Bluetooth proxy for them).
5. A separate USB adapter only for phones is the surest solution.

**An ESP32 is offline.** Check that it has power and that the router shows it. The `esp` events say why the connection
failed. After a change of the router or its password there are two ways:

- with a cable: plug the Wi-Fi board into the Home Assistant computer and click ⚙ Settings → **Adapters** → **Write an ESP32 over
  USB** → **Advanced** → **Only set up Wi-Fi**. At another computer
  [the page of the firmware](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/) does the same. The board stays added;
- without a cable: hold the **BOOT** button of the Wi-Fi board (not of the Bluetooth board) for 5 seconds and release it. The board shows
  nothing, but about 10 seconds later there is a network **BT-Audio-…** without a password. Connect a phone to it: the page for the
  Wi-Fi opens by itself (if not, go to `http://192.168.4.1`). Choose your network and enter its password. Then add the board again; its
  speakers and phones stay.

**Home Assistant wants to update ESPHome on a board that now belongs to BT Audio.** The board used to be an ESPHome device, for example
a Bluetooth proxy, and its old entry is still there. Delete it in Settings → Devices & services → **ESPHome**. The board has no ESPHome
any more, so there is nothing to update.

**The Bluetooth board is not found.** The Wi-Fi board works, but the other one does not answer. ⚙ Settings → **Adapters** tells what to
check: its power, the wire to EN, or all wires.

**"Belongs to another BT Audio".** The first BT Audio that adds a board gets its key, and writing new firmware does not change that. When the
other BT Audio still runs, remove the board there. Otherwise free it with its **BOOT** button and set up its Wi-Fi, as described above under
*without a cable*. A board that this BT Audio had before can be added again without that.

**The volume buttons of the phone do not move the slider.** Restart the phone: some phones stop sending their volume over
Bluetooth until then. The slider in the panel and the buttons on the speaker work meanwhile.

**"Scan error: Operation already in progress" or pairing that never ends.** BT Audio takes over a scan left
open and cancels a pairing that gets no answer within 50 s. If the adapter still stays busy, restart the add-on:
that ends every scan and pairing it started.

**The scan finds nothing.** The list shows only devices confirmed as audio speakers. Put the speaker in pairing
mode, disconnect it from your phone and wait for the whole scan.

**The speaker is paired with the wrong adapter.** The card shows the adapter's name. Use **⋮ → Forget
speaker**, then **＋ Add speaker** on the right adapter.

**"A2DP sink unavailable" (the speaker is connected, but there is no sound).** Home Assistant's audio system
(PulseAudio) remembers each speaker's profile and applies it again on every connection. If another Bluetooth add-on
had set it to *off* or to a headset profile, BT Audio switches it back to A2DP by itself (event
`audio.card_profile_set`). **Download diagnostics** lists the Bluetooth cards and their profiles under
`pactl_cards`; "no PulseAudio card" means Home Assistant's audio system did not take the speaker at all. Leftovers of
an uninstalled Bluetooth add-on, such as a `sendspin_fallback` output, disappear after a host restart.

**One speaker plays what another speaker's player plays.** While a speaker is off, its player keeps receiving the
music from Music Assistant. BT Audio sends that sound to a silent output (`bt_audio_parking` in Home Assistant's
audio system), so it never reaches another speaker. If the events show `audio.parking_failed`, report it with
**Download diagnostics**.

**"Player not found in Music Assistant".** Check that the Snapcast dot in the header is green, and that Music
Assistant uses the same Snapserver as ⚙ Settings. BT Audio finds the player by its Snapcast client id (older Music
Assistant versions use the id `ma_<client id>`, newer ones an id like `p109384292881b`) or by its name. If it still
finds none, for example for a group or a renamed player, copy the Player ID from Music Assistant (the player's
settings) into the speaker settings → Advanced → **Player ID in Music Assistant**. **Download diagnostics** lists
the Music Assistant players with their ids.

**The player has the wrong name.** BT Audio sets it through the Snapserver control port (`1705`), so the Snapcast
dot must be green. Change it in the speaker settings → **Name in Music Assistant**. A name changed in Music
Assistant itself wins.

**No zone entities in Home Assistant.** ⚙ Settings → **Home Assistant** shows why. "No MQTT broker found": install the
Mosquitto broker add-on. Connected, but no devices: add the MQTT integration in Settings → Devices & services.

**The speaker buttons do not move the Music Assistant slider.** The card says "software volume": the speaker does
not report its volume (no AVRCP Absolute Volume), so the two cannot be synchronised. Hardware mode also needs the
Snapserver control connection.

**Too quiet at maximum.** In software mode the speaker is set to 100% on each connection. Also check the player's
"Volume normalization" in Music Assistant, which lowers loud tracks to a target loudness.

**No resume after a Music Assistant update.** See [the conditions above](#resume-after-a-music-assistant-restart);
the `resume` events say which one failed.

**Diagnostics.** ⚙ Settings → **Backup and help** → **Download diagnostics** saves the full state (the Music Assistant token is never
included); attach it to a bug report (see [Backup and help](#backup-and-help)).

## Install source and migration

Installing from GitHub and copying the add-on into `/addons` by hand give two different add-ons in Home Assistant
(`<hash>_bt_audio` and `local_bt_audio`), each with its own settings. Updates from the same source keep everything.
After switching sources, or when moving from Bluetooth Audio Manager (BAM) 3.x:

1. Stop and uninstall the old add-on. Only one may run at a time (port 8765, the same adapters).
2. Enter ⚙ Settings again.
3. The speakers are still paired (pairing lives in the host's Bluetooth stack). Use **Enable in Snapcast / Music
   Assistant** with **the same zone name**: the snapclient gets the same id and Music Assistant recognises the same
   player.

## Languages

The panel follows the language of your Home Assistant profile, with English as the fallback. Change it in
⚙ Settings → **General** → **Language**. Corrections to the machine translations are welcome at
https://github.com/jtk-works/ha-bt-audio.
