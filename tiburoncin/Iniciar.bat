@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Primero ejecuta Preparar.bat para configurar el programa.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0iniciar.pyw"
exit /b
