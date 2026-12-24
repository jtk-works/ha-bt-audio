"""Persistent WebSocket connection to Music Assistant (`/ws`).

Protocol (MA 2.x, stable branch):
- after connecting the server sends a ServerInfoMessage (server_id, server_version, status, ...);
- authentication with the `auth` command, args {"token": ...} (the Authorization header is NOT read on /ws);
- command: {"message_id", "command", "args"}; result: {"message_id", "result", "partial"};
  error: {"message_id", "error_code", "details"}; event: {"event", "object_id", "data"}.
"""

from __future__ import annotations

import asyncio
import json
import re
from urllib.parse import urlparse

import aiohttp

from .naming import player_name

INVALID_COMMAND = 12
COMMANDS = {
    'play': 'players/cmd/play',
    'pause': 'players/cmd/pause',
    'next': 'players/cmd/next',
    'previous': 'players/cmd/previous',
    'volume': 'players/cmd/volume_set',
}
# Older MA versions (old names used by BAM 3.2.x) – tried only when the new name returns "Invalid command".
LEGACY_COMMANDS = {
    'play': 'players/cmd_play',
    'pause': 'players/cmd_pause',
    'next': 'players/cmd_next',
    'previous': 'players/cmd_previous',
    'volume': 'players/cmd_volume_set',
}


DEFAULT_URL = 'http://127.0.0.1:8095'  # the MA add-on and BT Audio both run on the host network


def ma_player_id(snapclient_id: str) -> str:
    """Player id that MA gives a Snapcast client (providers/snapcast/provider.py:
    `"ma_" + re.sub(r"\\W+", "", snap_client_id)`), e.g. `bam-kuchnia` -> `ma_bamkuchnia`."""
    return 'ma_' + re.sub(r'\W+', '', snapclient_id or '')


def normalize_url(url: str | None) -> str:
    """Empty = default; no scheme (e.g. `homeassistant.local:8095`) = http://."""
    url = (url or '').strip().rstrip('/') or DEFAULT_URL
    return url if '://' in url else 'http://' + url


class MAError(RuntimeError):
    def __init__(self, code, details):
        super().__init__(f'MA error {code}: {details}')
        self.code = code
        self.details = details


def identity_fields(p: dict) -> list:
    """Parts of an MA player that identify its device: `device_info` and fields named like `*protocol*`.
    Group fields (`group_members`, `synced_to`…) are left out: they list other players."""
    return [v for k, v in p.items() if k == 'device_info' or 'protocol' in k.lower()]


def _contains(value, wanted: set) -> bool:
    """True when a string equal to one of `wanted` is anywhere in nested dicts / lists / tuples."""
    if isinstance(value, str):
        return value in wanted
    if isinstance(value, dict):
        return any(_contains(v, wanted) for v in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_contains(v, wanted) for v in value)
    return False


def player_state(p: dict) -> str:
    return str(p.get('playback_state') or p.get('state') or 'unknown').lower()


def is_grouped(p):
    """Whether the MA player plays in a group/sync. The field names differ between MA versions."""
    if not p:
        return False
    if p.get('synced_to'):
        return True
    own = p.get('player_id')
    return any(m != own for key in ('group_childs', 'group_members') for m in (p.get(key) or []))


def now_playing(p):
    """Title and artist of the MA player's current media (MA Player.current_media), for the card."""
    media = (p or {}).get('current_media') or {}
    title = media.get('title')
    return {'title': title, 'artist': media.get('artist') or None} if title else None


class MusicAssistantClient:
    def __init__(self, store=None):
        self.store = store
        self.players: dict[str, dict] = {}
        self.connected = False
        self.server_info: dict = {}
        self.core_status: str | None = None
        self.last_error: str | None = None
        self.on_connected: list = []  # async callbacks()
        self.on_disconnected: list = []  # async callbacks()
        self.on_core_state: list = []  # async callbacks(status)
        self.on_player_changed: list = []  # callbacks()
        self._ws = None
        self._pending: dict[str, asyncio.Future] = {}
        self._partial: dict[str, list] = {}
        self._next_id = 0
        self._task: asyncio.Task | None = None

    def config(self):
        """URL and token from the BT Audio settings (⚙ in the panel, stored in /data/state.json)."""
        s = self.store.settings
        return normalize_url(s.music_assistant_url), s.music_assistant_token or ''

    def _event(self, level, message, code, **data):
        if self.store:
            self.store.event(level, 'music_assistant', message, code=code, **data)

    def start(self):
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def restart(self):
        """After the URL/token changed in the settings: close the connection and connect again."""
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self.connected = False
        self.last_error = None
        self.start()

    async def _run(self):
        delay = 2
        while True:
            url, token = self.config()
            p = urlparse(url)
            wsurl = ('wss' if p.scheme == 'https' else 'ws') + '://' + p.netloc + '/ws'
            was_connected = False
            try:
                async with aiohttp.ClientSession() as session:
                    ws = await asyncio.wait_for(session.ws_connect(wsurl, heartbeat=20), 10)
                    async with ws:
                        first = await ws.receive_json(timeout=10)
                        if 'error_code' in first:
                            raise MAError(first.get('error_code'), first.get('details'))
                        self.server_info = first
                        self.core_status = str(first.get('status') or '').lower() or None
                        self._ws = ws
                        reader = asyncio.create_task(self._read(ws))
                        try:
                            if token:
                                try:
                                    await self.command('auth', {'token': token})
                                except MAError as exc:
                                    if exc.code != INVALID_COMMAND:
                                        raise
                                    # Older MA without the token system.
                            await self._load_players()
                            self.connected = was_connected = True
                            self.last_error = None
                            delay = 2
                            self._event(
                                'info',
                                'Connected to Music Assistant',
                                'ma.connected',
                                server_version=first.get('server_version'),
                                players=len(self.players),
                                status=self.core_status,
                            )
                            for cb in self.on_connected:
                                await cb()
                            await reader
                        finally:
                            reader.cancel()
            except (
                aiohttp.ClientError,
                asyncio.TimeoutError,
                OSError,
                ConnectionError,
                MAError,
                ValueError,
                TypeError,
            ) as exc:
                message = f'{type(exc).__name__}: {exc}'
                if message != self.last_error:
                    self._event(
                        'warning', 'Cannot connect to Music Assistant', 'ma.unreachable', url=wsurl, error=message
                    )
                self.last_error = message
            finally:
                self.connected = False
                self._ws = None
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(ConnectionError('Music Assistant connection closed'))
                self._pending.clear()
                self._partial.clear()
                if was_connected:
                    self._event('warning', 'Disconnected from Music Assistant (restart/update?)', 'ma.disconnected')
                    for cb in self.on_disconnected:
                        await cb()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)

    async def _read(self, ws):
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                continue
            d = json.loads(msg.data)
            mid = d.get('message_id')
            if mid is not None and str(mid) in self._pending:
                mid = str(mid)
                if 'error_code' in d:
                    self._finish(mid, error=MAError(d.get('error_code'), d.get('details') or d.get('error_message')))
                elif d.get('partial'):
                    self._partial.setdefault(mid, []).extend(d.get('result') or [])
                else:
                    result = d.get('result')
                    if mid in self._partial:
                        result = self._partial.pop(mid) + list(result or [])
                    self._finish(mid, result=result)
            elif 'event' in d:
                await self._handle_event(d.get('event'), d.get('object_id'), d.get('data'))
        raise ConnectionError('Music Assistant WebSocket closed')

    def _finish(self, mid, result=None, error=None):
        fut = self._pending.pop(mid, None)
        if fut and not fut.done():
            fut.set_exception(error) if error else fut.set_result(result)

    async def _handle_event(self, event, object_id, data):
        if event in ('player_added', 'player_updated') and isinstance(data, dict) and data.get('player_id'):
            self.players[data['player_id']] = data
            for changed in self.on_player_changed:
                changed()
        elif event == 'player_removed' and object_id:
            self.players.pop(object_id, None)
        elif event == 'core_state_updated':
            status = data.get('status') if isinstance(data, dict) else data
            self.core_status = str(status or '').lower() or None
            for cb in self.on_core_state:
                await cb(self.core_status)

    async def _load_players(self):
        players = await self.command('players/all') or []
        self.players = {p['player_id']: p for p in players if isinstance(p, dict) and p.get('player_id')}

    async def command(self, command, args=None, timeout=15):
        if self._ws is None:
            raise ConnectionError('Not connected to Music Assistant')
        self._next_id += 1
        mid = f'bam-{self._next_id}'
        fut = asyncio.get_running_loop().create_future()
        self._pending[mid] = fut
        await self._ws.send_json({'message_id': mid, 'command': command, 'args': args or {}})
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(mid, None)

    async def test(self):
        return {
            'ok': self.connected,
            'server_version': self.server_info.get('server_version'),
            'status': self.core_status,
            'players': len(self.players),
            'error': None if self.connected else self.last_error,
        }

    def match(self, z):
        """MA player of a zone (from the cache, no network request)."""
        return self.find(z)[0]

    def match_kind(self, z):
        """How the zone's player was found: 'id', 'snapcast', 'name' or None (for diagnostics)."""
        return self.find(z)[1]

    def find(self, z):
        """(player, how it was found). Exact values only, never substrings (`bam-kuchnia` vs `bam-kuchnia-2`):

        1. id: the manual `music_assistant_player_id`, or `ma_<snapclient_id>` (the id older MA versions gave);
        2. snapcast: newer MA versions give new players an id like `p109384292881b` and keep `ma_…` as the protocol
           id; the snapclient id is in `device_info` identifiers. Only identity fields are searched, never group
           fields, so a grouped partner (listing our id in `group_members`) is not taken;
        3. name: the only player named like the zone's player name (BT Audio sets it in Snapcast).
        """
        if not self.connected:
            return None, None
        protocol_id = ma_player_id(z.snapclient_id) if z.snapclient_id else None
        for wanted in (z.music_assistant_player_id, protocol_id):
            if wanted and wanted in self.players:
                return self.players[wanted], 'id'
        wanted = {v for v in (z.snapclient_id, protocol_id) if v}
        if wanted:
            for p in self.players.values():
                if any(_contains(v, wanted) for v in identity_fields(p)):
                    return p, 'snapcast'
        name = self._player_name(z)
        named = [p for p in self.players.values() if name and name in (p.get('name'), p.get('display_name'))]
        if len(named) == 1:
            return named[0], 'name'
        return None, None

    def _player_name(self, z):
        if self.store is None:
            return None
        return player_name(z, self.store.zones.values(), self.store.settings.player_name_suffix)

    def summary(self):
        """MA players for the diagnostics bundle: ids, names and identity fields only."""
        keys = ('player_id', 'provider', 'name', 'display_name', 'type', 'available', 'device_info')
        return [
            {k: v for k, v in p.items() if k in keys or 'protocol' in k.lower()}
            for p in sorted(self.players.values(), key=lambda p: str(p.get('player_id')))
        ]

    async def action(self, pid, action, value=None):
        args = {'player_id': pid}
        if action == 'volume':
            args['volume_level'] = int(value)
        try:
            return await self.command(COMMANDS[action], args)
        except MAError as exc:
            if exc.code != INVALID_COMMAND:
                raise
            return await self.command(LEGACY_COMMANDS[action], args)
