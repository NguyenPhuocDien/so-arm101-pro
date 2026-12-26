# Cai moi truong .venv cho Web UI, teleop va MCP. Chay lai duoc nhieu lan.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_components.ps1")
$py = Join-Path $root ".venv\Scripts\python.exe"

Get-Components
if (-not (Test-Path $py)) { Invoke-Checked uv venv (Join-Path $root ".venv") --python 3.12 }
# Ban cu cai opencv-python, trung thu muc cv2 voi ban headless ma LeRobot can
if (Get-ChildItem (Join-Path $root ".venv\Lib\site-packages") -Filter "opencv_python-*.dist-info") {
    Invoke-Checked uv pip uninstall --python $py opencv-python opencv-python-headless
}
Push-Location $root  # uv doc [tool.uv.sources] trong pyproject.toml o day
try {
    Invoke-Checked uv pip install --python $py -e ".\lerobot[feetech]" -e .
} finally { Pop-Location }
Invoke-Checked $py -c "import so101_studio.__main__, lerobot; print('Web UI san sang, lerobot', lerobot.__version__)"
