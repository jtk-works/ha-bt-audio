"""The panel in a real browser (headless Edge or Chrome) against the mock server: app.js loads and draws the views.

There is no JavaScript toolchain in the project, so this is the only test that runs app.js.
"""

import html as html_module
import json
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import preview  # noqa: E402

KEYS = json.loads((preview.AGENT / 'static/i18n/en.json').read_text('utf-8'))
WINDOWS = {
    'zone': 'zoneModal',
    **{view: 'settingsModal' for view in preview.VIEWS if view.startswith('settings')},
    'add': 'addModal',
    'phone': 'phoneModal',
    'events': 'eventsModal',
    'esp': 'espModal',
    'report': 'reportModal',
}


FIELD_RE = re.compile(r'<(?:input|select)\b[^>]*\bid="(s[A-Z]\w*)"')


def settings_sections(html):
    """Name -> (attributes, content) of every category of the settings window."""
    return {
        m[2]: (m[1], m[3])
        for m in re.finditer(r'<section ([^>]*data-section="(\w+)"[^>]*)>(.*?)</section>', html, re.S)
    }


def problems(view, html, errors, zone_ids):
    found = list(errors)
    if '<div id="toast" class="toast"></div>' not in html:
        found.append('the panel shows a message')
    cards = re.findall(r'class="card [^>]*data-zone="([^"]+)"', html)
    if sorted(cards) != sorted(zone_ids):
        found.append(f'{len(cards)} zone cards instead of {len(zone_ids)}')
    opened = re.findall(r'class="overlay show" id="(\w+)"', html)
    if opened != ([WINDOWS[view]] if view in WINDOWS else []):
        found.append(f'open windows: {opened}')
    text = re.sub(r'<(script|style)\b.*?</\1>|<[^>]+>', ' ', html, flags=re.S)
    found += re.findall(r'\bundefined\b|\bNaN\b|\[object \w+', text)
    found += [f'key instead of text: {k}' for k in re.findall(r'\b[a-z_]+(?:\.[a-z_]+)+\b', text) if k in KEYS]
    return found


@pytest.mark.skipif(not preview.find_browser(), reason='no Edge or Chrome')
def test_every_view_is_drawn_without_errors(tmp_path):
    with preview.Panel(tmp_path) as panel, ThreadPoolExecutor(3) as pool:
        pages = dict(zip(preview.VIEWS, pool.map(panel.dom, preview.VIEWS), strict=True))
        zone_ids = [z['id'] for z in panel.zones]
    found = {view: problems(view, *page, zone_ids) for view, page in pages.items()}
    assert not {view: p for view, p in found.items() if p}
    visible = {
        view: [name for name, (attributes, _) in settings_sections(html).items() if 'hidden' not in attributes]
        for view, (html, _) in pages.items()
    }
    categories = ['general', 'phones', 'adapters', 'ha', 'connection', 'advanced', 'help']
    assert visible['settings'] == categories
    assert visible['settings-connection'] == ['connection']
    warning = KEYS['banner.breaks_wifi'].replace('{adapter}', 'Luna ESP32 Wi-Fi')
    assert warning in html_module.unescape(pages['cards'][0])
    window = html_module.unescape(pages['report'][0])
    assert '3:15 / 10:00' in window and 'Music: 3.2 min from a phone' in window
    assert re.search(r'id="rForm"[^>]* href="https://github.com/jtk-works/[^"]*board=ESP32-S3\+DevKit', window)
    assert '<b>ESP32-S3 DevKit, 42 pins</b>' in window and KEYS['esp_report.unknown'] in window


@pytest.mark.skipif(not preview.find_browser(), reason='no Edge or Chrome')
def test_a_language_change_keeps_the_connection_state(tmp_path, monkeypatch):
    agent = tmp_path / 'agent'
    shutil.copytree(preview.AGENT, agent)
    monkeypatch.setattr(preview, 'AGENT', agent)
    with open(agent / 'static/app.js', 'a', encoding='utf-8') as js:
        js.write("""
const waitForLive = setInterval(() => {
  if ($('live').textContent !== t('live.connected')) return;
  clearInterval(waitForLive);
  changeLanguage('pl');
}, 50);
""")
    with preview.Panel(tmp_path) as panel:
        html, errors = panel.dom('settings')
    assert not errors
    assert '<html lang="pl"' in html
    polish = json.loads((agent / 'static/i18n/pl.json').read_text('utf-8'))
    assert re.search(r'id="live"[^>]*>([^<]*)<', html)[1] == polish['live.connected']


WIZARD = """
const seen = {};
const until = async (ready) => {
  while (!ready()) {
    await fetch('CLOCK', { mode: 'no-cors' });
    await new Promise((done) => setTimeout(done, 500));
  }
};
const click = (selector) => document.querySelector(selector).click();
(async () => {
  await until(() => $('fPort').value && $('fFound').querySelector('b') && !document.querySelector('.flash-write').disabled);
  seen.found = [$('fFound').textContent, $('fWifi').value];
  seen.wires = $('fDrawing').offsetTop < document.querySelector('[data-role=wifi]').offsetTop;
  click('[data-role=radio]');
  await until(() => $('fRadioState').textContent === t('esp_flash.done'));
  click('[data-role=wifi]');
  await until(() => $('fArrival').textContent === t('esp_flash.wait_writing') && $('fArrival').querySelector('progress'));
  await until(() => !$('fNetwork').hidden);
  $('fSsid').value = '0';
  $('fPassword').value = 'wrongpassword';
  click('[data-action=flash-join]');
  await until(() => $('fWifiState').textContent === t('esp_flash.error_wifi_password'));
  seen.again = !$('fNetwork').hidden;
  await until(() => !document.querySelector('[data-action=flash-join]').disabled);
  $('fSsid').value = '0';
  $('fPassword').value = 'secret password';
  click('[data-action=flash-join]');
  await until(() => $('fArrival').textContent === t('esp_flash.wait_wires'));
  await until(() => $('fArrival').textContent.startsWith(t('esp_flash.added')));
  seen.boards = S.esp_adapters.length;
  document.body.dataset.seen = JSON.stringify(seen);
})();
"""


@pytest.fixture
def clock():
    """The clock of the headless browser runs ahead, but it waits for an answer: this server takes 0.1 s for one."""

    class Slow(BaseHTTPRequestHandler):
        def do_GET(self):
            time.sleep(0.1)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Slow)
    Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}/'
    server.shutdown()


@pytest.mark.skipif(not preview.find_browser(), reason='no Edge or Chrome')
def test_an_esp32_on_usb_becomes_an_adapter(tmp_path, monkeypatch, clock):
    agent = tmp_path / 'agent'
    shutil.copytree(preview.AGENT, agent)
    monkeypatch.setattr(preview, 'AGENT', agent)
    with open(agent / 'static/app.js', 'a', encoding='utf-8') as js:
        js.write(WIZARD.replace('CLOCK', clock))
    with preview.Panel(tmp_path) as panel:
        result = panel.browse('esp', '--dump-dom', '--virtual-time-budget=90000')
        status = panel.api('GET', '/status')
    seen = re.search(r'data-seen="([^"]*)"', result.stdout)
    assert seen, result.stderr[-1500:]
    seen = json.loads(html_module.unescape(seen[1]))
    assert seen['wires'] and seen['again'] and seen['boards'] == 2
    assert 'ESP32-S3 DevKit' in seen['found'][0] and seen['found'][1] == 'esp32s3-devkit-42'
    assert len(status['esp_adapters']) == 2 and not status['esp_expected']
    assert 'secret password' not in result.stdout + str(status)


def test_every_setting_is_in_one_category():
    html = (preview.AGENT / 'static/index.html').read_text('utf-8')
    window = html[html.index('id="settingsModal"') : html.index('id="eventsModal"')]
    fields = [f for _, content in settings_sections(window).values() for f in FIELD_RE.findall(content)]
    # A field outside the sections would show in every category.
    assert sorted(fields) == sorted(FIELD_RE.findall(window))
    js = (preview.AGENT / 'static/app.js').read_text('utf-8')
    assert not [f for f in fields if f"$('{f}')" not in js and f"id === '{f}'" not in js]
