param(
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"

& $python -c "import so101_studio.__main__"
if ($LASTEXITCODE -ne 0) { throw "Moi truong .venv chua du. Chay .\scripts\setup_web_env.ps1 truoc" }

Write-Host "Khoi dong SO-ARM101 Pro Web Control UI tai http://127.0.0.1:$Port" -ForegroundColor Cyan
Start-Process "http://127.0.0.1:$Port"
& $python -m so101_studio $Port
