@echo off
setlocal
where py >nul 2>nul
if not errorlevel 1 (
  py -3 "%~dp0Update Bimmhacks.pyw"
) else (
  python "%~dp0Update Bimmhacks.pyw"
)
if errorlevel 1 (
  echo Bimmhacks needs Python 3 with Tk. Check your Python installation.
  pause
  exit /b 1
)
