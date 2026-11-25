@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "VENV_PY=%~dp0.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
    echo.
    echo  [AVISO] Ambiente ainda nao instalado.
    echo  Execute INSTALAR.bat primeiro.
    echo.
    echo  Tentando usar o Python do sistema...
    where py >nul 2>nul && set "VENV_PY=py -3"
    if not defined VENV_PY (
        where python >nul 2>nul && set "VENV_PY=python"
    )
    if not defined VENV_PY (
        pause
        exit /b 1
    )
)

echo.
echo  Subindo o editor em http://127.0.0.1:8033
echo  Pressione Ctrl+C para encerrar.
echo.

"%VENV_PY%" backend\server.py --port 8033

endlocal
