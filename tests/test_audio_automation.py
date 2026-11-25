"""Item 344: automacao de volume do audio (montagem da expressao, puro).

A montagem da expressao do filtro `volume` e o fato de o `build_audio_sources`
usa-la no lugar do volume estatico. A execucao real (o FFmpeg aceitar e o
volume mudar de verdade) fica em `test_audio_automation_render.py`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.audio_automation import (  # noqa: E402
    normalize_volume_points,
    volume_filter,
)
from editor_core.render_graph import build_audio_sources  # noqa: E402
from editor_suite import ClipCreate, ClipPatch, ProjectCreate  # noqa: E402


def test_normaliza_dict_e_lista():
    por_dict = normalize_volume_points({"volume": [{"t": 2.0, "v": 0.2}, {"t": 0.0, "v": 1.0}]})
    assert [p["t"] for p in por_dict] == [0.0, 2.0]
    por_lista = normalize_volume_points([{"t": 0.0, "v": 0.5}])
    assert por_lista[0]["v"] == 0.5


def test_prende_a_faixa_e_descarta_ponto_torto():
    pontos = normalize_volume_points(
        [
            {"t": -1.0, "v": 1.0},      # t negativo: fora
            {"t": 0.0, "v": 9.0},       # acima do teto: prende em 4
            {"t": 1.0, "v": -3.0},      # abaixo do piso: prende em 0
            {"t": "x", "v": 1.0},       # tempo invalido: fora
            "torto",                    # nao e dict: fora
        ]
    )
    assert [(p["t"], p["v"]) for p in pontos] == [(0.0, 4.0), (1.0, 0.0)]


def test_sem_pontos_nao_gera_filtro():
    assert volume_filter(None) is None
    assert volume_filter({"volume": []}) is None
    assert volume_filter("lixo") is None


def test_filtro_usa_contador_de_amostras_e_conserva_canais():
    filtro = volume_filter([{"t": 0.0, "v": 0.0}, {"t": 1.0, "v": 1.0}], duration=2.0)
    assert filtro.startswith("aeval=exprs='val(ch)*(")
    assert filtro.endswith(":c=same")
    assert "(n/s)-" in filtro


def _spec(**extra):
    base = {
        "input": 0,
        "sourceStart": 0.0,
        "duration": 2.0,
        "speed": 1.0,
        "volume": 1.0,
        "pan": 0.0,
        "bus": "master",
    }
    base.update(extra)
    return base


def test_build_audio_sources_usa_a_automacao():
    filtros, _labels = build_audio_sources(
        [_spec(volumeKeyframes=[{"t": 0.0, "v": 0.0}, {"t": 2.0, "v": 1.0}])]
    )
    texto = ";".join(filtros)
    assert "aeval=exprs=" in texto and ':c=same' in texto
    assert "volume=1" not in texto, texto


def test_build_audio_sources_sem_automacao_mantem_o_fader():
    filtros, _labels = build_audio_sources([_spec(volume=0.5)])
    texto = ";".join(filtros)
    assert "volume=0.5" in texto
    assert "aeval=exprs=" not in texto


def _inject_audio(suite, pid, asset_id):
    caminho = suite.projects_root / pid / "project.json"
    projeto = json.loads(caminho.read_text(encoding="utf-8"))
    projeto.setdefault("assets", []).append(
        {
            "assetId": asset_id,
            "kind": "audio",
            "duration": 4.0,
            "name": f"{asset_id}.wav",
            "relativePath": f"media/{asset_id}.wav",
        }
    )
    caminho.write_text(json.dumps(projeto), encoding="utf-8")


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def test_clipe_audio_persiste_keyframes_de_volume(suite):
    pid = suite.create_project(ProjectCreate(name="AUTO"))["projectId"]
    _inject_audio(suite, pid, "audauto001")
    info = suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=int(suite.get_project(pid)["revision"]),
            track="voice",
            assetId="audauto001",
            sourceStart=0.0,
            sourceEnd=4.0,
            timelineStart=0.0,
        ),
    )
    clip_id = next(c["clipId"] for c in info["clips"] if c.get("track") == "voice")
    suite.patch_clip(
        pid,
        clip_id,
        ClipPatch(
            expectedRevision=int(suite.get_project(pid)["revision"]),
            keyframes={"volume": [{"t": 0.0, "v": 0.0}, {"t": 2.0, "v": 1.0}]},
        ),
    )
    clip = next(
        c for c in suite.get_project(pid)["clips"] if c["clipId"] == clip_id
    )
    pontos = clip["keyframes"]["volume"]
    assert [p["t"] for p in pontos] == [0.0, 2.0]
    assert pontos[-1]["v"] == pytest.approx(1.0)
