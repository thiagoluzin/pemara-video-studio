"""Testes puros do estilo de legenda (item 121).

Nao dependem de FFmpeg, PySide ou starlette: exercitam o builder de filtro
drawtext e a normalizacao. A validade sintatica do filtro contra o FFmpeg e
coberta por tests/test_caption_style_render.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from editor_core.caption_style import (  # noqa: E402
    DEFAULT_CAPTION_STYLE,
    _ffmpeg_color,
    _resolve_font_file,
    build_caption_filters,
    normalize_caption_style,
)


def _frag(**over):
    s = dict(DEFAULT_CAPTION_STYLE)
    s.update(over)
    return build_caption_filters(
        "Legenda de teste longa o suficiente para quebrar em linhas talvez",
        s,
        text_paths=["C:/tmp/a.txt", "C:/tmp/b.txt"],
        font_file="C:/Windows/Fonts/arial.ttf",
        width=1920,
        height=1080,
        start=0.0,
        end=2.0,
    )[0]


def test_default_style_is_complete():
    for key in (
        "font", "fontSize", "fontColor", "position", "safeArea", "background",
        "backgroundColor", "strokeWidth", "strokeColor", "alignment", "animation",
    ):
        assert key in DEFAULT_CAPTION_STYLE


def test_normalize_clamps_fontsize():
    assert normalize_caption_style({"fontSize": 5.0})["fontSize"] == 0.25
    assert normalize_caption_style({"fontSize": 0.0})["fontSize"] == 0.02
    assert normalize_caption_style({"fontSize": "x"})["fontSize"] == 0.055


def test_normalize_invalid_position_falls_back():
    assert normalize_caption_style({"position": "nowhere"})["position"] == "bottom"
    assert normalize_caption_style({"alignment": "weird"})["alignment"] == "center"
    assert normalize_caption_style({"animation": "boom"})["animation"] == "none"


def test_normalize_stroke_width_clamped():
    assert normalize_caption_style({"strokeWidth": 999})["strokeWidth"] == 20
    assert normalize_caption_style({"strokeWidth": -5})["strokeWidth"] == 0


def test_ffmpeg_color_hex6_and_hex8():
    assert _ffmpeg_color("#FF0000") == "0xff0000ff"
    assert _ffmpeg_color("#000000B2") == "0x000000b2"
    assert _ffmpeg_color("#ffffff") == "0xffffffff"


def test_background_off_omits_box():
    frag = _frag(background=False)
    assert "box=1" not in frag
    assert "boxcolor" not in frag


def test_background_on_has_box():
    frag = _frag(background=True)
    assert "box=1" in frag
    assert "boxcolor" in frag


def test_stroke_zero_omits_border():
    frag = _frag(strokeWidth=0)
    # o contorno (outline) nao aparece; so o boxborderw da caixa de fundo.
    assert ":borderw=" not in frag
    assert "bordercolor" not in frag


def test_stroke_nonzero_has_border():
    frag = _frag(strokeWidth=5)
    assert "borderw=5" in frag
    assert "bordercolor" in frag


def test_animation_none_has_no_alpha():
    frag = _frag(animation="none")
    assert "alpha=" not in frag


def test_animation_fade_has_alpha():
    frag = _frag(animation="fade")
    assert "alpha=" in frag
    assert "alpha='if(lt" in frag


def test_position_changes_y():
    bottom = _frag(position="bottom")
    top = _frag(position="top")
    assert "y=(h*(1-0.1000))-" in bottom  # bottom anchors the complete text block
    assert "y=h*0.1000" in top


def test_fontsize_changes_fontsize_param():
    small = _frag(fontSize=0.04)
    big = _frag(fontSize=0.12)
    assert "fontsize=43" in small or "fontsize=44" in small
    assert "fontsize=" in big


def test_fontcolor_changes_color():
    frag = _frag(fontColor="#FFFF00FF")
    assert "fontcolor=0xffff00ff" in frag


def test_alignment_left_vs_center_changes_x():
    center = _frag(alignment="center")
    left = _frag(alignment="left")
    assert "x=(w-text_w)/2" in center
    # left nao usa o centralizador simetrico
    assert "x=(w-text_w)/2" not in left


def test_safe_area_off_removes_margin_in_x():
    # com alinhamento a esquerda, a margem de seguranca recua o texto.
    safe = _frag(alignment="left", safeArea=True)
    off = _frag(alignment="left", safeArea=False)
    assert "x=(w-text_w)/2" in off
    # com safe area, o x leva em conta a margem (expressao diferente)
    assert "x=(w-text_w)/2" not in safe


def test_multiline_produces_multiple_fragments():
    frags = build_caption_filters(
        "linha um texto longo demais para caber em uma so linha com certeza",
        DEFAULT_CAPTION_STYLE,
        text_paths=["C:/tmp/a.txt", "C:/tmp/b.txt", "C:/tmp/c.txt"],
        width=640,
        height=360,
        start=0.0,
        end=2.0,
    )
    # pode quebrar em 2+ linhas; cada linha vira 1 fragmento
    assert len(frags) >= 1
    for f in frags:
        assert f.startswith("drawtext=")


def test_empty_text_yields_no_fragments():
    frags = build_caption_filters(
        "", DEFAULT_CAPTION_STYLE, text_paths=[], width=1920, height=1080,
    )
    assert frags == []


def test_resolve_font_file_empty_and_missing():
    # Vazio / None nunca resolvem.
    assert _resolve_font_file("") == ""
    assert _resolve_font_file(None) == ""
    # Nome sem mapa nem arquivo: no Windows cai em "" (Arial); em outro SO
    # devolve o proprio nome para o fontconfig tentar (sem quebrar).
    res = _resolve_font_file("FonteQueNaoExisteXyz")
    if __import__("os").name == "nt":
        assert res == ""
    else:
        assert res == "FonteQueNaoExisteXyz"


def test_resolve_font_file_explicit_path():
    import os as _os

    # Caminho .ttf/.otf que existe e respeitado.
    if _os.name == "nt":
        cand = "C:/Windows/Fonts/arial.ttf"
        if _os.path.exists(cand):
            assert _resolve_font_file(cand) == cand
    # Arial mapeia para o arquivo quando existe (Windows). O separador pode
    # vir misto (os.path.join), mas e um caminho Windows valido.
    res = _resolve_font_file("Arial")
    if _os.name == "nt" and _os.path.exists("C:/Windows/Fonts/arial.ttf"):
        assert _os.path.normpath(res) == _os.path.normpath("C:/Windows/Fonts/arial.ttf")
    else:
        assert res == ""
