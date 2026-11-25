"""Itens 36-41: mascaras, tracking, rotoscopia, chroma key e track matte.

A regra da casa vale aqui mais do que em qualquer outro lugar: **comparar o
texto do filtro nao prova nada.** Um `geq` inventado passa por qualquer
teste de string. Entao cada grafo deste modulo e EXECUTADO pelo FFmpeg e o
resultado e MEDIDO pixel a pixel:

* a elipse tem de ser curva (centro branco, CANTO da caixa preto);
* o retangulo arredondado tem de cortar o mesmo canto que o reto pinta;
* `invert` tem de trocar dentro e fora;
* o track matte branco tem de revelar (alfa 255) e o preto esconder (alfa 0).

Sem isso, "o filtro existe" e a unica coisa que se sabe.

Lento (render real): fica na suite COMPLETA.
"""

from __future__ import annotations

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

from editor_core.mask_graph import (  # noqa: E402
    CHROMA_PRESETS,
    MASK_SHAPES,
    MASK_TRACK_MODES,
    TRACK_MATTE_KINDS,
    chroma_key_filters,
    mask_alpha_filters,
    mask_apply_filters,
    mask_tracking_filters,
    normalize_chroma_key,
    normalize_mask,
    normalize_track_matte,
    normalize_track_mode,
    rotoscope_interpolate,
    segment_provider,
    track_matte_filters,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
W, H = 320, 180


@pytest.fixture()
def caixa(tmp_path):
    return tmp_path


def _mascara(mask, caixa, *, duas=False):
    """Roda a mascara e devolve um leitor de pixel `(x, y) -> 0..255`."""
    grafo = ";".join(mask_alpha_filters(mask, W, H))
    bruto = caixa / "m.raw"
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:d=1"]
    if duas:
        cmd += ["-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:d=1"]
    cmd += ["-filter_complex", grafo, "-map", "[mout]", "-frames:v", "1",
            "-pix_fmt", "gray", "-f", "rawvideo", str(bruto)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, f"o FFmpeg recusou a mascara: {p.stderr[-300:]}"
    dados = bruto.read_bytes()
    return lambda x, y: dados[y * W + x]


def _so_roda(grafo, caixa, mapa="[saida]", duas=False, pix_fmt="yuv420p"):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"color=c=0x203040:s={W}x{H}:d=1"]
    if duas:
        cmd += ["-f", "lavfi", "-i", f"color=c=white:s={W}x{H}:d=1"]
    cmd += ["-filter_complex", grafo, "-map", mapa, "-frames:v", "1",
            "-pix_fmt", pix_fmt, "-f", "rawvideo", str(caixa / "o.raw")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, f"o FFmpeg recusou o grafo: {p.stderr[-300:]}"
    return (caixa / "o.raw").read_bytes()


# ----------------------------------------------------------------------
# normalizacao (puro)
# ----------------------------------------------------------------------
def test_as_quatro_formas_e_os_tres_modos():
    assert MASK_SHAPES == ("rectangle", "ellipse", "pen", "freehand")
    assert MASK_TRACK_MODES == ("forward", "backward", "frame_by_frame")
    assert TRACK_MATTE_KINDS == ("alpha", "luma", "none")


def test_normalize_mask_prende_a_geometria_no_quadro():
    limpa = normalize_mask({"x": -9999, "y": 9999, "w": 99999, "h": -5}, W, H)
    assert limpa["x"] == -float(W)
    assert limpa["y"] == float(H)
    assert limpa["w"] == float(W)
    assert limpa["h"] == 1.0


def test_normalize_mask_nunca_levanta():
    for entrada in (None, "texto", 42, [], {"shape": "holograma", "feather": "abc"}):
        limpa = normalize_mask(entrada, W, H)
        assert limpa["shape"] in MASK_SHAPES
        assert 0.0 <= limpa["opacity"] <= 1.0


def test_poligono_sem_pontos_vira_retangulo():
    """Um poligono vazio pintaria o quadro inteiro: melhor cair para caixa."""
    limpa = normalize_mask({"shape": "pen", "points": [[1, 2]]}, W, H)
    assert limpa["shape"] == "rectangle"


def test_pontos_sao_limitados_e_convertidos():
    limpa = normalize_mask(
        {"shape": "freehand", "points": [[10, 20], (30, 40), [1], "x"]}, W, H
    )
    assert limpa["points"] == [(10.0, 20.0), (30.0, 40.0)]


def test_normalize_chroma_key_aceita_os_nomes_do_premiere():
    cfg = normalize_chroma_key({"preset": "green", "tolerance": 0.42, "edge": 0.2})
    assert cfg["similarity"] == pytest.approx(0.42)
    assert cfg["blend"] == pytest.approx(0.2)


def test_normalize_chroma_key_recusa_o_que_nao_conhece():
    cfg = normalize_chroma_key({"preset": "roxo", "color": "vermelho",
                                "spill": "magenta", "engine": "quantico"})
    assert cfg["preset"] == "custom"
    assert cfg["color"] == CHROMA_PRESETS["custom"]["color"]
    assert cfg["spill"] in ("green", "blue")
    assert cfg["engine"] == "yuv"


def test_normalize_track_matte_e_track_mode():
    assert normalize_track_matte("Luma") == "luma"
    assert normalize_track_matte("qualquer") == "none"
    assert normalize_track_mode("frame-by-frame") == "frame_by_frame"
    assert normalize_track_mode("para tras") == "forward"


# ----------------------------------------------------------------------
# formas: executadas e medidas
# ----------------------------------------------------------------------
def test_retangulo_de_canto_vivo(caixa):
    g = _mascara({"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80}, caixa)
    assert g(110, 80) == 255
    assert g(52, 42) == 255, "o canto tem de estar DENTRO"
    assert g(40, 30) == 0
    assert g(200, 150) == 0


def test_elipse_e_curva_de_verdade(caixa):
    """O canto da caixa envolvente fica FORA -- e o que prova a curva."""
    g = _mascara({"shape": "ellipse", "x": 50, "y": 40, "w": 120, "h": 80}, caixa)
    assert g(110, 80) == 255
    assert g(110, 42) == 255, "o meio da borda superior e da elipse"
    assert g(52, 42) == 0, "o canto da caixa NAO e da elipse"
    assert g(10, 10) == 0


def test_cantos_arredondados_cortam_o_canto(caixa):
    reto = _mascara({"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80}, caixa)
    arred = _mascara(
        {"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80, "roundness": 0.9},
        caixa,
    )
    assert reto(52, 42) == 255
    assert arred(52, 42) == 0, "o canto arredondado tem de sair"
    assert arred(110, 80) == 255, "o centro continua dentro"


def test_poligono_usa_regra_par_impar(caixa):
    g = _mascara({"shape": "pen", "points": [[160, 20], [280, 160], [40, 160]]}, caixa)
    assert g(160, 120) == 255, "o centro do triangulo esta dentro"
    assert g(20, 20) == 0
    assert g(300, 20) == 0


def test_poligono_concavo_precisa_da_regra_par_impar(caixa):
    """Um "U": ha pontos com 2 e com 3 cruzamentos do raio horizontal.

    Com um triangulo, dentro = 1 cruzamento, e QUALQUER teste de
    "zero/nao-zero" passa -- inclusive um `mod(soma,3)` errado. So o vao do
    U (2 cruzamentos = fora) e o braco esquerdo (3 cruzamentos = dentro)
    separam a regra par-impar de um teste ingenuo.
    """
    u = [[40, 20], [200, 20], [200, 160], [160, 160], [160, 60],
         [80, 60], [80, 160], [40, 160]]
    g = _mascara({"shape": "pen", "points": u}, caixa)
    assert g(60, 120) == 255, "braco esquerdo (3 cruzamentos)"
    assert g(180, 120) == 255, "braco direito (2 cruzamentos, mas dentro da borda)"
    assert g(120, 40) == 255, "topo do U"
    assert g(120, 120) == 0, "vao do U (2 cruzamentos = FORA)"
    assert g(10, 10) == 0


def test_invert_troca_dentro_e_fora(caixa):
    g = _mascara(
        {"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80, "invert": True},
        caixa,
    )
    assert g(110, 80) < 20, "dentro ficou preto"
    assert g(10, 10) > 235, "fora ficou branco"


def test_feather_amolece_a_borda(caixa):
    duro = _mascara({"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80}, caixa)
    mole = _mascara(
        {"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80, "feather": 8}, caixa
    )
    assert duro(110, 80) == 255 and duro(5, 5) == 0
    # Com feather, a linha da borda deixa de ser 0-ou-255: aparece cinza.
    borda = [mole(50 + d, 80) for d in range(-6, 7)]
    assert any(0 < v < 255 for v in borda), borda


def test_opacity_escala_o_branco(caixa):
    g = _mascara(
        {"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80, "opacity": 0.5},
        caixa,
    )
    assert 100 <= g(110, 80) <= 155, g(110, 80)


def test_expansao_geometrica_no_retangulo(caixa):
    normal = _mascara({"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80}, caixa)
    maior = _mascara(
        {"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80, "expansion": 12},
        caixa,
    )
    assert normal(45, 35) == 0
    assert maior(45, 35) == 255, "a expansao tem de crescer a forma"
    assert maior(110, 80) == 255


# ----------------------------------------------------------------------
# mascara alimentando efeito (item 36)
# ----------------------------------------------------------------------
def test_mascara_aplicada_como_alpha_executa(caixa):
    grafo = ";".join(
        mask_apply_filters({"shape": "ellipse", "x": 50, "y": 40, "w": 120, "h": 80}, W, H)
    )
    dados = _so_roda(grafo, caixa, pix_fmt="rgba")
    i = (80 * W + 110) * 4
    assert dados[i + 3] > 200, "dentro da mascara o alfa e opaco"
    j = (10 * W + 10) * 4
    assert dados[j + 3] < 40, "fora da mascara o alfa e transparente"


def test_mascara_aplicada_como_blur_executa(caixa):
    grafo = ";".join(
        mask_apply_filters(
            {"shape": "rectangle", "x": 50, "y": 40, "w": 120, "h": 80}, W, H,
            effect="blur", effect_filters=["gblur=sigma=6"],
        )
    )
    # yuv420p: 1,5 byte por pixel (Y cheio, U e V pela metade).
    assert len(_so_roda(grafo, caixa)) == W * H * 3 // 2


def test_efeito_por_mascara_exige_o_que_aplicar(caixa):
    with pytest.raises(ValueError, match="effect_filters"):
        mask_apply_filters({"shape": "ellipse"}, W, H, effect="blur")


def test_efeito_desconhecido_e_recusado():
    with pytest.raises(ValueError, match="effect deve ser"):
        mask_apply_filters({"shape": "ellipse"}, W, H, effect="explosao")


def test_duas_mascaras_no_mesmo_grafo_nao_colidem(caixa):
    """Rotulos repetidos derrubariam o grafo inteiro (bug real do projeto)."""
    a = mask_alpha_filters({"shape": "rectangle", "x": 10, "y": 10, "w": 40, "h": 40},
                           W, H, prefix="a", out_label="[ma]")
    b = mask_alpha_filters({"shape": "rectangle", "x": 200, "y": 100, "w": 40, "h": 40},
                           W, H, prefix="b", out_label="[mb]")
    grafo = ";".join(a + b + ["[ma][mb]blend=all_mode=addition[saida]"])
    dados = _so_roda(grafo, caixa, pix_fmt="gray")
    assert dados[30 * W + 30] > 235
    assert dados[120 * W + 220] > 235
    assert dados[90 * W + 150] == 0


# ----------------------------------------------------------------------
# tracking e rotoscopia (itens 38/39)
# ----------------------------------------------------------------------
def test_tracking_da_mascara_executa(caixa):
    grafo = ";".join(
        mask_tracking_filters(
            [{"t": 0, "x": 20, "y": 20, "w": 60, "h": 60},
             {"t": 1, "x": 120, "y": 60, "w": 80, "h": 80}],
            W, H, base_mask={"shape": "ellipse", "w": 60, "h": 60},
        )
    )
    assert len(_so_roda(grafo, caixa, pix_fmt="gray")) == W * H


def test_tracking_vazio_avisa():
    with pytest.raises(ValueError, match="Tracking vazio"):
        mask_tracking_filters([], W, H)
    with pytest.raises(ValueError, match="sem pontos"):
        mask_tracking_filters([{"t": 0, "x": None, "y": None}], W, H)


def test_modo_frame_by_frame_aceita_mascara_propria_por_amostra(caixa):
    grafo = ";".join(
        mask_tracking_filters(
            [{"t": 0, "x": 20, "y": 20, "mask": {"shape": "ellipse", "x": 20, "y": 20,
                                                 "w": 60, "h": 60}},
             {"t": 1, "x": 200, "y": 100, "mask": {"shape": "rectangle", "x": 200,
                                                   "y": 100, "w": 60, "h": 60}}],
            W, H, mode="frame_by_frame",
        )
    )
    assert len(_so_roda(grafo, caixa, pix_fmt="gray")) == W * H


def test_rotoscopia_interpola_linearmente():
    poses = [{"t": 0.0, "mask": {"x": 0, "y": 0, "w": 100, "h": 100, "feather": 0}},
             {"t": 2.0, "mask": {"x": 200, "y": 100, "w": 300, "h": 200, "feather": 10}}]
    meio = rotoscope_interpolate(poses, 1.0)
    assert meio["x"] == pytest.approx(100.0)
    assert meio["y"] == pytest.approx(50.0)
    assert meio["w"] == pytest.approx(200.0)
    assert meio["feather"] == pytest.approx(5.0)


def test_rotoscopia_nao_extrapola():
    poses = [{"t": 1.0, "mask": {"x": 10}}, {"t": 2.0, "mask": {"x": 20}}]
    assert rotoscope_interpolate(poses, 0.0)["x"] == 10
    assert rotoscope_interpolate(poses, 9.0)["x"] == 20


def test_rotoscopia_sem_pose_avisa():
    with pytest.raises(ValueError, match="poses-chave"):
        rotoscope_interpolate([], 1.0)
    with pytest.raises(ValueError, match="validas"):
        rotoscope_interpolate(["lixo"], 1.0)


def test_sem_provedor_de_segmentacao_a_rotoscopia_e_manual():
    """Nao empacotamos modelo: o gancho existe e diz que nao ha."""
    assert segment_provider() is None


# ----------------------------------------------------------------------
# chroma key (item 40)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("preset", ["green", "blue", "custom"])
def test_chroma_key_executa(preset, caixa):
    grafo = ";".join(chroma_key_filters({"preset": preset}))
    assert len(_so_roda(grafo, caixa, pix_fmt="rgba")) == W * H * 4


def test_chroma_key_recorta_o_verde_de_verdade(caixa):
    """Fundo verde vira alfa 0; a caixa vermelha no meio continua opaca."""
    grafo = ";".join(chroma_key_filters({"preset": "green", "suppress": False}))
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i",
           f"color=c=0x00FF00:s={W}x{H}:d=1,drawbox=x=100:y=60:w=120:h=60"
           ":c=0xFF0000:t=fill",
           "-filter_complex", grafo, "-map", "[saida]", "-frames:v", "1",
           "-pix_fmt", "rgba", "-f", "rawvideo", str(caixa / "ck.raw")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-300:]
    dados = (caixa / "ck.raw").read_bytes()
    fundo = dados[(10 * W + 10) * 4 + 3]
    dentro = dados[(90 * W + 160) * 4 + 3]
    assert fundo < 40, f"o verde tinha de virar transparencia (alfa={fundo})"
    assert dentro > 200, f"o objeto tinha de ficar opaco (alfa={dentro})"


def test_chroma_key_vista_de_matte_e_cinza(caixa):
    grafo = ";".join(chroma_key_filters({"preset": "green", "matte": "alpha"}))
    assert len(_so_roda(grafo, caixa, pix_fmt="gray")) == W * H


def test_chroma_key_com_feather_executa(caixa):
    grafo = ";".join(chroma_key_filters({"preset": "green", "feather": 4}))
    assert len(_so_roda(grafo, caixa, pix_fmt="rgba")) == W * H * 4


def test_chroma_key_engine_yuv_executa(caixa):
    grafo = ";".join(chroma_key_filters({"preset": "green", "engine": "yuv"}))
    assert len(_so_roda(grafo, caixa, pix_fmt="rgba")) == W * H * 4


def test_luma_key_engine_executa(caixa):
    """Item 71: o luma key usa lumakey e nao chama despill."""
    grafo = ";".join(chroma_key_filters({"engine": "luma", "tolerance": 0.2}))
    assert "lumakey" in grafo
    assert "despill" not in grafo
    assert len(_so_roda(grafo, caixa, pix_fmt="rgba")) == W * H * 4


def test_normalize_chroma_key_aceita_engine_luma():
    assert normalize_chroma_key({"engine": "luma"})["engine"] == "luma"
    # Engine desconhecido cai no yuv (comportamento antigo preservado).
    assert normalize_chroma_key({"engine": "xyz"})["engine"] == "yuv"


def test_chroma_key_garbage_matte_zera_fora(caixa):
    """Item 71: o garbage matte zera o alfa fora do retangulo."""
    grafo = ";".join(
        chroma_key_filters(
            {"preset": "green", "garbage": {"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5}}
        )
    )
    dados = _so_roda(grafo, caixa, pix_fmt="rgba")
    assert len(dados) == W * H * 4
    # (0,0) esta fora do retangulo -> transparente; o centro continua opaco.
    assert dados[3] == 0
    centro = (H // 2) * W * 4 + (W // 2) * 4
    assert dados[centro + 3] == 255


def test_chroma_key_sem_spill_nao_chama_despill():
    com = ";".join(chroma_key_filters({"preset": "green", "suppress": True}))
    sem = ";".join(chroma_key_filters({"preset": "green", "suppress": False}))
    assert "despill" in com
    assert "despill" not in sem


# ----------------------------------------------------------------------
# Ultra Key (item 72)
# ----------------------------------------------------------------------
def test_normalize_ultra_prende_os_controles():
    cfg = normalize_chroma_key(
        {
            "engine": "ultra",
            "pedestal": 9.0,
            "shadow": -1.0,
            "highlight": 5.0,
            "transparency": 2.0,
            "choke": -0.5,
            "soften": 999.0,
            "correctHue": 400.0,
            "correctSaturation": -3.0,
        }
    )
    assert cfg["engine"] == "ultra"
    assert cfg["pedestal"] == pytest.approx(0.5)
    assert cfg["shadow"] == pytest.approx(0.0)
    assert cfg["highlight"] == pytest.approx(1.0)
    assert cfg["transparency"] == pytest.approx(1.0)
    assert cfg["choke"] == pytest.approx(0.0)
    assert cfg["soften"] == pytest.approx(50.0)
    assert cfg["correctHue"] == pytest.approx(180.0)
    assert cfg["correctSaturation"] == pytest.approx(-1.0)
    assert normalize_chroma_key({})["engine"] in ("rgb", "yuv")


def test_ultra_key_executa_e_recorta(caixa):
    """O grafo do Ultra Key e ACEITO e ainda recorta o verde."""
    cfg = {
        "preset": "green", "engine": "ultra", "suppress": False,
        "shadow": 0.4, "transparency": 0.8, "choke": 0.3, "soften": 2.0,
        "correctSaturation": 0.2,
    }
    grafo = ";".join(chroma_key_filters(cfg))
    assert "ultra" not in grafo  # o id vira colorkey de verdade
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i",
           f"color=c=0x00FF00:s={W}x{H}:d=1,drawbox=x=100:y=60:w=120:h=60"
           ":c=0xFF0000:t=fill",
           "-filter_complex", grafo, "-map", "[saida]", "-frames:v", "1",
           "-pix_fmt", "rgba", "-f", "rawvideo", str(caixa / "ultra.raw")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-400:]
    dados = (caixa / "ultra.raw").read_bytes()
    fundo = dados[(10 * W + 10) * 4 + 3]
    dentro = dados[(90 * W + 160) * 4 + 3]
    assert fundo < 40, f"o verde tinha de sair (alfa={fundo})"
    assert dentro > 200, f"o objeto tinha de ficar opaco (alfa={dentro})"


def test_ultra_choke_encolhe_o_matte(caixa):
    """Choke = erode: o mesmo objeto fica com a borda mais magra."""

    def alfa_borda(choke: float) -> int:
        grafo = ";".join(
            chroma_key_filters(
                {"preset": "green", "engine": "ultra", "suppress": False, "choke": choke}
            )
        )
        cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i",
               f"color=c=0x00FF00:s={W}x{H}:d=1,drawbox=x=100:y=60:w=120:h=60"
               ":c=0xFF0000:t=fill",
               "-filter_complex", grafo, "-map", "[saida]", "-frames:v", "1",
               "-pix_fmt", "rgba", "-f", "rawvideo", str(caixa / f"choke{choke}.raw")]
        p = subprocess.run(cmd, capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-400:]
        # Pixel logo dentro da borda esquerda do objeto.
        return (caixa / f"choke{choke}.raw").read_bytes()[(90 * W + 102) * 4 + 3]

    assert alfa_borda(0.0) > alfa_borda(0.9)


# ----------------------------------------------------------------------
# track matte (item 41)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("tipo", ["alpha", "luma"])
def test_track_matte_executa(tipo, caixa):
    grafo = ";".join(track_matte_filters(tipo))
    assert len(_so_roda(grafo, caixa, duas=True, pix_fmt="rgba")) == W * H * 4


def test_track_matte_branco_revela_e_preto_esconde(caixa):
    """O `luma` usa a LUMINANCIA: e o que permite usar video como mascara."""
    def alfa(cor_matte: str) -> int:
        grafo = ";".join(track_matte_filters("luma"))
        cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"color=c=red:s={W}x{H}:d=1",
               "-f", "lavfi", "-i", f"color=c={cor_matte}:s={W}x{H}:d=1",
               "-filter_complex", grafo, "-map", "[saida]", "-frames:v", "1",
               "-pix_fmt", "rgba", "-f", "rawvideo", str(caixa / "tm.raw")]
        p = subprocess.run(cmd, capture_output=True, text=True)
        assert p.returncode == 0, p.stderr[-300:]
        return (caixa / "tm.raw").read_bytes()[(90 * W + 160) * 4 + 3]

    assert alfa("white") > 235
    assert alfa("black") < 20


def test_track_matte_none_nao_monta_nada():
    assert track_matte_filters("none") == []
    assert track_matte_filters(None) == []


def test_track_matte_alpha_pede_alfa_na_entrada():
    """`alphaextract` em yuv420p nao produz pacote nenhum: o `format=rgba`
    antes dele e o que salva o grafo."""
    grafo = ";".join(track_matte_filters("alpha"))
    assert "format=rgba,alphaextract" in grafo


# ----------------------------------------------------------------------
# ponta a ponta no GRAFO DE RENDER (o caminho que a exportacao usa)
# ----------------------------------------------------------------------
def _render(specs, entradas, caixa, pix_fmt="rgba"):
    """Monta o grafo com `build_video_graph` e executa de verdade."""
    from editor_core.render_graph import build_video_graph

    filtros, saida, _dur = build_video_graph(specs, W, H, 24.0)
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
    for entrada in entradas:
        cmd += ["-f", "lavfi", "-i", entrada]
    cmd += ["-filter_complex", ";".join(filtros), "-map", f"[{saida}]",
            "-frames:v", "1", "-pix_fmt", pix_fmt, "-f", "rawvideo",
            str(caixa / "e2e.raw")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, f"o FFmpeg recusou o grafo do render: {p.stderr[-400:]}"
    return (caixa / "e2e.raw").read_bytes()


def test_chroma_key_no_grafo_de_render_tira_o_fundo(caixa):
    """A chave tem de nascer no FIM da cadeia.

    Antes dela vem um `format=yuv420p` que fecha o clipe: aplicada cedo, o
    alfa era apagado e o fundo saia com alfa 255 -- sem erro nenhum.
    """
    fonte = (
        f"color=c=0x00FF00:s={W}x{H}:d=1:r=24,"
        "drawbox=x=100:y=60:w=120:h=60:c=0xFF0000:t=fill"
    )
    dados = _render(
        [{"input": 0, "kind": "video", "sourceStart": 0.0, "duration": 1.0,
          "chromaKey": {"preset": "green", "suppress": False}}],
        [fonte], caixa,
    )
    fundo = dados[(10 * W + 10) * 4 + 3]
    objeto = dados[(90 * W + 160) * 4 + 3]
    assert fundo < 40, f"o fundo verde tinha de virar transparencia (alfa={fundo})"
    assert objeto > 200, f"o objeto tinha de continuar opaco (alfa={objeto})"


def test_mascara_no_grafo_de_render_recorta_o_clipe(caixa):
    dados = _render(
        [{"input": 0, "kind": "video", "sourceStart": 0.0, "duration": 1.0,
          "mask": {"shape": "ellipse", "x": 100, "y": 60, "w": 120, "h": 60}}],
        [f"color=c=0xFF0000:s={W}x{H}:d=1:r=24"], caixa,
    )
    assert dados[(90 * W + 160) * 4 + 3] > 200, "o centro da elipse fica opaco"
    assert dados[(65 * W + 105) * 4 + 3] < 40, "o canto da caixa fica fora"


def test_mascara_desligada_nao_mexe_no_clipe(caixa):
    """`enabled: false` e o que o botao de olho da UI manda."""
    dados = _render(
        [{"input": 0, "kind": "video", "sourceStart": 0.0, "duration": 1.0,
          "mask": {"shape": "ellipse", "x": 100, "y": 60, "w": 120, "h": 60,
                   "enabled": False}}],
        [f"color=c=0xFF0000:s={W}x{H}:d=1:r=24"], caixa,
    )
    assert dados[(10 * W + 10) * 4 + 3] > 200, "sem mascara o quadro fica inteiro"


def test_dois_clipes_com_mascara_nao_colidem_de_rotulo(caixa):
    """Cada clipe precisa do SEU ramo: `[mb]` repetido derruba o grafo."""
    dados = _render(
        [{"input": 0, "kind": "video", "sourceStart": 0.0, "duration": 0.5,
          "mask": {"shape": "rectangle", "x": 10, "y": 10, "w": 60, "h": 60}},
         {"input": 1, "kind": "video", "sourceStart": 0.0, "duration": 0.5,
          "mask": {"shape": "rectangle", "x": 200, "y": 100, "w": 60, "h": 60}}],
        [f"color=c=0xFF0000:s={W}x{H}:d=1:r=24",
         f"color=c=0x00FF00:s={W}x{H}:d=1:r=24"], caixa,
    )
    assert len(dados) == W * H * 4


def test_clipe_com_mascara_e_sem_mascara_no_mesmo_grafo(caixa):
    dados = _render(
        [{"input": 0, "kind": "video", "sourceStart": 0.0, "duration": 0.5},
         {"input": 1, "kind": "video", "sourceStart": 0.0, "duration": 0.5,
          "mask": {"shape": "rectangle", "x": 10, "y": 10, "w": 60, "h": 60}}],
        [f"color=c=0xFF0000:s={W}x{H}:d=1:r=24",
         f"color=c=0x00FF00:s={W}x{H}:d=1:r=24"], caixa,
    )
    assert len(dados) == W * H * 4

