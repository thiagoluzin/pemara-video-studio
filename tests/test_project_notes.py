"""Itens 374/375/376: anotacoes do projeto, comentarios e marcadores de review."""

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
from editor_suite import MarkerCreate, MarkerPatch, ProjectCreate, ProjectNotes  # noqa: E402


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _pid(suite):
    return suite.create_project(ProjectCreate(name="NOTAS"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def test_notes_do_projeto(suite):
    pid = _pid(suite)
    assert suite.get_project_notes(pid)["notes"] == ""
    suite.set_project_notes(
        pid, ProjectNotes(expectedRevision=_rev(suite, pid), notes="Revisar o ato 2")
    )
    assert suite.get_project_notes(pid)["notes"] == "Revisar o ato 2"


def test_marcador_de_comentario(suite):
    pid = _pid(suite)
    suite.add_marker(
        pid,
        MarkerCreate(
            expectedRevision=_rev(suite, pid),
            time=1.0,
            kind="comment",
            description="Cortar o silencio aqui",
        ),
    )
    marcador = suite.get_project(pid)["markers"][0]
    assert marcador["kind"] == "comment"
    assert marcador["description"] == "Cortar o silencio aqui"


def test_marcador_de_review_comeca_pendente_e_muda_de_estado(suite):
    pid = _pid(suite)
    suite.add_marker(
        pid,
        MarkerCreate(expectedRevision=_rev(suite, pid), time=2.0, kind="review"),
    )
    marcador = suite.get_project(pid)["markers"][0]
    assert marcador["kind"] == "review"
    assert marcador["status"] == "pending"
    suite.patch_marker(
        pid,
        marcador["markerId"],
        MarkerPatch(expectedRevision=_rev(suite, pid), status="approved"),
    )
    assert suite.get_project(pid)["markers"][0]["status"] == "approved"
