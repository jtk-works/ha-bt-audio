"""Panel and API only through Home Assistant Ingress.

The add-on uses host_network, so uvicorn on 0.0.0.0:8765 is reachable from the whole LAN without a login.
HA Ingress (behind the HA login) always connects from the Supervisor address 172.30.32.2 – only that address
(and localhost, for scripts/dev.ps1) is let through. The filter looks at the TCP peer address; uvicorn runs without
--proxy-headers, so an X-Forwarded-For header cannot change it. Exception: the `allow_lan_api` setting (⚙).
"""

from __future__ import annotations

INGRESS_CLIENTS = frozenset({'172.30.32.2', '127.0.0.1', '::1'})
OPEN_PATHS = frozenset({'/api/v1/health'})  # Supervisor watchdog; reveals nothing
REJECT_TEXT = (
    'Open BT Audio from the Home Assistant sidebar (Ingress). Local network access can be enabled in ⚙ Settings.'
)


class IngressOnly:
    """Plain ASGI middleware (HTTP and WebSocket)."""

    def __init__(self, app, allow_lan, on_reject):
        self.app = app
        self.allow_lan = allow_lan  # () -> bool, read on every connection (a change in ⚙ applies at once)
        self.on_reject = on_reject  # (ip, path) -> None

    def allowed(self, scope) -> bool:
        ip = (scope.get('client') or ('',))[0]
        return ip in INGRESS_CLIENTS or scope.get('path') in OPEN_PATHS or self.allow_lan()

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket') or self.allowed(scope):
            return await self.app(scope, receive, send)
        self.on_reject((scope.get('client') or ('?',))[0], scope.get('path', ''))
        if scope['type'] == 'websocket':
            await receive()  # websocket.connect
            await send({'type': 'websocket.close', 'code': 1008})
            return
        body = REJECT_TEXT.encode('utf-8')
        await send(
            {
                'type': 'http.response.start',
                'status': 403,
                'headers': [
                    (b'content-type', b'text/plain; charset=utf-8'),
                    (b'content-length', str(len(body)).encode()),
                ],
            }
        )
        await send({'type': 'http.response.body', 'body': body})
