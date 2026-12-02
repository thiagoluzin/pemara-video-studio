# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller do Pemara Video Studio — UM ARQUIVO SO, direto na raiz.

Uso:  BUILD_RAIZ.bat                        (duplo-clique; recomendado)
  ou: .venv\\Scripts\\pyinstaller packaging/pvs_raiz.spec --noconfirm --clean \\
        --distpath . --workpath build

Saida: .\\PemaraVideoStudio.exe  (na RAIZ do repositorio)

Diferencas em relacao a `pvs.spec` (build de distribuicao, onedir):
  * `--onefile`: um unico .exe, sem pasta `_internal` ao lado. O usuario
    copia UM arquivo e pronto. Em troca, o boot extrai o bundle num
    temporario (alguns segundos na primeira abertura).
  * `console=False`: duplo-clique NAO abre janela preta de terminal.
    Como nao ha console, os modos `--smoke`/`--checkpoint` precisam ser
    chamados com redirecionamento para arquivo (ver BUILD_RAIZ.bat).
  * `bin/libmpv-2.dll` (100 MB) NAO e empacotado: o player ativo e o
    QtMultimedia (`QMediaPlayer`). O `mpv_bridge`/`mpv_ipc` estao
    inativos porque `python-mpv` nao esta instalado. Se um dia o mpv for
    ligado de verdade, incluir o binario aqui.

========================================================================
FILTRO DO Qt — LISTA NEGRA, NAO LISTA BRANCA (licao cara)
========================================================================
Sem filtro, o PyInstaller arrasta 3108 entradas (QtWebEngine, Qt3D,
QtCharts, QtQuick3D, todos os styles do Controls...) e o onefile vai a
295 MB. Mas a solucao OBVIA — uma lista branca dos modulos usados — NAO
funciona e custou 4 builds:

  * o TOC usa BARRA INVERTIDA (`PySide6\\Qt6Core.dll`). Comparar com
    "PySide6/" sem normalizar nao remove NADA (295 MB intactos);
  * os BINDINGS Python sao `PySide6/QtCore.pyd` — SEM o `6` que existe
    nas DLLs (`Qt6Core.dll`). Filtrar por `Qt6*` apaga os bindings e o
    app morre com ImportError;
  * `VCRUNTIME140.dll` e `MSVCP140.dll` estao em MAIUSCULAS no bundle
    (mas minusculas no disco). Um `startswith` sensivel a caixa os
    descarta e o app morre com
    "libshiboken: could not import module 'PySide6.QtQuick'";
  * `Qt6QuickTemplates2`, `Qt6QuickLayouts` e outras DLLs de
    `QtQuick*` sao dependencias TRANSITIVAS: nao aparecem em nenhum
    `import` e sumiam da lista branca.

Uma lista branca so funciona se for mantida a mao, para sempre, a cada
`import` novo no QML. Nao vale o risco: um esquecimento gera um EXE que
ABRE e depois QUEBRA em runtime.

A lista negra abaixo derruba 16 familias que o app comprovadamente nao
usa (o QML importa apenas QtQuick, Controls, Dialogs, Layouts e
Multimedia) e preserva todo o resto. Resultado: 196 MB, com o app
INTEIRO funcionando — janela, --smoke, --checkpoint e export.

Ao ligar um recurso novo que use uma dessas familias (ex.: QtCharts num
painel de analise), REMOVER a entrada correspondente de MORTO.
"""

from pathlib import Path

REPO = Path(SPECPATH).parent  # SPECPATH ja e o diretorio packaging/

from PyInstaller.utils.hooks import collect_data_files
datas = [(str(REPO / "desktop" / "qml"), "desktop/qml")]
datas += collect_data_files("faster_whisper", includes=["assets/*"])
datas.append((str(REPO / "backend" / "ofm_service.mjs"), "backend"))

# Sem binarios externos: ver a nota sobre libmpv-2.dll no docstring.
binaries = []

# ---------------------------------------------------------------------
# Familias de Qt que o Pemara NAO usa. Conferido com:
#   grep -rhoE "^import Qt[A-Za-z0-9.]*" desktop/qml | sort -u
#     -> QtMultimedia, QtQuick, QtQuick.Controls, QtQuick.Dialogs,
#        QtQuick.Layouts
#   grep -rhoE "from PySide6[.A-Za-z]* import|import PySide6[.A-Za-z]*" \\
#        app desktop engines copilot backend | sort -u
#     -> QtCore, QtGui, QtMultimedia, QtQml
# ---------------------------------------------------------------------
QT_MORTO_DLL = (
    "Qt63D",                  # Qt 3D (nada de 3D no app)
    "Qt6Charts",              # graficos
    "Qt6DataVisualization",   # graficos 3D
    "Qt6Graphs",              # graficos
    "Qt6Quick3D",             # cena 3D
    "Qt6Pdf",                 # leitor de PDF
    "Qt6Location",            # mapas
    "Qt6Positioning",         # geolocalizacao
    "Qt6RemoteObjects",       # IPC entre processos
    "Qt6Scxml",               # maquina de estados SCXML
    "Qt6Sensors",             # sensores de hardware
    "Qt6SpatialAudio",        # audio espacial
    "Qt6StateMachine",        # maquina de estados
    "Qt6Test",                # framework de teste do Qt
    "Qt6TextToSpeech",        # sintese de voz (usamos engine propria)
    "Qt6VirtualKeyboard",     # teclado virtual
    "Qt6WebChannel",          # ponte JS<->QML (site proibido, secao 120)
    "Qt6WebEngine",           # navegador embutido
    "Qt6WebSockets",          # websockets
    "Qt6WebView",             # navegador embutido
    "Qt6Sql",                 # banco (usamos JSON)
    "Qt6ShaderTools",
    "Qt6MultimediaWidgets",
)

# Pastas equivalentes dentro de PySide6/qml/.
QT_MORTO_QML = (
    "QtQuick3D", "QtCharts", "QtGraphs", "Qt3D", "QtWebEngine",
    "QtDataVisualization", "QtLocation", "QtPositioning",
    "QtRemoteObjects", "QtScxml", "QtSensors", "QtSpatialAudio",
    "QtTextToSpeech", "QtTest", "QtWebChannel", "QtWebSockets",
    "QtWebView", "QtVirtualKeyboard", "QtPdf",
)

# Styles do QtQuick.Controls que nao sao usados.
#
# ATENCAO — NAO incluir "Basic" aqui. O `qmldir` de QtQuick.Controls diz:
#     default  import QtQuick.Controls.Basic auto     <- OBRIGATORIO
#     optional import QtQuick.Controls.Fusion auto
#     optional import QtQuick.Controls.FluentWinUI3 auto
# Basic e o style PADRAO do modulo. Sem ele `import QtQuick.Controls`
# falha, o Main.qml inteiro nao carrega, `engine.rootObjects()` volta
# vazio e o app sai com codigo 2 — sem nenhuma mensagem, porque o EXE e
# windowed. Foi exatamente o bug do build "196 MB".
# Os `optional` podem sair: o app fixa Fusion em `desktop/window.py`.
QT_MORTO_STYLES = (
    "FluentWinUI3",   # 854 arquivos, o maior peso morto
    "Material",
    "Universal",
    "Imagine",
    "Windows",
    "designer",       # so para o Qt Designer
)


def _keep_qt(name) -> bool:
    """False apenas para o que esta na LISTA NEGRA. Todo o resto fica.

    Normaliza a barra invertida: o TOC do PyInstaller usa
    `PySide6\\Qt6Core.dll` no Windows.
    """
    norm = str(name).replace("\\", "/")
    if not norm.startswith("PySide6/"):
        return True  # modulos do app, backend, numpy, av, ...

    base = norm.split("/")[-1]

    # DLL da familia morta (Qt6Charts.dll, Qt63DCore.dll, ...)
    if base.startswith(QT_MORTO_DLL):
        return False

    # QML das familias mortas
    for mod in QT_MORTO_QML:
        if f"/qml/{mod}/" in norm:
            return False

    # Styles mortos do Controls
    for st in QT_MORTO_STYLES:
        if f"/qml/QtQuick/Controls/{st}/" in norm:
            return False

    return True


def _keep_entry(entry) -> bool:
    """Filtra DLLs externas incompatíveis que aparecem no PATH do build.

    O runtime local do Codex deixa o ICU 78 do Poppler no PATH. O Qt 6.11.2
    importa a ABI não versionada de `icuuc.dll`; empacotar esse ICU (que só
    exporta símbolos `_78`) faz `PySide6.QtGui` falhar com procedure-not-found.
    O editor não usa Poppler/PDF; deixe o Windows fornecer o ICU compatível.
    """
    nome = str(entry[0]).replace("\\", "/").casefold()
    origem = str(entry[1]).replace("\\", "/").casefold() if len(entry) > 1 else ""
    base = nome.rsplit("/", 1)[-1]
    if "/poppler/" in origem and base in {"icuuc.dll", "icudt78.dll"}:
        return False
    return _keep_qt(entry[0])


hiddenimports = [
    "app.main",
    "app.bootstrap",
    "app.paths",
    "app.recents",
    "app.logging_setup",
    "desktop.window",
    "desktop.local_paths",
    "desktop.theme",
    "desktop.controllers.app_controller",
    "desktop.controllers.project_controller",
    "desktop.controllers.command_controller",
    "desktop.controllers.workspace_controller",
    "desktop.controllers.preview_controller",
    "desktop.controllers.media_controller",
    "desktop.controllers.timeline_controller",
    "desktop.controllers.player_controller",
    "desktop.controllers.export_controller",
    "desktop.controllers.copilot_controller",
    "desktop.controllers.jobs_controller",
    "desktop.controllers.caption_controller",
    "desktop.controllers.audio_controller",
    "desktop.controllers.voice_controller",
    "desktop.controllers.grade_controller",
    "desktop.controllers.settings_controller",
    "engines.player.mpv_bridge",
    "engines.player.mpv_ipc",
    "engines.media.thumbnails",
    "engines.media.waveform",
    "engines.audio.filters",
    "engines.audio.processor",
    "engines.hyperframes.bridge",
    "engines.hyperframes.templates",
    "engines.hyperframes.creative",
    "engines.scene_text.planar",
    "engines.scene_text.overlay",
    "engines.ai.bridge",
    "copilot.tool_router",
    "copilot.task_groups",
    "copilot.autonomous",
    "editor_suite",
    "editor_core.preview_cache",
    "editor_core.content_search_eval",
    "ai_bridge",
    "jev",
    "config",
    "diagnostics",
    "media_tools",
    "providers",
    # P396: adaptador opt-in nao e importado por nenhum controlador enquanto
    # esta desligado; sem hiddenimport o onefile nao o leva no PYZ.
    "media_generation_adapter",
    "provisioning",
    "setup_tools",
    "text_overlay",
    "voice_providers",
    "capcut_handoff",
]

a = Analysis(
    [str(REPO / "app" / "main.py")],
    pathex=[str(REPO), str(REPO / "backend")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Excludes de import Python. NAO removem DLL/plugin nativo — para isso
    # existe o `_keep_qt` abaixo.
    excludes=[
        "tkinter",
        "matplotlib",
        "IPython",
        "notebook",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
        "PySide6.QtDesigner",
        "PySide6.QtSql",
        "PySide6.QtTest",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtTextToSpeech",
        "PySide6.QtHelp",
        "PySide6.QtUiTools",
    ],
    noarchive=False,
)

# Lista negra aplicada as DLLs/plugins nativos (o que derruba os 295 MB).
a.binaries = TOC([e for e in a.binaries if _keep_entry(e)])
a.datas = TOC([e for e in a.datas if _keep_entry(e)])

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PemaraVideoStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,  # windowed: duplo-clique abre a janela, nao um terminal
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
