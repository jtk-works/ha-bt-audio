# Run tests, then copy the add-on to the Home Assistant OS Samba share (installs as local_bt_audio).
# Then in HA: Settings -> Add-ons -> Add-on store -> ⋮ Check for updates -> BT Audio -> Update
# (Rebuild when the version in config.yaml did not change).
# Target: -Target \\<ha-host>\addons\bt_audio, or set BT_AUDIO_HA_SHARE once for the user.
param([string]$Target = $env:BT_AUDIO_HA_SHARE)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $Target) {
    throw 'No target. Use -Target \\<ha-host>\addons\bt_audio or set $env:BT_AUDIO_HA_SHARE.'
}

& "$root\.venv\Scripts\python.exe" -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'Tests failed - nothing copied.' }
& "$root\.venv\Scripts\ruff.exe" check $root
if ($LASTEXITCODE -ne 0) { throw 'ruff check reported errors - nothing copied.' }

$version = (Select-String -Path "$root\bt_audio\config.yaml" -Pattern '^version:\s*"(.+)"').Matches[0].Groups[1].Value
# /MIR: the target becomes an exact copy of bt_audio (removes files that are gone). No Python caches.
robocopy "$root\bt_audio" $Target /MIR /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NP
if ($LASTEXITCODE -ge 8) { throw "robocopy failed (exit code $LASTEXITCODE)" }
Write-Host "Copied BT Audio $version to $Target."
Write-Host 'HA: Add-ons -> Add-on store -> ⋮ Check for updates -> BT Audio -> Update (or Rebuild).'
