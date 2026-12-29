"""Tests without hardware: fakes for Music Assistant (WebSocket), Snapserver (JSON-RPC), BlueZ and pactl.

Run (from the repository root):
    python -m pytest -q tests
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bt_audio/rootfs/opt/bluetooth-audio-agent"))

from bluetooth_audio_agent import music_assistant as ma_mod  # noqa: E402
from bluetooth_audio_agent.audio_zones import ZoneAudioManager  # noqa: E402
from bluetooth_audio_agent.bluez import avrcp_to_percent, device_from_path  # noqa: E402
from bluetooth_audio_agent.models import AudioBackend, Device, VolumeMode, Zone, ZoneState  # noqa: E402
from bluetooth_audio_agent.music_assistant import MusicAssistantClient  # noqa: E402
from bluetooth_audio_agent.playback_resume import PlaybackResume  # noqa: E402
from bluetooth_audio_agent.snapcast_control import SnapcastControl  # noqa: E402
from bluetooth_audio_agent.supervisor import ZoneSupervisor  # noqa: E402
from bluetooth_audio_agent.volume_sync import VolumeSync  # noqa: E402

MAC = "F8:5C:7D:BA:36:DE"
SINK = "bluez_sink.F8_5C_7D_BA_36_DE.a2dp_sink"


def make_zone(store, **kw):
    z = Zone(name="Salon", adapter_id="hci0", device_mac=MAC, snapclient_id="bam-salon", **kw)
    store.zones[z.id] = z
    return z


async def wait_until(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        await asyncio.sleep(0.02)
    return False


# ---------------------------------------------------------------- BlueZ / pactl helpers


def test_device_from_path_and_avrcp():
    assert device_from_path(f"/org/bluez/hci1/dev_{MAC.replace(':', '_')}/sep1/fd0") == ("hci1", MAC)
    assert device_from_path("/org/bluez/hci0") == (None, None)
    assert avrcp_to_percent(127) == 100 and avrcp_to_percent(0) == 0 and avrcp_to_percent(64) == 50


PACTL_SINKS = f"""Sink #1
\tState: SUSPENDED
\tName: alsa_output.default
\tFlags: HARDWARE DECIBEL_VOLUME LATENCY
\tVolume: front-left: 32768 /  50% / -18.06 dB,   front-right: 32768 /  50% / -18.06 dB
Sink #7
\tState: RUNNING
\tName: {SINK}
\tDescription: JBL Go 3
\tFlags: HARDWARE HW_VOLUME_CTRL LATENCY
\tVolume: front-left: 45875 /  70%,   front-right: 45875 /  70%
"""


async def test_sink_info_parsing(store):
    audio = ZoneAudioManager(store)

    async def fake_cmd(*args, timeout=15):
        return 0, PACTL_SINKS, ""

    audio.cmd = fake_cmd
    info = await audio.sink_info(SINK)
    assert info == {"flags": ["HARDWARE", "HW_VOLUME_CTRL", "LATENCY"], "hw_volume": True, "volume_percent": 70}
    soft = await audio.sink_info("alsa_output.default")
    assert soft["hw_volume"] is False and soft["volume_percent"] == 50
    assert await audio.sink_info("missing") is None


# ---------------------------------------------------------------- fake Music Assistant


class FakeMA:
    """Minimal /ws server speaking the MA 2.x protocol (auth command, new command names)."""

    def __init__(self, legacy=False):
        self.legacy = legacy
        self.commands: list[tuple[str, dict]] = []
        self.player = {
            "player_id": "ma_bamsalon",
            "name": "Salon BT",  # as in MA: id from snapclient_id, name from Client.SetName
            "available": True,
            "playback_state": "playing",
            "state": "playing",
            "volume_level": 40,
        }
        self.sockets: list[web.WebSocketResponse] = []
        self.runner = None
        self.port = None

    async def start(self):
        app = web.Application()
        app.router.add_get("/ws", self.handler)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]

    async def stop(self):
        for ws in list(self.sockets):
            await ws.close()
        await self.runner.cleanup()

    async def restart(self):
        """Like an MA update: stopping -> queue stopped (idle) -> close; after start the queue is IDLE."""
        for ws in list(self.sockets):
            await ws.send_json({"event": "core_state_updated", "object_id": None, "data": {"status": "stopping"}})
            self.player = {**self.player, "playback_state": "idle", "state": "idle"}
            await ws.send_json({"event": "player_updated", "object_id": self.player["player_id"], "data": self.player})
            await asyncio.sleep(0.05)
            await ws.close()

    async def handler(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.sockets.append(ws)
        await ws.send_json({"server_id": "x", "server_version": "2.9.0", "schema_version": 28, "status": "running"})
        authed = False
        async for msg in ws:
            d = json.loads(msg.data)
            cmd, args, mid = d["command"], d.get("args") or {}, d["message_id"]
            self.commands.append((cmd, args))
            if cmd == "auth":
                authed = args.get("token") == "secret"
                await ws.send_json(
                    {"message_id": mid, "result": {"authenticated": authed}}
                    if authed
                    else {"message_id": mid, "error_code": 23, "details": "Invalid or expired token"}
                )
                continue
            if not authed:
                await ws.send_json({"message_id": mid, "error_code": 20, "details": "Authentication required."})
                continue
            known = {"players/all"} | (
                set(ma_mod.LEGACY_COMMANDS.values()) if self.legacy else set(ma_mod.COMMANDS.values())
            )
            if cmd not in known:
                await ws.send_json({"message_id": mid, "error_code": 12, "details": f"Invalid command: {cmd}"})
            elif cmd == "players/all":
                await ws.send_json({"message_id": mid, "result": [self.player], "partial": False})
            else:
                if cmd.endswith("play"):
                    self.player = {**self.player, "playback_state": "playing", "state": "playing"}
                    await ws.send_json(
                        {"event": "player_updated", "object_id": self.player["player_id"], "data": self.player}
                    )
                await ws.send_json({"message_id": mid, "result": None, "partial": False})
        self.sockets.remove(ws)
        return ws


def ma_client(store, port, token="secret"):
    c = MusicAssistantClient(store)
    c.config = lambda: (f"http://127.0.0.1:{port}", token)
    return c


async def test_ma_auth_commands_and_legacy_fallback(store):
    for legacy in (False, True):
        fake = FakeMA(legacy=legacy)
        await fake.start()
        c = ma_client(store, fake.port)
        c.start()
        assert await wait_until(lambda: c.connected)  # noqa: B023 (lambda called in the same iteration)
        zone = make_zone(store)
        p = c.match(zone)
        assert p and p["player_id"] == "ma_bamsalon"
        await c.action(p["player_id"], "volume", 55)
        sent = [cmd for cmd, _ in fake.commands]
        assert sent[0] == "auth"
        assert ("players/cmd_volume_set" if legacy else "players/cmd/volume_set") in sent
        assert ("players/cmd/volume_set", {"player_id": "ma_bamsalon", "volume_level": 55}) in fake.commands
        c._task.cancel()
        await fake.stop()


async def test_ma_bad_token_reported(store):
    fake = FakeMA()
    await fake.start()
    c = ma_client(store, fake.port, token="wrong")
    c.start()
    assert await wait_until(lambda: c.last_error is not None)
    assert not c.connected and "23" in c.last_error
    c._task.cancel()
    await fake.stop()


async def test_resume_after_ma_restart(store, monkeypatch):
    monkeypatch.setattr(PlaybackResume, "SETTLE", 0.05)
    fake = FakeMA()
    await fake.start()
    c = ma_client(store, fake.port)
    resume = PlaybackResume(store, c)
    zone = make_zone(store)
    c.start()
    assert await wait_until(lambda: c.connected and not resume.frozen)
    resume.observe(zone, c.match(zone))
    assert zone.ma_was_playing is True

    fake.commands.clear()
    await fake.restart()  # MA stops the queue and disconnects
    assert await wait_until(lambda: not c.connected)
    resume.observe(zone, c.match(zone))  # frozen: the stop during shutdown does not clear the snapshot
    assert zone.ma_was_playing is True
    assert await wait_until(lambda: c.connected, timeout=10)  # the client reconnects
    assert await wait_until(lambda: ("players/cmd/play", {"player_id": "ma_bamsalon"}) in fake.commands, timeout=5)
    # Written after the answer to the command, so a moment later.
    assert await wait_until(lambda: any(e.type == "resume" and e.code == "resume.done" for e in store.events))
    c._task.cancel()
    await fake.stop()


async def test_resume_not_when_user_stopped(store, monkeypatch):
    monkeypatch.setattr(PlaybackResume, "IDLE_DEBOUNCE", 0.1)
    monkeypatch.setattr(PlaybackResume, "SETTLE", 0.05)
    fake = FakeMA()
    fake.player["playback_state"] = fake.player["state"] = "idle"
    await fake.start()
    c = ma_client(store, fake.port)
    resume = PlaybackResume(store, c)
    zone = make_zone(store, ma_was_playing=True)
    c.start()
    # Add-on start: the snapshot in state.json says "was playing" and the player is IDLE -> resume (e.g. after a HAOS restart).
    assert await wait_until(lambda: any(cmd == "players/cmd/play" for cmd, _ in fake.commands))
    assert await wait_until(lambda: not resume.frozen)
    # The user stops the music: after the debounce the snapshot = not playing.
    fake.player = {**fake.player, "playback_state": "idle", "state": "idle"}
    c.players[fake.player["player_id"]] = fake.player
    resume.observe(zone, c.match(zone))
    await asyncio.sleep(0.15)
    resume.observe(zone, c.match(zone))
    assert zone.ma_was_playing is False
    fake.commands.clear()
    await fake.restart()
    assert await wait_until(lambda: c.connected and not resume.frozen, timeout=10)
    await asyncio.sleep(0.2)
    assert not any(cmd == "players/cmd/play" for cmd, _ in fake.commands)
    c._task.cancel()
    await fake.stop()


# ---------------------------------------------------------------- fake Snapserver + volume sync


class FakeSnapserver:
    def __init__(self):
        self.requests: list[dict] = []
        self.writers: list[asyncio.StreamWriter] = []

    async def start(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def handle(self, reader, writer):
        self.writers.append(writer)
        while line := await reader.readline():
            req = json.loads(line)
            self.requests.append(req)
            if req["method"] == "Server.GetStatus":
                result = {
                    "server": {
                        "groups": [
                            {"clients": [{"id": "bam-salon", "config": {"volume": {"percent": 30, "muted": False}}}]}
                        ]
                    }
                }
            elif req["method"] == "Client.SetName":
                result = {"name": req["params"]["name"]}
            elif req["method"] == "Client.SetLatency":
                result = {"latency": req["params"]["latency"]}
            else:
                result = {"volume": req["params"]["volume"]}
            writer.write((json.dumps({"id": req["id"], "jsonrpc": "2.0", "result": result}) + "\r\n").encode())
            await writer.drain()

    async def notify_volume(self, client_id, percent):
        msg = {
            "jsonrpc": "2.0",
            "method": "Client.OnVolumeChanged",
            "params": {"id": client_id, "volume": {"muted": False, "percent": percent}},
        }
        for w in self.writers:
            w.write((json.dumps(msg) + "\r\n").encode())
            await w.drain()


class FakeAudio:
    def __init__(self, hw=True, volume=70):
        self.sink_volumes: list[int] = []
        self.info = {"flags": [], "hw_volume": hw, "volume_percent": volume}

    async def set_sink_volume(self, zone, percent):
        self.sink_volumes.append(percent)
        return True

    async def sink_info(self, sink):
        return self.info


async def test_volume_sync_both_directions(store):
    snap = FakeSnapserver()
    await snap.start()
    audio = FakeAudio(hw=True, volume=70)
    holder = {}

    async def on_vol(cid, pct, muted):
        await holder["sync"].on_snapcast_volume(cid, pct, muted)

    control = SnapcastControl(store, lambda: ("127.0.0.1", snap.port), on_vol)
    sync = holder["sync"] = VolumeSync(store, audio, control)
    zone = make_zone(store, sink_name=SINK)
    device = Device(mac=MAC, adapter_id="hci0", paired=True, connected=True)
    control.start()
    assert await wait_until(lambda: control.connected and "bam-salon" in control.volumes)

    # After connecting: absolute mode, start volume goes speaker -> Snapcast (not the other way round).
    await sync.apply_on_connect(zone, device)
    assert zone.effective_volume_mode == VolumeMode.ABSOLUTE and device.hw_volume is True
    assert audio.sink_volumes == []
    assert snap.requests[-1]["method"] == "Client.SetVolume" and snap.requests[-1]["params"]["volume"]["percent"] == 70

    # MA -> speaker
    await snap.notify_volume("bam-salon", 40)
    assert await wait_until(lambda: audio.sink_volumes == [40])

    # the echo from the speaker (rounded to a step) within 2 s is ignored
    n = len(snap.requests)
    await sync.on_transport_volume("hci0", MAC, 43)
    assert len(snap.requests) == n

    # button on the speaker -> Snapcast -> MA
    sync._sent_to_speaker.clear()
    await sync.on_transport_volume("hci0", MAC, 80)
    assert snap.requests[-1]["params"] == {"id": "bam-salon", "volume": {"muted": False, "percent": 80}}
    control._task.cancel()


async def test_volume_software_mode_pins_sink_to_100(store):
    audio = FakeAudio(hw=False, volume=45)
    control = SnapcastControl(store, lambda: ("127.0.0.1", 1), None)
    sync = VolumeSync(store, audio, control)
    zone = make_zone(store, sink_name=SINK)
    await sync.apply_on_connect(zone, None)
    assert zone.effective_volume_mode == VolumeMode.SOFTWARE
    assert audio.sink_volumes == [100]
    await sync.on_snapcast_volume("bam-salon", 30, False)  # in software in snapclient: sink unchanged
    assert audio.sink_volumes == [100]


async def test_speaker_known_to_report_its_volume_gets_a_moment(store):
    audio = FakeAudio(hw=False, volume=13)
    sync = VolumeSync(store, audio, SnapcastControl(store, lambda: ("127.0.0.1", 1), None))
    zone = make_zone(store, sink_name=SINK, effective_volume_mode=VolumeMode.ABSOLUTE)
    device = store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, connected=True, hw_volume=True))
    task = asyncio.create_task(sync.apply_on_connect(zone, device))
    await asyncio.sleep(0.1)
    audio.info = {**audio.info, "hw_volume": True, "volume_percent": 46}
    await task
    assert zone.effective_volume_mode == VolumeMode.ABSOLUTE and zone.volume == 46
    assert audio.sink_volumes == []  # not set to 100 % in between


async def test_a_speaker_that_stays_silent_is_connected_again_once(store, monkeypatch):
    monkeypatch.setattr(VolumeSync, "HW_WAIT", 0.02)
    monkeypatch.setattr(VolumeSync, "HW_STEP", 0.01)
    audio = FakeAudio(hw=False, volume=13)
    sync = VolumeSync(store, audio, SnapcastControl(store, lambda: ("127.0.0.1", 1), None))
    zone = make_zone(store, sink_name=SINK, effective_volume_mode=VolumeMode.ABSOLUTE)
    device = store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, connected=True, hw_volume=True))

    assert await sync.apply_on_connect(zone, device)
    assert zone.effective_volume_mode == VolumeMode.ABSOLUTE and audio.sink_volumes == []
    assert store.events[-1].code == "volume.reconnect"
    audio.info = {**audio.info, "hw_volume": True}
    assert not await sync.apply_on_connect(zone, device) and zone.volume == 13

    # Silent twice in a row: it plays in software mode, and is not connected again and again.
    audio.info = {**audio.info, "hw_volume": False}
    assert await sync.apply_on_connect(zone, device)
    assert not await sync.apply_on_connect(zone, device)
    assert zone.effective_volume_mode == VolumeMode.SOFTWARE and audio.sink_volumes == [100]

    zone.phone = "Phone"  # its music must not stop
    assert not await sync.apply_on_connect(zone, device)
    zone.phone, device.hw_volume = None, False  # never had a volume of its own
    assert not await sync.apply_on_connect(zone, device)


async def test_volume_reported_late_changes_the_mode(store):
    audio = FakeAudio(hw=False, volume=46)
    sync = VolumeSync(store, audio, SnapcastControl(store, lambda: ("127.0.0.1", 1), None))
    zone = make_zone(store, sink_name=SINK)
    device = store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, connected=True))
    woken, phone = [], []

    async def to_phone(zone, percent):
        phone.append(percent)

    sync.on_outdated, sync.on_zone_volume = woken.append, to_phone
    await sync.apply_on_connect(zone, device)
    assert zone.effective_volume_mode == VolumeMode.SOFTWARE and not await sync.outdated(zone)

    audio.info = {**audio.info, "hw_volume": True}
    store.get("hci0", MAC).transport_volume_supported = True
    await sync.on_transport_volume("hci0", MAC, 46)
    assert woken == [zone.id] and await sync.outdated(zone)
    await sync.apply_on_connect(zone, device)
    assert zone.effective_volume_mode == VolumeMode.ABSOLUTE and zone.volume == 46 and phone == [46]
    assert store.get("hci0", MAC).hw_volume is True and not await sync.outdated(zone)


# ---------------------------------------------------------------- supervisor


class LateVolume:
    """The speaker reports its volume only after the zone is ready."""

    def __init__(self):
        self.late = False

    async def outdated(self, zone):
        return self.late and zone.effective_volume_mode != VolumeMode.ABSOLUTE

    async def apply_on_connect(self, zone, device):
        zone.effective_volume_mode = VolumeMode.ABSOLUTE if self.late else VolumeMode.SOFTWARE


async def test_supervisor_takes_over_a_volume_reported_late(store, monkeypatch):
    monkeypatch.setattr(ZoneSupervisor, "HEALTH_INTERVAL", 0.05)
    store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, trusted=True, connected=True), True)
    audio, volume = FakeZoneAudio(), LateVolume()
    audio.store_device = store.get("hci0", MAC)

    async def notify():
        pass

    sup = ZoneSupervisor(store, FakeBluez(store, available=True), audio, notify, volume)
    restarts = []
    sup.before_restart = restarts.append
    zone = make_zone(store)
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state == ZoneState.READY)
    volume.late = True
    assert await wait_until(lambda: zone.snapclient_mixer == "none" and zone.state == ZoneState.READY)
    assert restarts == [zone]
    await asyncio.sleep(0.2)
    assert restarts == [zone]  # once
    await sup.stop(zone.id)


class FakeBluez:
    def __init__(self, store, available=False):
        self.store = store
        self.available = available
        self.connect_calls = 0

    async def connect(self, adapter_id, mac):
        self.connect_calls += 1
        if not self.available:
            raise RuntimeError("br-connection-page-timeout")
        self.store.get(adapter_id, mac).connected = True

    async def connect_a2dp(self, adapter_id, mac):
        pass

    async def refresh_devices(self):
        return []


class FakeZoneAudio:
    def __init__(self):
        self.route_calls = 0
        self.alive = False
        self.spawn_sinks = {}
        self.parked = 0

    async def park(self, zone):
        self.parked += 1

    def backend_for(self, zone):
        return AudioBackend.PULSE

    async def ensure_snapclient(self, zone):
        self.alive = True
        zone.snapclient_mixer = await self.mixer_arg(zone) or "software"

    async def process_alive(self, zone):
        return self.alive

    async def mixer_arg(self, zone):
        return "none" if zone.effective_volume_mode == VolumeMode.ABSOLUTE else None

    async def stop(self, zone_id):
        self.alive = False

    async def sink_for(self, mac):
        return SINK if self.store_device.connected else None

    async def ensure_a2dp_profile(self, mac):
        return None

    async def card_for(self, mac):
        return {"name": "bluez_card." + mac.replace(":", "_"), "active_profile": "a2dp_sink", "profiles": []}

    async def route(self, zone):
        self.route_calls += 1
        zone.routing_ok = True  # like ZoneAudioManager.route
        return True, SINK


async def test_supervisor_connects_a_silent_speaker_again(store, monkeypatch):
    monkeypatch.setattr(ZoneSupervisor, "RECONNECT_PAUSE", 0)

    class Volume(LateVolume):
        silent = True

        async def apply_on_connect(self, zone, device):
            await super().apply_on_connect(zone, device)
            again, self.silent = self.silent, False
            return again

    class Bluez(FakeBluez):
        async def disconnect(self, adapter_id, mac):
            assert audio.parked
            self.store.get(adapter_id, mac).connected = False

    store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, trusted=True, connected=True), True)
    audio, bluez = FakeZoneAudio(), Bluez(store, available=True)
    audio.store_device = store.get("hci0", MAC)

    async def notify():
        pass

    sup = ZoneSupervisor(store, bluez, audio, notify, Volume())
    zone = make_zone(store)
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state == ZoneState.READY)
    assert bluez.connect_calls == 1 and audio.store_device.connected
    await sup.stop(zone.id)


async def test_supervisor_reconnect_and_ready_without_loop(store, monkeypatch):
    monkeypatch.setattr(ZoneSupervisor, "HEALTH_INTERVAL", 0.05)
    monkeypatch.setattr(ZoneSupervisor, "SINK_WAIT_STEPS", 1)
    store.settings.reconnect_interval = 2
    store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, trusted=True), True)
    bluez = FakeBluez(store, available=False)
    audio = FakeZoneAudio()
    audio.store_device = store.get("hci0", MAC)

    async def notify():
        pass

    sup = ZoneSupervisor(store, bluez, audio, notify, volume=None)
    zone = make_zone(store)
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state_reason == "speaker_off_or_out_of_range")
    assert audio.alive, "snapclient runs while the speaker is off (MA streams all the time)"
    saves = store.path.stat().st_mtime_ns

    # Speaker switched on: the Connected signal wakes the loop without waiting for the interval.
    bluez.available = True
    await sup.on_connection("hci0", MAC, True)
    assert await wait_until(lambda: zone.state == ZoneState.READY, timeout=3)
    routes = audio.route_calls
    await asyncio.sleep(0.5)  # ~10 health check cycles
    assert audio.route_calls == routes, "no re-routing on every cycle in READY"
    assert zone.state == ZoneState.READY
    assert store.path.stat().st_mtime_ns >= saves
    await sup.stop(zone.id)


async def test_supervisor_speaker_off_does_not_spam(store, monkeypatch):
    store.settings.reconnect_interval = 2
    monkeypatch.setattr("bluetooth_audio_agent.supervisor.random.random", lambda: -1.95)  # 0.05 s interval in the test
    store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, trusted=True), True)
    bluez = FakeBluez(store, available=False)
    audio = FakeZoneAudio()
    audio.store_device = store.get("hci0", MAC)

    async def notify():
        pass

    sup = ZoneSupervisor(store, bluez, audio, notify)
    zone = make_zone(store)
    sup.start(zone.id)
    assert await wait_until(lambda: bluez.connect_calls >= 10, timeout=3)
    supervisor_events = [e for e in store.events if e.type == "supervisor"]
    assert len(supervisor_events) == 1, "one entry about the unavailable speaker, not one per attempt"
    assert zone.state == ZoneState.UNAVAILABLE
    await sup.stop(zone.id)


class FakeSnapclientProcess:
    """asyncio.subprocess.Process stand-in: dies when crash() is called or on terminate()."""

    pid = 4242

    def __init__(self):
        self.returncode = None
        self.stdout = asyncio.StreamReader()  # stderr is merged into stdout
        self.stdout.feed_data(b"pulse: stream disconnected\n")
        self.stdout.feed_eof()
        self._done = asyncio.Event()

    def crash(self, code=-11):
        self.returncode = code
        self._done.set()

    def terminate(self):
        self.crash(-15)

    def kill(self):
        self.crash(-9)

    async def wait(self):
        await self._done.wait()
        return self.returncode


class FakePactl:
    """ZoneAudioManager.cmd stand-in for pactl: a list of sinks, sink inputs, and the commands that change them."""

    def __init__(self, sinks=(SINK,), inputs=""):
        self.sinks = list(sinks)
        self.inputs = inputs
        self.calls = []

    async def __call__(self, *args, timeout=15):
        self.calls.append(args)
        if args[1:] == ("list", "short", "sinks"):
            return (
                0,
                "".join(f"{i}\t{name}\tmodule-x.c\ts16le 2ch 44100Hz\tIDLE\n" for i, name in enumerate(self.sinks)),
                "",
            )
        if args[1:] == ("list", "sink-inputs"):
            return 0, self.inputs, ""
        if args[1] == "load-module":
            self.sinks.append(args[3].split("=", 1)[1])
        return 0, "", ""


async def _start_fake_snapclient(store, monkeypatch, calls=None, pactl=None, **zone_kw):
    procs = []

    async def fake_exec(*args, **kwargs):
        if calls is not None:
            calls.append((args, kwargs))
        procs.append(FakeSnapclientProcess())
        return procs[-1]

    monkeypatch.setattr("bluetooth_audio_agent.audio_zones.shutil.which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    audio = ZoneAudioManager(store)
    audio._mixer_supported = True
    audio.cmd = pactl or FakePactl()
    exits = []

    async def on_exit(zone_id, code):
        exits.append((zone_id, code))

    audio.on_exit = on_exit
    zone = make_zone(store, **zone_kw)
    await audio.ensure_snapclient(zone)
    return audio, zone, procs[0], exits


async def test_snapclient_crash_reported_at_once(store, monkeypatch):
    audio, zone, process, exits = await _start_fake_snapclient(store, monkeypatch)
    process.crash(-11)  # SIGSEGV seen with snapclient 0.26 on PLAY/PAUSE
    assert await wait_until(lambda: exits, timeout=1)
    assert exits == [(zone.id, -11)]
    assert zone.snapclient_exit_code == -11 and zone.snapclient_pid is None
    assert "pulse: stream disconnected" in zone.snapclient_last_error


async def test_snapclient_pulse_backend_uses_alsa_pulse_plugin(store, monkeypatch):
    calls = []
    await _start_fake_snapclient(store, monkeypatch, calls, audio_backend=AudioBackend.PULSE, sink_name=SINK)
    args, kwargs = calls[0]
    command = list(args)
    # snapclient's own pulse player crashes on pause / stream change: ALSA's pulse plugin instead.
    assert command[command.index("--player") + 1] == "alsa"
    assert command[command.index("--soundcard") + 1] == "pulse"
    assert kwargs["env"]["PULSE_SINK"] == SINK and kwargs["env"]["PULSE_SERVER"].startswith("unix:")
    assert kwargs["stderr"] == asyncio.subprocess.STDOUT


async def test_snapclient_stop_is_not_a_crash(store, monkeypatch):
    audio, zone, process, exits = await _start_fake_snapclient(store, monkeypatch)
    await audio.stop(zone.id)
    await asyncio.sleep(0.05)
    assert process.returncode == -15 and exits == []


async def test_supervisor_restarts_crashed_snapclient_without_waiting(store, monkeypatch):
    monkeypatch.setattr(ZoneSupervisor, "HEALTH_INTERVAL", 30)
    monkeypatch.setattr(ZoneSupervisor, "SINK_WAIT_STEPS", 1)
    store.upsert(Device(mac=MAC, adapter_id="hci0", paired=True, trusted=True), True)
    bluez = FakeBluez(store, available=True)
    audio = FakeZoneAudio()
    audio.store_device = store.get("hci0", MAC)
    starts = []
    original_ensure = audio.ensure_snapclient

    async def counting_ensure(zone):
        if not audio.alive:
            starts.append(time.monotonic())
        await original_ensure(zone)

    audio.ensure_snapclient = counting_ensure

    async def notify():
        pass

    sup = ZoneSupervisor(store, bluez, audio, notify)
    zone = make_zone(store)
    sup.start(zone.id)
    assert await wait_until(lambda: zone.state == ZoneState.READY, timeout=3)
    assert len(starts) == 1

    audio.alive = False  # the process died; the watcher in ZoneAudioManager calls on_snapclient_exit
    await sup.on_snapclient_exit(zone.id, -11)
    assert await wait_until(lambda: len(starts) == 2, timeout=1), "restart now, not after HEALTH_INTERVAL (30 s)"
    crash_events = [e for e in store.events if e.code == "snapclient.crashed"]
    assert len(crash_events) == 1 and crash_events[0].data["exit_code"] == -11
    await sup.stop(zone.id)


# ---------------------------------------------------------------- AVRCP (speaker buttons)


def test_avrcp_decide():
    from bluetooth_audio_agent.avrcp_player import decide

    assert decide("play", False, 60) == "play"
    assert decide("play", True, 60) == "pause"  # the speaker does not track state: toggle
    assert decide("pause", False, 60) == "play"
    assert decide("pause", True, 60) == "pause"
    assert decide("play_pause", True, None) == "pause"
    assert decide("play", True, 1.0) is None  # the automatic Play after connecting does not pause
    assert decide("play", False, 1.0) == "play"
    assert decide("next", True, 1.0) == "next" and decide("previous", False, None) == "previous"
    assert decide("stop", True, 60) == "pause" and decide("stop", False, 60) is None


async def test_mpris_player_interface():
    from dbus_next.service import ServiceInterface
    from bluetooth_audio_agent.avrcp_player import MprisPlayer

    calls = []

    async def on_command(adapter, command):
        calls.append((adapter, command))

    player = MprisPlayer("hci1", on_command)
    methods = {m.name for m in ServiceInterface._get_methods(player)}
    assert {"Play", "Pause", "PlayPause", "Stop", "Next", "Previous"} <= methods
    props = {p.name: p.signature for p in ServiceInterface._get_properties(player)}
    assert props["PlaybackStatus"] == "s" and props["Metadata"] == "a{sv}"
    player.PlayPause()
    await asyncio.sleep(0)
    assert calls == [("hci1", "play_pause")]
    reg = player.registration_properties()
    assert reg["PlaybackStatus"].value == "Paused" and reg["CanPlay"].value is True
