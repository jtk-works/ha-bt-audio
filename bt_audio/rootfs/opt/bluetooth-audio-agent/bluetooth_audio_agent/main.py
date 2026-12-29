"""The FastAPI application: Ingress filter, routers, wiring of the modules, start and stop, status and WebSocket."""

from __future__ import annotations
import asyncio
import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from . import __version__, api_devices, api_esp, api_phones, api_settings, api_zones
from .access import IngressOnly
from .adapters import esp_adapters_changed, link_history, refresh_adapters, track_connection
from .context import audio, bluez, broadcast, esp, esp_flash, ma, phones, snapcast, store, supervisors, usb_watch
from .ha_entities import ha_mqtt
from .monitor import monitor
from .speaker_buttons import on_avrcp_command
from .status import status

broadcast.status = status
broadcast.listeners.append(ha_mqtt.changed)
ma.on_player_changed.append(ha_mqtt.changed)  # play/pause shows in Home Assistant at once, not at the next tick
bluez.on_connection.append(track_connection)
bluez.on_avrcp_command = on_avrcp_command
esp.on_change = esp_adapters_changed


@asynccontextmanager
async def lifespan(_app):
    # Settings live in /data/state.json and are changed in the panel (⚙), not in the add-on configuration.
    await bluez.init()
    await refresh_adapters()
    store.save()
    await phones.cleanup()
    esp.start()
    ma.start()
    snapcast.start()
    ha_mqtt.start()
    for z in store.zones.values():
        supervisors.start(z.id)
    monitor_task = asyncio.create_task(monitor())  # noqa: F841  (the name keeps the task from being collected)
    yield
    await phones.stop_pairing()
    await phones.cleanup()
    usb_watch.stop()
    await esp_flash.stop()
    await esp.stop()
    await ha_mqtt.stop()  # marks the entities as unavailable


app = FastAPI(title='BT Audio', version=__version__, lifespan=lifespan)
STATIC_DIR = Path(__file__).resolve().parent.parent / 'static'
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


def panel_version(folder):
    # The version alone is not enough: a Rebuild changes the files but not the number, and the browser would run the old
    # app.js and translations with the new page.
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        digest.update(path.relative_to(folder).as_posix().encode() + b'\0' + path.read_bytes())
    return f'{__version__}-{digest.hexdigest()[:8]}'


PANEL_VERSION = panel_version(STATIC_DIR)
for api in (api_settings, api_devices, api_esp, api_phones, api_zones):
    app.include_router(api.router)

rejected_clients = set()


def _log_rejected(ip, path):
    if ip not in rejected_clients:  # once per address: LAN scanners must not flood the events
        rejected_clients.add(ip)
        store.event(
            'warning',
            'security',
            'Rejected a connection from outside HA Ingress',
            code='security.rejected',
            ip=ip,
            path=path,
        )


app.add_middleware(IngressOnly, allow_lan=lambda: store.settings.allow_lan_api, on_reject=_log_rejected)


@app.get('/api/v1/health')
async def health():
    return {'ok': True, 'version': __version__, 'music_assistant': ma.connected, 'snapcast_control': snapcast.connected}


@app.get('/api/v1/status')
async def get_status():
    await bluez.refresh_devices()
    await refresh_adapters()
    return status()


@app.get('/api/v1/diagnostics/audio')
async def diag_audio():
    return await audio.diagnostics()


@app.get('/api/v1/diagnostics/bluetooth')
async def diag_bt():
    return {
        'adapters': [x.model_dump() for x in store.adapters.values()],
        'paired': [x.model_dump() for x in store.devices.values()],
        'discovered': [x.model_dump() for x in store.discovered.values()],
    }


@app.get('/api/v1/diagnostics/bundle')
async def bundle():
    return {
        'status': status(),
        'audio': await audio.diagnostics(),
        'esp_adapters': esp.diagnostics(),
        'esp_logs': await esp.logs(),
        'sound_usb': usb_watch.diagnostics(),
        'links': list(link_history),  # signal of the connected devices
        'phone_players': await bluez.player_diagnostics(),
        'music_assistant_players': ma.summary(),
        'secrets_redacted': True,
    }


@app.websocket('/ws')
async def ws(w: WebSocket):
    await w.accept()
    broadcast.clients.append(w)
    await w.send_json({'type': 'status', 'data': status()})
    try:
        while True:
            await w.receive_text()
    except WebSocketDisconnect:
        if w in broadcast.clients:
            broadcast.clients.remove(w)


@app.get('/', response_class=HTMLResponse)
async def ui():
    # ?v=<PANEL_VERSION> in the app.js/app.css links: the browser does not keep the old UI cached.
    html = (STATIC_DIR / 'index.html').read_text('utf-8')
    return HTMLResponse(html.replace('{{VERSION}}', PANEL_VERSION), headers={'Cache-Control': 'no-cache'})
