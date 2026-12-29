from __future__ import annotations

import asyncio
import random
import time

from .models import AudioBackend, ZoneState, now_iso


class SpeakerUnavailable(RuntimeError):
    """Speaker switched off / out of range: retry at a short, fixed interval (no growing backoff)."""


class ZoneSupervisor:
    BACKOFF = [2, 5, 10, 20, 30, 60]  # other errors (sink, routing, snapclient)
    HEALTH_INTERVAL = 10  # s: light check of a zone in the READY state
    SINK_WAIT_STEPS = 20  # x 0.5 s
    RECONNECT_PAUSE = 2  # s
    POWER_ON_EVERY = 60  # s between attempts to switch on a zone's adapter

    @staticmethod
    def before_restart(zone) -> None:
        """snapclient goes away for a moment, which stops the music in Music Assistant. Set in context.py."""

    def __init__(self, store, bluez, audio, notify, volume=None):
        self.store = store
        self.bluez = bluez
        self.audio = audio
        self.notify = notify
        self.volume = volume
        self.tasks: dict[str, asyncio.Task] = {}
        self.wakeups: dict[str, asyncio.Event] = {}
        self.last_error: dict[str, str] = {}
        self.power_errors: dict[str, str] = {}
        self.power_attempts: dict[
            str, float
        ] = {}  # adapter_id -> time.monotonic() of the last switch-on  # adapter_id -> last error switching it on
        self.release_errors: dict[str, str] = {}  # zone_id -> last error disconnecting a released speaker
        self.profile_errors: dict[str, str] = {}  # zone_id -> last pactl error, so a failing switch is logged once

    def start(self, zone_id: str) -> None:
        if zone_id not in self.tasks or self.tasks[zone_id].done():
            self.tasks[zone_id] = asyncio.create_task(self.run(zone_id))

    async def halt(self, zone_id: str) -> None:
        """Stops the zone loop only: snapclient keeps running, so the player stays available in Music Assistant."""
        task = self.tasks.pop(zone_id, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def stop(self, zone_id: str) -> None:
        await self.halt(zone_id)
        await self.audio.stop(zone_id)

    def wake(self, zone_id: str) -> None:
        self.wakeups.setdefault(zone_id, asyncio.Event()).set()

    async def on_connection(self, adapter_id: str, mac: str, connected: bool) -> None:
        """BlueZ Device1.Connected signal: wake the zone loop at once (e.g. the speaker connected or disconnected itself)."""
        for zone in self.store.zones.values():
            if zone.adapter_id == adapter_id and zone.device_mac.upper() == mac.upper():
                self.wakeups.setdefault(zone.id, asyncio.Event()).set()

    async def on_snapclient_exit(self, zone_id: str, code: int | None) -> None:
        """snapclient died on its own (e.g. SIGSEGV = -11): log it and restart at once, not at the next health check."""
        zone = self.store.zones.get(zone_id)
        if zone is None:
            return
        self.store.event(
            "warning",
            "snapclient",
            f"snapclient exited with code {code}, restarting",
            code="snapclient.crashed",
            zone_id=zone_id,
            exit_code=code,
            stderr=zone.snapclient_last_error,
        )
        self.before_restart(zone)
        self.wakeups.setdefault(zone_id, asyncio.Event()).set()

    async def _sleep(self, zone, seconds: float) -> None:
        event = self.wakeups.setdefault(zone.id, asyncio.Event())
        try:
            await asyncio.wait_for(event.wait(), seconds)
        except asyncio.TimeoutError:
            pass
        event.clear()

    async def transition(self, zone, state: ZoneState, reason: str | None = None) -> None:
        if zone.state == state and zone.state_reason == reason:
            return  # no state write or broadcast when nothing changed
        zone.state = state
        zone.state_reason = reason
        zone.updated_at = now_iso()
        self.store.save()
        await self.notify()

    def _log_error(self, zone, level: str, message: str, code: str, **data) -> None:
        # An event when the error text changes or every 50 attempts: a switched-off speaker does not flood the log.
        if self.last_error.get(zone.id) != message or zone.retry_count % 50 == 0:
            self.store.event(level, "supervisor", message, zone_id=zone.id, code=code, retry=zone.retry_count, **data)
        self.last_error[zone.id] = message

    def _should_start_snapclient(self, zone, device) -> bool:
        policy = zone.snapclient_policy.value
        return policy in ("always", "when_enabled") or (
            policy == "when_speaker_available" and bool(device and device.connected)
        )

    async def _power_on_adapter(self, zone) -> bool:
        """The zone's adapter is switched off (BlueZ: br-connection-adapter-not-powered): switch it on, at most once
        per POWER_ON_EVERY per adapter, so an adapter that will not stay on is not switched on in a loop."""
        now = time.monotonic()
        if now - self.power_attempts.get(zone.adapter_id, -self.POWER_ON_EVERY) < self.POWER_ON_EVERY:
            return False
        self.power_attempts[zone.adapter_id] = now
        try:
            await self.bluez.power_on(zone.adapter_id)
        except Exception as exc:  # D-Bus error / timeout; logged once per adapter and error
            error = str(exc) or type(exc).__name__
            if self.power_errors.get(zone.adapter_id) != error:
                self.power_errors[zone.adapter_id] = error
                self.store.event(
                    "warning",
                    "adapter",
                    f"Could not switch on {zone.adapter_id}",
                    code="adapter.power_on_failed",
                    zone_id=zone.id,
                    adapter=zone.adapter_id,
                    error=error,
                )
            return False
        self.power_errors.pop(zone.adapter_id, None)
        self.store.event(
            "info", "adapter", f"Switched on {zone.adapter_id}", code="adapter.powered_on", adapter=zone.adapter_id
        )
        return True

    async def _switch_card_to_a2dp(self, zone) -> bool:
        """True when the speaker's PulseAudio card was switched to an A2DP profile (then its sink appears)."""
        try:
            switched = await self.audio.ensure_a2dp_profile(zone.device_mac)
        except RuntimeError as exc:
            if self.profile_errors.get(zone.id) != str(exc):
                self.profile_errors[zone.id] = str(exc)
                self.store.event(
                    "warning",
                    "audio",
                    "Could not switch the speaker to A2DP in PulseAudio",
                    code="audio.card_profile_failed",
                    zone_id=zone.id,
                    error=str(exc),
                )
            return False
        if not switched:
            return False
        self.profile_errors.pop(zone.id, None)
        card, old, new = switched
        self.store.event(
            "info",
            "audio",
            "Speaker switched to A2DP in PulseAudio",
            code="audio.card_profile_set",
            zone_id=zone.id,
            card=card,
            old=old,
            new=new,
        )
        return True

    async def disconnect_released(self, zone) -> bool:
        """Disconnects a released zone's speaker, also when the speaker came back by itself."""
        await self.audio.park(zone)  # first, so PulseAudio does not move the stream to another speaker
        try:
            await self.bluez.disconnect(zone.adapter_id, zone.device_mac)
        except Exception as exc:  # D-Bus error / timeout: the zone loop tries again; logged once per error
            error = str(exc) or type(exc).__name__
            if self.release_errors.get(zone.id) != error:
                self.release_errors[zone.id] = error
                self.store.event(
                    "warning",
                    "release",
                    "Could not disconnect the released speaker",
                    code="release.disconnect_failed",
                    zone_id=zone.id,
                    error=error,
                )
            return False
        self.release_errors.pop(zone.id, None)
        return True

    async def _wait_for_sink(self, zone) -> str | None:
        for _ in range(self.SINK_WAIT_STEPS):
            sink = await self.audio.sink_for(zone.device_mac)
            if sink:
                return sink
            await asyncio.sleep(0.5)
        return None

    async def run(self, zone_id: str) -> None:
        zone = self.store.zones[zone_id]
        while zone.enabled:
            try:
                if zone.manual_disconnect and zone.released_until and time.time() >= zone.released_until:
                    zone.manual_disconnect, zone.released_until = False, None
                    self.store.save()
                    self.store.event("info", "release", "Release time is over", code="release.expired", zone_id=zone.id)
                device = self.store.get(zone.adapter_id, zone.device_mac)
                if zone.manual_disconnect and device and device.connected:
                    await self.disconnect_released(zone)
                if self._should_start_snapclient(zone, device):
                    # Default policy `always`: snapclient runs even while the speaker is off,
                    # so MA streams all the time and the speaker plays as soon as it is switched on.
                    await self.audio.ensure_snapclient(zone)
                if zone.manual_disconnect:
                    await self.transition(zone, ZoneState.UNAVAILABLE, "manual_disconnect")
                    left = zone.released_until - time.time() if zone.released_until else self.HEALTH_INTERVAL
                    await self._sleep(zone, max(0.05, min(self.HEALTH_INTERVAL, left)))
                    await self.bluez.refresh_devices()
                    continue

                if not device or not device.connected:
                    await self.audio.park(zone)
                    if zone.state_reason != "speaker_off_or_out_of_range":
                        # On repeated attempts to a switched-off speaker the state stays UNAVAILABLE (no write every 5 s).
                        await self.transition(zone, ZoneState.CONNECTING, "connecting_bluetooth")
                    try:
                        await self.bluez.connect(zone.adapter_id, zone.device_mac)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:  # D-Bus error / timeout: speaker unavailable
                        if "not-powered" in str(exc) and await self._power_on_adapter(zone):
                            continue  # try the speaker again at once
                        raise SpeakerUnavailable(str(exc) or type(exc).__name__) from exc
                    device = self.store.get(zone.adapter_id, zone.device_mac)
                    if not device or not device.connected:
                        raise SpeakerUnavailable("Connect() returned without error, but the device is not connected")
                    await self.transition(zone, ZoneState.CONNECTED_BT, "bluetooth_connected")

                pulse = self.audio.backend_for(zone) == AudioBackend.PULSE
                sink = None
                if pulse:
                    sink = await self._wait_for_sink(zone)
                    if not sink and await self._switch_card_to_a2dp(zone):
                        sink = await self._wait_for_sink(zone)
                    if not sink:
                        # Partial connection (e.g. AVRCP only): add the A2DP profile.
                        await self.transition(zone, ZoneState.WAITING_FOR_A2DP_SINK, "connecting_a2dp_profile")
                        await self.bluez.connect_a2dp(zone.adapter_id, zone.device_mac)
                        sink = await self._wait_for_sink(zone)
                    if not sink:
                        await self.audio.park(zone)
                        if not await self.audio.card_for(zone.device_mac):
                            raise RuntimeError("A2DP sink unavailable (no PulseAudio card)")
                        raise RuntimeError("A2DP sink unavailable")

                # Zone already ready and nothing changed: only a light check, no re-routing.
                if (
                    zone.state == ZoneState.READY
                    and sink == zone.sink_name
                    and (zone.snapclient_policy.value == "disabled" or await self.audio.process_alive(zone))
                    and not (pulse and self.volume and await self.volume.outdated(zone))
                ):
                    if pulse and not zone.routing_ok and zone.snapclient_policy.value != "disabled":
                        # snapclient opens its stream when playback starts; it may land on the default sink.
                        ok, _ = await self.audio.route(zone)
                        if ok:
                            await self.transition(zone, ZoneState.READY, "ready")
                    await self._sleep(zone, self.HEALTH_INTERVAL)
                    await self.bluez.refresh_devices()
                    continue

                zone.sink_name = sink
                if pulse and self.volume and await self.volume.apply_on_connect(zone, device):
                    await self.audio.park(zone)  # first, so PulseAudio does not move the stream to another speaker
                    await self.bluez.disconnect(zone.adapter_id, zone.device_mac)
                    await asyncio.sleep(self.RECONNECT_PAUSE)
                    continue
                if zone.snapclient_policy.value != "disabled":
                    wanted_mixer = await self.audio.mixer_arg(zone) or "software"
                    if await self.audio.process_alive(zone) and zone.snapclient_mixer != wanted_mixer:
                        self.store.event(
                            "info",
                            "snapclient",
                            "Restarting snapclient: mixer changed",
                            code="snapclient.mixer_restart",
                            zone_id=zone.id,
                            old=zone.snapclient_mixer,
                            new=wanted_mixer,
                        )
                        self.before_restart(zone)
                        await self.audio.stop(zone.id)
                    spawned_on = self.audio.spawn_sinks.get(zone.id)
                    if pulse and spawned_on and spawned_on != sink and await self.audio.process_alive(zone):
                        # Started while the speaker was off (on the silent output): new streams must open on the speaker.
                        self.store.event(
                            "info",
                            "snapclient",
                            "Restarting snapclient: the speaker's output appeared",
                            code="snapclient.sink_restart",
                            zone_id=zone.id,
                            old=spawned_on,
                            new=sink,
                        )
                        self.before_restart(zone)
                        await self.audio.stop(zone.id)
                    if not await self.audio.process_alive(zone):
                        await self.audio.ensure_snapclient(zone)

                await self.transition(zone, ZoneState.ROUTING_AUDIO, "routing")
                ok, _ = await self.audio.route(zone)
                if not ok:
                    await asyncio.sleep(1)
                    ok, _ = await self.audio.route(zone)
                if not ok and not (pulse and await self.audio.process_alive(zone)):
                    raise RuntimeError("snapclient stream not found")
                zone.retry_count = 0
                self.last_error.pop(zone.id, None)
                # No stream while snapclient runs = nothing plays yet: ready, and the stream is routed once it opens.
                await self.transition(zone, ZoneState.READY, "ready" if ok else "waiting_for_playback")
                await self._sleep(zone, self.HEALTH_INTERVAL)
                await self.bluez.refresh_devices()
            except asyncio.CancelledError:
                raise
            except SpeakerUnavailable as exc:
                zone.retry_count += 1
                delay = max(2, int(self.store.settings.reconnect_interval)) + random.random()
                self._log_error(
                    zone,
                    "info",
                    f"Speaker unavailable, retrying every {int(delay)} s",
                    "supervisor.speaker_unavailable",
                    seconds=int(delay),
                    error=str(exc),
                )
                await self.transition(zone, ZoneState.UNAVAILABLE, "speaker_off_or_out_of_range")
                await self._sleep(zone, delay)  # a Connected=True signal wakes it earlier
            except Exception as exc:  # the zone supervisor must not die; the error is logged and retried
                zone.retry_count += 1
                delay = self.BACKOFF[min(zone.retry_count - 1, len(self.BACKOFF) - 1)] + random.random()
                error = str(exc) or type(exc).__name__
                self._log_error(zone, "warning", error, "supervisor.error", error=error, retry_in=round(delay, 1))
                await self.transition(zone, ZoneState.BACKOFF, str(exc))
                await self._sleep(zone, delay)
