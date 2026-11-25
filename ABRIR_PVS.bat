@echo off
REM Atalho do Pemara Video Studio (desktop nativo, sem navegador).
REM Duplo-clique aqui. Para console de diagnostico, use app\main.py --check.
setlocal
cd /d "%~dp0"
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYW%" set "PYW=%~dp0.venv\Scripts\python.exe"
start "" "%PYW%" "%~dp0app\main.py" --desktop
endlocal
