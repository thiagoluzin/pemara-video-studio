@echo off
REM Smoke do instalavel (Fase 0): valida o nucleo sem HTTP nem navegador.
REM Uso: packaging\smoke-exe.bat
setlocal
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
  set "PY=.venv\Scripts\python.exe"
) else (
  set "PY=python"
)
"%PY%" app\main.py --smoke
endlocal
