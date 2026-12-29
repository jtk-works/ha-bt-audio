"""Resume playback after a Music Assistant restart/update.

Established from the MA code (stable):
- on shutdown `PlayerQueuesController.close()` STOPS the playing queues,
- after startup a queue comes back from the cache as IDLE (with its track and position kept),
- MA has no auto-resume option; `players/cmd/play` on an idle player resumes the queue.

So BT Audio keeps a per-zone snapshot `ma_was_playing` (in state.json):
- updated continuously from the MA player state; a change to "not playing" counts only after IDLE_DEBOUNCE s,
  so the stop MA performs right before shutting down does not overwrite the snapshot;
- frozen on `core_state_updated` = stopping/stopped or when the connection drops;
- after reconnecting: zones with `ma_was_playing` get `players/cmd/play` if their player is not playing.
The same works after a BT Audio/HAOS restart (snapshot loaded from state.json, start in the frozen state).

MA also stops a player whose snapclient goes away for a moment. BT Audio restarts snapclient itself, usually when a speaker
is switched on again, so `snapclient_restarts` starts the music that this stopped.
"""

from __future__ import annotations

import asyncio
import time

from .models import now_iso
from .music_assistant import MAError, player_state


class PlaybackResume:
    IDLE_DEBOUNCE = 15  # s
    WAIT_FOR_PLAYER = 180  # s: snapclient must connect to MA's new snapserver, and MA must load its queues
    SETTLE = 3  # s: margin after the player appears
    STOP_SEEN = 6  # s: MA reports the stop about a second after snapclient went away
    RESTART_WAIT = 20  # s: for the player to come back with the new snapclient
    STEP = 0.5  # s
    PLAY_ATTEMPTS = 3

    def __init__(self, store, ma):
        self.store = store
        self.ma = ma
        self.frozen = True  # until the first connection the snapshot from state.json applies
        self._idle_since: dict[str, float] = {}
        self._task: asyncio.Task | None = None
        self._restarts: dict[str, asyncio.Task] = {}  # zone_id -> _play_on
        ma.on_connected.append(self._on_connected)
        ma.on_disconnected.append(self._on_disconnected)
        ma.on_core_state.append(self._on_core_state)

    async def _on_core_state(self, status):
        if status in ('stopping', 'stopped') and not self.frozen:
            self.frozen = True
            self.store.event(
                'info',
                'resume',
                'MA is shutting down – zone playback state frozen',
                code='resume.frozen',
                playing=[z.name for z in self.store.zones.values() if z.ma_was_playing],
            )

    async def _on_disconnected(self):
        self.frozen = True
        self._idle_since.clear()
        if self._task and not self._task.done():
            self._task.cancel()

    async def _on_connected(self):
        # Do not block the MA client loop: waiting for the players can take minutes.
        self._task = asyncio.create_task(self._resume_all())

    def observe(self, zone, player: dict | None) -> None:
        """Called on every monitor tick. Updates the snapshot when it is not frozen."""
        if self.frozen or player is None:
            return
        now = time.monotonic()
        if player_state(player) == 'playing':
            self._idle_since.pop(zone.id, None)
            if not zone.ma_was_playing:
                zone.ma_was_playing, zone.ma_snapshot_at = True, now_iso()
                self.store.save()
            return
        since = self._idle_since.setdefault(zone.id, now)
        if zone.ma_was_playing and now - since >= self.IDLE_DEBOUNCE:
            zone.ma_was_playing, zone.ma_snapshot_at = False, now_iso()
            self.store.save()

    def snapclient_restarts(self, zone) -> None:
        """Call it right before snapclient of a zone is stopped only to start it again."""
        player = self.ma.match(zone)
        if self.frozen or not player or player_state(player) != 'playing':
            return
        if player.get('synced_to'):  # its leader plays on and takes it back
            return
        running = self._restarts.get(zone.id)
        if not running or running.done():
            self._restarts[zone.id] = asyncio.create_task(self._play_on(zone))

    def _plays(self, zone) -> bool:
        return player_state(self.ma.match(zone) or {}) == 'playing'

    async def _play_on(self, zone) -> None:
        start = time.monotonic()
        while self._plays(zone):
            if time.monotonic() - start > self.STOP_SEEN:
                return  # MA did not notice the restart
            await asyncio.sleep(self.STEP)
        error, attempts = 'the player did not come back', 0
        while time.monotonic() - start < self.RESTART_WAIT and attempts < self.PLAY_ATTEMPTS:
            await asyncio.sleep(self.STEP * 2)
            player = self.ma.match(zone)
            if self.frozen or zone.id not in self.store.zones:
                return
            if not player or not player.get('available', True):
                continue
            attempts += 1
            try:
                if player_state(player) != 'playing':
                    await self.ma.action(player['player_id'], 'play')
                error = 'the player did not start'
            except (MAError, ConnectionError, asyncio.TimeoutError) as exc:
                error = str(exc) or type(exc).__name__
            for _ in range(8):
                if self._plays(zone):
                    self.store.event(
                        'info',
                        'resume',
                        'Playback goes on after the restart of snapclient',
                        code='resume.after_snapclient',
                        zone_id=zone.id,
                    )
                    return
                await asyncio.sleep(self.STEP)
        self.store.event(
            'warning',
            'resume',
            'Playback stopped with the restart of snapclient',
            code='resume.after_snapclient_failed',
            zone_id=zone.id,
            error=error,
        )

    async def _resume_all(self):
        cancelled = False
        try:
            if not self.store.settings.resume_after_ma_restart:
                return
            zones = [z for z in self.store.zones.values() if z.enabled and z.ma_was_playing]
            if zones:
                await asyncio.gather(*(self._resume_zone(z) for z in zones))
        except asyncio.CancelledError:
            cancelled = True  # MA disconnected again: the snapshot stays frozen until the next connection
            raise
        finally:
            if not cancelled:
                self.frozen = False

    async def _resume_zone(self, zone):
        deadline = time.monotonic() + self.WAIT_FOR_PLAYER
        while time.monotonic() < deadline:
            player = self.ma.match(zone)
            if player and player.get('available', True) and self.ma.core_status in (None, 'running'):
                await asyncio.sleep(self.SETTLE)
                player = self.ma.match(zone) or player
                if player_state(player) == 'playing':
                    return
                try:
                    await self.ma.action(player['player_id'], 'play')
                except (MAError, ConnectionError, asyncio.TimeoutError) as exc:
                    self.store.event(
                        'warning',
                        'resume',
                        'Could not resume playback after the MA restart',
                        code='resume.failed',
                        zone_id=zone.id,
                        error=str(exc),
                    )
                    return
                self.store.event(
                    'info',
                    'resume',
                    'Resumed playback after the Music Assistant restart',
                    code='resume.done',
                    zone_id=zone.id,
                    player_id=player['player_id'],
                )
                return
            await asyncio.sleep(3)
        self.store.event(
            'warning',
            'resume',
            'The zone player did not appear in MA – not resumed',
            code='resume.no_player',
            zone_id=zone.id,
            waited_s=self.WAIT_FOR_PLAYER,
        )
