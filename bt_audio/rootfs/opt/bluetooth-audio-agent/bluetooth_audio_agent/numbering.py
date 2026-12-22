"""Zone numbers: what Home Assistant entities are tied to (ha_mqtt.py), so a renamed zone or a replaced speaker keeps
its automations working."""

from __future__ import annotations

from itertools import count


def assign_numbers(zones) -> None:
    """Gives zones without a number, or with one an older zone has, the lowest free number (oldest zone first)."""
    used, missing = set(), []
    for zone in sorted(zones, key=lambda z: z.created_at):
        if zone.number and zone.number not in used:
            used.add(zone.number)
        else:
            missing.append(zone)
    for zone in missing:
        zone.number = next(n for n in count(1) if n not in used)
        used.add(zone.number)


def set_number(zones, zone, number: int) -> None:
    """Changes a zone's number; the zone that has it now takes this zone's old number."""
    for other in zones:
        if other.id != zone.id and other.number == number:
            other.number = zone.number
    zone.number = number
