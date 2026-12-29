# BT Audio til Home Assistant

by Wojtek

[![Tilføj depotet til Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licens: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentation](bt_audio/DOCS.md) · [Ændringer](bt_audio/CHANGELOG.md) · [Rapportér et problem](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · **Dansk** · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Maskinoversættelse af den engelske README – rettelser er velkomne.*

En tilføjelse til Home Assistant, der gør Bluetooth-højttalere (A2DP) til **Snapcast- / Music Assistant-afspillere**.
Par en højttaler fra panelet, giv den et zonenavn, og den dukker op i Music Assistant som en afspiller, for eksempel
"Køkken BT". Der skal ikke installeres nogen integration: alt kører i tilføjelsen og dens panel i sidepanelet.

![BT Audio-panelet](docs/images/panel-en.png)

## Funktioner

- **Tilføj og par højttalere fra panelet**: søg, par og forbind uden SSH eller `bluetoothctl`.
- **Én højttaler = én afspiller** i Music Assistant (en separat snapclient pr. Bluetooth-adapter).
- **Én lydstyrkeknap**: skyderen i Music Assistant og knapperne på højttaleren holdes synkroniseret
  (AVRCP Absolute Volume).
- **Højttalerens knapper styrer Music Assistant**: Afspil/Pause, Næste, Forrige.
- **Musik fra telefonen**: par en telefon, så afspilles dens musik på højttaleren i stedet for Music Assistant, som
  fortsætter, når telefonen stopper. Opkald bliver på telefonen.
- **Automatisk genforbindelse**, når højttaleren tændes, og **genoptagelse** efter en genstart eller opdatering af
  Music Assistant.
- **Højttaleren forbliver tændt mellem numrene**, og **to højttalere spiller synkront**, når deres afspillere
  grupperes i Music Assistant (med forsinkelseskorrektion pr. højttaler).
- **Signalstyrke** for hver forbundet højttaler, i procent, i dB eller som beskrivelse.
- **Én adapter, én eller flere enheder**: som standard har hver adapter én højttaler, og det giver den mest stabile
  lyd. Du kan lade én adapter betjene flere højttalere, eller en højttaler og en telefon. Bluetooth overfører en
  begrænset mængde data, så lyden kan da falde ud.
- **En ESP32 som Bluetooth-adapter over Wi-Fi**: et [kort på en
  oplader](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) i et andet rum spiller på en højttaler
  dér eller modtager musikken fra en telefon. BT Audio skriver firmwaren via USB og opdaterer den over Wi-Fi.
- **Panelet på dit sprog**: følger sproget i din Home Assistant-profil (15 europæiske sprog, ellers engelsk).
- **Sikkert som standard**: panelet og API'et kan kun nås via Home Assistant (Ingress, bag HA-login).

## Sådan virker det

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Højttaler 1"]
  BT -- Bluetooth --> S2["Højttaler 2"]
```

Hver højttaler har sin egen afspiller i Music Assistant og som regel sin egen Bluetooth-adapter. Lydstyrke og knapper
virker begge veje. En telefon overtager kun en højttaler, mens den spiller.

## Krav

| | |
|---|---|
| Home Assistant | Home Assistant OS eller Supervised (tilføjelser kræver Supervisor); `amd64` eller `aarch64` |
| Music Assistant | med afspillerudbyderen **Snapcast** (den indbyggede Snapserver er nok) |
| Bluetooth-adapter | indbygget eller USB, understøttet af HAOS-kernen; helst én for hver højttaler, der spiller samtidig, men én kan betjene flere |
| Højttaler | enhver Bluetooth-højttaler med A2DP; AVRCP Absolute Volume til den fælles lydstyrkeknap |

### Testet på

| | |
|---|---|
| Computer | Dell OptiPlex 3000 med Proxmox: Home Assistant OS i en virtuel maskine, som Bluetooth-adapterne er videregivet til |
| Bluetooth-adapter | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Højttaler | JBL Go 3, JBL GO |
| Telefon | HONOR Magic6 Pro |

BT Audio bygges og startes også automatisk på `aarch64`, f.eks. til en Raspberry Pi, men ingen har endnu bekræftet
musik på sådan en computer. Bruger du en, så [fortæl, hvordan det
virker](https://github.com/jtk-works/ha-bt-audio/issues).

## Installation

1. Klik på knappen **Tilføj depot** ovenfor, eller tilføj det manuelt: Home Assistant → **Indstillinger →
   Tilføjelser → Tilføjelsesbutik → ⋮ → Depoter** → indsæt `https://github.com/jtk-works/ha-bt-audio` → **Tilføj**.
   Siden Home Assistant 2026.2 hedder tilføjelser **Apps**.
2. Find **BT Audio** i tilføjelsesbutikken, og klik på **Installer**. Billedet bygges på din enhed, så den første
   installation tager et par minutter.
3. Klik på **Start**, slå **Vis i sidepanel** til, og åbn **BT Audio** fra sidepanelet.

## Music Assistant: Snapcast

BT Audio afspiller det, Music Assistant sender til sin Snapcast-server. Sæt det op én gang:

1. Åbn **Settings → Players → Player support → Add player support** i Music Assistant, og vælg **Snapcast**.
   Det starter Music Assistants indbyggede Snapserver. Lad **Use existing Snapserver** (under Show Advanced Settings)
   være slået fra.
2. Der skal ikke mere til i Music Assistant: du behøver ikke Snapweb, Snapdroid eller port 1780. Afspillerne dukker
   selv op, så snart BT Audio aktiverer en højttaler.

Når Music Assistant kører som tilføjelse på samme Home Assistant, passer BT Audios standardværdier allerede til dens
Snapserver: vært `127.0.0.1`, lydport `1704`, kontrolport `1705`. Kører Music Assistant på en anden maskine, så
angiv den maskines adresse som Snapserver-vært.

## Første opsætning

1. **⚙ Indstillinger → Forbindelse**: tjek Snapserveren (Music Assistants: vært `127.0.0.1`, lydport `1704`, kontrolport
   `1705`), og angiv et **Music Assistant-token** (Music Assistant → din brugerprofil → langtidsgyldigt adgangstoken).
2. **＋ Tilføj højttaler**: vælg en ledig adapter, sæt højttaleren i parringstilstand, **Søg**, **Par**.
3. På højttalerkortet: **Aktivér i Snapcast / Music Assistant**, og angiv et zonenavn, for eksempel "Køkken".
   Afspilleren "Køkken BT" dukker op i Music Assistant.
4. Vælg afspilleren **Køkken BT** i Music Assistant, og afspil noget. Afspil/Pause på højttaleren og lydstyrkeknappen
   virker nu begge veje.

![Højttalerindstillinger i BT Audio](docs/images/zone-en.png)

![BT Audio-indstillinger](docs/images/settings-en.png)

Hver zone er også en nummereret enhed i Home Assistant, så dine automatiseringer kan styre den. Det kræver tilføjelsen
**Mosquitto broker** og integrationen **MQTT**.

![Zonens entiteter i Home Assistant](docs/images/entities.png)

Lydstyrketilstande, signalstyrke, genoptagelse, adgang fra det lokale netværk og fejlfinding er beskrevet på
fanen **Dokumentation** i tilføjelsen ([bt_audio/DOCS.md](bt_audio/DOCS.md), på engelsk).

## Musik fra telefonen

![En højttaler, der spiller musik fra en telefon](docs/images/phone-en.png)

1. Klik på **＋ Tilføj telefon** i panelet og derefter på **Gør synlig (60 s)**. Uden adgang til panelet kan du i
   stedet slå `switch.bt_audio_phone_pairing` til i Home Assistant.
2. Åbn Bluetooth-indstillingerne på telefonen, og vælg det navn, som panelet viser.
3. Afspil noget. Telefonen overtager den højttaler, der spillede sidst; på telefonens kort kan du vælge en fast
   højttaler.

Music Assistant er imens slået på lydløs. 2 sekunder efter at telefonen stopper, toner musikken fra Music Assistant
blødt ind igen. ⚙ Indstillinger → **Telefoner** ændrer tiderne eller sætter Music Assistant på pause i stedet for
lydløs. Telefonens lydstyrkeknapper flytter den samme skyder, og opkald bliver på telefonen.

Mere: [Musik fra telefonen](bt_audio/DOCS.md#playing-from-a-phone) i dokumentationen (på engelsk).

## En højttaler i et andet rum: ESP32

Adapterne i Home Assistant-computeren når ikke alle rum. En ESP32 på en telefonoplader fungerer dér som endnu en
Bluetooth-adapter via Wi-Fi: til en højttaler, til en telefon eller til begge.

<img src="docs/images/esp-write-en.png" width="49%" alt="Skrivning af en ESP32 fra panelet"> <img src="docs/images/adapters-en.png" width="49%" alt="Indstillinger for en ESP32-adapter">

1. Tag to printkort (ESP32-S3 + ESP32 eller to ESP32) og seks korte ledninger for høj kvalitet, eller en enkelt ESP32
   uden ledninger.
2. Sæt printkortet i USB på Home Assistant-computeren, og klik på ⚙ Indstillinger → **Adaptere** → **Skriv en ESP32
   via USB**. Panelet viser ledningerne til dine printkort og sætter Wi-Fi op. Er printkortet ved en anden computer,
   så brug [websiden](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); intet skal installeres.
3. Sæt printkortet i en oplader i dets rum. Det vises blandt adapterne med sit eget navn, for eksempel "Luna ESP32
   Wi-Fi", og senere opdateringer kommer via Wi-Fi.

Mere: [Adapter via Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) i dokumentationen (på engelsk); afprøvede
printkort og ledninger findes i [firmwarens
repository](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Sprog

Panelet bruger sproget i din Home Assistant-profil. Du kan ændre det under ⚙ Indstillinger → **Generelt** → **Sprog**.
Tilgængelige: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Mangler et sprog, bruges engelsk.

Engelsk og polsk skrives af forfatteren. De øvrige oversættelser er maskinoversatte, så rettelser er meget velkomne:
rediger filen i [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n), og åbn en pull request, eller
opret et [oversættelses-issue](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Hvordan man tilføjer et nyt sprog, står i [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Denne README findes på de samme sprog. Den engelske version er forlægget; de andre oversættes fra den, og en test
kontrollerer, at de følger hver ændring.

Home Assistant viser selv tilføjelsens beskrivelse, denne dokumentation og ændringsloggen kun på engelsk:
tilføjelser kan ikke oversætte dem.

## Installationskilde og dine indstillinger

Home Assistant genkender en tilføjelse på dens kilde og slug (`bt_audio`):

- installeret fra dette GitHub-depot: `<hash>_bt_audio` (hashen kommer fra depotets URL);
- kopieret manuelt til delingen `/addons`: `local_bt_audio`.

Opdateringer fra samme kilde bevarer dine højttalere og indstillinger. **At skifte kilde** (lokal ↔ GitHub)
installerer en separat tilføjelse med tomme indstillinger. Parringerne bliver, fordi de ligger i værtens
Bluetooth-stak. Angiv i så fald indstillingerne igen, og brug **Aktivér i Snapcast** med **det samme zonenavn**:
snapclienten får det samme id, og Music Assistant genkender den samme afspiller. Begge kopier kan være installeret,
men kun én må køre ad gangen (de deler port 8765 og adapterne).

## Skift fra Bluetooth Audio Manager (BAM) 3.x

BT Audio har en anden slug, så Home Assistant behandler den som en ny tilføjelse med tomme indstillinger.

1. Skriv dine zonenavne ned (f.eks. "Køkken") og Music Assistant-tokenet fra den gamle tilføjelse.
2. Stop og afinstaller den gamle tilføjelse: to snapclienter kan ikke dele en adapter.
3. Installer BT Audio som ovenfor, og angiv indstillingerne.
4. Dine højttalere er stadig parret og står på listen. Brug **Aktivér i Snapcast** med **det samme zonenavn**,
   så genkender Music Assistant den samme afspiller.

## Baggrund

Det begyndte med en USB-Bluetooth-adapter, som Home Assistant ikke kunne finde på grund af sin ældre kerne. Version 1
var en separat Ubuntu-maskine med den nyeste kerne, der modtog lyd fra Snapcast og sendte den til højttaleren.
Version 2 droppede Ubuntu, da kernen i Home Assistant OS fik understøttelse af adapteren. Version 3 flyttede det hele
ind i en Home Assistant-tilføjelse, og BT Audio er en omarbejdning af den med eget panel, Music Assistant-integration
og oversættelser. Hele historikken står i [ændringsloggen](bt_audio/CHANGELOG.md).

## Udvikling

Se [CONTRIBUTING.md](CONTRIBUTING.md): lokal simuleret server uden Bluetooth-hardware, test, udgivelser og
oversættelser. REST-API'et er beskrevet i [docs/API.md](docs/API.md).

## Licens

[GPL-3.0](LICENSE). Du må bruge, studere, ændre og dele BT Audio gratis. Hvis du distribuerer en ændret version, skal
den forblive under GPL-3.0 med kildekoden tilgængelig.

Andres software i BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
