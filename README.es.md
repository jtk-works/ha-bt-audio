# BT Audio para Home Assistant

by Wojtek

[![Añadir el repositorio a Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licencia: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Documentación](bt_audio/DOCS.md) · [Cambios](bt_audio/CHANGELOG.md) · [Informar de un problema](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · **Español** ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · [Português](README.pt.md) · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Traducción automática del README en inglés: las correcciones son bienvenidas.*

Un complemento de Home Assistant que convierte altavoces Bluetooth (A2DP) en **reproductores de Snapcast / Music
Assistant**. Empareja un altavoz desde el panel, dale un nombre de zona y aparecerá en Music Assistant como un
reproductor, por ejemplo «Cocina BT». No hay que instalar ninguna integración: todo funciona en el complemento y en su
panel de la barra lateral.

![Panel de BT Audio](docs/images/panel-en.png)

## Funciones

- **Añadir y emparejar altavoces desde el panel**: buscar, emparejar y conectar sin SSH ni `bluetoothctl`.
- **Un altavoz = un reproductor** en Music Assistant (un snapclient independiente por adaptador Bluetooth).
- **Un solo control de volumen**: el deslizador de Music Assistant y los botones del altavoz se mantienen
  sincronizados (AVRCP Absolute Volume).
- **Los botones del altavoz controlan Music Assistant**: Reproducir/Pausa, Siguiente, Anterior.
- **Música desde el teléfono**: empareja un teléfono y su música sonará en el altavoz en lugar de Music Assistant, que
  continúa cuando el teléfono para. Las llamadas se quedan en el teléfono.
- **Reconexión automática** al encender el altavoz y **reanudación** tras un reinicio o una actualización de Music
  Assistant.
- **El altavoz se mantiene encendido entre canciones**, y **dos altavoces suenan sincronizados** al agrupar sus
  reproductores en Music Assistant (con corrección de latencia por altavoz).
- **Intensidad de la señal** de cada altavoz conectado, en porcentaje, en dB o como descripción.
- **Un adaptador, uno o varios dispositivos**: por defecto cada adaptador atiende un altavoz, lo que da el sonido más
  estable. Si quieres, un adaptador puede atender varios altavoces, o un altavoz y un teléfono. Bluetooth transmite
  una cantidad limitada de datos, así que entonces el sonido puede cortarse.
- **Un ESP32 como adaptador Bluetooth por Wi-Fi**: una [placa conectada a un
  cargador](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter) en otra habitación reproduce en un
  altavoz de allí o recibe la música de un teléfono. BT Audio graba su firmware por USB y lo actualiza por Wi-Fi.
- **Panel en tu idioma**: sigue el idioma de tu perfil de Home Assistant (15 idiomas europeos; si no, inglés).
- **Seguro por defecto**: el panel y la API solo se sirven a través de Home Assistant (Ingress, tras el inicio de
  sesión de HA).

## Cómo funciona

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Teléfono"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Altavoz 1"]
  BT -- Bluetooth --> S2["Altavoz 2"]
```

Cada altavoz tiene su propio reproductor en Music Assistant y, normalmente, su propio adaptador Bluetooth. El volumen
y los botones funcionan en ambos sentidos. Un teléfono solo ocupa un altavoz mientras reproduce.

## Requisitos

| | |
|---|---|
| Home Assistant | Home Assistant OS o Supervised (los complementos necesitan el Supervisor); `amd64` o `aarch64` |
| Music Assistant | con el proveedor de reproductores **Snapcast** (basta con su Snapserver integrado) |
| Adaptador Bluetooth | integrado o USB, compatible con el kernel de HAOS; lo mejor es uno por cada altavoz que suene a la vez, pero uno puede atender varios |
| Altavoz | cualquier altavoz Bluetooth con A2DP; AVRCP Absolute Volume para el control de volumen compartido |

### Probado con

| | |
|---|---|
| Ordenador | Dell OptiPlex 3000 con Proxmox: Home Assistant OS en una máquina virtual a la que se pasan los adaptadores Bluetooth |
| Adaptador Bluetooth | UGREEN BT5.4 Adapter; ESP32-S3 + ESP32 (Wi-Fi) |
| Altavoz | JBL Go 3, JBL GO |
| Teléfono | HONOR Magic6 Pro |

BT Audio también se compila y se inicia automáticamente en `aarch64`, por ejemplo para una Raspberry Pi, pero nadie ha
confirmado todavía la música en un equipo así. Si usas uno, [cuenta cómo
funciona](https://github.com/jtk-works/ha-bt-audio/issues).

## Instalación

1. Haz clic en el botón **Añadir repositorio** de arriba o añádelo a mano: Home Assistant → **Ajustes →
   Complementos → Tienda de complementos → ⋮ → Repositorios** → pega `https://github.com/jtk-works/ha-bt-audio` →
   **Añadir**.
   Desde Home Assistant 2026.2 los complementos se llaman **Apps** (aplicaciones).
2. Busca **BT Audio** en la tienda de complementos y haz clic en **Instalar**. La imagen se construye en tu
   dispositivo, por lo que la primera instalación tarda unos minutos.
3. Haz clic en **Iniciar**, activa **Mostrar en la barra lateral** y abre **BT Audio** desde la barra lateral.

## Music Assistant: Snapcast

BT Audio reproduce lo que Music Assistant envía a su servidor Snapcast. Configúralo una vez:

1. En Music Assistant abre **Settings → Players → Player support → Add player support** y elige **Snapcast**.
   Así se inicia el Snapserver integrado de Music Assistant. Deja desactivado **Use existing Snapserver** (en Show
   Advanced Settings).
2. No hace falta nada más en Music Assistant: no necesitas Snapweb, Snapdroid ni el puerto 1780. Los reproductores
   aparecen solos en cuanto BT Audio activa un altavoz.

Cuando Music Assistant funciona como complemento en el mismo Home Assistant, los valores por defecto de BT Audio ya
coinciden con su Snapserver: host `127.0.0.1`, puerto de audio `1704`, puerto de control `1705`. Si Music Assistant
funciona en otra máquina, introduce la dirección de esa máquina como host del Snapserver.

## Primera configuración

1. **⚙ Ajustes → Conexión**: comprueba el Snapserver (el de Music Assistant: host `127.0.0.1`, puerto de audio `1704`,
   puerto de control `1705`) e introduce un **token de Music Assistant** (Music Assistant → tu perfil de usuario → token
   de acceso de larga duración).
2. **＋ Añadir altavoz**: elige un adaptador libre, pon el altavoz en modo de emparejamiento, **Buscar**,
   **Emparejar**.
3. En la tarjeta del altavoz: **Activar en Snapcast / Music Assistant** e indica un nombre de zona, por ejemplo
   «Cocina». El reproductor «Cocina BT» aparece en Music Assistant.
4. En Music Assistant elige el reproductor **Cocina BT** y reproduce algo. Reproducir/Pausa en el altavoz y el control
   de volumen funcionan ahora en ambos sentidos.

![Ajustes del altavoz en BT Audio](docs/images/zone-en.png)

![Ajustes de BT Audio](docs/images/settings-en.png)

Cada zona es también un dispositivo numerado en Home Assistant, así que puedes controlarla con automatizaciones. Hacen
falta el complemento **Mosquitto broker** y la integración **MQTT**.

![Entidades de una zona en Home Assistant](docs/images/entities.png)

Los modos de volumen, la intensidad de la señal, la reanudación, el acceso desde la red local y la solución de
problemas se describen en la pestaña **Documentación** del complemento ([bt_audio/DOCS.md](bt_audio/DOCS.md), en
inglés).

## Música desde el teléfono

![Un altavoz que reproduce música desde un teléfono](docs/images/phone-en.png)

1. Haz clic en **＋ Añadir teléfono** en el panel y después en **Hacer visible (60 s)**. Sin acceso al panel, activa en
   su lugar `switch.bt_audio_phone_pairing` en Home Assistant.
2. Abre los ajustes de Bluetooth del teléfono y elige el nombre que muestra el panel.
3. Reproduce algo. El teléfono ocupa el altavoz que sonó por última vez; en la tarjeta del teléfono puedes elegir uno
   fijo.

Mientras tanto Music Assistant queda silenciado. 2 segundos después de que el teléfono pare, la música de Music
Assistant vuelve subiendo poco a poco. ⚙ Ajustes → **Teléfonos** cambia estos tiempos o pone Music Assistant en pausa
en lugar de silenciarlo. Los botones de volumen del teléfono mueven el mismo control, y las llamadas se quedan en el
teléfono.

Más: [Música desde el teléfono](bt_audio/DOCS.md#playing-from-a-phone) en la documentación (en inglés).

## Un altavoz en otra habitación: ESP32

Los adaptadores del ordenador de Home Assistant no llegan a todas las habitaciones. Un ESP32 en un cargador de móvil
funciona allí como un adaptador Bluetooth más, por Wi-Fi: para un altavoz, para un teléfono o para ambos.

<img src="docs/images/esp-write-en.png" width="49%" alt="Grabar un ESP32 desde el panel"> <img src="docs/images/adapters-en.png" width="49%" alt="Ajustes de un adaptador ESP32">

1. Usa dos placas (ESP32-S3 + ESP32, o dos ESP32) y seis cables cortos para tener alta calidad, o un solo ESP32 sin
   cables.
2. Conecta la placa al USB del ordenador de Home Assistant y haz clic en ⚙ Ajustes → **Adaptadores** → **Grabar un
   ESP32 por USB**. El panel muestra los cables para tus placas y configura el Wi-Fi. Si la placa está en otro
   ordenador, usa la [página web](https://jtk-works.github.io/ha-bt-audio-esp32-bluetooth-adapter/); no hay que
   instalar nada.
3. Conecta la placa a un cargador en su habitación. Aparece entre los adaptadores con su propio nombre, por ejemplo
   «Luna ESP32 Wi-Fi», y las actualizaciones posteriores llegan por Wi-Fi.

Más: [Adaptador por Wi-Fi](bt_audio/DOCS.md#adapter-over-wi-fi-esp32) en la documentación (en inglés); las placas
probadas y los cables están en el [repositorio del
firmware](https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter).

## Idiomas

El panel usa el idioma de tu perfil de Home Assistant. Puedes cambiarlo en ⚙ Ajustes → **General** → **Idioma**.
Disponibles: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Si falta un idioma, se usa el inglés.

El inglés y el polaco los escribe el autor. Las demás traducciones son automáticas, así que las correcciones son muy
bienvenidas: edita el archivo en [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) y abre una pull
request, o abre una
[incidencia de traducción](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Cómo añadir un idioma nuevo se describe en [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Este README está disponible en los mismos idiomas. La versión inglesa es la de referencia; las demás se traducen a
partir de ella y una prueba comprueba que siguen cada cambio.

El propio Home Assistant muestra la descripción del complemento, esta documentación y el registro de cambios solo en
inglés: los complementos no pueden traducirlos.

## Origen de la instalación y tus ajustes

Home Assistant identifica un complemento por su origen y su slug (`bt_audio`):

- instalado desde este repositorio de GitHub: `<hash>_bt_audio` (el hash procede de la URL del repositorio);
- copiado a mano en la carpeta compartida `/addons`: `local_bt_audio`.

Las actualizaciones desde el mismo origen conservan tus altavoces y ajustes. **Cambiar de origen** (local ↔ GitHub)
instala un complemento independiente con los ajustes vacíos. Los emparejamientos se mantienen, porque están en la
pila Bluetooth del host. En ese caso, vuelve a introducir los ajustes y usa **Activar en Snapcast** con **el mismo
nombre de zona**: el snapclient recibe el mismo id y Music Assistant reconoce el mismo reproductor. Pueden estar
instaladas las dos copias, pero solo una puede funcionar a la vez (comparten el puerto 8765 y los adaptadores).

## Migración desde Bluetooth Audio Manager (BAM) 3.x

BT Audio tiene otro slug, así que Home Assistant lo trata como un complemento nuevo con los ajustes vacíos.

1. Anota los nombres de tus zonas (p. ej. «Cocina») y el token de Music Assistant del complemento antiguo.
2. Detén y desinstala el complemento antiguo: dos snapclients no pueden compartir un adaptador.
3. Instala BT Audio como se indica arriba e introduce los ajustes.
4. Tus altavoces siguen emparejados y aparecen en la lista. Usa **Activar en Snapcast** con **el mismo nombre de
   zona** y Music Assistant reconocerá el mismo reproductor.

## Historia

Todo empezó con un adaptador Bluetooth USB que Home Assistant no detectaba por su kernel antiguo. La versión 1 era
un equipo Ubuntu aparte, con el kernel más reciente, que recibía el audio de Snapcast y lo enviaba al altavoz. La
versión 2 prescindió de Ubuntu cuando el kernel de Home Assistant OS admitió el adaptador. La versión 3 trasladó todo
a un complemento de Home Assistant, y BT Audio es su renovación con panel propio, integración con Music Assistant y
traducciones. La historia completa está en el [registro de cambios](bt_audio/CHANGELOG.md).

## Desarrollo

Consulta [CONTRIBUTING.md](CONTRIBUTING.md): servidor local simulado sin hardware Bluetooth, pruebas, versiones y
traducciones. La API REST se describe en [docs/API.md](docs/API.md).

## Licencia

[GPL-3.0](LICENSE). Puedes usar, estudiar, modificar y compartir BT Audio gratis. Si distribuyes una versión
modificada, debe seguir bajo la GPL-3.0 y con su código fuente disponible.

Software de terceros en BT Audio: [THIRD-PARTY.md](THIRD-PARTY.md).

<!-- source: README.md 71f48c51d2f1 -->
