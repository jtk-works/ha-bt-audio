"""Screenshots of the panel without hardware: a mock server with two demo zones, a phone and a headless Edge or Chrome.

preview.py [--lang pl] [--out .dev/preview] [view ...]     views: see VIEWS (default: all)

Each run starts from a new state on a free port, so it can run next to dev.ps1. `tests/test_panel_browser.py` uses the
same Panel class.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / 'bt_audio/rootfs/opt/bluetooth-audio-agent'
VIEWS = {  # name -> (hash, width, height)
    'cards': ('', 900, 1400),
    'zone': ('#zone={zone}', 700, 1700),
    'settings': ('#settings', 700, 900),
    'settings-phones': ('#settings=phones', 700, 900),
    'settings-adapters': ('#settings=adapters', 700, 900),
    'settings-adapter': ('#adapter=AA:BB:CC:00:32:00', 700, 1500),
    'settings-connection': ('#settings=connection', 700, 1000),
    'settings-advanced': ('#settings=advanced', 700, 1000),
    'add': ('#add', 700, 900),
    'phone': ('#phone', 700, 900),
    'events': ('#events', 700, 900),
    'esp': ('#esp', 700, 1700),
    'report': ('#report', 700, 1500),
}


def find_browser():
    paths = [
        Path(os.environ.get(var, 'C:/') or 'C:/') / sub
        for var in ('ProgramFiles(x86)', 'ProgramFiles')
        for sub in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe')
    ]
    names = ('google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge')
    return next((str(p) for p in paths if p.exists()), None) or next(filter(None, map(shutil.which, names)), None)


class Panel:
    """Mock server on its own state in `folder`; use as a context manager."""

    def __init__(self, folder, lang='en'):
        self.folder, self.lang = Path(folder), lang
        self.browser = find_browser()
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.url = f'http://127.0.0.1:{s.getsockname()[1]}'
        self.zones = []

    def __enter__(self):
        env = dict(
            os.environ,
            BT_AUDIO_MOCK='true',
            BT_AUDIO_STATE=str(self.folder / 'state.json'),
            BT_AUDIO_LOG=str(self.folder / 'events.jsonl'),
            BT_AUDIO_VERSION='dev',
            PYTHONPATH=str(AGENT),
            PYTHONDONTWRITEBYTECODE='1',
        )
        self.log = open(self.folder / 'server.log', 'w', encoding='utf-8')
        port = self.url.rsplit(':', 1)[1]
        self.server = subprocess.Popen(
            [sys.executable, '-m', 'uvicorn', 'bluetooth_audio_agent.main:app', '--host', '127.0.0.1', '--port', port],
            env=env,
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        try:
            self.wait_for(lambda: self.api('GET', '/health'))
            self.api('POST', '/phones/pairing?adapter_id=hci1')  # a mock phone pairs after 2 s
            self.add_demo_zones()
            self.api('POST', '/esp', {'host': '192.168.1.32'})
            self.api('POST', '/esp/AA:BB:CC:00:32:00/trial')
            self.wait_for(lambda: self.api('GET', '/status')['phones'])
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        self.server.terminate()
        self.server.wait(10)
        self.log.close()

    def wait_for(self, probe, seconds=20):
        end = time.monotonic() + seconds
        while True:
            try:
                if result := probe():
                    return result
            except OSError:
                pass
            if time.monotonic() > end or self.server.poll() is not None:
                raise RuntimeError(f'The mock server did not answer; see {self.folder / "server.log"}')
            time.sleep(0.2)

    def api(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {'Content-Type': 'application/json'}
        request = urllib.request.Request(self.url + '/api/v1' + path, data, headers, method=method)
        with urllib.request.urlopen(request, timeout=15) as response:
            return json.load(response)

    def add_demo_zones(self):
        """The paired mock speaker on hci0 and the one a mock scan finds on hci1."""
        paired = self.api('GET', '/devices/audio?adapter_id=hci0')['paired'][0]
        self.api('POST', '/discovery/sessions?adapter_id=hci1&seconds=5')
        new = self.wait_for(lambda: self.api('GET', '/devices/audio?adapter_id=hci1')['new'])[0]
        self.api('POST', f'/devices/{new["mac"]}/pair?adapter_id=hci1')
        for adapter, mac, name in (('hci0', paired['mac'], 'Kitchen'), ('hci1', new['mac'], 'Terrace')):
            zone = {'adapter_id': adapter, 'device_mac': mac, 'name': name}
            self.zones.append(self.api('POST', '/zones', zone))

    def browse(self, view, *args):
        target, width, height = VIEWS[view]
        with tempfile.TemporaryDirectory(prefix='bt-audio-browser-', ignore_cleanup_errors=True) as profile:
            command = [
                self.browser,
                '--headless=new',
                '--disable-gpu',
                '--hide-scrollbars',
                '--no-first-run',
                '--enable-logging=stderr',  # console messages, so a script error can be reported
                f'--lang={self.lang}',
                f'--accept-lang={self.lang}',
                f'--user-data-dir={profile}',
                f'--window-size={width},{height}',
                '--virtual-time-budget=4000',
                *(['--no-sandbox'] if os.name != 'nt' else []),  # CI containers; only our own local page is opened
                *args,
                f'{self.url}/{target.format(zone=self.zones[0]["id"])}',
            ]
            return subprocess.run(command, timeout=60, capture_output=True, encoding='utf-8', errors='replace')

    def dom(self, view):
        """(HTML after the scripts ran, script errors from the console)."""
        result = self.browse(view, '--dump-dom')
        return result.stdout, [x for x in result.stderr.splitlines() if 'CONSOLE' in x and 'Uncaught' in x]

    def shot(self, view, path):
        path.unlink(missing_ok=True)
        self.browse(view, f'--screenshot={path}')
        if not path.exists():
            raise RuntimeError(f'{self.browser} did not write {path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('views', nargs='*', metavar='view', help=' '.join(VIEWS))
    parser.add_argument('--lang', default='en')
    parser.add_argument('--out', type=Path, default=ROOT / '.dev/preview')
    args = parser.parse_args()
    if unknown := set(args.views) - set(VIEWS):
        parser.error(f'unknown view: {", ".join(unknown)}')
    if not find_browser():
        parser.error('Edge or Chrome not found')
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='bt-audio-preview-', ignore_cleanup_errors=True) as folder:
        with Panel(folder, args.lang) as panel:
            for view in args.views or VIEWS:
                panel.shot(view, out / f'{view}.png')
                print(out / f'{view}.png')


if __name__ == '__main__':
    main()
