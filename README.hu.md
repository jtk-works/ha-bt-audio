# BT Audio Home Assistanthez

[![Tároló hozzáadása a Home Assistanthez](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licenc: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentáció](bt_audio/DOCS.md) · [Változások](bt_audio/CHANGELOG.md) · [Hiba bejelentése](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · **Magyar** · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Az angol README gépi fordítása – a javításokat szívesen fogadjuk.*

Home Assistant-bővítmény, amely a Bluetooth-hangszórókból (A2DP) **Snapcast- / Music Assistant-lejátszókat** csinál.
Párosítson egy hangszórót a panelen, adjon neki zónanevet, és megjelenik a Music Assistantban lejátszóként, például
„Konyha BT” néven. Nem kell semmilyen integrációt telepíteni: minden a bővítményben és az oldalsáv paneljén fut.

![BT Audio panel](docs/images/panel-en.png)

## Funkciók

- **Hangszórók hozzáadása és párosítása a panelen**: keresés, párosítás és csatlakozás SSH és `bluetoothctl` nélkül.
- **Egy hangszóró = egy lejátszó** a Music Assistantban (Bluetooth-adapterenként külön snapclient).
- **Egy hangerőszabályzó**: a Music Assistant csúszkája és a hangszóró gombjai szinkronban maradnak
  (AVRCP Absolute Volume).
- **A hangszóró gombjai vezérlik a Music Assistantot**: Lejátszás/Szünet, Következő, Előző.
- **Zene a telefonról**: párosítson egy telefont, és annak zenéje szól a hangszórón a Music Assistant helyett, amely
  folytatja, amikor a telefon leáll. A hívások a telefonon maradnak.
- **Automatikus újracsatlakozás** a hangszóró bekapcsolásakor, és **folytatás** a Music Assistant újraindítása vagy
  frissítése után.
- **A hangszóró a számok között is bekapcsolva marad**, és **két hangszóró szinkronban szól**, ha lejátszóikat
  csoportosítja a Music Assistantban (hangszórónkénti késleltetés-korrekcióval).
- **Jelerősség** minden csatlakoztatott hangszóróhoz, százalékban, dB-ben vagy szöveges leírásként.
- **Adapterenként egy audioeszköz**: egy második hangszóró vagy fejhallgató ugyanazon az adapteren megosztaná annak
  sávszélességét és kimaradásokat okozna, ezért a BT Audio ezt nem engedi, és figyelmeztet (kikapcsolható).
- **Panel az Ön nyelvén**: követi a Home Assistant-profilja nyelvét (15 európai nyelv, egyébként angol).
- **Alapból biztonságos**: a panel és az API csak a Home Assistanton keresztül érhető el (Ingress, a HA-bejelentkezés
  mögött).

## Hogyan működik

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Hangszóró 1"]
  BT -- Bluetooth --> S2["Hangszóró 2"]
```

Minden hangszórónak saját Bluetooth-adaptere és saját lejátszója van a Music Assistantben. A hangerő és a gombok
mindkét irányban működnek. A telefon csak addig foglalja el a hangszórót, amíg zenét játszik.

## Követelmények

| | |
|---|---|
| Home Assistant | Home Assistant OS vagy Supervised (a bővítményekhez Supervisor kell); `amd64` vagy `aarch64` |
| Music Assistant | a **Snapcast** lejátszószolgáltatóval (a beépített Snapserver elég) |
| Bluetooth-adapter | egy adapter minden egyszerre szóló hangszóróhoz (beépített vagy USB, a HAOS-kernel által támogatott) |
| Hangszóró | bármilyen A2DP-képes Bluetooth-hangszóró; a közös hangerőszabályzóhoz AVRCP Absolute Volume |

### Kipróbálva ezeken

| | |
|---|---|
| Számítógép | Dell OptiPlex 3000 Proxmoxszal: Home Assistant OS virtuális gépben, amely megkapja a Bluetooth-adaptereket |
| Bluetooth-adapter | UGREEN BT5.4 Adapter |
| Hangszóró | JBL Go 3, JBL GO |
| Telefon | HONOR Magic6 Pro |

## Telepítés

1. Kattintson a fenti **Tároló hozzáadása** gombra, vagy adja hozzá kézzel: Home Assistant → **Beállítások →
   Bővítmények → Bővítmény áruház → ⋮ → Tárolók** → illessze be: `https://github.com/jtk-works/ha-bt-audio` →
   **Hozzáadás**.
2. Keresse meg a **BT Audio**-t a bővítmény áruházban, és kattintson a **Telepítés** gombra. A lemezkép az Ön
   eszközén készül, ezért az első telepítés néhány percig tart.
3. Kattintson az **Indítás** gombra, kapcsolja be a **Megjelenítés az oldalsávon** opciót, és nyissa meg a
   **BT Audio**-t az oldalsávon.

## Music Assistant: Snapcast

A BT Audio azt játssza le, amit a Music Assistant a Snapcast-szerverének küld. Ezt egyszer kell beállítani:

1. A Music Assistantban nyissa meg a **Settings → Players → Player support → Add player support** menüt, és válassza
   a **Snapcast** lehetőséget. Ez elindítja a Music Assistant beépített Snapserverét. A **Use existing Snapserver**
   (a Show Advanced Settings alatt) maradjon kikapcsolva.
2. Mást nem kell beállítani a Music Assistantban: nincs szükség Snapwebre, Snapdroidra vagy az 1780-as portra. A
   lejátszók maguktól megjelennek, amint a BT Audio bekapcsol egy hangszórót.

Ha a Music Assistant bővítményként fut ugyanazon a Home Assistanton, a BT Audio alapértékei már illeszkednek a
Snapserveréhez: gazdagép `127.0.0.1`, hangport `1704`, vezérlőport `1705`. Ha a Music Assistant másik gépen fut,
adja meg annak a gépnek a címét Snapserver-gazdagépként.

## Első beállítás

1. **⚙ Beállítások → Kapcsolat**: ellenőrizze a Snapservert (a Music Assistanté: gazdagép `127.0.0.1`, hangport `1704`,
   vezérlőport `1705`), és adjon meg egy **Music Assistant-tokent** (Music Assistant → felhasználói profil → hosszú
   élettartamú hozzáférési token).
2. **＋ Hangszóró hozzáadása**: válasszon szabad adaptert, állítsa a hangszórót párosítási módba, **Keresés**,
   **Párosítás**.
3. A hangszóró kártyáján: **Bekapcsolás a Snapcastban / Music Assistantban**, és adjon meg egy zónanevet, például
   „Konyha”. A „Konyha BT” lejátszó megjelenik a Music Assistantban.
4. A Music Assistantban válassza a **Konyha BT** lejátszót, és indítson el valamit. A hangszóró Lejátszás/Szünet
   gombja és a hangerőszabályzó mostantól mindkét irányban működik.

![A hangszóró beállításai a BT Audióban](docs/images/zone-en.png)

![BT Audio beállítások](docs/images/settings-en.png)

Minden zóna egyben számozott eszköz is a Home Assistantban, így automatizálásokból is vezérelhető. Ehhez a
**Mosquitto broker** bővítmény és az **MQTT** integráció szükséges.

![Egy zóna entitásai a Home Assistantban](docs/images/entities.png)

A hangerőmódokat, a jelerősséget, a folytatást, a helyi hálózatról való elérést és a hibaelhárítást a bővítmény
**Dokumentáció** lapja írja le ([bt_audio/DOCS.md](bt_audio/DOCS.md), angolul).

## Zene a telefonról

![Egy hangszóró telefonról játszik zenét](docs/images/phone-en.png)

1. Kattintson a panelen a **＋ Telefon hozzáadása**, majd a **Láthatóvá tétel (60 s)** gombra. Ha nem fér hozzá a
   panelhez, kapcsolja be helyette a `switch.bt_audio_phone_pairing` kapcsolót a Home Assistantben.
2. Nyissa meg a telefon Bluetooth-beállításait, és válassza a panelen látható nevet.
3. Indítsa el a zenét. A telefon azt a hangszórót veszi át, amelyik utoljára szólt; a telefon kártyáján állandó
   hangszórót is választhat.

A Music Assistant közben el van némítva. 2 másodperccel azután, hogy a telefon leáll, a Music Assistant zenéje
fokozatosan visszatér. A ⚙ Beállítások → **Telefonok** alatt módosíthatók ezek az idők, vagy némítás helyett
szüneteltethető a Music Assistant. A telefon hangerőgombjai ugyanazt a csúszkát mozgatják, a hívások pedig a telefonon
maradnak.

Bővebben: [Zene a telefonról](bt_audio/DOCS.md#playing-from-a-phone) a dokumentációban (angolul).

## Nyelvek

A panel a Home Assistant-profilja nyelvét használja. Ezt a ⚙ Beállítások → **Általános** → **Nyelv** alatt módosíthatja.
Elérhető: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Ha egy nyelv hiányzik, angol szöveg jelenik meg.

Az angol és a lengyel szöveget a szerző írja. A többi fordítás gépi, ezért a javításokat nagyon szívesen fogadjuk:
szerkessze a fájlt a [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) mappában, és nyisson pull
requestet, vagy nyisson
[fordítási hibajegyet](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Új nyelv hozzáadását a [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language) írja le.

Ez a README ugyanezeken a nyelveken érhető el. Az angol változat a mérvadó; a többi abból készül, és egy teszt
ellenőrzi, hogy minden változást követnek.

Maga a Home Assistant a bővítmény leírását, ezt a dokumentációt és a változásnaplót csak angolul jeleníti meg: a
bővítmények nem tudják ezeket lefordítani.

## Telepítési forrás és a beállításai

A Home Assistant a bővítményt a forrása és a slugja (`bt_audio`) alapján azonosítja:

- ebből a GitHub-tárolóból telepítve: `<hash>_bt_audio` (a hash a tároló URL-jéből származik);
- kézzel bemásolva a `/addons` megosztásba: `local_bt_audio`.

Az azonos forrásból érkező frissítések megtartják a hangszórókat és a beállításokat. **A forrás váltása** (helyi ↔
GitHub) külön bővítményt telepít üres beállításokkal. A párosítások megmaradnak, mert a gazdagép Bluetooth-vermében
vannak. Ilyenkor adja meg újra a beállításokat, és használja a **Bekapcsolás a Snapcastban** gombot **ugyanazzal a
zónanévvel**: a snapclient ugyanazt az azonosítót kapja, és a Music Assistant ugyanazt a lejátszót ismeri fel. Mindkét
példány telepítve lehet, de egyszerre csak egy futhat (közös a 8765-ös port és az adapterek).

## Áttérés a Bluetooth Audio Managerről (BAM) 3.x

A BT Audio slugja más, ezért a Home Assistant új bővítményként kezeli üres beállításokkal.

1. Jegyezze fel a zónák nevét (pl. „Konyha”) és a régi bővítmény Music Assistant-tokenjét.
2. Állítsa le és távolítsa el a régi bővítményt: két snapclient nem osztozhat egy adapteren.
3. Telepítse a BT Audio-t a fentiek szerint, és adja meg a beállításokat.
4. A hangszórók továbbra is párosítva vannak, és megjelennek a listában. Használja a **Bekapcsolás a Snapcastban**
   gombot **ugyanazzal a zónanévvel**, és a Music Assistant ugyanazt a lejátszót ismeri fel.

## Háttér

Minden egy USB-s Bluetooth-adapterrel kezdődött, amelyet a Home Assistant a régebbi kernele miatt nem ismert fel. Az
1-es verzió egy külön Ubuntu-gép volt a legújabb kernellel, amely a Snapcasttól kapta a hangot, és a hangszóróra
küldte. A 2-es verzió elhagyta az Ubuntut, amikor a Home Assistant OS kernele támogatni kezdte az adaptert. A 3-as
verzió mindent egy Home Assistant-bővítménybe költöztetett, a BT Audio pedig ennek átdolgozása saját panellel, Music
Assistant-integrációval és fordításokkal. A teljes történet a [változásnaplóban](bt_audio/CHANGELOG.md) olvasható.

## Fejlesztés

Lásd: [CONTRIBUTING.md](CONTRIBUTING.md) – helyi szimulált szerver Bluetooth-hardver nélkül, tesztek, kiadások és
fordítások. A REST API leírása: [docs/API.md](docs/API.md).

## Licenc

[GPL-3.0](LICENSE). A BT Audio-t ingyen használhatja, tanulmányozhatja, módosíthatja és megoszthatja. Ha módosított
változatot terjeszt, annak a GPL-3.0 alatt kell maradnia, elérhető forráskóddal.

<!-- source: README.md 87c54f25e72f -->
