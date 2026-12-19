"""Snapserver JSON-RPC client (TCP, port 1705 by default, newline-delimited messages).

Used for volume sync:
- Music Assistant sets a Snapcast client's volume -> the server sends us `Client.OnVolumeChanged`.
  (Snapserver does not notify the client that made the change, so our own `Client.SetVolume`
  calls do not come back to us as an echo.)
- Speaker button -> `Client.SetVolume` from us -> Music Assistant sees the change (it polls the server every ~5 s).
Also sets the client name (player name in MA) and latency (speakers in an MA group playing in sync).
"""

from __future__ import annotations

import asyncio
import json


class SnapcastControl:
    def __init__(self, store, host_port, on_volume):
        self.store = store
        self.host_port = host_port  # function returning (host, port) from the current settings
        self.on_volume = on_volume  # async callback(client_id, percent, muted)
        self.connected = False
        self.volumes: dict[str, dict] = {}  # client_id -> {"percent": int, "muted": bool}
        self.names: dict[str, str] = {}  # client_id -> config.name (player name shown in Music Assistant)
        self.latencies: dict[str, int] = {}  # client_id -> config.latency (ms)
        self.last_error: str | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._next_id = 0
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def restart(self) -> None:
        """After the control host/port changed in the settings."""
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self.connected = False
        self.last_error = None
        self.start()

    async def _run(self) -> None:
        delay = 2
        while True:
            host, port = self.host_port()
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 5)
            except (OSError, asyncio.TimeoutError) as exc:
                self._report_error(
                    "snapcast.unreachable",
                    f"Cannot connect to Snapserver control {host}:{port}: {exc}",
                    host=host,
                    port=port,
                    error=str(exc),
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            self._writer = writer
            self.connected = True
            self.last_error = None
            delay = 2
            self.store.event(
                "info",
                "snapcast_control",
                "Connected to Snapserver control",
                code="snapcast.connected",
                host=host,
                port=port,
            )
            reader_task = asyncio.create_task(self._read_loop(reader))
            try:
                status = await self.request("Server.GetStatus")
                self._load_status(status)
                await reader_task
            except (OSError, asyncio.TimeoutError, ConnectionError, RuntimeError, ValueError) as exc:
                self._report_error("snapcast.interrupted", f"Snapserver control interrupted: {exc}", error=str(exc))
            finally:
                reader_task.cancel()
                self.connected = False
                self._writer = None
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(ConnectionError("Snapserver connection closed"))
                self._pending.clear()
                writer.close()
            await asyncio.sleep(delay)

    def _report_error(self, code: str, message: str, **data) -> None:
        # No spam: an event only when the error text changes.
        if message != self.last_error:
            self.store.event("warning", "snapcast_control", message, code=code, **data)
        self.last_error = message

    async def _read_loop(self, reader: asyncio.StreamReader) -> None:
        while True:
            line = await reader.readline()
            if not line:
                raise ConnectionError("Snapserver closed the connection")
            msg = json.loads(line)
            if "id" in msg and msg["id"] in self._pending:
                fut = self._pending.pop(msg["id"])
                if "error" in msg:
                    fut.set_exception(RuntimeError(str(msg["error"])))
                else:
                    fut.set_result(msg.get("result"))
            elif msg.get("method") == "Client.OnVolumeChanged":
                params = msg.get("params") or {}
                volume = params.get("volume") or {}
                client_id = str(params.get("id"))
                self.volumes[client_id] = {"percent": int(volume.get("percent", 0)), "muted": bool(volume.get("muted"))}
                await self.on_volume(client_id, int(volume.get("percent", 0)), bool(volume.get("muted")))
            elif msg.get("method") == "Server.OnUpdate":
                self._load_status(msg.get("params"))
            elif msg.get("method") == "Client.OnConnect":
                self._load_client((msg.get("params") or {}).get("client") or {})
            elif msg.get("method") == "Client.OnNameChanged":
                params = msg.get("params") or {}
                self.names[str(params.get("id"))] = str(params.get("name") or "")
            elif msg.get("method") == "Client.OnLatencyChanged":
                params = msg.get("params") or {}
                self.latencies[str(params.get("id"))] = int(params.get("latency") or 0)

    def _load_status(self, status: dict | None) -> None:
        for group in ((status or {}).get("server") or {}).get("groups", []):
            for client in group.get("clients", []):
                self._load_client(client)

    def _load_client(self, client: dict) -> None:
        config = client.get("config") or {}
        volume = config.get("volume") or {}
        client_id = str(client.get("id"))
        self.volumes[client_id] = {"percent": int(volume.get("percent", 0)), "muted": bool(volume.get("muted"))}
        self.names[client_id] = str(config.get("name") or "")
        self.latencies[client_id] = int(config.get("latency") or 0)

    async def request(self, method: str, params: dict | None = None, timeout: float = 5):
        if not self._writer:
            raise ConnectionError("Not connected to Snapserver control")
        self._next_id += 1
        request_id = self._next_id
        fut = asyncio.get_running_loop().create_future()
        self._pending[request_id] = fut
        payload = {"id": request_id, "jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._writer.write((json.dumps(payload) + "\r\n").encode())
        await self._writer.drain()
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._pending.pop(request_id, None)

    async def set_volume(self, client_id: str, percent: int) -> None:
        muted = self.volumes.get(client_id, {}).get("muted", False)
        percent = max(0, min(100, int(percent)))
        await self.request("Client.SetVolume", {"id": client_id, "volume": {"muted": muted, "percent": percent}})
        self.volumes[client_id] = {"percent": percent, "muted": muted}

    async def set_name(self, client_id: str, name: str) -> None:
        await self.request("Client.SetName", {"id": client_id, "name": name})
        self.names[client_id] = name

    async def set_latency(self, client_id: str, ms: int) -> None:
        await self.request("Client.SetLatency", {"id": client_id, "latency": int(ms)})
        self.latencies[client_id] = int(ms)

    async def sync_latencies(self, wanted: dict[str, int]) -> list[str]:
        """Like sync_names, for the latency offsets. Returns the ids of changed clients."""
        changed = []
        if not self.connected:
            return changed
        for client_id, ms in wanted.items():
            if client_id in self.latencies and self.latencies[client_id] != ms:
                await self.set_latency(client_id, ms)
                changed.append(client_id)
        return changed

    async def sync_names(self, wanted: dict[str, str]) -> list[str]:
        """Sets the names of clients known to Snapserver, only when they differ. Returns the ids of changed clients."""
        changed = []
        if not self.connected:
            return changed
        for client_id, name in wanted.items():
            if client_id in self.names and self.names[client_id] != name:
                await self.set_name(client_id, name)
                changed.append(client_id)
        return changed
