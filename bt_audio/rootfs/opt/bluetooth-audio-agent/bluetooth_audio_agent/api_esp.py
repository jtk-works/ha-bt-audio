"""API: ESP32 boards as Bluetooth adapters over Wi-Fi (esp_adapters.py)."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator

from .context import api_error, broadcast, esp, esp_flash, store
from .esp_catalog import CatalogError
from .esp_flash import FlashError
from .esp_protocol import EspError

router = APIRouter()


class EspAdd(BaseModel):
    host: str = Field(min_length=1, max_length=253, pattern=r'^[A-Za-z0-9._-]+$')


class EspUpdate(BaseModel):
    buffer_ms: Optional[int] = Field(None, ge=0, le=300)
    quality: Optional[Literal['high', 'medium', 'low']] = None


class EspOption(BaseModel):
    id: str = Field(min_length=1, max_length=23, pattern=r'^[a-z0-9_]+$')
    value: int = Field(ge=-128, le=127)


class EspWifi(BaseModel):
    ssid: str = Field(min_length=1, max_length=32)
    password: str = Field('', max_length=64)  # empty = an open network
    later: bool = False  # only save it, for the day the present network is gone (not over USB)

    @model_validator(mode='after')
    def fits(self):
        if len(self.ssid.encode()) > 32 or 0 < len(self.password.encode()) < 8 or len(self.password.encode()) > 64:
            raise ValueError('name: up to 32 bytes; password: none, or 8 to 63 characters')
        return self


class UsbPort(BaseModel):
    port: str = Field(min_length=1, max_length=200)
    confirmed: bool = False  # the user knows that the port, which was there before, belongs to the ESP32


class UsbWrite(UsbPort):
    role: Literal['radio', 'wifi', 'single']
    board: str = Field(max_length=100)
    radio: str = Field('', max_length=100)  # the Bluetooth board chosen for a Wi-Fi board
    erase: bool = False
    slow: bool = False


@router.get('/api/v1/esp/catalog')
async def esp_catalog():
    """Boards that can be chosen, and the version of the firmware there is for them."""
    await esp.catalog.refresh()
    return esp.catalog.public()


@router.get('/api/v1/esp/wiring/{board}.svg')
@router.get('/api/v1/esp/wiring/{board}/{radio}.svg')
async def esp_wiring(board: str, radio: str = ''):
    try:
        drawing = await esp.catalog.drawing(board, radio)
    except CatalogError as e:
        raise api_error(404 if e.code == 'damaged' else 502, 'esp_no_program', str(e)) from e
    # Opened as a page, a drawing from the internet must not run scripts on the address of Home Assistant.
    headers = {
        'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        'Cache-Control': 'no-cache',
    }
    return Response(drawing, media_type='image/svg+xml', headers=headers)


# ---------------------------------------------------------------------- a board on USB: esp_flash.py


async def usb(action):
    try:
        await action
    except FlashError as e:
        if e.code == 'confirm':
            raise api_error(409, 'esp_usb_confirm', 'The device on this port was there before; confirm it') from e
        if e.code == 'radio':
            raise api_error(409, 'esp_usb_radio', 'This is another radio, such as a Zigbee stick') from e
        if e.code == 'busy':
            raise api_error(409, 'esp_usb_busy', 'An ESP32 is being written or set up right now') from e
        if e.code in ('board', 'no_program'):
            raise api_error(404, 'esp_no_program', 'There is no firmware for this board') from e
        raise api_error(409, 'esp_usb_gone', 'There is no such board on USB') from e
    return await esp_flash.public()


@router.get('/api/v1/esp/usb')
async def usb_state():
    return await esp_flash.public()


@router.post('/api/v1/esp/usb')
async def open_usb():
    """The window opened: ports that are there now need a confirmation before they are used."""
    return await usb(esp_flash.open())


@router.delete('/api/v1/esp/usb')
async def close_usb():
    return await usb(esp_flash.close())


@router.post('/api/v1/esp/usb/write')
async def write_usb(p: UsbWrite):
    return await usb(esp_flash.write(p.port, p.role, p.board, p.erase, p.slow, p.confirmed, p.radio))


@router.post('/api/v1/esp/usb/setup')
async def set_up_usb(p: UsbPort):
    return await usb(esp_flash.set_up(p.port, p.confirmed))


@router.post('/api/v1/esp/usb/networks')
async def usb_networks():
    return await usb(esp_flash.search_again())


@router.post('/api/v1/esp/usb/wifi')
async def usb_wifi(p: EspWifi):
    return await usb(esp_flash.join(p.ssid, p.password))


@router.post('/api/v1/esp/usb/keep-wifi')
async def usb_keep_wifi():
    return await usb(esp_flash.keep_wifi())


@router.delete('/api/v1/esp/expected/{name}')
async def forget_expected_esp(name: str):
    if name not in store.esp_expected:
        raise api_error(404, 'esp_not_found', 'ESP32 not found')
    await esp.forget_expected(name)
    return {'ok': True}


@router.get('/api/v1/esp/search')
async def search_esp():
    """Boards in the network that are not added yet."""
    return {'found': await esp.search()}


@router.post('/api/v1/esp')
async def add_esp(p: EspAdd):
    try:
        board = await esp.add(p.host)
    except EspError as e:
        if e.code == 'claimed':
            raise api_error(409, 'esp_claimed', 'This ESP32 belongs to another BT Audio', host=p.host) from e
        raise api_error(502, 'esp_unreachable', f'No ESP32 at {p.host}: {e}', host=p.host) from e
    await broadcast()
    return {'ok': True, 'address': board.address}


@router.patch('/api/v1/esp/{address}')
async def update_esp(address: str, p: EspUpdate):
    if address.upper() not in store.esp_adapters:
        raise api_error(404, 'esp_not_found', 'ESP32 not found')
    await esp.update(address.upper(), p.buffer_ms, p.quality)
    return {'ok': True}


@router.post('/api/v1/esp/{address}/option')
async def set_esp_option(address: str, p: EspOption):
    """A setting that the board offers (`options` in the status). Takes 3 s when the board tries it first."""
    address = address.upper()
    if address not in store.esp_adapters:
        raise api_error(404, 'esp_not_found', 'ESP32 not found')
    try:
        kept = await esp.set_option(address, p.id, p.value)
    except EspError as e:
        if e.code == 'option':
            raise api_error(400, 'esp_option', f'The ESP32 did not accept the setting: {e}') from e
        raise api_error(502, 'esp_no_connection', f'The ESP32 does not answer: {e}') from e
    if not kept:
        raise api_error(409, 'esp_option_back', 'The ESP32 went back to the previous value')
    return {'ok': True}


@router.post('/api/v1/esp/{address}/update')
async def install_esp(address: str):
    """Writes the newer program to the board. The progress is in the status (`esp_adapters`)."""
    if address.upper() not in store.esp_adapters:
        raise api_error(404, 'esp_not_found', 'ESP32 not found')
    if not esp.install(address.upper()):
        raise api_error(409, 'esp_no_update', 'No update for this ESP32, or it already runs')
    return {'ok': True}


def ready_for_wifi(address: str) -> str:
    address = address.upper()
    if address not in store.esp_adapters:
        raise api_error(404, 'esp_not_found', 'ESP32 not found')
    if address in esp.updates:
        raise api_error(409, 'esp_updating', 'The ESP32 gets a new program right now')
    if next(b['needs_cable'] for b in esp.public() if b['address'] == address):
        raise api_error(409, 'esp_needs_cable', 'This firmware cannot change its Wi-Fi over Wi-Fi')
    return address


@router.get('/api/v1/esp/{address}/networks')
async def esp_networks(address: str):
    """The Wi-Fi networks the board hears. Takes about 3 s."""
    address = ready_for_wifi(address)
    try:
        return {'networks': await esp.networks(address)}
    except EspError as e:
        raise api_error(502, 'esp_no_answer', f'The ESP32 sent no networks: {e}') from e


@router.post('/api/v1/esp/{address}/wifi')
async def change_esp_wifi(address: str, p: EspWifi):
    """The answer comes before the board tries the network; an event tells how it ended."""
    address = ready_for_wifi(address)
    try:
        await esp.change_wifi(address, p.ssid, p.password, p.later)
    except EspError as e:
        raise api_error(502, 'esp_no_answer', f'The ESP32 did not take the network: {e}') from e
    return {'ok': True}


def ours(address: str) -> str:
    if address.upper() not in store.esp_adapters:
        raise api_error(404, 'esp_not_found', 'ESP32 not found')
    return address.upper()


@router.post('/api/v1/esp/{address}/trial')
async def start_esp_trial(address: str):
    """Counts 10 minutes of music and what goes wrong in them; `esp_adapters[].trial` in the status."""
    esp.start_trial(ours(address))
    await broadcast()
    return {'ok': True}


@router.get('/api/v1/esp/{address}/report')
async def esp_report(address: str):
    """The text the user can attach to an issue, and the address of the form. Nothing is sent."""
    return await esp.report(ours(address))


@router.delete('/api/v1/esp/{address}')
async def remove_esp(address: str):
    if address.upper() not in store.esp_adapters:
        raise api_error(404, 'esp_not_found', 'ESP32 not found')
    if address.upper() in esp.updates:
        raise api_error(409, 'esp_updating', 'The ESP32 gets a new program right now')
    await esp.remove(address.upper())
    return {'ok': True}
