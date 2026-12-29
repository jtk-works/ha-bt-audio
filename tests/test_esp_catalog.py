"""The list of boards and programs from the firmware repository: what is accepted, kept and offered."""

import json

import pytest

from bluetooth_audio_agent import esp_catalog
from bluetooth_audio_agent.esp_catalog import CatalogError, EspCatalog
from test_esp_adapters import catalog


@pytest.fixture
def site(tmp_path, store, monkeypatch):
    """(catalog of the add-on, folder in the place of the web page)"""
    folder = tmp_path / 'site'
    folder.mkdir()
    catalog(folder)
    monkeypatch.setattr(esp_catalog, 'LOCAL', tmp_path / 'nothing')
    c = EspCatalog(store)
    c.mock, c.index, c.asked_for = False, {'boards': {}, 'programs': []}, []

    async def download(file, limit):
        c.asked_for.append(file)
        try:
            return (folder / file).read_bytes()
        except OSError as e:
            raise CatalogError('offline', str(e)) from e

    c._download = download
    return c, folder


async def test_downloaded_once_it_works_without_the_internet(site, store):
    c, folder = site
    await c.refresh()
    program = c.program('esp32s3-wifi')
    assert (program['version'], c.error, set(c.public()['boards'])) == ('9.8.7', None, {'s3', 'n4'})
    path = await c.file(program['parts'][0])
    assert path.read_bytes() == b'9.8.7 esp32s3-wifi'
    await c.refresh()  # fresh enough
    assert c.asked_for == ['index.json', program['app']['file']]

    (folder / 'index.json').unlink()
    (folder / program['app']['file']).unlink()
    again = EspCatalog(store)
    again.mock, again._download = False, c._download
    again.index = esp_catalog.checked(json.loads((again.folder / 'index.json').read_text('utf-8')))
    await again.refresh()
    assert again.error == 'offline' and again.public()['error'] is None  # what we have is good enough
    assert await again.file(again.program('esp32s3-wifi')['app']) == path


async def test_old_programs_are_thrown_away(site):
    c, folder = site
    await c.refresh()
    old = await c.file(c.program('esp32-radio')['app'])
    catalog(folder, '9.9.0')
    c.asked = None
    await c.refresh()
    assert not old.exists() and c.program('esp32-radio')['version'] == '9.9.0'


async def test_a_damaged_program_is_not_used(site):
    c, folder = site
    await c.refresh()
    part = c.program('esp32-radio')['app']
    (folder / part['file']).write_bytes(b'something else')
    with pytest.raises(CatalogError) as e:
        await c.file(part)
    assert e.value.code == 'damaged' and [p.name for p in c.folder.iterdir()] == ['index.json']


async def test_trial_versions_only_for_those_who_want_them(site, store):
    c, folder = site
    index = catalog(folder)
    index['programs'] += [{**p, 'version': '10.0.0', 'channel': 'beta'} for p in index['programs']]
    # A program for a newer BT Audio than this one is as good as none.
    index['programs'] += [{**p, 'version': '11.0.0', 'channel': 'stable', 'protocol': 99} for p in index['programs']]
    (folder / 'index.json').write_text(json.dumps(index), 'utf-8')
    await c.refresh()
    assert c.program('esp32-radio')['version'] == '9.8.7' and not c.public()['trial']
    store.settings.esp_beta = True
    assert c.program('esp32-radio')['version'] == '10.0.0' and c.public()['trial']


@pytest.mark.parametrize(
    'change, code',
    [
        (lambda i: i.update(format=2), 'format'),
        (lambda i: i['programs'][0]['app'].update(file='../../state.json'), 'damaged'),
        (lambda i: i['programs'][0]['app'].update(file='/etc/passwd'), 'damaged'),
        (lambda i: i['programs'][0]['app'].update(sha256='x'), 'damaged'),
        (lambda i: i['programs'][0]['app'].update(size=99_000_000), 'damaged'),
        (lambda i: i['programs'][0].update(version='new'), 'damaged'),
        (lambda i: i['boards'].update({'../x': i['boards']['s3']}), 'damaged'),
        (lambda i: i.pop('boards'), 'damaged'),
    ],
)
async def test_a_wrong_list_leaves_the_one_we_have(site, change, code):
    c, folder = site
    await c.refresh()
    index = json.loads((folder / 'index.json').read_text())
    change(index)
    (folder / 'index.json').write_text(json.dumps(index), 'utf-8')
    c.asked = None
    await c.refresh()
    assert c.error == code and c.program('esp32-radio')['version'] == '9.8.7'


async def test_drawings(site):
    c, folder = site
    (folder / 'wiring').mkdir()
    (folder / 'wiring/s3--n4.svg').write_text('<svg/>')
    await c.refresh()
    assert await c.drawing('s3', 'n4') == await c.drawing('s3', 'n4') == '<svg/>'
    assert c.asked_for.count('wiring/s3--n4.svg') == 1
    (folder / 'wiring/n4.svg').write_text('<svg>one</svg>')
    assert await c.drawing('n4') == '<svg>one</svg>'
    for pair in (('s3',), ('n4', 's3'), ('../..', 'n4'), ('s3', 'nothing')):
        with pytest.raises(CatalogError):
            await c.drawing(*pair)


async def test_nobody_is_asked_without_an_esp32(site):
    c, _ = site
    c.start()
    await c.stop()
    assert not c.asked_for


async def test_texts_for_the_settings_of_a_board(site):
    c, folder = site
    index = json.loads((folder / 'index.json').read_text('utf-8'))
    (folder / 'index.json').write_text(
        json.dumps({**index, 'options': {'x': {'name': {'en': 'X', 'pl': 'Iks'}}}}), 'utf-8'
    )
    await c.refresh()
    assert c.public()['options'] == {'x': {'name': {'en': 'X', 'pl': 'Iks'}, 'hint': {}, 'values': {}}}
    with pytest.raises(CatalogError):
        esp_catalog.checked({**index, 'options': {'x': {'name': 'X'}}})
