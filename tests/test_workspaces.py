"""Itens 282-289: workspaces de layout (nucleo, sem FFmpeg)."""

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
from editor_suite import WorkspaceSave  # noqa: E402


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def test_workspaces_de_fabrica(suite):
    info = suite.list_workspaces()
    fabrica = [item for item in info["items"] if item["builtin"]]
    assert {item["id"] for item in fabrica} >= {
        "editing",
        "color",
        "audio",
        "graphics",
        "captions",
    }
    assert info["active"] == "editing"
    assert info["customCount"] == 0


def test_salva_aplica_e_apaga(suite):
    info = suite.save_workspace(
        WorkspaceSave(name="Meu layout", layout={"timeline": True, "qc": False})
    )
    assert info["customCount"] == 1
    custom = next(item for item in info["items"] if not item["builtin"])
    assert custom["name"] == "Meu layout"
    assert custom["layout"]["qc"] is False
    assert info["active"] == custom["id"]

    aplicado = suite.apply_workspace(custom["id"])
    assert aplicado["layout"]["qc"] is False

    # Aplicar um de fabrica volta o layout padrao.
    padrao = suite.apply_workspace("editing")
    assert all(padrao["layout"].values())

    # Apagar so vale para os do usuario.
    with pytest.raises(EditorSuiteError) as caught:
        suite.delete_workspace("editing")
    assert caught.value.code == "WORKSPACE_BUILTIN"

    depois = suite.delete_workspace(custom["id"])
    assert depois["customCount"] == 0


def test_reset_limpa_os_do_usuario(suite):
    suite.save_workspace(WorkspaceSave(name="A", layout={}))
    suite.save_workspace(WorkspaceSave(name="B", layout={}))
    info = suite.reset_workspaces()
    assert info["customCount"] == 0
    assert info["active"] == "editing"


def test_workspace_inexistente_e_recusado(suite):
    with pytest.raises(EditorSuiteError) as caught:
        suite.apply_workspace("naoexiste")
    assert caught.value.code == "WORKSPACE_NOT_FOUND"
