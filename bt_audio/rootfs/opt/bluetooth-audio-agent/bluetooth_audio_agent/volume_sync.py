"""One volume knob per zone.

ABSOLUTE mode (the PulseAudio sink has HW_VOLUME_CTRL, i.e. the speaker supports AVRCP Absolute Volume):
  - snapclient runs with `--mixer none`, so the stream is not attenuated in software;
  - MA slider -> Snapcast client volume -> (Client.OnVolumeChanged) -> `pactl set-sink-volume` -> AVRCP -> speaker;
  - speaker button -> BlueZ MediaTransport1.Volume -> `Client.SetVolume` -> MA slider.
SOFTWARE mode (the speaker does not report its volume):
  - sink at 100% (no extra attenuation), the MA slider attenuates in software in snapclient;
  - the speaker buttons work independently, because the speaker sends nothing.
"""

from __future__ import annotations

import time

from .models import VolumeMode


class VolumeSync:
    ECHO_WINDOW = 2.0  # s: a change from the speaker right after ours is an echo
    ECHO_TOLERANCE = 6  # %: the speaker may round to its own steps (JBL has about 16)

    def __init__(self, store, audio, snapcast):
        self.store = store
        self.audio = audio
        self.snapcast = snapcast
        self._sent_to_speaker: dict[str, tuple[int, float]] = {}
        self.on_zone_volume = None  # async callback(zone, percent): a phone playing on the zone follows (phones.py)

    def _zones_for_device(self, adapter_id, mac):
        return [
            z for z in self.store.zones.values() if z.adapter_id == adapter_id and z.device_mac.upper() == mac.upper()
        ]

    def _zone_for_client(self, client_id):
        return next((z for z in self.store.zones.values() if z.snapclient_id and z.snapclient_id == client_id), None)

    async def on_snapcast_volume(self, client_id: str, percent: int, muted: bool) -> None:
        """Music Assistant (or another control client) changed a Snapcast client's volume."""
        zone = self._zone_for_client(client_id)
        if not zone:
            return
        zone.volume = percent
        target = 0 if muted else percent
        if zone.effective_volume_mode == VolumeMode.ABSOLUTE:  # SOFTWARE: snapclient attenuates by itself
            await self._to_speaker(zone, target)
        if self.on_zone_volume:
            await self.on_zone_volume(zone, target)

    async def set_zone(self, zone, percent: int) -> None:
        """Set a zone's volume ourselves (a phone's buttons, or its end): the speaker and the MA slider."""
        zone.volume = percent
        if zone.effective_volume_mode == VolumeMode.ABSOLUTE:
            await self._to_speaker(zone, percent)
        await self._to_ma(zone, percent)

    async def _to_speaker(self, zone, target: int) -> None:
        ok = await self.audio.set_sink_volume(zone, target)
        self._sent_to_speaker[zone.id] = (target, time.monotonic())
        self.store.event(
            "debug" if ok else "warning",
            "volume",
            "MA -> speaker" if ok else "Could not set the sink volume",
            code="volume.to_speaker" if ok else "volume.sink_failed",
            zone_id=zone.id,
            percent=target,
        )

    async def on_transport_volume(self, adapter_id: str, mac: str, percent: int) -> None:
        """Speaker volume changed (buttons on the speaker or our own change)."""
        for zone in self._zones_for_device(adapter_id, mac):
            if zone.effective_volume_mode != VolumeMode.ABSOLUTE:
                continue
            sent = self._sent_to_speaker.get(zone.id)
            if sent and time.monotonic() - sent[1] < self.ECHO_WINDOW and abs(percent - sent[0]) <= self.ECHO_TOLERANCE:
                continue  # echo of our own change
            zone.volume = percent
            await self._to_ma(zone, percent)
            if self.on_zone_volume:
                await self.on_zone_volume(zone, percent)

    async def _to_ma(self, zone, percent: int) -> None:
        if not self.snapcast.connected:
            self.store.event(
                "warning",
                "volume",
                "Speaker button: no Snapserver connection, MA will not be updated",
                code="volume.no_snapserver",
                zone_id=zone.id,
            )
            return
        try:
            await self.snapcast.set_volume(zone.snapclient_id, percent)
        except (ConnectionError, RuntimeError, OSError, TimeoutError) as exc:
            self.store.event(
                "warning",
                "volume",
                "Could not pass the volume to Snapserver",
                code="volume.snapserver_failed",
                zone_id=zone.id,
                error=str(exc),
            )
            return
        self.store.event("debug", "volume", "Speaker -> MA", code="volume.to_ma", zone_id=zone.id, percent=percent)

    async def apply_on_connect(self, zone, device) -> None:
        """Once the sink exists: pick the mode and set the start volume."""
        info = await self.audio.sink_info(zone.sink_name) if zone.sink_name else None
        if info is None:
            return
        hw = bool(info["hw_volume"])
        if device is not None:
            device.hw_volume = hw
        mode = (
            zone.volume_mode
            if zone.volume_mode != VolumeMode.AUTO
            else (VolumeMode.ABSOLUTE if hw else VolumeMode.SOFTWARE)
        )
        if mode != zone.effective_volume_mode:
            self.store.event(
                "info",
                "volume",
                "Zone volume mode",
                code="volume.mode",
                zone_id=zone.id,
                mode=mode.value,
                hw_volume_ctrl=hw,
            )
        zone.effective_volume_mode = mode
        if not hw and info["volume_percent"] != 100:
            # Software sink: every % below 100 is extra attenuation on top of the MA slider.
            await self.audio.set_sink_volume(zone, 100)
            self.store.event(
                "info",
                "volume",
                "Sink set to 100% (speaker without Absolute Volume)",
                code="volume.sink_full",
                zone_id=zone.id,
                previous=info["volume_percent"],
            )
        if mode == VolumeMode.ABSOLUTE and info["volume_percent"] is not None:
            # Start from the speaker's own volume (no risk of a sudden jump to max) and show it in MA.
            zone.volume = info["volume_percent"]
            if self.snapcast.connected and zone.snapclient_id:
                try:
                    await self.snapcast.set_volume(zone.snapclient_id, info["volume_percent"])
                except (ConnectionError, RuntimeError, OSError, TimeoutError) as exc:
                    self.store.event(
                        "warning",
                        "volume",
                        "Could not sync the start volume",
                        code="volume.start_sync_failed",
                        zone_id=zone.id,
                        error=str(exc),
                    )
