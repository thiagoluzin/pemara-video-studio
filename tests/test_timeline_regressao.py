"""Regressao com video de verdade: secoes 18 a 21 do plano de correcao.

Um arquivo 2560x1440, 60 fps, 490 frames, H.264 passa pelo fluxo inteiro --
importar, jogar na V1, cortar no frame 120, desfazer, refazer, juntar e
exportar -- e o resultado e conferido FRAME A FRAME, nao "por perto".

Por que o arquivo e gerado: o arquivo do plano
(`Shiryu x Gordon-2560x1440-20260917-003535.mp4`) nao estava no disco quando
esta regressao foi escrita. O teste gera um equivalente com lavfi, com as
MESMAS especificacoes (2560x1440 / 60 fps / 490 frames / H.264 + AAC). Para
rodar sobre o arquivo original, basta apontar a variavel de ambiente
`PVS_VIDEO_REGRESSAO` para ele -- o teste usa o arquivo apontado em vez de
gerar um.

Exige FFmpeg e codifica de verdade, entao NAO esta em MODULOS_RAPIDOS: roda
com `TESTES_COMPLETOS=1`. A reproducao no player (QtMultimedia) fica de fora
daqui de proposito -- ela e provada pelo `--checkpoint` (`steps.played`).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_core.time_model import frame_to_time, time_to_frame  # noqa: E402
from editor_suite import ProjectCreate, RenderCreate  # noqa: E402

# As especificacoes do arquivo de regressao (secao 19).
LARGURA = 2560
ALTURA = 1440
FPS = 60.0
FRAMES = 490
DURACAO = FRAMES / FPS  # 8,166666...
FRAME_DO_CORTE = 120  # secao 20

VARIAVEL_DO_ARQUIVO = "PVS_VIDEO_REGRESSAO"


def _app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])


def _ffmpeg():
    caminho = resolve_ffmpeg()
    if Path(caminho).is_file() or shutil.which(caminho):
        return caminho
    return ""


@pytest.fixture(scope="module")
def video_de_regressao(tmp_path_factory):
    """O arquivo do plano, ou um equivalente gerado com lavfi."""
    externo = os.environ.get(VARIAVEL_DO_ARQUIVO)
    if externo:
        caminho = Path(externo).expanduser()
        if not caminho.is_file():
            pytest.skip(f"{VARIAVEL_DO_ARQUIVO} aponta para algo que nao existe: {caminho}")
        return caminho
    ffmpeg = _ffmpeg()
    if not ffmpeg:
        pytest.skip("FFmpeg nao esta disponivel para gerar o video de regressao.")
    destino = tmp_path_factory.mktemp("regressao") / f"regressao-{FRAMES}f-{int(FPS)}fps.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={LARGURA}x{ALTURA}:rate={int(FPS)}",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000",
            # `-frames:v` e o que garante 490 frames EXATOS: pedir duracao
            # (8,1666667 s) entrega 489 ou 490 dependendo do arredondamento
            # do muxer -- e ai o teste nao estaria medindo o que diz medir.
            "-frames:v",
            str(FRAMES),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(destino),
        ],
        check=True,
        capture_output=True,
    )
    return destino


@pytest.fixture()
def cena(tmp_path, video_de_regressao):
    """Suite, projeto de 60 fps e o arquivo ja importado."""
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(
        ProjectCreate(name="Regressao", width=LARGURA, height=ALTURA, fps=FPS)
    )
    pid = projeto["projectId"]
    asset = suite.add_local_file(pid, video_de_regressao)
    controller = TimelineController(suite)
    controller.setProjectId(pid)
    yield suite, controller, pid, asset
    shutdown_suite(suite)


def _clips(controller, track="video"):
    return next(t["clips"] for t in controller.property("tracks") if t["trackId"] == track)


def _add(controller, asset_id, start=0.0):
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.addClipFromAsset("video", asset_id, start) is True, erros
    return _clips(controller)[-1]["clipId"]


def _frames_de(clip, fps=FPS):
    """(primeiro frame, ultimo frame) do clipe, na grade da fonte."""
    inicio = time_to_frame(clip["timelineStart"], fps)
    fim = time_to_frame(clip["timelineEnd"], fps)
    return inicio, fim - 1  # `timelineEnd` e exclusivo: o ultimo frame e end-1


# ======================================================================
# Secao 19 — a timeline reconhece o arquivo
# ======================================================================


def test_19_a_timeline_reconhece_2560x1440_60fps_490_frames(cena):
    suite, controller, _pid, asset = cena
    assert asset["kind"] == "video"
    assert asset["width"] == LARGURA
    assert asset["height"] == ALTURA
    assert asset["fps"] == pytest.approx(FPS)
    assert asset["frames"] == FRAMES
    assert asset["duration"] == pytest.approx(DURACAO, abs=1e-3)
    # A sequencia esta na mesma grade da fonte: e o que torna "frame 120" e
    # "2,0 s" a mesma coisa para o usuario e para o codigo.
    assert controller.property("fps") == pytest.approx(FPS)
    assert frame_to_time(FRAME_DO_CORTE, FPS) == pytest.approx(2.0)
    assert frame_to_time(FRAMES, FPS) == pytest.approx(DURACAO)


def test_19_o_clipe_na_v1_ocupa_a_duracao_do_arquivo(cena):
    _suite, controller, _pid, asset = cena
    clip_id = _add(controller, asset["assetId"])
    clip = next(c for c in _clips(controller) if c["clipId"] == clip_id)
    assert clip["timelineStart"] == pytest.approx(0.0)
    assert clip["timelineEnd"] == pytest.approx(DURACAO, abs=1e-3)
    assert clip["sourceStart"] == pytest.approx(0.0)
    assert clip["sourceEnd"] == pytest.approx(DURACAO, abs=1e-3)
    assert _frames_de(clip) == (0, FRAMES - 1)


# ======================================================================
# Secao 20 — corte exato no frame 120
# ======================================================================


def test_20_corte_no_frame_120_nao_perde_nem_repete_frame(cena):
    _suite, controller, _pid, asset = cena
    clip_id = _add(controller, asset["assetId"])

    corte = frame_to_time(FRAME_DO_CORTE, FPS)
    assert controller.splitClip(clip_id, corte) is True

    clipes = sorted(_clips(controller), key=lambda c: c["timelineStart"])
    assert len(clipes) == 2
    cabeca, cauda = clipes

    # Parte A: frames 0 a 119. Parte B: frames 120 a 489.
    assert _frames_de(cabeca) == (0, FRAME_DO_CORTE - 1)
    assert _frames_de(cauda) == (FRAME_DO_CORTE, FRAMES - 1)

    # Nenhum frame perdido, nenhum repetido, nenhum invadido.
    assert cabeca["timelineEnd"] == pytest.approx(cauda["timelineStart"])
    assert cabeca["sourceEnd"] == pytest.approx(cauda["sourceStart"])
    assert cabeca["assetId"] == cauda["assetId"] == asset["assetId"]

    # A contagem total continua 490.
    assert (_frames_de(cabeca)[1] - _frames_de(cabeca)[0] + 1) + (
        _frames_de(cauda)[1] - _frames_de(cauda)[0] + 1
    ) == FRAMES

    # E a fonte nao foi tocada (secao 8: nada de corte destrutivo).
    origem = Path(asset["sourcePath"])
    assert origem.is_file()


def test_20_corte_funciona_com_ima_ligado_e_desligado(cena):
    _suite, controller, _pid, asset = cena
    corte = frame_to_time(FRAME_DO_CORTE, FPS)
    for ligado in (True, False):
        controller.setSnapEnabled(ligado)
        clip_id = _add(controller, asset["assetId"])
        assert controller.splitClip(clip_id, corte) is True, f"ima ligado={ligado}"
        assert len(_clips(controller)) == 2
        for clip in list(_clips(controller)):
            assert controller.deleteClip(clip["clipId"]) is True


# ======================================================================
# Secao 21 — desfazer, refazer e juntar
# ======================================================================


def test_21_desfazer_refazer_e_juntar(cena):
    _suite, controller, _pid, asset = cena
    clip_id = _add(controller, asset["assetId"])
    corte = frame_to_time(FRAME_DO_CORTE, FPS)
    assert controller.splitClip(clip_id, corte) is True
    assert len(_clips(controller)) == 2

    # Desfazer: volta a UM clipe de 490 frames.
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.undoLast().get("ok") is True, erros
    unico = _clips(controller)
    assert len(unico) == 1
    assert _frames_de(unico[0]) == (0, FRAMES - 1)

    # Refazer: volta a DOIS trechos, nos mesmos frames.
    assert controller.redoLast().get("ok") is True, erros
    clipes = sorted(_clips(controller), key=lambda c: c["timelineStart"])
    assert len(clipes) == 2
    assert _frames_de(clipes[0]) == (0, FRAME_DO_CORTE - 1)
    assert _frames_de(clipes[1]) == (FRAME_DO_CORTE, FRAMES - 1)

    # Juntar: um clipe continuo outra vez, sem re-renderizar nada.
    controller.selectClip(clipes[0]["clipId"])
    controller.toggleClipSelection(clipes[1]["clipId"])
    assert controller.joinSelected() is True, erros
    junto = _clips(controller)
    assert len(junto) == 1
    assert _frames_de(junto[0]) == (0, FRAMES - 1)
    assert junto[0]["sourceStart"] == pytest.approx(0.0)
    assert junto[0]["sourceEnd"] == pytest.approx(DURACAO, abs=1e-3)


# ======================================================================
# Secao 23 — o grafo tem de ser aceito pelo FFmpeg, nao so parecer certo
# ======================================================================


def test_o_grafo_do_vazio_e_aceito_pelo_ffmpeg(tmp_path):
    """Executa o filtro do vazio num FFmpeg de verdade.

    `test_render_graph.py` compara o TEXTO que nos escrevemos. Se o nome de
    uma opcao estiver errado, o texto continua identico e o erro so aparece na
    exportacao -- foi assim que `tpad=stop_color=black` (que nao existe; a
    opcao e `color`) passou por 654 testes verdes e quebrou o primeiro render
    com vazio. Este teste nao compara texto: ele roda o filtro.
    """
    ffmpeg = _ffmpeg()
    if not ffmpeg:
        pytest.skip("FFmpeg nao esta disponivel.")
    from editor_core.render_graph import build_video_graph

    specs = [
        {
            "input": 0,
            "kind": "video",
            "sourceStart": 0.0,
            "duration": 1.0,
            "speed": 1.0,
            "timelineStart": 0.0,
        },
        {
            "input": 1,
            "kind": "video",
            "sourceStart": 0.0,
            "duration": 1.0,
            "speed": 1.0,
            "timelineStart": 2.0,
        },
    ]
    filtros, label, total = build_video_graph(specs, 64, 64, 10)
    assert total == pytest.approx(3.0)
    assert any("tpad" in f for f in filtros), "o vazio nao entrou no grafo"

    sonda = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=64x64:rate=10:duration=1",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=64x64:rate=10:duration=1",
            "-filter_complex",
            ";".join(filtros),
            "-map",
            f"[{label}]",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    assert sonda.returncode == 0, sonda.stderr[-800:]


# ======================================================================
# Secao 18 — o fluxo inteiro, terminando em EXPORTACAO de verdade
# ======================================================================


def test_18_fluxo_completo_ate_a_exportacao(cena, tmp_path):
    suite, controller, pid, asset = cena
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    avisos: list = []
    controller.errorOccurred.connect(avisos.append)

    # IMPORTAR -> ARRASTAR para a V1
    clip_id = _add(controller, asset["assetId"])

    # POSICIONAR O PLAYHEAD e CORTAR
    controller.setPlayhead(frame_to_time(FRAME_DO_CORTE, FPS))
    controller.selectClip(clip_id)
    assert controller.splitSelectedAtPlayhead() is True, erros
    clipes = sorted(_clips(controller), key=lambda c: c["timelineStart"])
    assert len(clipes) == 2

    # SELECIONAR UM LADO e MOVER
    metade = clipes[1]["clipId"]
    controller.selectClip(metade)
    assert controller.moveClip(metade, 9.0) is True, erros

    # LIGAR O IMA e ENCAIXAR de novo na borda do primeiro
    controller.setPxPerSecond(40.0)
    controller.setSnapEnabled(True)
    controller.selectClip(metade)
    controller.dragBegin(metade)
    resolvido = controller.dragTo(2.03, "move")
    assert resolvido == pytest.approx(2.0), "o ima nao encaixou na borda do vizinho"
    assert controller.dragCommit() is True, erros

    # APARAR a borda direita e DESFAZER/REFAZER
    controller.dragBegin(metade)
    controller.dragTo(DURACAO - 1.0, "end")
    assert controller.dragCommit() is True, erros
    assert controller.undoLast().get("ok") is True, erros
    assert controller.redoLast().get("ok") is True, erros

    # JUNTAR os dois trechos de volta
    clipes = sorted(_clips(controller), key=lambda c: c["timelineStart"])
    if len(clipes) == 2:
        controller.selectClip(clipes[0]["clipId"])
        controller.toggleClipSelection(clipes[1]["clipId"])
        assert controller.joinSelected() is True, erros

    # COPIAR / COLAR / DUPLICAR na trilha de musica (a V1 nao aceita pilha)
    controller.clearSelection()
    controller.selectClip(_clips(controller)[0]["clipId"])
    assert controller.copySelected() is True
    assert controller.pasteAt(DURACAO + 1.0) is True, erros

    # MOVER PARA OUTRA TRILHA nao vale para video->audio; o que vale e a
    # recusa explicando o motivo, em vez de um silencio.
    motivo: list = []
    controller.errorOccurred.connect(motivo.append)
    assert controller.moveClipToTrack(_clips(controller)[0]["clipId"], "text") is False
    # A recusa vem da FAIXA (categoria de midia), nao do "falta texto":
    # a faixa de destino nao aceita video.
    assert motivo and "nao aceita" in motivo[0]

    # EXPORTAR: renderiza de verdade, em 480p para nao pagar 4K no teste.
    projeto = suite.get_project(pid)
    destino = tmp_path / "saida"
    job = suite.start_render(
        pid,
        RenderCreate(
            expectedRevision=int(projeto.get("revision") or 0),
            profile="quality",
            encoder="cpu",
            resolution="480p",
            container="mp4",
            outputDir=str(destino),
        ),
    )
    final: dict = {}
    limite = time.time() + 300
    while time.time() < limite:
        final = suite.get_job(job["jobId"])
        if str(final.get("status")) in ("completed", "failed", "canceled", "interrupted"):
            break
        time.sleep(1)
    assert final.get("status") == "completed", final
    saidas = sorted(destino.glob("*.mp4")) if destino.is_dir() else []
    assert saidas, "a exportacao terminou sem arquivo"

    # E o arquivo exportado e legivel de verdade.
    ffprobe = Path(resolve_ffmpeg()).with_name("ffprobe.exe")
    if ffprobe.is_file():
        sonda = subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type",
                "-of",
                "json",
                str(saidas[0]),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        assert sonda.returncode == 0, sonda.stderr[-500:]
        dados = json.loads(sonda.stdout or "{}")
        tipos = {s.get("codec_type") for s in dados.get("streams", [])}
        assert "video" in tipos
        # O audio do clipe esta LINKED por padrao (secao 22): ele tem de sair.
        assert "audio" in tipos
