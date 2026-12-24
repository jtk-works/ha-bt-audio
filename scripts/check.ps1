# Everything CI checks in Python, in one command: tests (4 processes), ruff check, ruff format.
# Arguments go to pytest, e.g. check.ps1 tests\test_i18n.py
$root = Split-Path -Parent $PSScriptRoot
$failed = @()
Push-Location $root
try {
    & .venv\Scripts\ruff.exe check .
    if ($LASTEXITCODE -ne 0) { $failed += 'ruff check' }
    & .venv\Scripts\ruff.exe format --check .
    if ($LASTEXITCODE -ne 0) { $failed += 'ruff format' }
    & .venv\Scripts\python.exe -m pytest -q -n 4 @args
    if ($LASTEXITCODE -ne 0) { $failed += 'pytest' }
}
finally { Pop-Location }
if ($failed) { Write-Host "FAILED: $($failed -join ', ')"; exit 1 }
Write-Host 'OK'
