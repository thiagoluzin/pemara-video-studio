"""Itens 83/84: copiar, colar e remover atributos de clipes.

Copiar tudo sempre (como um "duplicar clipe") nao serve: o uso real e colar
so o audio ou so a cor. Por isso os atributos sao separados em GRUPOS e o
grupo que nao existe na origem nao e oferecido -- colar nunca inventa atributo
invalido num alvo de outro tipo (texto em video, transform em audio).

Sem FFmpeg: os assets sao injetados direto no JSON do projeto.
"""

from __future__ import annotations

import json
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

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    ClipPasteAttributes,
    ClipPatch,
    ClipRemoveAttributes,
    ProjectCreate,
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    project = s.create_project(ProjectCreate(name="ATTRS"))
    yield s, project["projectId"]
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _inject_asset(suite, pid, asset_id, kind, duration):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": kind, "duration": duration, "name": f"{asset_id}.x"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")


def _add(suite, pid, **kw):
    out = suite.add_clip(pid, ClipCreate(expectedRevision=_rev(suite, pid), **kw))
    return out["clips"][-1]


def _clip(suite, pid, clip_id):
    for clip in suite.get_project(pid).get("clips", []):
        if clip.get("clipId") == clip_id:
            return clip
    return None


def _texto(suite, pid, texto="Ola", start=0.0):
    return _add(suite, pid, track="text", text=texto, timelineStart=start, duration=3.0)


def _audio(suite, pid, asset_id="audfake01", start=0.0):
    _inject_asset(suite, pid, asset_id, "audio", 10.0)
    return _add(suite, pid, track="voice", assetId=asset_id, timelineStart=start)


def _overlay(suite, pid, asset_id="imgfake01", start=0.0):
    _inject_asset(suite, pid, asset_id, "image", 10.0)
    return _add(suite, pid, track="overlay", assetId=asset_id, timelineStart=start)


# -- copiar -------------------------------------------------------------


def test_copy_devolve_grupos_comuns(suite):
    s, pid = suite
    clip = _texto(s, pid)
    attrs = s.copy_clip_attributes(pid, clip["clipId"])
    grupos = attrs["groups"]
    assert {"effects", "audio", "speed"} <= set(grupos)
    assert grupos["audio"]["volume"] == 1.0


def test_copy_de_texto_inclui_texto(suite):
    s, pid = suite
    clip = _texto(s, pid, texto="Legenda")
    grupos = s.copy_clip_attributes(pid, clip["clipId"])["groups"]
    assert grupos["text"]["text"] == "Legenda"


def test_copy_de_audio_nao_oferece_texto_nem_transform(suite):
    s, pid = suite
    clip = _audio(s, pid)
    grupos = s.copy_clip_attributes(pid, clip["clipId"])["groups"]
    # Grupo que nao existe na origem nao e oferecido: colar nao inventa.
    assert "text" not in grupos
    assert "transform" not in grupos


def test_copy_de_overlay_oferece_transform_com_keyframes(suite):
    s, pid = suite
    clip = _overlay(s, pid)
    s.patch_clip(
        pid,
        clip["clipId"],
        ClipPatch(
            expectedRevision=_rev(s, pid),
            overlayOpacity=0.4,
            keyframes={"opacity": [{"t": 0.0, "v": 0.0}, {"t": 1.0, "v": 1.0}]},
        ),
    )
    grupos = s.copy_clip_attributes(pid, clip["clipId"])["groups"]
    assert grupos["transform"]["overlayOpacity"] == pytest.approx(0.4)
    assert len(grupos["transform"]["keyframes"]["opacity"]) == 2


def test_copy_de_clipe_inexistente_recusa(suite):
    s, pid = suite
    with pytest.raises(EditorSuiteError):
        s.copy_clip_attributes(pid, "nao-existe")


# -- colar --------------------------------------------------------------


def test_paste_audio_em_varios_alvos(suite):
    s, pid = suite
    origem = _audio(s, pid, "audfake01", 0.0)
    s.patch_clip(
        pid, origem["clipId"], ClipPatch(expectedRevision=_rev(s, pid), volume=0.25)
    )
    alvo_a = _audio(s, pid, "audfake02", 5.0)
    alvo_b = _audio(s, pid, "audfake03", 9.0)
    s.paste_clip_attributes(
        pid,
        ClipPasteAttributes(
            expectedRevision=_rev(s, pid),
            sourceClipId=origem["clipId"],
            targetClipIds=[alvo_a["clipId"], alvo_b["clipId"]],
            groups=["audio"],
        ),
    )
    assert _clip(s, pid, alvo_a["clipId"])["volume"] == pytest.approx(0.25)
    assert _clip(s, pid, alvo_b["clipId"])["volume"] == pytest.approx(0.25)


def test_paste_nao_cola_texto_em_alvo_de_audio(suite):
    """O grupo so entra quando EXISTE no alvo: texto nao vira audio."""
    s, pid = suite
    origem = _texto(s, pid, texto="Legenda")
    s.patch_clip(
        pid, origem["clipId"], ClipPatch(expectedRevision=_rev(s, pid), volume=0.5)
    )
    alvo = _audio(s, pid)
    s.paste_clip_attributes(
        pid,
        ClipPasteAttributes(
            expectedRevision=_rev(s, pid),
            sourceClipId=origem["clipId"],
            targetClipIds=[alvo["clipId"]],
        ),
    )
    alvo_depois = _clip(s, pid, alvo["clipId"])
    # Audio colou; texto NAO (o alvo e audio e continuou com asset).
    assert alvo_depois["volume"] == pytest.approx(0.5)
    assert "text" not in alvo_depois
    assert alvo_depois["assetId"]


def test_paste_transform_entre_overlays(suite):
    s, pid = suite
    origem = _overlay(s, pid, "imgfake01", 0.0)
    s.patch_clip(
        pid,
        origem["clipId"],
        ClipPatch(
            expectedRevision=_rev(s, pid),
            overlayOpacity=0.3,
            overlayScale=0.5,
            keyframes={"opacity": [{"t": 0.0, "v": 0.0}, {"t": 2.0, "v": 1.0}]},
        ),
    )
    alvo = _overlay(s, pid, "imgfake02", 6.0)
    s.paste_clip_attributes(
        pid,
        ClipPasteAttributes(
            expectedRevision=_rev(s, pid),
            sourceClipId=origem["clipId"],
            targetClipIds=[alvo["clipId"]],
            groups=["transform"],
        ),
    )
    depois = _clip(s, pid, alvo["clipId"])
    assert depois["overlayOpacity"] == pytest.approx(0.3)
    assert depois["overlayScale"] == pytest.approx(0.5)
    assert len(depois["keyframes"]["opacity"]) == 2


def test_paste_efeitos_apaga_transicao_do_destino(suite):
    """Colar 'efeitos' de uma origem SEM transicao tem de APAGAR a do destino."""
    s, pid = suite
    origem = _texto(s, pid, "A", 0.0)
    alvo = _texto(s, pid, "B", 4.0)
    s.patch_clip(
        pid,
        alvo["clipId"],
        ClipPatch(
            expectedRevision=_rev(s, pid),
            transitionIn={"type": "fade", "duration": 0.5},
        ),
    )
    assert _clip(s, pid, alvo["clipId"])["transitionIn"]
    s.paste_clip_attributes(
        pid,
        ClipPasteAttributes(
            expectedRevision=_rev(s, pid),
            sourceClipId=origem["clipId"],
            targetClipIds=[alvo["clipId"]],
            groups=["effects"],
        ),
    )
    assert _clip(s, pid, alvo["clipId"])["transitionIn"] is None


def test_paste_sem_alvo_valido_recusa(suite):
    s, pid = suite
    origem = _texto(s, pid)
    with pytest.raises(EditorSuiteError):
        s.paste_clip_attributes(
            pid,
            ClipPasteAttributes(
                expectedRevision=_rev(s, pid),
                sourceClipId=origem["clipId"],
                targetClipIds=["fantasma"],
            ),
        )


# -- remover ------------------------------------------------------------


def test_remove_efeitos_limpa_efeitos_e_transicao(suite):
    s, pid = suite
    clip = _texto(s, pid)
    s.patch_clip(
        pid,
        clip["clipId"],
        ClipPatch(
            expectedRevision=_rev(s, pid),
            effects=[{"type": "brightness", "value": 0.3}],
            transitionIn={"type": "fade", "duration": 0.4},
        ),
    )
    assert _clip(s, pid, clip["clipId"])["effects"]
    s.remove_attributes(
        pid,
        clip["clipId"],
        ClipRemoveAttributes(expectedRevision=_rev(s, pid), groups=["effects"]),
    )
    depois = _clip(s, pid, clip["clipId"])
    assert depois["effects"] == []
    assert depois["transitionIn"] is None


def test_remove_transform_volta_ao_padrao_e_apaga_keyframes(suite):
    s, pid = suite
    clip = _overlay(s, pid)
    s.patch_clip(
        pid,
        clip["clipId"],
        ClipPatch(
            expectedRevision=_rev(s, pid),
            overlayOpacity=0.2,
            keyframes={"opacity": [{"t": 0.0, "v": 0.0}, {"t": 1.0, "v": 1.0}]},
        ),
    )
    s.remove_attributes(
        pid,
        clip["clipId"],
        ClipRemoveAttributes(expectedRevision=_rev(s, pid), groups=["transform"]),
    )
    depois = _clip(s, pid, clip["clipId"])
    assert depois["overlayOpacity"] == 1.0
    assert depois["keyframes"] == {}


def test_remove_audio_e_speed_voltam_ao_padrao(suite):
    s, pid = suite
    clip = _audio(s, pid)
    s.patch_clip(
        pid,
        clip["clipId"],
        ClipPatch(expectedRevision=_rev(s, pid), volume=0.1, muted=True, speed=2.0),
    )
    s.remove_attributes(
        pid,
        clip["clipId"],
        ClipRemoveAttributes(expectedRevision=_rev(s, pid), groups=["audio", "speed"]),
    )
    depois = _clip(s, pid, clip["clipId"])
    assert depois["volume"] == 1.0
    assert depois["muted"] is False
    assert depois["speed"] == 1.0
