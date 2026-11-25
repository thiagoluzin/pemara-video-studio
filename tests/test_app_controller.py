"""AppController — autosave 30 s + recovery (suite rapida, sem Qt pesado)."""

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

from desktop.controllers.app_controller import AppController  # noqa: E402


class FakeAppSuite:
    def __init__(self, projects):
        self._projects = projects

    def get_project(self, pid):
        if pid not in self._projects:
            raise RuntimeError("nope")
        return {"projectId": pid, "name": self._projects[pid], "revision": 1}


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def test_recovery_fluxo(tmp_path):
    _app()
    data = tmp_path / "editor_suite"
    suite = FakeAppSuite({"p1": "Aula"})
    ctl = AppController(suite, data)
    assert ctl.needsRecovery() is False  # primeira vez: sem sessao
    ctl.setCurrentProject("p1")
    session = json.loads((data.parent / "session.json").read_text(encoding="utf-8"))
    assert session["lastProjectId"] == "p1" and session["cleanShutdown"] is False
    ctl.autosaveTick()  # heartbeat sem crash
    # Simula crash: nova instancia encontra sessao suja.
    ctl2 = AppController(suite, data)
    assert ctl2.needsRecovery() is True
    assert ctl2.property("recovery")["name"] == "Aula"
    assert ctl2.recoverProject() == "p1"
    assert ctl2.needsRecovery() is False
    # Projeto sumiu: sem recovery fantasma.
    ctl3 = AppController(FakeAppSuite({}), data)
    ctl3._write_heartbeat()
    ctl4 = AppController(FakeAppSuite({}), data)
    assert ctl4.needsRecovery() is False
    ctl4.discardRecovery()


def test_saida_limpa_e_topbar_qml(tmp_path):
    _app()
    ctl = AppController(FakeAppSuite({"p1": "A"}), tmp_path / "editor_suite")
    ctl.setCurrentProject("p1")
    ctl.markCleanShutdown()
    session = json.loads((tmp_path / "session.json").read_text(encoding="utf-8"))
    assert session["cleanShutdown"] is True
    assert (
        AppController(FakeAppSuite({"p1": "A"}), tmp_path / "editor_suite").needsRecovery() is False
    )

    topbar = REPO_ROOT / "desktop" / "qml" / "TopBar.qml"
    assert topbar.exists()
    text = topbar.read_text(encoding="utf-8")
    assert "EXPORTAR" in text and "exportDialog" in text
    for banned in ("backend", "XMLHttpRequest", "fetch("):
        assert banned not in text
    main = (REPO_ROOT / "desktop" / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert "TopBar" in main and "RecoveryDialog" in main and "appController" in main


def test_sessao_suja_com_projeto_invalido_aponta_versao_valida(tmp_path):
    from app.bootstrap import create_suite, shutdown_suite
    from editor_suite import ProjectCreate, ProjectPatch
    _app()
    suite = create_suite(tmp_path/'editor_suite')
    try:
        pid = suite.create_project(ProjectCreate(name='Antes da falha'))['projectId']
        suite.patch_project(pid,ProjectPatch(expectedRevision=1,name='Última versão válida'))
        (suite.projects_root/pid/'project.json').write_bytes(b'{')
        (tmp_path/'session.json').write_text(json.dumps({'lastProjectId':pid,'cleanShutdown':False}),encoding='utf-8')
        ctl = AppController(suite,suite.root)
        assert ctl.needsRecovery()
        assert ctl.recovery['projectId'] == pid
        assert ctl.recovery['name'] == 'Última versão válida'
        assert (suite.projects_root/pid/'project.json').read_bytes() == b'{'
    finally:
        shutdown_suite(suite)


@pytest.mark.parametrize("failure", ["partial_write", "fsync", "replace"])
def test_falha_de_gravacao_preserva_sessao_e_informa_usuario(tmp_path, monkeypatch, failure):
    import errno
    from editor_core import common

    _app()
    path = tmp_path / "session.json"
    payload = {"lastProjectId": "p1", "cleanShutdown": False, "updatedAt": "registro anterior"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    before = path.read_bytes()
    ctl = AppController(FakeAppSuite({"p1": "Aula"}), tmp_path / "editor_suite")
    errors = []
    ctl.errorOccurred.connect(errors.append)

    def partial(payload, handle, **kwargs):
        handle.write('{"interrompido":')
        raise OSError(errno.ENOSPC, "disk full")

    def full(*args):
        raise OSError(errno.ENOSPC, "disk full")

    def denied(*args):
        raise PermissionError(errno.EACCES, "denied")

    with monkeypatch.context() as patch:
        if failure == "partial_write":
            patch.setattr(common.json, "dump", partial)
        elif failure == "fsync":
            patch.setattr(common.os, "fsync", full)
        else:
            patch.setattr(common.os, "replace", denied)
            patch.setattr(common.time, "sleep", lambda _: None)
        ctl.setCurrentProject("p1")
        assert path.read_bytes() == before
        assert AppController(FakeAppSuite({"p1": "Aula"}), tmp_path / "editor_suite").needsRecovery()
        assert errors and ("espaço" in errors[-1] or "permissão" in errors[-1])
        ctl.autosaveTick()
        assert len(errors) == 1  # mesmo problema não deve inundar a janela a cada heartbeat
        assert not list(tmp_path.glob(".session.json.*.tmp"))
    ctl.markCleanShutdown()
    assert json.loads(path.read_text())["cleanShutdown"] is True
