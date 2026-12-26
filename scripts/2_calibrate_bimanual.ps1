param(
    [ValidateSet("lf", "rf", "ll", "rl")]
    [string]$Arm
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "ports_config.ps1")
$venv = Join-Path $PSScriptRoot "..\.venv\Scripts"
$calibrate = Join-Path $venv "lerobot-calibrate.exe"

if (-not $Arm) {
    Write-Host "Chon tay can Calibrate:" -ForegroundColor Cyan
    Write-Host "  lf = Left Follower  ($LEFT_FOLLOWER_PORT)  [12V]"
    Write-Host "  rf = Right Follower ($RIGHT_FOLLOWER_PORT) [12V]"
    Write-Host "  ll = Left Leader    ($LEFT_LEADER_PORT)    [5V]"
    Write-Host "  rl = Right Leader   ($RIGHT_LEADER_PORT)   [5V]"
    $Arm = (Read-Host "Nhap lua chon (lf/rf/ll/rl)").Trim().ToLower()
}

switch ($Arm) {
    "lf" {
        $port = $LEFT_FOLLOWER_PORT
        $id = "${BIMANUAL_FOLLOWER_ID}_left"
        Write-Host "[12V] Calibrating LEFT FOLLOWER on $port (id=$id)..." -ForegroundColor Yellow
        & $calibrate --robot.type=so101_follower --robot.port=$port --robot.id=$id
    }
    "rf" {
        $port = $RIGHT_FOLLOWER_PORT
        $id = "${BIMANUAL_FOLLOWER_ID}_right"
        Write-Host "[12V] Calibrating RIGHT FOLLOWER on $port (id=$id)..." -ForegroundColor Yellow
        & $calibrate --robot.type=so101_follower --robot.port=$port --robot.id=$id
    }
    "ll" {
        $port = $LEFT_LEADER_PORT
        $id = "${BIMANUAL_LEADER_ID}_left"
        Write-Host "[5V] Calibrating LEFT LEADER on $port (id=$id)..." -ForegroundColor Yellow
        & $calibrate --teleop.type=so101_leader --teleop.port=$port --teleop.id=$id
    }
    "rl" {
        $port = $RIGHT_LEADER_PORT
        $id = "${BIMANUAL_LEADER_ID}_right"
        Write-Host "[5V] Calibrating RIGHT LEADER on $port (id=$id)..." -ForegroundColor Yellow
        & $calibrate --teleop.type=so101_leader --teleop.port=$port --teleop.id=$id
    }
    default {
        throw "Lua chon khong hop le: $Arm (chi nhan lf, rf, ll, rl)"
    }
}
