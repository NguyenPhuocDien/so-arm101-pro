@echo off
rem Danh cho nguoi thu data: mo tram thu va trang web dieu khien.
cd /d "%~dp0"
if not exist ".venv-ai\Scripts\python.exe" (
  echo Tram chua duoc cai. Nho ky thuat vien chay SETUP_THIET_BI.bat
  pause
  exit /b 1
)
".venv-ai\Scripts\python.exe" -m so101.collection.collector %*
if errorlevel 1 pause
