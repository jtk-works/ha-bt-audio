# BT Audio for Home Assistant

by Wojtek

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Documentation](bt_audio/DOCS.md) · [Changelog](bt_audio/CHANGELOG.md) · [Report a problem](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 **English** · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

A Home Assistant add-on that turns Bluetooth (A2DP) speakers into **Snapcast / Music Assistant players**.
Pair a speaker from the panel, give it a zone name, and it shows up in Music Assistant as a player such as
"Kitchen BT". There is no custom integration to install: everything runs in the add-on and its sidebar panel.

![BT Audio panel](docs/images/panel-en.png)

## Features

- **Add and pair speakers from the panel**: scan, pair and connect without SSH or `bluetoothctl`.
- **One speaker = one player** in Music Assistant (a separate snapclient per Bluetooth adapter).
- **One volume knob**: the Music Assistant slider and the buttons on the speaker stay in sync (AVRCP Absolute Volume).
- **Speaker buttons control Music Assistant**: Play/Pause, Next, Previous.
- **Music from your phone**: pair a phone and its music plays on the speaker in place of Music Assistant, which
  continues when the phone stops. Phone calls stay on the phone.
- **Automatic reconnect** when the speaker is switched on, and **resume** after a Music Assistant restart or update.
- **The speaker stays on between songs**, and **two speakers play in sync** when you group their players in Music
  Assistant (with a latency offset per speaker).
- **Signal strength** of every connected speaker, as a percentage, in dB or as a description.
- **One adapter, one or more devices**: by default BT Audio keeps one speaker per adapter, which gives the steadiest
  sound. You can let one adapter serve several speakers, or a speaker and a phone. Bluetooth carries a limited amount
  of data, so the sound may then cut out.
- **An ESP32 as a Bluetooth adapter over Wi-Fi**: a [board on a
  charger](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) in another room plays to a speaker there
  or takes the music from a phone. BT Audio writes its firmware over USB and updates it over Wi-Fi.
- **Panel in your language**: follows the Home Assistant profile language (15 European languages, English fallback).
- **Secure by default**: the panel and API are served only through Home Assistant (Ingress, behind the HA login).

## How it works

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Phone"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Speaker 1"]
  BT -- Bluetooth --> S2["Speaker 2"]
```

Every speaker has its own player in Music Assistant, and usually its own Bluetooth adapter. Volume and buttons work in
both directions. A phone takes over a speaker only while it plays.

## Requirements

| | |
|---|---|
| Home Assistant | Home Assistant OS or Supervised (add-ons need the Supervisor); `amd64` or `aarch64` |
| Music Assistant | with the **Snapcast** player provider (its built-in Snapserver is fine) |
| Bluetooth adapter | built-in or USB, supported by the HAOS kernel; best one for each speaker that plays at the same time, but one can serve several |
| Speaker | any Bluetooth speaker with A2DP; AVRCP Absolute Volume for the shared volume knob |

### Tested on

| | |
|---|---|
| Computer | Dell OptiPlex 3000 with Proxmox: Home Assistant OS in a virtual machine, Bluetooth adapters passed through |
| Bluetooth adapter | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Speaker | JBL Go 3, JBL GO |
| Phone | HONOR Magic6 Pro |

BT Audio is also built and started automatically on `aarch64`, for example a Raspberry Pi, but nobody has confirmed
music on such a computer yet. If you use one, please [tell how it
works](https://github.com/jtk-works/ha-bt-audio/issues).

## Installation

1. Click the **Add repository** button above, or add it by hand: Home Assistant → **Settings → Add-ons →
   Add-on store → ⋮ → Repositories** → paste `https://github.com/jtk-works/ha-bt-audio` → **Add**.
   Since Home Assistant 2026.2 add-ons are called **Apps**.
2. Find **BT Audio** in the add-on store and click **Install**. The image is built on your device, so the first
   install takes a few minutes.
3. Click **Start**, enable **Show in sidebar**, and open **BT Audio** from the sidebar.

## Music Assistant: Snapcast

BT Audio plays what Music Assistant sends to its Snapcast server. Set that up once:

1. In Music Assistant open **Settings → Players → Player support → Add player support** and choose **Snapcast**.
   This starts Music Assistant's built-in Snapserver. Leave **Use existing Snapserver** (under Show Advanced
   Settings) switched off.
2. Nothing else is needed in Music Assistant: you do not need Snapweb, Snapdroid or port 1780. The players appear
   by themselves once BT Audio enables a speaker.

When Music Assistant runs as an add-on on the same Home Assistant, BT Audio's defaults already match its Snapserver:
host `127.0.0.1`, audio port `1704`, control port `1705`. If Music Assistant runs on another machine, enter that
machine's address as the Snapserver host.

## First setup

1. **⚙ Settings → Connection**: check the Snapserver (Music Assistant's Snapserver: host `127.0.0.1`, audio port `1704`,
   control port `1705`) and enter a **Music Assistant token** (Music Assistant → your user profile → long-lived access
   token).
2. **＋ Add speaker**: pick a free adapter, put the speaker in pairing mode, **Scan**, **Pair**.
3. On the speaker card: **Enable in Snapcast / Music Assistant** and give a zone name, for example "Kitchen".
   The player "Kitchen BT" appears in Music Assistant.
4. In Music Assistant pick the player **Kitchen BT** and play something. Play/Pause on the speaker and the volume
   knob now work both ways.

![BT Audio speaker settings](docs/images/zone-en.png)

![BT Audio settings](docs/images/settings-en.png)

Every zone is also a numbered device in Home Assistant, so your automations can control it. This needs the
**Mosquitto broker** add-on and the **MQTT** integration.

![Zone entities in Home Assistant](docs/images/entities.png)

Volume modes, signal strength, resume, local network access and troubleshooting are described in the add-on's
**Documentation** tab ([bt_audio/DOCS.md](bt_audio/DOCS.md)).

## Music from your phone

![A speaker playing music from a phone](docs/images/phone-en.png)

1. Click **＋ Add phone** in the panel, then **Make visible (60 s)**. Without access to the panel, switch on
   `switch.bt_audio_phone_pairing` in Home Assistant instead.
2. Open the Bluetooth settings on the phone and choose the name shown in the panel.
3. Play something. The phone takes over the speaker that played last; on its card you can choose a fixed one.

Music Assistant is muted meanwhile. 2 seconds after the phone stops, the music from Music Assistant fades in again. ⚙
Settings → **Phones** changes the times, or pauses Music Assistant instead of muting it. The volume buttons of the
phone move the same slider, and calls stay on the phone.

More: [Music from your phone](bt_audio/DOCS.md#playing-from-a-phone) in the documentation.

## A speaker in another room: ESP32

The adapters of the Home Assistant computer do not reach every room. An ESP32 on a phone charger works there as one
more Bluetooth adapter, over Wi-Fi: for a speaker, for a phone, or for both.

<img src="docs/images/esp-write-en.png" width="49%" alt="Writing an ESP32 from the panel"> <img src="docs/images/adapters-en.png" width="49%" alt="Settings of an ESP32 adapter">

1. Take two boards (ESP32-S3 + ESP32, or two ESP32) and six short wires for high quality, or a single ESP32 without
   wires.
2. Plug the board into USB of the Home Assistant computer and click ⚙ Settings → **Adapters** → **Write an ESP32 over
   USB**. The panel shows the wires for your boards and sets up Wi-Fi. With the board at another computer, use the
   [web page](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); it needs no installation.
3. Plug the board into a charger in its room. It appears among the adapters with a name of its own, such as "Luna
   ESP32 Wi-Fi", and later updates come over Wi-Fi.

More: [Adapter over Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) in the documentation; tested boards and wires
are in the [firmware repository](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Languages

The panel uses the language of your Home Assistant profile. You can override it in ⚙ Settings → **General** →
**Language**.
Available: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. A missing language falls back to English.

English and Polish are written by the author. The other translations are machine-made, so corrections are very
welcome: edit the file in [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) and open a pull
request, or open a [translation issue](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Adding a new language is described in [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

This README is available in the same languages. The English version is the reference; the others are translated
from it, and a test checks that they follow every change.

Home Assistant itself shows the add-on description, this documentation and the changelog in English only:
add-ons cannot provide translations for them.

## Install source and your settings

Home Assistant identifies an add-on by its source plus its slug (`bt_audio`):

- installed from this GitHub repository: `<hash>_bt_audio` (the hash comes from the repository URL);
- copied by hand into the `/addons` share: `local_bt_audio`.

Updates from the same source keep your speakers and settings. **Switching the source** (local ↔ GitHub) installs a
separate add-on with empty settings. Pairings stay, because they live in the host's Bluetooth stack. In that case,
enter the settings again and use **Enable in Snapcast** with **the same zone name**: the snapclient gets the same id
and Music Assistant recognises the same player. Both copies can be installed, but only one may run at a time
(they share port 8765 and the adapters).

## Migrating from Bluetooth Audio Manager (BAM) 3.x

BT Audio has a different slug, so Home Assistant treats it as a new add-on with empty settings.

1. Write down your zone names (e.g. "Kitchen") and the Music Assistant token from the old add-on.
2. Stop and uninstall the old add-on: two snapclients cannot share one adapter.
3. Install BT Audio as above and enter the settings.
4. Your speakers are still paired and appear on the list. Use **Enable in Snapcast** with **the same zone name**,
   and Music Assistant recognises the same player.

## Background

It started with a USB Bluetooth adapter that Home Assistant could not detect because of its older kernel. Version 1
was a separate Ubuntu machine with the newest kernel that received audio from Snapcast and sent it to the speaker.
Version 2 dropped Ubuntu once the Home Assistant OS kernel supported the adapter. Version 3 moved everything into a
Home Assistant add-on, and BT Audio is its rework with its own panel, Music Assistant integration and translations.
The full history is in the [changelog](bt_audio/CHANGELOG.md).

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md): local mock server without Bluetooth hardware, tests, releases and
translations. The REST API is described in [docs/API.md](docs/API.md).

## License

[GPL-3.0](LICENSE). You may use, study, change and share BT Audio for free. If you distribute a modified version,
it must stay under the GPL-3.0 with its source code available.

Other people's software in BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).
