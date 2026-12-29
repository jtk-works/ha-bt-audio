# Contributing

Bug reports, translation fixes and pull requests are welcome. For a bug, please use the
[bug report form](https://github.com/jtk-works/ha-bt-audio/issues/new?template=bug_report.yml).

## Layout

```
repository.yaml                Home Assistant add-on repository
bt_audio/                      the add-on (this folder is what Home Assistant installs)
  config.yaml                  name, slug and the ONLY place with the version number
  CHANGELOG.md                 shown by Home Assistant on update
  README.md, DOCS.md           the Info and Documentation tabs
  Dockerfile
  rootfs/opt/bluetooth-audio-agent/
    bluetooth_audio_agent/     FastAPI backend: main.py = the app and its wiring, context.py = shared objects,
                               api_*.py = endpoints, monitor.py and supervisor.py = the background loops
    static/                    panel: index.html, app.js, app.css (vanilla JS, no build step)
    static/i18n/               panel translations, one JSON file per language
tests/                         pytest without hardware (fake Music Assistant, Snapserver, BlueZ)
scripts/dev.ps1                local server in mock mode: http://localhost:8765
scripts/check.ps1              everything CI checks in Python: ruff and the tests
scripts/preview.py             screenshots of the panel in mock mode (needs Edge or Chrome)
scripts/i18n.py                add, change or print panel strings in all languages at once
scripts/deploy.ps1             check.ps1, then copy to the Home Assistant /addons share
docs/                          API description, images
```

## Local development (Windows)

```
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r bt_audio/rootfs/opt/bluetooth-audio-agent/requirements.txt
.venv\Scripts\python -m pip install -r requirements-dev.txt
.\scripts\check.ps1
.\scripts\dev.ps1
.venv\Scripts\python scripts\preview.py --lang en
```

`dev.ps1` runs the backend with `BT_AUDIO_MOCK=true`: a fake BlueZ with two adapters, a paired "JBL Go 3", and a
scan that finds "JBL Flip 6 (mock)". State is kept in `.dev\`. Music Assistant and Snapserver are real: point them at
your own in ⚙ Settings, or leave them disconnected. The panel opens straight into a dialog with `#add`,
`#settings`, `#settings=<category>` (for example `connection`), `#events` or `#zone=<id>`.

On Linux or macOS the same works with `python -m uvicorn bluetooth_audio_agent.main:app --port 8765` after setting
`BT_AUDIO_MOCK=true`, `BT_AUDIO_STATE`, `BT_AUDIO_LOG` and `PYTHONPATH=bt_audio/rootfs/opt/bluetooth-audio-agent`.

## Dependencies

The add-on is built on the user's device, so `requirements.txt` holds exact versions with hashes: the ones that were tested. What
we need stands in `requirements.in`. To raise the versions, with [uv](https://docs.astral.sh/uv/):

```
cd bt_audio/rootfs/opt/bluetooth-audio-agent
uv pip compile requirements.in -o requirements.txt --upgrade --universal --python-version 3.11 --generate-hashes --no-annotate --custom-compile-command "see CONTRIBUTING.md, Dependencies"
```

Install both files again and run the tests. `test_esp_writer.py` tells whether a new esptool still fits.
Security fixes do not come by themselves any more: once a week the workflow "Known vulnerabilities" compares the list with a public
database. When it is red, raise the versions and release. The Debian packages of the image stay without fixed versions: Debian keeps
only the newest build of each, with the security fixes.

## Testing on your own Home Assistant

`scripts\deploy.ps1` runs `check.ps1` and copies `bt_audio/` to the Samba share of Home Assistant OS. Set the target
once:

```
[Environment]::SetEnvironmentVariable('BT_AUDIO_HA_SHARE', '\\<ha-host>\addons\bt_audio', 'User')
```

Then in Home Assistant: Settings → Add-ons → Add-on store → ⋮ **Check for updates** → BT Audio → **Update** (or
**Rebuild** when the version did not change).

A copy in `/addons` is the add-on `local_bt_audio`; the one from GitHub is `<hash>_bt_audio`. They are separate
add-ons with separate settings. Keep the GitHub version for daily use and the local copy for testing, and **never
run both at once**: they share port 8765 and the Bluetooth adapters.

## Rules for code changes

- Every text shown in the panel goes through `t('key')`. Add the key to every language with
  `scripts/i18n.py add <file>` (the format is at the top of the script). `tests/test_i18n.py` checks that all files
  have the same keys and placeholders, and that every key used in `index.html`, `app.js` and the backend exists.
- Backend events and API errors carry a `code` (`events.<code>` / `errors.<code>` in the i18n files) plus an English
  `message` for logs and other API clients.
- Text that comes from a device goes through `esc()`. Panel actions use `data-action`, never inline `onclick` with
  data.
- Mock mode must keep working: a new BlueZ feature needs a mock branch.
- New logic gets a test in `tests/`.
- Never change the `slug`: Home Assistant would treat it as a new add-on and the settings would be lost.
- Never change the `snapclient_id` (`bam-<zone name>`) of an existing zone: Music Assistant uses it as the player id.
- The Music Assistant token never leaves the API (`Settings.public()`).
- Keep commits small and run `ruff format` before committing.

## Adding a language

1. Copy `bt_audio/rootfs/opt/bluetooth-audio-agent/static/i18n/en.json` to `<code>.json`, using the two-letter
   language code Home Assistant uses (for example `el`, `lt`).
2. Translate the values. Keep the keys and the `{placeholders}` unchanged. Set `_meta.name` to the language's own
   name ("Ελληνικά") and `_meta.machine_translated` to `no` if a person wrote it.
3. Add the code and name to `LANGUAGES` at the top of `static/app.js`.
4. Translate `README.md` to `README.<code>.md` and add the language to the 🌐 line of every README (see below).
5. Run `.venv\Scripts\python -m pytest -q tests/test_i18n.py tests/test_readme_i18n.py`.

Fixing a translation needs only step 2 for the existing file.

## README translations

`README.md` (English) is the master. Every `README.<code>.md` is translated from it and ends with
`<!-- source: README.md <hash> -->`, the start of the SHA-256 of the master it was translated from.
`tests/test_readme_i18n.py` checks that:

- every panel language has a README and the 🌐 line links all the others;
- every translation carries the hash of the current `README.md`;
- every translation has the same `##` sections, numbered steps, links, images and `code` as the master
  (Polish uses the `-pl` screenshots, the others the `-en` ones).

After changing `README.md`, update the translations and run `scripts/i18n.py stamp`, which writes the new hash
into each of them. Fixes to a translation alone do not change the hash: send them as a pull request.

## Release

1. Bump `version` in `bt_audio/config.yaml`.
2. Add an entry at the top of `bt_audio/CHANGELOG.md` with the same version. `tests/test_version.py` checks this and
   that the READMEs do not repeat the number.
3. Commit, tag `v<version>`, push. Home Assistant offers the update when it next checks the repository.
