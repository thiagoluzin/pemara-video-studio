"""Testes puros da importacao de legendas (item 123).

Exercitam os parsers SRT/VTT/ASS/SSA sem I/O e sem FFmpeg: formato pela
extensao e pelo conteudo, tempos (HH:MM:SS,mmm / MM:SS.mmm / H:MM:SS.cc),
tags, entradas tortas ignoradas e ordem de saida.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from editor_core.caption_formats import (  # noqa: E402
    build_ass,
    build_caption_text,
    build_srt,
    build_vtt,
    detect_caption_format,
    parse_ass,
    parse_caption_text,
    parse_srt,
    parse_vtt,
)
from editor_core.common import EditorSuiteError  # noqa: E402

SRT = (
    "1\n"
    "00:00:01,000 --> 00:00:02,500\n"
    "Hello world\n"
    "Second line\n"
    "\n"
    "2\n"
    "00:00:03,000 --> 00:00:04,000\n"
    "Bye\n"
)

VTT = (
    "WEBVTT\n"
    "\n"
    "00:00:01.000 --> 00:00:02.500\n"
    "<c>Hello</c> world\n"
    "\n"
    "cue2\n"
    "00:03.000 --> 00:04.000 align:start position:0%\n"
    "Bye\n"
)

ASS = (
    "[Script Info]\n"
    "Title: Teste\n"
    "\n"
    "[Events]\n"
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    "Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,{\\i1}Hello{\\i0}\\Nworld\n"
    "Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,Bye\n"
)


def test_detecta_formato_pela_extensao():
    assert detect_caption_format("legenda.SRT") == "srt"
    assert detect_caption_format("a/b/cc.vtt") == "vtt"
    assert detect_caption_format("x.ass") == "ass"
    assert detect_caption_format("x.ssa") == "ssa"
    assert detect_caption_format("video.mp4") == ""


def test_srt_basico():
    segs = parse_srt(SRT)
    assert [s["text"] for s in segs] == ["Hello world\nSecond line", "Bye"]
    assert segs[0]["start"] == 1.0 and segs[0]["end"] == 2.5
    assert segs[1]["start"] == 3.0


def test_srt_com_bom_e_crlf():
    segs = parse_srt("\ufeff" + SRT.replace("\n", "\r\n"))
    assert len(segs) == 2
    assert segs[0]["text"].startswith("Hello")


def test_srt_ignora_blocos_tortos():
    texto = "lixo sem tempo\n\n1\n00:00:01,000 --> 00:00:02,000\nOk\n\n2\nsem seta\nx\n"
    segs = parse_srt(texto)
    assert [s["text"] for s in segs] == ["Ok"]


def test_vtt_tira_tags_e_aceita_mm_ss():
    segs = parse_vtt(VTT)
    assert [s["text"] for s in segs] == ["Hello world", "Bye"]
    assert segs[0]["start"] == 1.0 and segs[0]["end"] == 2.5
    # 00:03.000 (MM:SS.mmm) -> 3s; settings depois do fim sao ignorados.
    assert segs[1]["start"] == 3.0 and segs[1]["end"] == 4.0


def test_ass_override_e_quebra_de_linha():
    segs = parse_ass(ASS)
    assert [s["text"] for s in segs] == ["Hello\nworld", "Bye"]
    assert segs[0]["start"] == 1.0 and segs[0]["end"] == 2.5


def test_ssa_com_marked_no_format():
    texto = (
        "[Events]\n"
        "Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
        "Dialogue: Marked=0,0:00:05.00,0:00:06.00,Default,,0,0,0,,Ola\n"
    )
    segs = parse_ass(texto)
    assert len(segs) == 1
    assert segs[0]["start"] == 5.0
    assert segs[0]["text"] == "Ola"


def test_ordena_por_tempo():
    texto = (
        "1\n00:00:05,000 --> 00:00:06,000\nDepois\n\n"
        "2\n00:00:01,000 --> 00:00:02,000\nAntes\n"
    )
    segs = parse_srt(texto)
    assert [s["text"] for s in segs] == ["Antes", "Depois"]


def test_duracao_zero_recebe_minimo():
    segs = parse_srt("1\n00:00:01,000 --> 00:00:01,000\nX\n")
    assert segs[0]["end"] > segs[0]["start"]


def test_parse_caption_text_detecta_pelo_conteudo():
    # Sem extensao conhecida: o sniffer reconhece o WEBVTT.
    info = parse_caption_text("cola.txt", VTT)
    assert info["format"] == "vtt"
    assert len(info["segments"]) == 2


def test_parse_caption_text_respeita_formato_forcado():
    info = parse_caption_text("sem_extensao", SRT, forced_format="srt")
    assert info["format"] == "srt"
    assert len(info["segments"]) == 2


def test_formato_desconhecido_levanta():
    with pytest.raises(EditorSuiteError) as caught:
        parse_caption_text("arquivo.xyz", "nada aqui")
    assert caught.value.code == "UNSUPPORTED_CAPTION_FORMAT"


def test_arquivo_sem_legenda_levanta():
    with pytest.raises(EditorSuiteError) as caught:
        parse_caption_text("vazio.srt", "sem nenhum cue valido")
    assert caught.value.code == "EMPTY_CAPTION_FILE"


SEGS = [
    {"start": 1.0, "end": 2.5, "text": "Hello world\nSecond line"},
    {"start": 3.0, "end": 4.0, "text": "Bye"},
]


def test_build_srt_roundtrip():
    texto = build_srt(SEGS)
    assert "00:00:01,000 --> 00:00:02,500" in texto
    assert "\r\n" in texto
    voltou = parse_srt(texto)
    assert [s["text"] for s in voltou] == ["Hello world\nSecond line", "Bye"]


def test_build_vtt_roundtrip():
    texto = build_vtt(SEGS)
    assert texto.startswith("WEBVTT")
    assert "00:00:01.000 --> 00:00:02.500" in texto
    voltou = parse_vtt(texto)
    assert [s["text"] for s in voltou] == ["Hello world\nSecond line", "Bye"]


def test_build_ass_e_ssa():
    ass = build_ass(SEGS)
    assert "[Events]" in ass and "ScriptType: v4.00+" in ass
    assert "Dialogue: 0,0:00:01.00,0:00:02.50,Default" in ass
    assert "Hello world\\NSecond line" in ass
    voltou = parse_ass(ass)
    assert [s["text"] for s in voltou] == ["Hello world\nSecond line", "Bye"]

    ssa = build_ass(SEGS, ssa=True)
    assert "ScriptType: v4.00\n" in ssa
    assert "Marked=0,0:00:01.00" in ssa


def test_build_ordena_e_ignora_vazio():
    texto = build_srt(
        [
            {"start": 5, "end": 6, "text": "Depois"},
            {"start": 1, "end": 2, "text": "  "},
            {"start": 2, "end": 3, "text": "Antes"},
        ]
    )
    assert 0 <= texto.index("Antes") < texto.index("Depois")


def test_build_caption_text_formato_desconhecido():
    with pytest.raises(EditorSuiteError) as caught:
        build_caption_text(SEGS, "xyz")
    assert caught.value.code == "UNSUPPORTED_CAPTION_FORMAT"
