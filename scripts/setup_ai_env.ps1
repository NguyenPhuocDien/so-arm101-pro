# Cai moi truong thu data + huan luyen AI vao .venv-ai (tach rieng voi .venv cua Web UI).
# Dung: .\scripts\setup_ai_env.ps1            -> thu data + train ACT
#       .\scripts\setup_ai_env.ps1 -SmolVLA   -> them thu vien de chay/train SmolVLA
param([switch]$SmolVLA)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "_components.ps1")
$py = Join-Path $root ".venv-ai\Scripts\python.exe"

Get-Components
if (-not (Test-Path $py)) { Invoke-Checked uv venv (Join-Path $root ".venv-ai") --python 3.12 }

# PyPI tren Windows chi co torch ban CPU, nen phai lay ban CUDA tu kho cua PyTorch.
# cu130 can driver NVIDIA ho tro CUDA 13.0 tro len (xem dong "CUDA Version" cua nvidia-smi).
Invoke-Checked uv pip install --python $py "torch==2.14.1" "torchvision==0.29.1" --index-url https://download.pytorch.org/whl/cu130

$extras = "core_scripts,training,feetech"
if ($SmolVLA) { $extras += ",smolvla" }
Invoke-Checked uv pip install --python $py -e "$(Join-Path $root 'lerobot')[$extras]" "cv2-enumerate-cameras==1.4.0"
Invoke-Checked uv pip install --python $py -e (Join-Path $root "components\data")

& $py -c "import torch, lerobot, so101_data; print('lerobot', lerobot.__version__, '| torch', torch.__version__, '| CUDA:', torch.cuda.is_available())"
if ($LASTEXITCODE -ne 0) { throw "Moi truong cai xong nhung khong import duoc lerobot/torch" }
