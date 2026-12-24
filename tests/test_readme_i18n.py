"""README translations: one per panel language, made from the current README.md and with the same structure.

README.md (English) is the reference. Every README.<code>.md carries `<!-- source: README.md <hash> -->`, the start of
the SHA-256 of README.md it was translated from: after a change to README.md this test fails until every translation
is updated and its stamp replaced with the value the failure message shows.
"""

import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_JS = ROOT / 'bt_audio/rootfs/opt/bluetooth-audio-agent/static/app.js'
STAMP_RE = re.compile(r'<!-- source: README\.md ([0-9a-f]{12}) -->')
LINK_RE = re.compile(r'\]\(([^)\s]+)\)')
DIAGRAM_RE = re.compile(r'^```mermaid\n.*?^```$', re.S | re.M)
CODE_RE = re.compile(r'`([^`]+)`')


def languages() -> list[str]:
    block = re.search(r'const LANGUAGES = \{(.*?)\};', APP_JS.read_text('utf-8'), re.S).group(1)
    return sorted(re.findall(r'\b([a-z]{2}):', block))


def readme(code: str) -> Path:
    return ROOT / ('README.md' if code == 'en' else f'README.{code}.md')


def source_stamp() -> str:
    return hashlib.sha256((ROOT / 'README.md').read_bytes().replace(b'\r\n', b'\n')).hexdigest()[:12]


def split(text: str) -> tuple[str, str]:
    """(language switcher block starting with 🌐, the rest of the document)."""
    m = re.search(r'^🌐.*?(?=\n\n)', text, re.S | re.M)
    assert m, 'no language switcher line starting with 🌐'
    return m.group(0), text[: m.start()] + text[m.end() :]


def structure(text: str) -> dict:
    body = split(text)[1]
    diagrams = DIAGRAM_RE.findall(body)
    body = DIAGRAM_RE.sub('', body)
    return {
        'diagrams (without their labels)': [re.sub(r'"[^"]*"', '""', d) for d in diagrams],
        'images': len(re.findall(r'^!\[', body, re.M)),
        'headings': len(re.findall(r'^## ', body, re.M)),
        'numbered steps': len(re.findall(r'^\d+\. ', body, re.M)),
        'links': sorted(x.replace('-pl.png', '-en.png') for x in LINK_RE.findall(body)),
        'code': sorted(CODE_RE.findall(body)),
    }


TRANSLATIONS = [c for c in languages() if c != 'en']


def test_a_readme_for_every_panel_language():
    missing = [readme(c).name for c in languages() if not readme(c).exists()]
    assert not missing, f'missing translations: {missing}'


@pytest.mark.parametrize('code', languages())
def test_language_switcher_links_every_other_readme(code):
    switcher, _ = split(readme(code).read_text('utf-8'))
    linked = set(LINK_RE.findall(switcher))
    assert linked == {readme(c).name for c in languages() if c != code}


@pytest.mark.parametrize('code', TRANSLATIONS)
def test_translation_is_made_from_the_current_english_readme(code):
    found = STAMP_RE.search(readme(code).read_text('utf-8'))
    expected = f'<!-- source: README.md {source_stamp()} -->'
    assert found and found.group(1) == source_stamp(), (
        f'{readme(code).name} was translated from an older README.md: update it, then set the stamp to {expected}'
    )


@pytest.mark.parametrize('code', TRANSLATIONS)
def test_translation_has_the_english_structure(code):
    english = structure((ROOT / 'README.md').read_text('utf-8'))
    translated = structure(readme(code).read_text('utf-8'))
    for part in english:
        assert translated[part] == english[part], f'{readme(code).name}: {part} differ from README.md'
