# PowerShell validation and test script
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Running backend pytest suite..."
Push-Location "$Root\backend"
& ".\.venv\Scripts\python.exe" -m pytest -v
Pop-Location

Write-Host "Running frontend typecheck, build, and tests..."
Push-Location "$Root\frontend"
npm test
npm run build
Pop-Location
