"""Itens 12/13: sequencias aninhadas (nucleo, sem FFmpeg).

Cobre a lista de sequencias, criar/abrir, aninhar (subsequencia), achatar e a
expansao inline que o render usa. Assets sao injetados direto no JSON.

A resposta publica traz `sequences` como RESUMO (id/nome/ativa/contagem); os
clipes de uma filha sao vistos abrindo-a (`open_sequence`) ou pela carga
interna (`_load_project`), que e o que o render consome.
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
    ClipPatch,
    ClipEdgeTrim,
    ClipSplit,
    ProjectCreate,
    SequenceCreate,
    SequenceDuplicate,
    SequenceFlatten,
    SequenceNest,
    SequenceOpen,
    SequenceSettings,
)


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _pid(suite):
    return suite.create_project(ProjectCreate(name="SEQ"))["projectId"]


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def test_indirect_cycle_is_rejected_before_project_or_history_changes(suite):
    pid = _pid(suite)
    _inject_asset(suite, pid, "source000", "video", 10)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=_rev(suite, pid), track="video",
        assetId="source000", sourceStart=0, sourceEnd=2))
    root = p["activeSequenceId"]
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p["revision"], name="Child"))
    child = next(s["sequenceId"] for s in p["sequences"] if s["sequenceId"] != root)
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=child))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video",
        assetId="source000", sourceStart=0, sourceEnd=2))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=root))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", sequenceId=child,
        sourceStart=0, sourceEnd=2, timelineStart=2))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=child))
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = list(suite._history_dir(pid).glob("*.json"))
    with pytest.raises(EditorSuiteError) as exc:
        suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", sequenceId=root,
            sourceStart=0, sourceEnd=4, timelineStart=2))
    assert exc.value.code == "SEQUENCE_CYCLE"
    assert path.read_bytes() == before
    assert list(suite._history_dir(pid).glob("*.json")) == history


def _inject_asset(suite, pid, asset_id, kind, duration):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": kind, "duration": duration, "name": f"{asset_id}.x"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")


def _add_video(suite, pid, asset_id, start, source_start, source_end):
    return suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="video",
            assetId=asset_id,
            sourceStart=source_start,
            sourceEnd=source_end,
            timelineStart=start,
        ),
    )


def _clips(suite, pid):
    return suite.get_project(pid)["clips"]


def _dois_clipes_aninhados(suite):
    """Projeto com dois clipes (0-2s e 2-4s) virados UMA subsequencia."""
    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10.0)
    _add_video(suite, pid, "vidfake01", 0.0, 0.0, 2.0)
    _add_video(suite, pid, "vidfake01", 2.0, 2.0, 4.0)
    ids = [c["clipId"] for c in _clips(suite, pid)]
    projeto = suite.nest_clips(
        pid, SequenceNest(expectedRevision=_rev(suite, pid), clipIds=ids, name="Bloco")
    )
    return pid, projeto


def test_projeto_nasce_com_sequencia_principal(suite):
    pid = _pid(suite)
    info = suite.list_sequences(pid)
    assert len(info["items"]) == 1
    assert info["items"][0]["active"] is True
    assert info["items"][0]["name"] == "Sequencia principal"


def test_criar_e_abrir_sequencia(suite):
    pid = _pid(suite)
    criado = suite.create_sequence(
        pid, SequenceCreate(expectedRevision=_rev(suite, pid), name="Intro")
    )
    assert len(criado["sequences"]) == 2
    filha = next(s for s in criado["sequences"] if s["name"] == "Intro")
    aberto = suite.open_sequence(
        pid,
        SequenceOpen(
            expectedRevision=criado["revision"], sequenceId=filha["sequenceId"]
        ),
    )
    assert aberto["activeSequenceId"] == filha["sequenceId"]
    assert aberto["clips"] == []


def test_nest_cria_filha_e_clipe_aninhado(suite):
    pid, projeto = _dois_clipes_aninhados(suite)
    # A ativa (topo) agora tem UM clipe aninhado no lugar dos dois.
    assert len(projeto["clips"]) == 1
    aninhado = projeto["clips"][0]
    assert aninhado["track"] == "video"
    assert aninhado["sequenceId"]
    assert aninhado["timelineStart"] == 0.0
    assert aninhado["duration"] == 4.0
    # A filha aparece no resumo e, aberta, tem os dois clipes relativos.
    resumo = suite.list_sequences(pid)["items"]
    filha_info = next(s for s in resumo if s["name"] == "Bloco")
    assert filha_info["clipCount"] == 2
    aberta = suite.open_sequence(
        pid,
        SequenceOpen(
            expectedRevision=_rev(suite, pid), sequenceId=filha_info["sequenceId"]
        ),
    )
    assert [c["timelineStart"] for c in aberta["clips"]] == [0.0, 2.0]


def test_flatten_devolve_os_clipes(suite):
    pid, projeto = _dois_clipes_aninhados(suite)
    aninhado = projeto["clips"][0]
    achatado = suite.flatten_sequence(
        pid,
        SequenceFlatten(expectedRevision=_rev(suite, pid), clipId=aninhado["clipId"]),
    )
    assert len(achatado["clips"]) == 2
    assert sorted(c["timelineStart"] for c in achatado["clips"]) == [0.0, 2.0]
    # A filha nao e mais referenciada: sai da lista.
    assert len(achatado["sequences"]) == 1


def test_inherited_composition_gain_history_and_sequence_switch(suite):
    from editor_core.edit_commands import EditCommandManager, FlattenSequenceCommand, SetCompositionGroupFieldsCommand
    from copilot.task_groups import get_history
    pid, p = _dois_clipes_aninhados(suite)
    root = p["activeSequenceId"]
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, FlattenSequenceCommand(clip_id=p["clips"][0]["clipId"]))
    gid = suite._load_project(pid)["compositionGroups"][0]["groupId"]
    manager.execute(pid, SetCompositionGroupFieldsCommand(group_id=gid, fields={"volume": .6}))
    assert suite._load_project(pid)["compositionGroups"][0]["parent"]["volume"] == .6
    manager.undo(pid)
    assert suite._load_project(pid)["compositionGroups"][0]["parent"]["volume"] == 1
    manager.redo(pid)
    assert suite._load_project(pid)["compositionGroups"][0]["parent"]["volume"] == .6
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=_rev(suite, pid), name="Empty"))
    sid = next(s["sequenceId"] for s in p["sequences"] if s["sequenceId"] != root)
    suite.open_sequence(pid, SequenceOpen(expectedRevision=_rev(suite, pid), sequenceId=sid))
    assert suite._load_project(pid)["compositionGroups"] == []
    suite.open_sequence(pid, SequenceOpen(expectedRevision=_rev(suite, pid), sequenceId=root))
    assert suite._load_project(pid)["compositionGroups"][0]["parent"]["volume"] == .6


def test_nesting_members_keeps_the_shared_post_composition_boundary(suite):
    pid, p = _dois_clipes_aninhados(suite)
    p = suite.patch_clip(pid, p["clips"][0]["clipId"], ClipPatch(expectedRevision=p["revision"],
                                                              effects=[{"type": "brightness", "value": .3}]))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=p["clips"][0]["clipId"]))
    gid = p["compositionGroups"][0]["groupId"]
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[p["clips"][0]["clipId"]]))
    parent = next(c for c in p["clips"] if c.get("sequenceId"))
    assert parent["compositionGroupIds"] == [gid]
    child = next(s for s in suite._load_project(pid)["sequences"] if s["sequenceId"] == parent["sequenceId"])
    assert not any(c.get("compositionGroupIds") for c in child["clips"])


def test_expand_nested_inline(suite):
    pid, _projeto = _dois_clipes_aninhados(suite)
    # A expansao e a carga INTERNA (a mesma que o render usa).
    projeto = suite._load_project(pid)
    expandido = suite.expand_nested_sequences(projeto)
    videos = [c for c in expandido["clips"] if c["track"] == "video"]
    assert len(videos) == 2
    assert sorted(c["timelineStart"] for c in videos) == [0.0, 2.0]
    assert all(not c.get("sequenceId") for c in expandido["clips"])


def test_nest_nao_aceita_clipe_ja_aninhado(suite):
    pid, projeto = _dois_clipes_aninhados(suite)
    aninhado = projeto["clips"][0]
    with pytest.raises(EditorSuiteError) as caught:
        suite.nest_clips(
            pid,
            SequenceNest(
                expectedRevision=_rev(suite, pid), clipIds=[aninhado["clipId"]]
            ),
        )
    assert caught.value.code == "SEQUENCE_NESTED_SELECTION"


def test_delete_recusa_a_sequencia_ativa(suite):
    pid = _pid(suite)
    ativa = suite.list_sequences(pid)["activeSequenceId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.delete_sequence(pid, ativa, _rev(suite, pid))
    assert caught.value.code == "SEQUENCE_ACTIVE"


def test_duplicate_copia_clipes_e_renova_ids(suite):
    pid, _projeto = _dois_clipes_aninhados(suite)
    origem = suite.list_sequences(pid)["activeSequenceId"]
    suite.duplicate_sequence(
        pid, SequenceDuplicate(expectedRevision=_rev(suite, pid), sequenceId=origem)
    )
    carregado = suite._load_project(pid)
    seq_orig = next(
        s for s in carregado["sequences"] if s["sequenceId"] == origem
    )
    copias = [s for s in carregado["sequences"] if s["name"].endswith("(copia)")]
    assert len(copias) == 1
    assert copias[0]["sequenceId"] != origem
    assert len(copias[0]["clips"]) == len(seq_orig["clips"])
    ids_orig = {c["clipId"] for c in seq_orig["clips"]}
    ids_copia = {c["clipId"] for c in copias[0]["clips"]}
    assert ids_orig.isdisjoint(ids_copia)


def test_update_sequence_settings_reflete_no_topo(suite):
    pid = _pid(suite)
    ativa = suite.list_sequences(pid)["activeSequenceId"]
    suite.update_sequence_settings(
        pid,
        SequenceSettings(
            expectedRevision=_rev(suite, pid),
            sequenceId=ativa,
            width=1280,
            height=720,
            fps=30.0,
            colorSpace="rec709",
        ),
    )
    settings = suite.get_project(pid)["settings"]
    assert settings["width"] == 1280 and settings["height"] == 720
    assert settings["fps"] == 30.0
    assert settings["colorSpace"] == "rec709"


def test_update_sequence_settings_exige_mudanca(suite):
    pid = _pid(suite)
    ativa = suite.list_sequences(pid)["activeSequenceId"]
    with pytest.raises(EditorSuiteError) as caught:
        suite.update_sequence_settings(
            pid,
            SequenceSettings(expectedRevision=_rev(suite, pid), sequenceId=ativa),
        )
    assert caught.value.code == "NO_CHANGES"


def test_sequence_index_lista_todos_os_clipes(suite):
    pid, _projeto = _dois_clipes_aninhados(suite)
    indice = suite.sequence_index(pid)
    assert indice["sequences"] >= 2
    assert indice["count"] == sum(
        len(s.get("clips") or []) for s in suite._load_project(pid)["sequences"]
    )
    linhas_ativas = [r for r in indice["rows"] if r["sequenceId"]]
    assert linhas_ativas and all("track" in r and "start" in r for r in linhas_ativas)


def test_controller_de_sequencias_cria_abre_duplica(suite):
    from desktop.controllers.project_controller import ProjectController

    ctl = ProjectController(suite)
    pid = suite.create_project(ProjectCreate(name="SeqUI"))["projectId"]
    assert ctl.openProject(pid) is True
    assert ctl.property("activeSequenceId") != ""

    assert ctl.createSequence("Nova") is True
    nova = next(s for s in ctl.property("sequences") if s["name"] == "Nova")
    assert ctl.openSequence(nova["sequenceId"]) is True
    assert ctl.property("activeSequenceId") == nova["sequenceId"]

    assert ctl.duplicateSequence(nova["sequenceId"], "Copia") is True
    assert any(s["name"] == "Copia" for s in ctl.property("sequences"))

    assert ctl.updateSequenceSettings(1280, 720, 30.0, "") is True
    ativa = next(
        s for s in ctl.property("sequences")
        if s["sequenceId"] == ctl.property("activeSequenceId")
    )
    assert ativa["settings"]["width"] == 1280


def test_sequences_panel_qml_tem_abas_e_indice():
    texto = (
        REPO_ROOT / "desktop" / "qml" / "SequencesPanel.qml"
    ).read_text(encoding="utf-8")
    assert "required property var controller" in texto
    assert "createSequence" in texto and "openSequence" in texto
    assert "duplicateSequence" in texto and "updateSequenceSettings" in texto
    assert "sequenceIndex" in texto
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in texto


def test_nested_crop_split_flatten_source_and_reopen(suite):
    pid, project = _dois_clipes_aninhados(suite)
    cid = project["clips"][0]["clipId"]
    project = suite.patch_clip(pid, cid, ClipPatch(expectedRevision=project["revision"],
                                                  sourceStart=1, sourceEnd=3))
    assert (project["clips"][0]["sourceStart"], project["clips"][0]["sourceEnd"]) == (1, 3)
    reopened = suite._load_project(pid)
    expanded = suite.expand_nested_sequences(reopened)
    assert [(c["timelineStart"], c["sourceStart"], c["sourceEnd"])
            for c in expanded["clips"]] == [(0, 1, 2), (1, 2, 3)]
    assert expanded == suite.expand_nested_sequences(reopened)  # IDs de cache estaveis
    project = suite.split_clip(pid, cid, ClipSplit(expectedRevision=project["revision"], atSeconds=1))
    assert sorted((c["sourceStart"], c["sourceEnd"]) for c in project["clips"]) == [(1, 2), (2, 3)]
    assert len(project["sequences"]) == 2
    project = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=project["revision"], clipId=cid))
    assert len(project["sequences"]) == 2  # segunda metade ainda referencia filha
    remaining = next(c for c in project["clips"] if c.get("sequenceId"))
    project = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=project["revision"],
                                                          clipId=remaining["clipId"]))
    assert len(project["sequences"]) == 1
    assert sorted((c["timelineStart"], c["sourceStart"], c["sourceEnd"])
                  for c in project["clips"]) == [(0, 1, 2), (1, 2, 3)]


@pytest.mark.parametrize("speed,ramp,expected", [
    (2, [], 2), (.5, [], 8),
    (1, [{"t": 0, "speed": 1}, {"t": 1, "speed": 2}], 2.5),
])
def test_nesting_uses_child_output_time(suite, speed, ramp, expected):
    from editor_core.render_graph import clip_output_duration

    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10)
    project = suite.add_clip(pid, ClipCreate(expectedRevision=_rev(suite, pid), track="video",
        assetId="vidfake01", sourceStart=1, sourceEnd=5, speed=speed, speedRamp=ramp))
    cid = project["clips"][0]["clipId"]
    nested = suite.nest_clips(pid, SequenceNest(expectedRevision=project["revision"], clipIds=[cid]))
    assert clip_output_duration(nested["clips"][0]) == expected
    info = suite.list_sequences(pid)["items"]
    assert all(s["duration"] == expected for s in info)
    expanded = suite.expand_nested_sequences(suite._load_project(pid))
    assert clip_output_duration(expanded["clips"][0]) == expected
    assert expanded["clips"][0]["sourceStart"] == 1
    assert expanded["clips"][0]["sourceEnd"] == 5


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("ramp", [[], [{"t": 0, "speed": 1}, {"t": .5, "speed": 2}]])
def test_nested_retiming_trim_split_preserves_media_mapping(suite, reverse, ramp):
    from editor_core.render_graph import clip_output_duration

    pid, project = _dois_clipes_aninhados(suite)
    cid = project["clips"][0]["clipId"]
    project = suite.patch_clip(pid, cid, ClipPatch(expectedRevision=project["revision"],
        sourceStart=.5, sourceEnd=3.5, speed=2, speedRamp=ramp, reverse=reverse))
    original = project["clips"][0]
    total = clip_output_duration(original)
    # Referencia independente: consumo conhecido das duas velocidades.
    def expected_source(t):
        consumption = 2*t if not ramp else min(t, .5)+2*max(0, t-.5)
        return 3.5-consumption if reverse else .5+consumption

    def assert_mapping(project):
        expanded = suite.expand_nested_sequences(project)
        for i in range(1, 80):
            t = total*i/80
            c = next(c for c in expanded["clips"]
                     if c["timelineStart"] <= t < c["timelineStart"]+clip_output_duration(c))
            local = t-c["timelineStart"]
            source = c["sourceEnd"]-local*c["speed"] if c["reverse"] else c["sourceStart"]+local*c["speed"]
            assert source == pytest.approx(expected_source(t), abs=2e-6)
        return expanded

    before = assert_mapping(suite._load_project(pid))
    project = suite.split_clip(pid, cid, ClipSplit(expectedRevision=project["revision"], atSeconds=.7))
    assert sum(clip_output_duration(c) for c in project["clips"]) == pytest.approx(total)
    after = assert_mapping(suite._load_project(pid))
    assert min(c["timelineStart"] for c in before["clips"]) == min(c["timelineStart"] for c in after["clips"])


def test_split_reverse_ramp_and_volume_curve(suite):
    from editor_core.keyframes import value_at
    from editor_core.render_graph import clip_output_duration

    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10)
    points = [{"t": 0, "v": .2, "type": "ease-out"}, {"t": 3, "v": .9}]
    project = suite.add_clip(pid, ClipCreate(expectedRevision=_rev(suite, pid), track="video",
        assetId="vidfake01", sourceStart=1, sourceEnd=5, reverse=True,
        speedRamp=[{"t": 0, "speed": 1}, {"t": 1, "speed": 2}]))
    cid = project["clips"][0]["clipId"]
    project = suite.patch_clip(pid, cid, ClipPatch(expectedRevision=project["revision"], keyframes={"volume": points}))
    project = suite.split_clip(pid, cid, ClipSplit(expectedRevision=project["revision"], atSeconds=.5))
    head, tail = sorted(project["clips"], key=lambda c: c["timelineStart"])
    assert (head["sourceStart"], head["sourceEnd"]) == (4.5, 5)
    assert (tail["sourceStart"], tail["sourceEnd"]) == (1, 4.5)
    assert clip_output_duration(head) == .5
    assert clip_output_duration(tail) == 2
    for i in range(41):
        t = i/20
        assert value_at(tail["keyframes"]["volume"], t) == pytest.approx(value_at(points, .5+t), abs=1e-6)


def test_nested_rejects_out_of_range_without_mutation(suite):
    pid, project = _dois_clipes_aninhados(suite)
    before = suite._load_project(pid)
    with pytest.raises(EditorSuiteError, match="duracao") as error:
        suite.patch_clip(pid, project["clips"][0]["clipId"],
                         ClipPatch(expectedRevision=project["revision"], sourceEnd=5))
    assert error.value.code == "TRIM_OUT_OF_RANGE"
    assert suite._load_project(pid) == before


def test_nested_transition_uses_composed_source_and_moves_followers_with_history(suite):
    from editor_core.edit_commands import EditCommandManager, NestClipsCommand
    from copilot.task_groups import get_history
    from editor_core.group_composition import COMPOSED_SOURCE_CLOCK
    from editor_core.render_graph import clip_output_duration

    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10)
    for start in (0, 2, 4):
        _add_video(suite, pid, "vidfake01", start, 0, 2)
    p = suite.get_project(pid)
    ids = [c["clipId"] for c in p["clips"]]
    p = suite.patch_clip(pid, ids[1], ClipPatch(expectedRevision=p["revision"],
        transitionIn={"type": "fade", "duration": .5}))
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, NestClipsCommand(clip_ids=ids[:2]))
    p = suite.get_project(pid)
    group = next(c for c in p["clips"] if c.get("sequenceId"))
    follower = next(c for c in p["clips"] if c["clipId"] == ids[2])
    assert group["sequenceSourceClock"] == COMPOSED_SOURCE_CLOCK
    assert (group["sourceStart"], group["sourceEnd"], clip_output_duration(group)) == (0, 3.5, 3.5)
    assert follower["timelineStart"] == 3.5
    assert suite._load_project(pid)["clips"] == p["clips"]
    manager.undo(pid)
    assert [c["timelineStart"] for c in suite.get_project(pid)["clips"]] == [0, 2, 4]
    manager.redo(pid)
    p = suite.get_project(pid)
    assert next(c for c in p["clips"] if c.get("sequenceId"))["sourceEnd"] == 3.5
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as err:
        suite.patch_clip(pid, group["clipId"], ClipPatch(expectedRevision=p["revision"], sourceEnd=4))
    assert err.value.code == "TRIM_OUT_OF_RANGE"
    assert suite._project_path(pid).read_bytes() == before


def test_legacy_transition_window_upgrades_without_writing_on_read_and_restores(suite):
    from editor_suite import ProjectRestore
    pid, p = _dois_clipes_aninhados(suite)
    path = suite._project_path(pid)
    raw = json.loads(path.read_text(encoding="utf-8"))
    group = raw["clips"][0]
    group.pop("sequenceSourceClock")
    child = next(s for s in raw["sequences"] if s["sequenceId"] == group["sequenceId"])
    child["clips"][1]["transitionIn"] = {"type": "fade", "duration": .5}
    path.write_text(json.dumps(raw), encoding="utf-8")
    before = path.read_bytes()
    p = suite.get_project(pid)
    assert p["clips"][0]["sourceEnd"] == p["clips"][0]["duration"] == 3.5
    assert path.read_bytes() == before
    p = suite.restore_project(pid, ProjectRestore(expectedRevision=p["revision"], project=raw))
    assert p["clips"][0]["sourceEnd"] == 3.5
    saved = path.read_bytes()
    assert suite.get_project(pid)["clips"] == p["clips"]
    assert path.read_bytes() == saved


def test_editing_child_updates_composed_handles_and_following_position(suite):
    pid, p = _dois_clipes_aninhados(suite)
    root, sid = p["activeSequenceId"], p["clips"][0]["sequenceId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video",
        assetId="vidfake01", sourceStart=0, sourceEnd=2, timelineStart=4))
    follower = next(c["clipId"] for c in p["clips"] if not c.get("sequenceId"))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=sid))
    p = suite.patch_clip(pid, p["clips"][1]["clipId"], ClipPatch(expectedRevision=p["revision"],
        transitionIn={"type": "fade", "duration": .5}))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=root))
    assert next(c["sourceEnd"] for c in p["clips"] if c.get("sequenceId")) == 3.5
    assert next(c["timelineStart"] for c in p["clips"] if c["clipId"] == follower) == 3.5


def test_flatten_transition_keeps_original_sources_in_composed_positions_and_history(suite):
    from editor_core.edit_commands import EditCommandManager, FlattenSequenceCommand
    from copilot.task_groups import get_history
    pid, p = _dois_clipes_aninhados(suite)
    root, sid, cid = p["activeSequenceId"], p["clips"][0]["sequenceId"], p["clips"][0]["clipId"]
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=sid))
    p = suite.patch_clip(pid, p["clips"][1]["clipId"], ClipPatch(expectedRevision=p["revision"],
        transitionIn={"type": "fade", "duration": .5}))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=root))
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, FlattenSequenceCommand(clip_id=cid))
    p = suite.get_project(pid)
    assert [c["timelineStart"] for c in p["clips"]] == [0, 1.5]
    assert [c["sourceStart"] for c in p["clips"]] == [0, 2]
    assert [c["sourceEnd"] for c in p["clips"]] == [2, 4]
    assert p["clips"][1]["transitionClock"] == "composed"
    assert not any(c.get("sequenceId") for c in p["clips"])
    assert suite._load_project(pid)["clips"] == p["clips"]
    manager.undo(pid)
    assert suite.get_project(pid)["clips"][0]["sourceEnd"] == 3.5
    manager.redo(pid)
    assert suite.get_project(pid)["clips"][1]["transitionClock"] == "composed"


def test_inherited_composition_origin_survives_member_edits_and_collective_move_history(suite):
    from editor_core.edit_commands import EditCommandManager, DeleteClipCommand, SetCompositionGroupFieldsCommand
    from editor_core.group_composition import prepare_flatten_groups
    from copilot.task_groups import get_history
    pid, p = _dois_clipes_aninhados(suite)
    root, sid, cid = p["activeSequenceId"], p["clips"][0]["sequenceId"], p["clips"][0]["clipId"]
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=sid))
    p = suite.patch_clip(pid, p["clips"][1]["clipId"], ClipPatch(expectedRevision=p["revision"],
        transitionIn={"type": "fade", "duration": .5}))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=root))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=cid))
    gid = p["compositionGroups"][0]["groupId"]
    first = min(p["clips"], key=lambda c: c["timelineStart"])["clipId"]
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, DeleteClipCommand(clip_id=first))
    loaded = suite._load_project(pid)
    prepared = prepare_flatten_groups(loaded)
    assert loaded["compositionGroups"][0]["timelineOrigin"] == prepared["clips"][0]["timelineStart"] == 0
    child = next(s for s in prepared["sequences"] if s["sequenceId"] == "flatten_"+gid)
    assert child["clips"][0]["timelineStart"] == 1.5
    manager.undo(pid)
    p = suite.get_project(pid)
    p = suite.trim_clip_edge(pid, first, ClipEdgeTrim(
        expectedRevision=p["revision"], edge="start", atSeconds=.3))
    assert prepare_flatten_groups(suite._load_project(pid))["clips"][0]["timelineStart"] == 0
    p = suite.patch_clip(pid, first, ClipPatch(expectedRevision=p["revision"], timelineStart=.5))
    assert prepare_flatten_groups(suite._load_project(pid))["clips"][0]["timelineStart"] == 0
    positions = {c["clipId"]: c["timelineStart"] for c in p["clips"]}
    manager.execute(pid, SetCompositionGroupFieldsCommand(group_id=gid, fields={"timelineStart": 2}))
    moved = suite.get_project(pid)
    assert moved["compositionGroups"][0]["timelineOrigin"] == 2
    assert {c["clipId"]: c["timelineStart"]-2 for c in moved["clips"]} == positions
    manager.undo(pid)
    assert suite.get_project(pid)["compositionGroups"][0]["timelineOrigin"] == 0
    manager.redo(pid)
    moved = suite.get_project(pid)
    suite.patch_clip(pid, first, ClipPatch(expectedRevision=moved["revision"], locked=True))
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError):
        suite.patch_composition_group(pid, gid, ClipPatch(expectedRevision=suite.get_project(pid)["revision"], timelineStart=3))
    assert suite._project_path(pid).read_bytes() == before


def test_legacy_composition_origin_migrates_in_memory_without_changing_saved_result(suite):
    from editor_core.group_composition import prepare_flatten_groups
    pid, p = _dois_clipes_aninhados(suite)
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=p["clips"][0]["clipId"]))
    raw = suite._load_project(pid)
    raw["compositionGroups"][0].pop("timelineOrigin")
    raw["clips"].pop(0)  # Um projeto legado ja salvo depois de excluir o primeiro.
    old_origin = prepare_flatten_groups(raw)["clips"][0]["timelineStart"]
    path = suite._project_path(pid)
    path.write_text(json.dumps(raw), encoding="utf-8")
    before = path.read_bytes()
    loaded = suite._load_project(pid)
    assert path.read_bytes() == before
    assert loaded["compositionGroups"][0]["timelineOrigin"] == old_origin
    assert prepare_flatten_groups(loaded)["clips"][0]["timelineStart"] == old_origin
    suite.patch_clip(pid, loaded["clips"][0]["clipId"], ClipPatch(expectedRevision=loaded["revision"], volume=.7))
    assert suite._load_project(pid)["compositionGroups"][0]["timelineOrigin"] == old_origin
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["compositionGroups"][0]["timelineOrigin"] == old_origin


def test_flatten_hard_cut_duration_does_not_restore_occluded_tail_in_transport(suite):
    from desktop.controllers.timeline_controller import TimelineController
    from editor_core.group_composition import sequence_source_clock

    pid, p = _dois_clipes_aninhados(suite)
    root, sid, cid = p["activeSequenceId"], p["clips"][0]["sequenceId"], p["clips"][0]["clipId"]
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=sid))
    p = suite.patch_clip(pid, p["clips"][1]["clipId"], ClipPatch(expectedRevision=p["revision"],
        transitionIn={"type": "fade", "duration": .5}))
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p["revision"], sequenceId=root))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p["revision"], clipId=cid))
    incoming = max(p["clips"], key=lambda c: c["timelineStart"])
    p = suite.patch_clip(pid, incoming["clipId"], ClipPatch(expectedRevision=p["revision"],
        clearTransition=True, sourceEnd=incoming["sourceStart"]+.1))
    assert p["duration"] == sequence_source_clock(suite._load_project(pid)).duration == 1.6
    controller = TimelineController(suite)
    controller.setProjectId(pid)
    assert controller.duration == 1.6


@pytest.mark.parametrize("parent_reverse,child_reverse", [(False, False), (False, True), (True, False), (True, True)])
def test_nested_composes_child_ramp_and_reverse(suite, parent_reverse, child_reverse):
    from editor_core.render_graph import clip_output_duration

    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=_rev(suite, pid), track="video",
        assetId="vidfake01", sourceStart=1, sourceEnd=5, reverse=child_reverse,
        speedRamp=[{"t": 0, "speed": 1}, {"t": 1, "speed": 2}]))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[p["clips"][0]["clipId"]]))
    p = suite.patch_clip(pid, p["clips"][0]["clipId"], ClipPatch(expectedRevision=p["revision"],
        sourceStart=.25, sourceEnd=2.25, speed=2, reverse=parent_reverse))
    sub = suite.expand_nested_sequences(suite._load_project(pid))["clips"][0]
    assert clip_output_duration(sub) == pytest.approx(1)
    for i in range(1, 100):
        t = i/100
        child_t = 2.25-2*t if parent_reverse else .25+2*t
        consumed = min(child_t, 1)+2*max(0, child_t-1)
        reference = 5-consumed if child_reverse else 1+consumed
        points = sub["speedRamp"]
        boundary = points[1]["t"]
        mapped = min(t, boundary)*points[0]["speed"]+max(0, t-boundary)*points[1]["speed"]
        actual = sub["sourceEnd"]-mapped if sub["reverse"] else sub["sourceStart"]+mapped
        assert actual == pytest.approx(reference, abs=2e-6)


def test_controller_projects_ramp_and_freeze_duration(suite):
    from desktop.controllers.timeline_controller import TimelineController

    pid = _pid(suite)
    _inject_asset(suite, pid, "vidfake01", "video", 10)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=_rev(suite, pid), track="video",
        assetId="vidfake01", sourceStart=1, sourceEnd=5, reverse=True,
        speedRamp=[{"t": 0, "speed": 1}, {"t": 1, "speed": 2}]))
    ctl = TimelineController(suite)
    ctl.setProjectId(pid)
    cid = p["clips"][0]["clipId"]
    info = ctl.clipInfo(cid)
    assert info["outputDuration"] == 2.5
    assert info["reverse"]
    assert len(info["speedRamp"]) == 2
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p["revision"], freeze=True, speed=2))
    ctl.refresh()
    assert ctl.clipInfo(cid)["freeze"]
    assert ctl.clipInfo(cid)["outputDuration"] == 4
