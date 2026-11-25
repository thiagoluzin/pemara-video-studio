"""Item 382: macros -- sequencias de ferramentas do copiloto (nucleo, sem FFmpeg)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import MacroSave, MacroStep, ProjectCreate  # noqa: E402


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _macro(suite, pid, nome="Setup"):
    return suite.save_macro(
        pid,
        MacroSave(
            expectedRevision=_rev(suite, pid),
            name=nome,
            steps=[
                MacroStep(tool="project.rename", args={"name": "Renomeado"}),
                MacroStep(tool="project.set_notes", args={"notes": "macro rodou"}),
            ],
        ),
    )["macro"]


def test_macro_salva_lista_e_executa(suite):
    pid = suite.create_project(ProjectCreate(name="MACRO"))["projectId"]
    macro = _macro(suite, pid)
    assert [m["name"] for m in suite.list_macros(pid)["macros"]] == ["Setup"]
    assert len(macro["steps"]) == 2

    resultado = suite.run_macro(pid, macro["macroId"])
    assert [p["tool"] for p in resultado["steps"]] == [
        "project.rename",
        "project.set_notes",
    ]
    assert resultado["project"]["name"] == "Renomeado"
    assert suite.get_project_notes(pid)["notes"] == "macro rodou"


def test_macro_atualiza_pelo_id(suite):
    pid = suite.create_project(ProjectCreate(name="MACRO2"))["projectId"]
    macro = _macro(suite, pid)
    atualizado = suite.save_macro(
        pid,
        MacroSave(
            expectedRevision=_rev(suite, pid),
            macroId=macro["macroId"],
            name="Setup v2",
            steps=[MacroStep(tool="project.rename", args={"name": "V2"})],
        ),
    )["macro"]
    assert atualizado["macroId"] == macro["macroId"]
    assert atualizado["name"] == "Setup v2"
    assert len(suite.list_macros(pid)["macros"]) == 1


def test_macro_inexistente_e_recusado(suite):
    pid = suite.create_project(ProjectCreate(name="MACRO3"))["projectId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.run_macro(pid, "naoexiste")
    assert caught.value.code == "MACRO_NOT_FOUND"


def test_macro_apaga(suite):
    pid = suite.create_project(ProjectCreate(name="MACRO4"))["projectId"]
    macro = _macro(suite, pid)
    suite.delete_macro(pid, macro["macroId"])
    assert suite.list_macros(pid)["macros"] == []
    with pytest.raises(EditorSuiteError):
        suite.delete_macro(pid, macro["macroId"])
