@echo off
rem Danh cho ky thuat vien: cai moi truong (lan dau) roi nhan tay, calib, nhan camera va khoa ho so.
cd /d "%~dp0"
if not exist ".venv-ai\Scripts\lerobot-calibrate.exe" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\setup_ai_env.ps1" || goto :end
)
".venv-ai\Scripts\python.exe" -m so101.collection.station setup
:end
pause
