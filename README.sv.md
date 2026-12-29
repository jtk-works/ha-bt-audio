# BT Audio för Home Assistant

by Wojtek

[![Lägg till förrådet i Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licens: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentation](bt_audio/DOCS.md) · [Ändringar](bt_audio/CHANGELOG.md) · [Rapportera ett problem](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · **Svenska**

*Maskinöversättning av den engelska README-filen – rättelser är välkomna.*

Ett tillägg för Home Assistant som gör Bluetooth-högtalare (A2DP) till **Snapcast- / Music Assistant-spelare**.
Parkoppla en högtalare i panelen, ge den ett zonnamn, så dyker den upp i Music Assistant som en spelare, till exempel
"Kök BT". Ingen integration behöver installeras: allt körs i tillägget och dess panel i sidofältet.

![BT Audio-panelen](docs/images/panel-en.png)

## Funktioner

- **Lägg till och parkoppla högtalare i panelen**: sök, parkoppla och anslut utan SSH eller `bluetoothctl`.
- **En högtalare = en spelare** i Music Assistant (en egen snapclient per Bluetooth-adapter).
- **En volymratt**: reglaget i Music Assistant och knapparna på högtalaren hålls i synk (AVRCP Absolute Volume).
- **Högtalarknapparna styr Music Assistant**: Spela/Paus, Nästa, Föregående.
- **Musik från telefonen**: parkoppla en telefon så spelas dess musik på högtalaren i stället för Music Assistant, som
  fortsätter när telefonen slutar. Samtal stannar i telefonen.
- **Automatisk återanslutning** när högtalaren slås på, och **återupptagning** efter en omstart eller uppdatering av
  Music Assistant.
- **Högtalaren förblir på mellan låtarna**, och **två högtalare spelar synkront** när deras spelare grupperas i Music
  Assistant (med fördröjningskorrigering per högtalare).
- **Signalstyrka** för varje ansluten högtalare, i procent, i dB eller som beskrivning.
- **En adapter, en eller flera enheter**: som standard har varje adapter en högtalare, vilket ger det stabilaste
  ljudet. Du kan låta en adapter betjäna flera högtalare, eller en högtalare och en telefon. Bluetooth överför en
  begränsad mängd data, så ljudet kan då hacka.
- **En ESP32 som Bluetooth-adapter via Wi-Fi**: ett [kort på en
  laddare](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) i ett annat rum spelar på en högtalare
  där eller tar emot musiken från en telefon. BT Audio skriver dess firmware via USB och uppdaterar den via Wi-Fi.
- **Panelen på ditt språk**: följer språket i din Home Assistant-profil (15 europeiska språk, annars engelska).
- **Säkert som standard**: panelen och API:t nås bara via Home Assistant (Ingress, bakom HA-inloggningen).

## Så fungerar det

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Högtalare 1"]
  BT -- Bluetooth --> S2["Högtalare 2"]
```

Varje högtalare har sin egen spelare i Music Assistant och oftast sin egen Bluetooth-adapter. Volym och knappar
fungerar åt båda hållen. En telefon tar bara över en högtalare medan den spelar.

## Krav

| | |
|---|---|
| Home Assistant | Home Assistant OS eller Supervised (tillägg kräver Supervisor); `amd64` eller `aarch64` |
| Music Assistant | med spelarleverantören **Snapcast** (den inbyggda Snapservern räcker) |
| Bluetooth-adapter | inbyggd eller USB, som stöds av HAOS-kärnan; helst en för varje högtalare som spelar samtidigt, men en kan betjäna flera |
| Högtalare | vilken Bluetooth-högtalare som helst med A2DP; AVRCP Absolute Volume för den gemensamma volymratten |

### Testat på

| | |
|---|---|
| Dator | Dell OptiPlex 3000 med Proxmox: Home Assistant OS i en virtuell maskin som Bluetooth-adaptrarna är vidarekopplade till |
| Bluetooth-adapter | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Högtalare | JBL Go 3, JBL GO |
| Telefon | HONOR Magic6 Pro |

BT Audio byggs och startas automatiskt även på `aarch64`, till exempel för en Raspberry Pi, men ingen har ännu
bekräftat musik på en sådan dator. Om du använder en, [berätta hur det
fungerar](https://github.com/jtk-works/ha-bt-audio/issues).

## Installation

1. Klicka på knappen **Lägg till förråd** ovan, eller lägg till det för hand: Home Assistant → **Inställningar →
   Tillägg → Tilläggsbutik → ⋮ → Förråd** → klistra in `https://github.com/jtk-works/ha-bt-audio` → **Lägg till**.
   Sedan Home Assistant 2026.2 heter tillägg **Apps**.
2. Leta upp **BT Audio** i tilläggsbutiken och klicka på **Installera**. Avbildningen byggs på din enhet, så den
   första installationen tar några minuter.
3. Klicka på **Starta**, slå på **Visa i sidofältet** och öppna **BT Audio** från sidofältet.

## Music Assistant: Snapcast

BT Audio spelar det som Music Assistant skickar till sin Snapcast-server. Ställ in det en gång:

1. Öppna **Settings → Players → Player support → Add player support** i Music Assistant och välj **Snapcast**.
   Det startar Music Assistants inbyggda Snapserver. Låt **Use existing Snapserver** (under Show Advanced Settings)
   vara avstängt.
2. Inget mer behövs i Music Assistant: du behöver inte Snapweb, Snapdroid eller port 1780. Spelarna dyker upp av sig
   själva så snart BT Audio aktiverar en högtalare.

När Music Assistant körs som tillägg på samma Home Assistant stämmer BT Audios standardvärden redan med dess
Snapserver: värd `127.0.0.1`, ljudport `1704`, styrport `1705`. Om Music Assistant körs på en annan dator anger du
den datorns adress som Snapserver-värd.

## Första inställningen

1. **⚙ Inställningar → Anslutning**: kontrollera Snapservern (Music Assistants: värd `127.0.0.1`, ljudport `1704`,
   styrport `1705`) och ange en **Music Assistant-token** (Music Assistant → din användarprofil → långlivad
   åtkomsttoken).
2. **＋ Lägg till högtalare**: välj en ledig adapter, sätt högtalaren i parkopplingsläge, **Sök**, **Parkoppla**.
3. På högtalarkortet: **Aktivera i Snapcast / Music Assistant** och ange ett zonnamn, till exempel "Kök".
   Spelaren "Kök BT" dyker upp i Music Assistant.
4. Välj spelaren **Kök BT** i Music Assistant och spela något. Spela/Paus på högtalaren och volymratten fungerar nu åt
   båda hållen.

![Högtalarinställningar i BT Audio](docs/images/zone-en.png)

![BT Audio-inställningar](docs/images/settings-en.png)

Varje zon är också en numrerad enhet i Home Assistant, så dina automationer kan styra den. Det kräver tillägget
**Mosquitto broker** och integrationen **MQTT**.

![En zons entiteter i Home Assistant](docs/images/entities.png)

Volymlägen, signalstyrka, återupptagning, åtkomst från det lokala nätverket och felsökning beskrivs på fliken
**Dokumentation** i tillägget ([bt_audio/DOCS.md](bt_audio/DOCS.md), på engelska).

## Musik från telefonen

![En högtalare som spelar musik från en telefon](docs/images/phone-en.png)

1. Klicka på **＋ Lägg till telefon** i panelen och sedan på **Gör synlig (60 s)**. Utan tillgång till panelen slår du
   i stället på `switch.bt_audio_phone_pairing` i Home Assistant.
2. Öppna Bluetooth-inställningarna i telefonen och välj namnet som panelen visar.
3. Spela något. Telefonen tar över den högtalare som spelade senast; på telefonens kort kan du välja en fast
   högtalare.

Music Assistant är tystad under tiden. 2 sekunder efter att telefonen slutar tonas musiken från Music Assistant mjukt
in igen. ⚙ Inställningar → **Telefoner** ändrar tiderna eller pausar Music Assistant i stället för att tysta det.
Telefonens volymknappar flyttar samma reglage, och samtal stannar i telefonen.

Mer: [Musik från telefonen](bt_audio/DOCS.md#playing-from-a-phone) i dokumentationen (på engelska).

## En högtalare i ett annat rum: ESP32

Adaptrarna i Home Assistant-datorn når inte alla rum. En ESP32 på en telefonladdare fungerar där som ytterligare en
Bluetooth-adapter via Wi-Fi: för en högtalare, för en telefon eller för båda.

<img src="docs/images/esp-write-en.png" width="49%" alt="Skriva en ESP32 från panelen"> <img src="docs/images/adapters-en.png" width="49%" alt="Inställningar för en ESP32-adapter">

1. Ta två kort (ESP32-S3 + ESP32 eller två ESP32) och sex korta kablar för hög kvalitet, eller en enda ESP32 utan
   kablar.
2. Anslut kortet till USB på Home Assistant-datorn och klicka på ⚙ Inställningar → **Adaptrar** → **Skriv en ESP32 via
   USB**. Panelen visar kablarna för dina kort och ställer in Wi-Fi. Om kortet finns vid en annan dator, använd
   [webbsidan](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); inget behöver installeras.
3. Anslut kortet till en laddare i dess rum. Det visas bland adaptrarna med ett eget namn, till exempel ”Luna ESP32
   Wi-Fi”, och senare uppdateringar kommer via Wi-Fi.

Mer: [Adapter via Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) i dokumentationen (på engelska); provade kort och
kablar finns i [den fasta programvarans repository](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Språk

Panelen använder språket i din Home Assistant-profil. Du kan ändra det under ⚙ Inställningar → **Allmänt** → **Språk**.
Tillgängliga: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Saknas ett språk används engelska.

Engelska och polska skrivs av upphovspersonen. De andra översättningarna är maskinöversatta, så rättelser är mycket
välkomna: redigera filen i [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) och öppna en pull
request, eller öppna ett
[översättningsärende](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Hur man lägger till ett nytt språk beskrivs i [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Den här README-filen finns på samma språk. Den engelska versionen är förlagan; de andra översätts från den och ett
test kontrollerar att de följer varje ändring.

Home Assistant visar själv tilläggets beskrivning, den här dokumentationen och ändringsloggen bara på engelska:
tillägg kan inte översätta dem.

## Installationskälla och dina inställningar

Home Assistant känner igen ett tillägg på dess källa och slug (`bt_audio`):

- installerat från det här GitHub-förrådet: `<hash>_bt_audio` (hashen kommer från förrådets URL);
- kopierat för hand till utdelningen `/addons`: `local_bt_audio`.

Uppdateringar från samma källa behåller dina högtalare och inställningar. **Att byta källa** (lokal ↔ GitHub)
installerar ett separat tillägg med tomma inställningar. Parkopplingarna finns kvar, eftersom de ligger i värdens
Bluetooth-stack. Ange i så fall inställningarna igen och använd **Aktivera i Snapcast** med **samma zonnamn**:
snapclienten får samma id och Music Assistant känner igen samma spelare. Båda kopiorna kan vara installerade, men
bara en får köras åt gången (de delar port 8765 och adaptrarna).

## Byta från Bluetooth Audio Manager (BAM) 3.x

BT Audio har en annan slug, så Home Assistant behandlar det som ett nytt tillägg med tomma inställningar.

1. Skriv upp dina zonnamn (t.ex. "Kök") och Music Assistant-token från det gamla tillägget.
2. Stoppa och avinstallera det gamla tillägget: två snapclienter kan inte dela en adapter.
3. Installera BT Audio enligt ovan och ange inställningarna.
4. Dina högtalare är fortfarande parkopplade och syns i listan. Använd **Aktivera i Snapcast** med **samma zonnamn**,
   så känner Music Assistant igen samma spelare.

## Bakgrund

Det började med en USB-Bluetooth-adapter som Home Assistant inte kunde upptäcka på grund av sin äldre kärna. Version 1
var en separat Ubuntu-dator med den senaste kärnan som tog emot ljud från Snapcast och skickade det till högtalaren.
Version 2 slopade Ubuntu när kärnan i Home Assistant OS fick stöd för adaptern. Version 3 flyttade allt till ett
tillägg för Home Assistant, och BT Audio är en omarbetning av det med egen panel, Music Assistant-koppling och
översättningar. Hela historiken finns i [ändringsloggen](bt_audio/CHANGELOG.md).

## Utveckling

Se [CONTRIBUTING.md](CONTRIBUTING.md): lokal simulerad server utan Bluetooth-hårdvara, tester, versioner och
översättningar. REST-API:t beskrivs i [docs/API.md](docs/API.md).

## Licens

[GPL-3.0](LICENSE). Du får använda, studera, ändra och dela BT Audio gratis. Om du sprider en ändrad version måste
den förbli under GPL-3.0 med källkoden tillgänglig.

Andras programvara i BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
