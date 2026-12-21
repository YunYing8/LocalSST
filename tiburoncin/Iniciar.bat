@echo off
cd /d "%~dp0"
if exist "runtime\pythonw.exe" (
  start "" "runtime\pythonw.exe" "%~dp0iniciar.pyw"
  exit /b
)
if not exist ".venv\Scripts\pythonw.exe" (
  echo Primero ejecuta Preparar.bat para configurar el programa.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0iniciar.pyw"
exit /b
