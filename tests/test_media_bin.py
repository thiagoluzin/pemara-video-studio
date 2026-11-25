"""Fase 2: Media Bin — import local, metadados e remocao.

Suite LENTA (gera midia real com FFmpeg e sonda com ffprobe):
rode com `TESTES_COMPLETOS=1 pytest tests/test_media_bin.py`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtCore = pytest.importorskip("PySide6.QtCore")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.media_controller import MediaController  # noqa: E402
from desktop.controllers.project_controller import ProjectController  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    EditorSuiteError,
    ProjectCreate,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def _make_video(path: Path) -> None:
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=320x240:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-shortest",
            str(path),
        ],
        check=True,
    )


def _make_audio(path: Path) -> None:
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=880:duration=1",
            str(path),
        ],
        check=True,
    )


def _make_image(path: Path) -> None:
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:size=64x64:duration=1",
            "-frames:v",
            "1",
            str(path),
        ],
        check=True,
    )


@pytest.fixture()
def work():
    tmp = Path(tempfile.mkdtemp(prefix="pvs-mediabin-"))
    media = tmp / "origens"
    media.mkdir()
    _make_video(media / "aula.mp4")
    _make_audio(media / "voz.wav")
    _make_image(media / "capa.png")
    (media / "texto.txt").write_text("nao e midia", encoding="utf-8")
    suite = create_suite(tmp / "suite")
    project = suite.create_project(ProjectCreate(name="Bin"))
    yield suite, project["projectId"], media
    shutdown_suite(suite)
    shutil.rmtree(tmp, ignore_errors=True)


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def test_import_video_audio_foto_com_metadados(work):
    suite, project_id, media = work
    video = suite.add_local_file(project_id, media / "aula.mp4")
    assert video["kind"] == "video"
    assert video["duration"] == pytest.approx(1.0, abs=0.15)
    assert (video["width"], video["height"]) == (320, 240)
    assert video["source"] == "local-import"

    audio = suite.add_local_file(project_id, media / "voz.wav")
    assert audio["kind"] == "audio" and audio["duration"] > 0

    image = suite.add_local_file(project_id, media / "capa.png")
    assert image["kind"] == "image" and image["width"] == 64

    # Original intacto (secao 30) e copia dentro de media/.
    assert (media / "aula.mp4").is_file()
    project = suite.get_project(project_id)
    assert len(project["assets"]) == 3
    for asset in project["assets"]:
        copied = suite.asset_path(project_id, asset["assetId"])[0]
        assert (
            str(copied).replace("\\", "/").startswith(str(suite.projects_root).replace("\\", "/"))
        )


def test_import_rejeita_texto_e_arquivo_inexistente(work):
    suite, project_id, media = work
    with pytest.raises(EditorSuiteError) as exc:
        suite.add_local_file(project_id, media / "texto.txt")
    assert exc.value.code == "UNSUPPORTED_MEDIA"
    with pytest.raises(EditorSuiteError) as exc2:
        suite.add_local_file(project_id, media / "nao-existe.mp4")
    assert exc2.value.code == "MEDIA_NOT_FOUND"


# -- quantos assets UMA acao de importar cria ---------------------------
# Pergunta que nasceu de uma gravacao do usuario: a Biblioteca aparecia com
# DOIS cartoes identicos do mesmo arquivo (mesmo nome, mesma resolucao, mesma
# duracao). Ou o usuario importou duas vezes, ou uma acao estaria criando dois
# assets — e a segunda hipotese seria um defeito serio.
#
# Nao precisa de FFmpeg nem de arquivo de verdade: o que se mede e quantas
# vezes `add_local_file` e chamado e com que caminho.


class SuiteFalsaDeImport:
    """Suite minima que conta e acumula assets, como o nucleo faria."""

    def __init__(self) -> None:
        self.chamadas: list[str] = []
        self.assets: list[dict] = []

    def add_local_file(self, project_id: str, source, **kwargs) -> dict:
        caminho = str(source)
        self.chamadas.append(caminho)
        asset = {
            "assetId": f"id{len(self.chamadas)}",
            "name": Path(caminho).name,
            "kind": "video",
            "duration": 1.0,
            "width": 320,
            "height": 240,
            "size": 10,
        }
        self.assets.append(asset)
        return asset

    def ensure_asset_previews(self, project_id: str, asset_id: str) -> dict:
        return {}

    def get_project(self, project_id: str) -> dict:
        return {"assets": list(self.assets)}


def _controlador(suite) -> MediaController:
    _app()
    ctl = MediaController(suite)
    ctl.setProjectId("proj-1")
    return ctl


def test_uma_acao_de_importar_cria_um_asset_por_arquivo():
    """A pergunta direta: uma acao, um arquivo, UM asset."""
    suite = SuiteFalsaDeImport()
    ctl = _controlador(suite)

    resultado = ctl.importFilesBlocking(["D:/videos/aula.mp4"])

    assert resultado == {"imported": 1, "failed": []}
    assert suite.chamadas == ["D:/videos/aula.mp4"]
    assert len(ctl.assets) == 1


def test_uma_acao_com_varios_arquivos_cria_um_asset_cada():
    suite = SuiteFalsaDeImport()
    ctl = _controlador(suite)

    resultado = ctl.importFilesBlocking(["D:/a.mp4", "D:/b.mp4", "D:/c.png"])

    assert resultado["imported"] == 3
    assert len(suite.chamadas) == 3
    assert len(ctl.assets) == 3


def test_o_import_le_o_QUrl_que_o_QML_manda():
    """O QML entrega `list<url>`, nao strings.

    Se o slot usasse `str()` num `QUrl`, o PySide6 devolveria o `repr`
    (`"PySide6.QtCore.QUrl('file:///D:/...')"`), que nao e caminho nenhum — e o
    import morreria dizendo que o arquivo nao existe, com o arquivo no lugar.
    """
    suite = SuiteFalsaDeImport()
    ctl = _controlador(suite)

    urls = [QtCore.QUrl.fromLocalFile("D:/videos/clipe final.mp4")]
    resultado = ctl.importFilesBlocking(urls)

    assert resultado["imported"] == 1
    assert suite.chamadas == ["D:/videos/clipe final.mp4"]
    assert "QUrl" not in suite.chamadas[0]


def test_importar_o_mesmo_arquivo_duas_vezes_cria_dois_assets():
    """Contrato atual, fixado de proposito: o nucleo NAO deduplica.

    O frontend web (a referencia visual do projeto) tambem nao: cada envio
    vira um asset novo. Duas acoes de importar = dois assets, com ids
    diferentes. E isto que explica os dois cartoes identicos da gravacao — o
    usuario importou de novo porque o primeiro arrasto parecia nao ter feito
    nada (era o defeito do arrasto). Nao e defeito de importacao.

    Se um dia a decisao for deduplicar por `sourcePath`, este teste tem de
    mudar junto — de proposito.
    """
    suite = SuiteFalsaDeImport()
    ctl = _controlador(suite)

    ctl.importFilesBlocking(["D:/aula.mp4"])
    ctl.importFilesBlocking(["D:/aula.mp4"])

    assert len(suite.chamadas) == 2
    assert len(ctl.assets) == 2
    # Ids diferentes: sao dois assets, nao o mesmo contado duas vezes.
    assert len({a["assetId"] for a in ctl.assets}) == 2


def test_arquivo_que_falha_entra_em_failed_e_nao_vira_asset():
    class SuiteQueRecusa(SuiteFalsaDeImport):
        def add_local_file(self, project_id: str, source, **kwargs) -> dict:
            raise EditorSuiteError("MEDIA_NOT_FOUND", "Arquivo nao encontrado no disco.", 404)

    suite = SuiteQueRecusa()
    ctl = _controlador(suite)

    resultado = ctl.importFilesBlocking(["D:/nao-existe.mp4"])

    assert resultado["imported"] == 0
    assert len(resultado["failed"]) == 1
    assert resultado["failed"][0]["file"] == "nao-existe.mp4"
    assert "nao encontrado" in resultado["failed"][0]["error"]
    assert ctl.assets == []


def test_caminho_ilegivel_nao_conta_como_importado():
    """Entrada vazia e ignorada em silencio — e nao infla o contador."""
    suite = SuiteFalsaDeImport()
    ctl = _controlador(suite)

    resultado = ctl.importFilesBlocking(["", "   "])

    assert resultado == {"imported": 0, "failed": []}
    assert suite.chamadas == []


def test_remove_asset_e_protecao_em_uso(work):
    suite, project_id, media = work
    asset = suite.add_local_file(project_id, media / "aula.mp4")
    asset_id = asset["assetId"]

    revision = suite.get_project(project_id)["revision"]
    with_revision = suite.add_clip(
        project_id,
        ClipCreate(expectedRevision=revision, track="video", assetId=asset_id),
    )
    clip_id = with_revision["clips"][-1]["clipId"]
    with pytest.raises(EditorSuiteError) as exc:
        suite.remove_asset(project_id, asset_id)
    assert exc.value.code == "ASSET_IN_USE"

    revision2 = suite.get_project(project_id)["revision"]
    suite.delete_clip(project_id, clip_id, revision2)
    assert suite.remove_asset(project_id, asset_id)["ok"] is True
    assert suite.get_project(project_id)["assets"] == []


def test_bin_asset_plays_in_player(work):
    """Bin -> Player: copia interna reproduz de verdade (secao 92, midia simples)."""
    _app()
    from desktop.controllers.player_controller import PlayerController

    suite, project_id, media = work
    asset = suite.add_local_file(project_id, media / "aula.mp4")
    path, _meta = suite.asset_path(project_id, asset["assetId"])

    ctl = PlayerController()
    events: list = []
    loop = QtCore.QEventLoop()
    ctl.mediaLoaded.connect(lambda: (events.append("loaded"), loop.quit()))
    ctl.errorOccurred.connect(lambda m: (events.append(f"error:{m[:40]}"), loop.quit()))
    assert ctl.playFile(str(path)) is True
    QtCore.QTimer.singleShot(20000, loop.quit)
    loop.exec()

    assert events and events[0] == "loaded"
    assert ctl.property("playing") is True
    assert ctl.property("duration") == pytest.approx(1000, abs=150)
    ctl.stop()
    assert ctl.property("playing") is False


def test_trim_media_clip(work):
    """Aparar video: janela da fonte valida (secao 94 do plano)."""
    _app()
    from desktop.controllers.timeline_controller import TimelineController

    suite, project_id, media = work
    asset = suite.add_local_file(project_id, media / "aula.mp4")
    timeline = TimelineController(suite)
    timeline.setProjectId(project_id)
    assert timeline.addClipFromAsset("video", asset["assetId"], 0.0) is True
    clip_id = suite.get_project(project_id)["clips"][0]["clipId"]
    assert timeline.trimClip(clip_id, 0.2, 0.8) is True
    clip = suite.get_project(project_id)["clips"][0]
    assert clip["duration"] == pytest.approx(0.6, abs=0.01)
    assert clip["sourceStart"] == pytest.approx(0.2, abs=0.01)


def test_drop_audio_e_imagem_na_timeline(work):
    """FASE 7: DropArea -> addClipFromAsset por kind (voz + overlay)."""
    _app()
    from desktop.controllers.timeline_controller import TimelineController

    suite, project_id, media = work
    voice = suite.add_local_file(project_id, media / "voz.wav")
    cover = suite.add_local_file(project_id, media / "capa.png")
    timeline = TimelineController(suite)
    timeline.setProjectId(project_id)
    assert timeline.addClipFromAsset("voice", voice["assetId"], 2.0) is True
    assert timeline.addClipFromAsset("overlay", cover["assetId"], 1.0) is True
    # Kind trocado e recusado pelo nucleo (regra, nao bug).
    assert timeline.addClipFromAsset("voice", cover["assetId"], 0.0) is False
    project = suite.get_project(project_id)
    by_track = {c["track"]: c for c in project["clips"]}
    assert by_track["voice"]["timelineStart"] == pytest.approx(2.0)
    assert by_track["overlay"]["timelineStart"] == pytest.approx(1.0)


def test_add_asset_to_track_escolhe_a_trilha_pelo_tipo(work):
    """Biblioteca -> timeline SEM arrasto (duplo-clique / botao "+").

    Existe porque o drag-and-drop do Qt recusa EM SILENCIO quando o tipo MIME
    nao casa: o usuario arrasta e nada acontece, sem mensagem nenhuma. Este
    caminho nao tem intermediario.
    """
    _app()
    from desktop.controllers.timeline_controller import TimelineController

    suite, project_id, media = work
    video = suite.add_local_file(project_id, media / "aula.mp4")
    voz = suite.add_local_file(project_id, media / "voz.wav")
    capa = suite.add_local_file(project_id, media / "capa.png")

    timeline = TimelineController(suite)
    timeline.setProjectId(project_id)

    # Trilha vazia = o controller decide pelo tipo do arquivo.
    assert timeline.addAssetToTrack(video["assetId"], "") is True
    assert timeline.addAssetToTrack(voz["assetId"], "") is True
    assert timeline.addAssetToTrack(capa["assetId"], "") is True

    trilhas = {t["trackId"]: t["clips"] for t in timeline.property("tracks")}
    assert len(trilhas["video"]) == 2, "video e imagem caem na trilha de video"
    assert len(trilhas["voice"]) == 1, "audio cai na trilha de voz"
    assert {c["assetId"] for c in trilhas["video"]} == {video["assetId"], capa["assetId"]}

    # `timeline_start` negativo = usa o playhead.
    timeline.setPlayhead(4.0)
    assert timeline.addAssetToTrack(voz["assetId"], "", -1.0) is True
    voz_clips = {t["trackId"]: t["clips"] for t in timeline.property("tracks")}["voice"]
    assert voz_clips[-1]["timelineStart"] == pytest.approx(4.0, abs=0.01)


def test_add_asset_to_track_respeita_trilha_explicita_e_recusa_inexistente(work):
    """Trilha informada manda; arquivo fora da biblioteca e recusado."""
    _app()
    from desktop.controllers.timeline_controller import TimelineController

    suite, project_id, media = work
    voz = suite.add_local_file(project_id, media / "voz.wav")

    timeline = TimelineController(suite)
    timeline.setProjectId(project_id)

    erros: list[str] = []
    timeline.errorOccurred.connect(erros.append)

    # Trilha explicita vence a regra por tipo.
    assert timeline.addAssetToTrack(voz["assetId"], "music", 1.5) is True
    music = {t["trackId"]: t["clips"] for t in timeline.property("tracks")}["music"]
    assert music[0]["timelineStart"] == pytest.approx(1.5, abs=0.01)

    assert timeline.addAssetToTrack("nao-existe", "") is False
    assert erros and "biblioteca" in erros[-1].lower()

    # Sem projeto aberto tambem avisa, em vez de falhar calado.
    vazio = TimelineController(suite)
    assert vazio.addAssetToTrack(voz["assetId"], "") is False
    assert vazio.property("tracks") == []


def test_proxy_720p_e_playable_path(work):
    """FASE 12: proxy so acima de 720p; player usa proxy, export usa original."""
    import subprocess as _sp

    _app()
    from desktop.controllers.media_controller import MediaController

    suite, project_id, media = work
    big = media / "grande1080.mp4"
    _sp.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=1920x1080:rate=10",
            str(big),
        ],
        check=True,
    )
    asset = suite.add_local_file(project_id, big)
    assert asset.get("proxyPath", "") == ""
    rendered = suite.create_proxy(project_id, asset["assetId"])
    assert rendered["proxyPath"].endswith("_720p.mp4")
    probe = _sp.run(
        [
            FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=height",
            "-of",
            "csv=p=0",
            str(suite.projects_root / project_id / rendered["proxyPath"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "720"
    # Idempotente: segunda chamada reusa sem re-render.
    assert suite.create_proxy(project_id, asset["assetId"])["proxyPath"] == rendered["proxyPath"]

    ctl = MediaController(suite)
    ctl.setProjectId(project_id)
    assert ctl.property("assets")[0].get("hasProxy") in (True, False)
    playable = ctl.playablePath(asset["assetId"])
    assert playable.endswith("_720p.mp4")
    # Video pequeno: sem proxy, playable = original.
    small = suite.add_local_file(project_id, media / "aula.mp4")
    assert suite.create_proxy(project_id, small["assetId"]).get("proxyPath", "") == ""
    assert ctl.playablePath(small["assetId"]).endswith(".mp4")
    assert "720p" not in ctl.playablePath(small["assetId"])
    # Audio nao tem proxy.
    audio = suite.add_local_file(project_id, media / "voz.wav")
    with pytest.raises(EditorSuiteError) as exc:
        suite.create_proxy(project_id, audio["assetId"])
    assert exc.value.code == "PROXY_VIDEO_ONLY"


def test_thumbs_e_waveform_no_cache(work):
    """FASE 13: thumb jpg 320px + picos normalizados; audio sem thumb."""
    import json as _json

    _app()
    from desktop.controllers.timeline_controller import TimelineController

    suite, project_id, media = work
    video = suite.add_local_file(project_id, media / "aula.mp4")
    voice = suite.add_local_file(project_id, media / "voz.wav")
    suite.ensure_asset_previews(project_id, video["assetId"])
    suite.ensure_asset_previews(project_id, voice["assetId"])

    thumb = suite.asset_preview_file(project_id, video["assetId"], "thumb")
    assert thumb is not None and thumb.suffix == ".jpg"
    probe = subprocess.run(
        [
            FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width",
            "-of",
            "csv=p=0",
            str(thumb),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "320"
    assert suite.asset_preview_file(project_id, voice["assetId"], "thumb") is None

    wave = suite.asset_preview_file(project_id, voice["assetId"], "wave")
    assert wave is not None and wave.suffix == ".json"
    payload = _json.loads(wave.read_text(encoding="utf-8"))
    assert len(payload["peaks"]) == 200
    assert all(0.0 <= p <= 1.0 for p in payload["peaks"])
    assert max(payload["peaks"]) > 0.1  # sine tem energia de verdade

    timeline = TimelineController(suite)
    timeline.setProjectId(project_id)
    assert timeline.addClipFromAsset("voice", voice["assetId"], 0.0) is True
    clip_id = suite.get_project(project_id)["clips"][0]["clipId"]
    peaks = timeline.peaksForClip(clip_id)
    assert 0 < len(peaks) <= 160 and max(peaks) > 0
    assert timeline.peaksForClip("inexistente") == []

    thumb.unlink()
    wave.unlink()
    media_controller = MediaController(suite)
    media_controller.setProjectId(project_id)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        QtCore.QCoreApplication.processEvents()
        restored_thumb = suite.asset_preview_file(project_id, video["assetId"], "thumb")
        restored_wave = suite.asset_preview_file(project_id, voice["assetId"], "wave")
        if (restored_thumb is not None and restored_wave is not None
                and media_controller.assets[0]["thumbUrl"].startswith("file:")):
            break
        time.sleep(0.02)
    assert restored_thumb is not None and restored_wave is not None
    assert media_controller.assets[0]["thumbUrl"].startswith("file:")
    restored_peaks = timeline.peaksForClip(clip_id)
    assert restored_peaks and max(restored_peaks) > 0


def test_controller_import_threaded_com_sinais(work):
    _app()
    suite, project_id, media = work
    projects = ProjectController(suite)
    assert projects.openProject(project_id) is True
    ctl = MediaController(suite)
    ctl.setProjectId(project_id)

    seen: dict = {}
    errors: list = []
    progress: list[tuple[str, int, str]] = []
    loop = QtCore.QEventLoop()
    ctl.importFinished.connect(lambda ok, failed: (seen.update(ok=ok, failed=failed), loop.quit()))
    ctl.errorOccurred.connect(errors.append)
    ctl.importProgress.connect(lambda file, percent, phase: progress.append((file, percent, phase)))
    ctl.importFiles(
        [
            (media / "aula.mp4").as_uri(),
            str(media / "voz.wav"),
            str(media / "texto.txt"),  # invalido: conta como falha, nao trava
        ]
    )
    QtCore.QTimer.singleShot(30000, loop.quit)
    loop.exec()

    assert seen == {"ok": 2, "failed": 1}
    assert any(percent > 0 and phase == "copy" for _, percent, phase in progress)
    assert any(phase == "preview" for _, _, phase in progress)
    assert len(ctl.property("assets")) == 2
    assert any("texto.txt" in e for e in errors)

    asset_id = ctl.property("assets")[0]["assetId"]
    assert ctl.removeAsset(asset_id) is True
    assert len(ctl.property("assets")) == 1
    assert ctl.assetPath(ctl.property("assets")[0]["assetId"]) != ""


def test_controller_cancela_importacao_longa_e_notifica_qml():
    _app()

    class SuiteLenta:
        def add_local_file(
            self,
            project_id,
            source,
            *,
            progress_callback,
            cancel_event,
            processing_progress=None,
        ):
            progress_callback(0, 1024 * 1024)
            if not cancel_event.wait(5):
                raise AssertionError("cancelamento nao chegou ao importador")
            raise EditorSuiteError(
                "IMPORT_CANCELLED", "Importacao cancelada pelo usuario.", 409
            )

        def ensure_asset_previews(self, project_id, asset_id):
            raise AssertionError("uma importacao cancelada nao gera previa")

        def get_project(self, project_id):
            return {"assets": []}

    ctl = MediaController(SuiteLenta())
    ctl.setProjectId("proj-1")
    loop = QtCore.QEventLoop()
    observed = {"cancel_requested": 0, "cancelled": 0}
    result = {}

    def cancel_on_progress(_file, _percent, phase):
        if phase == "copy":
            ctl.cancelImport()

    ctl.importProgress.connect(cancel_on_progress)
    ctl.importCancelRequested.connect(
        lambda: observed.update(cancel_requested=observed["cancel_requested"] + 1)
    )
    ctl.importCancelled.connect(
        lambda: observed.update(cancelled=observed["cancelled"] + 1)
    )
    ctl.importFinished.connect(
        lambda imported, failed: (result.update(imported=imported, failed=failed), loop.quit())
    )

    ctl.importFiles(["D:/videos/long.mkv"])
    QtCore.QTimer.singleShot(5000, loop.quit)
    loop.exec()

    assert result == {"imported": 0, "failed": 0}
    assert observed == {"cancel_requested": 1, "cancelled": 1}


# ---------------------------------------------------------------------
# Proxy Manager (plano Premiere, itens 247-251): presets, toggle
# [ ORIGINAL ] <-> [ PROXY ], attach/detach e automatico no import.
# ---------------------------------------------------------------------

def _make_hd(path: Path, size: str = "1280x720") -> None:
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration=1:size={size}:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-shortest",
            str(path),
        ],
        check=True,
    )


def _altura_do_proxy(suite, project_id, rel: str) -> str:
    probe = subprocess.run(
        [
            FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=height",
            "-of",
            "csv=p=0",
            str(suite.projects_root / project_id / rel),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return probe.stdout.strip()


def test_proxy_presets_geram_alturas_certas(work):
    """Item 248: 540p/720p/1080p com a altura medida no arquivo final."""
    suite, project_id, media = work
    fullhd = media / "fullhd.mp4"
    _make_hd(fullhd, "1920x1080")
    asset = suite.add_local_file(project_id, fullhd)

    p540 = suite.create_proxy(project_id, asset["assetId"], "540p")
    assert p540["proxyPath"].endswith("_540p.mp4")
    assert p540["proxyPreset"] == "540p"
    assert _altura_do_proxy(suite, project_id, p540["proxyPath"]) == "540"

    # 1080p de uma fonte 1080p nao precisa (mesma altura): fonte maior.
    qhd = media / "qhd.mp4"
    _make_hd(qhd, "2560x1440")
    asset_qhd = suite.add_local_file(project_id, qhd)
    p1080 = suite.create_proxy(project_id, asset_qhd["assetId"], "1080p")
    assert p1080["proxyPath"].endswith("_1080p.mp4")
    assert _altura_do_proxy(suite, project_id, p1080["proxyPath"]) == "1080"

    # Preset desconhecido cai no 720p em vez de quebrar.
    pdefault = suite.create_proxy(project_id, asset_qhd["assetId"], "8k-que-nao-existe")
    assert pdefault["proxyPath"].endswith("_720p.mp4")
    assert pdefault["proxyPreset"] == "720p"


def test_proxy_toggle_original_vs_proxy(work):
    """Item 250: desligado, o player recebe o original mesmo com proxy."""
    _app()
    suite, project_id, media = work
    hd = media / "hd720.mp4"
    _make_hd(hd, "1280x720")
    asset = suite.add_local_file(project_id, hd)
    # 720p exato nao precisa de proxy 720p: usa preset menor para o teste.
    gerado = suite.create_proxy(project_id, asset["assetId"], "540p")
    assert gerado["proxyPath"] != ""

    ctl = MediaController(suite)
    ctl.setProjectId(project_id)
    assert ctl.playablePath(asset["assetId"]).endswith("_540p.mp4")

    assert ctl.setProxyEnabled(False) is True
    assert ctl.property("proxySettings")["proxyEnabled"] is False
    assert "_540p" not in ctl.playablePath(asset["assetId"])

    assert ctl.setProxyEnabled(True) is True
    assert ctl.playablePath(asset["assetId"]).endswith("_540p.mp4")


def test_proxy_detach_e_attach(work):
    """Item 249: desanexar limpa tudo; anexar aceita proxy pronto de fora."""
    suite, project_id, media = work
    hd = media / "hd720b.mp4"
    _make_hd(hd, "1280x720")
    asset = suite.add_local_file(project_id, hd)
    gerado = suite.create_proxy(project_id, asset["assetId"], "540p")
    caminho = suite.projects_root / project_id / gerado["proxyPath"]
    assert caminho.is_file()

    limpo = suite.detach_proxy(project_id, asset["assetId"])
    assert limpo.get("proxyPath", "") == ""
    assert not caminho.is_file()
    assert suite.proxy_path(project_id, asset["assetId"])[0] is None

    # Anexa um proxy externo (copia para dentro; original de fora intacto).
    externo = media / "proxy_externo.mp4"
    _make_hd(externo, "640x360")
    anexado = suite.attach_proxy(project_id, asset["assetId"], externo)
    assert anexado["proxyPath"].endswith("_custom.mp4")
    assert externo.is_file()  # o de fora nao foi movido
    assert suite.proxy_path(project_id, asset["assetId"])[0] is not None

    # Remover o asset leva o proxy junto (sem orfao no disco).
    suite.remove_asset(project_id, asset["assetId"])
    assert list((suite.projects_root / project_id / "proxies").glob(f"{asset['assetId']}_*.mp4")) == []


def test_proxy_automatico_no_import(work):
    """Item 251: acima do limiar gera sozinho; abaixo entra sem proxy."""
    _app()
    suite, project_id, media = work
    hd = media / "auto1080.mp4"
    _make_hd(hd, "1920x1080")

    revisao = int(suite.get_project(project_id).get("revision") or 0)
    cfg = suite.set_proxy_settings(
        project_id,
        {"expectedRevision": revisao, "autoProxy": "720p+", "proxyPreset": "540p"},
    )
    assert cfg["autoProxy"] == "720p+" and cfg["proxyPreset"] == "540p"

    grande = suite.add_local_file(project_id, hd)
    assert grande.get("proxyPath", "") != ""
    assert grande.get("proxyPreset") == "540p"

    pequeno = suite.add_local_file(project_id, media / "aula.mp4")
    assert pequeno.get("proxyPath", "") == ""

    # Valores invalidos normalizam em vez de quebrar projeto antigo.
    revisao2 = int(suite.get_project(project_id).get("revision") or 0)
    cfg2 = suite.set_proxy_settings(
        project_id,
        {"expectedRevision": revisao2, "autoProxy": "tanto-faz", "proxyPreset": "xx"},
    )
    assert cfg2["autoProxy"] == "off" and cfg2["proxyPreset"] == "720p"
