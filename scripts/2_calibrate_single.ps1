param(
    [ValidateSet("follower", "leader")]
    [string]$Role
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "ports_config.ps1")
$calibrate = Join-Path $PSScriptRoot "..\.venv\Scripts\lerobot-calibrate.exe"

if (-not $Role) {
    Write-Host "Chon tay can Calibrate (1 cap SO-ARM101 Pro):" -ForegroundColor Cyan
    Write-Host "  follower = Tay Follower ($FOLLOWER_PORT) [12V DC]"
    Write-Host "  leader   = Tay Leader   ($LEADER_PORT)   [5V DC]"
    $Role = (Read-Host "Nhap lua chon (follower/leader)").Trim().ToLower()
}

if ($Role -eq "follower") {
    if ($FOLLOWER_PORT -like "COM_REPLACE_*") { throw "Hay dien FOLLOWER_PORT trong scripts\ports_config.ps1 truoc!" }
    Write-Host "[12V] Calibrating FOLLOWER on $FOLLOWER_PORT (id=$FOLLOWER_ID)..." -ForegroundColor Yellow
    & $calibrate --robot.type=so101_follower --robot.port=$FOLLOWER_PORT --robot.id=$FOLLOWER_ID
} elseif ($Role -eq "leader") {
    if ($LEADER_PORT -like "COM_REPLACE_*") { throw "Hay dien LEADER_PORT trong scripts\ports_config.ps1 truoc!" }
    Write-Host "[5V] Calibrating LEADER on $LEADER_PORT (id=$LEADER_ID)..." -ForegroundColor Yellow
    & $calibrate --teleop.type=so101_leader --teleop.port=$LEADER_PORT --teleop.id=$LEADER_ID
}
