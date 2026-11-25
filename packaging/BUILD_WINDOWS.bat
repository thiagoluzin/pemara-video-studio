@echo off
REM BUILD do Pemara Video Studio (desktop nativo, PyInstaller one-dir).
REM Uso: duplo-clique ou `BUILD_WINDOWS.bat` no terminal.
REM Saida: dist\PemaraVideoStudio\PemaraVideoStudio.exe
setlocal EnableDelayedExpansion
cd /d "%~dp0.."

set "ROOT=%CD%"
set "PY=%ROOT%\.venv\Scripts\python.exe"
set "PI=%ROOT%\.venv\Scripts\pyinstaller.exe"

if not exist "%PY%" (
    echo [ERRO] .venv nao encontrada. Rode INSTALAR.bat antes.
    exit /b 1
)

echo [1/5] Limpando build anterior...
if exist "%ROOT%\dist" rmdir /s /q "%ROOT%\dist"
if exist "%ROOT%\build" rmdir /s /q "%ROOT%\build"

echo [2/5] Verificando dependencias...
"%PY%" -c "import PySide6, sys; print('PySide6', PySide6.__version__, '| Python', sys.version.split()[0])" || exit /b 1
"%PY%" -m pip show pyinstaller >nul 2>nul || "%PY%" -m pip install pyinstaller || exit /b 1
where ffmpeg >nul 2>nul || echo [AVISO] ffmpeg fora do PATH (o app usa o do sistema na falta do bin/)

echo [3/5] Rodando PyInstaller (pode levar varios minutos)...
"%PI%" packaging/pvs.spec --noconfirm --clean --log-level WARN || exit /b 1

echo [4/5] Gerando BUILD_INFO.txt...
"%PY%" "%ROOT%\packaging\build_info.py" || exit /b 1

echo [5/5] Validando arquivos...
set "EXE=%ROOT%\dist\PemaraVideoStudio\PemaraVideoStudio.exe"
if not exist "%EXE%" (
    echo [ERRO] EXE nao gerado.
    exit /b 1
)
if not exist "%ROOT%\dist\PemaraVideoStudio\_internal\desktop\qml\Main.qml" (
    echo [ERRO] QML nao empacotado.
    exit /b 1
)
if not exist "%ROOT%\dist\PemaraVideoStudio\BUILD_INFO.txt" (
    echo [ERRO] BUILD_INFO.txt ausente.
    exit /b 1
)

echo.
echo  BUILD OK.
echo  EXECUTAVEL PARA TESTE:
echo  %EXE%
echo.
endlocal
