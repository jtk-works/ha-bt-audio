# BT Audio voor Home Assistant

by Wojtek

[![Repository toevoegen aan Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licentie: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Documentatie](bt_audio/DOCS.md) · [Wijzigingen](bt_audio/CHANGELOG.md) · [Probleem melden](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · **Nederlands** ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Machinevertaling van de Engelse README – correcties zijn welkom.*

Een Home Assistant-add-on die Bluetooth-speakers (A2DP) omzet in **Snapcast- / Music Assistant-spelers**.
Koppel een speaker vanuit het paneel, geef hem een zonenaam en hij verschijnt in Music Assistant als speler,
bijvoorbeeld "Keuken BT". Er hoeft geen integratie geïnstalleerd te worden: alles draait in de add-on en het paneel
in de zijbalk.

![BT Audio-paneel](docs/images/panel-en.png)

## Functies

- **Speakers toevoegen en koppelen vanuit het paneel**: zoeken, koppelen en verbinden zonder SSH of `bluetoothctl`.
- **Eén speaker = één speler** in Music Assistant (een eigen snapclient per Bluetooth-adapter).
- **Eén volumeknop**: de schuifregelaar in Music Assistant en de knoppen op de speaker blijven gelijk
  (AVRCP Absolute Volume).
- **Speakerknoppen bedienen Music Assistant**: Afspelen/Pauze, Volgende, Vorige.
- **Muziek van je telefoon**: koppel een telefoon en zijn muziek speelt op de speaker in plaats van Music Assistant,
  dat verdergaat als de telefoon stopt. Gesprekken blijven op de telefoon.
- **Automatisch opnieuw verbinden** zodra de speaker aangaat, en **hervatten** na een herstart of update van Music
  Assistant.
- **De speaker blijft aan tussen nummers**, en **twee speakers spelen synchroon** als hun spelers in Music Assistant
  gegroepeerd zijn (met vertragingscorrectie per speaker).
- **Signaalsterkte** van elke verbonden speaker, als percentage, in dB of als omschrijving.
- **Eén adapter, één of meer apparaten**: standaard heeft elke adapter één speaker, dat geeft het stabielste geluid.
  Je kunt één adapter ook meerdere speakers laten bedienen, of een speaker en een telefoon. Bluetooth verwerkt een
  beperkte hoeveelheid gegevens, dus dan kan het geluid haperen.
- **Een ESP32 als Bluetooth-adapter via wifi**: een [bordje aan een
  oplader](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) in een andere kamer speelt op een speaker
  daar of ontvangt de muziek van een telefoon. BT Audio schrijft de firmware via USB en werkt die bij via wifi.
- **Paneel in jouw taal**: volgt de taal van je Home Assistant-profiel (15 Europese talen, anders Engels).
- **Standaard veilig**: paneel en API zijn alleen bereikbaar via Home Assistant (Ingress, achter de HA-login).

## Zo werkt het

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefoon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Speaker 1"]
  BT -- Bluetooth --> S2["Speaker 2"]
```

Elke speaker heeft zijn eigen speler in Music Assistant en meestal zijn eigen Bluetooth-adapter. Volume en knoppen
werken in beide richtingen. Een telefoon neemt een speaker alleen over zolang hij speelt.

## Vereisten

| | |
|---|---|
| Home Assistant | Home Assistant OS of Supervised (add-ons hebben de Supervisor nodig); `amd64` of `aarch64` |
| Music Assistant | met de spelerprovider **Snapcast** (de ingebouwde Snapserver volstaat) |
| Bluetooth-adapter | ingebouwd of USB, ondersteund door de HAOS-kernel; het liefst één per speaker die tegelijk speelt, maar één kan er meerdere bedienen |
| Speaker | elke Bluetooth-speaker met A2DP; AVRCP Absolute Volume voor de gedeelde volumeknop |

### Getest op

| | |
|---|---|
| Computer | Dell OptiPlex 3000 met Proxmox: Home Assistant OS in een virtuele machine waaraan de Bluetooth-adapters zijn doorgegeven |
| Bluetooth-adapter | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Speaker | JBL Go 3, JBL GO |
| Telefoon | HONOR Magic6 Pro |

BT Audio wordt ook op `aarch64` automatisch gebouwd en gestart, bijvoorbeeld voor een Raspberry Pi, maar niemand heeft
muziek op zo'n computer al bevestigd. Gebruik je er een, [laat dan weten hoe het
werkt](https://github.com/jtk-works/ha-bt-audio/issues).

## Installatie

1. Klik hierboven op **Repository toevoegen**, of voeg hem met de hand toe: Home Assistant → **Instellingen →
   Add-ons → Add-on winkel → ⋮ → Repositories** → plak `https://github.com/jtk-works/ha-bt-audio` → **Toevoegen**.
   Sinds Home Assistant 2026.2 heten add-ons **Apps**.
2. Zoek **BT Audio** in de add-on winkel en klik op **Installeren**. De image wordt op je apparaat gebouwd, dus de
   eerste installatie duurt een paar minuten.
3. Klik op **Starten**, zet **Weergeven in zijbalk** aan en open **BT Audio** vanuit de zijbalk.

## Music Assistant: Snapcast

BT Audio speelt af wat Music Assistant naar zijn Snapcast-server stuurt. Stel dat één keer in:

1. Open in Music Assistant **Settings → Players → Player support → Add player support** en kies **Snapcast**.
   Daarmee start de ingebouwde Snapserver van Music Assistant. Laat **Use existing Snapserver** (onder Show Advanced
   Settings) uit staan.
2. Meer is in Music Assistant niet nodig: Snapweb, Snapdroid en poort 1780 heb je niet nodig. De spelers verschijnen
   vanzelf zodra BT Audio een speaker inschakelt.

Draait Music Assistant als add-on op dezelfde Home Assistant, dan passen de standaardwaarden van BT Audio al bij zijn
Snapserver: host `127.0.0.1`, audiopoort `1704`, besturingspoort `1705`. Draait Music Assistant op een andere
machine, vul dan het adres van die machine in als Snapserver-host.

## Eerste configuratie

1. **⚙ Instellingen → Verbinding**: controleer de Snapserver (die van Music Assistant: host `127.0.0.1`, audiopoort
   `1704`, besturingspoort `1705`) en vul een **Music Assistant-token** in (Music Assistant → je gebruikersprofiel →
   langlevend toegangstoken).
2. **＋ Speaker toevoegen**: kies een vrije adapter, zet de speaker in koppelmodus, **Zoeken**, **Koppelen**.
3. Op de speakerkaart: **Inschakelen in Snapcast / Music Assistant** en geef een zonenaam op, bijvoorbeeld "Keuken".
   De speler "Keuken BT" verschijnt in Music Assistant.
4. Kies in Music Assistant de speler **Keuken BT** en speel iets af. Afspelen/Pauze op de speaker en de volumeknop
   werken nu in beide richtingen.

![Luidsprekerinstellingen in BT Audio](docs/images/zone-en.png)

![BT Audio-instellingen](docs/images/settings-en.png)

Elke zone is ook een genummerd apparaat in Home Assistant, zodat je automatiseringen haar kunnen bedienen. Hiervoor zijn
de add-on **Mosquitto broker** en de integratie **MQTT** nodig.

![Entiteiten van een zone in Home Assistant](docs/images/entities.png)

Volumemodi, signaalsterkte, hervatten, toegang vanaf het lokale netwerk en probleemoplossing staan op het tabblad
**Documentatie** van de add-on ([bt_audio/DOCS.md](bt_audio/DOCS.md), in het Engels).

## Muziek van je telefoon

![Een speaker die muziek van een telefoon speelt](docs/images/phone-en.png)

1. Klik in het paneel op **＋ Telefoon toevoegen** en daarna op **Zichtbaar maken (60 s)**. Geen toegang tot het
   paneel? Zet dan `switch.bt_audio_phone_pairing` aan in Home Assistant.
2. Open de Bluetooth-instellingen op de telefoon en kies de naam die het paneel toont.
3. Speel iets af. De telefoon neemt de speaker over die het laatst speelde; op de kaart van de telefoon kun je een
   vaste speaker kiezen.

Music Assistant is ondertussen gedempt. 2 seconden nadat de telefoon stopt, komt de muziek van Music Assistant
geleidelijk terug. ⚙ Instellingen → **Telefoons** wijzigt deze tijden of pauzeert Music Assistant in plaats van het te
dempen. De volumeknoppen van de telefoon bewegen dezelfde schuifregelaar, en gesprekken blijven op de telefoon.

Meer: [Muziek van je telefoon](bt_audio/DOCS.md#playing-from-a-phone) in de documentatie (in het Engels).

## Een speaker in een andere kamer: ESP32

De adapters van de Home Assistant-computer bereiken niet elke kamer. Een ESP32 op een telefoonlader werkt daar als
extra Bluetooth-adapter via wifi: voor een speaker, voor een telefoon of voor allebei.

<img src="docs/images/esp-write-en.png" width="49%" alt="Een ESP32 schrijven vanuit het paneel"> <img src="docs/images/adapters-en.png" width="49%" alt="Instellingen van een ESP32-adapter">

1. Neem twee printplaten (ESP32-S3 + ESP32, of twee ESP32) en zes korte draden voor hoge kwaliteit, of één ESP32
   zonder draden.
2. Steek de printplaat in een USB-poort van de Home Assistant-computer en klik op ⚙ Instellingen → **Adapters** →
   **Een ESP32 via USB schrijven**. Het paneel toont de bedrading voor jouw printplaten en stelt de wifi in. Zit de
   printplaat aan een andere computer, gebruik dan de
   [webpagina](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); je hoeft niets te installeren.
3. Steek de printplaat in haar kamer in een lader. Ze verschijnt bij de adapters met een eigen naam, bijvoorbeeld
   "Luna ESP32 Wi-Fi", en latere updates komen via wifi.

Meer: [Adapter via wifi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) in de documentatie (in het Engels); geteste
printplaten en de bedrading staan in de
[firmware-repository](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Talen

Het paneel gebruikt de taal van je Home Assistant-profiel. Je kunt die wijzigen in ⚙ Instellingen → **Algemeen** →
**Taal**.
Beschikbaar: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Ontbreekt een taal, dan wordt Engels gebruikt.

Engels en Pools schrijft de auteur. De andere vertalingen zijn machinaal gemaakt, dus correcties zijn zeer welkom:
bewerk het bestand in [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) en open een pull request,
of open een [vertaal-issue](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Hoe je een nieuwe taal toevoegt, staat in [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Deze README is in dezelfde talen beschikbaar. De Engelse versie is leidend; de andere worden daaruit vertaald en een
test controleert dat ze elke wijziging volgen.

Home Assistant zelf toont de beschrijving van de add-on, deze documentatie en de changelog alleen in het Engels:
add-ons kunnen die niet vertalen.

## Installatiebron en je instellingen

Home Assistant herkent een add-on aan zijn bron en zijn slug (`bt_audio`):

- geïnstalleerd vanuit deze GitHub-repository: `<hash>_bt_audio` (de hash komt van de repository-URL);
- met de hand gekopieerd naar de share `/addons`: `local_bt_audio`.

Updates uit dezelfde bron behouden je speakers en instellingen. **Van bron wisselen** (lokaal ↔ GitHub) installeert
een aparte add-on met lege instellingen. De koppelingen blijven, want die staan in de Bluetooth-stack van de host.
Vul in dat geval de instellingen opnieuw in en gebruik **Inschakelen in Snapcast** met **dezelfde zonenaam**: de
snapclient krijgt dezelfde id en Music Assistant herkent dezelfde speler. Beide kopieën kunnen geïnstalleerd zijn,
maar er mag er maar één draaien (ze delen poort 8765 en de adapters).

## Overstappen van Bluetooth Audio Manager (BAM) 3.x

BT Audio heeft een andere slug, dus Home Assistant behandelt het als een nieuwe add-on met lege instellingen.

1. Noteer je zonenamen (bijv. "Keuken") en het Music Assistant-token uit de oude add-on.
2. Stop en verwijder de oude add-on: twee snapclients kunnen geen adapter delen.
3. Installeer BT Audio zoals hierboven en vul de instellingen in.
4. Je speakers zijn nog gekoppeld en staan in de lijst. Gebruik **Inschakelen in Snapcast** met **dezelfde
   zonenaam**, en Music Assistant herkent dezelfde speler.

## Achtergrond

Het begon met een USB-Bluetooth-adapter die Home Assistant door zijn oudere kernel niet herkende. Versie 1 was een
aparte Ubuntu-machine met de nieuwste kernel die audio van Snapcast ontving en naar de speaker stuurde. Versie 2 liet
Ubuntu vallen toen de kernel van Home Assistant OS de adapter ondersteunde. Versie 3 bracht alles onder in een Home
Assistant-add-on, en BT Audio is daarvan de herziening met een eigen paneel, koppeling met Music Assistant en
vertalingen. De volledige geschiedenis staat in de [changelog](bt_audio/CHANGELOG.md).

## Ontwikkeling

Zie [CONTRIBUTING.md](CONTRIBUTING.md): lokale mockserver zonder Bluetooth-hardware, tests, releases en vertalingen.
De REST-API staat beschreven in [docs/API.md](docs/API.md).

## Licentie

[GPL-3.0](LICENSE). Je mag BT Audio gratis gebruiken, bestuderen, aanpassen en delen. Verspreid je een aangepaste
versie, dan moet die onder de GPL-3.0 blijven met de broncode beschikbaar.

Software van anderen in BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
