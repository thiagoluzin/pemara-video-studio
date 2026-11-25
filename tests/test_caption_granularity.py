"""Testes puros da granularidade de legendas (item 120).

Nao dependem de FFmpeg, PySide ou Whisper: exercitam apenas o gerador de
payloads `caption_clip_specs`, que transforma segmentos transcritos em clipes
de texto por frase ("segment") ou por palavra ("word", karaoke).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from editor_core.captions import caption_clip_specs  # noqa: E402


def _segment(start, end, text, words=None):
    seg = {"start": start, "end": end, "text": text}
    if words is not None:
        seg["words"] = words
    return seg


def _word(start, end, text):
    return {"start": start, "end": end, "text": text}


def test_segment_granularity_um_clipe_por_frase():
    segments = [
        _segment(0.0, 1.0, "Hello world", [_word(0.0, 0.5, "Hello"), _word(0.5, 1.0, "world")]),
        _segment(1.0, 2.0, "Outra frase", [_word(1.0, 2.0, "Outra")]),
    ]
    specs = caption_clip_specs(segments, granularity="segment")
    assert [s["text"] for s in specs] == ["Hello world", "Outra frase"]
    assert all(s["track"] == "caption" for s in specs)
    assert specs[0]["timelineStart"] == 0.0
    assert specs[0]["duration"] == 1.0


def test_word_granularity_um_clipe_por_palavra():
    segments = [
        _segment(
            0.0,
            1.0,
            "Hello world",
            [_word(0.0, 0.4, "Hello"), _word(0.4, 1.0, "world")],
        ),
    ]
    specs = caption_clip_specs(segments, granularity="word")
    assert [s["text"] for s in specs] == ["Hello", "world"]
    assert specs[0]["timelineStart"] == 0.0
    assert specs[0]["duration"] == 0.4
    assert specs[1]["timelineStart"] == 0.4
    assert specs[1]["duration"] == 0.6


def test_word_granularity_sem_words_cai_para_frase():
    # Sem timestamps de palavra a fala nao pode sumir: cai para a frase.
    segments = [_segment(0.0, 2.0, "Frase sem palavras")]
    specs = caption_clip_specs(segments, granularity="word")
    assert [s["text"] for s in specs] == ["Frase sem palavras"]


def test_granularity_invalida_vira_segment():
    segments = [_segment(0.0, 1.0, "Texto", [_word(0.0, 1.0, "Texto")])]
    specs = caption_clip_specs(segments, granularity="karaoke-do-premiere")
    assert [s["text"] for s in specs] == ["Texto"]


def test_words_vazias_sao_ignoradas():
    segments = [
        _segment(
            0.0,
            1.0,
            "Hello world",
            [_word(0.0, 0.3, "  "), _word(0.3, 0.6, "Hello"), _word(0.6, 1.0, "world")],
        ),
    ]
    specs = caption_clip_specs(segments, granularity="word")
    assert [s["text"] for s in specs] == ["Hello", "world"]


def test_source_offset_desloca_tempos():
    segments = [_segment(0.0, 1.0, "Oi", [_word(0.0, 0.5, "Oi")])]
    specs = caption_clip_specs(segments, granularity="word", source_offset=10.0)
    assert specs[0]["timelineStart"] == 10.0
    assert specs[0]["duration"] == 0.5


def test_duracao_minima_de_palavra():
    segments = [_segment(0.0, 0.5, "hi", [_word(0.2, 0.2, "hi")])]
    specs = caption_clip_specs(segments, granularity="word")
    assert specs[0]["duration"] >= 0.04


def test_order_sequencial_entre_palavras():
    segments = [
        _segment(0.0, 1.0, "a b", [_word(0.0, 0.5, "a"), _word(0.5, 1.0, "b")]),
        _segment(1.0, 2.0, "c", [_word(1.0, 2.0, "c")]),
    ]
    specs = caption_clip_specs(segments, granularity="word", base_order=5)
    assert [s["order"] for s in specs] == [5, 6, 7]


def test_estilo_normalizado_no_clipe():
    segments = [_segment(0.0, 1.0, "Oi", [_word(0.0, 1.0, "Oi")])]
    specs = caption_clip_specs(
        segments, style={"fontSize": 99.0, "position": "nao-existe"}
    )
    assert specs[0]["captionStyle"]["fontSize"] == 0.25
    assert specs[0]["captionStyle"]["position"] == "bottom"


def test_metadados_e_ids_unicos():
    segments = [
        _segment(0.0, 1.0, "Hello world", [_word(0.0, 0.5, "Hello"), _word(0.5, 1.0, "world")])
    ]
    specs = caption_clip_specs(
        segments,
        granularity="word",
        language="en",
        job_id="job1",
        source="asset",
        asset_id="asset1",
    )
    assert len({s["clipId"] for s in specs}) == len(specs)
    assert all(s["language"] == "en" for s in specs)
    assert all(s["generatedBy"] == "offline_cpu_asr" for s in specs)
    assert all(s["captionJobId"] == "job1" for s in specs)
    assert all(s["captionSourceAssetId"] == "asset1" for s in specs)


def test_entradas_invalidas_sao_ignoradas():
    segments = [None, "texto solto", _segment(0.0, 1.0, "Ok"), _segment(2.0, 3.0, "  ")]
    specs = caption_clip_specs(segments, granularity="segment")
    assert [s["text"] for s in specs] == ["Ok"]
