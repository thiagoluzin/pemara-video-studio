# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller do Pemara Video Studio (desktop nativo).

Uso: .venv\\Scripts\\pyinstaller packaging/pvs.spec
Saida: dist/PemaraVideoStudio/PemaraVideoStudio.exe

FFmpeg/FFprobe e mpv.exe NAO vao no bundle (grandes, GPL): o app usa os
do PATH/bin na maquina. libmpv-2.dll vai (diagnostico/transporte).
Modelos Whisper/LLM baixam sob demanda (provisioning).
"""

import os
from pathlib import Path

REPO = Path(SPECPATH).parent  # SPECPATH ja e o diretorio packaging/

datas = [(str(REPO / "desktop" / "qml"), "desktop/qml")]
datas.append((str(REPO / "backend" / "ofm_service.mjs"), "backend"))
binaries = []
libmpv = REPO / "bin" / "libmpv-2.dll"
if libmpv.is_file():
    binaries.append((str(libmpv), "bin"))

hiddenimports = [
    "app.main",
    "app.bootstrap",
    "app.paths",
    "app.recents",
    "app.logging_setup",
    "desktop.window",
    "desktop.controllers.app_controller",
    "desktop.controllers.project_controller",
    "desktop.controllers.media_controller",
    "desktop.controllers.timeline_controller",
    "desktop.controllers.player_controller",
    "desktop.controllers.export_controller",
    "desktop.controllers.copilot_controller",
    "desktop.controllers.jobs_controller",
    "desktop.controllers.caption_controller",
    "desktop.controllers.audio_controller",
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
    "ai_bridge",
    "config",
    "diagnostics",
    "media_tools",
    "providers",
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
    excludes=["tkinter", "matplotlib", "IPython", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PemaraVideoStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # windowed: duplo-clique nao abre console (modo entrega)
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="PemaraVideoStudio",
)
