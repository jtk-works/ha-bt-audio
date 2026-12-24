"""Keep the speaker awake between songs.

When nothing plays, HA's PulseAudio suspends the idle Bluetooth sink (module-suspend-on-idle), the A2DP transport is
released and the speaker's own auto-off timer switches it off. One `pacat` stream per zone with an inaudible 2 Hz
tone keeps the sink running and gives the speaker's silence detection a signal. It also runs during playback (mixed
in, inaudible), so a sink that has to wake up never cuts off the start of a song.
With IdleMode.SLEEP_AFTER the tone stops `idle_minutes` after the music (or after the speaker connected).
"""

from __future__ import annotations

import asyncio
import math
import os
import sys
import time
from array import array

from .models import AudioBackend, IdleMode, ZoneState

RATE = 44100
FREQ_HZ = 2  # infrasound: below what a speaker (and the ear) reproduces, unlike plain zeros it is not "silence"
LEVEL = 0.01  # of full scale, about -40 dBFS; raise it if a speaker still falls asleep


def tone_buffer(rate: int = RATE, freq: int = FREQ_HZ, level: float = LEVEL) -> bytes:
    """One second of mono s16le. A whole number of periods, so looping it has no click."""
    peak = round(32767 * level)
    samples = array('h', (round(peak * math.sin(2 * math.pi * freq * i / rate)) for i in range(rate)))
    if sys.byteorder == 'big':
        samples.byteswap()
    return samples.tobytes()


class KeepAwake:
    CLIENT_NAME = 'bt-audio-keep-awake'

    def __init__(self, store, audio):
        self.store = store
        self.audio = audio
        self.procs: dict[str, asyncio.subprocess.Process] = {}
        self.sinks: dict[str, str] = {}  # zone_id -> sink the running stream plays to
        self.writers: dict[str, asyncio.Task] = {}
        self.errors: dict[str, str] = {}  # zone_id -> last reported error, so a failing stream is logged once
        self.last_active: dict[str, float] = {}  # zone_id -> time.monotonic() when it last played or connected
        self.clock = time.monotonic
        self.spawn = asyncio.create_subprocess_exec
        self.buffer = tone_buffer()

    def _track(self, zones) -> None:
        """Restarts the SLEEP_AFTER countdown while a zone plays and when its speaker connects."""
        ready = {z.id: z for z in zones if z.state == ZoneState.READY}
        self.last_active = {zid: t for zid, t in self.last_active.items() if zid in ready}
        for zone in ready.values():
            if zone.streaming or zone.phone or zone.id not in self.last_active:
                self.last_active[zone.id] = self.clock()

    def _awake_now(self, zone) -> bool:
        if zone.idle_mode == IdleMode.SLEEP_AFTER:
            return self.clock() - self.last_active.get(zone.id, self.clock()) < zone.idle_minutes * 60
        return zone.idle_mode == IdleMode.KEEP_AWAKE

    def wanted(self, zone) -> bool:
        return (
            zone.enabled
            and self._awake_now(zone)
            and zone.state == ZoneState.READY
            and bool(zone.sink_name)
            and self.audio.backend_for(zone) == AudioBackend.PULSE
        )

    def command(self, zone) -> list[str]:
        return [
            'pacat',
            '--playback',
            f'--device={zone.sink_name}',
            '--format=s16le',
            f'--rate={RATE}',
            '--channels=1',
            f'--client-name={self.CLIENT_NAME}',
            f'--stream-name={zone.id}',
        ]

    async def reconcile(self, zones) -> None:
        """Called every monitor tick: start missing or dead streams, follow sink changes, stop unwanted ones."""
        self._track(zones)
        wanted = {z.id: z for z in zones if self.wanted(z)}
        for zone_id in [zid for zid in self.procs if zid not in wanted]:
            await self.stop(zone_id)
        for zone in wanted.values():
            process = self.procs.get(zone.id)
            if process and process.returncode is None and self.sinks.get(zone.id) == zone.sink_name:
                self.errors.pop(zone.id, None)
                continue
            if process and process.returncode is not None:
                output = await process.stderr.read() if process.stderr else b''
                self._report(zone, f'pacat exited with code {process.returncode}: {output.decode(errors="ignore")}')
            await self.stop(zone.id)
            await self._start(zone)

    def _report(self, zone, error: str) -> None:
        error = error.strip()
        if self.errors.get(zone.id) != error:
            self.store.event(
                'warning',
                'keep_awake',
                'Keep-awake stream failed',
                code='keep_awake.failed',
                zone_id=zone.id,
                error=error,
            )
        self.errors[zone.id] = error

    async def _start(self, zone) -> None:
        env = os.environ.copy()
        env['PULSE_SERVER'] = self.audio.pulse_server()
        try:
            process = await self.spawn(
                *self.command(zone),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        except OSError as exc:  # e.g. pacat missing
            self._report(zone, f'{type(exc).__name__}: {exc}')
            return
        self.procs[zone.id] = process
        self.sinks[zone.id] = zone.sink_name
        self.writers[zone.id] = asyncio.create_task(self._feed(process))
        self.store.event(
            'info',
            'keep_awake',
            'Keep-awake stream started',
            code='keep_awake.started',
            zone_id=zone.id,
            sink=zone.sink_name,
        )

    async def _feed(self, process) -> None:
        # pacat reads only as fast as it plays, so the pipe paces this loop.
        try:
            while True:
                process.stdin.write(self.buffer)
                await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            return  # pacat exited; reconcile() reports why and starts it again

    async def stop(self, zone_id: str) -> None:
        writer = self.writers.pop(zone_id, None)
        process = self.procs.pop(zone_id, None)
        self.sinks.pop(zone_id, None)
        if writer:
            writer.cancel()
        if process and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
