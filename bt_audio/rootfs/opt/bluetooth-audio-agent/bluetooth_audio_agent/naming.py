"""Player name of a zone in Snapcast / Music Assistant, names of ESP32 boards, and the name phones see for an adapter.

Without a player name MA shows the add-on container hostname (e.g. "local-bt-audio"), because snapclient only sets --hostID.
"""

from __future__ import annotations

import re

AUTO_NAME = 'BT Audio'
DEFAULT_SUFFIX = 'BT'  # the "Player name suffix" setting (Settings.player_name_suffix)
VISIBLE_BYTES = 48  # the kernel sends no more of the name to a phone that searches

# Names of ESP32 boards, in the order they are given: stars and myths. Short, the same in every language, and nobody in
# the house is called like that, so they do not mix with "Anna's phone" or with a zone.
BOARD_NAMES = (
    'Luna Atlas Nova Orion Iris Titan Vega Apollo Juno Zeus Stella Mars Aurora Hector Diana Neptun Lyra Castor Flora '
    'Triton Maia Helios Venus Ajax Clio Saturn Hera Perseus Selene Pluto Daphne Argo Gaia Hermes Calypso Pollux Rhea '
    'Altair Minerva Jason Electra Uranus Thalia Rigel Pandora Hades Medea Cosmo Fortuna Phoenix'
).split()


def board_name(taken) -> str:
    """The first free name; after 50 boards only a number."""
    taken = {name.casefold() for name in taken}
    names = [*BOARD_NAMES, *(str(n) for n in range(len(BOARD_NAMES) + 1, len(BOARD_NAMES) + len(taken) + 2))]
    return next(name for name in names if name.casefold() not in taken)


def player_name(zone, zones, suffix: str = DEFAULT_SUFFIX) -> str:
    """Manual name > "<zone name> <suffix>" > "BT Audio", "BT Audio 2"… (unnamed zones, in creation order)."""
    if zone.ma_name and zone.ma_name.strip():
        return zone.ma_name.strip()
    if zone.name.strip():
        return f'{zone.name.strip()} {(suffix or "").strip()}'.strip()
    unnamed = sorted(
        (z for z in zones if not (z.ma_name or '').strip() and not z.name.strip()),
        key=lambda z: (z.created_at, z.id),
    )
    ids = [z.id for z in unnamed]
    number = ids.index(zone.id) + 1 if zone.id in ids else len(ids) + 1
    return AUTO_NAME if number == 1 else f'{AUTO_NAME} {number}'


def visible_name(adapter, adapters, names: dict[str, str]) -> str:
    """What a phone shows: "Homeassistant - UGREEN BT5.4 Adapter" instead of BlueZ's "homeassistant #2".

    `names`: Settings.adapter_names. English, because only the browser knows the language of the panel."""

    def full(a) -> str:
        host = re.sub(r' #\d+$', '', a.name).strip() or 'Homeassistant'
        automatic = a.hardware or ('Built-in Bluetooth' if a.builtin else 'Bluetooth adapter')
        return f'{host[0].upper()}{host[1:]} - {names.get((a.address or "").upper()) or automatic}'

    name, end = full(adapter), ''
    if sum(full(a) == name for a in adapters) > 1 and adapter.address:
        end = ' ' + adapter.address.replace(':', '')[-4:]  # not the hci number: it may change after a restart
    return name.encode()[: VISIBLE_BYTES - len(end)].decode(errors='ignore').rstrip() + end
