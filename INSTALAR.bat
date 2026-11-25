@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo  Pemara - Editor de Video com IA
echo  Preparando o ambiente...
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo  [ERRO] Python nao encontrado.
    echo  Instale o Python 3.10+ em https://www.python.org/downloads/
    echo  e marque a opcao "Add python.exe to PATH".
    pause
    exit /b 1
)

%PY% instalar.py %*
if errorlevel 1 (
    echo.
    echo  [ERRO] A instalacao falhou. Leia as mensagens acima.
    pause
    exit /b 1
)

echo.
pause
