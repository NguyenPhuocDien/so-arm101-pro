@echo off
rem Danh cho nguoi thu data: mo tram thu va trang web dieu khien.
cd /d "%~dp0"
".venv-ai\Scripts\python.exe" -c "import so101_data" 2>nul
if errorlevel 1 (
  echo Tram chua duoc cai. Nho ky thuat vien chay SETUP_THIET_BI.bat
  pause
  exit /b 1
)
".venv-ai\Scripts\python.exe" -m so101_data.collector %*
if errorlevel 1 pause
