@echo off
REM ===================================================================
REM  PEMARA VIDEO STUDIO - atalho de abertura
REM
REM  Duplo-clique neste arquivo. Abre o programa.
REM  (Voce tambem pode dar duplo-clique direto em PemaraVideoStudio.exe)
REM ===================================================================
setlocal
cd /d "%~dp0"

set "EXE=%~dp0PemaraVideoStudio.exe"

if not exist "%EXE%" (
    echo.
    echo  [ERRO] O arquivo PemaraVideoStudio.exe nao foi encontrado.
    echo.
    echo  Ele deveria estar nesta mesma pasta:
    echo     %~dp0
    echo.
    echo  Para gera-lo, de duplo-clique em:  BUILD_RAIZ.bat
    echo.
    pause
    exit /b 1
)

start "" "%EXE%"
endlocal
