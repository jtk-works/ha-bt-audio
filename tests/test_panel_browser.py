"""The panel in a real browser (headless Edge or Chrome) against the mock server: app.js loads and draws the views.

There is no JavaScript toolchain in the project, so this is the only test that runs app.js.
"""

import json
import re
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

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


def test_every_setting_is_in_one_category():
    html = (preview.AGENT / 'static/index.html').read_text('utf-8')
    window = html[html.index('id="settingsModal"') : html.index('id="eventsModal"')]
    fields = [f for _, content in settings_sections(window).values() for f in FIELD_RE.findall(content)]
    # A field outside the sections would show in every category.
    assert sorted(fields) == sorted(FIELD_RE.findall(window))
    js = (preview.AGENT / 'static/app.js').read_text('utf-8')
    assert not [f for f in fields if f"$('{f}')" not in js and f"id === '{f}'" not in js]
