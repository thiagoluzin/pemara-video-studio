"""Itens 47-57: o motor de cor (o que faltava do painel Lumetri).

A regra da casa: **comparar o texto do filtro nao prova nada.** Cada grafo
deste modulo e EXECUTADO pelo FFmpeg. Foi assim que apareceram, medindo:

* `zscale` aparece na lista de filtros deste build e **nao produz pacote
  nenhum** -- a cadeia de tone mapping tinha de usar `colorspace` no lugar;
* `colorspace=itrc=bt709:trc=linear` sozinho e **invalido** ("Error opening
  output files"): o filtro exige `iall`/`all` junto;
* `itrc=bt2020` e recusado: o transfer de HDR se chama `bt2020-10`;
* `lut3d` com o caminho escapado com DOIS backslashes tambem e recusado --
  o escape certo e um so, dentro de aspas simples.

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

from editor_core.color_graph import (  # noqa: E402
    COLOR_SPACES,
    COMPARE_MODES,
    CURVE_CHANNELS,
    HSL_BANDS,
    SCOPE_KINDS,
    TONE_MAP_ALGOS,
    TRC_POR_ESPACO,
    average_rgb,
    color_management_filters,
    color_match_filters,
    color_match_gains,
    comparison_filters,
    curves_filter,
    hsl_secondary_filters,
    lut_filters,
    normalize_color_management,
    normalize_curves,
    normalize_hsl_secondary,
    normalize_wheels,
    scopes_filters,
    wheels_filters,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
W, H = 320, 180


def _roda(grafo: str, caixa: Path, *, duas: bool = False) -> bytes:
    """Executa o filter_complex e devolve o primeiro quadro em RGB24."""
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "lavfi", "-i", f"testsrc=size={W}x{H}:rate=24:duration=1"]
    if duas:
        cmd += ["-f", "lavfi", "-i", f"smptebars=size={W}x{H}:rate=24:duration=1"]
    cmd += ["-filter_complex", grafo, "-map", "[saida]", "-frames:v", "1",
            "-pix_fmt", "rgb24", "-f", "rawvideo", str(caixa / "o.raw")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode == 0, f"o FFmpeg recusou o grafo: {p.stderr[-400:]}"
    return (caixa / "o.raw").read_bytes()


def _corrente(cadeia) -> str:
    """Cadeia linear de filtros -> filter_complex rotulado.

    Cadeia vazia vira `null`: `[0][saida]` nao e grafo valido, e a linha de
    base do "antes" precisa de existir de verdade.
    """
    itens = [cadeia] if isinstance(cadeia, str) else list(cadeia)
    return "[0]" + (",".join(itens) if itens else "null") + "[saida]"


@pytest.fixture()
def caixa(tmp_path):
    return tmp_path


@pytest.fixture(scope="module")
def cubo(tmp_path_factory):
    """Um .cube identidade de verdade (2x2x2) para o `lut3d`."""
    pasta = tmp_path_factory.mktemp("lut")
    linhas = ['TITLE "identidade"', "LUT_3D_SIZE 2"]
    for azul in (0, 1):
        for verde in (0, 1):
            for vermelho in (0, 1):
                linhas.append(f"{vermelho:.6f} {verde:.6f} {azul:.6f}")
    caminho = pasta / "id.cube"
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return caminho


# ----------------------------------------------------------------------
# catalogo
# ----------------------------------------------------------------------
def test_os_catalogos_do_painel():
    assert CURVE_CHANNELS == ("master", "red", "green", "blue")
    assert len(HSL_BANDS) == 6
    assert SCOPE_KINDS == ("waveform", "parade", "vectorscope", "histogram")
    assert COMPARE_MODES == ("split", "wipe", "side_by_side")
    assert "hable" in TONE_MAP_ALGOS and "none" in TONE_MAP_ALGOS


def test_todo_espaco_de_cor_tem_traducao_de_transfer():
    """Sem isto, escolher BT.2020 no painel derrubava a exportacao."""
    for espaco in COLOR_SPACES:
        assert espaco in TRC_POR_ESPACO, espaco


# ----------------------------------------------------------------------
# 50 -- curvas
# ----------------------------------------------------------------------
def test_curvas_ordenam_os_pontos_e_prendem_em_0_1():
    pontos = normalize_curves({"master": [[0.9, 1.4], [0.1, -0.2], [0.5, 0.5]]})
    assert pontos["master"] == [(0.1, 0.0), (0.5, 0.5), (0.9, 1.0)]


def test_curvas_sem_pontos_suficientes_nao_viram_filtro():
    assert curves_filter({}) is None
    assert curves_filter({"master": [[0.5, 0.5]]}) is None


def test_curva_identidade_e_descartada():
    """(0,0)-(1,1) nao muda pixel nenhum: nao entra no grafo."""
    assert curves_filter({"master": [[0, 0], [1, 1]]}) is None


def test_curva_master_renderiza(caixa):
    filtro = curves_filter({"master": [[0, 0], [0.5, 0.62], [1, 1]]})
    assert filtro is not None
    assert len(_roda(_corrente(filtro), caixa)) == W * H * 3


def test_curvas_por_canal_renderizam(caixa):
    filtro = curves_filter({"red": [[0, 0.05], [1, 1]], "blue": [[0, 0], [1, 0.9]]})
    assert "red=" in filtro and "blue=" in filtro
    assert len(_roda(_corrente(filtro), caixa)) == W * H * 3


def test_curva_levanta_o_meio_tom(caixa):
    """A curva tem de MUDAR o pixel, nao so existir."""
    base = _roda(_corrente([]), caixa)
    alta = _roda(_corrente(curves_filter({"master": [[0, 0], [0.5, 0.8], [1, 1]]})), caixa)
    assert sum(alta) > sum(base), "a curva para cima tinha de clarear"


# ----------------------------------------------------------------------
# 51 -- rodas de cor
# ----------------------------------------------------------------------
def test_rodas_neutras_nao_viram_filtro():
    assert wheels_filters({}) is None
    assert wheels_filters({"lift": {"r": 0, "g": 0, "b": 0}}) is None


def test_rodas_mapeiam_lift_gamma_gain_para_colorbalance():
    """Sombras=rs/gs/bs, medios=rm/gm/bm, altos=rh/gh/bh."""
    filtro = wheels_filters({
        "lift": {"r": 0.2, "g": 0.0, "b": -0.2},
        "gamma": {"r": 0.0, "g": 0.1, "b": 0.0},
        "gain": {"r": 0.0, "g": 0.0, "b": 0.3},
    })
    assert filtro.startswith("colorbalance=")
    assert "rs=0.2" in filtro and "bs=-0.2" in filtro
    assert "gm=0.1" in filtro
    assert "bh=0.3" in filtro


def test_rodas_renderizam(caixa):
    filtro = wheels_filters({"lift": {"r": 0.15, "b": -0.1}, "gain": {"g": 0.2}})
    assert len(_roda(_corrente(filtro), caixa)) == W * H * 3


# ----------------------------------------------------------------------
# 52 -- HSL secondary
# ----------------------------------------------------------------------
def test_hsl_secundario_neutro_nao_gera_filtro():
    assert hsl_secondary_filters({}) == []
    assert hsl_secondary_filters({"red": {"hue": 0, "saturation": 0, "lightness": 0}}) == []


def test_hsl_secundario_gera_um_filtro_por_faixa():
    filtros = hsl_secondary_filters({
        "red": {"hue": 20, "saturation": 0.3},
        "blue": {"lightness": -0.2},
        "green": {},
    })
    assert len(filtros) == 2, filtros
    assert any("colors=r" in f for f in filtros)
    assert any("colors=b" in f for f in filtros)
    assert not any("colors=g" in f for f in filtros)


def test_hsl_secundario_renderiza(caixa):
    filtros = hsl_secondary_filters({"red": {"hue": 30}, "cyan": {"saturation": 0.4}})
    assert len(_roda(_corrente(filtros), caixa)) == W * H * 3


# ----------------------------------------------------------------------
# 47/48 -- gerenciamento de cor e tone mapping
# ----------------------------------------------------------------------
def test_color_management_desligado_nao_monta_nada():
    assert color_management_filters({}) == []
    assert color_management_filters({"enabled": False, "input": "bt2020"}) == []


def test_color_management_recusa_espaco_que_nao_existe():
    cfg = normalize_color_management({"enabled": True, "input": "bt2020nc", "output": "xyz"})
    assert cfg["input"] == "bt709"
    assert cfg["output"] == "bt709"


def test_color_management_troca_de_espaco_renderiza(caixa):
    filtros = color_management_filters(
        {"enabled": True, "input": "bt709", "working": "bt2020", "output": "bt709"}
    )
    assert len(_roda(_corrente(filtros), caixa)) == W * H * 3


@pytest.mark.parametrize("algoritmo", [a for a in TONE_MAP_ALGOS if a != "none"])
@pytest.mark.parametrize("entrada", ["bt709", "bt2020"])
def test_tone_mapping_todos_os_algoritmos(algoritmo, entrada, caixa):
    """Doze combinacoes: cada uma tem de ser ACEITA pelo FFmpeg.

    `itrc=bt2020` e recusado -- o transfer de HDR chama-se `bt2020-10`. Sem
    a traducao, seis destas doze combinacoes falhavam.
    """
    filtros = color_management_filters({
        "enabled": True, "input": entrada, "working": entrada,
        "output": "bt709", "toneMap": algoritmo,
    })
    assert len(filtros) == 3
    assert "tonemap=tonemap=" + algoritmo in filtros[1]
    assert len(_roda(_corrente(filtros), caixa)) == W * H * 3


def test_a_cadeia_de_tone_mapping_nao_usa_zscale():
    """`zscale` existe na lista mas nao produz pacote neste build."""
    filtros = color_management_filters({
        "enabled": True, "input": "bt709", "working": "bt709",
        "output": "bt709", "toneMap": "hable",
    })
    assert not any("zscale" in f for f in filtros)
    assert any("trc=linear" in f for f in filtros), "o tonemap exige luz linear"


# ----------------------------------------------------------------------
# 54 -- LUT
# ----------------------------------------------------------------------
def test_lut_sem_caminho_nao_monta_nada():
    assert lut_filters("") == []
    assert lut_filters(None) == []


def test_lut_escapa_o_dois_pontos_do_drive(cubo):
    filtro = lut_filters(cubo)[0]
    # UM backslash dentro de aspas simples: com dois, o FFmpeg recusa.
    assert ":\\\\:" not in filtro.replace("/", "/")
    assert "\\:" in filtro
    assert filtro.count("'") == 2


def test_lut_renderiza(caixa, cubo):
    assert len(_roda(";".join(lut_filters(cubo)), caixa)) == W * H * 3


def test_lut_parcial_mistura_com_o_original(caixa, cubo):
    filtros = lut_filters(cubo, intensity=0.4)
    assert any("split=2" in f for f in filtros), "precisa de dois ramos"
    assert any("blend=" in f for f in filtros)
    assert len(_roda(";".join(filtros), caixa)) == W * H * 3


# ----------------------------------------------------------------------
# 55 -- color match
# ----------------------------------------------------------------------
def test_color_match_calcula_ganhos():
    ganhos = color_match_gains((50.0, 100.0, 200.0), (100.0, 100.0, 100.0))
    assert ganhos["r"] == pytest.approx(2.0)
    assert ganhos["g"] == pytest.approx(1.0)
    assert ganhos["b"] == pytest.approx(0.5)


def test_color_match_prende_o_ganho_e_a_forca():
    ganhos = color_match_gains((1.0, 1.0, 1.0), (255.0, 255.0, 255.0))
    assert all(0.25 <= v <= 4.0 for v in ganhos.values())
    # forca 0 = nao mexe
    neutro = color_match_gains((10.0, 10.0, 10.0), (200.0, 200.0, 200.0), forca=0.0)
    assert all(v == pytest.approx(1.0) for v in neutro.values())


def test_color_match_nao_divide_por_zero():
    ganhos = color_match_gains((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
    assert all(v <= 4.0 for v in ganhos.values())


def test_color_match_identico_nao_gera_filtro():
    assert color_match_filters((50.0, 60.0, 70.0), (50.0, 60.0, 70.0)) is None


def test_color_match_renderiza(caixa):
    filtro = color_match_filters((40.0, 80.0, 120.0), (120.0, 90.0, 60.0))
    assert filtro is not None
    assert len(_roda(_corrente(filtro), caixa)) == W * H * 3


def test_average_rgb_mede_a_cor_media(tmp_path):
    """Mede a MEDIA do quadro, nao um pixel: a fonte e um vermelho puro."""
    fonte = tmp_path / "vermelho.mp4"
    subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i",
         f"color=c=0xFF0000:s={W}x{H}:d=1:r=24", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", str(fonte)],
        check=True,
    )
    r, g, b = average_rgb(FFMPEG, fonte, at=0.5)
    assert r > 180 and g < 90 and b < 90, (r, g, b)


# ----------------------------------------------------------------------
# 56 -- scopes
# ----------------------------------------------------------------------
# Os scopes NAO sao pass-through: eles trocam a geometria (medido --
# waveform 320x256, vectorscope 256x256, histograma 256x636). Sao uma vista
# de diagnostico para o painel, nao um filtro da cadeia de exportacao.
GEOMETRIA_DO_SCOPE = {
    "waveform": (320, 256),
    "parade": (320, 256),
    "vectorscope": (256, 256),
    "histogram": (256, 636),
}


@pytest.mark.parametrize("kind", list(SCOPE_KINDS))
def test_scope_renderiza(kind, caixa):
    dados = _roda(_corrente(scopes_filters(kind)), caixa)
    largura, altura = GEOMETRIA_DO_SCOPE[kind]
    assert len(dados) == largura * altura * 3, kind


def test_scope_desenha_algo_e_nao_preto(caixa):
    """Um scope todo preto "renderiza" e nao serve para nada."""
    dados = _roda(_corrente(scopes_filters("waveform")), caixa)
    assert sum(dados) > 0, "o waveform saiu preto"


def test_parade_e_o_waveform_em_tres_faixas():
    assert "display=parade" in scopes_filters("parade")[0]
    assert "display=stack" in scopes_filters("waveform")[0]


def test_scope_desconhecido_e_recusado():
    with pytest.raises(ValueError, match="Scope desconhecido"):
        scopes_filters("holograma")


# ----------------------------------------------------------------------
# 57 -- comparison view
# ----------------------------------------------------------------------
@pytest.mark.parametrize("modo", list(COMPARE_MODES))
def test_comparacao_renderiza(modo, caixa):
    filtros = comparison_filters(modo, original_label="[0]", graded_label="[1]")
    dados = _roda(";".join(filtros), caixa, duas=True)
    assert len(dados) == W * H * 3


def test_comparacao_split_mostra_os_dois_lados(caixa):
    """Metade esquerda do original, metade direita do corrigido."""
    filtros = comparison_filters("split", original_label="[0]", graded_label="[1]")
    dados = _roda(";".join(filtros), caixa, duas=True)
    # `smptebars` tem barras coloridas na esquerda; o original e o [0].
    original = _roda("[0]null[saida]", caixa, duas=True)
    esquerda_igual = dados[: W // 2 * 3] == original[: W // 2 * 3]
    assert esquerda_igual, "a metade esquerda tem de ser o original"


def test_comparacao_modo_desconhecido_e_recusado():
    with pytest.raises(ValueError, match="comparacao"):
        comparison_filters("espelho")


# ----------------------------------------------------------------------
# Integracao com o grade global (itens 47/50/51/52)
# ----------------------------------------------------------------------
def test_grade_global_com_blocos_de_cor_renderiza(caixa):
    """A cadeia inteira (management + curvas + rodas + HSL) e aceita e roda."""
    from editor_core.grade_graph import build_grade_filters

    grade = {
        "enabled": True,
        "colorManagement": {
            "enabled": True, "input": "bt709", "working": "bt2020", "output": "bt709",
        },
        "curves": {"master": [[0, 0], [0.5, 0.75], [1, 1]]},
        "wheels": {"gain": {"g": 0.15}},
        "hslSecondary": {"red": {"saturation": 0.4}},
    }
    filtros, rotulo = build_grade_filters(grade, "0", "saida")
    assert rotulo == "saida"
    dados = _roda(";".join(filtros), caixa)
    assert len(dados) == W * H * 3


def test_grade_global_com_lut_de_entrada_renderiza(caixa, cubo):
    """Item 208: a LUT de entrada entra no grade e o FFmpeg a aceita."""
    from editor_core.grade_graph import build_grade_filters

    grade = {"enabled": True, "lut": {"path": str(cubo), "intensity": 0.6}}
    filtros, rotulo = build_grade_filters(grade, "0", "saida")
    assert rotulo == "saida"
    assert any("lut3d" in f for f in filtros)
    dados = _roda(";".join(filtros), caixa)
    assert len(dados) == W * H * 3


def test_wipe_prende_a_posicao():
    filtros = comparison_filters("wipe", position=5.0)
    assert "crop=iw*0.98" in filtros[0], filtros
    filtros = comparison_filters("wipe", position=-1.0)
    assert "crop=iw*0.02" in filtros[0], filtros
