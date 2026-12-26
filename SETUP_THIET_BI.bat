@echo off
rem Danh cho ky thuat vien: cai moi truong (lan dau) roi nhan tay, calib, nhan camera va khoa ho so.
cd /d "%~dp0"
".venv-ai\Scripts\python.exe" -c "import so101_data, lerobot" 2>nul
if errorlevel 1 (
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\setup_ai_env.ps1" || goto :end
)
".venv-ai\Scripts\python.exe" -m so101_data.station setup
:end
pause
