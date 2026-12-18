# Local BT Audio server in mock mode (no BlueZ/HAOS): http://localhost:8765
# Mock: adapters hci0 and hci1, paired "JBL Go 3"; a scan finds "JBL Flip 6 (mock)".
# State lives in .dev\ (delete the folder to start over). Music Assistant / Snapserver: real addresses from ⚙ Settings.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force "$root\.dev" | Out-Null
$env:BT_AUDIO_MOCK = 'true'
$env:BT_AUDIO_STATE = "$root\.dev\state.json"
$env:BT_AUDIO_LOG = "$root\.dev\events.jsonl"
$env:BT_AUDIO_VERSION = 'dev'
$env:PYTHONPATH = "$root\bt_audio\rootfs\opt\bluetooth-audio-agent"
& "$root\.venv\Scripts\python.exe" -m uvicorn bluetooth_audio_agent.main:app --host 127.0.0.1 --port 8765 --reload `
    --reload-dir "$root\bt_audio\rootfs\opt\bluetooth-audio-agent"
