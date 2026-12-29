"""The result of a board test for the people who make the firmware: a trial with 10 minutes of music, and a text about it.

The user reads the text, saves it and attaches it to an issue; nothing is sent from here. It is public then, so it is
made only of the fields listed below. Addresses, names, networks and titles have no place in it.

Which boards they are is not asked: the chips tell what they are, and the model was saved in the board when it was written.
"""

from __future__ import annotations

import platform
import re
from collections import Counter
from urllib.parse import urlencode

from . import __version__
from .stream_watch import COUNTERS

ISSUES = 'https://github.com/jtk-works/ha-bt-audio-esp32-bluetooth-adapter/issues/new'
SECONDS = 600  # of music
FEW = 2  # breaks in a trial that still counts as good
NOT_KNOWN = 'model not saved in the board'
BOARD_ID = re.compile(r'[a-z0-9]+(-[a-z0-9]+)*')
PACKAGES = {0: 'D0WDQ6', 1: 'D0WD', 2: 'D2WD', 4: 'U4WDH', 5: 'PICO', 6: 'PICO-V3-02', 7: 'D0WDR2-V3'}  # of an ESP32

# Lines of the board's log: what our own firmware writes. The libraries also write names of networks.
LOG_LINE = re.compile(r'[IWE] \(\d+\) (auth|bridge|bt|coex|log|main|net|radio|setup|store|update): (.*)')
CRASH_LINE = re.compile(r'(Program |Last crash: |Backtrace:).*')
LOG_LINES = 80
HIDDEN = (
    (re.compile(r'(?i)\b[0-9a-f]{2}([:_-][0-9a-f]{2}){5}\b'), '<address>'),
    (re.compile(r'\b\d{1,3}(\.\d{1,3}){3}\b'), '<ip>'),
    (re.compile(r'(?i)\bbt-audio-[0-9a-f]+\b'), '<name>'),
    (re.compile(r'(?i)\b[0-9a-f]{16,}\b'), '<hex>'),
)
RAW_BYTES = re.compile(r'(?i)([0-9a-f]{2}\s*)+')


class Trial:
    """Collects what esp_adapters.py learns every 15 s until enough music has played."""

    def __init__(self):
        self.seconds = {'from': 0.0, 'to': 0.0}
        self.causes = Counter()
        self.missing = self.longest = self.disconnects = self.no_answer = self.answers = 0
        self.counters = Counter()
        self.signal: list[int] = []
        self.together = False

    @property
    def music(self) -> float:
        return max(self.seconds.values())

    @property
    def done(self) -> bool:
        return self.music >= SECONDS

    @property
    def breaks(self) -> int:
        return self.causes.total()

    @property
    def good(self) -> bool:
        return self.done and self.breaks <= FEW and not self.disconnects

    def add(self, found: dict, causes: list[str], grown: dict, info: dict | None) -> None:
        if self.done:
            return
        for name, d in found.items():
            self.seconds[name] += d['seconds']
            self.missing += sum(b['kind'] != 'stalled' for b in d['breaks'])
            self.longest = max([self.longest, *(b['ms'] for b in d['breaks'])])
        self.together = self.together or sum(d['streams'] for d in found.values()) > 1
        self.causes.update(causes)
        self.counters.update(grown)
        if info:
            self.answers += 1
            if info.get('rssi'):
                self.signal.append(int(info['rssi']))
        else:
            self.no_answer += 1

    def disconnected(self) -> None:
        self.disconnects += not self.done

    def public(self) -> dict:
        return {
            'seconds': round(min(self.music, SECONDS)),
            'total': SECONDS,
            'breaks': self.breaks,
            'disconnects': self.disconnects,
            'done': self.done,
            'good': self.good,
        }


def number(about: dict, name: str) -> int:
    found = about.get(name)
    return found if type(found) is int and 0 <= found < 65536 else 0


def boards(info: dict, known: dict) -> list[dict]:
    """What the boards tell about themselves: `role`, `name` and `chip`, None = not known. `known`: the catalog."""
    build = info.get('build') or ''
    roles = [('single' if build.endswith('single') else 'wifi', 'about', str(info.get('chip')), '')]
    if roles[0][0] == 'wifi':
        roles.append(('radio', 'about_radio', 'esp32', info.get('chosen_radio')))
    out = []
    for role, field, chip, chosen in roles:
        about = info.get(field) if isinstance(info.get(field), dict) else {}
        board = str(about.get('board') or chosen or '')
        name = known.get(board, {}).get('name') or (board if BOARD_ID.fullmatch(board) else None)
        text = None
        if about:
            text = 'ESP32-S3' if chip == 'esp32s3' else f'ESP32-{PACKAGES.get(number(about, "package"), "?")}'
            text += ' rev {}.{}'.format(*divmod(number(about, 'revision'), 100))
            text += f', flash {number(about, "flash_mb")} MB'
            if psram := number(about, 'psram_mb'):
                text += f', PSRAM {psram} MB'
        out.append({'role': role, 'name': name, 'chip': text})
    return out


def clean_log(log: str, names=()) -> list[str]:
    """The last lines of the board's log that our firmware wrote, without anything that belongs to the user."""
    out = []
    for line in log.splitlines():
        match = LOG_LINE.fullmatch(line.strip())
        if not (match and not RAW_BYTES.fullmatch(match[2])) and not CRASH_LINE.fullmatch(line.strip()):
            continue
        text = line.strip()
        for name in sorted((n for n in names if n and len(n) > 2), key=len, reverse=True):
            text = re.sub(re.escape(name), '<name>', text, flags=re.IGNORECASE)
        for pattern, hidden in HIDDEN:
            text = pattern.sub(hidden, text)
        out.append(text[:200])
    return out[-LOG_LINES:]


def value(info: dict, name: str):
    """A field of the board's answer. It comes from the network, so only numbers and simple words pass."""
    found = info.get(name)
    if isinstance(found, bool):
        return 'yes' if found else 'no'
    if isinstance(found, int):
        return found
    return found if isinstance(found, str) and re.fullmatch(r'[\w.-]{1,30}', found, re.ASCII) else '?'


TITLES = {'single': 'Board', 'wifi': 'Wi-Fi board', 'radio': 'Bluetooth board'}


def report(trial: Trial | None, board: dict, log: str, names=()) -> str:
    """`board`: EspAdapters.diagnostics() of it."""
    info = board.get('info') or {}
    lines = ['BT Audio: board test', '']
    for b in board['boards']:
        lines.append(f'{TITLES[b["role"]]}: {b["name"] or NOT_KNOWN}')
        lines.append(f'  chip: {b["chip"] or "not known"}')
    lines += [
        f'Firmware: {value(info, "version")} ({value(info, "build")})',
        f'BT Audio: {__version__}, {platform.machine()}',
        f'Settings: buffer {int(board["buffer_ms"])} ms, quality {board["quality"]}',
        f'State: {board["state"]}',
        '',
    ]
    if trial:
        minutes = {'from': 'from a phone', 'to': 'to a speaker'}
        played = [f'{s / 60:.1f} min {minutes[name]}' for name, s in trial.seconds.items() if s]
        causes = ', '.join(f'{cause} {count}' for cause, count in trial.causes.most_common())
        lines += [
            f'Result: {"good" if trial.good else "not good" if trial.done else "not finished"}',
            f'Music: {", ".join(played) or "none"}{", two streams at once" if trial.together else ""}',
            f'Breaks: {trial.breaks}{f" ({causes})" if causes else ""}, longest {trial.longest} ms',
            f'Lost sound: {trial.missing} times',
            f'Disconnected: {trial.disconnects}',
            f'Did not answer: {trial.no_answer} of {trial.answers + trial.no_answer}',
        ]
        if trial.signal:
            average = round(sum(trial.signal) / len(trial.signal))
            lines.append(f'Wi-Fi signal: {min(trial.signal)} to {max(trial.signal)} dBm, average {average}')
        lines.append('During the trial: ' + ', '.join(f'{name} {trial.counters[name]}' for name in COUNTERS))
    else:
        lines.append('Result: no trial')
    since = ('uptime', 'restart_reason', 'sessions', 'wifi_losses', 'wire_errors', 'wait_wire', 'radio')
    since += ('backlog_max', 'backlog_size', 'heap', 'heap_min', 'heap_failed')
    since += ('tx_power', 'bt_power', 'channel', *COUNTERS)
    lines += ['Since the start: ' + ', '.join(f'{name} {value(info, name)}' for name in since if name in info), '']
    kept = clean_log(log, names)
    return '\n'.join([*lines, 'Log of the board:', *(kept or ['(none)'])]) + '\n'


def form(boards: list[dict], version) -> str:
    """The issue form with the models and versions filled in. What the boards do not know is left to the user."""
    names = [b['name'] or (b['chip'] or '?').split(' ')[0] for b in boards]
    fields = {'template': 'board_test.yml', 'title': 'Board test: ' + ' + '.join(names)}
    for field, b in zip(('board', 'other'), boards, strict=False):
        if b['name']:
            fields[field] = b['name']
    fields['versions'] = f'Firmware {version}, BT Audio {__version__}'
    return f'{ISSUES}?{urlencode(fields)}'
