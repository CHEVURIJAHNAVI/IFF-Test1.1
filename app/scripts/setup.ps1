# PowerShell setup script for UC02 P02 Product Flow Explorer
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Setting up backend Python virtual environment..."
if (-not (Test-Path "$Root\backend\.venv")) {
    python -m venv "$Root\backend\.venv"
}
& "$Root\backend\.venv\Scripts\python.exe" -m pip install -r "$Root\backend\requirements.txt"

Write-Host "Installing frontend dependencies..."
Push-Location "$Root\frontend"
npm install
Pop-Location

Write-Host "Setup complete. Copy .env.example to .env and optionally set ANTHROPIC_API_KEY."
