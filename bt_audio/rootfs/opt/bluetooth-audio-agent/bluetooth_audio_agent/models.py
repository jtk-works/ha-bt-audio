from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional
from uuid import uuid4
from pydantic import BaseModel, Field, field_validator


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ZoneState(str, Enum):
    UNAVAILABLE = 'UNAVAILABLE'
    PAIRING = 'PAIRING'
    CONNECTING = 'CONNECTING'
    CONNECTED_BT = 'CONNECTED_BT'
    WAITING_FOR_A2DP_SINK = 'WAITING_FOR_A2DP_SINK'
    ROUTING_AUDIO = 'ROUTING_AUDIO'
    READY = 'READY'
    BACKOFF = 'BACKOFF'
    ERROR = 'ERROR'
    DISABLED = 'DISABLED'


class AudioBackend(str, Enum):
    AUTO = 'auto'
    PULSE = 'pulse'
    ALSA = 'alsa'
    NULL = 'null'


class LossMode(str, Enum):
    CONTINUE = 'continue'
    PAUSE_RESUME = 'pause_resume'


class SnapclientPolicy(str, Enum):
    ALWAYS = 'always'
    WHEN_ENABLED = 'when_enabled'
    WHEN_SPEAKER_AVAILABLE = 'when_speaker_available'
    DISABLED = 'disabled'


class AudioClassification(str, Enum):
    CONFIRMED = 'confirmed'
    PROBABLE = 'probable'
    UNKNOWN = 'unknown'
    NOT_AUDIO = 'not_audio'


class VolumeMode(str, Enum):
    AUTO = 'auto'  # chosen from the sink: HW_VOLUME_CTRL -> absolute, otherwise software
    ABSOLUTE = 'absolute'  # one knob: speaker hardware volume (AVRCP Absolute Volume), snapclient without a mixer
    SOFTWARE = 'software'  # sink at 100%, software volume in snapclient; speaker buttons independent


class IdleMode(str, Enum):
    KEEP_AWAKE = 'keep_awake'  # inaudible stream keeps the sink and the speaker on (keep_awake.py)
    SLEEP_AFTER = 'sleep_after'  # like KEEP_AWAKE for `idle_minutes` after the music, then like SLEEP
    SLEEP = 'sleep'  # the sink suspends when idle and the speaker's own timer switches it off


class Adapter(BaseModel):
    id: str
    path: str
    address: Optional[str] = None
    name: str = 'Bluetooth adapter'
    alias: Optional[str] = None
    hardware: Optional[str] = None  # USB product name (adapter_info.py)
    builtin: bool = False  # not on USB
    powered: bool = False
    discovering: bool = False
    pairable: bool = False
    discoverable: bool = False
    zone_id: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class Device(BaseModel):
    mac: str
    name: str = 'Unknown'
    alias: Optional[str] = None
    adapter_id: Optional[str] = None
    paired: bool = False
    trusted: bool = False
    connected: bool = False
    available: bool = False
    currently_discovered: bool = False
    battery: Optional[int] = None
    rssi: Optional[int] = None
    signal_percent: Optional[int] = None
    signal_quality: Optional[str] = None
    signal_updated_at: Optional[str] = None
    # Signal of the live connection (HCI Read RSSI, link_quality.py); None when not connected or not readable.
    link_rssi: Optional[int] = None
    link_percent: Optional[int] = None
    link_quality: Optional[str] = None
    link_updated_at: Optional[str] = None
    link_central: Optional[bool] = None  # our adapter sets the pace of the connection
    audio_classification: AudioClassification = AudioClassification.UNKNOWN
    audio_profiles: list[str] = Field(default_factory=list)
    audio_reasons: list[str] = Field(default_factory=list)
    last_seen: Optional[str] = None
    last_connected: Optional[str] = None
    raw: dict[str, Any] = Field(default_factory=dict)
    # A2DP transport (exists only while connected). None = not known yet.
    transport_volume_supported: Optional[bool] = None
    transport_volume: Optional[int] = None
    transport_state: Optional[str] = None
    codec: Optional[int] = None
    player_status: Optional[str] = None  # a phone's AVRCP player (MediaPlayer1.Status); '' = it has none
    # Whether the PulseAudio sink has HW_VOLUME_CTRL (AVRCP Absolute Volume active). Kept between connections.
    hw_volume: Optional[bool] = None


class Phone(BaseModel):
    """A phone paired with "Add phone" (or the Home Assistant switch); only these play on the zones (phones.py)."""

    mac: str
    adapter_id: str
    name: str = ''
    zone_id: Optional[str] = None  # its own zone; None or a switched-off speaker = Settings.phone_target decides


class EspAdapter(BaseModel):
    """An ESP32 that serves as a Bluetooth adapter over Wi-Fi (esp_adapters.py)."""

    address: str  # its Bluetooth address
    name: str = ''  # what the board calls itself; known also while its Bluetooth address is not
    label: str = ''  # "Luna" (naming.board_name); a name given in ⚙ comes first
    host: str  # last known address in the network
    key: str  # hex; the board accepts only who has it. Never leaves through the API.
    buffer_ms: int = 200  # music for a speaker waits this long in the board, so a shorter Wi-Fi pause is not heard
    quality: Literal['high', 'medium', 'low'] = 'medium'  # bitrate; Wi-Fi and Bluetooth share one radio

    @property
    def title(self) -> str:
        """What the panel and the phones show: it also tells which of the adapters is the ESP32."""
        return f'{self.label} ESP32 Wi-Fi'.strip()


class EspExpected(BaseModel):
    """An ESP32 set up over USB that has not shown its Bluetooth address yet: its wires are not connected."""

    name: str
    host: str = ''
    key: str  # like EspAdapter.key
    since: float  # time.time()


class Zone(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str = ''  # empty = unnamed zone; the MA player is then "BT Audio", "BT Audio 2"… (naming.py)
    ma_name: Optional[str] = None  # player name in Music Assistant; None/empty = automatic
    number: Optional[int] = None  # 1, 2…: Home Assistant entities belong to it (numbering.py); set for every zone
    created_at: str = Field(default_factory=now_iso)  # order of the automatic names "BT Audio N"
    enabled: bool = True
    adapter_id: str
    device_mac: str
    snapserver_host: Optional[str] = None  # None = Snapserver from the BT Audio settings
    snapserver_port: Optional[int] = None
    snapclient_id: str = ''
    music_assistant_player_id: Optional[str] = None
    audio_backend: AudioBackend = AudioBackend.AUTO
    audio_device: Optional[str] = None
    snapclient_policy: SnapclientPolicy = SnapclientPolicy.ALWAYS
    loss_mode: LossMode = LossMode.CONTINUE
    pause_group: bool = False
    state: ZoneState = ZoneState.UNAVAILABLE
    state_reason: Optional[str] = None
    sink_name: Optional[str] = None
    snapclient_pid: Optional[int] = None
    snapclient_exit_code: Optional[int] = None
    snapclient_last_error: Optional[str] = None
    routing_ok: bool = False
    streaming: bool = False
    playback_state: str = 'idle'
    volume: Optional[int] = None
    battery_seen: bool = False  # a speaker of this zone reported its battery: the zone has a battery entity
    music_assistant_available: bool = False
    retry_count: int = 0
    # Released ("give the speaker away"): not connected until taken back, or until released_until (epoch seconds).
    manual_disconnect: bool = False
    released_until: Optional[float] = None
    updated_at: str = Field(default_factory=now_iso)
    volume_mode: VolumeMode = VolumeMode.AUTO
    idle_mode: IdleMode = IdleMode.KEEP_AWAKE
    idle_minutes: int = 20  # for SLEEP_AFTER
    # Snapcast client latency (ms): the client plays this much earlier. None = leave the value in Snapserver alone.
    latency_ms: Optional[int] = None
    effective_volume_mode: Optional[VolumeMode] = None
    snapclient_mixer: Optional[str] = None
    # Snapshot for resuming after a Music Assistant restart (persisted in state.json).
    ma_was_playing: bool = False
    ma_snapshot_at: Optional[str] = None
    last_played_at: Optional[str] = None  # when music last started here: a phone takes over the latest zone
    phone: Optional[str] = None  # name of the phone playing on the zone right now


class Settings(BaseModel):
    schema_version: int = 5
    snapserver_host: str = '127.0.0.1'
    snapserver_port: int = 1704
    pulse_server: str = 'auto'
    autoconnect: bool = True
    audio_backend: AudioBackend = AudioBackend.AUTO
    snapserver_control_port: int = 1705
    reconnect_interval: int = 5
    resume_after_ma_restart: bool = True
    music_assistant_url: str = 'http://127.0.0.1:8095'
    music_assistant_token: str = ''  # never leaves through the API (public())
    scan_seconds: int = 30
    player_name_suffix: str = 'BT'  # "Kitchen BT"; empty = zone name only
    allow_lan_api: bool = False  # API/panel from the LAN without a login (access.py); default: HA Ingress only
    signal_unit: Literal['percent', 'db', 'label'] = 'percent'  # how the panel shows signal strength
    # Adapter address -> name given in ⚙. By address, because hci0/hci1 may change places after a restart.
    adapter_names: dict[str, str] = Field(default_factory=dict)
    ha_entities: bool = True  # zones as Home Assistant entities over MQTT (ha_mqtt.py)
    esp_beta: bool = False  # trial versions of the ESP32 firmware (esp_catalog.py)
    single_device_per_adapter: bool = True  # a second audio device on an adapter is refused / disconnected
    phone_target: Literal['last', 'all', 'zone'] = 'last'  # zones a phone without its own zone plays on (phones.py)
    phone_zone_id: str = ''  # for phone_target 'zone'
    phone_adapter: str = ''  # address of the adapter phones pair with; empty = automatic
    phone_pairing_seconds: int = 60  # how long that adapter stays visible
    phone_ma_mode: Literal['mute', 'pause'] = 'mute'  # Music Assistant while a phone plays on its speaker
    phone_return_seconds: int = 2  # the speaker goes back this long after the phone stops
    phone_fade_seconds: int = 1  # Music Assistant comes back quietly and gets louder; 0 = at once
    phone_idle_minutes: int = 5  # a phone that plays nothing here is disconnected (phones.py); 0 = never
    phone_buffer_ms: int = 500  # sound kept ready between the phone and the speaker, against dropouts

    def public(self) -> dict:
        """Settings for the UI/diagnostics: no MA token, only whether one is set."""
        data = self.model_dump(exclude={'music_assistant_token'})
        data['music_assistant_token_set'] = bool(self.music_assistant_token)
        return data


class SettingsUpdate(BaseModel):
    """PUT /api/v1/settings: omitted fields (None) stay unchanged. Token: None = unchanged, '' = remove."""

    snapserver_host: Optional[str] = None
    snapserver_port: Optional[int] = Field(None, ge=1, le=65535)
    snapserver_control_port: Optional[int] = Field(None, ge=1, le=65535)
    reconnect_interval: Optional[int] = Field(None, ge=2, le=120)
    resume_after_ma_restart: Optional[bool] = None
    music_assistant_url: Optional[str] = None
    music_assistant_token: Optional[str] = None
    scan_seconds: Optional[int] = Field(None, ge=5, le=120)
    player_name_suffix: Optional[str] = Field(None, max_length=30)
    allow_lan_api: Optional[bool] = None
    signal_unit: Optional[Literal['percent', 'db', 'label']] = None
    single_device_per_adapter: Optional[bool] = None
    esp_beta: Optional[bool] = None
    ha_entities: Optional[bool] = None
    phone_target: Optional[Literal['last', 'all', 'zone']] = None
    phone_zone_id: Optional[str] = None
    phone_adapter: Optional[str] = None
    phone_pairing_seconds: Optional[int] = Field(None, ge=30, le=300)
    phone_ma_mode: Optional[Literal['mute', 'pause']] = None
    phone_return_seconds: Optional[int] = Field(None, ge=0, le=60)
    phone_fade_seconds: Optional[int] = Field(None, ge=0, le=30)
    phone_idle_minutes: Optional[int] = Field(None, ge=0, le=240)
    phone_buffer_ms: Optional[int] = Field(None, ge=100, le=2000)
    adapter_names: Optional[dict[str, str]] = None  # replaces all names; an empty name = automatic

    @field_validator('adapter_names')
    @classmethod
    def clean_adapter_names(cls, v):
        return None if v is None else {a.upper(): n.strip()[:40] for a, n in v.items() if n.strip()}


class DiscoveryStatus(BaseModel):
    running: bool = False
    session_id: Optional[str] = None
    adapter_id: Optional[str] = None
    transport: str = 'bredr'
    started_at: Optional[str] = None
    deadline_epoch: Optional[float] = None
    remaining_seconds: int = 0
    paired_audio_count: int = 0
    new_audio_count: int = 0
    error: Optional[str] = None


class EventItem(BaseModel):
    ts: str = Field(default_factory=now_iso)
    level: str = 'info'
    type: str = 'event'
    message: str  # English; the panel shows the translation of `code` when it has one
    code: Optional[str] = None  # i18n key in static/i18n/*.json: events.<code>
    zone_id: Optional[str] = None
    data: dict[str, Any] = Field(default_factory=dict)


class ZoneCreate(BaseModel):
    name: str = ''
    number: Optional[int] = Field(None, ge=1, le=99)  # None = the lowest free one (new zone) / unchanged (edit)
    ma_name: Optional[str] = None
    enabled: bool = True
    adapter_id: str
    device_mac: str
    snapserver_host: Optional[str] = None  # None = Snapserver from the BT Audio settings
    snapserver_port: Optional[int] = None
    music_assistant_player_id: Optional[str] = None
    audio_backend: AudioBackend = AudioBackend.AUTO
    audio_device: Optional[str] = None
    snapclient_policy: SnapclientPolicy = SnapclientPolicy.ALWAYS
    loss_mode: LossMode = LossMode.CONTINUE
    pause_group: bool = False
    volume_mode: VolumeMode = VolumeMode.AUTO
    idle_mode: IdleMode = IdleMode.KEEP_AWAKE
    idle_minutes: int = Field(20, ge=1, le=480)
    latency_ms: Optional[int] = Field(None, ge=0, le=1000)

    @field_validator('name')
    @classmethod
    def strip_name(cls, v):
        return v.strip()

    @field_validator('ma_name')
    @classmethod
    def blank_ma_name_is_auto(cls, v):
        return (v or '').strip() or None

    @field_validator('device_mac')
    @classmethod
    def upper_mac(cls, v):
        return v.upper()


class ZoneConfig(ZoneCreate):
    """A zone in an exported settings file: its settings plus the identity that keeps the same MA player."""

    id: str
    snapclient_id: str = Field(min_length=1)
    created_at: Optional[str] = None


class ConfigFile(BaseModel):
    """Settings export/import (⚙ Settings → Backup). The MA token and LAN API access are never applied from it."""

    format: Literal['bt-audio-config']
    format_version: Literal[1]
    version: str = ''
    exported_at: str = ''
    settings: SettingsUpdate = Field(default_factory=SettingsUpdate)
    zones: list[ZoneConfig] = Field(default_factory=list)
