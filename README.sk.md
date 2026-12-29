# BT Audio pre Home Assistant

by Wojtek

[![Pridať repozitár do Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licencia: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentácia](bt_audio/DOCS.md) · [Zoznam zmien](bt_audio/CHANGELOG.md) · [Nahlásiť problém](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · **Slovenčina** ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Strojový preklad anglického README – opravy sú vítané.*

Doplnok pre Home Assistant, ktorý z reproduktorov Bluetooth (A2DP) robí **prehrávače Snapcast / Music Assistant**.
Spárujte reproduktor v paneli, dajte mu názov zóny a v Music Assistant sa objaví ako prehrávač, napríklad
„Kuchyňa BT“. Netreba inštalovať žiadnu integráciu: všetko beží v doplnku a v jeho paneli na bočnom paneli.

![Panel BT Audio](docs/images/panel-en.png)

## Funkcie

- **Pridávanie a párovanie reproduktorov v paneli**: hľadanie, párovanie a pripojenie bez SSH a `bluetoothctl`.
- **Jeden reproduktor = jeden prehrávač** v Music Assistant (samostatný snapclient pre každý adaptér Bluetooth).
- **Jeden ovládač hlasitosti**: posuvník v Music Assistant a tlačidlá reproduktora zostávajú synchronizované
  (AVRCP Absolute Volume).
- **Tlačidlá reproduktora ovládajú Music Assistant**: Prehrať/Pozastaviť, Ďalej, Späť.
- **Hudba z telefónu**: spárujte telefón a jeho hudba bude hrať na reproduktore namiesto Music Assistant, ktorý
  pokračuje, keď telefón prestane. Hovory zostávajú v telefóne.
- **Automatické pripojenie** po zapnutí reproduktora a **obnovenie prehrávania** po reštarte alebo aktualizácii Music
  Assistant.
- **Reproduktor sa medzi skladbami nevypína** a **dva reproduktory hrajú synchrónne**, keď ich prehrávače zoskupíte v
  Music Assistant (s korekciou oneskorenia pre každý reproduktor).
- **Sila signálu** každého pripojeného reproduktora v percentách, v dB alebo slovným popisom.
- **Jeden adaptér, jedno alebo viac zariadení**: predvolene má každý adaptér jeden reproduktor, zvuk je tak
  najstabilnejší. Jeden adaptér však môže obsluhovať aj viac reproduktorov, alebo reproduktor a telefón. Bluetooth
  prenesie len obmedzené množstvo dát, zvuk potom môže vypadávať.
- **ESP32 ako adaptér Bluetooth cez Wi-Fi**: [doska na
  nabíjačke](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) v inej miestnosti hrá na tamojšom
  reproduktore alebo prijíma hudbu z telefónu. BT Audio do nej nahrá firmvér cez USB a aktualizuje ho cez Wi-Fi.
- **Panel vo vašom jazyku**: riadi sa jazykom vášho profilu Home Assistant (15 európskych jazykov, inak angličtina).
- **Predvolene bezpečný**: panel a API sú dostupné len cez Home Assistant (Ingress, za prihlásením do HA).

## Ako to funguje

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefón"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Reproduktor 1"]
  BT -- Bluetooth --> S2["Reproduktor 2"]
```

Každý reproduktor má vlastný prehrávač v Music Assistant a zvyčajne aj vlastný adaptér Bluetooth. Hlasitosť a tlačidlá
fungujú oboma smermi. Telefón prevezme reproduktor len počas prehrávania.

## Požiadavky

| | |
|---|---|
| Home Assistant | Home Assistant OS alebo Supervised (doplnky vyžadujú Supervisor); `amd64` alebo `aarch64` |
| Music Assistant | s poskytovateľom prehrávačov **Snapcast** (stačí jeho vstavaný Snapserver) |
| Adaptér Bluetooth | vstavaný alebo USB, podporovaný jadrom HAOS; najlepšie jeden na každý reproduktor, ktorý hrá súčasne, ale jeden zvládne aj viac |
| Reproduktor | akýkoľvek reproduktor Bluetooth s A2DP; pre spoločný ovládač hlasitosti AVRCP Absolute Volume |

### Vyskúšané na

| | |
|---|---|
| Počítač | Dell OptiPlex 3000 s Proxmoxom: Home Assistant OS vo virtuálnom stroji, adaptéry Bluetooth doň odovzdané |
| Adaptér Bluetooth | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Reproduktor | JBL Go 3, JBL GO |
| Telefón | HONOR Magic6 Pro |

BT Audio sa automaticky zostavuje a spúšťa aj na `aarch64`, napríklad pre Raspberry Pi, ale hudbu na takom počítači
zatiaľ nikto nepotvrdil. Ak ho používate, [napíšte, ako to funguje](https://github.com/jtk-works/ha-bt-audio/issues).

## Inštalácia

1. Kliknite na tlačidlo **Pridať repozitár** vyššie, alebo ho pridajte ručne: Home Assistant → **Nastavenia →
   Doplnky → Obchod s doplnkami → ⋮ → Repozitáre** → vložte `https://github.com/jtk-works/ha-bt-audio` → **Pridať**.
   Od verzie Home Assistant 2026.2 sa doplnky volajú **Apps** (aplikácie).
2. Nájdite **BT Audio** v obchode s doplnkami a kliknite na **Inštalovať**. Obraz sa zostavuje na vašom zariadení,
   takže prvá inštalácia trvá niekoľko minút.
3. Kliknite na **Spustiť**, zapnite **Zobraziť na bočnom paneli** a otvorte **BT Audio** z bočného panela.

## Music Assistant: Snapcast

BT Audio prehráva to, čo Music Assistant posiela svojmu serveru Snapcast. Nastavte to raz:

1. V Music Assistant otvorte **Settings → Players → Player support → Add player support** a zvoľte **Snapcast**.
   Tým sa spustí vstavaný Snapserver Music Assistant. Voľbu **Use existing Snapserver** (pod Show Advanced Settings)
   nechajte vypnutú.
2. V Music Assistant nič ďalšie netreba: Snapweb, Snapdroid ani port 1780 nepotrebujete. Prehrávače sa objavia
   samy, hneď ako BT Audio zapne reproduktor.

Keď Music Assistant beží ako doplnok na tom istom Home Assistant, predvolené hodnoty BT Audio už zodpovedajú jeho
Snapserveru: hostiteľ `127.0.0.1`, zvukový port `1704`, riadiaci port `1705`. Ak Music Assistant beží na inom
počítači, zadajte jeho adresu ako hostiteľa Snapservera.

## Prvé nastavenie

1. **⚙ Nastavenia → Pripojenie**: skontrolujte Snapserver (ten z Music Assistant: hostiteľ `127.0.0.1`, zvukový port
   `1704`, riadiaci port `1705`) a zadajte **token Music Assistant** (Music Assistant → váš používateľský profil →
   dlhodobý prístupový token).
2. **＋ Pridať reproduktor**: zvoľte voľný adaptér, prepnite reproduktor do režimu párovania, **Hľadať**,
   **Spárovať**.
3. Na karte reproduktora: **Zapnúť v Snapcast / Music Assistant** a zadajte názov zóny, napríklad „Kuchyňa“.
   V Music Assistant sa objaví prehrávač „Kuchyňa BT“.
4. V Music Assistant zvoľte prehrávač **Kuchyňa BT** a pustite hudbu. Prehrať/Pozastaviť na reproduktore a ovládač
   hlasitosti teraz fungujú oboma smermi.

![Nastavenia reproduktora v BT Audio](docs/images/zone-en.png)

![Nastavenia BT Audio](docs/images/settings-en.png)

Každá zóna je aj očíslované zariadenie v Home Assistant, takže ju môžete ovládať v automatizáciách. Potrebujete na to
doplnok **Mosquitto broker** a integráciu **MQTT**.

![Entity zóny v Home Assistant](docs/images/entities.png)

Režimy hlasitosti, sila signálu, obnovenie prehrávania, prístup z miestnej siete a riešenie problémov sú opísané na
karte **Dokumentácia** doplnku ([bt_audio/DOCS.md](bt_audio/DOCS.md), po anglicky).

## Hudba z telefónu

![Reproduktor hrá hudbu z telefónu](docs/images/phone-en.png)

1. V paneli kliknite na **＋ Pridať telefón** a potom na **Zviditeľniť (60 s)**. Bez prístupu k panelu namiesto toho
   zapnite `switch.bt_audio_phone_pairing` v Home Assistant.
2. Otvorte v telefóne nastavenia Bluetooth a vyberte názov zobrazený v paneli.
3. Pustite hudbu. Telefón prevezme reproduktor, ktorý hral naposledy; na karte telefónu môžete zvoliť stály
   reproduktor.

Music Assistant je medzitým stlmený. 2 sekundy po tom, ako telefón prestane hrať, sa hudba z Music Assistant plynulo
vráti. ⚙ Nastavenia → **Telefóny** mení tieto časy alebo Music Assistant namiesto stlmenia pozastaví. Tlačidlá
hlasitosti telefónu posúvajú ten istý posúvač a hovory zostávajú v telefóne.

Viac: [Hudba z telefónu](bt_audio/DOCS.md#playing-from-a-phone) v dokumentácii (po anglicky).

## Reproduktor v inej miestnosti: ESP32

Adaptéry počítača s Home Assistant nedosiahnu do každej miestnosti. ESP32 na nabíjačke telefónu tam funguje ako ďalší
adaptér Bluetooth cez Wi-Fi: pre reproduktor, pre telefón alebo pre oboje.

<img src="docs/images/esp-write-en.png" width="49%" alt="Nahratie ESP32 z panela"> <img src="docs/images/adapters-en.png" width="49%" alt="Nastavenia adaptéra ESP32">

1. Vezmite dve dosky (ESP32-S3 + ESP32 alebo dve ESP32) a šesť krátkych vodičov pre vysokú kvalitu, alebo jediné ESP32
   bez vodičov.
2. Pripojte dosku k USB počítača s Home Assistant a kliknite na ⚙ Nastavenia → **Adaptéry** → **Nahrať ESP32 cez
   USB**. Panel ukáže zapojenie pre vaše dosky a nastaví Wi-Fi. Ak je doska pri inom počítači, použite [webovú
   stránku](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); nič sa neinštaluje.
3. Pripojte dosku k nabíjačke v jej miestnosti. Objaví sa medzi adaptérmi s vlastným menom, napríklad „Luna ESP32
   Wi-Fi“, a ďalšie aktualizácie prichádzajú cez Wi-Fi.

Viac: [Adaptér cez Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) v dokumentácii (po anglicky); vyskúšané dosky a
zapojenie sú v [repozitári firmvéru](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Jazyky

Panel používa jazyk vášho profilu Home Assistant. Zmeniť ho môžete v ⚙ Nastavenia → **Všeobecné** → **Jazyk**.
K dispozícii: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Chýbajúci jazyk nahradí angličtina.

Angličtinu a poľštinu píše autor. Ostatné preklady sú strojové, takže opravy sú veľmi vítané: upravte súbor
v [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) a otvorte pull request, alebo založte
[hlásenie k prekladu](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Pridanie nového jazyka opisuje [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Toto README je k dispozícii v rovnakých jazykoch. Vzorom je anglická verzia; ostatné sa z nej prekladajú a test
stráži, aby sledovali každú zmenu.

Samotný Home Assistant zobrazuje popis doplnku, túto dokumentáciu a zoznam zmien len po anglicky: doplnky ich
nemôžu preložiť.

## Zdroj inštalácie a vaše nastavenia

Home Assistant rozpoznáva doplnok podľa zdroja a slugu (`bt_audio`):

- inštalácia z tohto repozitára GitHub: `<hash>_bt_audio` (hash vychádza z adresy repozitára);
- ručná kópia do zdieľaného priečinka `/addons`: `local_bt_audio`.

Aktualizácie z rovnakého zdroja zachovajú vaše reproduktory aj nastavenia. **Zmena zdroja** (miestny ↔ GitHub)
nainštaluje samostatný doplnok s prázdnymi nastaveniami. Spárovania zostanú, pretože sú uložené v Bluetooth
hostiteľa. V takom prípade zadajte nastavenia znova a použite **Zapnúť v Snapcast** s **rovnakým názvom zóny**:
snapclient dostane rovnaké id a Music Assistant rozpozná ten istý prehrávač. Obe kópie môžu byť nainštalované, ale
spustená smie byť len jedna (zdieľajú port 8765 a adaptéry).

## Prechod z Bluetooth Audio Manager (BAM) 3.x

BT Audio má iný slug, takže ho Home Assistant považuje za nový doplnok s prázdnymi nastaveniami.

1. Poznačte si názvy zón (napr. „Kuchyňa“) a token Music Assistant zo starého doplnku.
2. Zastavte a odinštalujte starý doplnok: dva snapclienty nemôžu zdieľať jeden adaptér.
3. Nainštalujte BT Audio podľa návodu vyššie a zadajte nastavenia.
4. Vaše reproduktory sú stále spárované a sú v zozname. Použite **Zapnúť v Snapcast** s **rovnakým názvom zóny**
   a Music Assistant rozpozná ten istý prehrávač.

## História

Všetko sa začalo adaptérom Bluetooth na USB, ktorý Home Assistant pre staršie jadro nerozpoznal. Verzia 1 bol
samostatný počítač s Ubuntu a najnovším jadrom, ktorý prijímal zvuk zo Snapcast a posielal ho do reproduktora.
Verzia 2 sa Ubuntu zbavila, keď jadro Home Assistant OS začalo adaptér podporovať. Verzia 3 preniesla všetko do
doplnku Home Assistant a BT Audio je jeho prepracovanie s vlastným panelom, napojením na Music Assistant a prekladmi.
Celá história je v [zozname zmien](bt_audio/CHANGELOG.md).

## Vývoj

Pozrite [CONTRIBUTING.md](CONTRIBUTING.md): miestny simulovaný server bez hardvéru Bluetooth, testy, vydania
a preklady. REST API opisuje [docs/API.md](docs/API.md).

## Licencia

[GPL-3.0](LICENSE). BT Audio môžete zadarmo používať, skúmať, meniť a zdieľať. Ak šírite upravenú verziu, musí zostať
pod licenciou GPL-3.0 a s dostupným zdrojovým kódom.

Cudzí softvér v BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
