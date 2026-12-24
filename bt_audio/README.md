# BT Audio

Bluetooth (A2DP) speakers as Snapcast / Music Assistant players.

- Add and pair speakers from the panel (**＋ Add speaker**).
- Each speaker is its own snapclient and its own Music Assistant player, e.g. "Kitchen BT".
- One volume knob: the Music Assistant slider ↔ the speaker buttons (AVRCP Absolute Volume).
- Play/Pause/Next on the speaker control Music Assistant.
- Pair a phone (**＋ Add phone**) and its music plays on the speaker in place of Music Assistant.
- Automatic reconnect, and resume after a Music Assistant restart.
- The panel follows your Home Assistant language (15 European languages).

**Requires** Music Assistant with the Snapcast provider and one Bluetooth adapter per speaker that plays at the
same time.

After installing: **Start**, enable **Show in sidebar**, open **BT Audio**. Settings (Snapserver, Music Assistant
token, reconnect) are in the panel under ⚙, not in the Configuration tab. Setup steps and troubleshooting are in the
**Documentation** tab.
