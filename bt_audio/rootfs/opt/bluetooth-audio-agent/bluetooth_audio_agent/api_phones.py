"""API: phones that play on the zones (connecting and forgetting them: api_devices.py)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .context import api_error, broadcast, phones, store

router = APIRouter()


class PhoneUpdate(BaseModel):
    zone_id: str | None = None  # None = no zone of its own


@router.post('/api/v1/phones/pairing')
async def start_pairing(adapter_id: str | None = None):
    """Make an adapter visible to phones for `phone_pairing_seconds`; a phone that pairs then may play here."""
    if adapter_id and adapter_id not in store.adapters:
        raise api_error(400, 'adapter_not_found', 'Adapter not found')
    try:
        await phones.start_pairing(adapter_id)
    except RuntimeError as e:
        raise api_error(502, 'phone_pairing_failed', f'Could not make the adapter visible: {e}', error=str(e)) from e
    return {'ok': True, **phones.pairing_status()}


@router.delete('/api/v1/phones/pairing')
async def stop_pairing():
    await phones.stop_pairing()
    return {'ok': True}


@router.put('/api/v1/phones/{mac}')
async def update_phone(mac: str, adapter_id: str, p: PhoneUpdate):
    phone = store.phones.get(store.key(adapter_id, mac))
    if not phone:
        raise api_error(404, 'phone_not_found', 'Phone not found')
    if p.zone_id and p.zone_id not in store.zones:
        raise api_error(404, 'zone_not_found', 'Zone not found')
    phone.zone_id = p.zone_id or None
    store.save()
    await phones.reconcile()  # a phone that plays moves to its new speaker at once
    await broadcast()
    return phone
