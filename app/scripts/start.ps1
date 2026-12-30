# PowerShell start script for backend (port 8000) and frontend (port 5173)
$Root = Split-Path -Parent $PSScriptRoot

$backend = Start-Process -FilePath "$Root\backend\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory "$Root\backend" -PassThru

$frontend = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173" `
    -WorkingDirectory "$Root\frontend" -PassThru

Write-Host "Backend started (PID $($backend.Id)) at http://127.0.0.1:8000/docs"
Write-Host "Frontend started (PID $($frontend.Id)) at http://127.0.0.1:5173"
Write-Host "Press Ctrl+C to stop."
Wait-Process -Id $backend.Id, $frontend.Id
