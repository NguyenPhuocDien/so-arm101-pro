# Dung chung cho setup_web_env.ps1 va setup_ai_env.ps1: tai cac phan va LeRobot dung ban da ghim.
$root = Split-Path $PSScriptRoot -Parent
$lerobotCommit = "9f4476652dc4371618fcbe1607620e2e3b9e46a2"

function Invoke-Checked {
    $command, $rest = $args
    & $command @rest
    if ($LASTEXITCODE -ne 0) { throw "$command $($rest -join ' ') that bai (ma loi $LASTEXITCODE)" }
}

function Get-Components {
    foreach ($tool in "git", "uv") {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Chua co $tool. Cai bang winget: Git.Git hoac astral-sh.uv" }
    }
    # Chi tai phan con thieu, khong dung toi phan dang sua do
    foreach ($name in "device", "games", "vla", "data") {
        if (-not (Test-Path (Join-Path $root "components\$name\pyproject.toml"))) {
            Invoke-Checked git -C $root submodule update --init "components/$name"
        }
        elseif ((git -C $root submodule status "components/$name") -like "+*") {
            Write-Warning "components/$name khac ban da ghim. Neu ban khong co y sua, chay: git submodule update --init"
        }
    }
    $lerobot = Join-Path $root "lerobot"
    if (-not (Test-Path $lerobot)) {
        # Tai vao thu muc tam roi moi doi ten, de lan tai hong khong bi coi la da xong
        $pending = "$lerobot.tmp"
        if (Test-Path $pending) { throw "Lan tai truoc bi do. Xoa thu muc $pending roi chay lai" }
        Invoke-Checked git clone --filter=blob:none --no-checkout https://github.com/huggingface/lerobot.git $pending
        Invoke-Checked git -C $pending checkout -q $lerobotCommit
        Invoke-Checked git -C $pending apply (Join-Path $root "components\data\patches\lerobot.patch")
        Move-Item $pending $lerobot
    }
}
