"""Panel strings in all languages at once, without opening the 15 files of static/i18n.

i18n.py get <key or prefix.> ...   print the texts of the keys in every language
i18n.py add <file>                 add, replace or remove keys (UTF-8 file, format below)
i18n.py stamp                      write the hash of the current README.md into every README.<code>.md

File for `add`; a block needs a line for every language, `|` separates the code from the text:

    ## card.new_key < card.play      new key, placed after card.play
    en|Text with {name}
    pl|Tekst z {name}
    ## =card.play                    replace the texts of an existing key
    en|Play
    ## -card.old_key                 remove a key

Nothing is written when any block is wrong. Run `stamp` only after the translations follow README.md.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
I18N = ROOT / 'bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n'
PARAM_RE = re.compile(r'\{(\w+)\}')
STAMP_RE = re.compile(r'<!-- source: README\.md [0-9a-f]{12} -->')


class I18nError(Exception):
    pass


def parse(text: str) -> list[tuple[str, dict]]:
    blocks = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith('## '):
            blocks.append((line[3:].strip(), {}))
        elif line.strip():
            lang, sep, value = line.partition('|')
            if not sep or not blocks:
                raise I18nError(f'line {n}: expected "## key" or "<lang>|<text>"')
            if lang in blocks[-1][1]:
                raise I18nError(f'line {n}: {lang} twice in {blocks[-1][0]}')
            blocks[-1][1][lang] = value
    return blocks


def check(head: str, texts: dict, langs: set):
    if head.startswith('-'):
        return
    if set(texts) != langs:
        missing, unknown = sorted(langs - set(texts)), sorted(set(texts) - langs)
        raise I18nError(f'{head}: missing languages {missing}, unknown {unknown}')
    params = {lang: sorted(set(PARAM_RE.findall(t))) for lang, t in texts.items()}
    wrong = [lang for lang in params if params[lang] != params['en']]
    if wrong:
        raise I18nError(f'{head}: placeholders differ from en in {wrong}')


def apply(text: str, lang: str, blocks: list) -> str:
    """The language file with the blocks applied; the other lines stay byte for byte as they were."""
    lines = text.split('\n')

    def find(key):
        for i, line in enumerate(lines):
            if line.startswith(f'  {json.dumps(key)}:'):
                return i
        raise I18nError(f'{lang}.json: no key {key}')

    def entry(key, texts, comma):
        return f'  {json.dumps(key)}: {json.dumps(texts[lang], ensure_ascii=False)}{comma}'

    for head, texts in blocks:
        if head.startswith('-'):
            i = find(head[1:].strip())
            if not lines[i].endswith(','):  # the last key: the one before it becomes the last
                lines[i - 1] = lines[i - 1].rstrip(',')
            del lines[i]
        elif head.startswith('='):
            key = head[1:].strip()
            i = find(key)
            lines[i] = entry(key, texts, ',' if lines[i].endswith(',') else '')
        else:
            key, sep, anchor = (x.strip() for x in head.partition('<'))
            if not sep:
                raise I18nError(f'{head}: a new key needs "< key to put it after"')
            if any(line.startswith(f'  {json.dumps(key)}:') for line in lines):
                raise I18nError(f'{key} already exists (use "## ={key}" to replace it)')
            i = find(anchor)
            comma = ',' if lines[i].endswith(',') else ''
            lines[i] = lines[i].rstrip(',') + ','
            lines.insert(i + 1, entry(key, texts, comma))
    out = '\n'.join(lines)
    json.loads(out)
    return out


def add(path: str):
    files = {p.stem: p for p in sorted(I18N.glob('*.json'))}
    blocks = parse(Path(path).read_text('utf-8-sig'))
    if not blocks:
        raise I18nError('no "## key" blocks in the file')
    for head, texts in blocks:
        check(head, texts, set(files))
    changed = {p: apply(p.read_text('utf-8'), lang, blocks) for lang, p in files.items()}
    for p, text in changed.items():
        p.write_text(text, 'utf-8', newline='\n')
    print(f'{len(blocks)} block(s) written to {len(changed)} languages')


def get(keys: list[str]):
    data = {p.stem: json.loads(p.read_text('utf-8')) for p in sorted(I18N.glob('*.json'))}
    for wanted in keys:
        found = [k for k in data['en'] if k == wanted or (wanted.endswith('.') and k.startswith(wanted))]
        if not found:
            raise I18nError(f'no key {wanted}')
        for key in found:
            print(f'## ={key}')
            for lang, strings in data.items():
                print(f'{lang}|{strings[key]}')


def stamp():
    digest = hashlib.sha256((ROOT / 'README.md').read_bytes().replace(b'\r\n', b'\n')).hexdigest()[:12]
    for p in sorted(ROOT.glob('README.*.md')):
        text, n = STAMP_RE.subn(f'<!-- source: README.md {digest} -->', p.read_text('utf-8'))
        if n != 1:
            raise I18nError(f'{p.name}: expected one source stamp, found {n}')
        p.write_text(text, 'utf-8', newline='\n')
    print(f'README translations stamped with {digest}')


def main(args: list[str]):
    sys.stdout.reconfigure(encoding='utf-8')
    match args:
        case ['get', *keys] if keys:
            get(keys)
        case ['add', path]:
            add(path)
        case ['stamp']:
            stamp()
        case _:
            sys.exit(__doc__)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except I18nError as e:
        sys.exit(f'i18n: {e} - nothing written')
