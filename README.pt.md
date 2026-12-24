# BT Audio para Home Assistant

[![Adicionar o repositório ao Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fjtk-works%2Fha-bt-audio)
[![Licença: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/jtk-works/ha-bt-audio)](https://github.com/jtk-works/ha-bt-audio/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jtk-works/ha-bt-audio/ci.yml?branch=main&label=CI)](https://github.com/jtk-works/ha-bt-audio/actions/workflows/ci.yml)

📖 [Documentação](bt_audio/DOCS.md) · [Alterações](bt_audio/CHANGELOG.md) · [Comunicar um problema](https://github.com/jtk-works/ha-bt-audio/issues/new/choose)

🌐 [English](README.md) · [Čeština](README.cs.md) · [Dansk](README.da.md) · [Deutsch](README.de.md) · [Español](README.es.md) ·
[Français](README.fr.md) · [Italiano](README.it.md) · [Magyar](README.hu.md) · [Nederlands](README.nl.md) ·
[Polski](README.pl.md) · **Português** · [Română](README.ro.md) · [Slovenčina](README.sk.md) ·
[Suomi](README.fi.md) · [Svenska](README.sv.md)

*Tradução automática do README em inglês – as correções são bem-vindas.*

Um add-on do Home Assistant que transforma colunas Bluetooth (A2DP) em **leitores Snapcast / Music Assistant**.
Emparelhe uma coluna a partir do painel, dê-lhe um nome de zona e ela aparece no Music Assistant como um leitor, por
exemplo "Cozinha BT". Não é preciso instalar nenhuma integração: tudo funciona no add-on e no seu painel da barra
lateral.

![Painel do BT Audio](docs/images/panel-en.png)

## Funcionalidades

- **Adicionar e emparelhar colunas a partir do painel**: procurar, emparelhar e ligar sem SSH nem `bluetoothctl`.
- **Uma coluna = um leitor** no Music Assistant (um snapclient separado por adaptador Bluetooth).
- **Um só controlo de volume**: o cursor do Music Assistant e os botões da coluna mantêm-se sincronizados
  (AVRCP Absolute Volume).
- **Os botões da coluna controlam o Music Assistant**: Reproduzir/Pausa, Seguinte, Anterior.
- **Música do telemóvel**: emparelhe um telemóvel e a sua música toca na coluna em vez do Music Assistant, que
  continua quando o telemóvel para. As chamadas ficam no telemóvel.
- **Ligação automática** quando a coluna é ligada e **retoma** após um reinício ou atualização do Music Assistant.
- **A coluna mantém-se ligada entre músicas**, e **duas colunas tocam em sincronia** quando os seus leitores são
  agrupados no Music Assistant (com correção de latência por coluna).
- **Intensidade do sinal** de cada coluna ligada, em percentagem, em dB ou como descrição.
- **Um dispositivo de áudio por adaptador**: uma segunda coluna ou uns auscultadores no mesmo adaptador partilharia a sua
  largura de banda e causaria cortes, por isso o BT Audio impede-o e avisa (pode ser desativado).
- **Painel no seu idioma**: segue o idioma do seu perfil do Home Assistant (15 idiomas europeus; caso contrário,
  inglês).
- **Seguro por predefinição**: o painel e a API só são servidos através do Home Assistant (Ingress, atrás do início de
  sessão do HA).

## Como funciona

```mermaid
flowchart LR
  MA["Music Assistant<br>(Snapserver)"] -- Snapcast --> BT["BT Audio"]
  PHONE["Telemóvel"] -- Bluetooth --> BT
  BT -- Bluetooth --> S1["Coluna 1"]
  BT -- Bluetooth --> S2["Coluna 2"]
```

Cada coluna tem o seu próprio adaptador Bluetooth e o seu próprio leitor no Music Assistant. O volume e os botões
funcionam nos dois sentidos. Um telemóvel só ocupa uma coluna enquanto reproduz.

## Requisitos

| | |
|---|---|
| Home Assistant | Home Assistant OS ou Supervised (os add-ons precisam do Supervisor); `amd64` ou `aarch64` |
| Music Assistant | com o fornecedor de leitores **Snapcast** (o Snapserver integrado chega) |
| Adaptador Bluetooth | um adaptador por cada coluna que toque ao mesmo tempo (integrado ou USB, suportado pelo kernel do HAOS) |
| Coluna | qualquer coluna Bluetooth com A2DP; AVRCP Absolute Volume para o controlo de volume partilhado |

### Testado com

| | |
|---|---|
| Computador | Dell OptiPlex 3000 com Proxmox: Home Assistant OS numa máquina virtual à qual os adaptadores Bluetooth são passados |
| Adaptador Bluetooth | UGREEN BT5.4 Adapter |
| Coluna | JBL Go 3, JBL GO |
| Telemóvel | HONOR Magic6 Pro |

## Instalação

1. Clique no botão **Adicionar repositório** acima ou adicione-o à mão: Home Assistant → **Definições → Add-ons →
   Loja de add-ons → ⋮ → Repositórios** → cole `https://github.com/jtk-works/ha-bt-audio` → **Adicionar**.
2. Encontre **BT Audio** na loja de add-ons e clique em **Instalar**. A imagem é construída no seu dispositivo, por
   isso a primeira instalação demora alguns minutos.
3. Clique em **Iniciar**, ative **Mostrar na barra lateral** e abra **BT Audio** a partir da barra lateral.

## Music Assistant: Snapcast

O BT Audio reproduz o que o Music Assistant envia para o seu servidor Snapcast. Configure-o uma vez:

1. No Music Assistant abra **Settings → Players → Player support → Add player support** e escolha **Snapcast**.
   Isto inicia o Snapserver integrado do Music Assistant. Deixe **Use existing Snapserver** (em Show Advanced
   Settings) desativado.
2. Não é preciso mais nada no Music Assistant: não precisa de Snapweb, Snapdroid nem da porta 1780. Os leitores
   aparecem sozinhos assim que o BT Audio ativa uma coluna.

Quando o Music Assistant funciona como add-on no mesmo Home Assistant, as predefinições do BT Audio já correspondem ao
seu Snapserver: anfitrião `127.0.0.1`, porta de áudio `1704`, porta de controlo `1705`. Se o Music Assistant
funcionar noutra máquina, introduza o endereço dessa máquina como anfitrião do Snapserver.

## Primeira configuração

1. **⚙ Definições → Ligação**: verifique o Snapserver (o do Music Assistant: anfitrião `127.0.0.1`, porta de áudio
   `1704`, porta de controlo `1705`) e introduza um **token do Music Assistant** (Music Assistant → o seu perfil de
   utilizador → token de acesso de longa duração).
2. **＋ Adicionar coluna**: escolha um adaptador livre, coloque a coluna em modo de emparelhamento, **Procurar**,
   **Emparelhar**.
3. No cartão da coluna: **Ativar no Snapcast / Music Assistant** e indique um nome de zona, por exemplo "Cozinha".
   O leitor "Cozinha BT" aparece no Music Assistant.
4. No Music Assistant escolha o leitor **Cozinha BT** e reproduza algo. Reproduzir/Pausa na coluna e o controlo de
   volume funcionam agora nos dois sentidos.

![Definições da coluna no BT Audio](docs/images/zone-en.png)

![Definições do BT Audio](docs/images/settings-en.png)

Cada zona é também um dispositivo numerado no Home Assistant, por isso pode controlá-la com automatizações. São
necessários o add-on **Mosquitto broker** e a integração **MQTT**.

![Entidades de uma zona no Home Assistant](docs/images/entities.png)

Os modos de volume, a intensidade do sinal, a retoma, o acesso a partir da rede local e a resolução de problemas
estão descritos no separador **Documentação** do add-on ([bt_audio/DOCS.md](bt_audio/DOCS.md), em inglês).

## Música do telemóvel

![Uma coluna a reproduzir música de um telemóvel](docs/images/phone-en.png)

1. Clique em **＋ Adicionar telemóvel** no painel e depois em **Tornar visível (60 s)**. Sem acesso ao painel, ligue em
   alternativa `switch.bt_audio_phone_pairing` no Home Assistant.
2. Abra as definições de Bluetooth do telemóvel e escolha o nome mostrado no painel.
3. Reproduza algo. O telemóvel ocupa a última coluna que tocou; no cartão do telemóvel pode escolher uma fixa.

Entretanto, o Music Assistant fica sem som. 2 segundos depois de o telemóvel parar, a música do Music Assistant volta
gradualmente. ⚙ Definições → **Telemóveis** altera estes tempos ou coloca o Music Assistant em pausa em vez de lhe
tirar o som. Os botões de volume do telemóvel movem o mesmo controlo, e as chamadas ficam no telemóvel.

Mais: [Música do telemóvel](bt_audio/DOCS.md#playing-from-a-phone) na documentação (em inglês).

## Idiomas

O painel usa o idioma do seu perfil do Home Assistant. Pode alterá-lo em ⚙ Definições → **Geral** → **Idioma**.
Disponíveis: Čeština, Dansk, Deutsch, English, Español, Français, Italiano, Magyar, Nederlands, Polski, Português,
Română, Slovenčina, Suomi, Svenska. Se faltar um idioma, é usado o inglês.

O inglês e o polaco são escritos pelo autor. As outras traduções são automáticas, por isso as correções são muito
bem-vindas: edite o ficheiro em [static/i18n](bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n) e abra um pull
request, ou abra um
[pedido de tradução](https://github.com/jtk-works/ha-bt-audio/issues/new?template=translation.yml).
Como adicionar um novo idioma está descrito em [CONTRIBUTING.md](CONTRIBUTING.md#adding-a-language).

Este README está disponível nos mesmos idiomas. A versão inglesa é a de referência; as outras são traduzidas a partir
dela e um teste verifica que acompanham cada alteração.

O próprio Home Assistant mostra a descrição do add-on, esta documentação e o registo de alterações apenas em inglês:
os add-ons não os podem traduzir.

## Origem da instalação e as suas definições

O Home Assistant identifica um add-on pela sua origem e pelo seu slug (`bt_audio`):

- instalado a partir deste repositório GitHub: `<hash>_bt_audio` (o hash vem do URL do repositório);
- copiado à mão para a partilha `/addons`: `local_bt_audio`.

As atualizações a partir da mesma origem mantêm as suas colunas e definições. **Mudar de origem** (local ↔ GitHub)
instala um add-on separado com as definições vazias. Os emparelhamentos mantêm-se, porque estão na pilha Bluetooth do
anfitrião. Nesse caso, introduza novamente as definições e use **Ativar no Snapcast** com **o mesmo nome de zona**: o
snapclient recebe o mesmo id e o Music Assistant reconhece o mesmo leitor. As duas cópias podem estar instaladas, mas
só uma pode estar em execução (partilham a porta 8765 e os adaptadores).

## Migração a partir do Bluetooth Audio Manager (BAM) 3.x

O BT Audio tem outro slug, por isso o Home Assistant trata-o como um add-on novo com as definições vazias.

1. Anote os nomes das zonas (p. ex. "Cozinha") e o token do Music Assistant do add-on antigo.
2. Pare e desinstale o add-on antigo: dois snapclients não podem partilhar um adaptador.
3. Instale o BT Audio como acima e introduza as definições.
4. As suas colunas continuam emparelhadas e aparecem na lista. Use **Ativar no Snapcast** com **o mesmo nome de
   zona** e o Music Assistant reconhece o mesmo leitor.

## História

Tudo começou com um adaptador Bluetooth USB que o Home Assistant não detetava por causa do seu kernel antigo. A
versão 1 era uma máquina Ubuntu à parte, com o kernel mais recente, que recebia o áudio do Snapcast e o enviava para
a coluna. A versão 2 dispensou o Ubuntu quando o kernel do Home Assistant OS passou a suportar o adaptador. A versão 3
levou tudo para um add-on do Home Assistant, e o BT Audio é a sua reformulação com painel próprio, integração com o
Music Assistant e traduções. A história completa está no [registo de alterações](bt_audio/CHANGELOG.md).

## Desenvolvimento

Consulte [CONTRIBUTING.md](CONTRIBUTING.md): servidor local simulado sem hardware Bluetooth, testes, versões e
traduções. A API REST está descrita em [docs/API.md](docs/API.md).

## Licença

[GPL-3.0](LICENSE). Pode usar, estudar, alterar e partilhar o BT Audio gratuitamente. Se distribuir uma versão
modificada, ela tem de continuar sob a GPL-3.0 e com o código-fonte disponível.

<!-- source: README.md 87c54f25e72f -->
