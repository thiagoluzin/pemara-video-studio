"""FASE 15: Tool Router — namespaces sobre o core real (suite rapida).

Sem FFmpeg: texto nao exige asset; video usa asset fake no JSON (padrao
da FASE 4). Render/cancel com job inexistente exercita o caminho de erro.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from copilot.tool_router import available_tools, call  # noqa: E402
from editor_core.transitions_registry import resolve_transition  # noqa: E402
from editor_suite import EditorSuiteError  # noqa: E402


@pytest.fixture()
def router(tmp_path):
    # Pasta temporaria do pytest: nao deixa lixo na raiz do repositorio.
    tmp = tmp_path / "router"
    tmp.mkdir()
    suite = create_suite(tmp / "editor_suite")
    yield suite, tmp
    shutdown_suite(suite)


def _new_project(suite):
    from editor_suite import ProjectCreate

    return suite.create_project(ProjectCreate(name="R"))["projectId"]


def test_project_namespace(router):
    suite, _tmp = router
    pid = _new_project(suite)
    assert call(suite, pid, "project.open", {})["project"]["projectId"] == pid
    assert call(suite, pid, "project.rename", {"name": "Novo"})["project"]["name"] == "Novo"
    assert call(suite, pid, "project.autosave", {})["revision"] >= 2
    assert call(suite, pid, "project.close", {})["ok"] is True
    created = call(suite, pid, "project.create", {"name": "Outro"})
    assert created["project"]["name"] == "Outro"


def test_timeline_text_end_to_end(router):
    suite, _tmp = router
    pid = _new_project(suite)
    added = call(
        suite,
        pid,
        "timeline.add_clip",
        {"track": "text", "text": "Oi", "timelineStart": 5.0, "duration": 2.0},
    )
    clips = added["project"]["clips"]
    assert len(clips) == 1
    clip_id = clips[0]["clipId"]
    assert (
        call(suite, pid, "timeline.move_clip", {"clipId": clip_id, "start": 7.0})["project"][
            "clips"
        ][0]["timelineStart"]
        == 7.0
    )
    assert (
        call(suite, pid, "timeline.set_volume", {"clipId": clip_id, "volume": 0.5})["project"][
            "clips"
        ][0]["volume"]
        == 0.5
    )
    assert (
        call(suite, pid, "timeline.set_speed", {"clipId": clip_id, "speed": 2.0})["project"][
            "clips"
        ][0]["speed"]
        == 2.0
    )
    assert (
        call(
            suite,
            pid,
            "timeline.trim_clip",
            {"clipId": clip_id, "sourceStart": 0.0, "sourceEnd": 1.0, "duration": 1.0},
        )["project"]["clips"][0]["duration"]
        == 1.0
    )
    splited = call(suite, pid, "timeline.split_clip", {"clipId": clip_id, "atSeconds": 7.25})
    assert len(splited["project"]["clips"]) == 2
    first = split_clips(splited)[0]
    assert call(suite, pid, "timeline.remove_clip", {"clipId": first})["project"]["clips"]
    assert "timeline.split_clip" in available_tools()


def split_clips(result):
    return [c["clipId"] for c in result["project"]["clips"]]


def test_effect_transition_reorder(router):
    suite, _tmp = router
    pid = _new_project(suite)
    for index in range(2):
        call(
            suite,
            pid,
            "timeline.add_clip",
            {
                "track": "text",
                "text": f"T{index}",
                "timelineStart": float(index * 3),
                "duration": 2.0,
            },
        )
    ids = [c["clipId"] for c in suite.get_project(pid)["clips"]]
    assert call(
        suite,
        pid,
        "timeline.add_effect",
        {"clipId": ids[0], "effectType": "blur", "effectValue": 2.0},
    )["project"]["clips"][0]["effects"]
    assert (
        call(suite, pid, "timeline.remove_effect", {"clipId": ids[0]})["project"]["clips"][0][
            "effects"
        ]
        == []
    )
    guardada = call(
        suite,
        pid,
        "timeline.add_transition",
        {"clipId": ids[0], "transitionType": "fade", "transitionDuration": 0.5},
    )["project"]["clips"][0]["transitionIn"]
    # Item 44: "fade" segue aceito na entrada, mas o que fica gravado e o id
    # canonico -- e o filtro que sai e o mesmo nativo de antes.
    assert guardada["type"] == "cross_dissolve"
    assert resolve_transition(guardada)["nativo"] == "fade"
    assert (
        call(suite, pid, "timeline.remove_transition", {"clipId": ids[0]})["project"]["clips"][0][
            "transitionIn"
        ]
        is None
    )


def _inject_video_asset(suite, project_id, asset_id="vidfake01", duration=10.0):
    path = suite.projects_root / project_id / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": "video", "duration": duration, "name": "fake.mp4"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")
    return asset_id


def test_reorder_video_troca_ordem(router):
    """Trilha video e sequencial: reorder por `order` (texto ordena por start)."""
    suite, _tmp = router
    pid = _new_project(suite)
    _inject_video_asset(suite, pid)
    for _ in range(2):
        call(suite, pid, "timeline.add_clip", {"track": "video", "assetId": "vidfake01"})
    ids = [c["clipId"] for c in suite.get_project(pid)["clips"]]
    reordered = call(
        suite, pid, "timeline.reorder_clip", {"track": "video", "clipIds": [ids[1], ids[0]]}
    )
    assert [c["clipId"] for c in reordered["project"]["clips"]] == [ids[1], ids[0]]


def test_legacy_aliases_ativos(router):
    suite, _tmp = router
    pid = _new_project(suite)
    call(
        suite,
        pid,
        "timeline.add_clip",
        {"track": "text", "text": "L", "timelineStart": 0.0, "duration": 1.0},
    )
    clip_id = suite.get_project(pid)["clips"][0]["clipId"]
    assert call(suite, pid, "delete_clip", {"clipId": clip_id})["project"]["clips"] == []
    with pytest.raises(EditorSuiteError) as exc:
        call(suite, pid, "delete_clip", {"clipId": clip_id})
    assert exc.value.code == "CLIP_NOT_FOUND"


def test_unknown_e_futuros(router):
    suite, _tmp = router
    pid = _new_project(suite)
    with pytest.raises(EditorSuiteError) as exc:
        call(suite, pid, "timeline.voar", {})
    assert exc.value.code == "UNKNOWN_TOOL"
    with pytest.raises(EditorSuiteError) as exc2:
        call(suite, pid, "ai.generate_video", {})
    assert exc2.value.code == "ENGINE_UNAVAILABLE"
    with pytest.raises(EditorSuiteError) as exc3:
        call(suite, pid, "render.cancel", {"jobId": "inexistente"})
    assert exc3.value.code in ("JOB_NOT_FOUND", "NOT_FOUND", "JOB_CANCELED", "INVALID_ID")


def test_media_import_rejeita_nao_midia(router):
    suite, _tmp = router
    pid = _new_project(suite)
    path = REPO_ROOT / "backend" / "editor_core" / "timeline.py"  # .py nao e midia
    with pytest.raises(EditorSuiteError) as exc:
        call(suite, pid, "media.import", {"path": str(path)})
    assert exc.value.code == "UNSUPPORTED_MEDIA"


def test_copiloto_respeita_clipe_travado(router):
    """A trava e gesto manual (Inspector): o roteador nao tem ferramenta de
    cadeado, mas a acao do copiloto num clipe travado falha com CLIP_LOCKED.
    O codigo do core atravessa o roteador intacto (`except: raise`)."""
    from editor_suite import ClipPatch

    suite, _tmp = router
    pid = _new_project(suite)
    added = call(
        suite,
        pid,
        "timeline.add_clip",
        {"track": "text", "text": "Oi", "timelineStart": 5.0, "duration": 2.0},
    )
    clip_id = added["project"]["clips"][0]["clipId"]
    revisao = int(suite.get_project(pid).get("revision") or 0)
    suite.patch_clip(pid, clip_id, ClipPatch(expectedRevision=revisao, locked=True))
    with pytest.raises(EditorSuiteError) as exc:
        call(suite, pid, "timeline.move_clip", {"clipId": clip_id, "start": 9.0})
    assert exc.value.code == "CLIP_LOCKED"


def test_sequence_namespace(router):
    """Itens 12/13: aninhar, listar, abrir e achatar pelo router."""
    suite, _tmp = router
    pid = _new_project(suite)
    for start in (0.0, 1.0):
        call(
            suite,
            pid,
            "timeline.add_clip",
            {"track": "text", "text": "X", "timelineStart": start, "duration": 1.0},
        )
    ids = [c["clipId"] for c in suite.get_project(pid)["clips"]]
    aninhado = call(suite, pid, "sequence.nest", {"clipIds": ids, "name": "Bloco"})
    assert len(aninhado["project"]["sequences"]) == 2
    assert aninhado["project"]["clips"][0].get("sequenceId")

    lista = call(suite, pid, "sequence.list", {})
    assert len(lista["items"]) == 2
    filha = next(s for s in lista["items"] if s["name"] == "Bloco")
    aberta = call(suite, pid, "sequence.open", {"sequenceId": filha["sequenceId"]})
    assert aberta["project"]["activeSequenceId"] == filha["sequenceId"]

    master = next(s for s in lista["items"] if s["active"])
    call(suite, pid, "sequence.open", {"sequenceId": master["sequenceId"]})
    nested_clip = suite.get_project(pid)["clips"][0]
    achatado = call(suite, pid, "sequence.flatten", {"clipId": nested_clip["clipId"]})
    assert len(achatado["project"]["clips"]) == 2


def test_sequence_create(router):
    suite, _tmp = router
    pid = _new_project(suite)
    criada = call(suite, pid, "sequence.create", {"name": "Intro"})
    assert len(criada["project"]["sequences"]) == 2


def test_timeline_time_remap(router):
    """Item 18: reverse/freeze pelo router (time remapping)."""
    suite, _tmp = router
    pid = _new_project(suite)
    added = call(
        suite,
        pid,
        "timeline.add_clip",
        {"track": "text", "text": "X", "timelineStart": 0.0, "duration": 1.0},
    )
    clip_id = added["project"]["clips"][0]["clipId"]
    resultado = call(
        suite,
        pid,
        "timeline.time_remap",
        {"clipId": clip_id, "speed": 1.0, "reverse": True, "freeze": True},
    )
    clip = next(c for c in resultado["project"]["clips"] if c["clipId"] == clip_id)
    assert clip["reverse"] is True and clip["freeze"] is True
    remapeado = call(
        suite,
        pid,
        "timeline.time_remap",
        {
            "clipId": clip_id,
            "speed": 1.0,
            "speedRamp": [{"t": 0.0, "speed": 1.0}, {"t": 0.5, "speed": 0.5}],
        },
    )
    clip = next(c for c in remapeado["project"]["clips"] if c["clipId"] == clip_id)
    assert len(clip["speedRamp"]) == 2


def test_timeline_nudge_e_group(router):
    """Itens 331/332 e 298: nudge por frames e agrupar pelo router."""
    suite, _tmp = router
    pid = _new_project(suite)
    for start in (0.0, 1.0):
        call(suite, pid, "timeline.add_clip",
             {"track": "text", "text": "X", "timelineStart": start, "duration": 0.5})
    ids = [c["clipId"] for c in suite.get_project(pid)["clips"]]
    fps = float(suite.get_project(pid)["settings"]["fps"])
    call(suite, pid, "timeline.nudge", {"clipIds": ids, "frames": int(fps)})
    assert sorted(c["timelineStart"] for c in suite.get_project(pid)["clips"]) == [1.0, 2.0]
    call(suite, pid, "timeline.group", {"clipIds": ids})
    assert all(c.get("groupId") for c in suite.get_project(pid)["clips"])
    call(suite, pid, "timeline.ungroup", {"clipIds": ids})
    assert all("groupId" not in c for c in suite.get_project(pid)["clips"])


def test_grade_namespace(router):
    """Item 392: cor pelo copiloto (catalogo + preset/campos)."""
    suite, _tmp = router
    pid = _new_project(suite)
    opcoes = call(suite, pid, "grade.options", {})
    assert opcoes.get("presets") and opcoes.get("fields")
    resultado = call(
        suite, pid, "grade.set", {"enabled": True, "saturation": 1.4}
    )
    grade = resultado["project"]["grade"]
    assert grade["enabled"] is True
    assert abs(float(grade["saturation"]) - 1.4) < 1e-6
