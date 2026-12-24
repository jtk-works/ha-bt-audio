"""Panel and API only through HA Ingress (access.py); ASGI calls through the whole main.app, no network."""

import json

import pytest

from bluetooth_audio_agent import context, main

INGRESS = '172.30.32.2'
LAN = '192.168.1.50'


async def http_get(path, client_ip, headers=()):
    scope = {
        'type': 'http',
        'asgi': {'version': '3.0'},
        'http_version': '1.1',
        'method': 'GET',
        'scheme': 'http',
        'path': path,
        'raw_path': path.encode(),
        'query_string': b'',
        'root_path': '',
        'headers': [(k.encode(), v.encode()) for k, v in headers],
        'client': (client_ip, 50000),
        'server': ('192.168.1.10', 8765),
    }
    sent = []

    async def receive():
        return {'type': 'http.request', 'body': b'', 'more_body': False}

    async def send(message):
        sent.append(message)

    await main.app(scope, receive, send)
    status = next(m['status'] for m in sent if m['type'] == 'http.response.start')
    body = b''.join(m.get('body', b'') for m in sent if m['type'] == 'http.response.body')
    return status, body


async def ws_connect(client_ip):
    scope = {
        'type': 'websocket',
        'asgi': {'version': '3.0'},
        'scheme': 'ws',
        'path': '/ws',
        'raw_path': b'/ws',
        'query_string': b'',
        'root_path': '',
        'headers': [],
        'client': (client_ip, 50001),
        'server': ('192.168.1.10', 8765),
        'subprotocols': [],
    }
    sent = []

    async def receive():
        return {'type': 'websocket.connect'}

    async def send(message):
        sent.append(message)

    await main.app(scope, receive, send)
    return sent[0]


@pytest.fixture(autouse=True)
def lan_off():
    context.store.settings.allow_lan_api = False
    yield
    context.store.settings.allow_lan_api = False


async def test_ingress_and_localhost_allowed():
    for ip in (INGRESS, '127.0.0.1'):
        status, body = await http_get('/api/v1/status', ip)
        assert status == 200 and 'zones' in json.loads(body)


async def test_lan_rejected_but_health_open():
    status, body = await http_get('/api/v1/status', LAN)
    assert status == 403 and 'Home Assistant' in body.decode()
    assert (await http_get('/', LAN))[0] == 403
    assert (await http_get('/api/v1/health', LAN))[0] == 200
    assert any(e.type == 'security' and e.data.get('ip') == LAN for e in context.store.events)


async def test_forwarded_header_does_not_bypass():
    status, _ = await http_get('/api/v1/status', LAN, headers=[('x-forwarded-for', INGRESS)])
    assert status == 403


async def test_websocket_from_lan_closed():
    assert await ws_connect(LAN) == {'type': 'websocket.close', 'code': 1008}


async def test_lan_allowed_when_enabled_in_settings():
    context.store.settings.allow_lan_api = True
    assert (await http_get('/api/v1/status', LAN))[0] == 200
    assert 'allow_lan_api' in context.store.settings.public()
