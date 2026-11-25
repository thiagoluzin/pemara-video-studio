"""Item 35: Scene Text — os seis modos de texto na cena.

`Tracked Card` e `Callout` ja existiam (FASE 22). Aqui provam-se os QUATRO
novos: `object_text`, `spatial_text`, `surface_text` e `screen_replacement`.

A prova e sempre a mesma: **renderizar de verdade e AMOSTRAR O PIXEL**. Um
`perspective` mal configurado gera um MP4 do tamanho certo com a placa
cobrindo o quadro inteiro -- um teste que so olhasse bytes e duracao diria
"passou". Foi assim que apareceram, medindo:

* `perspective` NAO e compositor (fora do quadrilatero ele repete a borda);
* o sentido util e `sense=destination`, nao `source`;
* `drawbox` sem `replace=1` deixa o alpha em zero e a placa some.

Lento (render real): fica na suite COMPLETA.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from engines.scene_text.modes import (  # noqa: E402
    MODES_COM_PLACA,
    SCENE_TEXT_MODES,
    build_scene_text_filters,
    normalize_mode,
    render_scene_text,
    track_segments,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

W, H = 320, 180
# Fundo do video de teste (0x203040) e cor da imagem de troca.
FUNDO = (32, 48, 64)

TRACK = [
    {"t": 0.0, "x": 40, "y": 30, "w": 120, "h": 60},
    {"t": 1.0, "x": 90, "y": 50, "w": 180, "h": 90},
    {"t": 2.0, "x": 60, "y": 40, "w": 140, "h": 70},
]


@pytest.fixture(scope="module")
def insumos(tmp_path_factory):
    """Video fonte e imagem de troca, gerados uma vez para o modulo."""
    pasta = tmp_path_factory.mktemp("scene")
    fonte = pasta / "src.mp4"
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
         f"color=c=0x203040:s={W}x{H}:d=3:r=24",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(fonte)],
        check=True,
    )
    troca = pasta / "tela.png"
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
         f"color=c=0xFF00FF:s={W}x{H}:d=1", "-frames:v", "1", str(troca)],
        check=True,
    )
    return {"fonte": fonte, "troca": troca, "pasta": pasta}


def _quadro(video: Path, segundo: float) -> bytes:
    """Um quadro em RGB24 cru -- da para ler qualquer pixel."""
    bruto = video.with_suffix(f".{segundo}.raw")
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-ss", str(segundo), "-i", str(video),
         "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", str(bruto)],
        check=True,
    )
    return bruto.read_bytes()


def _pixel(dados: bytes, x: int, y: int) -> tuple:
    i = (y * W + x) * 3
    return tuple(dados[i:i + 3])


def _magenta(dados: bytes):
    """Caixa (min_x, max_x, min_y, max_y) dos pixels rosa, ou None."""
    pontos = [
        (x, y)
        for y in range(0, H, 2)
        for x in range(0, W, 2)
        if _pixel(dados, x, y)[0] > 180 and _pixel(dados, x, y)[2] > 180
    ]
    if not pontos:
        return None
    xs = [p[0] for p in pontos]
    ys = [p[1] for p in pontos]
    return min(xs), max(xs), min(ys), max(ys)


def _perto(a: tuple, b: int, folga: int) -> bool:
    return abs(a - b) <= folga


# ----------------------------------------------------------------------
# catalogo e filtros (puro)
# ----------------------------------------------------------------------
def test_os_seis_modos_do_plano():
    assert set(SCENE_TEXT_MODES) == {
        "surface_text", "object_text", "tracked_card",
        "spatial_text", "callout", "screen_replacement",
    }


def test_normalize_mode_aceita_variacoes_e_recusa_o_resto():
    assert normalize_mode("Surface Text") == "surface_text"
    assert normalize_mode("object-text") == "object_text"
    assert normalize_mode("SURFACE_TEXT") == "surface_text"
    assert normalize_mode("holograma") == ""
    assert normalize_mode(None) == ""


def test_track_segments_ignora_amostra_sem_posicao_e_ordena():
    cru = [
        {"t": 2.0, "x": 10, "y": 10, "w": 40, "h": 20},
        {"t": 0.0, "x": None, "y": 5},
        {"t": 1.0, "x": 5, "y": 5, "w": 30, "h": 15},
        "lixo",
        {"t": 3.0, "y": None},
    ]
    pontos = track_segments(cru)
    assert [p["t"] for p in pontos] == [1.0, 2.0]


def test_quad_do_tracking_planar_e_usado_quando_existe():
    """Com quadrilatero de verdade, os cantos vem dele (nao da caixa)."""
    cru = [{"t": 0.0, "x": 0, "y": 0, "w": 10, "h": 10,
            "quad": [[5, 5], [50, 8], [7, 60], [55, 62]]}]
    ponto = track_segments(cru)[0]
    assert ponto["quad"][0] == (5.0, 5.0)
    assert ponto["quad"][3] == (55.0, 62.0)


def test_sem_tracking_valido_o_filtro_avisa():
    with pytest.raises(ValueError, match="Tracking"):
        build_scene_text_filters("object_text", [], "oi")
    with pytest.raises(ValueError, match="Tracking"):
        build_scene_text_filters("surface_text", [{"t": 0, "x": None, "y": None}])


def test_modo_desconhecido_e_recusado():
    with pytest.raises(ValueError, match="Modo desconhecido"):
        build_scene_text_filters("holograma", TRACK, "oi")


def test_callout_e_cartao_apontam_para_o_renderizador_da_fase_22():
    """Este modulo nao reimplementa o que ja funciona."""
    for modo in ("callout", "tracked_card"):
        with pytest.raises(ValueError, match="render_tracked_callout"):
            build_scene_text_filters(modo, TRACK, "oi")


def test_dois_pontos_no_texto_e_escapado():
    filtros = build_scene_text_filters("object_text", TRACK, "Promo: 50%")
    assert "Promo\\: 50%" in "".join(filtros)


def test_object_text_usa_uma_janela_por_amostra():
    filtros = build_scene_text_filters("object_text", TRACK, "oi")
    enable = [f for f in filtros if "between(" in f]
    assert len(enable) == len(TRACK) * 2  # placa + texto, por amostra


def test_spatial_text_cresce_quando_a_caixa_cresce():
    """A fonte da amostra 2 (caixa 180) e maior que a da amostra 1 (120)."""
    filtros = [f for f in build_scene_text_filters("spatial_text", TRACK, "oi")
               if "fontcolor=white" in f]
    tamanhos = [int(f.split("fontsize=")[1].split(":")[0]) for f in filtros]
    assert tamanhos[1] > tamanhos[0], tamanhos


def test_os_modos_com_placa_pedem_duas_entradas():
    for modo in MODES_COM_PLACA:
        grafo = ";".join(build_scene_text_filters(modo, TRACK, "oi"))
        assert "perspective" in grafo
        assert "sense=destination" in grafo, "o sentido util e o destination"
        assert grafo.count("overlay") == len(TRACK)
        assert "[1]split=" in grafo, "uma placa alimenta todos os trechos"


# ----------------------------------------------------------------------
# render de verdade (FFmpeg) + pixel
# ----------------------------------------------------------------------
@pytest.mark.parametrize("modo", ["object_text", "spatial_text", "surface_text"])
def test_modo_renderiza_e_mantem_o_tamanho(modo, insumos, tmp_path):
    alvo = tmp_path / f"{modo}.mp4"
    render_scene_text(FFMPEG, insumos["fonte"], TRACK, "PROMO: 50%", alvo,
                      mode=modo, ffprobe=FFPROBE)
    p = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", str(alvo)],
        capture_output=True, text=True, check=True,
    )
    assert p.stdout.strip() == f"{W},{H}"
    assert alvo.stat().st_size > 500


def test_screen_replacement_cai_no_quadrilatero(insumos, tmp_path):
    """A troca de tela aparece NA CAIXA rastreada, nao no quadro inteiro.

    Este e o teste que pega o `sense=source` (que faz a placa tomar tudo) e
    a falta de `replace=1` (que faz a placa sumir).
    """
    alvo = tmp_path / "troca.mp4"
    render_scene_text(FFMPEG, insumos["fonte"], TRACK, "", alvo,
                      mode="screen_replacement", replacement=insumos["troca"],
                      ffprobe=FFPROBE)
    # t=1.5 esta na janela da 2a amostra: caixa em (90,50) 180x90.
    dados = _quadro(alvo, 1.5)
    caixa = _magenta(dados)
    assert caixa is not None, "a troca de tela nao apareceu"
    min_x, max_x, min_y, max_y = caixa
    assert _perto(min_x, 90, 15) and _perto(max_x, 270, 15), caixa
    assert _perto(min_y, 50, 15) and _perto(max_y, 140, 15), caixa
    # E o resto do quadro continua sendo o video original.
    assert _perto(_pixel(dados, 10, 10)[0], FUNDO[0], 12), _pixel(dados, 10, 10)


def test_a_troca_de_tela_segue_o_objeto_no_tempo(insumos, tmp_path):
    """Em t=0.5 a caixa e outra (40,30) 120x60: a placa tem de estar la."""
    alvo = tmp_path / "troca2.mp4"
    render_scene_text(FFMPEG, insumos["fonte"], TRACK, "", alvo,
                      mode="screen_replacement", replacement=insumos["troca"],
                      ffprobe=FFPROBE)
    caixa = _magenta(_quadro(alvo, 0.5))
    assert caixa is not None
    min_x, max_x, min_y, max_y = caixa
    assert _perto(min_x, 40, 15) and _perto(max_x, 160, 15), caixa
    assert _perto(min_y, 30, 15) and _perto(max_y, 90, 15), caixa


def test_surface_text_poe_a_placa_na_caixa(insumos, tmp_path):
    """A placa de texto e escura (0x0B0F19): o canto fica mais escuro."""
    alvo = tmp_path / "sup.mp4"
    render_scene_text(FFMPEG, insumos["fonte"], TRACK, "PROMO", alvo,
                      mode="surface_text", ffprobe=FFPROBE)
    dados = _quadro(alvo, 1.5)
    dentro = _pixel(dados, 180, 95)
    fora = _pixel(dados, 10, 10)
    assert sum(dentro) < sum(fora), (dentro, fora)
    assert _perto(fora[0], FUNDO[0], 12), fora


def test_screen_replacement_sem_imagem_e_recusado(insumos, tmp_path):
    with pytest.raises(ValueError, match="imagem de troca"):
        render_scene_text(FFMPEG, insumos["fonte"], TRACK, "", tmp_path / "x.mp4",
                          mode="screen_replacement", ffprobe=FFPROBE)


# ----------------------------------------------------------------------
# pela ponte (asset do projeto)
# ----------------------------------------------------------------------
def test_asset_de_scene_text_aceita_modo(tmp_path):
    """O modo chega ao asset e fica gravado nos metadados."""
    from app.bootstrap import create_suite, shutdown_suite
    from editor_suite import ProjectCreate

    suite = create_suite(tmp_path / "suite")
    try:
        projeto = suite.create_project(ProjectCreate(name="ST"))
        pid = projeto["projectId"]
        fonte = tmp_path / "suite" / "src.mp4"
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
             f"testsrc=size={W}x{H}:rate=24:duration=2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(fonte)],
            check=True,
        )
        imported = suite.add_local_file(pid, fonte)
        asset_id = imported["assetId"]
        criado = suite.create_tracked_callout(
            pid, asset_id, [40, 30, 120, 60], "PROMO", mode="object_text"
        )
        assert criado["source"] == "scene_text"
        assert criado["scene_text"]["mode"] == "object_text"
        assert criado["kind"] == "video" and criado["duration"] > 0
    finally:
        shutdown_suite(suite)
