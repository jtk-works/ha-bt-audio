# BT Audio pentru Home Assistant

by Wojtek

[![Adaugă depozitul în Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licență: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Documentație](bt_audio/DOCS.md) · [Modificări](bt_audio/CHANGELOG.md) · [Raportați o problemă](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · **Română** · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Traducere automată a README-ului în engleză – corecturile sunt binevenite.*

Un supliment Home Assistant care transformă boxele Bluetooth (A2DP) în **playere Snapcast / Music Assistant**.
Asociați o boxă din panou, dați-i un nume de zonă și va apărea în Music Assistant ca player, de exemplu
„Bucătărie BT”. Nu trebuie instalată nicio integrare: totul rulează în supliment și în panoul său din bara laterală.

![Panoul BT Audio](docs/images/panel-en.png)

## Funcții

- **Adăugarea și asocierea boxelor din panou**: căutare, asociere și conectare fără SSH sau `bluetoothctl`.
- **O boxă = un player** în Music Assistant (câte un snapclient separat pentru fiecare adaptor Bluetooth).
- **Un singur buton de volum**: glisorul din Music Assistant și butoanele boxei rămân sincronizate
  (AVRCP Absolute Volume).
- **Butoanele boxei controlează Music Assistant**: Redare/Pauză, Următorul, Anteriorul.
- **Muzică de pe telefon**: asociați un telefon și muzica lui se aude în boxă în loc de Music Assistant, care continuă
  când telefonul se oprește. Apelurile rămân pe telefon.
- **Reconectare automată** când boxa este pornită și **reluare** după o repornire sau o actualizare a Music Assistant.
- **Boxa rămâne pornită între melodii**, iar **două boxe cântă sincronizat** când playerele lor sunt grupate în Music
  Assistant (cu corecție de latență pentru fiecare boxă).
- **Puterea semnalului** pentru fiecare boxă conectată, în procente, în dB sau ca descriere.
- **Un adaptor, unul sau mai multe dispozitive**: implicit, fiecare adaptor deservește o boxă, ceea ce dă cel mai
  stabil sunet. Un adaptor poate deservi și mai multe boxe, sau o boxă și un telefon. Bluetooth transmite o cantitate
  limitată de date, așa că sunetul se poate întrerupe.
- **Un ESP32 ca adaptor Bluetooth prin Wi-Fi**: o [placă alimentată de la un
  încărcător](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) în altă cameră redă pe o boxă de acolo
  sau primește muzica de la un telefon. BT Audio îi scrie firmware-ul prin USB și îl actualizează prin Wi-Fi.
- **Panou în limba dumneavoastră**: urmează limba profilului Home Assistant (15 limbi europene, altfel engleza).
- **Sigur în mod implicit**: panoul și API-ul sunt servite doar prin Home Assistant (Ingress, în spatele autentificării
  HA).

## Cum funcționează

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Boxă 1"]
  BT -- Bluetooth --> S2["Boxă 2"]
```

Fiecare boxă are propriul player în Music Assistant și, de obicei, propriul adaptor Bluetooth. Volumul și butoanele
funcționează în ambele sensuri. Un telefon preia o boxă doar cât timp redă.

## Cerințe

| | |
|---|---|
| Home Assistant | Home Assistant OS sau Supervised (suplimentele au nevoie de Supervisor); `amd64` sau `aarch64` |
| Music Assistant | cu furnizorul de playere **Snapcast** (Snapserverul integrat este suficient) |
| Adaptor Bluetooth | integrat sau USB, suportat de nucleul HAOS; cel mai bine câte unul pentru fiecare boxă care cântă simultan, dar unul poate deservi mai multe |
| Boxă | orice boxă Bluetooth cu A2DP; AVRCP Absolute Volume pentru butonul de volum comun |

### Testat pe

| | |
|---|---|
| Calculator | Dell OptiPlex 3000 cu Proxmox: Home Assistant OS într-o mașină virtuală căreia îi sunt transmise adaptoarele Bluetooth |
| Adaptor Bluetooth | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Boxă | JBL Go 3, JBL GO |
| Telefon | HONOR Magic6 Pro |

BT Audio este construit și pornit automat și pe `aarch64`, de exemplu pentru un Raspberry Pi, dar nimeni nu a
confirmat încă muzica pe un astfel de calculator. Dacă folosiți unul, [spuneți cum
funcționează](https://github.com/jtk-works/ha-bt-audio/issues).

## Instalare

1. Faceți clic pe butonul **Adaugă depozit** de mai sus sau adăugați-l manual: Home Assistant → **Setări →
   Suplimente → Magazin de suplimente → ⋮ → Depozite** → lipiți `https://github.com/jtk-works/ha-bt-audio` →
   **Adaugă**.
   Începând cu Home Assistant 2026.2, suplimentele se numesc **Apps** (aplicații).
2. Găsiți **BT Audio** în magazinul de suplimente și faceți clic pe **Instalează**. Imaginea se construiește pe
   dispozitivul dumneavoastră, așa că prima instalare durează câteva minute.
3. Faceți clic pe **Pornește**, activați **Afișează în bara laterală** și deschideți **BT Audio** din bara laterală.

## Music Assistant: Snapcast

BT Audio redă ceea ce Music Assistant trimite serverului său Snapcast. Configurați asta o singură dată:

1. În Music Assistant deschideți **Settings → Players → Player support → Add player support** și alegeți
   **Snapcast**. Astfel pornește Snapserverul integrat al Music Assistant. Lăsați **Use existing Snapserver** (sub Show
   Advanced Settings) dezactivat.
2. Nu mai este nevoie de nimic în Music Assistant: nu aveți nevoie de Snapweb, Snapdroid sau portul 1780. Playerele
   apar singure imediat ce BT Audio activează o boxă.

Când Music Assistant rulează ca supliment pe același Home Assistant, valorile implicite ale BT Audio se potrivesc deja
cu Snapserverul său: gazdă `127.0.0.1`, port audio `1704`, port de control `1705`. Dacă Music Assistant rulează pe
alt calculator, introduceți adresa acestuia ca gazdă a Snapserverului.

## Prima configurare

1. **⚙ Setări → Conexiune**: verificați Snapserverul (cel al Music Assistant: gazdă `127.0.0.1`, port audio `1704`, port
   de control `1705`) și introduceți un **token Music Assistant** (Music Assistant → profilul de utilizator → token de
   acces de lungă durată).
2. **＋ Adaugă boxă**: alegeți un adaptor liber, puneți boxa în modul de asociere, **Caută**, **Asociază**.
3. Pe cardul boxei: **Activează în Snapcast / Music Assistant** și indicați un nume de zonă, de exemplu „Bucătărie”.
   Playerul „Bucătărie BT” apare în Music Assistant.
4. În Music Assistant alegeți playerul **Bucătărie BT** și porniți ceva. Redare/Pauză de pe boxă și butonul de volum
   funcționează acum în ambele sensuri.

![Setările boxei în BT Audio](docs/images/zone-en.png)

![Setările BT Audio](docs/images/settings-en.png)

Fiecare zonă este și un dispozitiv numerotat în Home Assistant, așa că o poți controla din automatizări. Ai nevoie de
suplimentul **Mosquitto broker** și de integrarea **MQTT**.

![Entitățile unei zone în Home Assistant](docs/images/entities.png)

Modurile de volum, puterea semnalului, reluarea, accesul din rețeaua locală și depanarea sunt descrise în fila
**Documentație** a suplimentului ([bt_audio/DOCS.md](bt_audio/DOCS.md), în engleză).

## Muzică de pe telefon

![O boxă care redă muzică de pe un telefon](docs/images/phone-en.png)

1. Apăsați **＋ Adaugă telefon** în panou, apoi **Fă vizibil (60 s)**. Fără acces la panou, porniți în schimb
   `switch.bt_audio_phone_pairing` în Home Assistant.
2. Deschideți setările Bluetooth ale telefonului și alegeți numele afișat în panou.
3. Porniți muzica. Telefonul preia boxa care a cântat ultima; pe cardul telefonului puteți alege una fixă.

Între timp, sunetul din Music Assistant este oprit. La 2 secunde după ce telefonul se oprește, muzica din Music
Assistant revine treptat. ⚙ Setări → **Telefoane** schimbă acești timpi sau pune Music Assistant pe pauză în loc să îi
oprească sunetul. Butoanele de volum ale telefonului mișcă același cursor, iar apelurile rămân pe telefon.

Mai multe: [Muzică de pe telefon](bt_audio/DOCS.md#playing-from-a-phone) în documentație (în engleză).

## O boxă în altă cameră: ESP32

Adaptoarele calculatorului cu Home Assistant nu ajung în fiecare cameră. Un ESP32 pe un încărcător de telefon
funcționează acolo ca un adaptor Bluetooth în plus, prin Wi-Fi: pentru o boxă, pentru un telefon sau pentru ambele.

<img src="docs/images/esp-write-en.png" width="49%" alt="Scrierea unui ESP32 din panou"> <img src="docs/images/adapters-en.png" width="49%" alt="Setările unui adaptor ESP32">

1. Luați două plăci (ESP32-S3 + ESP32 sau două ESP32) și șase fire scurte pentru calitate înaltă, sau un singur ESP32
   fără fire.
2. Conectați placa la USB-ul calculatorului cu Home Assistant și faceți clic pe ⚙ Setări → **Adaptoare** → **Scrie un
   ESP32 prin USB**. Panoul arată firele pentru plăcile dumneavoastră și configurează Wi-Fi. Dacă placa este lângă alt
   calculator, folosiți [pagina web](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); nu trebuie
   instalat nimic.
3. Conectați placa la un încărcător în camera ei. Apare printre adaptoare cu un nume propriu, de exemplu „Luna ESP32
   Wi-Fi”, iar actualizările ulterioare vin prin Wi-Fi.

Mai multe: [Adaptor prin Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) în documentație (în engleză); plăcile
testate și firele sunt în [depozitul firmware-ului](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Limbi

Panoul folosește limba profilului dumneavoastră Home Assistant. O puteți schimba în ⚙ Setări → **General** → **Limbă**.
Disponibile: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Dacă o limbă lipsește, se folosește engleza.

Engleza și poloneza sunt scrise de autor. Celelalte traduceri sunt automate, așa că corecturile sunt foarte binevenite:
editați fișierul din [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) și deschideți un pull
request sau deschideți o
[sesizare de traducere](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Adăugarea unei limbi noi este descrisă în [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Acest README este disponibil în aceleași limbi. Versiunea în engleză este cea de referință; celelalte sunt traduse
din ea, iar un test verifică dacă urmează fiecare modificare.

Home Assistant însuși afișează descrierea suplimentului, această documentație și jurnalul de modificări doar în
engleză: suplimentele nu le pot traduce.

## Sursa instalării și setările dumneavoastră

Home Assistant recunoaște un supliment după sursa și slugul său (`bt_audio`):

- instalat din acest depozit GitHub: `<hash>_bt_audio` (hash-ul provine din URL-ul depozitului);
- copiat manual în partajarea `/addons`: `local_bt_audio`.

Actualizările din aceeași sursă păstrează boxele și setările. **Schimbarea sursei** (local ↔ GitHub) instalează un
supliment separat cu setări goale. Asocierile rămân, pentru că sunt păstrate în stiva Bluetooth a gazdei. În acest
caz introduceți din nou setările și folosiți **Activează în Snapcast** cu **același nume de zonă**: snapclientul
primește același id, iar Music Assistant recunoaște același player. Ambele copii pot fi instalate, dar doar una poate
rula la un moment dat (folosesc același port 8765 și aceleași adaptoare).

## Trecerea de la Bluetooth Audio Manager (BAM) 3.x

BT Audio are alt slug, așa că Home Assistant îl tratează ca pe un supliment nou, cu setări goale.

1. Notați numele zonelor (de ex. „Bucătărie”) și tokenul Music Assistant din vechiul supliment.
2. Opriți și dezinstalați vechiul supliment: doi snapclienți nu pot folosi același adaptor.
3. Instalați BT Audio ca mai sus și introduceți setările.
4. Boxele sunt în continuare asociate și apar în listă. Folosiți **Activează în Snapcast** cu **același nume de zonă**,
   iar Music Assistant va recunoaște același player.

## Istoric

Totul a început cu un adaptor Bluetooth USB pe care Home Assistant nu îl detecta din cauza nucleului mai vechi.
Versiunea 1 a fost un calculator Ubuntu separat, cu cel mai nou nucleu, care primea sunetul de la Snapcast și îl
trimitea boxei. Versiunea 2 a renunțat la Ubuntu când nucleul Home Assistant OS a început să suporte adaptorul.
Versiunea 3 a mutat totul într-un supliment Home Assistant, iar BT Audio este reproiectarea lui, cu panou propriu,
integrare cu Music Assistant și traduceri. Istoricul complet se află în
[jurnalul de modificări](bt_audio/CHANGELOG.md).

## Dezvoltare

Consultați [CONTRIBUTING.md](CONTRIBUTING.md): server local simulat fără hardware Bluetooth, teste, versiuni și
traduceri. API-ul REST este descris în [docs/API.md](docs/API.md).

## Licență

[GPL-3.0](LICENSE). Puteți folosi, studia, modifica și distribui BT Audio gratuit. Dacă distribuiți o versiune
modificată, aceasta trebuie să rămână sub GPL-3.0, cu codul sursă disponibil.

Software al altora în BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
