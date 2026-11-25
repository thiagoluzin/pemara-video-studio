"""FASE 3: Welcome/Project Manager — recentes, settings e wizard (rapida).

Recentes em JSON isolado (tmp); `config.py` com CONFIG_PATH isolado para
nunca tocar `dados/config.json` de verdade.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from app.recents import load_recents, prune_recent, record_recent  # noqa: E402
from desktop.controllers.project_controller import ProjectController  # noqa: E402
from desktop.controllers.settings_controller import SettingsController  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


@pytest.fixture()
def isolated_config(tmp_path, monkeypatch):
    import config as config_module

    monkeypatch.setattr(config_module, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(config_module, "DATA_DIR", tmp_path)
    return config_module


def test_recents_ordem_limite_e_poda(tmp_path):
    _app()
    data = tmp_path / "editor_suite"
    projects = data / "projects"
    (projects / "a").mkdir(parents=True)
    (projects / "a" / "project.json").write_text("{}")
    record_recent(data, projects, "a", "Alfa")
    assert [i["projectId"] for i in load_recents(data, projects)] == ["a"]
    # Entrada de pasta ausente e podada na leitura.
    record_recent(data, projects, "fantasma", " some")
    assert [i["projectId"] for i in load_recents(data, projects)] == ["a"]
    # Limite de 12 com os mais recentes primeiro.
    for n in range(15):
        pid = f"p{n:02d}"
        (projects / pid).mkdir(exist_ok=True)
        (projects / pid / "project.json").write_text("{}")
        record_recent(data, projects, pid, pid)
    recents = load_recents(data, projects)
    assert len(recents) == 12 and recents[0]["projectId"] == "p14"
    prune_recent(data, projects, "p14")
    assert "p14" not in [i["projectId"] for i in load_recents(data, projects)]


def test_controller_registra_e_poda_recentes(tmp_path):
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    try:
        ctl = ProjectController(suite)
        created = suite.create_project(ProjectCreate(name="R"))
        pid = created["projectId"]
        assert ctl.openProject(pid) is True
        assert [r["projectId"] for r in ctl.property("recentProjects")] == [pid]
        assert ctl.deleteProject(pid) is True
        assert ctl.property("recentProjects") == []
    finally:
        shutdown_suite(suite)


def test_rename_updates_recent_name_without_changing_open_order(tmp_path):
    _app()
    suite = create_suite(tmp_path / 'editor_suite')
    try:
        ctl = ProjectController(suite)
        first = ctl.createProject('Primeiro')
        second = ctl.createProject('Segundo')
        assert ctl.openProject(first) and ctl.openProject(second)
        before = load_recents(suite.root, suite.projects_root)
        assert ctl.renameProject(first, 'Primeiro revisado', suite.get_project(first)['revision'])
        current = ctl.property('recentProjects')
        stored = load_recents(suite.root, suite.projects_root)
        restarted = ProjectController(suite).property('recentProjects')
        assert json.loads((tmp_path / 'recent.json').read_bytes())[1]['name'] == 'Primeiro revisado'
        for rows in (current, stored, restarted):
            assert [r['projectId'] for r in rows] == [second, first]
            assert rows[1]['name'] == 'Primeiro revisado'
            assert [r['openedAt'] for r in rows] == [r['openedAt'] for r in before]
    finally:
        shutdown_suite(suite)


@pytest.mark.parametrize('close_editor', [False, True])
def test_duplicate_worker_keeps_qt_responsive_and_cancels_without_partial_project(tmp_path, monkeypatch, close_editor):
    from threading import Event
    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    import editor_core.assets as assets
    app = _app()
    suite = create_suite(tmp_path / 'editor_suite')
    ctl = ProjectController(suite)
    timer = QTimer()
    ticks = []
    timer.timeout.connect(lambda: ticks.append(True))
    timer.start(10)
    entered = Event()
    real_copy = assets._copy_local_file
    def wait_before_copy(source, destination, **kwargs):
        entered.set()
        assert kwargs['cancel_event'].wait(2)
        return real_copy(source, destination, **kwargs)
    monkeypatch.setattr(assets, '_copy_local_file', wait_before_copy)
    try:
        pid = ctl.createProject('Original')
        path = suite._project_path(pid)
        data = json.loads(path.read_bytes())
        file = suite._project_dir(pid) / 'media/arquivo.bin'
        file.write_bytes(b'A' * (1024 * 1024))
        data['assets'] = [{'assetId': 'arquivo0001', 'kind': 'video', 'name': 'Arquivo',
                          'relativePath': 'media/arquivo.bin', 'duration': 1}]
        path.write_text(json.dumps(data), encoding='utf-8')
        assert ctl.openProject(pid)
        before = path.read_bytes()
        assert ctl.duplicateProject(pid, 'Cópia', data['revision'])
        for _ in range(100):
            QTest.qWait(10)
            if entered.is_set():
                break
        assert entered.is_set() and ctl.duplicationActive
        QTest.qWait(100)
        assert len(ticks) >= 3 and ctl.currentProjectId == pid
        assert suite.list_projects(1, 100)['pagination']['totalItems'] == 1
        assert not ctl.duplicateProject(pid, 'Outra cópia', data['revision'])
        if close_editor:
            assert ctl.shutdown()
        else:
            assert ctl.cancelDuplication()
            for _ in range(200):
                QTest.qWait(10)
                if not ctl.duplicationActive:
                    break
            assert not ctl.duplicationActive
            assert 'cancelada' in ctl.duplicationMessage.lower()
            assert ctl.shutdown()
        assert not ctl._duplicate_worker.is_alive()
        assert path.read_bytes() == before and file.read_bytes() == b'A' * (1024 * 1024)
        assert [p.name for p in suite.projects_root.iterdir()] == [pid]
        assert app is not None
    finally:
        ctl.shutdown()
        timer.stop()
        shutdown_suite(suite)


def test_settings_save_e_mascara(isolated_config):
    _app()
    ctl = SettingsController()
    assert ctl.isConfigured() is False
    assert ctl.saveAi("local", "ollama", "http://127.0.0.1:11434", "", "qwen3:4b") is True
    assert ctl.isConfigured() is True
    cur = ctl.currentSettings()
    assert cur["ai"]["mode"] == "local" and cur["ai"]["model"] == "qwen3:4b"
    assert ctl.saveAi("nonsense", "x", "", "", "") is False
    assert ctl.saveAi("cloud", "openai", "", "", "gpt") is False  # sem chave
    assert ctl.saveAi("cloud", "openai", "", "sk-fake", "gpt") is True
    cur = ctl.currentSettings()
    assert cur["ai"]["api_key"] not in ("", "sk-fake")  # mascarada
    assert set(cur["ai"]["api_key"]) == {"*"} and cur["ai"]["has_api_key"] is True
    assert ctl.saveMedia("mp4", "cpu", "1920x1080", 30.0) is True
    assert ctl.saveMedia("avi", "cpu", "1920x1080", 30.0) is False
    assert ctl.saveMedia("mp4", "gpu-mágica", "1920x1080", 30.0) is False


def test_welcome_setupwizard_qml():
    for name in ("Welcome.qml", "SetupWizard.qml", "Settings.qml"):
        qml = REPO_ROOT / "desktop" / "qml" / name
        assert qml.exists()
        text = qml.read_text(encoding="utf-8")
        assert "controller" in text
        # Regra secao 120: QML nunca acessa camadas direto (sem fetch nem
        # imports de motor). O wizard exibe a URL *padrao* como texto de
        # exemplo no campo — isso nao e chamada de rede.
        for banned in ("backend", "XMLHttpRequest", "fetch("):
            assert banned not in text
    welcome = (REPO_ROOT / "desktop" / "qml" / "Welcome.qml").read_text(encoding="utf-8")
    assert "recentProjects" in welcome
    main = (REPO_ROOT / "desktop" / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert "Welcome" in main and "SetupWizard" in main and "settingsController" in main
    assert "Settings" in main and "storageInfo" in (
        REPO_ROOT / "desktop" / "controllers" / "settings_controller.py"
    ).read_text(encoding="utf-8")
