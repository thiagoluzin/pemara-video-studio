@echo off
REM ===================================================================
REM  Pemara Video Studio - BUILD DO EXECUTAVEL UNICO (arquivo so)
REM
REM  Duplo-clique neste arquivo. No fim voce tera, NA RAIZ do projeto:
REM
REM      PemaraVideoStudio.exe
REM
REM  Um arquivo so, sem pasta ao lado. Pode copiar para o Desktop,
REM  pen drive ou mandar para outra pessoa.
REM ===================================================================
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "ROOT=%CD%"
set "PY=%ROOT%\.venv\Scripts\python.exe"
set "PI=%ROOT%\.venv\Scripts\pyinstaller.exe"
set "EXE=%ROOT%\PemaraVideoStudio.exe"

echo.
echo ============================================================
echo   PEMARA VIDEO STUDIO - gerando executavel unico
echo ============================================================
echo.

if not exist "%PY%" (
    echo [ERRO] A pasta .venv nao existe.
    echo        Rode INSTALAR.bat primeiro e tente de novo.
    echo.
    pause
    exit /b 1
)

echo [1/6] Fechando instancias abertas do programa (se houver)...
taskkill /f /im PemaraVideoStudio.exe >nul 2>nul
if exist "%EXE%" del /f /q "%EXE%" >nul 2>nul

echo [2/6] Limpando build anterior...
if exist "%ROOT%\build" rmdir /s /q "%ROOT%\build" >nul 2>nul
if exist "%ROOT%\dist\PemaraVideoStudio.exe" del /f /q "%ROOT%\dist\PemaraVideoStudio.exe" >nul 2>nul

echo [3/6] Conferindo dependencias...
"%PY%" -c "import PySide6, sys; print('      PySide6', PySide6.__version__, '| Python', sys.version.split()[0])" || (
    echo [ERRO] PySide6 ausente. Rode INSTALAR.bat.
    pause
    exit /b 1
)
"%PY%" -m pip show pyinstaller >nul 2>nul || "%PY%" -m pip install pyinstaller || (
    echo [ERRO] Nao consegui instalar o PyInstaller.
    pause
    exit /b 1
)
where ffmpeg >nul 2>nul || echo [AVISO] ffmpeg fora do PATH - o app procura em bin\ e no sistema.

echo [4/6] Empacotando... (leva de 5 a 15 minutos; NAO feche a janela)
echo.
"%PI%" packaging\pvs_raiz.spec --noconfirm --clean --log-level WARN --distpath "%ROOT%" --workpath "%ROOT%\build"
if errorlevel 1 (
    echo.
    echo [ERRO] O empacotamento falhou. Veja as mensagens acima.
    pause
    exit /b 1
)

echo.
echo [5/6] Conferindo o resultado...
if not exist "%EXE%" (
    echo [ERRO] O arquivo PemaraVideoStudio.exe nao foi gerado.
    pause
    exit /b 1
)
for %%A in ("%EXE%") do set "TAM=%%~zA"
set /a "MB=%TAM%/1048576"
echo      Arquivo: %EXE%
echo      Tamanho: %MB% MB
echo      Gerado em: %~tI

echo [6/6] Teste rapido do nucleo (importar-^>timeline-^>exportar)...
"%EXE%" --checkpoint > "%ROOT%\teste_executavel.txt" 2>&1
if exist "%ROOT%\teste_executavel.txt" (
    findstr /c:"\"ok\": true" "%ROOT%\teste_executavel.txt" >nul 2>nul
    if errorlevel 1 (
        echo      [AVISO] O auto-teste nao retornou ok:true.
        echo              Detalhes em teste_executavel.txt
    ) else (
        echo      OK - o nucleo do programa funciona neste computador.
    )
)

echo.
echo ============================================================
echo   PRONTO.
echo.
echo   Para ABRIR o programa: de duplo-clique em
echo.
echo      %EXE%
echo.
echo   (tambem ha um atalho: Pemara Video Studio.lnk)
echo ============================================================
echo.
pause
endlocal
