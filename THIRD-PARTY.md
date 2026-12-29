# Other people's software in BT Audio

BT Audio is by Wojtek (jtk-works) and free under the [GPL-3.0](LICENSE). Its code is its own; it uses the software below.
Home Assistant builds the add-on on your computer from the [Dockerfile](bt_audio/Dockerfile) and gets each program from its
authors, unchanged and with its license.

| Software | For | License |
|---|---|---|
| [Snapcast](https://github.com/snapcast/snapcast) (snapclient) by Johannes Pohl | the music from Music Assistant | GPL-3.0 |
| [Debian](https://www.debian.org) with PulseAudio tools, ALSA tools and plugins, Python | the base of the add-on | LGPL-2.1+, GPL-2.0+, PSF and others, in `/usr/share/doc` |
| [FastAPI](https://github.com/fastapi/fastapi), [Pydantic](https://github.com/pydantic/pydantic) | the API of the panel | MIT |
| [Uvicorn](https://github.com/Kludex/uvicorn) | the web server | BSD-3-Clause |
| [dbus-next](https://github.com/altdesktop/python-dbus-next) | BlueZ | MIT |
| [aiohttp](https://github.com/aio-libs/aiohttp) | Music Assistant, GitHub | Apache-2.0 and MIT |
| [aiomqtt](https://github.com/empicano/aiomqtt) | entities in Home Assistant | BSD-3-Clause |
| [esptool](https://github.com/espressif/esptool) by Espressif and contributors | writes an ESP32 over USB, as a program of its own | GPL-2.0-or-later |

They bring further packages with licenses of the same kinds. BT Audio also talks to [BlueZ](http://www.bluez.org),
[Music Assistant](https://www.music-assistant.io) and Snapserver, which are not a part of it.

The firmware of the ESP32 boards is a [project of its own](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter), with
its own list.
