"""scripts/i18n.py: edits of the language files (on temporary copies)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import i18n  # noqa: E402

FILES = {'en': {'a.one': 'One', 'a.two': 'Two {n}'}, 'pl': {'a.one': 'Jeden', 'a.two': 'Dwa {n}'}}


@pytest.fixture
def run(tmp_path, monkeypatch):
    folder = tmp_path / 'i18n'
    folder.mkdir()
    for lang, strings in FILES.items():
        (folder / f'{lang}.json').write_text(json.dumps(strings, indent=2) + '\n', 'utf-8', newline='\n')
    monkeypatch.setattr(i18n, 'I18N', folder)

    def run(text):
        (tmp_path / 'strings.txt').write_text(text, 'utf-8')
        i18n.add(str(tmp_path / 'strings.txt'))

    run.read = lambda lang: json.loads((folder / f'{lang}.json').read_text('utf-8'))
    run.raw = lambda: {p.name: p.read_bytes() for p in folder.iterdir()}
    return run


def test_add_replace_and_remove(run):
    before = run.raw()
    run('## a.new < a.one\nen|New "x"\npl|Nowy ż\n## a.last < a.two\nen|Last\npl|Ostatni\n## =a.one\nen|1\npl|1\n')
    assert list(run.read('pl').items()) == [
        ('a.one', '1'),
        ('a.new', 'Nowy ż'),
        ('a.two', 'Dwa {n}'),
        ('a.last', 'Ostatni'),
    ]
    run('## -a.new\n## -a.last\n## =a.one\nen|One\npl|Jeden\n')
    assert run.raw() == before


@pytest.mark.parametrize(
    'text',
    [
        '## a.new < a.one\nen|Only English\n',
        '## a.new < a.one\nen|With {n}\npl|Bez\n',
        '## a.new < a.missing\nen|x\npl|x\n',
        '## a.one < a.two\nen|x\npl|x\n',
        '## a.ok < a.one\nen|x\npl|x\n## -a.missing\n',
        'en|x\n',
        '',
    ],
)
def test_a_wrong_file_changes_nothing(run, text):
    before = run.raw()
    with pytest.raises(i18n.I18nError):
        run(text)
    assert run.raw() == before
