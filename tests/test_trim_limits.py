"""Limites de aparacao por clipe (P328 — monitor de trim).

O monitor de trim PROMETE mostrar onde a midia acaba. Essa promessa so vale
se o numero vier do nucleo: se o painel recalculasse o limite, teriamos duas
regras para a mesma coisa e uma delas envelheceria.

Estes casos fixam a leitura do nucleo (`trim_limits`): janela atual, handles
disponiveis em tempo de saida, instante do limite na timeline e o instante do
limite no arquivo. Sem FFmpeg: o asset e injetado no JSON do projeto.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtGui")

from editor_core.common import EditorSuiteError  # noqa: E402
from editor_core.render_graph import MIN_CLIP_SECONDS  # noqa: E402
from tests.test_timeline_edicao import _add, _video  # noqa: E402
from tests.test_timeline_edicao import ctl as shared_ctl  # noqa: E402

ctl = shared_ctl


def test_limites_de_um_clipe_de_midia_no_arquivo_inteiro(ctl):
    """Um clipe que usa o arquivo todo nao tem handle: o limite e a propria borda."""
    suite, controller, pid = ctl
    asset = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", asset, 0.0)

    limites = suite.trim_limits(pid, clip_id)
    assert limites["clipId"] == clip_id
    assert limites["assetId"] == asset
    assert limites["assetDuration"] == pytest.approx(10.0)
    assert limites["sourceStart"] == pytest.approx(0.0)
    assert limites["sourceEnd"] == pytest.approx(10.0)
    assert limites["outputDuration"] == pytest.approx(10.0)
    assert limites["handleBefore"] == pytest.approx(0.0)
    assert limites["handleAfter"] == pytest.approx(0.0)
    assert limites["limitInTime"] == pytest.approx(0.0)
    assert limites["limitOutTime"] == pytest.approx(10.0)
    assert limites["limitInSource"] == pytest.approx(0.0)
    assert limites["limitOutSource"] == pytest.approx(10.0)
    assert limites["limitKind"] == "asset"
    assert limites["timeless"] is False
    assert limites["minDuration"] == pytest.approx(MIN_CLIP_SECONDS)


def test_limites_mostram_a_midia_que_sobrou_fora_do_trecho(ctl):
    """Depois de apurar a entrada, o handle mostra a media que sobrou antes."""
    suite, controller, pid = ctl
    asset = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", asset, 0.0)

    assert controller.commitTrim(clip_id, "start", 2.0) is True

    limites = suite.trim_limits(pid, clip_id)
    # A borda de entrada foi para 2 s: a timeline comeca em 2 e a fonte em 2.
    assert limites["timelineStart"] == pytest.approx(2.0)
    assert limites["sourceStart"] == pytest.approx(2.0)
    assert limites["sourceEnd"] == pytest.approx(10.0)
    # A entrada adjacente e a media antes do In: 2 s de arquivo.
    assert limites["handleBefore"] == pytest.approx(2.0)
    assert limites["handleAfter"] == pytest.approx(0.0)
    # O limite da midia continua no instante 0 da timeline.
    assert limites["limitInTime"] == pytest.approx(0.0)
    assert limites["limitOutTime"] == pytest.approx(10.0)


def test_limites_respeitam_a_velocidade_do_trecho(ctl):
    """A 2x, dois segundos de arquivo valem um segundo de saida."""
    suite, controller, pid = ctl
    asset = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", asset, 0.0)
    assert controller.setClipSpeed(clip_id, 2.0) is True

    limites = suite.trim_limits(pid, clip_id)
    assert limites["outputDuration"] == pytest.approx(5.0)
    assert limites["speed"] == pytest.approx(2.0)
    assert limites["handleBefore"] == pytest.approx(0.0)
    assert limites["handleAfter"] == pytest.approx(0.0)

    # Apura a entrada em 1 s de SAIDA (2 s de arquivo).
    assert controller.commitTrim(clip_id, "start", 1.0) is True
    limites = suite.trim_limits(pid, clip_id)
    assert limites["sourceStart"] == pytest.approx(2.0)
    assert limites["handleBefore"] == pytest.approx(1.0)
    assert limites["timelineStart"] == pytest.approx(1.0)
    assert limites["limitInTime"] == pytest.approx(0.0)


def test_limites_de_um_clipe_de_texto_nao_tem_midia(ctl):
    """Trecho sem arquivo nao tem limite de midia: o painel diz isso."""
    suite, controller, pid = ctl
    assert controller.addTextClip("Legenda", 0.0, 4.0) is True
    clip_id = next(c["clipId"] for t in controller.tracks for c in t["clips"])

    limites = suite.trim_limits(pid, clip_id)
    assert limites["timeless"] is True
    assert limites["limitKind"] == "none"
    assert limites["handleBefore"] == pytest.approx(0.0)
    assert limites["handleAfter"] == pytest.approx(0.0)
    assert limites["limitInTime"] == pytest.approx(limites["timelineStart"])
    assert limites["limitOutTime"] == pytest.approx(limites["timelineEnd"])


def test_limites_de_clipe_inexistente_recusa(ctl):
    """Nao existe limite para um clipe que nao esta no projeto."""
    suite, controller, pid = ctl
    with pytest.raises(EditorSuiteError):
        suite.trim_limits(pid, "c" * 32)
