"""Panel translations: every language has every key of en.json, and every key the code uses exists."""

import ast
import json
import re
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1] / 'bt_audio/rootfs/opt/bluetooth-audio-agent'
STATIC = AGENT / 'static'
I18N = STATIC / 'i18n'
PARAM_RE = re.compile(r'\{(\w+)\}')
DOTTED_RE = re.compile(r'^[a-z_]+(\.[a-z_]+)+$')
EVENT_CALLS = {'event', '_event', '_report_error', '_log_error', 'EventItem'}


def load(code: str) -> dict:
    return json.loads((I18N / f'{code}.json').read_text('utf-8'))


EN = load('en')


def test_every_language_has_exactly_the_english_keys_and_params():
    files = sorted(I18N.glob('*.json'))
    assert len(files) >= 2
    for path in files:
        strings = json.loads(path.read_text('utf-8'))
        assert set(strings) == set(EN), f'{path.name}: missing {set(EN) - set(strings)}, extra {set(strings) - set(EN)}'
        for key, text in EN.items():
            assert set(PARAM_RE.findall(strings[key])) == set(PARAM_RE.findall(text)), f'{path.name}: {key} params'
            assert strings[key].strip() or key.startswith('_meta'), f'{path.name}: {key} is empty'


def test_language_list_in_app_js_matches_the_files():
    js = (STATIC / 'app.js').read_text('utf-8')
    block = re.search(r'const LANGUAGES = \{(.*?)\};', js, re.S).group(1)
    assert set(re.findall(r'\b([a-z]{2}):', block)) == {p.stem for p in I18N.glob('*.json')}


def test_html_keys_exist():
    html = (STATIC / 'index.html').read_text('utf-8')
    keys = re.findall(r'data-i18n(?:-title|-placeholder)?="([^"]+)"', html)
    assert keys
    assert not [k for k in keys if k not in EN]


def test_js_keys_exist():
    js = (STATIC / 'app.js').read_text('utf-8')
    prefixes = {k.split('.')[0] for k in EN}
    literals = re.findall(r"""['"]([a-z_]+(?:\.[a-z_]+)+)['"]""", js)
    keys = [k for k in literals if k.split('.')[0] in prefixes]
    assert len(keys) > 50
    assert not [k for k in keys if k not in EN]


def backend_codes():
    events, errors = set(), set()
    for path in (AGENT / 'bluetooth_audio_agent').glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text('utf-8'))):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, 'id', '')
            if name == 'api_error':
                errors.add(node.args[1].value)
            elif name in EVENT_CALLS:
                values = [*node.args, *(k.value for k in node.keywords if k.arg == 'code')]
                for value in values:
                    for const in ast.walk(value):
                        if (
                            isinstance(const, ast.Constant)
                            and isinstance(const.value, str)
                            and DOTTED_RE.match(const.value)
                        ):
                            events.add(const.value)
    return events, errors


def test_backend_codes_have_translations_and_no_key_is_unused():
    events, errors = backend_codes()
    assert len(events) >= 40 and len(errors) >= 10  # guards the parser above
    assert not {f'events.{c}' for c in events} - set(EN)
    assert not {f'errors.{c}' for c in errors} - set(EN)
    js = (STATIC / 'app.js').read_text('utf-8')
    unused_events = {k for k in EN if k.startswith('events.') and k[7:] not in events and f"'{k}'" not in js}
    unused_errors = {k for k in EN if k.startswith('errors.') and k[7:] not in errors}
    assert not unused_events and not unused_errors


def test_no_hardcoded_polish_in_the_panel():
    for name in ('index.html', 'app.js'):
        text = (STATIC / name).read_text('utf-8')
        assert not re.search('[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]', text), f'{name}: UI text belongs in i18n/*.json'
