$ErrorActionPreference = "Stop"
$venv = Join-Path $PSScriptRoot "..\.venv\Scripts"

Write-Host "=== Liet ke nhanh cac cong COM dang ket noi ===" -ForegroundColor Cyan
Get-PnpDevice -Class Ports -Status OK -ErrorAction SilentlyContinue |
  Select-Object FriendlyName |
  Format-Table -AutoSize

Write-Host "=== Chay lerobot-find-port ===" -ForegroundColor Cyan
Write-Host "Huong dan: rut cap USB cua 1 tay khi duoc hoi roi nhan Enter." -ForegroundColor Yellow
& (Join-Path $venv "lerobot-find-port.exe")
