"""Player name of a zone in Snapcast / Music Assistant.

Without it MA shows the add-on container hostname (e.g. "local-bt-audio"), because snapclient only sets --hostID.
"""

from __future__ import annotations

AUTO_NAME = 'BT Audio'
DEFAULT_SUFFIX = 'BT'  # the "Player name suffix" setting (Settings.player_name_suffix)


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
