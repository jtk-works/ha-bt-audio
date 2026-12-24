# BT Audio pour Home Assistant

[![Ajouter le dépôt à Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licence : GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Documentation](bt_audio/DOCS.md) · [Changements](bt_audio/CHANGELOG.md) · [Signaler un problème](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
**Français** · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Traduction automatique du README anglais – les corrections sont les bienvenues.*

Un module complémentaire Home Assistant qui transforme des enceintes Bluetooth (A2DP) en **lecteurs Snapcast /
Music Assistant**. Appairez une enceinte depuis le panneau, donnez-lui un nom de zone, et elle apparaît dans Music
Assistant comme un lecteur, par exemple « Cuisine BT ». Aucune intégration à installer : tout fonctionne dans le
module et son panneau de la barre latérale.

![Panneau BT Audio](docs/images/panel-en.png)

## Fonctionnalités

- **Ajout et appairage des enceintes depuis le panneau** : recherche, appairage et connexion sans SSH ni
  `bluetoothctl`.
- **Une enceinte = un lecteur** dans Music Assistant (un snapclient distinct par adaptateur Bluetooth).
- **Un seul bouton de volume** : le curseur de Music Assistant et les boutons de l’enceinte restent synchronisés
  (AVRCP Absolute Volume).
- **Les boutons de l’enceinte pilotent Music Assistant** : Lecture/Pause, Suivant, Précédent.
- **La musique de votre téléphone** : appairez un téléphone et sa musique passe sur l’enceinte à la place de Music
  Assistant, qui reprend quand le téléphone s’arrête. Les appels restent sur le téléphone.
- **Reconnexion automatique** à l’allumage de l’enceinte et **reprise** après un redémarrage ou une mise à jour de
  Music Assistant.
- **L’enceinte reste allumée entre les morceaux**, et **deux enceintes jouent en synchronisation** quand leurs
  lecteurs sont groupés dans Music Assistant (avec une correction de latence par enceinte).
- **Force du signal** de chaque enceinte connectée, en pourcentage, en dB ou sous forme de description.
- **Un seul appareil audio par adaptateur** : une deuxième enceinte ou un casque sur le même adaptateur partagerait
  sa bande passante et provoquerait des coupures ; BT Audio le refuse donc et vous avertit (désactivable).
- **Panneau dans votre langue** : suit la langue de votre profil Home Assistant (15 langues européennes, anglais par
  défaut).
- **Sécurisé par défaut** : le panneau et l’API ne sont servis que via Home Assistant (Ingress, derrière la connexion
  HA).

## Comment ça marche

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Téléphone"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Enceinte 1"]
  BT -- Bluetooth --> S2["Enceinte 2"]
```

Chaque enceinte a son propre adaptateur Bluetooth et son propre lecteur dans Music Assistant. Le volume et les boutons
fonctionnent dans les deux sens. Un téléphone n’occupe une enceinte que pendant qu’il joue.

## Prérequis

| | |
|---|---|
| Home Assistant | Home Assistant OS ou Supervised (les modules complémentaires exigent le Supervisor) ; `amd64` ou `aarch64` |
| Music Assistant | avec le fournisseur de lecteurs **Snapcast** (son Snapserver intégré suffit) |
| Adaptateur Bluetooth | un adaptateur par enceinte qui joue en même temps (intégré ou USB, pris en charge par le noyau HAOS) |
| Enceinte | toute enceinte Bluetooth avec A2DP ; AVRCP Absolute Volume pour le bouton de volume commun |

### Testé avec

| | |
|---|---|
| Ordinateur | Dell OptiPlex 3000 avec Proxmox : Home Assistant OS dans une machine virtuelle à laquelle les adaptateurs Bluetooth sont transmis |
| Adaptateur Bluetooth | UGREEN BT5.4 Adapter |
| Enceinte | JBL Go 3, JBL GO |
| Téléphone | HONOR Magic6 Pro |

## Installation

1. Cliquez sur le bouton **Ajouter le dépôt** ci-dessus, ou ajoutez-le à la main : Home Assistant → **Paramètres →
   Modules complémentaires → Boutique des modules complémentaires → ⋮ → Dépôts** → collez
   `https://github.com/jtk-works/ha-bt-audio` → **Ajouter**.
2. Trouvez **BT Audio** dans la boutique et cliquez sur **Installer**. L’image est construite sur votre appareil, la
   première installation prend donc quelques minutes.
3. Cliquez sur **Démarrer**, activez **Afficher dans la barre latérale** et ouvrez **BT Audio** depuis la barre
   latérale.

## Music Assistant : Snapcast

BT Audio joue ce que Music Assistant envoie à son serveur Snapcast. Configurez-le une fois :

1. Dans Music Assistant, ouvrez **Settings → Players → Player support → Add player support** et choisissez
   **Snapcast**. Cela démarre le Snapserver intégré de Music Assistant. Laissez **Use existing Snapserver** (sous Show
   Advanced Settings) désactivé.
2. Rien d’autre n’est nécessaire dans Music Assistant : ni Snapweb, ni Snapdroid, ni le port 1780. Les lecteurs
   apparaissent d’eux-mêmes dès que BT Audio active une enceinte.

Quand Music Assistant tourne comme module complémentaire sur le même Home Assistant, les valeurs par défaut de BT Audio
correspondent déjà à son Snapserver : hôte `127.0.0.1`, port audio `1704`, port de contrôle `1705`. Si Music
Assistant tourne sur une autre machine, saisissez l’adresse de celle-ci comme hôte du Snapserver.

## Première configuration

1. **⚙ Paramètres → Connexion** : vérifiez le Snapserver (celui de Music Assistant : hôte `127.0.0.1`, port audio
   `1704`, port de contrôle `1705`) et saisissez un **jeton Music Assistant** (Music Assistant → votre profil
   utilisateur → jeton d’accès longue durée).
2. **＋ Ajouter une enceinte** : choisissez un adaptateur libre, mettez l’enceinte en mode appairage, **Rechercher**,
   **Appairer**.
3. Sur la carte de l’enceinte : **Activer dans Snapcast / Music Assistant** et indiquez un nom de zone, par exemple
   « Cuisine ». Le lecteur « Cuisine BT » apparaît dans Music Assistant.
4. Dans Music Assistant, choisissez le lecteur **Cuisine BT** et lancez la lecture. Lecture/Pause sur l’enceinte et
   le bouton de volume fonctionnent désormais dans les deux sens.

![Paramètres de l’enceinte dans BT Audio](docs/images/zone-en.png)

![Paramètres de BT Audio](docs/images/settings-en.png)

Chaque zone est aussi un appareil numéroté dans Home Assistant : vos automatisations peuvent donc la piloter. Il faut
pour cela le module **Mosquitto broker** et l’intégration **MQTT**.

![Entités d’une zone dans Home Assistant](docs/images/entities.png)

Les modes de volume, la force du signal, la reprise, l’accès depuis le réseau local et le dépannage sont décrits dans
l’onglet **Documentation** du module ([bt_audio/DOCS.md](bt_audio/DOCS.md), en anglais).

## La musique de votre téléphone

![Une enceinte qui joue la musique d’un téléphone](docs/images/phone-en.png)

1. Cliquez sur **＋ Ajouter un téléphone** dans le panneau, puis sur **Rendre visible (60 s)**. Sans accès au panneau,
   activez plutôt `switch.bt_audio_phone_pairing` dans Home Assistant.
2. Ouvrez les réglages Bluetooth du téléphone et choisissez le nom affiché dans le panneau.
3. Lancez la musique. Le téléphone prend l’enceinte qui a joué en dernier ; sur la carte du téléphone, vous pouvez en
   choisir une fixe.

Pendant ce temps, Music Assistant est en sourdine. 2 secondes après l’arrêt du téléphone, la musique de Music
Assistant revient en fondu. ⚙ Paramètres → **Téléphones** modifie ces durées ou met Music Assistant en pause au lieu
de le mettre en sourdine. Les boutons de volume du téléphone déplacent le même curseur, et les appels restent sur le
téléphone.

En savoir plus : [La musique de votre téléphone](bt_audio/DOCS.md#playing-from-a-phone) dans la documentation (en
anglais).

## Langues

Le panneau utilise la langue de votre profil Home Assistant. Vous pouvez la changer dans ⚙ Paramètres → **Général** →
**Langue**.
Disponibles : Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Une langue manquante est remplacée par l’anglais.

L’anglais et le polonais sont écrits par l’auteur. Les autres traductions sont automatiques, les corrections sont donc
très bienvenues : modifiez le fichier dans [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) et
ouvrez une pull request, ou ouvrez un
[ticket de traduction](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
L’ajout d’une nouvelle langue est décrit dans [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Ce README existe dans les mêmes langues. La version anglaise fait référence ; les autres en sont traduites, et un test
vérifie qu’elles suivent chaque modification.

Home Assistant lui-même n’affiche la description du module, cette documentation et le journal des modifications qu’en
anglais : les modules complémentaires ne peuvent pas les traduire.

## Source d’installation et vos paramètres

Home Assistant identifie un module complémentaire par sa source et son slug (`bt_audio`) :

- installé depuis ce dépôt GitHub : `<hash>_bt_audio` (le hash provient de l’URL du dépôt) ;
- copié à la main dans le partage `/addons` : `local_bt_audio`.

Les mises à jour depuis la même source conservent vos enceintes et vos paramètres. **Changer de source** (local ↔
GitHub) installe un module distinct avec des paramètres vides. Les appairages restent, car ils sont stockés dans la
pile Bluetooth de l’hôte. Dans ce cas, saisissez à nouveau les paramètres et utilisez **Activer dans Snapcast** avec
**le même nom de zone** : le snapclient reçoit le même identifiant et Music Assistant reconnaît le même lecteur. Les
deux copies peuvent être installées, mais une seule peut tourner à la fois (elles partagent le port 8765 et les
adaptateurs).

## Migration depuis Bluetooth Audio Manager (BAM) 3.x

BT Audio a un slug différent, Home Assistant le traite donc comme un nouveau module avec des paramètres vides.

1. Notez vos noms de zone (par ex. « Cuisine ») et le jeton Music Assistant de l’ancien module.
2. Arrêtez et désinstallez l’ancien module : deux snapclients ne peuvent pas partager un adaptateur.
3. Installez BT Audio comme ci-dessus et saisissez les paramètres.
4. Vos enceintes sont toujours appairées et apparaissent dans la liste. Utilisez **Activer dans Snapcast** avec
   **le même nom de zone**, et Music Assistant reconnaît le même lecteur.

## Historique

Tout a commencé avec un adaptateur Bluetooth USB que Home Assistant ne détectait pas à cause de son noyau trop ancien.
La version 1 était une machine Ubuntu séparée, avec le noyau le plus récent, qui recevait l’audio de Snapcast et
l’envoyait à l’enceinte. La version 2 a abandonné Ubuntu dès que le noyau de Home Assistant OS a pris en charge
l’adaptateur. La version 3 a tout déplacé dans un module complémentaire Home Assistant, et BT Audio en est la refonte
avec son propre panneau, l’intégration à Music Assistant et des traductions. L’historique complet se trouve dans le
[journal des modifications](bt_audio/CHANGELOG.md).

## Développement

Voir [CONTRIBUTING.md](CONTRIBUTING.md) : serveur local simulé sans matériel Bluetooth, tests, versions et
traductions. L’API REST est décrite dans [docs/API.md](docs/API.md).

## Licence

[GPL-3.0](LICENSE). Vous pouvez utiliser, étudier, modifier et partager BT Audio gratuitement. Si vous distribuez une
version modifiée, elle doit rester sous GPL-3.0 avec son code source disponible.

<!-- source: README.md 87c54f25e72f -->
