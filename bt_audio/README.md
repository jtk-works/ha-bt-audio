# BT Audio

Play Music Assistant, or your phone, on ordinary Bluetooth speakers.

![The BT Audio panel](https://raw.githubusercontent.com/jtk-works/ha-bt-audio/main/docs/images/panel-en.png)

## About

BT Audio pairs Bluetooth (A2DP) speakers with Home Assistant and shows each of them in Music Assistant as a player, such
as "Kitchen BT". You do everything in its own panel: no YAML, no SSH, no custom integration.

- **One volume.** The Music Assistant slider and the buttons on the speaker move together. Play/Pause, Next and Previous
  on the speaker work too.
- **Music from a phone.** Pair a phone and start the music there: it takes over the speaker, and Music Assistant continues
  when it stops.
- **Speakers in other rooms.** An ESP32 on a phone charger works as a Bluetooth adapter over Wi-Fi.
- **It comes back by itself** after a speaker was switched off, and after a restart of Music Assistant.
- **Zones as Home Assistant entities** for dashboards and automations.
- **The panel in 15 languages**, only behind the Home Assistant login.

## What you need

- Music Assistant with the **Snapcast** player provider; its built-in Snapserver is enough.
- A Bluetooth adapter, built in or on USB. One adapter for each speaker that plays at the same time gives the steadiest
  sound. One adapter can also serve several speakers, or a speaker and a phone. That is your choice: Bluetooth carries a
  limited amount of data, so the sound may then cut out.

## Getting started

1. **Start** BT Audio, switch on **Show in sidebar** and open its panel.
2. ⚙ Settings → **Connection**: enter a Music Assistant token.
3. **＋ Add speaker**, pair it, and give it a zone name.

All settings are in the panel under ⚙; the **Configuration** tab stays empty. The **Documentation** tab explains every step
and helps when something does not work.

## Help

Something is wrong, or you have an idea? [Open an issue on GitHub](https://github.com/jtk-works/ha-bt-audio/issues/new/choose).
The source code is there too, under the GPL-3.0 license.
