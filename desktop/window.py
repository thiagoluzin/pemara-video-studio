"""Janela Qt do Pemara Video Studio (Fase 1, secao 88).

Primeira tela: abre sem FastAPI, sem navegador. Instancia
`PemaraEditorSuite` direto (secao 89) e expoe controllers ao QML.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from app.logging_setup import get_logger

DESKTOP_DIR = Path(__file__).resolve().parent
QML_DIR = DESKTOP_DIR / "qml"

# `get_logger("pvs")` devolve o logger `pvs.pvs`, que e o unico ligado ao
# arquivo `logs/pvs.log` (os irmaos tem `propagate = False`; usar
# `logging.getLogger("pvs.desktop")` gravaria so no vazio).
_log = get_logger("pvs")


class AvisosQml:
    """Diagnostico de QML: avisos do motor vao para `logs/pvs.log`.

    Num EXE `console=False` nao existe stderr: se o `Main.qml` falha ao
    carregar, o app apenas sai com codigo 2 e o usuario nao ve motivo
    nenhum (foi o que aconteceu quando o style `Basic` do
    QtQuick.Controls ficou de fora do bundle). Por isso os avisos do
    motor sao registrados aqui.

    `silenciar()` corta o ruido do ENCERRAMENTO. Ao fechar a janela o Qt
    libera as propriedades de contexto ANTES de destruir os itens, entao
    toda binding reavalia contra `null` e o motor despeja ~76
    `TypeError: Cannot read property 'x' of null` em 8 ms — sem nada de
    errado. Medido no EXE: com a janela aberta, 0 linhas; ao fechar, 76.
    Como o log e o unico canal de diagnostico, esses 76 ERRORs falsos por
    execucao escondem o erro de verdade. Tudo o que aconteceu com a
    janela aberta ja foi registrado antes daqui.
    """

    def __init__(self, log) -> None:
        self._log = log
        self.desmontando = False

    def silenciar(self) -> None:
        """Ligado em `aboutToQuit`: a partir daqui e so desmonte."""
        self.desmontando = True

    def ao_avisar(self, warnings) -> None:
        if self.desmontando:
            return
        for warning in warnings:
            self._log.error("QML: %s", warning.toString())

    def ao_falhar(self, obj) -> None:
        if self.desmontando:
            return
        if obj is not None:
            self._log.error("QML: objeto nao pode ser criado: %s", obj.toString())


def run_desktop(data_root=None, *, on_ready=None) -> int:
    """Sobe `Main.qml` e bloqueia ate fechar. Retorna o exit code do Qt."""
    from app.bootstrap import create_suite, shutdown_suite

    backend = DESKTOP_DIR.parent / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from desktop.controllers.app_controller import AppController
    from desktop.controllers.audio_controller import AudioController
    from desktop.controllers.caption_controller import CaptionController
    from desktop.controllers.copilot_controller import CopilotController
    from desktop.controllers.export_controller import ExportController
    from desktop.controllers.grade_controller import GradeController
    from desktop.controllers.jobs_controller import JobsController
    from desktop.controllers.media_controller import MediaController
    from desktop.controllers.multicam_controller import MulticamController
    from desktop.controllers.player_controller import PlayerController
    from desktop.controllers.project_controller import ProjectController
    from desktop.controllers.settings_controller import SettingsController
    from desktop.controllers.status_bar_controller import StatusBarController
    from desktop.controllers.timeline_controller import TimelineController
    from desktop.controllers.voice_controller import VoiceController

    from PySide6.QtQuickControls2 import QQuickStyle

    app = QGuiApplication.instance() or QGuiApplication([])
    app.setApplicationName("Pemara Video Studio")
    app.setOrganizationName("Pemara")
    # Fusion: o style nativo (Windows) barra `background` customizado nos
    # controles — sem isto todo Frame/Rectangle de painel gera warning.
    QQuickStyle.setStyle("Fusion")

    # Paleta escura da marca (mesma do frontend web). Tem de vir DEPOIS do
    # style e ANTES de qualquer QML: o Fusion le a paleta na criacao de cada
    # controle. Isto resolve ComboBox, Slider, TextField, ScrollBar, CheckBox
    # e ToolTip de uma vez, sem QML nenhum.
    from desktop.theme import build_palette

    app.setPalette(build_palette())

    suite = create_suite(data_root)
    from app.paths import editor_data_root as _data_root

    resolved_root = Path(data_root).expanduser() if data_root else _data_root()
    projects = ProjectController(suite)
    app.aboutToQuit.connect(projects.shutdown)
    media = MediaController(suite)
    app.aboutToQuit.connect(media.relink.shutdown)
    app.aboutToQuit.connect(media.shutdown)
    player = PlayerController()
    player.bindSuite(suite)
    app.aboutToQuit.connect(player.preview.shutdown)
    # A previa precisa sair de um `assetId` para um arquivo em disco; quem
    # sabe fazer isso e o MediaController (usa o proxy 720p quando existe).
    player.bindAssetResolver(media.playablePath)
    timeline = TimelineController(suite)
    timeline.bindSourcePlayer(player)
    def finish_sequence_edits(target):
        player.pauseSequence()
        return timeline.prepareSequenceSwitch(target)
    projects.bindSequenceSwitchHandler(finish_sequence_edits)
    app.aboutToQuit.connect(timeline.sourceFrames.shutdown)
    app.aboutToQuit.connect(timeline.autoReframe.cancel)
    app.aboutToQuit.connect(timeline.motion.cancel)
    export = ExportController(suite)
    export.bindTimeline(timeline)
    copilot = CopilotController(suite)
    settings = SettingsController()
    jobs = JobsController(suite)
    jobs.assistantJobSelected.connect(copilot.attachReplay)
    captions = CaptionController(suite)
    audio = AudioController(suite)
    voice = VoiceController(suite)
    app.aboutToQuit.connect(voice.shutdown)
    app.aboutToQuit.connect(media.contentSearch.shutdown)
    gradectrl = GradeController(suite)
    app.aboutToQuit.connect(gradectrl.shutdown)
    gradectrl.editApplied.connect(timeline.refresh)
    timeline.timelineChanged.connect(gradectrl.refresh)
    multicam = MulticamController(suite)
    app.aboutToQuit.connect(multicam.shutdown)
    appctl = AppController(suite, resolved_root)
    statusbar = StatusBarController(suite)

    engine = QQmlApplicationEngine()

    avisos = AvisosQml(_log)
    engine.warnings.connect(avisos.ao_avisar)
    engine.objectCreationFailed.connect(avisos.ao_falhar)
    app.aboutToQuit.connect(avisos.silenciar)

    engine.rootContext().setContextProperty("projectController", projects)
    engine.rootContext().setContextProperty("mediaController", media)
    engine.rootContext().setContextProperty("playerController", player)
    engine.rootContext().setContextProperty("timelineController", timeline)
    engine.rootContext().setContextProperty("exportController", export)
    engine.rootContext().setContextProperty("copilotController", copilot)
    engine.rootContext().setContextProperty("settingsController", settings)
    engine.rootContext().setContextProperty("jobsController", jobs)
    engine.rootContext().setContextProperty("captionController", captions)
    engine.rootContext().setContextProperty("audioController", audio)
    engine.rootContext().setContextProperty("voiceController", voice)
    engine.rootContext().setContextProperty("gradeController", gradectrl)
    engine.rootContext().setContextProperty("multicamController", multicam)
    engine.rootContext().setContextProperty("appController", appctl)
    # Item 412: barra de estado (fps/resolucao/proxy/GPU/cache).
    engine.rootContext().setContextProperty("statusBarController", statusbar)
    main_qml = QML_DIR / "Main.qml"
    if not main_qml.is_file():
        _log.error("QML: Main.qml nao encontrado em %s", QML_DIR)
        shutdown_suite(suite)
        return 2
    engine.load(str(main_qml))
    if not engine.rootObjects():
        _log.error(
            "QML: Main.qml nao criou nenhum objeto raiz (import quebrado? "
            "plugin ausente?). Veja os avisos 'QML:' acima."
        )
        shutdown_suite(suite)
        return 2
    if on_ready is not None:
        QTimer.singleShot(0,lambda:on_ready(suite,engine,app))
    try:
        code = app.exec()
    finally:
        # O contexto QML referencia os controllers abaixo. Destruir o motor
        # antes de liberar esses objetos evita bindings em objetos nulos no
        # fechamento, inclusive no EXE sem console.
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.DeferredDelete)
    try:
        appctl.markCleanShutdown()
    except Exception:
        pass
    shutdown_suite(suite)
    return int(code)
