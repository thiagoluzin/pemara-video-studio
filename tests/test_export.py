"""Fase 5: ExportController — opcoes e guards sem render (suite rapida).

Render real vive em `tests/test_export_desktop.py` (lento: FFmpeg).
"""

from __future__ import annotations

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
from desktop.controllers.export_controller import ExportController  # noqa: E402
from editor_suite import ClipCreate, ProjectCreate, RegionPatch  # noqa: E402


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


@pytest.fixture()
def ctl(tmp_path):
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    project = suite.create_project(ProjectCreate(name="EXP"))
    controller = ExportController(suite)
    controller.setProjectId(project["projectId"])
    yield suite, controller, project["projectId"]
    shutdown_suite(suite)


def test_defaults_e_opcoes(ctl):
    _suite, controller, _pid = ctl
    assert controller.property("state") == "idle"
    assert controller.property("progress") == 0
    assert controller.property("message") == ""
    assert controller.property("outputPath") == ""
    opts = controller.exportOptions()
    assert [r["id"] for r in opts["resolutions"]][:3] == ["source", "480p", "720p"]
    assert 30.0 in opts["fps"]
    assert "mp4" in [c["id"] for c in opts["containers"]]
    assert isinstance(opts["nvencAvailable"], bool)


def test_guards_sem_render(tmp_path):
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    try:
        controller = ExportController(suite)
        errors: list = []
        controller.errorOccurred.connect(errors.append)
        assert controller.startExport("480p", "mp4", "cpu", 30.0, "") is False
        assert controller.cancelExport() is False
        assert controller.openOutput() is False
        assert controller.revealOutput() is False
        assert len(errors) == 3  # start/open/reveal; cancel e silencioso
    finally:
        shutdown_suite(suite)


@pytest.mark.parametrize("width,height,fps", [(3840, 2160, 60), (1080, 1920, 29.97), (720, 1280, 23.976)])
def test_export_defaults_follow_project_without_mutating_presets(ctl, width, height, fps):
    suite, controller, _ = ctl
    before = suite.export_options()
    pid = suite.create_project(ProjectCreate(name="Formato", width=width, height=height, fps=fps))["projectId"]
    controller.setProjectId(pid)
    options = controller.exportOptions()
    assert options["projectFps"] == fps
    assert fps in options["fps"]
    assert options["fps"].count(fps) == 1
    assert options["projectDefaultsKey"].startswith(pid + ":")
    assert f"{width}×{height}" in options["resolutions"][0]["label"]
    assert suite.export_options() == before


def test_export_dialog_qml_existe_e_respeita_regra():
    qml = REPO_ROOT / "desktop" / "qml" / "ExportDialog.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "controller" in text
    assert "ProgressBar" in text  # progresso real (secao 80)
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in text
    # Itens 125/126: queima da legenda e sidecar no dialogo.
    for needed in (
        "Queimar legendas",
        "setBurnCaptions",
        "setCaptionSidecar",
        "Arquivo de legenda",
    ):
        assert needed in text, f"faltou {needed} no ExportDialog"


def test_opcoes_de_legenda_burn_e_sidecar(ctl):
    _suite, controller, _pid = ctl
    # Item 125: por padrao queima a legenda no video.
    assert controller.property("burnCaptions") is True
    controller.setBurnCaptions(False)
    assert controller.property("burnCaptions") is False
    # Item 126: por padrao sem sidecar; aceita so formatos de legenda.
    assert controller.property("captionSidecar") == ""
    controller.setCaptionSidecar("VTT")
    assert controller.property("captionSidecar") == "vtt"
    controller.setCaptionSidecar("txt")
    assert controller.property("captionSidecar") == ""


def test_opcao_regiao_in_out(ctl):
    """Item 364: Render In/Out comeca desligado e so espelha o core."""
    _suite, controller, _pid = ctl
    # Sem regiao marcada o controller devolve mapa vazio (a opcao no QML
    # fica desabilitada) e a flag comeca em False.
    assert controller.property("region") == {}
    assert controller.property("regionOnly") is False
    controller.setRegionOnly(True)
    assert controller.property("regionOnly") is True
    controller.setRegionOnly(True)  # repetir nao emite de novo
    controller.setRegionOnly(False)
    assert controller.property("regionOnly") is False


def test_export_sem_regiao_falha_na_hora(ctl):
    """Item 364: REGION_EMPTY antes de enfileirar, nao no fim do render."""
    _suite, controller, _pid = ctl
    errors: list = []
    controller.errorOccurred.connect(errors.append)
    controller.setRegionOnly(True)
    assert controller.startExport("480p", "mp4", "cpu", 30.0, "") is False
    assert errors and "regiao" in errors[-1].lower(), errors
    # O estado nao saiu de idle: nada foi enfileirado.
    assert controller.property("state") == "idle"


def test_regiao_e_relida_quando_o_projeto_muda(ctl):
    """Item 364: refreshRegion espelha project["region"] do core."""
    suite, controller, pid = ctl
    controller.refreshRegion()
    assert controller.property("region") == {}
    current = suite.get_project(pid)
    suite.set_region(
        pid,
        RegionPatch(
            expectedRevision=int(current["revision"]), regionIn=1.5, regionOut=4.0
        ),
    )
    controller.refreshRegion()
    regiao = controller.property("region")
    assert regiao["in"] == pytest.approx(1.5)
    assert regiao["out"] == pytest.approx(4.0)
    # Trocar de projeto limpa a regiao (projeto novo nao herda nada).
    outro = suite.create_project(ProjectCreate(name="Outro"))
    controller.setProjectId(outro["projectId"])
    assert controller.property("region") == {}


def test_sidecar_de_legendas_recortado_na_regiao(ctl, tmp_path):
    """Item 364: o SRT acompanha o recorte e re-basa o tempo em 0."""
    suite, controller, pid = ctl
    current = suite.get_project(pid)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=int(current["revision"]),
            track="caption",
            text="Antes da regiao",
            timelineStart=0.2,
            duration=0.6,
        ),
    )
    current = suite.get_project(pid)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=int(current["revision"]),
            track="caption",
            text="Cruzando a borda",
            timelineStart=1.2,
            duration=1.0,
        ),
    )
    alvo = tmp_path / "video.mp4"
    saida = suite.write_caption_sidecar(
        suite.get_project(pid), alvo, "srt", window=(1.5, 3.0)
    )
    assert saida and saida["count"] == 1, saida
    texto = Path(saida["path"]).read_text(encoding="utf-8")
    assert "Cruzando a borda" in texto
    assert "00:00:00,000" in texto  # re-basado no In da regiao
    Path(saida["path"]).unlink(missing_ok=True)


def test_export_dialog_qml_mostra_regiao_in_out():
    """Item 364: o dialogo de Exportar expoe o Render In/Out."""
    qml = REPO_ROOT / "desktop" / "qml" / "ExportDialog.qml"
    text = qml.read_text(encoding="utf-8")
    for needed in (
        "Somente a região In/Out",
        "setRegionOnly",
        "refreshRegion",
        "regionOnly",
    ):
        assert needed in text, f"faltou {needed} no ExportDialog"


@pytest.mark.parametrize("size", [-1, float("nan"), float("inf")])
def test_export_size_rejects_invalid_values(ctl, size):
    _, controller, _ = ctl
    assert controller.compressionInfo("original", size)["error"]
    assert not controller.startExport("source", "mp4", "cpu", 30, "", "original", size)


def test_destination_write_failure_is_actionable(ctl, tmp_path, monkeypatch):
    import editor_core.render as render
    _, controller, _ = ctl
    def fail(**_kwargs):
        raise FileNotFoundError("destination inaccessible")
    monkeypatch.setattr(render.tempfile, "TemporaryFile", fail)
    errors = []
    controller.errorOccurred.connect(errors.append)
    assert not controller.startExport("source", "mp4", "cpu", 30, str(tmp_path))
    assert "OUTPUT_NOT_WRITABLE" in errors[-1]
    assert "outra pasta" in errors[-1]
    assert controller.state == "idle"


def test_export_destination_decodes_folder_url(ctl, tmp_path):
    from PySide6.QtCore import QUrl
    _, controller, _ = ctl
    path = str(tmp_path / "Vídeos com espaço")
    assert Path(controller.outputDirectoryPath(QUrl.fromLocalFile(path))) == Path(path)
    assert Path(controller.outputDirectoryPath(QUrl.fromLocalFile(path).toString())) == Path(path)
