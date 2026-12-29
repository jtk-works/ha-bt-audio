# BT Audio für Home Assistant

by Wojtek

[![Repository zu Home Assistant hinzufügen](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Lizenz: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentation](bt_audio/DOCS.md) · [Änderungen](bt_audio/CHANGELOG.md) · [Problem melden](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · **Deutsch** · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Maschinelle Übersetzung des englischen README – Korrekturen sind willkommen.*

Ein Home-Assistant-Add-on, das Bluetooth-Lautsprecher (A2DP) zu **Snapcast-/Music-Assistant-Playern** macht.
Koppele einen Lautsprecher im Panel, gib ihm einen Zonennamen, und er erscheint in Music Assistant als Player,
zum Beispiel „Küche BT“. Es muss keine Integration installiert werden: Alles läuft im Add-on und seinem Panel in der
Seitenleiste.

![BT Audio Panel](docs/images/panel-en.png)

## Funktionen

- **Lautsprecher im Panel hinzufügen und koppeln**: suchen, koppeln und verbinden ohne SSH oder `bluetoothctl`.
- **Ein Lautsprecher = ein Player** in Music Assistant (ein eigener Snapclient pro Bluetooth-Adapter).
- **Ein Lautstärkeregler**: Der Schieberegler in Music Assistant und die Tasten am Lautsprecher bleiben synchron
  (AVRCP Absolute Volume).
- **Lautsprechertasten steuern Music Assistant**: Play/Pause, Weiter, Zurück.
- **Musik vom Telefon**: Kopple ein Telefon, und seine Musik läuft auf dem Lautsprecher anstelle von Music Assistant,
  das weiterspielt, wenn das Telefon aufhört. Anrufe bleiben auf dem Telefon.
- **Automatisches Verbinden**, sobald der Lautsprecher eingeschaltet wird, und **Fortsetzen** nach einem Neustart
  oder Update von Music Assistant.
- **Der Lautsprecher bleibt zwischen den Titeln an**, und **zwei Lautsprecher spielen synchron**, wenn ihre Player in
  Music Assistant gruppiert sind (mit Latenzausgleich pro Lautsprecher).
- **Signalstärke** jedes verbundenen Lautsprechers in Prozent, in dB oder als Beschreibung.
- **Ein Adapter, ein oder mehrere Geräte**: Standardmäßig hat jeder Adapter einen Lautsprecher, das ergibt den
  stabilsten Ton. Ein Adapter kann auf Wunsch auch mehrere Lautsprecher bedienen, oder einen Lautsprecher und ein
  Telefon. Bluetooth überträgt nur eine begrenzte Datenmenge, dann kann der Ton aussetzen.
- **Ein ESP32 als Bluetooth-Adapter über WLAN**: Ein [Board am
  Ladegerät](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) in einem anderen Raum spielt auf einem
  Lautsprecher dort oder nimmt die Musik eines Telefons entgegen. BT Audio schreibt die Firmware über USB und
  aktualisiert sie über WLAN.
- **Panel in deiner Sprache**: folgt der Sprache deines Home-Assistant-Profils (15 europäische Sprachen, sonst
  Englisch).
- **Standardmäßig sicher**: Panel und API sind nur über Home Assistant erreichbar (Ingress, hinter der HA-Anmeldung).

## So funktioniert es

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Lautsprecher 1"]
  BT -- Bluetooth --> S2["Lautsprecher 2"]
```

Jeder Lautsprecher hat seinen eigenen Player in Music Assistant und meist auch seinen eigenen Bluetooth-Adapter.
Lautstärke und Tasten wirken in beide Richtungen. Ein Telefon übernimmt einen Lautsprecher nur, solange es spielt.

## Voraussetzungen

| | |
|---|---|
| Home Assistant | Home Assistant OS oder Supervised (Add-ons brauchen den Supervisor); `amd64` oder `aarch64` |
| Music Assistant | mit dem Player-Anbieter **Snapcast** (der eingebaute Snapserver genügt) |
| Bluetooth-Adapter | eingebaut oder USB, vom HAOS-Kernel unterstützt; am besten einer pro gleichzeitig spielendem Lautsprecher, einer kann aber auch mehrere bedienen |
| Lautsprecher | jeder Bluetooth-Lautsprecher mit A2DP; AVRCP Absolute Volume für den gemeinsamen Lautstärkeregler |

### Getestet mit

| | |
|---|---|
| Computer | Dell OptiPlex 3000 mit Proxmox: Home Assistant OS in einer virtuellen Maschine, Bluetooth-Adapter durchgereicht |
| Bluetooth-Adapter | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Lautsprecher | JBL Go 3, JBL GO |
| Telefon | HONOR Magic6 Pro |

BT Audio wird automatisch auch auf `aarch64` gebaut und gestartet, zum Beispiel für einen Raspberry Pi, aber Musik auf
einem solchen Computer hat noch niemand bestätigt. Wenn du einen verwendest, [schreib bitte, wie es
läuft](https://github.com/jtk-works/ha-bt-audio/issues).

## Installation

1. Klicke oben auf **Repository hinzufügen** oder füge es von Hand hinzu: Home Assistant → **Einstellungen →
   Add-ons → Add-on Store → ⋮ → Repositories** → `https://github.com/jtk-works/ha-bt-audio` einfügen → **Hinzufügen**.
   Seit Home Assistant 2026.2 heißen Add-ons **Apps**.
2. Suche **BT Audio** im Add-on Store und klicke auf **Installieren**. Das Image wird auf deinem Gerät gebaut, die
   erste Installation dauert daher einige Minuten.
3. Klicke auf **Starten**, aktiviere **In der Seitenleiste anzeigen** und öffne **BT Audio** in der Seitenleiste.

## Music Assistant: Snapcast

BT Audio spielt, was Music Assistant an seinen Snapcast-Server sendet. Das richtest du einmal ein:

1. Öffne in Music Assistant **Settings → Players → Player support → Add player support** und wähle **Snapcast**.
   Damit startet der eingebaute Snapserver von Music Assistant. Lass **Use existing Snapserver** (unter Show
   Advanced Settings) ausgeschaltet.
2. Mehr ist in Music Assistant nicht nötig: Snapweb, Snapdroid und Port 1780 brauchst du nicht. Die Player erscheinen
   von selbst, sobald BT Audio einen Lautsprecher aktiviert.

Läuft Music Assistant als Add-on auf demselben Home Assistant, passen die Standardwerte von BT Audio bereits zu
seinem Snapserver: Host `127.0.0.1`, Audio-Port `1704`, Steuerport `1705`. Läuft Music Assistant auf einem anderen
Rechner, trage dessen Adresse als Snapserver-Host ein.

## Erste Einrichtung

1. **⚙ Einstellungen → Verbindung**: Prüfe den Snapserver (Snapserver von Music Assistant: Host `127.0.0.1`, Audio-Port
   `1704`, Steuerport `1705`) und trage ein **Music-Assistant-Token** ein (Music Assistant → dein Benutzerprofil →
   langlebiges Zugriffstoken).
2. **＋ Lautsprecher hinzufügen**: Wähle einen freien Adapter, versetze den Lautsprecher in den Kopplungsmodus,
   **Suchen**, **Koppeln**.
3. Auf der Lautsprecherkarte: **In Snapcast / Music Assistant aktivieren** und einen Zonennamen angeben, zum Beispiel
   „Küche“. Der Player „Küche BT“ erscheint in Music Assistant.
4. Wähle in Music Assistant den Player **Küche BT** und spiele etwas ab. Play/Pause am Lautsprecher und der
   Lautstärkeregler funktionieren jetzt in beide Richtungen.

![Lautsprecher-Einstellungen in BT Audio](docs/images/zone-en.png)

![BT Audio Einstellungen](docs/images/settings-en.png)

Jede Zone ist auch ein nummeriertes Gerät in Home Assistant, sodass Automationen sie steuern können. Dafür braucht es
das Add-on **Mosquitto broker** und die Integration **MQTT**.

![Entitäten einer Zone in Home Assistant](docs/images/entities.png)

Lautstärkemodi, Signalstärke, Fortsetzen, Zugriff aus dem lokalen Netzwerk und Fehlerbehebung stehen im Tab
**Dokumentation** des Add-ons ([bt_audio/DOCS.md](bt_audio/DOCS.md), auf Englisch).

## Musik vom Telefon

![Ein Lautsprecher spielt Musik vom Telefon](docs/images/phone-en.png)

1. Klicke im Panel auf **＋ Telefon hinzufügen** und dann auf **Sichtbar machen (60 s)**. Ohne Zugang zum Panel schalte
   stattdessen `switch.bt_audio_phone_pairing` in Home Assistant ein.
2. Öffne die Bluetooth-Einstellungen des Telefons und wähle den Namen, den das Panel anzeigt.
3. Spiele etwas ab. Das Telefon übernimmt den Lautsprecher, der zuletzt gespielt hat; auf der Karte des Telefons
   kannst du einen festen wählen.

Music Assistant ist währenddessen stummgeschaltet. 2 Sekunden nachdem das Telefon aufhört, wird die Musik von Music
Assistant sanft wieder eingeblendet. ⚙ Einstellungen → **Telefone** ändert diese Zeiten oder pausiert Music Assistant,
statt es stummzuschalten. Die Lautstärketasten des Telefons bewegen denselben Regler, und Anrufe bleiben auf dem
Telefon.

Mehr dazu: [Musik vom Telefon](bt_audio/DOCS.md#playing-from-a-phone) in der Dokumentation (auf Englisch).

## Ein Lautsprecher in einem anderen Raum: ESP32

Die Adapter des Home-Assistant-Computers erreichen nicht jeden Raum. Ein ESP32 am Handy-Ladegerät arbeitet dort als
weiterer Bluetooth-Adapter über WLAN: für einen Lautsprecher, für ein Telefon oder für beides.

<img src="docs/images/esp-write-en.png" width="49%" alt="Ein ESP32 im Panel beschreiben"> <img src="docs/images/adapters-en.png" width="49%" alt="Einstellungen eines ESP32-Adapters">

1. Nimm zwei Platinen (ESP32-S3 + ESP32 oder zwei ESP32) und sechs kurze Kabel für hohe Qualität, oder ein einzelnes
   ESP32 ohne Kabel.
2. Stecke die Platine in einen USB-Anschluss des Home-Assistant-Computers und klicke auf ⚙ Einstellungen → **Adapter**
   → **ESP32 über USB beschreiben**. Das Panel zeigt die Verkabelung für deine Platinen und richtet das WLAN ein. Ist
   die Platine an einem anderen Computer, nimm die
   [Webseite](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); installiert werden muss nichts.
3. Stecke die Platine in ihrem Raum an ein Ladegerät. Sie erscheint unter den Adaptern mit eigenem Namen, zum Beispiel
   „Luna ESP32 Wi-Fi“, und spätere Updates kommen über WLAN.

Mehr dazu: [Adapter über WLAN](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) in der Dokumentation (auf Englisch);
getestete Platinen und die Verkabelung stehen im [Repository der
Firmware](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Sprachen

Das Panel verwendet die Sprache deines Home-Assistant-Profils. Du kannst sie in ⚙ Einstellungen → **Allgemein** →
**Sprache**
ändern. Verfügbar: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski,
Português, Română, Slovenčina, Suomi, Svenska. Fehlt eine Sprache, wird Englisch verwendet.

Englisch und Polnisch schreibt der Autor. Die anderen Übersetzungen sind maschinell erstellt, Korrekturen sind also
sehr willkommen: Bearbeite die Datei in [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) und
öffne einen Pull Request oder ein
[Übersetzungs-Issue](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Wie man eine neue Sprache hinzufügt, steht in [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Dieses README gibt es in denselben Sprachen. Maßgeblich ist die englische Fassung; die anderen werden daraus
übersetzt, und ein Test prüft, dass sie jeder Änderung folgen.

Home Assistant selbst zeigt die Beschreibung des Add-ons, diese Dokumentation und das Changelog nur auf Englisch:
Add-ons können dafür keine Übersetzungen liefern.

## Installationsquelle und deine Einstellungen

Home Assistant erkennt ein Add-on an seiner Quelle und seinem Slug (`bt_audio`):

- aus diesem GitHub-Repository installiert: `<hash>_bt_audio` (der Hash stammt aus der Repository-URL);
- von Hand in die Freigabe `/addons` kopiert: `local_bt_audio`.

Updates aus derselben Quelle behalten deine Lautsprecher und Einstellungen. **Ein Wechsel der Quelle** (lokal ↔
GitHub) installiert ein separates Add-on mit leeren Einstellungen. Die Kopplungen bleiben, weil sie im
Bluetooth-Stack des Hosts liegen. Gib in diesem Fall die Einstellungen erneut ein und nutze **In Snapcast aktivieren**
mit **demselben Zonennamen**: Der Snapclient bekommt dieselbe ID, und Music Assistant erkennt denselben Player. Beide
Kopien können installiert sein, aber nur eine darf laufen (sie teilen sich Port 8765 und die Adapter).

## Umstieg von Bluetooth Audio Manager (BAM) 3.x

BT Audio hat einen anderen Slug, daher behandelt Home Assistant es als neues Add-on mit leeren Einstellungen.

1. Notiere deine Zonennamen (z. B. „Küche“) und das Music-Assistant-Token aus dem alten Add-on.
2. Stoppe und deinstalliere das alte Add-on: Zwei Snapclients können sich keinen Adapter teilen.
3. Installiere BT Audio wie oben beschrieben und gib die Einstellungen ein.
4. Deine Lautsprecher sind weiterhin gekoppelt und stehen in der Liste. Nutze **In Snapcast aktivieren** mit
   **demselben Zonennamen**, und Music Assistant erkennt denselben Player.

## Hintergrund

Alles begann mit einem USB-Bluetooth-Adapter, den Home Assistant wegen seines älteren Kernels nicht erkannte.
Version 1 war ein separater Ubuntu-Rechner mit dem neuesten Kernel, der Audio von Snapcast empfing und an den
Lautsprecher schickte. Version 2 verzichtete auf Ubuntu, als der Kernel von Home Assistant OS den Adapter
unterstützte. Version 3 brachte alles in ein Home-Assistant-Add-on, und BT Audio ist dessen Überarbeitung mit eigenem
Panel, Music-Assistant-Anbindung und Übersetzungen. Die ganze Geschichte steht im
[Changelog](bt_audio/CHANGELOG.md).

## Entwicklung

Siehe [CONTRIBUTING.md](CONTRIBUTING.md): lokaler Mock-Server ohne Bluetooth-Hardware, Tests, Releases und
Übersetzungen. Die REST-API ist in [docs/API.md](docs/API.md) beschrieben.

## Lizenz

[GPL-3.0](LICENSE). Du darfst BT Audio kostenlos nutzen, untersuchen, ändern und weitergeben. Wenn du eine geänderte
Version verbreitest, muss sie unter der GPL-3.0 bleiben und ihr Quellcode verfügbar sein.

Fremde Software in BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
