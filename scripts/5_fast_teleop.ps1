param(
    [ValidateSet("single", "left", "right", "both")]
    [string]$Mode = "single",
    [double]$Fps = 100,
    [double]$Alpha = 0.7,
    [double]$SoftStartS = 1.5,
    [double]$MaxStepDeg = 2
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "ports_config.ps1")
$python = Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"

if ($Mode -eq "single") {
    if ($FOLLOWER_PORT -like "COM_REPLACE_*" -or $LEADER_PORT -like "COM_REPLACE_*") {
        throw "Vui long dien FOLLOWER_PORT va LEADER_PORT trong scripts\ports_config.ps1!"
    }
    $cliArgs = @(
        "-m", "so101_device.tools.fast_teleop", "--mode", "single",
        "--follower_port", $FOLLOWER_PORT,
        "--leader_port", $LEADER_PORT,
        "--follower_id", $FOLLOWER_ID,
        "--leader_id", $LEADER_ID,
        "--fps", $Fps, "--alpha", $Alpha,
        "--soft_start_s", $SoftStartS, "--max_step_deg", $MaxStepDeg
    )
} else {
    $cliArgs = @(
        "-m", "so101_device.tools.fast_teleop", "--mode", $Mode,
        "--follower_id", $BIMANUAL_FOLLOWER_ID,
        "--leader_id", $BIMANUAL_LEADER_ID,
        "--fps", $Fps, "--alpha", $Alpha,
        "--soft_start_s", $SoftStartS, "--max_step_deg", $MaxStepDeg
    )
    if ($Mode -in @("left", "both")) {
        $cliArgs += @("--left_follower_port", $LEFT_FOLLOWER_PORT, "--left_leader_port", $LEFT_LEADER_PORT)
    }
    if ($Mode -in @("right", "both")) {
        $cliArgs += @("--right_follower_port", $RIGHT_FOLLOWER_PORT, "--right_leader_port", $RIGHT_LEADER_PORT)
    }
}

Write-Host "Khoi chay FAST TELEOP [$Mode] | FPS=$Fps | Alpha=$Alpha | SoftStart=${SoftStartS}s" -ForegroundColor Cyan
Write-Host "An toan: Don sach khu vuc ban kinh 1m quanh canh tay (Follower=12V, Leader=5V)." -ForegroundColor Yellow
& $python @cliArgs
