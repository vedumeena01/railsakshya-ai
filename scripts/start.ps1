# Starts RailSakshya AI on this computer and opens it in the browser. Stop with Ctrl+C.
#   -Demo    also analyses the synthetic sample calls (about 90 seconds)
#   -NoBrowser    does not open the page
param([switch]$Demo, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $env:USERPROFILE '.railsakshya\venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw 'Run scripts\setup.ps1 first.' }
$env:PYTHONUTF8 = '1'
$port = if ($env:RAILSAKSHYA_PORT) { $env:RAILSAKSHYA_PORT } else { '8010' }
$url = "http://127.0.0.1:$port"
Set-Location $root
$helper = Start-Job -ArgumentList $py, $root, $url, $Demo.IsPresent, $NoBrowser.IsPresent {
    param($py, $root, $url, $demo, $quiet)
    foreach ($i in 1..60) {
        try { Invoke-WebRequest "$url/api/v1/health" -UseBasicParsing | Out-Null; break } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $quiet) { Start-Process $url }
    if ($demo) { $env:PYTHONUTF8 = '1'; & $py (Join-Path $root 'scripts\seed_demo.py') --url $url }
}
try { & $py -m backend } finally { Remove-Job $helper -Force }
