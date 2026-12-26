$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "ports_config.ps1")
$venv = Join-Path $PSScriptRoot "..\.venv\Scripts"
$teleop = Join-Path $venv "lerobot-teleoperate.exe"

foreach ($val in @($LEFT_FOLLOWER_PORT, $RIGHT_FOLLOWER_PORT, $LEFT_LEADER_PORT, $RIGHT_LEADER_PORT)) {
    if ($val -like "COM_REPLACE_*") {
        throw "Vui long dien du 4 cong COM trong scripts\ports_config.ps1 truoc khi chay!"
    }
}

Write-Host "=== SO-ARM101 Pro BIMANUAL TELEOPERATION ===" -ForegroundColor Cyan
Write-Host "  Left  Follower (12V): $LEFT_FOLLOWER_PORT"
Write-Host "  Right Follower (12V): $RIGHT_FOLLOWER_PORT"
Write-Host "  Left  Leader   (5V) : $LEFT_LEADER_PORT"
Write-Host "  Right Leader   (5V) : $RIGHT_LEADER_PORT"
Write-Host "An toan: Don sach khu vuc ban kinh 1m quanh 2 canh tay. Nhan Ctrl+C de dung." -ForegroundColor Yellow

& $teleop `
  --robot.type=bi_so_follower `
  --robot.left_arm_config.port=$LEFT_FOLLOWER_PORT `
  --robot.right_arm_config.port=$RIGHT_FOLLOWER_PORT `
  --robot.id=$BIMANUAL_FOLLOWER_ID `
  --teleop.type=bi_so_leader `
  --teleop.left_arm_config.port=$LEFT_LEADER_PORT `
  --teleop.right_arm_config.port=$RIGHT_LEADER_PORT `
  --teleop.id=$BIMANUAL_LEADER_ID
