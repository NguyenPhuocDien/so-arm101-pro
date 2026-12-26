param(
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"
$server = Join-Path $PSScriptRoot "..\ui\server.py"

Write-Host "Khoi dong SO-ARM101 Pro Web Control UI tai http://127.0.0.1:$Port" -ForegroundColor Cyan
Start-Process "http://127.0.0.1:$Port"
& $python $server $Port
