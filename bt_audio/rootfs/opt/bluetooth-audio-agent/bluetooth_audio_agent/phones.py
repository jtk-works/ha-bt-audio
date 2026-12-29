"""A phone plays on a zone's speaker over Bluetooth, and the speaker goes back to Music Assistant afterwards.

phone -> Bluetooth adapter -> PulseAudio source -> module-loopback -> the speaker's sink

While a phone plays, its zones are "held": their snapclient plays into the silent output (ZoneAudioManager.held), so
Music Assistant is muted. With `phone_ma_mode` 'pause' its player is paused too, unless it is in a group (the group keeps
playing elsewhere). Only phones paired with
"Add phone" or the Home Assistant switch play here, so a stranger's phone cannot take a speaker over.

Volume: the phone's buttons and the zone's slider are one knob. PulseAudio attenuates the phone's source by the phone's
volume, so the loopback's own volume undoes that; otherwise the sound would be attenuated twice.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from dbus_next.errors import DBusError

from .bluez import plays_audio_to_us
from .models import AudioBackend, Phone, VolumeMode, ZoneState, now_iso
from .music_assistant import MAError, is_grouped, player_state

MA_ERRORS = (MAError, ConnectionError, asyncio.TimeoutError)
DEFAULT_VOLUME = 40  # %, when neither the zone nor the phone has reported a volume yet


@dataclass
class Session:
    """One phone from the start of its music to the end."""

    started: float
    silent_since: float | None = None  # when the phone stopped; the speaker goes back a moment later
    zones: list[str] = field(default_factory=list)
    rule: tuple = ()  # the settings the zones were chosen by


@dataclass
class Hold:
    """One zone a phone plays on, and what to give back to Music Assistant."""

    phone: str  # store key of the phone
    volume: int | None
    resume: bool = False  # we paused the MA player, so we start it again
    module: str | None = None  # PulseAudio id of the loopback
    sink: str | None = None
    buffer_ms: int = 0


def choose_zones(phone, settings, zones, playing) -> list:
    """Zones a phone plays on. `playing`: ids of the zones Music Assistant plays on right now.

    The phone's own zone wins when its speaker is on; then ⚙ `phone_target`: a fixed zone, all playing zones, or the
    zone that played last. A choice whose speaker is off falls back to the last one, so the phone is always heard."""
    if not zones:
        return []
    by_id = {z.id: z for z in zones}
    if phone.zone_id in by_id:
        return [by_id[phone.zone_id]]
    if settings.phone_target == 'zone' and settings.phone_zone_id in by_id:
        return [by_id[settings.phone_zone_id]]
    active = [z for z in zones if z.id in playing]
    if settings.phone_target == 'all' and active:
        return active
    return [max(active or zones, key=lambda z: z.last_played_at or '')]


class PhoneBridge:
    STOPPED_AFTER = 5.0  # s: sound from an app that reports no player counts as music only when it lasts
    ECHO_WINDOW = 2.0  # s: a volume from the phone right after ours is an echo
    ECHO_TOLERANCE = 7  # %: Android has about 15 volume steps
    SETTLE = 3.0  # s after the remote control connects: a volume then is the phone's memory, not its buttons
    VOLUME_WAIT = 4.0  # s: a phone tells its volume within 0.3 s
    FADE_FROM = 20  # %: quieter than that cannot be heard (PulseAudio's scale is cubic)
    FADE_STEP = 0.1  # s
    FADE_WAIT = 10.0  # s: a resumed player starts after a moment, with a new stream
    MAX_BOOST = 1000  # %: limit for the loopback at a very low phone volume

    def __init__(self, store, bluez, audio, ma, volume, notify):
        self.store = store
        self.bluez = bluez
        self.audio = audio
        self.ma = ma
        self.volume = volume
        self.notify = notify
        self.clock = time.monotonic
        self.sleep = asyncio.sleep
        self.fades: dict[str, asyncio.Task] = {}  # zone id -> Music Assistant getting louder after a phone
        self.sessions: dict[str, Session] = {}  # store key of the phone -> Session
        self.holds: dict[str, Hold] = {}  # zone id -> Hold
        self.shown: dict[str, tuple] = {}  # what the panel got last, see _shown()
        self.levels: dict[str, int] = {}  # store key of the phone -> its volume, % (100 = it has no remote volume)
        self.sent: dict[str, tuple[int, float]] = {}  # the last volume we sent to the phone
        self.settling: dict[str, float] = {}  # until when a volume from the phone is not from its buttons
        # Phones that watch our volume, but have not told theirs in this connection yet: since when.
        self.silent: dict[str, float] = {}
        self.renewed: set[str] = set()  # once per connection
        self.active_since: dict[str, float] = {}
        self.idle_since: dict[str, float] = {}  # connected phones that do not play here
        self.errors: dict[str, str] = {}  # last reported error per phone, so a failure is logged once
        self.on_shortcut = lambda wanted: None  # adapter -> (phone, speaker), see esp_shortcut.py
        self.lock = asyncio.Lock()
        self.tasks: set[asyncio.Task] = set()
        # Pairing window
        self.pairing_adapter: str | None = None
        self.pairing_until = 0.0  # epoch seconds
        self.pairing_known: set[str] = set()  # devices paired before the window opened
        self.last_paired: str | None = None
        self._pairing_task: asyncio.Task | None = None

    # ---------------------------------------------------------------- which devices are phones

    def key(self, adapter_id, mac) -> str:
        return self.store.key(adapter_id, mac)

    def is_phone(self, adapter_id, mac) -> bool:
        """A phone of ours, or the one being paired right now: it does not count as the adapter's audio device."""
        if self.key(adapter_id, mac) in self.store.phones:
            return True
        d = self.store.get(adapter_id, mac)
        return adapter_id == self.pairing_adapter and bool(d) and plays_audio_to_us(d)

    def is_playing(self, key: str) -> bool:
        """The phone sends sound that is music. A notification while its player is paused is not."""
        d = self.store.devices.get(key)
        if not d or not d.connected or d.transport_state not in ('pending', 'active'):
            self.active_since.pop(key, None)
            return False
        since = self.active_since.setdefault(key, self.clock())
        if d.player_status == 'stopped':
            return self.clock() - since >= self.STOPPED_AFTER
        return d.player_status != 'paused'

    def phone_name(self, key: str) -> str:
        d, phone = self.store.devices.get(key), self.store.phones.get(key)
        return (d and (d.alias or d.name)) or (phone and phone.name) or key

    # ---------------------------------------------------------------- playing

    def trigger(self) -> None:
        """Something changed in BlueZ: look at the phones at once, not at the next monitor tick."""
        self._spawn(self._reconcile_and_notify())

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _reconcile_and_notify(self) -> None:
        await self.reconcile()
        shown = self._shown()
        if shown != self.shown:
            self.shown = shown
            await self.notify()

    def _shown(self):
        return {zone_id: (hold.phone, self.now_playing(zone_id)) for zone_id, hold in self.holds.items()}

    async def reconcile(self) -> None:
        async with self.lock:
            now = self.clock()
            for key in self.store.phones:
                self._track(key, now)
                self._check_volume(key, now)
            for key in [k for k in self.sessions if k not in self.store.phones]:
                del self.sessions[key]
            self._disconnect_idle(now)
            wanted: dict[str, str] = {}
            for key, session in sorted(self.sessions.items(), key=lambda item: item[1].started):
                session.zones = [z for z in session.zones if z in self.store.zones]
                rule = self._rule(key)
                if not session.zones or session.rule != rule:  # changed while it plays: moves at once
                    session.zones = [z.id for z in self._choose(key, session.zones)] or session.zones
                    session.rule = rule
                wanted.update(dict.fromkeys(session.zones, key))
            self.on_shortcut(self._shortcuts(wanted))  # ends before Music Assistant gets a speaker back
            for zone_id in [z for z in self.holds if z not in wanted]:
                await self._release(zone_id)
            loaded = await self.audio.loopbacks() if self.holds or wanted else set()
            for zone_id, key in wanted.items():
                await self._hold(self.store.zones[zone_id], key, loaded)
            self.on_shortcut(self._shortcuts(wanted))

    def _shortcuts(self, wanted: dict[str, str]) -> dict[str, tuple[str, str]]:
        """Phones whose music needs nothing from us: one speaker, on the same adapter. The phone sends full volume when it
        has a remote volume, so the speaker has to attenuate by itself."""
        found = {}
        for key in self.sessions:
            phone, zones = self.store.phones[key], self._zones_of(key)
            if [z.id for z in zones] != [z for z, k in wanted.items() if k == key] or len(zones) != 1:
                continue
            if not self.holds[zones[0].id].module:
                continue
            if zones[0].adapter_id == phone.adapter_id and zones[0].effective_volume_mode == VolumeMode.ABSOLUTE:
                found.setdefault(phone.adapter_id, (phone.mac.upper(), zones[0].device_mac.upper()))
        return found

    def _track(self, key: str, now: float) -> None:
        session = self.sessions.get(key)
        if self.is_playing(key):
            if session:
                session.silent_since = None
            else:
                self.sessions[key] = Session(started=now)
        elif session:
            if session.silent_since is None:
                session.silent_since = now
            # A phone may stop the stream between two songs, so the speaker waits.
            left = session.silent_since + self.store.settings.phone_return_seconds - now
            if left <= 0:
                del self.sessions[key]
                self.errors.pop(key, None)
            else:
                asyncio.get_running_loop().call_later(left + 0.05, self.trigger)

    def _disconnect_idle(self, now: float) -> None:
        """When headphones go off, Android moves the music to any other connected audio device: to our speaker.

        We cannot tell that from Play on the phone, so a phone that plays nothing here does not stay connected."""
        limit = self.store.settings.phone_idle_minutes * 60
        for key in self.store.phones:
            d = self.store.devices.get(key)
            if not limit or not d or not d.connected or key in self.sessions or self.pairing_adapter:
                self.idle_since.pop(key, None)
            elif now - self.idle_since.setdefault(key, now) >= limit:
                self.idle_since[key] = now  # when it fails: again after the same time
                self._spawn(self._disconnect(key))

    async def _disconnect(self, key: str) -> None:
        phone, name = self.store.phones[key], self.phone_name(key)
        try:
            await self.bluez.disconnect(phone.adapter_id, phone.mac)
        except (DBusError, asyncio.TimeoutError, RuntimeError) as exc:
            self._report_error(
                key, 'phone.idle_failed', 'Could not disconnect an idle phone', error=str(exc) or type(exc).__name__
            )
            return
        minutes = self.store.settings.phone_idle_minutes
        self.store.event(
            'info',
            'phone',
            'An idle phone was disconnected',
            code='phone.idle_disconnected',
            name=name,
            minutes=minutes,
        )
        await self.notify()

    def _usable(self, zone) -> bool:
        return (
            zone.enabled
            and zone.state == ZoneState.READY
            and bool(zone.sink_name)
            and self.audio.backend_for(zone) == AudioBackend.PULSE
        )

    def _ma_playing(self, zone) -> bool:
        player = self.ma.match(zone)
        return player_state(player) == 'playing' if player else zone.streaming

    def _rule(self, key: str) -> tuple:
        settings = self.store.settings
        return self.store.phones[key].zone_id, settings.phone_target, settings.phone_zone_id

    def _choose(self, key: str, current=()) -> list:
        """`current`: zones the phone plays on already. They count as playing, although Music Assistant may be paused."""
        zones = [z for z in self.store.zones.values() if self._usable(z)]
        playing = {z.id for z in zones if z.id in current or self._ma_playing(z)}
        chosen = choose_zones(self.store.phones[key], self.store.settings, zones, playing)
        if not chosen:
            self._report_error(key, 'phone.no_zone', 'A phone plays, but no speaker is ready')
        return chosen

    def _report_error(self, key: str, code: str, message: str, **data) -> None:
        text = f'{code} {data}'
        if self.errors.get(key) != text:
            self.errors[key] = text
            self.store.event('warning', 'phone', message, code=code, name=self.phone_name(key), **data)

    async def _hold(self, zone, key: str, loaded: set[str]) -> None:
        hold, buffer_ms = self.holds.get(zone.id), self.store.settings.phone_buffer_ms
        zone.phone = self.phone_name(key)
        if hold and (
            hold.phone != key  # another phone took over
            or hold.sink != zone.sink_name  # the speaker was replaced
            or hold.buffer_ms != buffer_ms  # changed in the settings: heard at once
            or not self._usable(zone)  # the speaker is off
        ):
            await self._stop_loopback(hold)
        if hold and hold.phone != key:
            hold.phone = key
        if not self._usable(zone) or (hold and hold.module and hold.module in loaded):
            return
        try:
            source = await self.audio.phone_source(self.store.phones[key].mac)
            if not source:
                raise RuntimeError('PulseAudio has no source for the phone')
        except RuntimeError as exc:
            if not hold:
                zone.phone = None  # Music Assistant keeps playing until the phone can be heard
            self._report_error(key, 'phone.audio_failed', 'Cannot play a phone on a speaker', error=str(exc))
            return
        if not hold:
            hold = self.holds[zone.id] = Hold(phone=key, volume=zone.volume)
            self.audio.held.add(zone.id)
            await self.audio.park(zone)
            await self._stop_fade(zone)
            await self._pause_ma(zone, hold)
            zone.last_played_at = now_iso()
            self.store.save()
            self.store.event(
                'info',
                'phone',
                'A phone plays on the speaker',
                code='phone.playing',
                zone_id=zone.id,
                name=zone.phone,
            )
        try:
            await self._match_volume(zone, key, source)
            hold.module = await self.audio.start_loopback(zone.id, source, zone.sink_name, buffer_ms)
            hold.sink, hold.buffer_ms = zone.sink_name, buffer_ms
            loaded.add(hold.module)
            await self._apply_loopback_volume(zone)
        except RuntimeError as exc:
            self._report_error(key, 'phone.audio_failed', 'Cannot play a phone on a speaker', error=str(exc))
            return
        self.errors.pop(key, None)

    async def _stop_loopback(self, hold: Hold) -> None:
        if hold.module:
            await self.audio.stop_loopback(hold.module)
            hold.module = None

    async def _release(self, zone_id: str) -> None:
        hold = self.holds.pop(zone_id)
        await self._stop_loopback(hold)
        zone = self.store.zones.get(zone_id)
        if not zone:
            self.audio.held.discard(zone_id)
            return
        # The volume first: Music Assistant must not come back at the phone's volume.
        if hold.volume is not None and hold.volume != zone.volume:
            await self.volume.set_zone(zone, hold.volume)
        zone.phone = None
        self.audio.held.discard(zone_id)
        usable, fade = self._usable(zone), self.store.settings.phone_fade_seconds
        if usable:
            if fade:  # before the stream moves to the speaker
                await self.audio.set_stream_volume(await self.audio.zone_streams(zone) or [], self.FADE_FROM)
            await self.audio.route(zone)
        self.store.event(
            'info', 'phone', 'The speaker is back with Music Assistant', code='phone.stopped', zone_id=zone_id
        )
        player = self.ma.match(zone)
        resume = hold.resume and player and player_state(player) != 'playing' and not zone.manual_disconnect
        if usable and fade:
            task = self.fades[zone_id] = asyncio.create_task(self._fade_in(zone, fade, wait=resume))
            task.add_done_callback(lambda t: self.fades.pop(zone_id) if self.fades.get(zone_id) is t else None)
        if resume:
            await self._ma_action(zone, player, 'play')

    async def _fade_in(self, zone, seconds: int, wait: bool) -> None:
        """Only the stream of Music Assistant gets louder: the zone's slider and the speaker's own volume stay."""
        try:
            streams = await self.audio.zone_streams(zone) or []
            for _ in range(round(self.FADE_WAIT / self.FADE_STEP) if wait else 0):
                if player_state(self.ma.match(zone) or {}) == 'playing' and streams:
                    break
                await self.sleep(self.FADE_STEP)
                found = await self.audio.zone_streams(zone) or []
                await self.audio.set_stream_volume([s for s in found if s not in streams], self.FADE_FROM)
                streams = found
            steps = round(seconds / self.FADE_STEP) if streams else 0
            for step in range(1, steps):
                percent = self.FADE_FROM + (100 - self.FADE_FROM) * step / steps
                await self.audio.set_stream_volume(streams, round(percent))
                await self.sleep(self.FADE_STEP)
        finally:  # whatever happens, the music must not stay quiet
            await self.audio.set_stream_volume(await self.audio.zone_streams(zone) or [], 100)

    async def _stop_fade(self, zone) -> None:
        task = self.fades.pop(zone.id, None)
        if task:
            task.cancel()
            await asyncio.wait([task])
            # A task cancelled before its first step never reached its `finally`.
            await self.audio.set_stream_volume(await self.audio.zone_streams(zone) or [], 100)

    async def _pause_ma(self, zone, hold: Hold) -> None:
        if self.store.settings.phone_ma_mode != 'pause':
            return  # muted by the silent output
        player = self.ma.match(zone)
        if player and player_state(player) == 'playing' and not is_grouped(player):
            hold.resume = await self._ma_action(zone, player, 'pause')

    async def _ma_action(self, zone, player, action: str) -> bool:
        try:
            await self.ma.action(player['player_id'], action)
            return True
        except MA_ERRORS as exc:
            self.store.event(
                'warning',
                'phone',
                'Music Assistant did not pause or resume for the phone',
                code='phone.ma_failed',
                zone_id=zone.id,
                error=str(exc) or type(exc).__name__,
            )
            return False

    async def cleanup(self) -> None:
        """At start and stop: no loopback may outlive BT Audio, the phone would keep playing on the speaker."""
        for zone in [self.store.zones[z] for z in list(self.fades) if z in self.store.zones]:
            await self._stop_fade(zone)
        for module in await self.audio.loopbacks():
            await self.audio.stop_loopback(module)

    # ---------------------------------------------------------------- volume

    def _zones_of(self, key: str) -> list:
        return [self.store.zones[z] for z, hold in self.holds.items() if hold.phone == key and z in self.store.zones]

    def _has_remote_volume(self, key: str) -> bool:
        d = self.store.devices.get(key)
        return bool(d and d.transport_volume_supported)

    async def _match_volume(self, zone, key: str, source: str) -> None:
        """Before the first sound: the phone gets the zone's volume, so nothing suddenly plays louder."""
        d = self.store.devices.get(key)
        if zone.volume is None:
            zone.volume = d.transport_volume if d and d.transport_volume is not None else DEFAULT_VOLUME
        if any(z.id != zone.id and self.holds[z.id].module for z in self._zones_of(key)):
            return  # the phone already follows another zone
        await self._send_level(key, zone.volume if self._has_remote_volume(key) else 100, source)

    async def _send_level(self, key: str, percent: int, source: str) -> None:
        self.levels[key] = percent
        self.sent[key] = (percent, self.clock())
        await self.audio.set_source_volume(source, percent)

    async def _apply_loopback_volume(self, zone) -> None:
        hold = self.holds.get(zone.id)
        if not hold:
            return
        level = self.levels.get(hold.phone, 100)
        # Hardware volume: the speaker attenuates. Software volume: its sink stays at 100 %, so the loopback does.
        wanted = 100 if zone.effective_volume_mode == VolumeMode.ABSOLUTE else zone.volume or 0
        await self.audio.set_loopback_volume(zone.id, min(self.MAX_BOOST, round(wanted * 100 / level)) if level else 0)

    def on_volume_message(self, adapter_id: str, message: dict) -> None:
        """An AVRCP message seen by esp_bridge.VolumeTrace."""
        key = self.key(adapter_id, message.get('device') or '')
        if key not in self.store.phones or message.get('direction') != 'from':
            return
        if message.get('what') == 'set':
            self.silent[key] = float('inf')
        elif message.get('what') == 'events' and message.get('kind') == 'notify':
            self.silent.setdefault(key, self.clock())

    def _check_volume(self, key: str, now: float) -> None:
        """An Android phone that starts to play while it still connects may never use our volume: its buttons and the
        zone's slider stay apart until its remote control connects again."""
        d = self.store.devices.get(key)
        if not d or not d.connected:
            self.silent.pop(key, None)
            self.renewed.discard(key)
            return
        session = self.sessions.get(key)
        if not session or key in self.renewed or key not in self.silent:
            return
        if now - max(self.silent[key], session.started) >= self.VOLUME_WAIT:
            self.renewed.add(key)
            self._spawn(self._renew_remote_control(key))

    async def _renew_remote_control(self, key: str) -> None:
        phone, error = self.store.phones[key], None
        self.silent.pop(key, None)
        try:
            await self.bluez.renew_remote_control(phone.adapter_id, phone.mac)
        except (DBusError, asyncio.TimeoutError, RuntimeError) as exc:
            error = str(exc) or type(exc).__name__
        if error:
            self._report_error(key, 'phone.volume_renew_failed', 'Could not renew the remote control', error=error)
            return
        self.store.event(
            'info',
            'phone',
            'The phone did not tell its volume, so its remote control was connected again',
            code='phone.volume_renewed',
            name=self.phone_name(key),
        )

    def on_remote_control(self, adapter_id: str, mac: str, connected: bool) -> None:
        # Gone: the volume may come back before the player does, so wait longer.
        self.settling[self.key(adapter_id, mac)] = self.clock() + (self.SETTLE if connected else 10)

    async def on_transport_volume(self, adapter_id: str, mac: str, percent: int) -> None:
        """The phone's volume buttons (or the echo of our own change) move the sliders of its zones."""
        key = self.key(adapter_id, mac)
        zones = self._zones_of(key)
        if key not in self.store.phones or not zones:
            return
        sent = self.sent.get(key)
        if sent and self.clock() - sent[1] < self.ECHO_WINDOW and abs(percent - sent[0]) <= self.ECHO_TOLERANCE:
            return
        if self.clock() < self.settling.get(key, 0):
            source = await self.audio.phone_source(mac)
            if source:  # the phone would suddenly play at the volume it had elsewhere
                await self._send_level(key, self.levels.get(key, zones[0].volume or DEFAULT_VOLUME), source)
            return
        step, self.levels[key] = percent - self.levels.get(key, percent), percent
        for zone in zones:
            target = percent if len(zones) == 1 else max(0, min(100, (zone.volume or 0) + step))
            zone.volume = target
            await self._apply_loopback_volume(zone)
            await self.volume.set_zone(zone, target)
        await self.notify()

    async def on_zone_volume(self, zone, percent: int) -> None:
        """The zone's slider or the speaker's buttons moved: the phone's slider follows (the first zone's, if several)."""
        hold = self.holds.get(zone.id)
        if not hold or not hold.module:
            return
        zones = self._zones_of(hold.phone)
        if zones[0].id == zone.id and self._has_remote_volume(hold.phone):
            source = await self.audio.phone_source(self.store.phones[hold.phone].mac)
            if source:
                await self._send_level(hold.phone, percent, source)
        for z in zones:
            await self._apply_loopback_volume(z)

    # ---------------------------------------------------------------- remote control

    def holder(self, zone_id: str) -> str | None:
        """Store key of the phone playing on the zone."""
        hold = self.holds.get(zone_id)
        return hold.phone if hold else None

    def now_playing(self, zone_id: str) -> dict | None:
        """Title and artist of what the phone plays on the zone; None when its app does not tell them."""
        phone = self.store.phones.get(self.holder(zone_id) or '')
        return self.bluez.tracks.get((phone.adapter_id, phone.mac)) if phone else None

    async def command(self, key: str, command: str) -> None:
        phone = self.store.phones[key]
        await self.bluez.player_command(phone.adapter_id, phone.mac, command)

    # ---------------------------------------------------------------- pairing window

    def pairing_choice(self) -> str | None:
        """The adapter from ⚙, otherwise a powered one that does not serve the speaker a phone would play on.

        A phone stays with the adapter it paired with, so this looks at the speakers and not at the traffic of the
        moment: a tie goes to the adapter with the fewest connected speakers, then with the fewest zones."""
        adapters = [a for a in self.store.adapters.values() if a.powered]
        wanted = self.store.settings.phone_adapter.upper()
        chosen = next((a.id for a in adapters if wanted and (a.address or '').upper() == wanted), None)
        if chosen or not adapters:
            return chosen
        zones = [z for z in self.store.zones.values() if z.enabled]
        targets = {z.adapter_id for z in self._pairing_targets(zones)}
        connected = [z.adapter_id for z in zones if self._speaker_connected(z)]
        used = [z.adapter_id for z in zones]
        return min(adapters, key=lambda a: (a.id in targets, connected.count(a.id), used.count(a.id), a.id)).id

    def _speaker_connected(self, zone) -> bool:
        d = self.store.get(zone.adapter_id, zone.device_mac)
        return bool(d and d.connected)

    def _pairing_targets(self, zones) -> list:
        """The zones a new phone would play on; a speaker that is off counts when it is the fixed one or all are off."""
        settings = self.store.settings
        fixed = settings.phone_target == 'zone' and any(z.id == settings.phone_zone_id for z in zones)
        candidates = zones if fixed else [z for z in zones if self._usable(z)] or zones
        playing = {z.id for z in candidates if self._ma_playing(z)}
        return choose_zones(Phone(mac='', adapter_id=''), settings, candidates, playing)

    async def start_pairing(self, adapter_id: str | None = None) -> str:
        """Makes the adapter visible; raises RuntimeError when that is not possible."""
        adapter_id = adapter_id or self.pairing_choice()
        if adapter_id not in self.store.adapters:
            raise RuntimeError('No adapter available')
        await self.stop_pairing()
        seconds = self.store.settings.phone_pairing_seconds
        self.pairing_known = {k for k, d in self.store.devices.items() if d.paired}
        self.pairing_adapter, self.pairing_until = adapter_id, time.time() + seconds
        try:
            await self.bluez.set_discoverable(adapter_id, seconds)
        except (DBusError, asyncio.TimeoutError, RuntimeError) as exc:
            self.pairing_adapter = None
            raise RuntimeError(str(exc) or type(exc).__name__) from exc
        self.store.event(
            'info',
            'phone',
            'The adapter is visible to phones',
            code='phone.pairing_started',
            adapter=adapter_id,
            seconds=seconds,
        )
        self._pairing_task = asyncio.create_task(self._pairing_loop())
        await self.notify()
        return adapter_id

    async def stop_pairing(self) -> None:
        task, self._pairing_task = self._pairing_task, None
        if task and task is not asyncio.current_task():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        adapter_id, self.pairing_adapter = self.pairing_adapter, None
        if not adapter_id:
            return
        try:
            await self.bluez.set_discoverable(adapter_id, 0)
        except (DBusError, asyncio.TimeoutError, RuntimeError) as exc:  # BlueZ hides it by itself after the time
            self.store.event(
                'warning',
                'phone',
                'Could not hide the adapter',
                code='phone.hide_failed',
                adapter=adapter_id,
                error=str(exc) or type(exc).__name__,
            )
        await self.notify()

    async def _pairing_loop(self) -> None:
        while time.time() < self.pairing_until:
            await asyncio.sleep(1)
            try:
                await self.bluez.refresh_devices()
                if await self._adopt():
                    break
            except (DBusError, asyncio.TimeoutError, RuntimeError):
                pass  # BlueZ is busy: the next second tries again
            await self.notify()
        await self.stop_pairing()

    async def _adopt(self) -> bool:
        """Registers the phone that paired in the window, or one paired earlier that connected in it."""
        for key, d in list(self.store.devices.items()):
            if d.adapter_id != self.pairing_adapter or key in self.store.phones or not plays_audio_to_us(d):
                continue
            if not d.paired or (key in self.pairing_known and not d.connected):
                continue
            await self.bluez.trust(d.adapter_id, d.mac, False)  # BlueZ then asks before it connects hands-free
            d.trusted = False
            name = d.alias or d.name
            self.store.phones[key] = Phone(mac=d.mac.upper(), adapter_id=d.adapter_id, name=name)
            self.store.save()
            self.last_paired = name
            self.store.event('info', 'phone', 'Phone paired', code='phone.paired', name=name)
            return True
        return False

    async def forget(self, adapter_id: str, mac: str) -> None:
        if self.store.phones.pop(self.key(adapter_id, mac), None):
            self.store.save()
            await self.reconcile()

    # ---------------------------------------------------------------- for the panel and Home Assistant

    def visible_as(self, adapter_id: str | None) -> str:
        """The name to look for on the phone."""
        a = self.store.adapters.get(adapter_id or '')
        return (a.alias or a.name) if a else ''

    def pairing_status(self) -> dict:
        adapter_id = self.pairing_adapter or self.pairing_choice()
        return {
            'running': bool(self.pairing_adapter),
            'adapter_id': adapter_id,
            'visible_as': self.visible_as(adapter_id),
            'remaining_seconds': max(0, round(self.pairing_until - time.time())) if self.pairing_adapter else 0,
            'last_paired': self.last_paired,
        }

    def public(self) -> list[dict]:
        out = []
        for key, phone in self.store.phones.items():
            d = self.store.devices.get(key)
            out.append(
                {
                    **phone.model_dump(),
                    'name': self.phone_name(key),
                    'connected': bool(d and d.connected),
                    'playing_on': [zone_id for zone_id, hold in self.holds.items() if hold.phone == key],
                }
            )
        return sorted(out, key=lambda p: p['name'].lower())
