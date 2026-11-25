"""Jornada do usuario pela camada dos CONTROLLERS (suite lenta: usa FFmpeg).

Por que este arquivo existe: o bug "Arquivo nao encontrado no disco." ao
importar morava na fronteira QML -> Python (`str(QUrl)` no PySide6 devolve o
`repr`), nao no nucleo. `test_media_bin.py` cobria o nucleo e `test_timeline.py`
cobria a timeline — os dois passavam, e a interface estava quebrada.

O que estes testes fazem de diferente: percorrem o caminho completo como a
interface percorre, com `QUrl` de verdade no import, e terminam num MP4 no
disco. Um deles falhando significa que a pessoa clicou e nao aconteceu nada.

Rodar com `TESTES_COMPLETOS=1 pytest tests/test_jornada_desktop.py`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtCore = pytest.importorskip("PySide6.QtCore")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.export_controller import ExportController  # noqa: E402
from desktop.controllers.grade_controller import GradeController  # noqa: E402
from desktop.controllers.media_controller import MediaController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def _make_video(path: Path, segundos: float = 3.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"testsrc=duration={segundos}:size=640x360:rate=30",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={segundos}",
         "-shortest", str(path)]
    )


def _make_audio(path: Path, segundos: float = 3.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"sine=frequency=880:duration={segundos}", str(path)]
    )


def _espera(sinal, timeout_ms: int = 180_000) -> bool:
    """Roda o loop do Qt ate o sinal disparar. False = estourou o tempo."""
    loop = QtCore.QEventLoop()
    visto = {"ok": False}

    def _dispara(*_args) -> None:
        visto["ok"] = True
        loop.quit()

    sinal.connect(_dispara)
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    return visto["ok"]


@pytest.fixture()
def jornada(tmp_path):
    """Suite + projeto + midia importada pela VIA DO QML, prontos para editar."""
    _app()
    from editor_suite import ProjectCreate

    origem = tmp_path / "Meus Vídeos 2026"  # espaco e acento, como o perfil real
    video, trilha = origem / "clipe final.mp4", origem / "trilha sonora.wav"
    _make_video(video)
    _make_audio(trilha)

    suite = create_suite(tmp_path / "suite")
    projeto = suite.create_project(ProjectCreate(name="Jornada"))

    media = MediaController(suite)
    media.setProjectId(projeto["projectId"])
    erros: list[str] = []
    media.errorOccurred.connect(erros.append)
    # `FileDialog.selectedFiles` e `list<url>`: o slot recebe objetos QUrl.
    media.importFiles([QtCore.QUrl.fromLocalFile(str(video)),
                       QtCore.QUrl.fromLocalFile(str(trilha))])
    assert _espera(media.importFinished), "o import nao terminou"
    assert not erros, erros

    assets = {a["name"]: a for a in media._get_assets()}
    assert set(assets) == {"clipe final.mp4", "trilha sonora.wav"}

    yield suite, projeto["projectId"], media, assets, tmp_path
    shutdown_suite(suite)


def test_jornada_importa_e_manda_para_a_timeline(jornada):
    suite, project_id, media, assets, _tmp = jornada
    video, trilha = assets["clipe final.mp4"], assets["trilha sonora.wav"]

    assert video["kind"] == "video"
    assert (video["width"], video["height"]) == (640, 360)
    assert video["duration"] == pytest.approx(3.0, abs=0.2)
    assert trilha["duration"] == pytest.approx(3.0, abs=0.2)

    tl = TimelineController(suite)
    tl.setProjectId(project_id)
    erros: list[str] = []
    tl.errorOccurred.connect(erros.append)

    # Exatamente o que o DropArea do QML chama.
    assert tl.addClipFromAsset("video", video["assetId"], 0.0) is True
    assert tl.addClipFromAsset("music", trilha["assetId"], 0.0) is True
    assert not erros, erros

    trilhas = {t["trackId"]: t for t in tl.property("tracks")}
    assert len(trilhas["video"]["clips"]) == 1
    assert len(trilhas["music"]["clips"]) == 1
    assert tl.property("duration") > 0
    # Sem isto a timeline mostrava o id hexadecimal do clipe.
    assert trilhas["video"]["clips"][0]["label"] == "clipe final.mp4"


def test_jornada_edita_clipes(jornada):
    suite, project_id, _media, assets, _tmp = jornada
    tl = TimelineController(suite)
    tl.setProjectId(project_id)
    erros: list[str] = []
    tl.errorOccurred.connect(erros.append)
    assert tl.addClipFromAsset("video", assets["clipe final.mp4"]["assetId"], 0.0)
    assert tl.addClipFromAsset("music", assets["trilha sonora.wav"]["assetId"], 0.0)

    def clipes(track: str) -> list:
        return {t["trackId"]: t for t in tl.property("tracks")}[track]["clips"]

    clip_v = clipes("video")[0]["clipId"]
    clip_m = clipes("music")[0]["clipId"]

    assert tl.setClipVolume(clip_m, 0.6) is True
    assert tl.toggleClipMuted(clip_m) is True
    assert tl.setClipSpeed(clip_v, 1.5) is True
    assert tl.splitClip(clip_v, 1.0) is True
    assert len(clipes("video")) == 2
    assert tl.undoLast()["ok"] is True
    assert len(clipes("video")) == 1
    assert tl.redoLast()["ok"] is True
    assert len(clipes("video")) == 2
    assert tl.addTextClip("Bom dia", 0.5, 2.0) is True
    assert len(clipes("text")) == 1
    assert tl.moveClip(clip_m, 0.8) is True
    assert not erros, erros


def test_jornada_cor(jornada):
    suite, project_id, _media, _assets, _tmp = jornada
    grade = GradeController(suite)
    grade.setProjectId(project_id)
    erros: list[str] = []
    grade.errorOccurred.connect(erros.append)

    assert grade.setEnabled(True) is True
    presets = grade.presetIds()
    assert "cinema" in presets
    assert grade.applyPreset("cinema") is True
    assert grade.setField("contrast", 55.0) is True
    assert grade.isNeutral() is False
    assert grade.setEnabled(False) is True
    assert not erros, erros


def test_jornada_exporta_mp4(jornada):
    """O fim da jornada: a timeline vira arquivo no disco."""
    suite, project_id, _media, assets, tmp = jornada
    tl = TimelineController(suite)
    tl.setProjectId(project_id)
    assert tl.addClipFromAsset("video", assets["clipe final.mp4"]["assetId"], 0.0)
    assert tl.addClipFromAsset("music", assets["trilha sonora.wav"]["assetId"], 0.0)

    saida = tmp / "saida exportada"  # espaco no nome, de proposito
    saida.mkdir()

    export = ExportController(suite)
    export.setProjectId(project_id)
    erros: list[str] = []
    export.errorOccurred.connect(erros.append)
    falhas: list[str] = []
    export.exportFailed.connect(falhas.append)

    opcoes = export.exportOptions()
    assert opcoes.get("resolutions"), opcoes
    resolucoes = opcoes["resolutions"]
    escolhida = next((r for r in resolucoes if r.get("id") == "1080p"), resolucoes[0])
    container = (opcoes.get("containers") or [{"id": "mp4"}])[0]["id"]
    assert export.startExport(escolhida["id"], container, "cpu", 30.0, str(saida)) is True
    assert _espera(export.exportFinished, 300_000), falhas or export.property("message")
    assert not falhas, falhas

    destino = Path(export.property("outputPath"))
    assert destino.is_file(), destino
    assert destino.stat().st_size > 10_000, destino.stat().st_size


def test_jornada_recusa_remover_asset_em_uso(jornada):
    """Apagar midia usada corromperia o render: o nucleo recusa (409)."""
    suite, project_id, media, assets, _tmp = jornada
    tl = TimelineController(suite)
    tl.setProjectId(project_id)
    assert tl.addClipFromAsset("video", assets["clipe final.mp4"]["assetId"], 0.0)

    erros: list[str] = []
    media.errorOccurred.connect(erros.append)
    assert media.removeAsset(assets["clipe final.mp4"]["assetId"]) is False
    assert any("na timeline" in e for e in erros), erros
