"""Item 22: marcadores — tipos, duracao, descricao, metadados e navegacao.

Marcador de clipe (`clipId`) acompanha o clipe; sem `clipId` o marcador e da
SEQUENCIA. Navegar (proximo/anterior) e o que faz o marcador servir para algo
alem de enfeitar a regua.

Sem FFmpeg: usa o nucleo direto (suite real, projeto em tmp).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    MarkerCreate,
    MarkerPatch,
    ProjectCreate,
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    project = s.create_project(ProjectCreate(name="MARKERS"))
    yield s, project["projectId"]
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _markers(suite, pid):
    return suite.get_project(pid).get("markers") or []


def _add(suite, pid, **kw):
    return suite.add_marker(pid, MarkerCreate(expectedRevision=_rev(suite, pid), **kw))


# -- criacao ------------------------------------------------------------


def test_marcador_de_sequencia_tem_campos_padrao(suite):
    s, pid = suite
    _add(s, pid, time=3.0, label="Corte")
    marker = _markers(s, pid)[0]
    assert marker["time"] == pytest.approx(3.0)
    assert marker["label"] == "Corte"
    assert marker["kind"] == "sequence"
    assert marker["color"] == "accent"
    assert "clipId" not in marker


def test_marcador_com_tipo_duracao_e_descricao(suite):
    s, pid = suite
    _add(
        s,
        pid,
        time=1.0,
        kind="chapter",
        duration=2.5,
        description="Abertura",
        url="https://exemplo/doc",
    )
    marker = _markers(s, pid)[0]
    assert marker["kind"] == "chapter"
    assert marker["duration"] == pytest.approx(2.5)
    assert marker["description"] == "Abertura"
    assert marker["url"] == "https://exemplo/doc"


def test_marcador_de_clipe_guarda_o_clipe(suite):
    s, pid = suite
    clip = s.add_clip(
        pid,
        ClipCreate(expectedRevision=_rev(s, pid), track="text", text="Oi", duration=3.0),
    )
    clip_id = clip["clips"][-1]["clipId"]
    _add(s, pid, time=1.0, kind="clip", clipId=clip_id)
    assert _markers(s, pid)[0]["clipId"] == clip_id
    assert _markers(s, pid)[0]["kind"] == "clip"


def test_marcador_de_clipe_sem_clipe_existente_recusa(suite):
    s, pid = suite
    with pytest.raises(EditorSuiteError):
        _add(s, pid, time=1.0, kind="clip", clipId="naoexiste1")


def test_tipo_clip_sem_clipid_vira_sequencia(suite):
    """Sem clipId nao existe marcador de clipe: cai para sequencia."""
    s, pid = suite
    _add(s, pid, time=1.0, kind="clip")
    assert _markers(s, pid)[0]["kind"] == "sequence"


def test_tipo_invalido_e_barrado_na_fronteira(suite):
    s, pid = suite
    with pytest.raises(ValidationError):
        MarkerCreate(expectedRevision=_rev(s, pid), time=1.0, kind="invalido")


def test_marcadores_ficam_ordenados_por_tempo(suite):
    s, pid = suite
    _add(s, pid, time=9.0)
    _add(s, pid, time=2.0)
    _add(s, pid, time=5.0)
    assert [m["time"] for m in _markers(s, pid)] == [2.0, 5.0, 9.0]


# -- edicao -------------------------------------------------------------


def test_patch_muda_label_cor_e_descricao(suite):
    s, pid = suite
    _add(s, pid, time=4.0, label="Antes")
    marker_id = _markers(s, pid)[0]["markerId"]
    s.patch_marker(
        pid,
        marker_id,
        MarkerPatch(
            expectedRevision=_rev(s, pid),
            label="Depois",
            color="red",
            description="Revisar",
        ),
    )
    marker = _markers(s, pid)[0]
    assert marker["label"] == "Depois"
    assert marker["color"] == "red"
    assert marker["description"] == "Revisar"


def test_patch_de_duracao_e_clear_duration(suite):
    s, pid = suite
    _add(s, pid, time=4.0)
    marker_id = _markers(s, pid)[0]["markerId"]
    s.patch_marker(
        pid, marker_id, MarkerPatch(expectedRevision=_rev(s, pid), duration=1.5)
    )
    assert _markers(s, pid)[0]["duration"] == pytest.approx(1.5)
    s.patch_marker(
        pid, marker_id, MarkerPatch(expectedRevision=_rev(s, pid), clearDuration=True)
    )
    assert "duration" not in _markers(s, pid)[0]


def test_patch_de_marcador_inexistente_recusa(suite):
    s, pid = suite
    with pytest.raises(EditorSuiteError):
        s.patch_marker(
            pid, "naoexiste1", MarkerPatch(expectedRevision=_rev(s, pid), label="x")
        )


def test_patch_reordena_ao_mudar_o_tempo(suite):
    s, pid = suite
    _add(s, pid, time=2.0, label="A")
    _add(s, pid, time=8.0, label="B")
    primeiro = _markers(s, pid)[0]["markerId"]
    s.patch_marker(
        pid, primeiro, MarkerPatch(expectedRevision=_rev(s, pid), time=9.0)
    )
    assert [m["label"] for m in _markers(s, pid)] == ["B", "A"]


# -- navegacao (controller) ---------------------------------------------


def _controller(s, pid):
    from desktop.controllers.timeline_controller import TimelineController

    ctl = TimelineController(s)
    ctl.setProjectId(pid)
    return ctl


def test_navegar_para_o_proximo_e_o_anterior_marcador(suite):
    """Marcador que nao da para alcancar so enfeita a regua."""
    s, pid = suite
    _add(s, pid, time=2.0)
    _add(s, pid, time=7.0)
    ctl = _controller(s, pid)
    ctl.refresh()

    ctl.setPlayhead(0.0)
    assert ctl.goToNextMarker() == pytest.approx(2.0)
    assert ctl.goToNextMarker() == pytest.approx(7.0)
    # Acabou: nao ha proximo nem anterior alem das pontas.
    assert ctl.goToNextMarker() == pytest.approx(-1.0)
    assert ctl.goToPreviousMarker() == pytest.approx(2.0)
    assert ctl.goToPreviousMarker() == pytest.approx(-1.0)


def test_navegar_sem_marcador_devolve_menos_um(suite):
    s, pid = suite
    ctl = _controller(s, pid)
    ctl.setPlayhead(1.0)
    assert ctl.goToNextMarker() == pytest.approx(-1.0)
    assert ctl.goToPreviousMarker() == pytest.approx(-1.0)


def test_update_marker_pelo_controller(suite):
    s, pid = suite
    _add(s, pid, time=3.0, label="Antes")
    ctl = _controller(s, pid)
    ctl.refresh()
    marker_id = ctl.property("markers")[0]["markerId"]
    assert ctl.updateMarker(marker_id, {"label": "Depois", "color": "red"}) is True
    assert _markers(s, pid)[0]["label"] == "Depois"
    assert _markers(s, pid)[0]["color"] == "red"


def test_update_marker_com_campos_vazios_recusa(suite):
    s, pid = suite
    _add(s, pid, time=3.0)
    ctl = _controller(s, pid)
    ctl.refresh()
    marker_id = ctl.property("markers")[0]["markerId"]
    erros: list = []
    ctl.errorOccurred.connect(erros.append)
    assert ctl.updateMarker(marker_id, {}) is False
    assert erros
