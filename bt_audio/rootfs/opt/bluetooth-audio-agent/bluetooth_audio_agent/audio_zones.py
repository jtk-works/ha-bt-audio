from __future__ import annotations

import asyncio
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

from .models import AudioBackend, VolumeMode, ZoneState

# `arch` and `lsb_release` that snapclient runs to describe its host to Snapserver; Music Assistant shows the result
# as the player's manufacturer + model: "Bluetooth Audio" instead of "x86_64 Debian GNU/Linux 12 (bookworm)".
SNAPCLIENT_BIN = Path(__file__).resolve().parent.parent / "snapclient-bin"


# Silent output for the snapclient of a speaker that is off. Without it the stream goes to PulseAudio's default sink,
# which is often another Bluetooth speaker: that speaker then plays both players at once.
PARKING_SINK = "bt_audio_parking"

PHONE_ZONE = "bt_audio.phone_zone"  # stream property of a phone's loopback: the zone id

KEEP_AWAKE_CLIENT = "bt-audio-keep-awake"  # pacat --client-name of keep_awake.KeepAwake (application.name)


def parse_sink_inputs(text: str) -> list[dict]:
    """`pactl list sink-inputs` -> [{id, sink, props}] (sink = sink index, props = the Properties section)."""
    items: list[dict] = []
    for line in text.splitlines():
        found = re.match(r"Sink Input #(\d+)", line)
        if found:
            items.append({"id": found[1], "sink": None, "props": {}})
            continue
        if not items:
            continue
        item = line.strip()
        if item.startswith("Sink: "):
            items[-1]["sink"] = item[len("Sink: ") :]
        prop = re.match(r'^([\w.\-]+) = "(.*)"$', item)
        if prop:
            items[-1]["props"][prop[1]] = prop[2]
    return items


def is_snapclient_stream(item: dict, zone) -> bool:
    """Exact matches only: `bam-kuchnia` must not take the stream of `bam-kuchnia-2`."""
    props = item["props"]
    if zone.snapclient_pid and props.get("application.process.id") == str(zone.snapclient_pid):
        return True
    return bool(zone.snapclient_id) and zone.snapclient_id in props.values()


PROFILE_LINE = re.compile(r"^(\S+): .*\(sinks: \d+, sources: \d+, priority: (\d+), available: (yes|no)\)\s*$")


def parse_cards(text: str) -> list[dict]:
    """`pactl list cards` -> [{name, active_profile, profiles: [{name, priority, available}]}].
    Only the card name, its profiles and the active profile are read; headers have one tab, items two."""
    cards: list[dict] = []
    section = None
    for line in text.splitlines():
        if line.startswith("Card #"):
            cards.append({"name": None, "active_profile": None, "profiles": []})
            section = None
            continue
        if not cards or not line.strip():
            continue
        card, depth, item = cards[-1], len(line) - len(line.lstrip("\t")), line.strip()
        if depth == 1:
            section = "profiles" if item == "Profiles:" else None
            if item.startswith("Name: "):
                card["name"] = item[len("Name: ") :]
            elif item.startswith("Active Profile: "):
                card["active_profile"] = item[len("Active Profile: ") :]
        elif depth == 2 and section == "profiles":
            found = PROFILE_LINE.match(item)
            if found:
                card["profiles"].append({"name": found[1], "priority": int(found[2]), "available": found[3] == "yes"})
    return [c for c in cards if c["name"]]


def a2dp_profile(card: dict, kind: str = "a2dp_sink") -> str | None:
    """The A2DP profile to switch the card to (`a2dp_sink`: we play to a speaker, `a2dp_source`: a phone plays to us):
    None when one is active already or none is available."""
    if (card.get("active_profile") or "").startswith(kind):
        return None
    options = [p for p in card["profiles"] if p["name"].startswith(kind) and p["available"]]
    return max(options, key=lambda p: p["priority"])["name"] if options else None


def snapclient_env(base: dict, pulse_server: str, sink_name: str | None) -> dict:
    env = dict(base)
    env["PATH"] = os.pathsep.join(p for p in (str(SNAPCLIENT_BIN), base.get("PATH", "")) if p)
    env["PULSE_SERVER"] = pulse_server
    if sink_name:
        # The new stream opens on the speaker's sink right away; route() still moves it if the sink changes.
        env["PULSE_SINK"] = sink_name
    return env


class ZoneAudioManager:
    PULSE_CANDIDATES = ("/run/audio/pulse.sock", "/run/audio/pulse/native")

    def __init__(self, store):
        self.store = store
        self.procs: dict[str, asyncio.subprocess.Process] = {}
        self.stderr_tasks: dict[str, asyncio.Task] = {}
        self.stderr_tail: dict[str, list[str]] = {}
        self.exit_tasks: dict[str, asyncio.Task] = {}
        # Called as on_exit(zone_id, returncode) when snapclient dies on its own (not via stop()).
        self.on_exit = None
        self._mixer_supported: bool | None = None
        self.spawn_sinks: dict[str, str | None] = {}  # zone_id -> sink its snapclient was started on (PULSE_SINK)
        self.held: set[str] = set()  # zones a phone plays on: their snapclient stays on the silent output
        self._parking_error: str | None = None  # last failure to create the parking sink, so it is logged once

    async def mixer_supported(self) -> bool:
        """Whether the installed snapclient knows the --mixer option (Snapcast >= 0.20)."""
        if self._mixer_supported is None:
            if not shutil.which("snapclient"):
                return False
            _, out, err = await self.cmd("snapclient", "--help", timeout=5)
            self._mixer_supported = "--mixer" in out + err
            self.store.event(
                "info",
                "snapclient",
                "snapclient --mixer support",
                code="snapclient.mixer",
                supported=self._mixer_supported,
            )
        return self._mixer_supported

    async def mixer_arg(self, zone) -> str | None:
        """In absolute mode snapclient does not attenuate in software: the only knob is the speaker's hardware volume."""
        if zone.effective_volume_mode == VolumeMode.ABSOLUTE and await self.mixer_supported():
            return "none"
        return None

    async def cmd(self, *args: str, timeout: int = 15) -> tuple[int, str, str]:
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            out, err = await asyncio.wait_for(process.communicate(), timeout)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            return 124, "", "timeout"
        return process.returncode or 0, out.decode(errors="ignore"), err.decode(errors="ignore")

    def pulse_server(self) -> str:
        configured = (self.store.settings.pulse_server or "auto").strip()
        if configured.lower() != "auto":
            return configured
        for path in self.PULSE_CANDIDATES:
            if Path(path).exists():
                return "unix:" + path
        return "unix:/run/audio/pulse.sock"

    def normalize_snapserver(self, host_value: str | None, port_value: int | None) -> tuple[str, int]:
        raw = (host_value or self.store.settings.snapserver_host or "127.0.0.1").strip()
        default_port = int(port_value or self.store.settings.snapserver_port or 1704)
        parsed = urlparse(raw if "://" in raw else "tcp://" + raw)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or default_port
        if not 1 <= port <= 65535:
            raise ValueError("Snapserver port must be between 1 and 65535")
        return host, port

    def backend_for(self, zone) -> AudioBackend:
        backend = zone.audio_backend
        if backend == AudioBackend.AUTO:
            backend = self.store.settings.audio_backend
        if backend == AudioBackend.AUTO:
            return AudioBackend.PULSE if shutil.which("pactl") else AudioBackend.ALSA
        return backend

    def player_arg(self, zone) -> str:
        backend = self.backend_for(zone)
        if backend == AudioBackend.NULL:
            return "null"
        if backend == AudioBackend.ALSA:
            return "alsa:" + (zone.audio_device or "device=default")
        # PulseAudio through ALSA's pulse plugin, not snapclient's own pulse player: that one crashes (SIGSEGV,
        # 0.26 and 0.35) when the stream goes silent and comes back, i.e. on every pause or station change.
        return "alsa"

    def soundcard_args(self, zone) -> list[str]:
        return ["--soundcard", "pulse"] if self.backend_for(zone) == AudioBackend.PULSE else []

    async def _capture_stderr(self, zone_id: str, stream: asyncio.StreamReader | None) -> None:
        if stream is None:
            return
        while True:
            line = await stream.readline()
            if not line:
                return
            text = line.decode(errors="ignore").strip()
            self.stderr_tail[zone_id] = (self.stderr_tail.get(zone_id, []) + [text])[-40:]

    async def _watch_exit(self, zone, process: asyncio.subprocess.Process) -> None:
        # Without this a crash is noticed only at the next health check (up to 10 s), and MA shows the player
        # as unavailable all that time.
        code = await process.wait()
        if self.procs.get(zone.id) is not process:
            return  # stopped on purpose (stop() removes the process first) or already replaced
        zone.snapclient_exit_code = code
        zone.snapclient_last_error = "\n".join(self.stderr_tail.get(zone.id, [])[-10:]) or None
        zone.snapclient_pid = None
        if self.on_exit:
            await self.on_exit(zone.id, code)

    async def ensure_snapclient(self, zone) -> bool:
        if zone.snapclient_policy.value == "disabled":
            return True
        process = self.procs.get(zone.id)
        if process and process.returncode is None:
            zone.snapclient_pid = process.pid
            return True
        if not shutil.which("snapclient"):
            raise RuntimeError("snapclient not installed")
        backend = self.backend_for(zone)
        if backend == AudioBackend.NULL:
            zone.snapclient_pid = None
            return True
        if backend == AudioBackend.ALSA and (zone.audio_device or "device=default") == "device=default":
            active_alsa = [
                z
                for z in self.store.zones.values()
                if z.id != zone.id
                and z.enabled
                and self.backend_for(z) == AudioBackend.ALSA
                and (z.audio_device or "device=default") == "device=default"
            ]
            if active_alsa:
                raise RuntimeError("ALSA device=default cannot be shared by multiple active zones")
        host, port = self.normalize_snapserver(zone.snapserver_host, zone.snapserver_port)
        client_id = zone.snapclient_id or ("bam-" + zone.id[:8])
        zone.snapclient_id = client_id
        command = [
            "snapclient",
            "--host",
            host,
            "--port",
            str(port),
            "--hostID",
            client_id,
            "--player",
            self.player_arg(zone),
            *self.soundcard_args(zone),
        ]
        mixer = await self.mixer_arg(zone)
        if mixer:
            command += ["--mixer", mixer]
        zone.snapclient_mixer = mixer or "software"
        sink = None
        if backend == AudioBackend.PULSE:
            sink = await self.sink_for(zone.device_mac) or await self.ensure_parking_sink()
        env = snapclient_env(os.environ, self.pulse_server(), sink)
        # snapclient logs to stdout: keep it together with stderr, so a crash comes with its last log lines.
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env
        )
        self.procs[zone.id] = process
        self.spawn_sinks[zone.id] = sink
        zone.snapclient_pid = process.pid
        zone.snapclient_exit_code = None
        zone.snapclient_last_error = None
        self.stderr_tasks[zone.id] = asyncio.create_task(self._capture_stderr(zone.id, process.stdout))
        await asyncio.sleep(0.8)
        if process.returncode is not None:
            zone.snapclient_exit_code = process.returncode
            zone.snapclient_last_error = (
                "\n".join(self.stderr_tail.get(zone.id, [])[-10:]) or "snapclient exited immediately"
            )
            raise RuntimeError(
                f"snapclient exited immediately with code {process.returncode}: {zone.snapclient_last_error}"
            )
        self.exit_tasks[zone.id] = asyncio.create_task(self._watch_exit(zone, process))
        self.store.event(
            "info",
            "snapclient",
            "Snapclient started",
            code="snapclient.started",
            zone_id=zone.id,
            command=command,
            player=self.player_arg(zone),
            pulse_server=self.pulse_server(),
        )
        return True

    async def process_alive(self, zone) -> bool:
        process = self.procs.get(zone.id)
        if not process:
            return False
        if process.returncode is None:
            return True
        zone.snapclient_exit_code = process.returncode
        zone.snapclient_last_error = "\n".join(self.stderr_tail.get(zone.id, [])[-10:]) or None
        zone.snapclient_pid = None
        return False

    async def stop(self, zone_id: str) -> None:
        task = self.stderr_tasks.pop(zone_id, None)
        watcher = self.exit_tasks.pop(zone_id, None)
        process = self.procs.pop(zone_id, None)
        self.spawn_sinks.pop(zone_id, None)
        if watcher:
            watcher.cancel()
        if process and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
        if task:
            task.cancel()

    async def sink_for(self, mac: str) -> str | None:
        if not shutil.which("pactl"):
            return None
        code, output, _ = await self.cmd("pactl", "list", "short", "sinks")
        if code != 0:
            return None
        key = mac.replace(":", "_").lower()
        for line in output.splitlines():
            if key in line.lower():
                return line.split()[1]
        return None

    async def cards(self) -> list[dict]:
        if not shutil.which("pactl"):
            return []
        code, output, _ = await self.cmd("pactl", "list", "cards")
        return parse_cards(output) if code == 0 else []

    async def card_for(self, mac: str) -> dict | None:
        key = mac.replace(":", "_").lower()
        return next((c for c in await self.cards() if key in c["name"].lower()), None)

    async def ensure_a2dp_profile(self, mac: str, kind: str = "a2dp_sink") -> tuple[str, str | None, str] | None:
        """A connected speaker without a sink: its PulseAudio card may be on `off` or a headset profile (card-restore
        re-applies whatever was set last, e.g. by another Bluetooth add-on). Switches it to A2DP playback; PulseAudio
        stores that too. Returns (card, old, new) on a switch; raises RuntimeError when pactl refuses."""
        card = await self.card_for(mac)
        profile = a2dp_profile(card, kind) if card else None
        if not profile:
            return None
        code, _, error = await self.cmd("pactl", "set-card-profile", card["name"], profile)
        if code != 0:
            raise RuntimeError(error.strip() or f"pactl set-card-profile exited with {code}")
        return card["name"], card["active_profile"], profile

    async def route(self, zone) -> tuple[bool, str | None]:
        if self.backend_for(zone) != AudioBackend.PULSE:
            return True, zone.audio_device or self.player_arg(zone)
        sink = await self.sink_for(zone.device_mac)
        if not sink:
            return False, None
        ids = await self.zone_streams(zone)
        if ids is None:
            return False, sink
        target = (await self.ensure_parking_sink() or sink) if zone.id in self.held else sink
        for stream_id in ids:
            await self.cmd("pactl", "move-sink-input", stream_id, target)
        zone.sink_name = sink
        zone.routing_ok = bool(ids)
        return bool(ids), sink

    async def sink_inputs(self) -> list[dict] | None:
        code, output, _ = await self.cmd("pactl", "list", "sink-inputs")
        return parse_sink_inputs(output) if code == 0 else None

    async def zone_streams(self, zone) -> list[str] | None:
        """PulseAudio stream ids of the zone's snapclient; None when pactl fails."""
        inputs = await self.sink_inputs()
        if inputs is None:
            return None
        return [i["id"] for i in inputs if is_snapclient_stream(i, zone)]

    async def correct_routing(self, zones, keep_awake_sinks: dict[str, str]) -> list[dict]:
        """Put every BT Audio stream back where it belongs; returns the moves made.

        Home Assistant's PulseAudio moves *all* streams to a Bluetooth speaker that just connected
        (module-switch-on-connect), and to the default sink when a speaker disconnects. So the first speaker's player
        could end up on the second speaker. Target: a ready zone's snapclient -> its speaker, any other zone's
        (or one a phone plays on) -> the silent output, a keep-awake tone -> the sink it was started for."""
        inputs = await self.sink_inputs()
        if not inputs:
            return []
        code, output, _ = await self.cmd("pactl", "list", "short", "sinks")
        if code != 0:
            return []
        by_name = {parts[1]: parts[0] for parts in (line.split() for line in output.splitlines()) if len(parts) > 1}
        by_index = {index: name for name, index in by_name.items()}
        moves = []
        for zone in zones:
            if self.backend_for(zone) != AudioBackend.PULSE:
                continue
            ready = zone.state == ZoneState.READY and zone.id not in self.held
            speaker = zone.sink_name if ready and zone.sink_name in by_name else None
            for item in inputs:
                if is_snapclient_stream(item, zone):
                    target, kind = speaker or (PARKING_SINK if PARKING_SINK in by_name else None), "snapclient"
                elif (
                    item["props"].get("application.name") == KEEP_AWAKE_CLIENT
                    and item["props"].get("media.name") == zone.id
                ):
                    target, kind = keep_awake_sinks.get(zone.id), "keep_awake"
                else:
                    continue
                if target in by_name and item["sink"] != by_name[target]:
                    await self.cmd("pactl", "move-sink-input", item["id"], target)
                    moves.append(
                        {
                            "zone_id": zone.id,
                            "stream": kind,
                            "from": by_index.get(item["sink"], item["sink"]),
                            "to": target,
                        }
                    )
        return moves

    async def ensure_parking_sink(self) -> str | None:
        if not shutil.which("pactl"):
            return None
        code, output, _ = await self.cmd("pactl", "list", "short", "sinks")
        if code == 0 and any(line.split()[1:2] == [PARKING_SINK] for line in output.splitlines()):
            return PARKING_SINK
        code, _, error = await self.cmd(
            "pactl",
            "load-module",
            "module-null-sink",
            f"sink_name={PARKING_SINK}",
            "sink_properties=device.description=BT_Audio_speaker_off",
        )
        if code != 0:
            error = error.strip() or f"pactl load-module exited with {code}"
            if self._parking_error != error:
                self._parking_error = error
                self.store.event(
                    "warning",
                    "audio",
                    "Could not create the silent output for switched-off speakers",
                    code="audio.parking_failed",
                    error=error,
                )
            return None
        self._parking_error = None
        return PARKING_SINK

    async def park(self, zone) -> None:
        """The zone's speaker is gone: move its snapclient stream to the silent output, so PulseAudio does not play it
        on another speaker (it moves orphaned streams to the default sink)."""
        if self.backend_for(zone) != AudioBackend.PULSE:
            return
        ids = await self.zone_streams(zone)
        if not ids:
            return
        parking = await self.ensure_parking_sink()
        if not parking:
            return
        for stream_id in ids:
            await self.cmd("pactl", "move-sink-input", stream_id, parking)
        zone.routing_ok = False

    async def phone_source(self, mac: str) -> str | None:
        """The PulseAudio source with a phone's sound. HA's PulseAudio has no module-bluetooth-policy, so nothing else
        switches the phone's card to the profile that has one. Raises RuntimeError when pactl refuses."""
        source = await self._source_for(mac)
        if not source and await self.ensure_a2dp_profile(mac, "a2dp_source"):
            for _ in range(10):
                source = await self._source_for(mac)
                if source:
                    break
                await asyncio.sleep(0.2)
        return source

    async def _source_for(self, mac: str) -> str | None:
        if not shutil.which("pactl"):
            return None
        code, output, _ = await self.cmd("pactl", "list", "short", "sources")
        prefix = f"bluez_source.{mac.replace(':', '_')}.".lower()
        names = [parts[1] for parts in (line.split() for line in output.splitlines()) if len(parts) > 1]
        return next((n for n in names if n.lower().startswith(prefix)), None) if code == 0 else None

    async def start_loopback(self, zone_id: str, source: str, sink: str, buffer_ms: int) -> str:
        """Plays a phone's source on a speaker; returns the PulseAudio module id."""
        code, output, error = await self.cmd(
            "pactl",
            "load-module",
            "module-loopback",
            f"source={source}",
            f"sink={sink}",
            f"latency_msec={buffer_ms}",
            "source_dont_move=true",
            "sink_dont_move=true",
            f'sink_input_properties="media.name=bt-audio-phone-{zone_id} {PHONE_ZONE}={zone_id}"',
        )
        if code != 0 or not output.strip().isdigit():
            raise RuntimeError(error.strip() or f"pactl load-module exited with {code}")
        return output.strip()

    async def loopbacks(self) -> set[str]:
        """Module ids of the phone loopbacks that are loaded, also those left by a BT Audio that was killed."""
        if not shutil.which("pactl"):
            return set()
        code, output, _ = await self.cmd("pactl", "list", "short", "modules")
        lines = output.splitlines() if code == 0 else []
        return {line.split()[0] for line in lines if "module-loopback" in line and PHONE_ZONE in line}

    async def stop_loopback(self, module_id: str) -> None:
        await self.cmd("pactl", "unload-module", module_id)

    async def set_loopback_volume(self, zone_id: str, percent: int) -> None:
        for item in await self.sink_inputs() or []:
            if item["props"].get(PHONE_ZONE) == zone_id:
                await self.cmd("pactl", "set-sink-input-volume", item["id"], f"{percent}%")

    async def set_stream_volume(self, stream_ids, percent: int) -> None:
        for stream_id in stream_ids:
            await self.cmd("pactl", "set-sink-input-volume", stream_id, f"{percent}%")

    async def set_source_volume(self, source: str, percent: int) -> None:
        await self.cmd("pactl", "set-source-volume", source, f"{percent}%")

    async def test_snapserver(self, host_value: str | None, port_value: int | None) -> dict:
        host, port = self.normalize_snapserver(host_value, port_value)
        started = asyncio.get_running_loop().time()
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 5)
            writer.close()
            await writer.wait_closed()
            return {
                "ok": True,
                "host": host,
                "port": port,
                "latency_ms": round((asyncio.get_running_loop().time() - started) * 1000),
            }
        except Exception as exc:
            return {"ok": False, "host": host, "port": port, "error": str(exc)}

    async def stream_status(self, zone) -> dict:
        if self.backend_for(zone) != AudioBackend.PULSE or not zone.snapclient_pid:
            return {"streaming": False, "state": "idle"}
        code, out, _ = await self.cmd("pactl", "list", "sink-inputs")
        if code:
            return {"streaming": False, "state": "unavailable"}
        for block in out.split("Sink Input #"):
            if f'application.process.id = "{zone.snapclient_pid}"' in block or (
                zone.snapclient_id and zone.snapclient_id.lower() in block.lower()
            ):
                corked = "Corked: yes" in block
                return {"streaming": not corked, "state": "corked" if corked else "playing"}
        return {"streaming": False, "state": "idle"}

    async def sink_info(self, sink: str) -> dict | None:
        """Sink flags and volume from `pactl list sinks`. HW_VOLUME_CTRL = PulseAudio controls the speaker's
        hardware volume through AVRCP Absolute Volume (module-bluez5-device, avrcp_absolute_volume)."""
        code, out, _ = await self.cmd("pactl", "list", "sinks")
        if code != 0:
            return None
        for block in out.split("Sink #")[1:]:
            name = re.search(r"^\s*Name:\s*(\S+)\s*$", block, re.M)
            if not name or name.group(1) != sink:
                continue
            flags = re.search(r"^\s*Flags:\s*(.*)$", block, re.M)
            volume = re.search(r"^\s*Volume:.*?(\d+)%", block, re.M)
            flag_list = flags.group(1).split() if flags else []
            return {
                "flags": flag_list,
                "hw_volume": "HW_VOLUME_CTRL" in flag_list,
                "volume_percent": int(volume.group(1)) if volume else None,
            }
        return None

    async def set_sink_volume(self, zone, percent: int) -> bool:
        sink = zone.sink_name or await self.sink_for(zone.device_mac)
        if not sink:
            return False
        code, _, _ = await self.cmd("pactl", "set-sink-volume", sink, f"{max(0, min(100, int(percent)))}%")
        return code == 0

    async def diagnostics(self, zone_id: str | None = None) -> dict:
        result = {
            "pulse_server": self.pulse_server(),
            "pulse_candidates": {},
            "paths": {},
            "commands": {},
            "zones": {},
        }
        for path in self.PULSE_CANDIDATES:
            item = Path(path)
            result["pulse_candidates"][path] = {"exists": item.exists(), "is_socket": item.is_socket()}
        for path in ("/run/audio", "/dev/snd"):
            item = Path(path)
            entry = {"exists": item.exists(), "is_dir": item.is_dir()}
            if item.is_dir():
                try:
                    entry["items"] = sorted(x.name for x in item.iterdir())[:100]
                except Exception as exc:
                    entry["error"] = str(exc)
            result["paths"][path] = entry
        commands = {
            "pactl_info": ["pactl", "info"],
            "pactl_sinks": ["pactl", "list", "short", "sinks"],
            "pactl_sink_inputs": ["pactl", "list", "short", "sink-inputs"],
            "aplay_l": ["aplay", "-l"],
            "aplay_L": ["aplay", "-L"],
            "snapclient_version": ["snapclient", "--version"],
        }
        for name, command in commands.items():
            if not shutil.which(command[0]):
                result["commands"][name] = {"missing": True}
                continue
            code, output, error = await self.cmd(*command, timeout=8)
            result["commands"][name] = {
                "code": code,
                "stdout": output.splitlines()[:100],
                "stderr": error.splitlines()[:100],
            }
        result["pactl_cards"] = [
            {
                "name": c["name"],
                "active_profile": c["active_profile"],
                "profiles": [
                    f"{p['name']} ({'available' if p['available'] else 'unavailable'})" for p in c["profiles"]
                ],
            }
            for c in await self.cards()
            if c["name"].startswith("bluez_card.")
        ]
        zones = (
            [self.store.zones[zone_id]] if zone_id and zone_id in self.store.zones else list(self.store.zones.values())
        )
        for zone in zones:
            host, port = self.normalize_snapserver(zone.snapserver_host, zone.snapserver_port)
            result["zones"][zone.id] = {
                "name": zone.name,
                "backend": self.backend_for(zone).value,
                "player": self.player_arg(zone),
                "snapserver_host": host,
                "snapserver_port": port,
                "snapclient_pid": zone.snapclient_pid,
                "snapclient_alive": await self.process_alive(zone),
                "snapclient_exit_code": zone.snapclient_exit_code,
                "snapclient_last_error": zone.snapclient_last_error,
                "sink": zone.sink_name,
                "routing_ok": zone.routing_ok,
                "volume_mode": zone.volume_mode,
                "effective_volume_mode": zone.effective_volume_mode,
                "snapclient_mixer": zone.snapclient_mixer,
                "sink_info": await self.sink_info(zone.sink_name) if zone.sink_name and shutil.which("pactl") else None,
            }
        result["snapclient_mixer_supported"] = await self.mixer_supported()
        return result
