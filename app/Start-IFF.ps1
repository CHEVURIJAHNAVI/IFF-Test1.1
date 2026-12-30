$ErrorActionPreference = 'Stop'
Set-Location "$PSScriptRoot\backend"
$python = "$PWD\.venv\Scripts\python.exe"
if (!(Test-Path $python)) { $python = 'D:\UC-02\uc02-product-flow-explorer\backend\.venv\Scripts\python.exe' }
if (!(Test-Path $python)) { $python = 'python' }
& $python launch_iff.py @args

