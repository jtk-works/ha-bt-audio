from __future__ import annotations
import json
from pathlib import Path
from .models import Adapter, Device, DiscoveryStatus, EspAdapter, EspExpected, EventItem, Phone, Settings, Zone
from .numbering import assign_numbers


class StateStore:
    def __init__(self, path='/data/state.json', log='/data/events.jsonl'):
        self.path = Path(path)
        self.log = Path(log)
        self.settings = Settings()
        self.adapters = {}
        self.devices = {}
        self.discovered = {}
        self.zones = {}
        self.phones = {}  # key(adapter, MAC) -> Phone
        self.esp_adapters = {}  # Bluetooth address -> EspAdapter
        self.esp_expected = {}  # name -> EspExpected
        self.esp_old_keys = []  # of boards that were removed while they were off, or took another key: they still have it
        self.mqtt_numbers = []  # zone numbers with entities published to Home Assistant (ha_mqtt.py)
        self.adapter_addresses = {}  # hci0, hci1… -> the address of the adapter that had this number last
        self.adapter_aliases = {}  # adapter address -> the name we gave it (adapters.name_adapters)
        self.mqtt_hub = False  # the phone pairing switch is published to Home Assistant
        self.discovery = DiscoveryStatus()
        self.events = []
        self.remove_armed = {}
        self.load()

    def load(self):
        if not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text('utf-8'))
            if int((d.get('settings') or {}).get('schema_version', 5)) != 5:
                raise ValueError('Unsupported state format; a clean install is required')
            self.settings = Settings(**d.get('settings', {}))
            self.adapters = {x['id']: Adapter(**x) for x in d.get('adapters', [])}
            self.devices = {
                (x.get('adapter_id') or '') + '|' + x['mac'].upper(): Device(**x) for x in d.get('devices', [])
            }
            for x in d.get('zones', []):
                z = Zone(**x)
                z.phone = None
                self.zones[z.id] = z
            assign_numbers(self.zones.values())  # zones from versions before 4.6.1 have none
            self.mqtt_numbers = [int(n) for n in d.get('mqtt_numbers', [])]
            self.mqtt_hub = bool(d.get('mqtt_hub'))
            self.adapter_aliases = dict(d.get('adapter_aliases') or {})
            self.adapter_addresses = d.get('adapter_addresses') or {
                a.id: a.address.upper() for a in self.adapters.values() if a.address
            }
            self.esp_adapters = {x['address']: EspAdapter(**x) for x in d.get('esp_adapters', [])}
            self.esp_expected = {x['name']: EspExpected(**x) for x in d.get('esp_expected', [])}
            self.esp_old_keys = list(d.get('esp_old_keys') or [])
            for x in d.get('phones', []):
                p = Phone(**x)
                self.phones[self.key(p.adapter_id, p.mac)] = p
        except Exception as exc:
            self.events.append(
                EventItem(
                    level='error',
                    type='state',
                    code='state.load_failed',
                    message='Cannot load the saved state',
                    data={'error': str(exc)},
                )
            )

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        d = {
            'settings': self.settings.model_dump(),
            'adapters': [x.model_dump() for x in self.adapters.values()],
            'devices': [x.model_dump() for x in self.devices.values()],
            'zones': [x.model_dump() for x in self.zones.values()],
            'mqtt_numbers': self.mqtt_numbers,
            'mqtt_hub': self.mqtt_hub,
            'adapter_aliases': self.adapter_aliases,
            'adapter_addresses': self.adapter_addresses,
            'phones': [x.model_dump() for x in self.phones.values()],
            'esp_adapters': [x.model_dump() for x in self.esp_adapters.values()],
            'esp_expected': [x.model_dump() for x in self.esp_expected.values()],
            'esp_old_keys': self.esp_old_keys,
        }
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2, default=str), 'utf-8')
        tmp.replace(self.path)

    def key(self, adapter_id, mac):
        return f'{adapter_id or ""}|{mac.upper()}'

    def upsert(self, dev, persistent=False):
        key = self.key(dev.adapter_id, dev.mac)
        old = self.devices.get(key) or self.discovered.get(key)
        if old:
            d = old.model_dump()
            d.update({k: v for k, v in dev.model_dump().items() if v is not None})
            dev = Device(**d)
        if dev.paired or dev.trusted:
            self.devices[key] = dev
        else:
            self.discovered[key] = dev
        if persistent:
            self.save()
        return dev

    def get(self, adapter_id, mac):
        return self.devices.get(self.key(adapter_id, mac)) or self.discovered.get(self.key(adapter_id, mac))

    def forget(self, adapter_id, mac):
        self.devices.pop(self.key(adapter_id, mac), None)
        self.discovered.pop(self.key(adapter_id, mac), None)
        self.save()

    def event(self, level, type_, message, zone_id=None, code=None, **data):
        # message: English text for logs; code: translation key for the panel (events.<code>), params from data.
        e = EventItem(level=level, type=type_, message=message, code=code, zone_id=zone_id, data=data)
        self.events = (self.events + [e])[-500:]
        self.log.parent.mkdir(parents=True, exist_ok=True)
        if self.log.exists() and self.log.stat().st_size > 5_000_000:
            self.log.replace(self.log.with_suffix('.jsonl.1'))  # simple rotation, ~10 MB max
        with self.log.open('a', encoding='utf-8') as f:
            f.write(json.dumps(e.model_dump(), ensure_ascii=False, default=str) + '\n')
        return e

    def add_event(self, level, type_, message, **data):
        return self.event(level, type_, message, **data)
