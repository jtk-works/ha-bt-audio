# BT Audio Home Assistantille

by Wojtek

[![Lisää repositorio Home Assistantiin](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Lisenssi: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentaatio](bt_audio/DOCS.md) · [Muutokset](bt_audio/CHANGELOG.md) · [Ilmoita ongelmasta](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
**Suomi** · [Svenska](README.sv.md)

*Englanninkielisen README-tiedoston konekäännös – korjaukset ovat tervetulleita.*

Home Assistant -lisäosa, joka tekee Bluetooth-kaiuttimista (A2DP) **Snapcast- / Music Assistant -soittimia**.
Parita kaiutin paneelista, anna sille vyöhykkeen nimi, niin se näkyy Music Assistantissa soittimena, esimerkiksi
"Keittiö BT". Mitään integraatiota ei tarvitse asentaa: kaikki toimii lisäosassa ja sen sivupalkin paneelissa.

![BT Audio -paneeli](docs/images/panel-en.png)

## Ominaisuudet

- **Kaiuttimien lisääminen ja paritus paneelista**: etsi, parita ja yhdistä ilman SSH:ta tai `bluetoothctl`-komentoa.
- **Yksi kaiutin = yksi soitin** Music Assistantissa (oma snapclient jokaiselle Bluetooth-sovittimelle).
- **Yksi äänenvoimakkuuden säädin**: Music Assistantin liukusäädin ja kaiuttimen painikkeet pysyvät tahdissa
  (AVRCP Absolute Volume).
- **Kaiuttimen painikkeet ohjaavat Music Assistantia**: Toista/Tauko, Seuraava, Edellinen.
- **Musiikkia puhelimesta**: muodosta puhelimen kanssa laitepari, niin sen musiikki soi kaiuttimessa Music Assistantin
  sijaan, ja Music Assistant jatkaa, kun puhelin lopettaa. Puhelut pysyvät puhelimessa.
- **Automaattinen uudelleenyhdistys**, kun kaiutin kytketään päälle, ja **toiston jatkaminen** Music Assistantin
  uudelleenkäynnistyksen tai päivityksen jälkeen.
- **Kaiutin pysyy päällä kappaleiden välissä**, ja **kaksi kaiutinta soi tahdissa**, kun niiden soittimet ryhmitetään
  Music Assistantissa (viiveen korjaus kaiutinkohtaisesti).
- **Signaalin voimakkuus** jokaiselle yhdistetylle kaiuttimelle prosentteina, desibeleinä (dB) tai sanallisesti.
- **Yksi sovitin, yksi tai useampi laite**: oletuksena jokaisella sovittimella on yksi kaiutin, jolloin ääni on
  vakain. Yksi sovitin voi halutessasi palvella myös useaa kaiutinta tai kaiutinta ja puhelinta. Bluetooth siirtää
  rajallisen määrän dataa, joten ääni voi silloin pätkiä.
- **ESP32 Bluetooth-sovittimena Wi-Fin kautta**: [laturiin kytketty
  kortti](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) toisessa huoneessa soittaa siellä olevaan
  kaiuttimeen tai vastaanottaa musiikin puhelimesta. BT Audio kirjoittaa laiteohjelmiston USB:n kautta ja päivittää
  sen Wi-Fin kautta.
- **Paneeli omalla kielelläsi**: seuraa Home Assistant -profiilisi kieltä (15 eurooppalaista kieltä, muuten
  englanti).
- **Oletuksena turvallinen**: paneeli ja API ovat käytettävissä vain Home Assistantin kautta (Ingress, HA-kirjautumisen
  takana).

## Näin se toimii

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Puhelin"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Kaiutin 1"]
  BT -- Bluetooth --> S2["Kaiutin 2"]
```

Jokaisella kaiuttimella on oma soitin Music Assistantissa ja yleensä myös oma Bluetooth-sovitin. Äänenvoimakkuus ja
painikkeet toimivat molempiin suuntiin. Puhelin ottaa kaiuttimen käyttöönsä vain soittaessaan.

## Vaatimukset

| | |
|---|---|
| Home Assistant | Home Assistant OS tai Supervised (lisäosat tarvitsevat Supervisorin); `amd64` tai `aarch64` |
| Music Assistant | **Snapcast**-soitintarjoajan kanssa (sisäänrakennettu Snapserver riittää) |
| Bluetooth-sovitin | sisäinen tai USB, HAOS-ytimen tukema; mieluiten yksi jokaista samanaikaisesti soivaa kaiutinta kohden, mutta yksi voi palvella useaa |
| Kaiutin | mikä tahansa Bluetooth-kaiutin, jossa on A2DP; yhteiseen äänenvoimakkuuden säätimeen AVRCP Absolute Volume |

### Testattu laitteilla

| | |
|---|---|
| Tietokone | Dell OptiPlex 3000 ja Proxmox: Home Assistant OS virtuaalikoneessa, johon Bluetooth-sovittimet on liitetty |
| Bluetooth-sovitin | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Kaiutin | JBL Go 3, JBL GO |
| Puhelin | HONOR Magic6 Pro |

BT Audio rakennetaan ja käynnistetään automaattisesti myös `aarch64`-alustalla, esimerkiksi Raspberry Pi:lle, mutta
kukaan ei ole vielä vahvistanut musiikin toimivan sellaisella tietokoneella. Jos käytät sellaista, [kerro, miten se
toimii](https://github.com/jtk-works/ha-bt-audio/issues).

## Asennus

1. Napsauta yllä olevaa **Lisää repositorio** -painiketta tai lisää se käsin: Home Assistant → **Asetukset →
   Lisäosat → Lisäosakauppa → ⋮ → Repositoriot** → liitä `https://github.com/jtk-works/ha-bt-audio` → **Lisää**.
   Home Assistant 2026.2:sta alkaen lisäosien nimi on **Apps** (sovellukset).
2. Etsi **BT Audio** lisäosakaupasta ja napsauta **Asenna**. Levykuva rakennetaan laitteellasi, joten ensimmäinen
   asennus kestää muutaman minuutin.
3. Napsauta **Käynnistä**, ota käyttöön **Näytä sivupalkissa** ja avaa **BT Audio** sivupalkista.

## Music Assistant: Snapcast

BT Audio toistaa sen, mitä Music Assistant lähettää Snapcast-palvelimelleen. Määritä se kerran:

1. Avaa Music Assistantissa **Settings → Players → Player support → Add player support** ja valitse **Snapcast**.
   Tämä käynnistää Music Assistantin sisäänrakennetun Snapserverin. Jätä **Use existing Snapserver** (kohdassa Show
   Advanced Settings) pois päältä.
2. Music Assistantissa ei tarvita muuta: et tarvitse Snapwebiä, Snapdroidia etkä porttia 1780. Soittimet ilmestyvät
   itsestään heti, kun BT Audio ottaa kaiuttimen käyttöön.

Kun Music Assistant toimii lisäosana samassa Home Assistantissa, BT Audion oletusarvot vastaavat jo sen Snapserveriä:
isäntä `127.0.0.1`, ääniportti `1704`, ohjausportti `1705`. Jos Music Assistant toimii toisella koneella, anna sen
koneen osoite Snapserverin isännäksi.

## Ensimmäinen määritys

1. **⚙ Asetukset → Yhteys**: tarkista Snapserver (Music Assistantin oma: isäntä `127.0.0.1`, ääniportti `1704`,
   ohjausportti `1705`) ja anna **Music Assistant -tunnus** (Music Assistant → käyttäjäprofiilisi → pitkäikäinen
   käyttötunnus).
2. **＋ Lisää kaiutin**: valitse vapaa sovitin, aseta kaiutin paritustilaan, **Etsi**, **Parita**.
3. Kaiuttimen kortilla: **Ota käyttöön Snapcastissa / Music Assistantissa** ja anna vyöhykkeen nimi, esimerkiksi
   "Keittiö". Soitin "Keittiö BT" ilmestyy Music Assistantiin.
4. Valitse Music Assistantissa soitin **Keittiö BT** ja toista jotain. Toista/Tauko kaiuttimesta ja äänenvoimakkuuden
   säädin toimivat nyt molempiin suuntiin.

![Kaiuttimen asetukset BT Audiossa](docs/images/zone-en.png)

![BT Audion asetukset](docs/images/settings-en.png)

Jokainen vyöhyke on myös numeroitu laite Home Assistantissa, joten voit ohjata sitä automaatioilla. Tähän tarvitaan
**Mosquitto broker** -lisäosa ja **MQTT**-integraatio.

![Vyöhykkeen entiteetit Home Assistantissa](docs/images/entities.png)

Äänenvoimakkuustilat, signaalin voimakkuus, toiston jatkaminen, käyttö lähiverkosta ja vianmääritys on kuvattu
lisäosan **Dokumentaatio**-välilehdellä ([bt_audio/DOCS.md](bt_audio/DOCS.md), englanniksi).

## Musiikkia puhelimesta

![Kaiutin soittaa musiikkia puhelimesta](docs/images/phone-en.png)

1. Napsauta paneelissa **＋ Lisää puhelin** ja sitten **Tee näkyväksi (60 s)**. Jos paneeliin ei ole pääsyä, kytke sen
   sijaan `switch.bt_audio_phone_pairing` päälle Home Assistantissa.
2. Avaa puhelimen Bluetooth-asetukset ja valitse paneelissa näkyvä nimi.
3. Soita jotain. Puhelin ottaa käyttöönsä viimeksi soineen kaiuttimen; puhelimen kortilta voi valita kiinteän
   kaiuttimen.

Music Assistant on sillä välin mykistetty. 2 sekuntia sen jälkeen, kun puhelin lopettaa, Music Assistantin musiikki
palaa pehmeästi voimistuen. ⚙ Asetukset → **Puhelimet** muuttaa aikoja tai keskeyttää Music Assistantin mykistämisen
sijaan. Puhelimen äänenvoimakkuuspainikkeet liikuttavat samaa liukusäädintä, ja puhelut pysyvät puhelimessa.

Lisää: [Musiikkia puhelimesta](bt_audio/DOCS.md#playing-from-a-phone) dokumentaatiossa (englanniksi).

## Kaiutin toisessa huoneessa: ESP32

Home Assistant -tietokoneen sovittimet eivät yllä jokaiseen huoneeseen. Puhelimen laturiin kytketty ESP32 toimii
siellä yhtenä Bluetooth-sovittimena lisää Wi-Fin kautta: kaiuttimelle, puhelimelle tai molemmille.

<img src="docs/images/esp-write-en.png" width="49%" alt="ESP32:n kirjoittaminen paneelista"> <img src="docs/images/adapters-en.png" width="49%" alt="ESP32-sovittimen asetukset">

1. Ota kaksi korttia (ESP32-S3 + ESP32 tai kaksi ESP32:ta) ja kuusi lyhyttä johtoa, kun haluat korkean laadun, tai
   yksi ESP32 ilman johtoja.
2. Kytke kortti Home Assistant -tietokoneen USB-porttiin ja napsauta ⚙ Asetukset → **Sovittimet** → **Kirjoita ESP32
   USB:n kautta**. Paneeli näyttää korttiesi johdotuksen ja määrittää Wi-Fin. Jos kortti on toisen tietokoneen luona,
   käytä [verkkosivua](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); mitään ei tarvitse asentaa.
3. Kytke kortti laturiin omassa huoneessaan. Se näkyy sovittimien joukossa omalla nimellään, esimerkiksi ”Luna ESP32
   Wi-Fi”, ja myöhemmät päivitykset tulevat Wi-Fin kautta.

Lisää: [Sovitin Wi-Fin kautta](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) dokumentaatiossa (englanniksi); kokeillut
kortit ja johdotus ovat [laiteohjelmiston
repositoriossa](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Kielet

Paneeli käyttää Home Assistant -profiilisi kieltä. Voit vaihtaa sen kohdassa ⚙ Asetukset → **Yleiset** → **Kieli**.
Saatavilla: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Jos kieli puuttuu, käytetään englantia.

Englannin- ja puolankieliset tekstit kirjoittaa tekijä. Muut käännökset ovat konekäännöksiä, joten korjaukset ovat
hyvin tervetulleita: muokkaa tiedostoa kansiossa
[static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) ja avaa pull request, tai avaa
[käännösilmoitus](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Uuden kielen lisääminen on kuvattu tiedostossa [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Tämä README on saatavilla samoilla kielillä. Englanninkielinen versio on lähdeteksti; muut käännetään siitä, ja testi
tarkistaa, että ne seuraavat jokaista muutosta.

Home Assistant itse näyttää lisäosan kuvauksen, tämän dokumentaation ja muutoslokin vain englanniksi: lisäosat eivät
voi kääntää niitä.

## Asennuslähde ja asetuksesi

Home Assistant tunnistaa lisäosan sen lähteestä ja slugista (`bt_audio`):

- asennettu tästä GitHub-repositoriosta: `<hash>_bt_audio` (hash muodostetaan repositorion URL-osoitteesta);
- kopioitu käsin `/addons`-jakoon: `local_bt_audio`.

Saman lähteen päivitykset säilyttävät kaiuttimesi ja asetuksesi. **Lähteen vaihtaminen** (paikallinen ↔ GitHub)
asentaa erillisen lisäosan tyhjillä asetuksilla. Paritukset säilyvät, koska ne ovat isäntäkoneen
Bluetooth-pinossa. Anna siinä tapauksessa asetukset uudelleen ja käytä **Ota käyttöön Snapcastissa** -toimintoa
**samalla vyöhykkeen nimellä**: snapclient saa saman tunnisteen ja Music Assistant tunnistaa saman soittimen.
Molemmat kopiot voivat olla asennettuina, mutta vain yksi saa olla käynnissä kerrallaan (ne jakavat portin 8765 ja
sovittimet).

## Siirtyminen Bluetooth Audio Managerista (BAM) 3.x

BT Audiolla on eri slug, joten Home Assistant käsittelee sitä uutena lisäosana tyhjillä asetuksilla.

1. Kirjoita muistiin vyöhykkeiden nimet (esim. "Keittiö") ja vanhan lisäosan Music Assistant -tunnus.
2. Pysäytä vanha lisäosa ja poista se: kaksi snapclientia ei voi jakaa yhtä sovitinta.
3. Asenna BT Audio yllä kuvatulla tavalla ja anna asetukset.
4. Kaiuttimesi ovat yhä paritettuina ja näkyvät luettelossa. Käytä **Ota käyttöön Snapcastissa** -toimintoa **samalla
   vyöhykkeen nimellä**, niin Music Assistant tunnistaa saman soittimen.

## Tausta

Kaikki alkoi USB-Bluetooth-sovittimesta, jota Home Assistant ei tunnistanut vanhemman ytimensä vuoksi. Versio 1 oli
erillinen Ubuntu-kone uusimmalla ytimellä, joka vastaanotti äänen Snapcastista ja lähetti sen kaiuttimeen. Versio 2
luopui Ubuntusta, kun Home Assistant OS:n ydin alkoi tukea sovitinta. Versio 3 siirsi kaiken Home Assistant
-lisäosaan, ja BT Audio on sen uudistettu versio, jossa on oma paneeli, Music Assistant -liitäntä ja käännökset. Koko
historia on [muutoslokissa](bt_audio/CHANGELOG.md).

## Kehitys

Katso [CONTRIBUTING.md](CONTRIBUTING.md): paikallinen simuloitu palvelin ilman Bluetooth-laitteistoa, testit,
julkaisut ja käännökset. REST-API on kuvattu tiedostossa [docs/API.md](docs/API.md).

## Lisenssi

[GPL-3.0](LICENSE). Saat käyttää, tutkia, muuttaa ja jakaa BT Audiota maksutta. Jos levität muutettua versiota, sen on
pysyttävä GPL-3.0-lisenssin alla ja sen lähdekoodin on oltava saatavilla.

Muiden ohjelmistot BT Audiossa: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
