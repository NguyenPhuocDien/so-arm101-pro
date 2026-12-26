param(
    [ValidateSet("left", "right")]
    [string]$Side
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "ports_config.ps1")
$venv = Join-Path $PSScriptRoot "..\.venv\Scripts"
$teleop = Join-Path $venv "lerobot-teleoperate.exe"

if (-not $Side) {
    $Side = (Read-Host "Chon cap de test truoc (left/right)").Trim().ToLower()
}

if ($Side -eq "left") {
    $fPort = $LEFT_FOLLOWER_PORT
    $lPort = $LEFT_LEADER_PORT
    $fId = "${BIMANUAL_FOLLOWER_ID}_left"
    $lId = "${BIMANUAL_LEADER_ID}_left"
} elseif ($Side -eq "right") {
    $fPort = $RIGHT_FOLLOWER_PORT
    $lPort = $RIGHT_LEADER_PORT
    $fId = "${BIMANUAL_FOLLOWER_ID}_right"
    $lId = "${BIMANUAL_LEADER_ID}_right"
} else {
    throw "Chi nhan left hoac right"
}

Write-Host "Dang chay Teleop don cap [$Side]: Follower=$fPort ($fId, 12V) | Leader=$lPort ($lId, 5V)" -ForegroundColor Cyan
Write-Host "An toan: Don sach khu vuc ban kinh 1m quanh canh tay truoc khi bat dau. Nhan Ctrl+C de dung." -ForegroundColor Yellow

& $teleop `
  --robot.type=so101_follower `
  --robot.port=$fPort `
  --robot.id=$fId `
  --teleop.type=so101_leader `
  --teleop.port=$lPort `
  --teleop.id=$lId
