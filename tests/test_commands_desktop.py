"""Comandos, atalhos e painéis exercitados na janela QML real."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QLocale, QMetaObject, QObject, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtMultimedia import QVideoFrame  # noqa: E402

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.app_controller import AppController  # noqa: E402
from desktop.controllers.audio_controller import AudioController  # noqa: E402
from desktop.controllers.caption_controller import CaptionController  # noqa: E402
from desktop.controllers.command_controller import CommandController, SUPPORTED  # noqa: E402
from desktop.controllers.copilot_controller import CopilotController  # noqa: E402
from desktop.controllers.export_controller import ExportController  # noqa: E402
from desktop.controllers.grade_controller import GradeController  # noqa: E402
from desktop.controllers.jobs_controller import JobsController  # noqa: E402
from desktop.controllers.media_controller import MediaController  # noqa: E402
from desktop.controllers.multicam_controller import MulticamController  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from desktop.controllers.project_controller import ProjectController  # noqa: E402
from desktop.controllers.settings_controller import SettingsController  # noqa: E402
from desktop.controllers.status_bar_controller import StatusBarController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from desktop.controllers.workspace_controller import DEFAULT_GEOMETRY, WorkspaceController  # noqa: E402
from desktop.controllers.voice_controller import VoiceController  # noqa: E402
from editor_suite import ProjectCreate, ShortcutPatch  # noqa: E402


@pytest.fixture()
def stage(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    config.CONFIG_PATH.write_text(json.dumps({"ai": {"mode": "none"}}), encoding="utf-8")
    app = QGuiApplication.instance() or QGuiApplication([])
    QQuickStyle.setStyle("Fusion")
    suite = create_suite(tmp_path / "editor_suite")
    controllers = {name + "Controller": cls(suite) for name, cls in {
        "project": ProjectController, "timeline": TimelineController, "media": MediaController,
        "export": ExportController, "copilot": CopilotController, "grade": GradeController,
        "jobs": JobsController, "caption": CaptionController, "audio": AudioController,
        "multicam": MulticamController, "statusBar": StatusBarController,
        "voice": VoiceController,
    }.items()}
    controllers.update(playerController=PlayerController(), settingsController=SettingsController(),
                       appController=AppController(suite, suite.root))
    controllers["playerController"].bindSuite(suite)
    engine = QQmlApplicationEngine()
    warnings = []
    engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))
    for name, ctl in controllers.items():
        engine.rootContext().setContextProperty(name, ctl)
    engine.load(str(ROOT / "desktop/qml/Main.qml"))
    assert engine.rootObjects(), warnings
    win = engine.rootObjects()[0]
    # QML creates this AudioOutput in C++; the Python setter monkeypatch is
    # insufficient. Silence the actual object before any raw Source playback.
    source_player = win.findChild(QObject, 'sourceMediaPlayer')
    source_audio = source_player.property('audioOutput')
    assert source_audio.setProperty('volume', 0.0)
    assert source_audio.setProperty('muted', True)
    assert source_audio.property('volume') == 0.0
    multicam_player = win.findChild(QObject, "multicamMediaPlayer")
    multicam_audio = multicam_player.property("audioOutput")
    multicam_audio.setProperty("volume", 0.0)
    multicam_audio.setProperty("muted", True)
    assert multicam_audio.property("volume") == 0.0
    win.requestActivate()
    QTest.qWait(100)
    data = {"app": app, "suite": suite, "engine": engine, "win": win, "warnings": warnings,
            **controllers}
    evaluate(data, "setupWizard.close()")
    yield data
    controllers['multicamController'].shutdown()
    controllers['mediaController'].shutdown()
    controllers['projectController'].shutdown()
    win.close()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    controllers["playerController"].preview.shutdown()
    controllers["playerController"].pauseSequence()
    shutdown_suite(suite)


def evaluate(stage, source):
    expression = QQmlExpression(QQmlEngine.contextForObject(stage["win"]), stage["win"], source)
    value = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return value[0] if isinstance(value, tuple) else value


def key(stage, value, modifiers=Qt.NoModifier):
    QTest.keyClick(stage["win"], value, modifiers)
    QTest.qWait(30)


def project(stage):
    pid = stage["suite"].create_project(ProjectCreate(name="Comandos"))["projectId"]
    stage["projectController"].openProject(pid)
    assert stage["statusBarController"].resolution == "1920x1080"
    assert stage["statusBarController"].fps == "30 fps"
    ctl = stage["timelineController"]
    assert ctl.addTextClip("Texto para editar", 0, 8)
    clips = [c for track in ctl.tracks for c in track["clips"]]
    ctl.selectClip(clips[0]["clipId"])
    evaluate(stage, "contentItem.forceActiveFocus()")
    return ctl


def _click_project_button(stage, name):
    button = stage['win'].findChild(QObject, name)
    assert button and button.property('visible') and button.property('enabled')
    QTest.qWait(20)
    center = button.mapToScene(QPoint(round(button.width()/2), round(button.height()/2))).toPoint()
    assert 0 <= center.x() < stage['win'].width() and 0 <= center.y() < stage['win'].height()
    QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.NoModifier, center)
    QTest.qWait(20)


def test_duplicate_dialog_cancel_preserves_project_and_history(stage):
    ctl = project(stage)
    pid = stage['projectController'].currentProjectId
    path = stage['suite']._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    _click_project_button(stage, 'btnDuplicarProjeto')
    dialog = stage['win'].findChild(QObject, 'duplicateProjectDialog')
    assert dialog.property('visible') and evaluate(stage, 'dialogoAberto')
    key(stage, Qt.Key_Delete)
    assert count(ctl) == 1 and ctl.historyIndex == history
    _click_project_button(stage, 'cancelDuplicateProject')
    assert not dialog.property('visible')
    assert path.read_bytes() == before
    assert stage['suite'].list_projects(1, 100)['pagination']['totalItems'] == 1
    assert not stage['warnings']


def test_duplicate_button_opens_independent_project_and_refreshes_timeline(stage):
    ctl = project(stage)
    projects = stage['projectController']
    original_id = projects.currentProjectId
    before = stage['suite']._project_path(original_id).read_bytes()
    _click_project_button(stage, 'btnDuplicarProjeto')
    dialog = stage['win'].findChild(QObject, 'duplicateProjectDialog')
    for name in ('cancelDuplicateProject', 'confirmDuplicateProject'):
        button = stage['win'].findChild(QObject, name)
        point = button.mapToScene(QPoint(0, 0))
        assert button.width() > 0 and button.height() > 0
        assert 0 <= point.x() < stage['win'].width() and point.y() + button.height() <= stage['win'].height()
    _click_project_button(stage, 'confirmDuplicateProject')
    for _ in range(300):
        QTest.qWait(10)
        if not projects.duplicationActive:
            break
    assert not projects.duplicationActive and not dialog.property('visible')
    assert projects.currentProjectId != original_id
    assert count(ctl) == 1 and ctl.duration == pytest.approx(8)
    assert stage['suite']._project_path(original_id).read_bytes() == before
    assert projects.recentProjects[0]['projectId'] == projects.currentProjectId
    assert not stage['warnings']


def test_project_delete_requires_exact_name_and_cancel_keeps_bytes(stage):
    project(stage)
    ctl = stage['projectController']
    pid = ctl.currentProjectId
    path = stage['suite']._project_path(pid)
    before = path.read_bytes()
    _click_project_button(stage, 'btnExcluirProjeto')
    assert not evaluate(stage, 'deleteProjectDialog.canConfirm')
    assert evaluate(stage, 'deleteProjectDialog.confirmDelete()') is False
    field = stage['win'].findChild(QObject, 'confirmarExclusaoCampo')
    field.setProperty('text', 'Outro nome')
    assert not evaluate(stage, 'deleteProjectDialog.canConfirm')
    _click_project_button(stage, 'cancelarExclusaoProjeto')
    assert path.read_bytes() == before and ctl.currentProjectId == pid
    _click_project_button(stage, 'btnExcluirProjeto')
    field.setProperty('text', stage['suite'].get_project(pid)['name'])
    assert evaluate(stage, 'deleteProjectDialog.canConfirm')
    _click_project_button(stage, 'confirmarExclusaoProjeto')
    assert not path.exists() and ctl.currentProjectId == ''
    assert ctl.recentProjects == []
    assert stage['timelineController'].duration == 0
    assert not stage['warnings']


def test_erro_no_registro_de_sessao_aparece_ao_abrir_projeto(stage, monkeypatch):
    import errno
    import desktop.controllers.app_controller as lifecycle

    pid = stage["suite"].create_project(ProjectCreate(name="Falha de sessão"))["projectId"]

    def full(*args):
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(lifecycle, "_write_session", full)
    stage["projectController"].openProject(pid)
    assert stage["projectController"].currentProjectId == pid
    assert "espaço" in stage["win"].property("lastError")
    assert not stage["warnings"]


def saved_version_choice(stage):
    project(stage)
    assert stage['timelineController'].addTextClip('Edição posterior', 8, 4)
    controller = stage['projectController']
    button = stage['win'].findChild(QObject, 'btnVersoesProjeto')
    assert button.property('visible') and button.property('enabled')
    button.clicked.emit()
    dialog = stage['win'].findChild(QObject, 'projectVersionsDialog')
    assert dialog.property('visible')
    rows = controller.versions['items']
    earlier = next(row for row in rows if row['clipCount'] == 1)
    selector = stage['win'].findChild(QObject, 'savedVersionSelector')
    index = next(i for i, row in enumerate(rows) if row['revision'] == earlier['revision'])
    selector.setProperty('currentIndex', index)
    selector.activated.emit(index)
    QCoreApplication.processEvents()
    assert dialog.property('canRestore')
    return controller.currentProjectId, dialog, earlier


def test_missing_media_tools_have_help_and_do_not_block_projects(stage, tmp_path):
    suite = stage['suite']
    suite.ffmpeg, suite.ffprobe = str(tmp_path / 'absent-ffmpeg.exe'), str(tmp_path / 'absent-ffprobe.exe')
    appctl = stage['appController']
    for _ in range(100):
        if not appctl.mediaDependencies['checking']:
            break
        QTest.qWait(10)
    assert appctl.refreshMediaDependencies()
    QCoreApplication.processEvents()
    assert not appctl.mediaDependencies['ready']
    assert stage['win'].findChild(QObject, 'mediaDependenciesBanner').property('visible')
    project(stage)
    pid = stage['projectController'].currentProjectId
    path = suite._project_path(pid)
    original = path.read_bytes()
    stage['win'].findChild(QObject, 'showMediaDependencies').clicked.emit()
    dialog = stage['win'].findChild(QObject, 'mediaDependenciesDialog')
    assert dialog.property('visible') and stage['win'].property('dialogoAberto')
    from PySide6.QtCore import QPointF
    QTest.qWait(20)
    content = dialog.property('contentItem')
    for name in ('openFFmpegDownloads','refreshMediaDependencies','closeMediaDependencies'):
        item = stage['win'].findChild(QObject,name)
        point = item.mapToItem(content,QPointF(0,0))
        assert item.width() > 0 and item.height() > 0
        assert point.x() >= -1 and point.y() >= -1
        assert point.x() + item.width() <= content.width() + 1
        assert point.y() + item.height() <= content.height() + 1
    stage['win'].findChild(QObject, 'closeMediaDependencies').clicked.emit()
    assert not dialog.property('visible')
    assert path.read_bytes() == original
    assert not stage['warnings']


def test_saved_versions_command_requires_project(stage):
    assert 'view.project_versions' in SUPPORTED
    assert not evaluate(stage, "executeCommand('view.project_versions')")
    assert 'Abra um projeto' in stage['win'].property('lastError')
    assert not stage['win'].findChild(QObject, 'projectVersionsDialog').property('visible')


def test_saved_versions_review_cancel_preserves_files_and_undo(stage):
    pid, dialog, _ = saved_version_choice(stage)
    path = stage['suite']._project_path(pid)
    original = path.read_bytes()
    stack = stage['timelineController'].historyIndex
    assert not dialog.property('reviewing')
    assert not stage['win'].findChild(QObject, 'confirmRestoreSavedVersion').property('visible')
    stage['win'].findChild(QObject, 'reviewSavedVersion').clicked.emit()
    assert dialog.property('reviewing')
    from PySide6.QtCore import QPointF
    content = dialog.property('contentItem')
    for name in ('savedVersionSelector', 'refreshSavedVersions', 'cancelSavedVersions', 'confirmRestoreSavedVersion'):
        item = stage['win'].findChild(QObject, name)
        position = item.mapToItem(content, QPointF(0, 0))
        assert item.width() > 0 and item.height() > 0
        assert position.x() >= -1 and position.y() >= -1
        assert position.x() + item.width() <= content.width() + 1
        assert position.y() + item.height() <= content.height() + 1
    assert path.read_bytes() == original
    assert stage['win'].property('dialogoAberto')
    stage['win'].findChild(QObject, 'cancelSavedVersions').clicked.emit()
    assert not dialog.property('visible')
    assert path.read_bytes() == original
    assert not (path.parent / 'recovery').exists()
    assert stage['timelineController'].historyIndex == stack
    assert not stage['warnings']


def test_saved_version_confirm_restores_models_and_preserves_original(stage):
    pid, dialog, _ = saved_version_choice(stage)
    path = stage['suite']._project_path(pid)
    original = path.read_bytes()
    stage['win'].findChild(QObject, 'reviewSavedVersion').clicked.emit()
    stage['win'].findChild(QObject, 'confirmRestoreSavedVersion').clicked.emit()
    QCoreApplication.processEvents()
    assert not dialog.property('visible')
    assert len(stage['suite'].get_project(pid)['clips']) == 1
    assert stage['timelineController'].duration == 8
    assert stage['timelineController'].historyIndex == 0
    archive = list((path.parent / 'recovery').glob('project-before-restore-*.json'))
    assert len(archive) == 1 and archive[0].read_bytes() == original
    assert not stage['warnings']


@pytest.mark.parametrize('changed', ['project', 'backup'])
def test_saved_version_stale_confirmation_does_not_overwrite(stage, changed):
    from editor_suite import ProjectPatch
    pid, dialog, earlier = saved_version_choice(stage)
    suite = stage['suite']
    path = suite._project_path(pid)
    stage['win'].findChild(QObject, 'reviewSavedVersion').clicked.emit()
    if changed == 'project':
        revision = suite.get_project(pid)['revision']
        suite.patch_project(pid, ProjectPatch(expectedRevision=revision, name='Mudou em outra tela'))
    else:
        backup = suite._history_dir(pid) / f"r{earlier['revision']:06d}.json"
        data = json.loads(backup.read_bytes())
        data['name'] = 'Versão mudou fora da janela'
        backup.write_text(json.dumps(data), encoding='utf-8')
    original = path.read_bytes()
    stack = stage['timelineController'].historyIndex
    stage['win'].findChild(QObject, 'confirmRestoreSavedVersion').clicked.emit()
    QCoreApplication.processEvents()
    assert dialog.property('visible')
    assert path.read_bytes() == original
    assert not (path.parent / 'recovery').exists()
    assert stage['timelineController'].historyIndex == stack
    assert stage['projectController'].versions['error']
    assert not stage['warnings']


@pytest.mark.parametrize('has_backup',[True,False])
def test_projeto_invalido_oferece_reparo_sem_escrever(stage,has_backup):
    from editor_suite import ProjectPatch
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Recuperação na janela'))['projectId']
    if has_backup:
        suite.patch_project(pid,ProjectPatch(expectedRevision=1,name='Última versão válida'))
    path = suite.projects_root/pid/'project.json'
    original = b'{"salvamento_interrompido":'
    path.write_bytes(original)
    ctl = stage['projectController']
    assert not ctl.openProject(pid)
    QTest.qWait(30)
    assert evaluate(stage,'projectRepairDialog.visible')
    assert ctl.repair['available'] is has_backup
    from PySide6.QtCore import QPointF
    dialog = stage['win'].findChild(QObject,'projectRepairDialog')
    content = dialog.property('contentItem')
    for name in ('cancelProjectRepair','restoreProjectBackup','repairCandidateDetails','repairDisclosure'):
        button = stage['win'].findChild(QObject,name)
        if not button.property('visible'):
            continue
        position = button.mapToItem(content,QPointF(0,0))
        assert position.x() >= -1 and position.y() >= -1
        assert position.x() + button.width() <= content.width() + 1
        assert position.y() + button.height() <= content.height() + 1
    assert path.read_bytes() == original
    assert not (path.parent/'recovery').exists()
    # Cancelar/fechar mantém o arquivo e desbloqueia as ações da janela.
    evaluate(stage,'projectRepairDialog.close()')
    QTest.qWait(30)
    assert not evaluate(stage,'projectRepairDialog.visible')
    assert not ctl.repair
    assert path.read_bytes() == original
    assert not stage['warnings']


def test_botao_restaurar_abre_timeline_e_preserva_original(stage):
    ctl = project(stage)
    suite = stage['suite']
    pid = stage['projectController'].currentProjectId
    before = suite.get_edit_state(pid)
    path = suite.projects_root/pid/'project.json'
    original = b'{"arquivo_invalido":'
    path.write_bytes(original)
    stage['projectController'].closeProject()
    assert not stage['projectController'].openProject(pid)
    QTest.qWait(30)
    assert evaluate(stage,'projectRepairDialog.visible')
    button = stage['win'].findChild(QObject,'restoreProjectBackup')
    assert button is not None
    button.clicked.emit()
    QTest.qWait(30)
    assert not evaluate(stage,'projectRepairDialog.visible')
    assert stage['projectController'].currentProjectId == pid
    clips = [c for t in ctl.tracks for c in t['clips']]
    assert len(clips) == 1 and clips[0]['clipId'] == before['clips'][0]['clipId']
    assert not ctl.historyItems[1:]
    assert len(list((path.parent/'recovery').glob('*.json'))) == 1
    assert next((path.parent/'recovery').glob('*.json')).read_bytes() == original
    assert not stage['warnings']


def test_falha_de_reparo_continua_visivel_e_permite_repetir(stage,monkeypatch):
    from editor_suite import ProjectPatch
    import editor_core.project_recovery as recovery
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Repetir restauração'))['projectId']
    suite.patch_project(pid,ProjectPatch(expectedRevision=1,name='Versão válida'))
    path = suite.projects_root/pid/'project.json'
    path.write_bytes(b'{')
    ctl = stage['projectController']
    assert not ctl.openProject(pid)
    with monkeypatch.context() as patch:
        def failed(*args): raise PermissionError('Sem permissão de gravação')
        patch.setattr(recovery,'_atomic_json',failed)
        assert not ctl.restoreDamagedProject()
    assert evaluate(stage,'projectRepairDialog.visible')
    assert 'permissão' in ctl.repair['error']
    assert path.read_bytes() == b'{'
    assert ctl.restoreDamagedProject()
    evaluate(stage,'projectRepairDialog.close()')
    assert suite.get_project(pid)['name'] == 'Versão válida'
    assert not stage['warnings']


def test_nested_buttons_create_flatten_and_restore_child_with_undo(stage):
    ctl = project(stage)
    suite = stage["suite"]
    pid = stage["projectController"].currentProjectId
    original = suite.get_edit_state(pid)
    nest = stage["win"].findChild(QObject, "nestSelected")
    flatten = stage["win"].findChild(QObject, "flattenSelected")
    assert nest is not None and nest.property("enabled")
    assert flatten is not None and not flatten.property("enabled")
    QTest.mouseClick(stage["win"], Qt.LeftButton, Qt.NoModifier,
                     nest.mapToScene(QPoint(round(nest.width()/2), round(nest.height()/2))).toPoint())
    QTest.qWait(40)
    nested = suite.get_edit_state(pid)
    assert len(nested["sequenceState"]["sequences"]) == 2
    assert len(nested["clips"]) == 1
    assert nested["clips"][0]["sequenceId"]
    assert ctl.clipInfo(ctl.selectedClipId)["sequenceId"] == nested["clips"][0]["sequenceId"]
    assert flatten.property("enabled")
    assert len(stage["projectController"].sequences) == 2
    assert ctl.undoLast()["ok"]
    restored = suite.get_edit_state(pid)["sequenceState"]
    def differences(a, b, path=""):
        if isinstance(a, dict) and isinstance(b, dict):
            return [v for k in a.keys() | b.keys() for v in differences(a.get(k), b.get(k), path+"/"+str(k))]
        if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            return [v for i, (x, y) in enumerate(zip(a, b, strict=True)) for v in differences(x, y, path+"/"+str(i))]
        return [] if a == b else [(path, a, b)]
    assert not differences(restored, original["sequenceState"]), differences(restored, original["sequenceState"])
    assert ctl.redoLast()["ok"]
    assert suite.get_edit_state(pid)["sequenceState"] == nested["sequenceState"]
    ctl.selectClip(nested["clips"][0]["clipId"])
    QTest.qWait(30)
    QTest.mouseClick(stage["win"], Qt.LeftButton, Qt.NoModifier,
                     flatten.mapToScene(QPoint(round(flatten.width()/2), round(flatten.height()/2))).toPoint())
    QTest.qWait(40)
    assert len(suite.get_edit_state(pid)["sequenceState"]["sequences"]) == 1
    assert not suite.get_project(pid)["clips"][0].get("sequenceId")
    assert ctl.undoLast()["ok"]
    assert suite.get_edit_state(pid)["sequenceState"] == nested["sequenceState"]
    assert ctl.redoLast()["ok"]
    assert len(suite.get_edit_state(pid)["sequenceState"]["sequences"]) == 1
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("locale_name", ["pt_BR", "en_US"])
def test_inherited_composition_controls_in_qml_restore_history(stage, monkeypatch, locale_name):
    target = os.environ.get("PVS_UI_EVIDENCE")
    if target:
        monkeypatch.setenv("PVS_UI_EVIDENCE", str(Path(target)/locale_name))
    ctl = project(stage)
    suite = stage["suite"]
    pid = stage["projectController"].currentProjectId
    assert ctl.nestSelected()
    assert ctl.addEffect(ctl.selectedClipId, "brightness", .3)
    assert ctl.flattenSelected()
    member = suite.get_project(pid)["clips"][0]
    ctl.selectClip(member["clipId"])
    QTest.qWait(40)
    composition = ctl.compositionGroup(member["clipId"])
    gid = composition["groupId"]
    effect_id = composition["effects"][0]["id"]
    panel = stage["win"].findChild(QObject, "inheritedCompositionPanel")
    assert panel.property("visible")
    scroll = stage["win"].findChild(QObject, "inspectorScroll")

    def visual(name):
        pending = [stage["win"].contentItem()]
        while pending:
            item = pending.pop()
            if item.objectName() == name:
                return item
            pending.extend(item.childItems())
        raise AssertionError(name)

    def click(name):
        QTest.qWait(50)  # Reavaliar os delegates apos desfazer/refazer.
        item = visual(name)
        flick = scroll.property("contentItem")
        dy = item.mapToScene(QPoint(0, 0)).y()-scroll.mapToScene(QPoint(0, 0)).y()
        flick.setProperty("contentY", max(0, flick.property("contentY")+dy-12))
        QTest.qWait(30)
        item = visual(name)
        before = suite.get_project(pid)["revision"]
        position = item.mapToScene(QPoint(round(item.width()/2), round(item.height()/2))).toPoint()
        print("qml_click", name, position, item.width(), item.height(), item.property("checked"))
        target = os.environ.get("PVS_UI_EVIDENCE")
        if target:
            output = Path(target)
            output.mkdir(parents=True, exist_ok=True)
            stage["win"].grabWindow().save(str(output/(name+"_before.png")))
        QTest.mouseClick(stage["win"], Qt.LeftButton, Qt.NoModifier,
                         position)
        QTest.qWait(30)
        print("qml_after", name, before, suite.get_project(pid)["revision"], ctl.stackFor("composition", gid))

    click("compositionMuted")
    assert suite._load_project(pid)["compositionGroups"][0]["parent"]["muted"]
    assert ctl.undoLast()["ok"]
    assert not ctl.compositionGroup(member["clipId"])["muted"]
    assert ctl.redoLast()["ok"]
    assert ctl.compositionGroup(member["clipId"])["muted"]
    click("compositionEffectEnabled_"+effect_id)
    assert not ctl.stackFor("composition", gid)[0].get("enabled", True)
    assert ctl.undoLast()["ok"]
    assert ctl.stackFor("composition", gid)[0].get("enabled", True)
    click("compositionEffectRemove_"+effect_id)
    assert ctl.stackFor("composition", gid) == []
    assert ctl.undoLast()["ok"]
    assert len(ctl.stackFor("composition", gid)) == 1
    QTest.qWait(50)
    volume = visual("compositionVolume")
    volume.forceActiveFocus()
    key(stage, Qt.Key_Right)
    assert ctl.compositionGroup(member["clipId"])["volume"] > 1
    assert ctl.undoLast()["ok"]
    assert ctl.compositionGroup(member["clipId"])["volume"] == 1
    visual("compositionStart").setProperty("locale", QLocale(locale_name))
    click("compositionStart")
    key(stage, Qt.Key_Up)
    assert ctl.compositionGroup(member["clipId"])["timelineStart"] == pytest.approx(.1)
    start_input = visual("compositionStart").property("contentItem")
    start_input.forceActiveFocus()
    key(stage, Qt.Key_A, Qt.ControlModifier)
    key(stage, Qt.Key_1)
    locale = visual("compositionStart").property("locale")
    key(stage, Qt.Key_Comma if locale.decimalPoint() == "," else Qt.Key_Period)
    key(stage, Qt.Key_2)
    key(stage, Qt.Key_0)
    key(stage, Qt.Key_0)
    key(stage, Qt.Key_Return)
    assert ctl.compositionGroup(member["clipId"])["timelineStart"] == pytest.approx(1.2)
    assert suite.get_project(pid)["clips"][0]["timelineStart"] == pytest.approx(1.2)
    assert ctl.undoLast()["ok"]
    assert suite.get_project(pid)["clips"][0]["timelineStart"] == pytest.approx(.1)
    assert ctl.undoLast()["ok"]
    assert ctl.compositionGroup(member["clipId"])["timelineStart"] == 0
    assert ctl.redoLast()["ok"]
    assert ctl.compositionGroup(member["clipId"])["timelineStart"] == pytest.approx(.1)
    assert suite.get_project(pid)["clips"][0]["text"] == member["text"]
    assert not stage["warnings"], stage["warnings"]
    target = os.environ.get("PVS_UI_EVIDENCE")
    if target:
        output = Path(target)
        output.mkdir(parents=True, exist_ok=True)
        assert stage["win"].grabWindow().save(str(output/"inherited_composition.png"))


def test_sync_lock_button_click_keyboard_undo_and_multiselect_ripple(stage):
    def button_for(lane):
        pending = [stage["win"].contentItem()]
        while pending:
            item = pending.pop()
            if item.objectName() == "trackSyncLock_" + lane:
                return item
            pending.extend(item.childItems())
        raise AssertionError("Controle de Sync Lock ausente da arvore visual")

    ctl = project(stage)
    suite = stage["suite"]
    pid = stage["projectController"].currentProjectId
    original_order = [t["trackId"] for t in ctl.tracks]
    QTest.qWait(50)
    button = button_for("voice")
    assert button is not None and not button.property("checked")
    scroll = stage["win"].findChild(QObject, "timelineScroll")
    flickable = scroll.property("contentItem")
    button_y = button.mapToScene(QPoint(0, 0)).y()
    viewport_y = scroll.mapToScene(QPoint(0, 0)).y()
    flickable.setProperty("contentY", button_y - viewport_y - 8)
    QTest.qWait(30)
    center = button.mapToScene(QPoint(9, 8)).toPoint()
    QTest.mouseClick(stage["win"], Qt.LeftButton, Qt.NoModifier, center)
    QTest.qWait(30)
    button = button_for("voice")
    assert button.property("checked")
    assert button.property("activeFocus")
    assert [t["trackId"] for t in ctl.tracks] == original_order
    assert next(t for t in suite.get_project(pid)["tracks"] if t["trackId"] == "voice")["syncLock"]
    assert ctl.undoLast()["ok"]
    QTest.qWait(30)
    button = button_for("voice")
    assert not button.property("checked")
    # Nenhum forceActiveFocus: o próprio clique deve sobreviver ao refresh.
    assert button.property("activeFocus")
    key(stage, Qt.Key_Space)
    assert next(t for t in suite.get_project(pid)["tracks"] if t["trackId"] == "voice")["syncLock"]
    assert button.property("activeFocus")
    key(stage, Qt.Key_Space)
    assert not next(t for t in suite.get_project(pid)["tracks"] if t["trackId"] == "voice")["syncLock"]
    assert not stage["playerController"].sequencePlaying
    assert ctl.addTextClip("Depois", 8, 2)
    assert ctl.addTextClip("Terceiro", 10, 2)
    text_clips = next(t["clips"] for t in ctl.tracks if t["trackId"] == "text")
    ctl.selectClip(text_clips[0]["clipId"])
    ctl.toggleClipSelection(text_clips[1]["clipId"])
    before = suite.get_project(pid)
    assert ctl.rippleDeleteSelected()
    assert suite.get_project(pid)["revision"] == before["revision"] + 1
    assert len(suite.get_project(pid)["clips"]) == 1
    assert suite.get_project(pid)["clips"][0]["timelineStart"] == 0
    assert ctl.selectionCount == 0
    assert ctl.undoLast()["ok"]
    assert len(suite.get_project(pid)["clips"]) == 3
    assert not stage["warnings"], stage["warnings"]


def test_ripple_trim_mode_applies_drag_gesture_and_undo(stage):
    ctl = project(stage)
    assert ctl.addTextClip("Seguinte", 8, 2)
    before = stage["suite"].get_project(ctl.projectId)
    mode = stage["win"].findChild(QObject, "rippleTrimMode")
    assert mode is not None and not mode.property("checked")
    QMetaObject.invokeMethod(mode, "clicked")
    assert ctl.rippleTrimEnabled
    # O mesmo caminho do drag de alca: inicio, movimento resolvido, commit.
    clip = next(t["clips"] for t in ctl.tracks if t["trackId"] == "text")[0]
    assert ctl.dragBegin(clip["clipId"])
    assert ctl.dragTo(7, "end") == 7
    assert ctl.dragCommit()
    text = next(t["clips"] for t in ctl.tracks if t["trackId"] == "text")
    assert text[0]["outputDuration"] == 7 and text[1]["timelineStart"] == 7
    assert ctl.undoLast()["ok"]
    assert stage["suite"].get_project(ctl.projectId)["clips"] == before["clips"]
    assert ctl.dragBegin(clip["clipId"])
    ctl.dragTo(6, "end")
    ctl.dragCancel()
    assert stage["suite"].get_project(ctl.projectId)["clips"] == before["clips"]
    QMetaObject.invokeMethod(mode, "clicked")
    assert not ctl.rippleTrimEnabled
    assert ctl.commitTrim(clip["clipId"], "end", 7)
    text = next(t["clips"] for t in ctl.tracks if t["trackId"] == "text")
    assert text[1]["timelineStart"] == 8
    assert not stage["warnings"], stage["warnings"]


def _visual_item(stage, name):
    pending = [stage["win"].contentItem()]
    while pending:
        item = pending.pop()
        if item.objectName() == name:
            return item
        pending.extend(item.childItems())
    raise AssertionError("Item visual ausente: " + name)


def _reveal_timeline_item(stage, item):
    QTest.qWait(60)  # Programa/timeline terminam o layout após abrir o projeto.
    scroll = stage["win"].findChild(QObject, "timelineScroll")
    flickable = scroll.property("contentItem")
    offset = item.mapToScene(QPoint(0, int(item.height()/2))).y() - scroll.mapToScene(QPoint(0, 0)).y()
    flickable.setProperty("contentY", max(0, flickable.property("contentY") + offset - scroll.height()/2))
    QTest.qWait(30)


@pytest.mark.parametrize("edge", ["start", "end", "move", "reorder"])
def test_mouse_area_completo_commit_sem_delegate_invalido(stage, edge):
    ctl = project(stage)
    assert ctl.addTextClip("Seguinte", 8, 2)
    ctl.setSnapEnabled(False)
    ctl.setProperty("rippleTrimEnabled", edge in ("start", "end"))
    clips = next(t["clips"] for t in ctl.tracks if t["trackId"] == "text")
    cid = clips[0]["clipId"]
    item = _visual_item(stage, "clip_" + cid)
    _reveal_timeline_item(stage, item)
    handle = item if edge in ("move", "reorder") else _visual_item(stage, "trim_" + ("left_" if edge == "start" else "right_") + cid)
    pos = handle.mapToScene(QPoint(int(handle.width()/2), int(handle.height()/2))).toPoint()
    before = stage["suite"].get_project(ctl.projectId)
    history = ctl.historyIndex
    dx = {"start": 60, "end": -120, "move": 60, "reorder": 600}[edge]
    QTest.mousePress(stage["win"], Qt.LeftButton, Qt.NoModifier, pos)
    assert ctl._drag.get("clipId") == cid, pos
    for part in (1, 2, 3):
        QTest.mouseMove(stage["win"], pos + QPoint(dx*part//3, 0), 30)
    assert ctl._drag and ctl._drag.get("resolved") != 0, ctl._drag
    QTest.mouseRelease(stage["win"], Qt.LeftButton, Qt.NoModifier, pos + QPoint(dx, 0))
    QTest.qWait(80)
    changed = stage["suite"].get_project(ctl.projectId)
    assert changed["revision"] == before["revision"] + 1
    assert ctl.historyIndex == history + 1
    current = next(c for c in changed["clips"] if c["clipId"] == cid)
    if edge in ("move", "reorder"):
        assert current["timelineStart"] == pytest.approx(dx/60, abs=.1)
        if edge == "reorder":
            assert next(t["clips"] for t in ctl.tracks if t["trackId"] == "text")[0]["clipId"] != cid
    else:
        assert current["duration"] < 8
        follower = next(c for c in changed["clips"] if c["clipId"] != cid)
        assert follower["timelineStart"] == pytest.approx(current["duration"])
    assert not stage["warnings"], stage["warnings"]
    assert ctl.undoLast()["ok"]
    assert stage["suite"].get_project(ctl.projectId)["clips"] == before["clips"]
    assert ctl.redoLast()["ok"]
    assert stage["suite"].get_project(ctl.projectId)["clips"] == changed["clips"]
    QTest.qWait(30)
    assert not stage["warnings"], stage["warnings"]


def test_slider_faixa_continua_arrasto_apos_primeira_gravacao(stage):
    ctl = project(stage)
    slider = _visual_item(stage, "trackFader_voice")
    _reveal_timeline_item(stage, slider)
    start = slider.mapToScene(QPoint(int(slider.width()/2), int(slider.height()/2))).toPoint()
    history = ctl.historyIndex
    QTest.mousePress(stage["win"], Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(stage["win"], start + QPoint(5, 0), 30)
    first = next(t["volume"] for t in ctl.tracks if t["trackId"] == "voice")
    QTest.mouseMove(stage["win"], start + QPoint(10, 0), 30)
    QTest.mouseRelease(stage["win"], Qt.LeftButton, Qt.NoModifier, start + QPoint(10, 0))
    QTest.qWait(30)
    last = next(t["volume"] for t in ctl.tracks if t["trackId"] == "voice")
    assert last > first > 1
    assert _visual_item(stage, "trackFader_voice") is slider
    assert ctl.historyIndex == history + 1
    assert ctl.undoLast()["ok"]
    assert next(t["volume"] for t in ctl.tracks if t["trackId"] == "voice") == 1
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("edge", ["start", "end"])
def test_nested_ramp_normal_trim_by_qml_handle_restores_history(stage, reverse, edge):
    from editor_suite import ClipPatch
    ctl = project(stage)
    assert ctl.nestSelected()
    pid = ctl.projectId
    suite = stage["suite"]
    cid = ctl.selectedClipId
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)["revision"],
        reverse=reverse, speedRamp=[{"t": 0, "speed": 2}, {"t": 1.5, "speed": 1}]))
    ctl.refresh()
    ctl.setSnapEnabled(False)
    ctl.setProperty("rippleTrimEnabled", False)
    item = _visual_item(stage, "clip_"+cid)
    _reveal_timeline_item(stage, item)
    handle = _visual_item(stage, "trim_"+("left_" if edge == "start" else "right_")+cid)
    pos = handle.mapToScene(QPoint(int(handle.width()/2), int(handle.height()/2))).toPoint()
    before = suite.get_edit_state(pid)
    history = ctl.historyIndex
    dx = 60 if edge == "start" else -60
    QTest.mousePress(stage["win"], Qt.LeftButton, Qt.NoModifier, pos)
    assert ctl._drag.get("clipId") == cid
    QTest.mouseMove(stage["win"], pos+QPoint(dx//2, 0), 30)
    QTest.mouseMove(stage["win"], pos+QPoint(dx, 0), 30)
    target = ctl._drag["resolved"]
    QTest.mouseRelease(stage["win"], Qt.LeftButton, Qt.NoModifier, pos+QPoint(dx, 0))
    QTest.qWait(40)
    after = suite.get_edit_state(pid)
    clip = after["clips"][0]
    consumed = lambda t: 2*min(t, 1.5)+max(0, t-1.5)
    if edge == "start":
        assert target == pytest.approx(1, abs=.1)
        expected = (0, 8-consumed(target)) if reverse else (consumed(target), 8)
        assert clip["timelineStart"] == target
    else:
        assert target == pytest.approx(5.5, abs=.1)
        expected = (8-consumed(target), 8) if reverse else (0, consumed(target))
        assert clip["timelineStart"] == 0
    assert (clip["sourceStart"], clip["sourceEnd"]) == pytest.approx(expected)
    assert after["revision"] == before["revision"]+1
    assert ctl.historyIndex == history+1
    assert not stage["warnings"], stage["warnings"]
    assert ctl.undoLast()["ok"]
    assert suite.get_edit_state(pid)["sequenceState"] == before["sequenceState"]
    assert ctl.redoLast()["ok"]
    assert suite.get_edit_state(pid)["sequenceState"] == after["sequenceState"]
    assert not stage["warnings"], stage["warnings"]


def test_settings_cache_controls_persist_and_clear(stage):
    from editor_core.cache_policy import budget_mib, cache_lock, total_budget_mib
    from desktop.controllers.cache_controller import CacheController

    evaluate(stage, "settingsDialog.open()")
    clear = stage["win"].findChild(QObject, "clearPreviewCache")
    assert clear is not None and not clear.property("enabled")
    pid = stage["projectController"].createProject("Cache UI")
    stage["projectController"].openProject(pid)
    evaluate(stage, "settingsDialog.refreshCache()")
    assert clear.property("enabled")
    budget = stage["win"].findChild(QObject, "cacheBudget")
    budget.setProperty("value", 512)
    button = stage["win"].findChild(QObject, "saveCacheBudget")
    QMetaObject.invokeMethod(button, "clicked")
    assert budget_mib(stage["suite"]) == 512
    assert CacheController(stage["suite"]).info(pid)["budgetMiB"] == 512
    total_budget = stage["win"].findChild(QObject, "totalCacheBudget")
    total_budget.setProperty("value", 1024)
    total_button = stage["win"].findChild(QObject, "saveTotalCacheBudget")
    QMetaObject.invokeMethod(total_button, "clicked")
    assert total_budget_mib(stage["suite"]) == 1024
    assert CacheController(stage["suite"]).info(pid)["totalBudgetMiB"] == 1024
    directory = stage["suite"]._preview_dir(pid) / "segments"
    directory.mkdir(parents=True, exist_ok=True)
    payload = directory / "test.nut"
    payload.write_bytes(b"test")
    message = stage["win"].findChild(QObject, "cacheMessage")
    with cache_lock(stage["suite"], pid):
        QMetaObject.invokeMethod(clear, "clicked")
        assert "Aguarde" in message.property("text")
        assert payload.exists()
    QMetaObject.invokeMethod(clear, "clicked")
    assert not payload.exists()
    assert "limpo" in message.property("text")
    assert "Total global" in stage["win"].findChild(QObject, "cacheUsage").property("text")
    evaluate(stage, "settingsDialog.close(); settingsDialog.open()")
    assert budget.property("value") == 512
    assert total_budget.property("value") == 1024
    assert not stage["warnings"], stage["warnings"]


def test_monitor_oculta_quadro_antigo_durante_composicao(stage):
    project(stage)
    player = stage["playerController"]
    output = stage["win"].findChild(QObject, "programVideoOutput")
    assert output is not None
    def retains_frame():
        expression = QQmlExpression(QQmlEngine.contextForObject(output), output,
                                   "endOfStreamPolicy === VideoOutput.KeepLastFrame")
        result = expression.evaluate()
        assert not expression.hasError(), expression.error().toString()
        return result[0] if isinstance(result, tuple) else result
    # Estado do job controlado para exercitar o binding QML sem depender de tempo de render.
    player.preview._managed = True
    playback_resolution = stage["win"].findChild(QObject, "previewResolution")
    paused_resolution = stage["win"].findChild(QObject, "pausedPreviewResolution")
    cost = stage["win"].findChild(QObject, "previewCompositionCost")
    fps = stage["win"].findChild(QObject, "previewFrameRate")
    decoder = stage["win"].findChild(QObject, "decoderAccelerationStatus")
    assert playback_resolution is not None and paused_resolution is not None
    assert cost is not None and fps is not None
    assert decoder is not None
    player.preview.setPlaybackDivisor(2)
    player.preview._transport_playing = True
    player.preview.setPausedDivisor(8)
    assert playback_resolution.property("currentIndex") == 1
    assert paused_resolution.property("currentIndex") == 3
    player.preview._transport_playing = False
    player.preview._playback_divisor = player.preview._paused_divisor = 1
    player.preview._divisor = 1
    player.preview.changed.emit()
    player.preview._status("rendering", "Compondo…")
    assert not output.property("visible")
    assert not retains_frame()
    player._composed_path = "cache-de-teste.mp4"
    player.preview._status("ready", "Pronta")
    assert output.property("visible")
    assert retains_frame()
    assert cost.property("visible")
    assert cost.property("text") == "Prévia sem medição"
    assert decoder.property("visible")
    assert decoder.property("text") == "Decode: auto"
    assert "NVENC" in player.decoderAccelerationDetail
    monitor = player._decoder_monitor
    monitor._consume('Found potential codec "h264" for hw accel 7')
    monitor._consume("Checking HW context: d3d11va")
    monitor._consume("Selected format 171 for hw 7")
    assert decoder.property("text") == "Decode: HW (D3D11VA)"
    monitor._consume("Selected format with no conversion 0")
    assert decoder.property("text") == "Decode: software"
    monitor.reset()
    player.preview._composition_duration_ms = 1234
    player.preview.changed.emit()
    assert cost.property("text") == "Prévia 1.23 s"

    player._mode = "sequence"
    player._seq_playing = True
    player.playingChanged.emit()
    player._composed_meta = {"fps": 25}
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    for timestamp in (0, 40_000, 120_000):
        frame = QVideoFrame(image)
        frame.setStartTime(timestamp)
        player._on_preview_frame(frame)
    indicator = stage["win"].findChild(QObject, "droppedFrameIndicator")
    reset = stage["win"].findChild(QObject, "resetDroppedFrameIndicator")
    assert indicator is not None and indicator.property("visible")
    assert indicator.property("text") == "Omitidos: 1"
    assert player.frameDropMetrics["measurementFrames"] > 1, dict(player.frameDropMetrics)
    assert fps.property("visible")
    assert fps.property("text").startswith("FPS: ")
    assert reset is not None and reset.property("enabled")
    QMetaObject.invokeMethod(reset, "clicked")
    assert indicator.property("text") == "Omitidos: 0"
    assert not reset.property("enabled")

    player._invalidate_preview()
    assert not output.property("visible")
    assert not retains_frame()
    player.preview._managed = False
    player.preview.changed.emit()
    assert output.property("visible")
    assert not stage["warnings"]


def test_saida_limpa_tela_cheia_escape_foco_e_comandos_de_edicao(stage, monkeypatch):
    project(stage)
    player = stage["playerController"]
    assert "prévia composta" in evaluate(stage, 'commandReason("view.fullscreen")')
    player._mode = "sequence"
    player._composed_path = "preview-de-teste.mp4"
    player.previewChanged.emit()
    main = stage["win"]
    main.contentItem().forceActiveFocus()
    focus = main.activeFocusItem()
    history = stage["timelineController"].historyIndex
    count_before = stage["timelineController"].selectionCount
    key(stage, Qt.Key_F11)
    output = main.findChild(QObject, "programOutputWindow")
    assert output is not None and output.isVisible()
    assert output.visibility() == output.Visibility.FullScreen
    assert output.screen() == stage["app"].screens()[player.programOutput.screenIndex]
    QTest.keyClick(output, Qt.Key_Delete)
    QTest.qWait(50)
    assert stage["timelineController"].historyIndex == history
    assert stage["timelineController"].selectionCount == count_before
    # O roteamento do atalho é testado separado da decodificação (coberta com
    # mídia real em test_preview_desktop), inclusive após personalização.
    sought = []
    monkeypatch.setattr(player, "_show_frame", sought.append)
    assert stage["projectController"].commands.saveShortcut(
        "playback.next_frame", "Ctrl+Alt+Right")
    QTest.qWait(50)
    before = stage["timelineController"].playhead
    QTest.keyClick(output, Qt.Key_Right)
    QTest.qWait(30)
    assert stage["timelineController"].playhead == before
    QTest.keyClick(output, Qt.Key_Right, Qt.ControlModifier | Qt.AltModifier)
    QTest.qWait(30)
    assert stage["timelineController"].playhead == pytest.approx(before + 1 / 30, abs=1e-6)
    assert len(sought) == 1 and sought[0] == pytest.approx(player.sequenceTime, abs=1e-6)
    QTest.keyClick(output, Qt.Key_Escape)
    QTest.qWait(100)
    assert not output.isVisible() and not player.programOutput.active
    assert main.isVisible()
    assert main.activeFocusItem() == focus
    assert evaluate(stage, 'executeCommand("view.clean_feed")')
    QTest.qWait(100)
    assert output.isVisible()
    output.close()
    QTest.qWait(50)
    assert not output.isVisible() and not player.programOutput.active
    assert not stage["warnings"], stage["warnings"]


def test_export_dialog_preserves_project_geometry_and_manual_choices(stage):
    suite = stage["suite"]
    pid = suite.create_project(ProjectCreate(name="4K", width=3840, height=2160, fps=60))["projectId"]
    stage["projectController"].openProject(pid)
    evaluate(stage, "exportDialog.open()")
    QTest.qWait(250)
    assert evaluate(stage, "exportDialog.opts.resolutions[exportDialog.resIndex].id") == "source"
    assert evaluate(stage, "exportDialog.opts.fps[exportDialog.fpsIndex]") == 60
    evaluate(stage, "exportDialog.resIndex = 1; exportDialog.fpsIndex = 0; exportDialog.close()")
    QTest.qWait(250)
    evaluate(stage, "exportDialog.open()")
    QTest.qWait(250)
    assert evaluate(stage, "exportDialog.resIndex") == 1
    assert evaluate(stage, "exportDialog.fpsIndex") == 0
    evaluate(stage, "exportDialog.close()")
    QTest.qWait(250)
    other = suite.create_project(ProjectCreate(name="Vertical", width=1080, height=1920, fps=29.97))["projectId"]
    stage["projectController"].openProject(other)
    evaluate(stage, "exportDialog.open()")
    QTest.qWait(250)
    assert evaluate(stage, "exportDialog.opts.resolutions[exportDialog.resIndex].id") == "source"
    assert evaluate(stage, "exportDialog.opts.fps[exportDialog.fpsIndex]") == 29.97
    assert not stage["warnings"]


def test_export_button_enqueues_from_qml_with_default_compression(stage, monkeypatch):
    suite = stage["suite"]
    pid = suite.create_project(ProjectCreate(name="4K", width=3840, height=2160, fps=60))["projectId"]
    stage["projectController"].openProject(pid)
    calls = []
    monkeypatch.setattr(suite, "start_render", lambda project_id, spec: (
        calls.append((project_id, spec)) or {"jobId": "qml-export"}))
    evaluate(stage, "exportDialog.open()")
    QTest.qWait(250)
    button = stage["win"].findChild(QObject, "startExportButton")
    assert button is not None
    assert QMetaObject.invokeMethod(button, "clicked")
    stage["exportController"]._poller.stop()
    assert len(calls) == 1, stage["warnings"]
    project_id, spec = calls[0]
    assert project_id == pid
    assert spec.resolution == "source" and spec.fps == 60
    assert spec.compression == "original" and spec.maxBitrateKbps is None
    assert stage["exportController"].state == "working"
    assert not stage["warnings"]


def test_export_size_controls_submit_and_validate_in_qml(stage, monkeypatch):
    project(stage)
    calls = []
    monkeypatch.setattr(stage["suite"], "start_render", lambda pid, spec: (
        calls.append(spec) or {"jobId": "size-export"}))
    monkeypatch.setattr(stage["exportController"], "_duracao_do_projeto", lambda: 30.0)
    evaluate(stage, "exportDialog.open()")
    QTest.qWait(250)
    check = stage["win"].findChild(QObject, "exportLimitSize")
    field = stage["win"].findChild(QObject, "exportSizeMb")
    button = stage["win"].findChild(QObject, "startExportButton")
    check.setProperty("checked", True)
    field.setProperty("text", "0")
    assert QMetaObject.invokeMethod(button, "clicked")
    assert not calls
    field.setProperty("text", "5,5")
    assert QMetaObject.invokeMethod(button, "clicked")
    stage["exportController"]._poller.stop()
    assert len(calls) == 1 and calls[0].targetSizeMb == 5.5
    assert not stage["warnings"]


def test_export_result_fits_small_window_and_long_destination(stage):
    project(stage)
    win = stage["win"]
    win.resize(1000, 720)
    ctl = stage["exportController"]
    ctl._output_path = "D:/" + "pasta-com-nome-extenso/" * 12 + "video-3840x2160.mp4"
    ctl._set_state("done")
    evaluate(stage, "exportDialog.open()")
    QTest.qWait(250)
    scroll = win.findChild(QObject, "exportContentScroll")
    button = win.findChild(QObject, "startExportButton")
    assert scroll.property("clip")
    assert evaluate(stage, "exportDialog.height") <= win.height()
    expression = QQmlExpression(QQmlEngine.contextForObject(scroll), scroll,
        "contentItem.contentY = Math.max(0, contentHeight - availableHeight)")
    expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    QTest.qWait(50)
    top = button.mapToScene(QPoint(0, 0)).y()
    bottom = button.mapToScene(QPoint(0, int(button.height()))).y()
    assert top >= 0 and bottom <= win.height() - 20
    assert not stage["warnings"]


def count(ctl):
    return sum(len(track["clips"]) for track in ctl.tracks)


def test_inspector_edita_texto_aplica_desfaz_e_preserva_rascunho(stage):
    ctl = project(stage)
    editor = stage["win"].findChild(QObject, "clipTextEditor")
    apply_button = stage["win"].findChild(QObject, "applyClipText")
    QTest.qWait(30)
    assert editor.property("visible")
    assert editor.property("text") == "Texto para editar"
    scroll = stage["win"].findChild(QObject, "clipTextScroll")
    editor.setProperty("text", "Linha longa\n" * 80)
    QTest.qWait(30)
    assert scroll.property("contentHeight") > scroll.property("height")
    editor.setProperty("text", "Texto revisto")
    ctl.refresh()
    QTest.qWait(30)
    assert editor.property("text") == "Texto revisto"
    assert apply_button.property("enabled")
    QMetaObject.invokeMethod(apply_button, "clicked", Qt.DirectConnection)
    QTest.qWait(30)
    assert next(c for t in ctl.tracks for c in t["clips"])["text"] == "Texto revisto"
    assert not apply_button.property("enabled")
    assert ctl.undoLast()
    QTest.qWait(30)
    assert editor.property("text") == "Texto para editar"
    assert ctl.redoLast()
    QTest.qWait(30)
    assert editor.property("text") == "Texto revisto"
    editor.setProperty("text", " ")
    assert not apply_button.property("enabled")
    assert not stage["warnings"]


def test_timeline_rola_ate_faixas_inferiores(stage):
    ctl = project(stage)
    scroll = stage["win"].findChild(QObject, "timelineScroll")
    QTest.qWait(30)
    assert len(ctl.tracks) >= 6
    assert scroll.property("contentHeight") > scroll.property("availableHeight")
    flickable = scroll.property("contentItem")
    bottom = scroll.property("contentHeight") - scroll.property("availableHeight")
    flickable.setProperty("contentY", bottom)
    QTest.qWait(30)
    assert flickable.property("contentY") == pytest.approx(bottom)
    assert not stage["warnings"]


def test_catalogo_e_conflitos_persistentes(stage):
    ctl = stage["projectController"].commands
    assert {row["action"] for row in ctl.actions} == SUPPORTED
    errors = []
    ctl.errorOccurred.connect(errors.append)
    assert ctl.saveShortcut("timeline.delete", "f8")
    path = stage["suite"].root / "shortcuts.json"
    saved = path.read_bytes()
    for keys in ("Ctrl+K", "Ctrl++K", "A+B", "Ctrl+"):
        assert not ctl.saveShortcut("timeline.delete", keys)
        assert path.read_bytes() == saved
    assert len(errors) == 4
    fresh = CommandController(stage["suite"])
    assert next(row for row in fresh.actions if row["action"] == "timeline.delete")["shortcut"] == "F8"
    assert ctl.resetShortcuts()
    assert not any(row["conflict"] for row in ctl.actions)
    assert not stage["warnings"]


def test_teclado_remapeia_delete_desfaz_refaz(stage):
    ctl = project(stage)
    assert stage["projectController"].commands.saveShortcut("timeline.delete", "F8")
    QTest.qWait(30)
    key(stage, Qt.Key_Delete)
    assert count(ctl) == 1
    key(stage, Qt.Key_F8)
    assert count(ctl) == 0
    key(stage, Qt.Key_Z, Qt.ControlModifier)
    assert count(ctl) == 1
    key(stage, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert count(ctl) == 0
    assert not stage["warnings"]


def test_jkl_e_shuttle_controlam_o_player_pela_janela(stage):
    project(stage)
    player = stage["playerController"]
    player.seekSequence(4.0)
    assert {"playback.jkl_reverse", "playback.jkl_forward",
            "playback.shuttle_reverse", "playback.shuttle_forward"} <= SUPPORTED

    key(stage, Qt.Key_J)
    assert player.transportLabel == "−1× · sem áudio"
    assert player.sequencePlaying
    key(stage, Qt.Key_J)
    assert player.transportLabel == "−2× · sem áudio"

    key(stage, Qt.Key_K)
    assert not player.sequencePlaying
    assert player.transportLabel == ""
    key(stage, Qt.Key_J, Qt.ShiftModifier)
    assert player.transportLabel == "−2× · sem áudio"
    key(stage, Qt.Key_K)
    key(stage, Qt.Key_L)
    assert player.transportLabel == "1×"
    key(stage, Qt.Key_L, Qt.ShiftModifier)
    assert player.transportLabel == "2×"
    key(stage, Qt.Key_L, Qt.ShiftModifier)
    assert player.transportLabel == "4×"
    key(stage, Qt.Key_K)
    assert player.transportLabel == ""
    assert not stage["warnings"]


def test_campo_de_texto_e_dialogo_protegem_timeline(stage):
    ctl = project(stage)
    before = ctl.historyIndex
    evaluate(stage, 'modoProjeto = "renomear"; campoNome.text = ""; campoNome.forceActiveFocus()')
    for char in (Qt.Key_A, Qt.Key_S):
        key(stage, char)
    assert evaluate(stage, "campoNome.text") == "as"
    key(stage, Qt.Key_Z, Qt.ControlModifier)
    assert evaluate(stage, "campoNome.text") == ""
    assert ctl.historyIndex == before
    assert count(ctl) == 1
    evaluate(stage, 'modoProjeto = ""; contentItem.forceActiveFocus(); executeCommand("view.shortcuts")')
    key(stage, Qt.Key_Delete)
    key(stage, Qt.Key_Z, Qt.ControlModifier)
    assert count(ctl) == 1 and ctl.historyIndex == before
    assert not stage["warnings"]


def test_paleta_busca_sem_acento_e_executa(stage):
    ctl = project(stage)
    ctl.setPlayhead(3)
    key(stage, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
    assert evaluate(stage, "commandPalette.visible")
    search = stage["win"].findChild(QObject, "commandSearch")
    search.setProperty("text", "dividir clipe selecionado")
    QTest.qWait(30)
    key(stage, Qt.Key_Return)
    assert count(ctl) == 2
    assert not evaluate(stage, "commandPalette.visible")
    key(stage, Qt.Key_Z, Qt.ControlModifier)
    assert count(ctl) == 1
    evaluate(stage, 'executeCommand("view.command_palette")')
    search.setProperty("text", "configuracoes")
    QTest.qWait(30)
    key(stage, Qt.Key_Return)
    assert evaluate(stage, "settingsDialog.visible")
    assert not stage["warnings"]


def test_editor_de_atalhos_salva_e_mostra_conflito(stage):
    evaluate(stage, 'executeCommand("view.shortcuts"); shortcutEditor.selectAction("timeline.delete")')
    evaluate(stage, 'shortcutEditor.save("F8")')
    assert "salvo" in evaluate(stage, "shortcutEditor.feedback")
    evaluate(stage, 'shortcutEditor.save("Ctrl+K")')
    assert evaluate(stage, "shortcutEditor.failed")
    assert "já está em uso" in evaluate(stage, "shortcutEditor.feedback")
    assert not stage["warnings"]


def test_paineis_arrastam_persistem_e_restauram(stage):
    project(stage)
    QTest.qWait(50)
    win = stage["win"]
    library = win.findChild(QObject, "libraryPane")
    split = win.findChild(QObject, "workspaceSplit")
    before = library.width()
    assert before / split.width() == pytest.approx(DEFAULT_GEOMETRY["library"], abs=.005)
    pos = library.mapToScene(QPoint(int(before + 4), 80)).toPoint()
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, pos)
    QTest.mouseMove(win, pos + QPoint(65, 0), 30)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, pos + QPoint(65, 0))
    QTest.qWait(50)
    assert library.width() > before + 40
    fresh = WorkspaceController(stage["suite"])
    assert fresh.geometry["library"] == pytest.approx(library.width() / split.width(), abs=.005)
    assert fresh.geometry != DEFAULT_GEOMETRY
    assert evaluate(stage, 'executeCommand("view.reset_layout")')
    for _ in range(50):
        QTest.qWait(20)
        if abs(library.width() / split.width() - DEFAULT_GEOMETRY["library"]) < .005:
            break
    assert library.width() / split.width() == pytest.approx(DEFAULT_GEOMETRY["library"], abs=.005)
    assert not stage["warnings"]


def test_workspace_corrompido_e_valores_invalidos(stage):
    path = stage["suite"].root / "desktop_layout.json"
    path.write_text('{"library": "NaN"}', encoding="utf-8")
    ctl = WorkspaceController(stage["suite"])
    assert ctl.geometry == DEFAULT_GEOMETRY
    assert not ctl.saveGeometry(float("nan"), .3, .4)
    assert not ctl.saveGeometry(.5, .5, .4)
    assert ctl.saveGeometry(.2, .3, .5)
    assert WorkspaceController(stage["suite"]).geometry == {"library": .2, "inspector": .3, "timeline": .5}


def test_conflito_legado_desliga_teclas_ambiguas(stage):
    ctl = project(stage)
    stage["suite"].set_shortcut(ShortcutPatch(action="timeline.delete", keys="ctrl+k"))
    stage["projectController"].commands.refresh()
    ctl.setPlayhead(3)
    key(stage, Qt.Key_K, Qt.ControlModifier)
    assert count(ctl) == 1
    assert evaluate(stage, 'executeCommand("timeline.split_selected")')
    assert count(ctl) == 2


def test_sem_projeto_e_sem_selecao_explicam_indisponibilidade(stage):
    assert "Abra um projeto" in evaluate(stage, 'commandReason("timeline.delete")')
    assert not evaluate(stage, 'executeCommand("export.start")')
    assert not evaluate(stage, "exportDialog.visible")
    ctl = project(stage)
    ctl.clearSelection()
    assert "Selecione" in evaluate(stage, 'commandReason("timeline.delete")')
    assert evaluate(stage, 'commandReason("edit.undo")') == ""
    assert not stage["warnings"]


def test_timeline_redimensiona_e_janela_minima_preserva_paineis(stage):
    project(stage)
    QTest.qWait(50)
    win = stage["win"]
    timeline = win.findChild(QObject, "timeline")
    split = win.findChild(QObject, "editorSplit")
    before = timeline.height()
    pos = timeline.mapToScene(QPoint(400, -4)).toPoint()
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, pos)
    QTest.mouseMove(win, pos - QPoint(0, 45), 30)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, pos - QPoint(0, 45))
    QTest.qWait(40)
    assert timeline.height() > before + 30
    saved = WorkspaceController(stage["suite"]).geometry
    assert saved["timeline"] == pytest.approx(timeline.height() / split.height(), abs=.005)
    win.resize(1000, 720)
    QTest.qWait(50)
    library = win.findChild(QObject, "libraryPane")
    tools = win.findChild(QObject, "toolsPane")
    assert library.width() >= 220 and tools.width() >= 260
    assert timeline.height() >= 180
    assert timeline.mapToScene(QPoint(0, int(timeline.height()))).y() <= win.height()
    assert not stage["warnings"]


def test_copilot_review_notice_in_real_window(stage):
    evaluate(stage, 'root.abaFerramentas = 1')
    controller = stage['copilotController']
    controller._proposal = {'requiresReview': True, 'reviewMessage': 'Confira a interpretação.',
                            'reply': 'Proposta', 'actions': []}
    controller.proposalChanged.emit()
    QTest.qWait(50)
    notice = stage['win'].findChild(QObject, 'copilotReviewNotice')
    assert notice is not None
    assert notice.property('text') == 'Confira a interpretação.'
    assert notice.property('visible')
    assert not stage['warnings']


def test_copilot_rename_refreshes_and_undo_redo_restores_name(stage):
    from copilot.autonomous import run_autonomous
    ctl = project(stage)
    pid = stage['projectController'].currentProjectId
    result = run_autonomous(stage['suite'], pid, 'renomear projeto', propose=lambda *args: [
        {'tool': 'rename_project', 'args': {'name': 'Cena revisada'}}])
    assert result['ok']
    stage['copilotController'].projectChangedExternally.emit()
    def listed_name():
        return next(p['name'] for p in stage['projectController'].projects if p['projectId'] == pid)
    assert listed_name() == 'Cena revisada'
    assert ctl.undoLast()['ok']
    assert stage['suite'].get_project(pid)['name'] == 'Comandos'
    assert listed_name() == 'Comandos'
    assert ctl.redoLast()['ok']
    assert stage['suite'].get_project(pid)['name'] == 'Cena revisada'
    assert listed_name() == 'Cena revisada'
    assert not stage['warnings']


def test_caption_import_signal_refreshes_visible_timeline_and_shared_history(stage,tmp_path):
    ctl = project(stage)
    captions = stage["captionController"]
    timeline_before = stage["suite"].get_project(ctl.projectId)["clips"]
    previous = ctl.historyIndex
    source = tmp_path/"captions.srt"
    source.write_text("1\n00:00:01,000 --> 00:00:02,500\nLegenda PT-BR\n",encoding="utf-8")
    assert captions.importCaptionFile(str(source))
    QTest.qWait(60)
    rows = [c for track in ctl.tracks for c in track["clips"]]
    assert any(c.get("track")=="caption" and c.get("text")=="Legenda PT-BR" for c in rows)
    assert ctl.historyIndex == previous+1
    assert ctl.undoLast()["ok"]
    assert stage["suite"].get_project(ctl.projectId)["clips"] == timeline_before
    assert not any(c.get("track")=="caption" for track in ctl.tracks for c in track["clips"])
    assert ctl.redoLast()["ok"]
    assert any(c.get("track")=="caption" for track in ctl.tracks for c in track["clips"])
    assert not stage["warnings"]
