# BT Audio dla Home Assistant

by Wojtek

[![Dodaj repozytorium do Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licencja: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Dokumentacja](bt_audio/DOCS.md) · [Lista zmian](bt_audio/CHANGELOG.md) · [Zgłoś problem](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
**Polski** · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

Dodatek Home Assistant, który zamienia głośniki Bluetooth (A2DP) w **playery Snapcast / Music Assistant**.
Parujesz głośnik w panelu, nadajesz mu nazwę strefy i pojawia się w Music Assistant jako player, np. „Kuchnia BT”.
Nie trzeba instalować żadnej integracji: wszystko działa w dodatku i jego panelu w pasku bocznym.

![Panel BT Audio](docs/images/panel-pl.png)

## Funkcje

- **Dodawanie i parowanie głośników w panelu**: skanowanie, parowanie i łączenie bez SSH i `bluetoothctl`.
- **Jeden głośnik = jeden player** w Music Assistant (osobny snapclient na każdy adapter Bluetooth).
- **Jedna gałka głośności**: suwak w Music Assistant i przyciski głośnika są zsynchronizowane (AVRCP Absolute Volume).
- **Przyciski głośnika sterują Music Assistant**: Play/Pause, Następny, Poprzedni.
- **Muzyka z telefonu**: sparuj telefon, a jego muzyka zagra na głośniku zamiast Music Assistant, który wraca, gdy
  telefon przestaje grać. Rozmowy zostają w telefonie.
- **Automatyczne łączenie** po włączeniu głośnika i **wznawianie** po restarcie lub aktualizacji Music Assistant.
- **Głośnik nie wyłącza się między utworami**, a **dwa głośniki grają równo** po zgrupowaniu ich odtwarzaczy w Music
  Assistant (z korektą opóźnienia dla każdego głośnika).
- **Siła sygnału** każdego połączonego głośnika: w procentach, w dB albo jako opis.
- **Jeden adapter, jedno lub więcej urządzeń**: domyślnie każdy adapter obsługuje jeden głośnik, bo wtedy dźwięk jest
  najstabilniejszy. Możesz pozwolić, by jeden adapter obsługiwał kilka głośników albo głośnik i telefon. Bluetooth
  przesyła ograniczoną ilość danych, więc dźwięk może wtedy przerywać.
- **ESP32 jako adapter Bluetooth przez Wi-Fi**: [płytka podłączona do
  ładowarki](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) w innym pokoju gra na tamtejszym
  głośniku albo odbiera muzykę z telefonu. BT Audio wgrywa jej firmware przez USB i aktualizuje go przez Wi-Fi.
- **Panel w Twoim języku**: według języka profilu Home Assistant (15 języków europejskich, awaryjnie angielski).
- **Domyślnie bezpieczny**: panel i API działają tylko przez Home Assistant (Ingress, za logowaniem HA).

## Jak to działa

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefon"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Głośnik 1"]
  BT -- Bluetooth --> S2["Głośnik 2"]
```

Każdy głośnik ma swój player w Music Assistant, a zwykle także swój adapter Bluetooth. Głośność i przyciski działają w
obie strony. Telefon przejmuje głośnik tylko na czas grania.

## Wymagania

| | |
|---|---|
| Home Assistant | Home Assistant OS albo Supervised (dodatki wymagają Supervisora); `amd64` lub `aarch64` |
| Music Assistant | z dostawcą playerów **Snapcast** (wbudowany Snapserver wystarczy) |
| Adapter Bluetooth | wbudowany lub USB, obsługiwany przez jądro HAOS; najlepiej jeden na każdy głośnik grający w tym samym czasie, ale jeden może obsłużyć kilka |
| Głośnik | dowolny głośnik Bluetooth z A2DP; do wspólnej gałki głośności AVRCP Absolute Volume |

### Sprawdzone na

| | |
|---|---|
| Komputer | Dell OptiPlex 3000 z Proxmox: Home Assistant OS w maszynie wirtualnej, adaptery Bluetooth przekazane do niej |
| Adapter Bluetooth | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Głośnik | JBL Go 3, JBL GO |
| Telefon | HONOR Magic6 Pro |

BT Audio jest też automatycznie budowane i uruchamiane na `aarch64`, np. dla Raspberry Pi, ale nikt jeszcze nie
potwierdził grania muzyki na takim komputerze. Jeżeli go używasz, [napisz, jak
działa](https://github.com/jtk-works/ha-bt-audio/issues).

## Instalacja

1. Kliknij przycisk **Dodaj repozytorium** powyżej albo dodaj je ręcznie: Home Assistant → **Ustawienia → Dodatki →
   Sklep z dodatkami → ⋮ → Repozytoria** → wklej `https://github.com/jtk-works/ha-bt-audio` → **Dodaj**.
   Od Home Assistant 2026.2 dodatki nazywają się **Apps** (aplikacje).
2. Znajdź **BT Audio** w sklepie i kliknij **Zainstaluj**. Obraz buduje się na Twoim urządzeniu, więc pierwsza
   instalacja trwa kilka minut.
3. Kliknij **Uruchom**, włącz **Pokaż na pasku bocznym** i otwórz **BT Audio** z paska bocznego.

## Music Assistant: Snapcast

BT Audio odtwarza to, co Music Assistant wysyła do swojego serwera Snapcast. Ustaw to raz:

1. W Music Assistant otwórz **Settings → Players → Player support → Add player support** i wybierz **Snapcast**.
   Uruchamia to wbudowany Snapserver Music Assistant. Opcję **Use existing Snapserver** (pod Show Advanced
   Settings) zostaw wyłączoną.
2. Nic więcej w Music Assistant nie trzeba: Snapweb, Snapdroid ani port 1780 nie są potrzebne. Playery pojawią się
   same, gdy BT Audio włączy głośnik.

Gdy Music Assistant działa jako dodatek na tym samym Home Assistant, domyślne ustawienia BT Audio pasują do jego
Snapservera: host `127.0.0.1`, port audio `1704`, port sterowania `1705`. Jeśli Music Assistant działa na innym
komputerze, wpisz jego adres jako host Snapservera.

## Pierwsza konfiguracja

1. **⚙ Ustawienia → Połączenie**: sprawdź Snapserver (Snapserver z Music Assistant: host `127.0.0.1`, port audio `1704`,
   port sterowania `1705`) i wpisz **token Music Assistant** (Music Assistant → profil użytkownika → token
   długoterminowy).
2. **＋ Dodaj głośnik**: wybierz wolny adapter, włącz w głośniku tryb parowania, **Skanuj**, **Paruj**.
3. Na karcie głośnika: **Włącz w Snapcast / Music Assistant** i podaj nazwę strefy, np. „Kuchnia”.
   W Music Assistant pojawi się player „Kuchnia BT”.
4. W Music Assistant wybierz player **Kuchnia BT** i włącz muzykę. Play/Pause na głośniku i gałka głośności
   działają teraz w obie strony.

![Ustawienia głośnika w BT Audio](docs/images/zone-pl.png)

![Ustawienia BT Audio](docs/images/settings-pl.png)

Każda strefa jest też urządzeniem z numerem w Home Assistant, więc możesz nią sterować w automatyzacjach. Potrzebny jest
dodatek **Mosquitto broker** i integracja **MQTT**.

![Encje strefy w Home Assistant](docs/images/entities.png)

Tryby głośności, siła sygnału, wznawianie, dostęp z sieci lokalnej i diagnostyka są opisane w karcie
**Dokumentacja** dodatku ([bt_audio/DOCS.md](bt_audio/DOCS.md), po angielsku).

## Muzyka z telefonu

![Głośnik grający muzykę z telefonu](docs/images/phone-pl.png)

1. Kliknij **＋ Dodaj telefon** w panelu, a potem **Włącz widoczność (60 s)**. Bez dostępu do panelu włącz zamiast tego
   `switch.bt_audio_phone_pairing` w Home Assistant.
2. Otwórz ustawienia Bluetooth w telefonie i wybierz nazwę pokazaną w panelu.
3. Włącz muzykę. Telefon przejmuje głośnik, który grał ostatnio; na karcie telefonu możesz wybrać stały głośnik.

Music Assistant jest w tym czasie wyciszony. 2 sekundy po tym, jak telefon przestanie grać, muzyka z Music Assistant
płynnie wraca. ⚙ Ustawienia → **Telefony** zmienia te czasy albo wstrzymuje Music Assistant zamiast go wyciszać.
Przyciski głośności telefonu przesuwają ten sam suwak, a rozmowy zostają w telefonie.

Więcej: [Muzyka z telefonu](bt_audio/DOCS.md#playing-from-a-phone) w dokumentacji (po angielsku).

## Głośnik w innym pokoju: ESP32

Adaptery komputera z Home Assistant nie sięgają do każdego pokoju. ESP32 podłączone do ładowarki telefonu działa tam
jako kolejny adapter Bluetooth, przez Wi-Fi: dla głośnika, dla telefonu albo dla obu.

<img src="docs/images/esp-write-pl.png" width="49%" alt="Wgrywanie ESP32 z panelu"> <img src="docs/images/adapters-pl.png" width="49%" alt="Ustawienia adaptera ESP32">

1. Weź dwie płytki (ESP32-S3 + ESP32 albo dwa ESP32) i sześć krótkich przewodów, żeby mieć wysoką jakość, albo jedno
   ESP32 bez przewodów.
2. Podłącz płytkę do USB komputera z Home Assistant i kliknij ⚙ Ustawienia → **Adaptery** → **Wgraj ESP32 przez USB**.
   Panel pokaże przewody dla Twoich płytek i ustawi Wi-Fi. Gdy płytka jest przy innym komputerze, użyj [strony
   WWW](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); niczego nie trzeba instalować.
3. Podłącz płytkę do ładowarki w jej pokoju. Pojawi się wśród adapterów pod własnym imieniem, np. „Luna ESP32 Wi-Fi”,
   a kolejne aktualizacje dostanie przez Wi-Fi.

Więcej: [Adapter przez Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) w dokumentacji (po angielsku); sprawdzone
płytki i przewody są w [repozytorium firmware](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Języki

Panel używa języka Twojego profilu Home Assistant. Możesz go zmienić w ⚙ Ustawienia → **Ogólne** → **Język**.
Dostępne: čeština, dansk, Deutsch, English, español, français, italiano, magyar, Nederlands, polski, português,
română, slovenčina, suomi, svenska. Brakujący język zastępuje angielski.

Teksty angielskie i polskie pisze autor. Pozostałe tłumaczenia są maszynowe, więc poprawki są mile widziane:
popraw plik w [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) i wyślij pull request albo
zgłoś [poprawkę tłumaczenia](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Dodanie nowego języka opisuje [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

To README jest dostępne w tych samych językach. Wzorcem jest wersja angielska; pozostałe są z niej tłumaczone,
a test pilnuje, żeby nadążały za każdą zmianą.

Sam Home Assistant pokazuje opis dodatku, dokumentację i changelog tylko po angielsku: dodatki nie mogą ich
tłumaczyć.

## Źródło instalacji a Twoje ustawienia

Home Assistant rozpoznaje dodatek po źródle i slugu (`bt_audio`):

- instalacja z tego repozytorium GitHub: `<hash>_bt_audio` (hash pochodzi z adresu repozytorium);
- ręczna kopia do udziału `/addons`: `local_bt_audio`.

Aktualizacje z tego samego źródła zachowują głośniki i ustawienia. **Zmiana źródła** (lokalne ↔ GitHub) instaluje
osobny dodatek z pustymi ustawieniami. Parowania zostają, bo są w systemowym Bluetooth hosta. Wtedy wpisz ponownie
ustawienia i użyj **Włącz w Snapcast** z **tą samą nazwą strefy**: snapclient dostanie to samo id, a Music Assistant
rozpozna tego samego playera. Obie kopie mogą być zainstalowane, ale uruchomiona może być tylko jedna (wspólny port
8765 i te same adaptery).

## Przejście z Bluetooth Audio Manager (BAM) 3.x

BT Audio ma inny slug, więc Home Assistant traktuje go jak nowy dodatek z pustymi ustawieniami.

1. Zanotuj nazwy stref (np. „Kuchnia”) i token Music Assistant ze starego dodatku.
2. Zatrzymaj i odinstaluj stary dodatek: dwa snapclienty nie mogą korzystać z jednego adaptera.
3. Zainstaluj BT Audio jak wyżej i wpisz ustawienia.
4. Głośniki są nadal sparowane i widać je na liście. Użyj **Włącz w Snapcast** z **tą samą nazwą strefy**,
   a Music Assistant rozpozna tego samego playera.

## Historia projektu

Zaczęło się od adaptera Bluetooth na USB, którego Home Assistant nie wykrywał przez starsze jądro. Wersja 1 to
osobny komputer z Ubuntu na najnowszym jądrze, który odbierał dźwięk ze Snapcast i wysyłał go do głośnika.
Wersja 2 pozbyła się Ubuntu, gdy jądro Home Assistant OS zaczęło obsługiwać adapter. Wersja 3 przeniosła wszystko
do dodatku Home Assistant, a BT Audio jest jej przebudową z własnym panelem, integracją z Music Assistant
i tłumaczeniami. Pełna historia jest w [changelogu](bt_audio/CHANGELOG.md).

## Rozwój

Zobacz [CONTRIBUTING.md](CONTRIBUTING.md): lokalny serwer z atrapą Bluetooth, testy, wydania i tłumaczenia.
REST API opisuje [docs/API.md](docs/API.md).

## Licencja

[GPL-3.0](LICENSE). BT Audio możesz za darmo używać, poznawać, zmieniać i udostępniać. Jeśli rozpowszechniasz
zmienioną wersję, musi pozostać na licencji GPL-3.0 z dostępnym kodem źródłowym.

Cudze oprogramowanie w BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
