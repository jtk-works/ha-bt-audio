# BT Audio per Home Assistant

by Wojtek

[![Aggiungi il repository a Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licenza: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Documentazione](bt_audio/DOCS.md) · [Modifiche](bt_audio/CHANGELOG.md) · [Segnala un problema](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · **Italiano** · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Traduzione automatica del README inglese: le correzioni sono benvenute.*

Un componente aggiuntivo di Home Assistant che trasforma gli altoparlanti Bluetooth (A2DP) in **lettori Snapcast /
Music Assistant**. Associa un altoparlante dal pannello, dagli un nome di zona e apparirà in Music Assistant come
lettore, ad esempio «Cucina BT». Non serve installare alcuna integrazione: tutto funziona nel componente aggiuntivo e
nel suo pannello nella barra laterale.

![Pannello di BT Audio](docs/images/panel-en.png)

## Funzioni

- **Aggiunta e associazione degli altoparlanti dal pannello**: cerca, associa e collega senza SSH né `bluetoothctl`.
- **Un altoparlante = un lettore** in Music Assistant (uno snapclient separato per ogni adattatore Bluetooth).
- **Un'unica manopola del volume**: il cursore di Music Assistant e i tasti dell'altoparlante restano sincronizzati
  (AVRCP Absolute Volume).
- **I tasti dell'altoparlante controllano Music Assistant**: Riproduci/Pausa, Successivo, Precedente.
- **Musica dal telefono**: associa un telefono e la sua musica suona sull'altoparlante al posto di Music Assistant,
  che riprende quando il telefono si ferma. Le chiamate restano sul telefono.
- **Ricollegamento automatico** all'accensione dell'altoparlante e **ripresa** dopo un riavvio o un aggiornamento di
  Music Assistant.
- **L'altoparlante resta acceso tra un brano e l'altro**, e **due altoparlanti suonano in sincronia** quando i loro
  lettori sono raggruppati in Music Assistant (con correzione della latenza per altoparlante).
- **Potenza del segnale** di ogni altoparlante collegato, in percentuale, in dB o come descrizione.
- **Un adattatore, uno o più dispositivi**: per impostazione predefinita ogni adattatore serve un altoparlante, il che
  dà l’audio più stabile. Un adattatore può anche servire più altoparlanti, oppure un altoparlante e un telefono. Il
  Bluetooth trasmette una quantità limitata di dati, quindi l’audio può interrompersi.
- **Un ESP32 come adattatore Bluetooth via Wi-Fi**: una [scheda collegata a un
  caricatore](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) in un'altra stanza suona su un
  altoparlante lì vicino o riceve la musica da un telefono. BT Audio scrive il firmware via USB e lo aggiorna via
  Wi-Fi.
- **Pannello nella tua lingua**: segue la lingua del tuo profilo Home Assistant (15 lingue europee, altrimenti
  inglese).
- **Sicuro per impostazione predefinita**: pannello e API sono serviti solo tramite Home Assistant (Ingress, dietro
  l'accesso di HA).

## Come funziona

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telefono"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Altoparlante 1"]
  BT -- Bluetooth --> S2["Altoparlante 2"]
```

Ogni altoparlante ha il proprio lettore in Music Assistant e, di solito, il proprio adattatore Bluetooth. Volume e
pulsanti funzionano in entrambe le direzioni. Un telefono occupa un altoparlante solo mentre riproduce.

## Requisiti

| | |
|---|---|
| Home Assistant | Home Assistant OS o Supervised (i componenti aggiuntivi richiedono il Supervisor); `amd64` o `aarch64` |
| Music Assistant | con il provider di lettori **Snapcast** (basta il suo Snapserver integrato) |
| Adattatore Bluetooth | integrato o USB, supportato dal kernel di HAOS; meglio uno per ogni altoparlante che suona contemporaneamente, ma uno può servirne diversi |
| Altoparlante | qualsiasi altoparlante Bluetooth con A2DP; AVRCP Absolute Volume per la manopola del volume condivisa |

### Provato con

| | |
|---|---|
| Computer | Dell OptiPlex 3000 con Proxmox: Home Assistant OS in una macchina virtuale a cui sono passati gli adattatori Bluetooth |
| Adattatore Bluetooth | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Altoparlante | JBL Go 3, JBL GO |
| Telefono | HONOR Magic6 Pro |

BT Audio viene compilato e avviato automaticamente anche su `aarch64`, per esempio per un Raspberry Pi, ma nessuno ha
ancora confermato la musica su un computer del genere. Se ne usi uno, [racconta come
funziona](https://github.com/jtk-works/ha-bt-audio/issues).

## Installazione

1. Fai clic sul pulsante **Aggiungi repository** qui sopra, oppure aggiungilo a mano: Home Assistant → **Impostazioni →
   Componenti aggiuntivi → Raccolta di componenti aggiuntivi → ⋮ → Repository** → incolla
   `https://github.com/jtk-works/ha-bt-audio` → **Aggiungi**.
   Da Home Assistant 2026.2 i componenti aggiuntivi si chiamano **Apps** (app).
2. Trova **BT Audio** nella raccolta e fai clic su **Installa**. L'immagine viene costruita sul tuo dispositivo, quindi
   la prima installazione richiede alcuni minuti.
3. Fai clic su **Avvia**, attiva **Mostra nella barra laterale** e apri **BT Audio** dalla barra laterale.

## Music Assistant: Snapcast

BT Audio riproduce ciò che Music Assistant invia al suo server Snapcast. Configuralo una volta:

1. In Music Assistant apri **Settings → Players → Player support → Add player support** e scegli **Snapcast**.
   Così si avvia lo Snapserver integrato di Music Assistant. Lascia disattivato **Use existing Snapserver** (sotto Show
   Advanced Settings).
2. In Music Assistant non serve altro: non ti servono Snapweb, Snapdroid né la porta 1780. I lettori compaiono da soli
   appena BT Audio attiva un altoparlante.

Quando Music Assistant gira come componente aggiuntivo sullo stesso Home Assistant, i valori predefiniti di BT Audio
corrispondono già al suo Snapserver: host `127.0.0.1`, porta audio `1704`, porta di controllo `1705`. Se Music
Assistant gira su un'altra macchina, inserisci l'indirizzo di quella macchina come host dello Snapserver.

## Prima configurazione

1. **⚙ Impostazioni → Connessione**: controlla lo Snapserver (quello di Music Assistant: host `127.0.0.1`, porta audio
   `1704`, porta di controllo `1705`) e inserisci un **token di Music Assistant** (Music Assistant → il tuo profilo
   utente → token di accesso a lunga durata).
2. **＋ Aggiungi altoparlante**: scegli un adattatore libero, metti l'altoparlante in modalità di associazione,
   **Cerca**, **Associa**.
3. Sulla scheda dell'altoparlante: **Attiva in Snapcast / Music Assistant** e indica un nome di zona, ad esempio
   «Cucina». Il lettore «Cucina BT» compare in Music Assistant.
4. In Music Assistant scegli il lettore **Cucina BT** e avvia la riproduzione. Riproduci/Pausa sull'altoparlante e la
   manopola del volume ora funzionano in entrambe le direzioni.

![Impostazioni dell’altoparlante in BT Audio](docs/images/zone-en.png)

![Impostazioni di BT Audio](docs/images/settings-en.png)

Ogni zona è anche un dispositivo numerato in Home Assistant, quindi puoi controllarla con le automazioni. Servono il
componente aggiuntivo **Mosquitto broker** e l’integrazione **MQTT**.

![Entità di una zona in Home Assistant](docs/images/entities.png)

Le modalità del volume, la potenza del segnale, la ripresa, l'accesso dalla rete locale e la risoluzione dei problemi
sono descritti nella scheda **Documentazione** del componente aggiuntivo ([bt_audio/DOCS.md](bt_audio/DOCS.md), in
inglese).

## Musica dal telefono

![Un altoparlante che riproduce musica da un telefono](docs/images/phone-en.png)

1. Fai clic su **＋ Aggiungi telefono** nel pannello e poi su **Rendi visibile (60 s)**. Senza accesso al pannello,
   attiva invece `switch.bt_audio_phone_pairing` in Home Assistant.
2. Apri le impostazioni Bluetooth del telefono e scegli il nome mostrato nel pannello.
3. Riproduci qualcosa. Il telefono occupa l’ultimo altoparlante che ha suonato; sulla scheda del telefono puoi
   sceglierne uno fisso.

Nel frattempo Music Assistant è silenziato. 2 secondi dopo che il telefono si ferma, la musica di Music Assistant
torna in dissolvenza. ⚙ Impostazioni → **Telefoni** cambia questi tempi oppure mette in pausa Music Assistant invece
di silenziarlo. I pulsanti del volume del telefono muovono lo stesso cursore, e le chiamate restano sul telefono.

Altro: [Musica dal telefono](bt_audio/DOCS.md#playing-from-a-phone) nella documentazione (in inglese).

## Un altoparlante in un'altra stanza: ESP32

Gli adattatori del computer di Home Assistant non raggiungono ogni stanza. Un ESP32 su un caricatore per telefono
funziona lì come un altro adattatore Bluetooth, tramite Wi-Fi: per un altoparlante, per un telefono o per entrambi.

<img src="docs/images/esp-write-en.png" width="49%" alt="Scrittura di un ESP32 dal pannello"> <img src="docs/images/adapters-en.png" width="49%" alt="Impostazioni di un adattatore ESP32">

1. Prendi due schede (ESP32-S3 + ESP32, oppure due ESP32) e sei fili corti per l'alta qualità, oppure un solo ESP32
   senza fili.
2. Collega la scheda all'USB del computer di Home Assistant e fai clic su ⚙ Impostazioni → **Adattatori** → **Scrivi
   un ESP32 via USB**. Il pannello mostra i collegamenti per le tue schede e configura il Wi-Fi. Se la scheda è vicino
   a un altro computer, usa la [pagina web](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); non c'è
   nulla da installare.
3. Collega la scheda a un caricatore nella sua stanza. Appare tra gli adattatori con un nome proprio, per esempio
   "Luna ESP32 Wi-Fi", e gli aggiornamenti successivi arrivano tramite Wi-Fi.

Altro: [Adattatore tramite Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) nella documentazione (in inglese); le
schede provate e i collegamenti sono nel [repository del
firmware](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Lingue

Il pannello usa la lingua del tuo profilo Home Assistant. Puoi cambiarla in ⚙ Impostazioni → **Generali** → **Lingua**.
Disponibili: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Se una lingua manca, si usa l'inglese.

Inglese e polacco sono scritti dall'autore. Le altre traduzioni sono automatiche, quindi le correzioni sono molto
gradite: modifica il file in [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) e apri una pull
request, oppure apri una
[segnalazione di traduzione](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Come aggiungere una nuova lingua è descritto in [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Questo README è disponibile nelle stesse lingue. La versione inglese è quella di riferimento; le altre vengono tradotte
da essa e un test verifica che seguano ogni modifica.

Home Assistant stesso mostra la descrizione del componente aggiuntivo, questa documentazione e il registro delle
modifiche solo in inglese: i componenti aggiuntivi non possono tradurli.

## Origine dell'installazione e le tue impostazioni

Home Assistant identifica un componente aggiuntivo dalla sua origine e dal suo slug (`bt_audio`):

- installato da questo repository GitHub: `<hash>_bt_audio` (l'hash deriva dall'URL del repository);
- copiato a mano nella condivisione `/addons`: `local_bt_audio`.

Gli aggiornamenti dalla stessa origine mantengono altoparlanti e impostazioni. **Cambiare origine** (locale ↔ GitHub)
installa un componente aggiuntivo separato con impostazioni vuote. Le associazioni restano, perché si trovano nello
stack Bluetooth dell'host. In tal caso inserisci di nuovo le impostazioni e usa **Attiva in Snapcast** con **lo
stesso nome di zona**: lo snapclient riceve lo stesso id e Music Assistant riconosce lo stesso lettore. Si possono
installare entrambe le copie, ma solo una può essere in esecuzione (condividono la porta 8765 e gli adattatori).

## Migrazione da Bluetooth Audio Manager (BAM) 3.x

BT Audio ha uno slug diverso, quindi Home Assistant lo tratta come un nuovo componente aggiuntivo con impostazioni
vuote.

1. Annota i nomi delle zone (ad es. «Cucina») e il token di Music Assistant del vecchio componente aggiuntivo.
2. Arresta e disinstalla il vecchio componente aggiuntivo: due snapclient non possono condividere un adattatore.
3. Installa BT Audio come sopra e inserisci le impostazioni.
4. I tuoi altoparlanti sono ancora associati e compaiono nell'elenco. Usa **Attiva in Snapcast** con **lo stesso nome
   di zona** e Music Assistant riconoscerà lo stesso lettore.

## Storia

Tutto è iniziato con un adattatore Bluetooth USB che Home Assistant non rilevava a causa del suo kernel datato. La
versione 1 era una macchina Ubuntu separata, con il kernel più recente, che riceveva l'audio da Snapcast e lo inviava
all'altoparlante. La versione 2 ha abbandonato Ubuntu quando il kernel di Home Assistant OS ha supportato
l'adattatore. La versione 3 ha portato tutto in un componente aggiuntivo di Home Assistant, e BT Audio ne è la
rielaborazione con un proprio pannello, l'integrazione con Music Assistant e le traduzioni. La storia completa è nel
[registro delle modifiche](bt_audio/CHANGELOG.md).

## Sviluppo

Vedi [CONTRIBUTING.md](CONTRIBUTING.md): server locale simulato senza hardware Bluetooth, test, rilasci e traduzioni.
L'API REST è descritta in [docs/API.md](docs/API.md).

## Licenza

[GPL-3.0](LICENSE). Puoi usare, studiare, modificare e condividere BT Audio gratuitamente. Se distribuisci una
versione modificata, deve restare sotto GPL-3.0 con il codice sorgente disponibile.

Software di terzi in BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
