# BT Audio pro Home Assistant

by Wojtek

[![Přidat repozitář do Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licence: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentace](bt_audio/DOCS.md) · [Seznam změn](bt_audio/CHANGELOG.md) · [Nahlásit problém](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · **Čeština** · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Strojový překlad anglického README – opravy jsou vítány.*

Doplněk pro Home Assistant, který z reproduktorů Bluetooth (A2DP) dělá **přehrávače Snapcast / Music Assistant**.
Spárujte reproduktor v panelu, dejte mu název zóny a v Music Assistant se objeví jako přehrávač, například
„Kuchyně BT“. Není třeba instalovat žádnou integraci: vše běží v doplňku a v jeho panelu v postranním panelu.

![Panel BT Audio](docs/images/panel-en.png)

## Funkce

- **Přidávání a párování reproduktorů v panelu**: hledání, párování a připojení bez SSH a `bluetoothctl`.
- **Jeden reproduktor = jeden přehrávač** v Music Assistant (samostatný snapclient pro každý adaptér Bluetooth).
- **Jeden ovladač hlasitosti**: posuvník v Music Assistant a tlačítka reproduktoru zůstávají synchronizované
  (AVRCP Absolute Volume).
- **Tlačítka reproduktoru ovládají Music Assistant**: Přehrát/Pozastavit, Další, Předchozí.
- **Hudba z telefonu**: spárujte telefon a jeho hudba bude hrát na reproduktoru místo Music Assistant, který
  pokračuje, jakmile telefon přestane. Hovory zůstávají v telefonu.
- **Automatické připojení** po zapnutí reproduktoru a **obnovení přehrávání** po restartu nebo aktualizaci Music
  Assistant.
- **Reproduktor se mezi skladbami nevypíná** a **dva reproduktory hrají synchronně**, když jejich přehrávače seskupíte
  v Music Assistant (s korekcí zpoždění pro každý reproduktor).
- **Síla signálu** každého připojeného reproduktoru v procentech, v dB nebo slovním popisem.
- **Jeden adaptér, jedno nebo více zařízení**: ve výchozím nastavení má každý adaptér jeden reproduktor, zvuk je tak
  nejstabilnější. Jeden adaptér ale může obsluhovat i několik reproduktorů, nebo reproduktor a telefon. Bluetooth
  přenese jen omezené množství dat, zvuk pak může vypadávat.
- **ESP32 jako adaptér Bluetooth přes Wi-Fi**: [deska na
  nabíječce](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) v jiné místnosti hraje na tamní
  reproduktor nebo přijímá hudbu z telefonu. BT Audio do ní nahraje firmware přes USB a aktualizuje ho přes Wi-Fi.
- **Panel ve vašem jazyce**: řídí se jazykem vašeho profilu Home Assistant (15 evropských jazyků, jinak angličtina).
- **Ve výchozím stavu bezpečný**: panel a API jsou dostupné pouze přes Home Assistant (Ingress, za přihlášením do HA).

## Jak to funguje

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Reproduktor 1"]
  BT -- Bluetooth --> S2["Reproduktor 2"]
```

Každý reproduktor má vlastní přehrávač v Music Assistant a obvykle i vlastní adaptér Bluetooth. Hlasitost a tlačítka
fungují oběma směry. Telefon převezme reproduktor jen po dobu, kdy hraje.

## Požadavky

| | |
|---|---|
| Home Assistant | Home Assistant OS nebo Supervised (doplňky vyžadují Supervisor); `amd64` nebo `aarch64` |
| Music Assistant | s poskytovatelem přehrávačů **Snapcast** (stačí jeho vestavěný Snapserver) |
| Adaptér Bluetooth | vestavěný nebo USB, podporovaný jádrem HAOS; nejlépe jeden na každý reproduktor, který hraje současně, ale jeden zvládne i několik |
| Reproduktor | jakýkoli reproduktor Bluetooth s A2DP; pro společný ovladač hlasitosti AVRCP Absolute Volume |

### Vyzkoušeno na

| | |
|---|---|
| Počítač | Dell OptiPlex 3000 s Proxmoxem: Home Assistant OS ve virtuálním stroji, adaptéry Bluetooth do něj předané |
| Adaptér Bluetooth | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Reproduktor | JBL Go 3, JBL GO |
| Telefon | HONOR Magic6 Pro |

BT Audio se automaticky sestavuje a spouští také na `aarch64`, například pro Raspberry Pi, ale hudbu na takovém
počítači zatím nikdo nepotvrdil. Pokud ho používáte, [napište, jak to
funguje](https://github.com/jtk-works/ha-bt-audio/issues).

## Instalace

1. Klikněte na tlačítko **Přidat repozitář** výše, nebo ho přidejte ručně: Home Assistant → **Nastavení → Doplňky →
   Obchod s doplňky → ⋮ → Repozitáře** → vložte `https://github.com/jtk-works/ha-bt-audio` → **Přidat**.
   Od verze Home Assistant 2026.2 se doplňky jmenují **Apps** (aplikace).
2. Najděte **BT Audio** v obchodě s doplňky a klikněte na **Instalovat**. Obraz se sestavuje na vašem zařízení, takže
   první instalace trvá několik minut.
3. Klikněte na **Spustit**, zapněte **Zobrazit v postranním panelu** a otevřete **BT Audio** z postranního panelu.

## Music Assistant: Snapcast

BT Audio přehrává to, co Music Assistant posílá svému serveru Snapcast. Nastavte to jednou:

1. V Music Assistant otevřete **Settings → Players → Player support → Add player support** a zvolte **Snapcast**.
   Tím se spustí vestavěný Snapserver Music Assistant. Volbu **Use existing Snapserver** (pod Show Advanced Settings)
   nechte vypnutou.
2. V Music Assistant nic dalšího není potřeba: Snapweb, Snapdroid ani port 1780 nepotřebujete. Přehrávače se objeví
   samy, jakmile BT Audio zapne reproduktor.

Když Music Assistant běží jako doplněk na stejném Home Assistant, výchozí hodnoty BT Audio už odpovídají jeho
Snapserveru: hostitel `127.0.0.1`, zvukový port `1704`, řídicí port `1705`. Pokud Music Assistant běží na jiném
počítači, zadejte jeho adresu jako hostitele Snapserveru.

## První nastavení

1. **⚙ Nastavení → Připojení**: zkontrolujte Snapserver (ten z Music Assistant: hostitel `127.0.0.1`, zvukový port
   `1704`, řídicí port `1705`) a zadejte **token Music Assistant** (Music Assistant → váš uživatelský profil →
   dlouhodobý přístupový token).
2. **＋ Přidat reproduktor**: zvolte volný adaptér, přepněte reproduktor do režimu párování, **Hledat**, **Spárovat**.
3. Na kartě reproduktoru: **Zapnout ve Snapcast / Music Assistant** a zadejte název zóny, například „Kuchyně“.
   V Music Assistant se objeví přehrávač „Kuchyně BT“.
4. V Music Assistant zvolte přehrávač **Kuchyně BT** a pusťte hudbu. Přehrát/Pozastavit na reproduktoru a ovladač
   hlasitosti teď fungují oběma směry.

![Nastavení reproduktoru v BT Audio](docs/images/zone-en.png)

![Nastavení BT Audio](docs/images/settings-en.png)

Každá zóna je také očíslované zařízení v Home Assistant, takže ji můžete ovládat v automatizacích. Je k tomu potřeba
doplněk **Mosquitto broker** a integrace **MQTT**.

![Entity zóny v Home Assistant](docs/images/entities.png)

Režimy hlasitosti, síla signálu, obnovení přehrávání, přístup z místní sítě a řešení potíží jsou popsány na kartě
**Dokumentace** doplňku ([bt_audio/DOCS.md](bt_audio/DOCS.md), anglicky).

## Hudba z telefonu

![Reproduktor hraje hudbu z telefonu](docs/images/phone-en.png)

1. V panelu klikněte na **＋ Přidat telefon** a potom na **Zviditelnit (60 s)**. Bez přístupu k panelu místo toho
   zapněte `switch.bt_audio_phone_pairing` v Home Assistant.
2. Otevřete v telefonu nastavení Bluetooth a vyberte název zobrazený v panelu.
3. Pusťte hudbu. Telefon převezme reproduktor, který hrál naposledy; na kartě telefonu můžete zvolit stálý
   reproduktor.

Music Assistant je mezitím ztlumený. 2 sekundy poté, co telefon přestane hrát, se hudba z Music Assistant plynule
vrátí. ⚙ Nastavení → **Telefony** mění tyto časy nebo Music Assistant místo ztlumení pozastaví. Tlačítka hlasitosti
telefonu posouvají stejný posuvník a hovory zůstávají v telefonu.

Více: [Hudba z telefonu](bt_audio/DOCS.md#playing-from-a-phone) v dokumentaci (anglicky).

## Reproduktor v jiné místnosti: ESP32

Adaptéry počítače s Home Assistant nedosáhnou do každé místnosti. ESP32 na nabíječce telefonu tam funguje jako další
adaptér Bluetooth přes Wi-Fi: pro reproduktor, pro telefon nebo pro obojí.

<img src="docs/images/esp-write-en.png" width="49%" alt="Nahrání ESP32 z panelu"> <img src="docs/images/adapters-en.png" width="49%" alt="Nastavení adaptéru ESP32">

1. Vezměte dvě desky (ESP32-S3 + ESP32, nebo dvě ESP32) a šest krátkých vodičů pro vysokou kvalitu, nebo jediné ESP32
   bez vodičů.
2. Připojte desku k USB počítače s Home Assistant a klikněte na ⚙ Nastavení → **Adaptéry** → **Nahrát ESP32 přes
   USB**. Panel ukáže zapojení pro vaše desky a nastaví Wi-Fi. Je-li deska u jiného počítače, použijte [webovou
   stránku](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); nic se neinstaluje.
3. Připojte desku k nabíječce v její místnosti. Objeví se mezi adaptéry s vlastním jménem, například „Luna ESP32
   Wi-Fi“, a další aktualizace přicházejí přes Wi-Fi.

Více: [Adaptér přes Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) v dokumentaci (anglicky); vyzkoušené desky a
zapojení jsou v [repozitáři firmwaru](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Jazyky

Panel používá jazyk vašeho profilu Home Assistant. Změnit ho můžete v ⚙ Nastavení → **Obecné** → **Jazyk**.
K dispozici: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Chybějící jazyk nahradí angličtina.

Angličtinu a polštinu píše autor. Ostatní překlady jsou strojové, takže opravy jsou velmi vítány: upravte soubor
v [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) a otevřete pull request, nebo založte
[hlášení k překladu](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Přidání nového jazyka popisuje [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Toto README je k dispozici ve stejných jazycích. Vzorem je anglická verze; ostatní se z ní překládají a test hlídá,
aby sledovaly každou změnu.

Samotný Home Assistant zobrazuje popis doplňku, tuto dokumentaci a seznam změn pouze anglicky: doplňky je nemohou
přeložit.

## Zdroj instalace a vaše nastavení

Home Assistant rozpoznává doplněk podle zdroje a slugu (`bt_audio`):

- instalace z tohoto repozitáře GitHub: `<hash>_bt_audio` (hash vychází z adresy repozitáře);
- ruční kopie do sdílené složky `/addons`: `local_bt_audio`.

Aktualizace ze stejného zdroje zachovají vaše reproduktory i nastavení. **Změna zdroje** (místní ↔ GitHub) nainstaluje
samostatný doplněk s prázdným nastavením. Spárování zůstanou, protože jsou uložena v Bluetooth hostitele. V takovém
případě zadejte nastavení znovu a použijte **Zapnout ve Snapcast** se **stejným názvem zóny**: snapclient dostane
stejné id a Music Assistant rozpozná stejný přehrávač. Obě kopie mohou být nainstalované, ale spuštěná smí být jen
jedna (sdílejí port 8765 a adaptéry).

## Přechod z Bluetooth Audio Manager (BAM) 3.x

BT Audio má jiný slug, takže ho Home Assistant považuje za nový doplněk s prázdným nastavením.

1. Poznamenejte si názvy zón (např. „Kuchyně“) a token Music Assistant ze starého doplňku.
2. Zastavte a odinstalujte starý doplněk: dva snapclienty nemohou sdílet jeden adaptér.
3. Nainstalujte BT Audio podle návodu výše a zadejte nastavení.
4. Vaše reproduktory jsou stále spárované a jsou v seznamu. Použijte **Zapnout ve Snapcast** se **stejným názvem
   zóny** a Music Assistant rozpozná stejný přehrávač.

## Historie

Všechno začalo adaptérem Bluetooth na USB, který Home Assistant kvůli staršímu jádru nerozpoznal. Verze 1 byl
samostatný počítač s Ubuntu a nejnovějším jádrem, který přijímal zvuk ze Snapcast a posílal ho do reproduktoru.
Verze 2 se Ubuntu zbavila, když jádro Home Assistant OS začalo adaptér podporovat. Verze 3 přenesla vše do doplňku
Home Assistant a BT Audio je jeho přepracování s vlastním panelem, napojením na Music Assistant a překlady. Celá
historie je v [seznamu změn](bt_audio/CHANGELOG.md).

## Vývoj

Viz [CONTRIBUTING.md](CONTRIBUTING.md): místní simulovaný server bez hardwaru Bluetooth, testy, vydání a překlady.
REST API popisuje [docs/API.md](docs/API.md).

## Licence

[GPL-3.0](LICENSE). BT Audio můžete zdarma používat, zkoumat, měnit a sdílet. Pokud šíříte upravenou verzi, musí
zůstat pod licencí GPL-3.0 a s dostupným zdrojovým kódem.

Cizí software v BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
