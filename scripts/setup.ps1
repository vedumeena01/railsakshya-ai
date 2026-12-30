# Installs RailSakshya AI for the current user. Needs Python 3.12 or later and about 2 GB of disk space.
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1          product only
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Dev     plus tests and synthetic audio voices
param([switch]$Dev)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$venv = Join-Path $env:USERPROFILE '.railsakshya\venv'   # outside OneDrive, so that it is not synchronised
$py = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $py)) {
    # Tested with Python 3.13, so that one is preferred over a newer one.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $have = (& py -0p) -join ' '
        $pick = @('3.13', '3.12') | Where-Object { $have -match [regex]::Escape($_) } | Select-Object -First 1
        if ($pick) { & py "-$pick" -m venv $venv } else { & py -3 -m venv $venv }
    } else { & python -m venv $venv }
    if (-not (Test-Path $py)) { throw 'Python was not found. Install Python 3.13 from python.org, then run this again.' }
}
& $py -c "import sys; sys.exit(sys.version_info < (3, 12))"
if ($LASTEXITCODE) { throw "Python 3.12 or later is needed. Delete $venv after installing it, then run this again." }
$list = if ($Dev) { 'requirements-dev.txt' } else { 'requirements.txt' }
& $py -m ensurepip --upgrade | Out-Null
& $py -m pip install --disable-pip-version-check -r (Join-Path $root $list)
if ($LASTEXITCODE) { throw 'Installing the Python packages failed.' }
$roles = @(if ($Dev) { 'product', 'datagen', 'baseline' } else { 'product' })   # @() keeps a single item a list
& $py (Join-Path $root 'scripts\fetch_models.py') --role @roles
if ($LASTEXITCODE) { throw 'Downloading the speech models failed. Run this again: finished files are kept.' }
Write-Host "`nReady. Start with:  powershell -ExecutionPolicy Bypass -File scripts\start.ps1"
