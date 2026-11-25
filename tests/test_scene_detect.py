"""Item 21: deteccao de corte de cena (parser puro).

O FFmpeg real e exercitado em `test_export_desktop.py::test_detect_scenes_com_corte`.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from editor_core.scene_detect import (  # noqa: E402
    black_filter,
    flash_filter,
    freeze_filter,
    parse_blackdetect,
    parse_flashdetect,
    parse_frame_times,
    parse_freezedetect,
    parse_showinfo_scenes,
    scene_filter,
)


def test_scene_filter_formata_e_limita_o_limiar():
    assert scene_filter(0.3) == "select='gt(scene,0.3000)',showinfo"
    assert scene_filter(2.0) == "select='gt(scene,1.0000)',showinfo"
    assert scene_filter(-1) == "select='gt(scene,0.0100)',showinfo"


def test_parse_extrai_pts_time():
    saida = (
        "[Parsed_showinfo_1 @ 0x1] n:0 pts:12 pts_time:1.200 pos:1\n"
        "[Parsed_showinfo_1 @ 0x1] n:5 pts:25 pts_time:2.500 pos:2\n"
        "[Parsed_showinfo_1 @ 0x1] n:9 sem tempo aqui\n"
    )
    assert parse_showinfo_scenes(saida) == [1.2, 2.5]


def test_parse_ordena_e_remove_duplicados():
    assert parse_showinfo_scenes("pts_time:2.0\npts_time:1.0\npts_time:2.0\n") == [
        1.0,
        2.0,
    ]


def test_parse_vazio():
    assert parse_showinfo_scenes("") == []
    assert parse_showinfo_scenes(None) == []


def test_blackdetect_filtro_e_parser():
    assert black_filter(0.4, 0.1) == "blackdetect=d=0.400:pic_th=0.100"
    saida = (
        "[blackdetect @ 0x1] black_start:1.000 black_end:2.500 "
        "black_duration:1.500\n"
    )
    assert parse_blackdetect(saida) == [{"start": 1.0, "end": 2.5}]


def test_freezedetect_filtro_e_parser():
    assert freeze_filter(-60, 0.5) == "freezedetect=n=-60.0dB:d=0.500"
    saida = "freeze_start: 3.000\nfreeze_end: 4.200\n"
    assert parse_freezedetect(saida) == [{"start": 3.0, "end": 4.2}]


def test_flashdetect_filtro_e_parser():
    assert flash_filter(0.02, 0.9) == "negate,blackdetect=d=0.020:pic_th=0.900"
    saida = "black_start:1.000 black_end:1.040 black_duration:0.040\n"
    assert parse_flashdetect(saida) == [{"start": 1.0, "end": 1.04}]


def test_parse_frame_times_acha_buraco():
    # 30 fps (~0.0333 s por quadro); 0.100 -> 0.200 pula ~3 quadros.
    csv = "0.000\n0.033\n0.067\n0.100\n0.200\n0.233\n"
    buracos = parse_frame_times(csv, 30.0, 1.5)
    assert len(buracos) == 1
    assert buracos[0]["start"] == 0.1
    assert buracos[0]["end"] == 0.2
    assert buracos[0]["missing"] >= 2


def test_parse_frame_times_sem_buraco():
    csv = "\n".join(f"{i / 30.0:.3f}" for i in range(20))
    assert parse_frame_times(csv, 30.0, 1.5) == []


def test_parse_frame_times_ignora_lixo_e_usa_30fps_padrao():
    assert parse_frame_times("abc\n0.0\n0.5\n", 0.0, 1.5) == [
        {"start": 0.0, "end": 0.5, "missing": 14}
    ]
