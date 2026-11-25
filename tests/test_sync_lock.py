"""Sync Lock: identidade de faixa, preservacao de midia e transacao de edicao."""
from __future__ import annotations

import json

import pytest

from tests.test_tracks import _rev, _inject_asset
from app.bootstrap import create_suite, shutdown_suite
from PySide6.QtGui import QGuiApplication
from editor_core.common import ClipRipple, ClipRippleTrim, GapRipple, ClipInsert, ClipOverwrite
from editor_suite import ClipCreate, ClipPatch, TrackCreate, TrackPatch, EditorSuiteError, ProjectCreate
from copilot.task_groups import get_history
from editor_core.edit_commands import EditCommandManager, RippleDeleteCommand, RippleTrimCommand, SetTrackFieldsCommand


@pytest.fixture()
def suite(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    pid = s.create_project(ProjectCreate(name="Sync Lock"))["projectId"]
    yield s, pid
    shutdown_suite(s)
    assert app is not None


def add(s, pid, lane, start, duration=2, speed=1):
    kind = lane.split(":")[0]
    if kind == "text":
        spec = dict(text="Trecho", duration=duration)
    else:
        aid = "vidfixture" if kind == "video" else "audfixture"
        if not any(a["assetId"] == aid for a in s.get_project(pid)["assets"]):
            _inject_asset(s, pid, aid, "video" if kind == "video" else "audio", 100)
        spec = dict(assetId=aid, sourceStart=10, sourceEnd=10 + duration * speed)
    before = set(clips(s, pid))
    result = s.add_clip(pid, ClipCreate(expectedRevision=_rev(s, pid), track=kind,
                                      trackId=lane, timelineStart=start, speed=speed, **spec))
    return next(c["clipId"] for c in result["clips"] if c["clipId"] not in before)


def clips(s, pid):
    return {c["clipId"]: c for c in s.get_project(pid)["clips"]}


def flag(s, pid, lane, **fields):
    return s.patch_track(pid, lane, TrackPatch(expectedRevision=_rev(s, pid), **fields))


def extra(s, pid, kind="video"):
    before = {t["trackId"] for t in s.get_project(pid)["tracks"]}
    result = s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind=kind))
    return next(t["trackId"] for t in result["tracks"] if t["trackId"] not in before)


@pytest.mark.parametrize("field", ["syncLock", "muted", "solo", "locked"])
def test_flags_persist_without_reordering_tracks(suite, field):
    s, pid = suite
    order = [t["trackId"] for t in s.get_project(pid)["tracks"]]
    flag(s, pid, "video", **{field: True})
    assert [t["trackId"] for t in s.get_project(pid)["tracks"]] == order
    persisted = json.loads((s.projects_root / pid / "project.json").read_text("utf-8"))
    assert persisted["tracks"][0][field] is True


def test_old_project_normalizes_sync_lock_off(suite):
    s, pid = suite
    path = s.projects_root / pid / "project.json"
    project = json.loads(path.read_text("utf-8"))
    for t in project["tracks"]:
        t.pop("syncLock", None)
    path.write_text(json.dumps(project), "utf-8")
    assert all(t["syncLock"] is False for t in s.get_project(pid)["tracks"])


def test_ripple_is_per_lane_and_preserves_audio_and_offsets(suite):
    s, pid = suite
    v2 = extra(s, pid)
    selected = add(s, pid, "video", 2)
    following = add(s, pid, "video", 4, speed=2)
    independent = add(s, pid, v2, 4)
    audio = add(s, pid, "voice", 4)
    flag(s, pid, "voice", syncLock=True)
    before = clips(s, pid)
    result = s.ripple_delete(pid, selected, ClipRipple(expectedRevision=_rev(s, pid), useSyncLock=True))
    after = {c["clipId"]: c for c in result["clips"]}
    assert selected not in after
    assert after[following]["timelineStart"] == after[audio]["timelineStart"] == 2
    assert after[independent]["timelineStart"] == 4
    for cid in (following, audio):
        for key in ("sourceStart", "sourceEnd", "speed", "audioLinked"):
            assert after[cid][key] == before[cid][key]


def test_locked_sync_follower_stays_put(suite):
    s, pid = suite
    selected = add(s, pid, "video", 0)
    following = add(s, pid, "video", 2)
    audio = add(s, pid, "voice", 2)
    flag(s, pid, "voice", syncLock=True, locked=True)
    s.ripple_delete(pid, selected, ClipRipple(expectedRevision=_rev(s, pid), useSyncLock=True))
    assert clips(s, pid)[following]["timelineStart"] == 0
    assert clips(s, pid)[audio]["timelineStart"] == 2


def test_ripple_never_overlaps_or_erases_unselected_content(suite):
    s, pid = suite
    selected = add(s, pid, "video", 2)
    following = add(s, pid, "video", 4)
    before_audio = add(s, pid, "voice", 0, 3)
    after_audio = add(s, pid, "voice", 4)
    flag(s, pid, "voice", syncLock=True)
    s.ripple_delete(pid, selected, ClipRipple(expectedRevision=_rev(s, pid), useSyncLock=True))
    after = clips(s, pid)
    assert after[following]["timelineStart"] == after[after_audio]["timelineStart"] == 3
    assert after[before_audio]["timelineStart"] == 0
    assert after[before_audio]["sourceEnd"] == 13


@pytest.mark.parametrize("lock", ["selected", "following", "target"])
def test_ripple_failure_is_atomic(suite, lock):
    s, pid = suite
    a = add(s, pid, "video", 0)
    b = add(s, pid, "video", 2)
    if lock == "target":
        flag(s, pid, "video", locked=True)
    else:
        s.patch_clip(pid, a if lock == "selected" else b,
                     ClipPatch(expectedRevision=_rev(s, pid), locked=True))
    before = s.get_project(pid)
    with pytest.raises(EditorSuiteError):
        s.ripple_delete(pid, a, ClipRipple(expectedRevision=before["revision"], useSyncLock=True))
    assert s.get_project(pid) == before


def test_multiselection_closes_overlapping_interval_once_and_undo_redo(suite):
    s, pid = suite
    a = add(s, pid, "video", 0)
    b = add(s, pid, "voice", 0)
    following = add(s, pid, "video", 2)
    audio = add(s, pid, "voice", 2)
    manager = EditCommandManager(s, get_history(s))
    before = clips(s, pid)
    revision = _rev(s, pid)
    manager.execute(pid, RippleDeleteCommand(clip_id=a, clip_ids=[a, b]))
    assert _rev(s, pid) == revision + 1
    assert clips(s, pid)[following]["timelineStart"] == clips(s, pid)[audio]["timelineStart"] == 0
    manager.undo(pid)
    assert clips(s, pid) == before
    manager.redo(pid)
    assert set(clips(s, pid)) == {following, audio}


def test_sync_flag_has_undo_and_redo(suite):
    s, pid = suite
    manager = EditCommandManager(s, get_history(s))
    manager.execute(pid, SetTrackFieldsCommand(track_id="voice", fields={"syncLock": True}))
    manager.undo(pid)
    assert not next(t for t in s.get_project(pid)["tracks"] if t["trackId"] == "voice")["syncLock"]
    manager.redo(pid)
    assert next(t for t in s.get_project(pid)["tracks"] if t["trackId"] == "voice")["syncLock"]


def test_insert_splits_sync_audio_and_only_concrete_video_lane(suite):
    s, pid = suite
    v2 = extra(s, pid)
    video = add(s, pid, "video", 0, 8, speed=2)
    independent = add(s, pid, v2, 0, 8)
    audio = add(s, pid, "voice", 0, 8)
    flag(s, pid, "voice", syncLock=True)
    s.insert_clip(pid, ClipInsert(expectedRevision=_rev(s, pid), track="video", trackId="video",
                                 assetId="vidfixture", atSeconds=3, sourceStart=0,
                                 sourceEnd=2, useSyncLock=True))
    after = clips(s, pid)
    assert after[video]["sourceEnd"] == 16
    assert after[audio]["sourceEnd"] == 13
    assert after[independent]["sourceEnd"] == 18 and after[independent]["timelineStart"] == 0
    tails = {c["track"]: c for c in after.values() if c["timelineStart"] == 5}
    assert tails["video"]["sourceStart"] == 16 and tails["video"]["sourceEnd"] == 26
    assert tails["voice"]["sourceStart"] == 13 and tails["voice"]["sourceEnd"] == 18
    assert tails["video"]["audioLinked"] is True


def test_insert_locked_crossing_clip_leaves_original_project(suite):
    s, pid = suite
    add(s, pid, "video", 0, 8)
    audio = add(s, pid, "voice", 0, 8)
    flag(s, pid, "voice", syncLock=True)
    s.patch_clip(pid, audio, ClipPatch(expectedRevision=_rev(s, pid), locked=True))
    before = s.get_project(pid)
    with pytest.raises(EditorSuiteError):
        s.insert_clip(pid, ClipInsert(expectedRevision=before["revision"], track="video",
                                     assetId="vidfixture", atSeconds=3, sourceEnd=2, useSyncLock=True))
    assert s.get_project(pid) == before


def test_gap_does_not_use_another_video_lane(suite):
    s, pid = suite
    v2 = extra(s, pid)
    add(s, pid, "video", 0)
    after = add(s, pid, "video", 5)
    independent = add(s, pid, v2, 0, 10)
    audio = add(s, pid, "voice", 5)
    flag(s, pid, "voice", syncLock=True)
    s.ripple_delete_gap(pid, GapRipple(expectedRevision=_rev(s, pid), track="video",
                                     trackId="video", atSeconds=3, useSyncLock=True))
    assert clips(s, pid)[after]["timelineStart"] == clips(s, pid)[audio]["timelineStart"] == 2
    assert clips(s, pid)[independent]["timelineStart"] == 0


def test_overlapping_spans_are_not_a_gap(suite):
    s, pid = suite
    add(s, pid, "text", 0, 10)
    add(s, pid, "text", 2, 1)
    add(s, pid, "text", 7, 1)
    before = s.get_project(pid)
    with pytest.raises(EditorSuiteError, match="vazio"):
        s.ripple_delete_gap(pid, GapRipple(expectedRevision=before["revision"], track="text",
                                         trackId="text", atSeconds=5, useSyncLock=True))
    assert s.get_project(pid) == before


def test_overwrite_does_not_push_sync_tracks_or_touch_other_video_lane(suite):
    s, pid = suite
    v2 = extra(s, pid)
    add(s, pid, "video", 0, 8)
    independent = add(s, pid, v2, 0, 8)
    audio = add(s, pid, "voice", 0, 8)
    flag(s, pid, "voice", syncLock=True)
    before = clips(s, pid)
    s.overwrite_clip(pid, ClipOverwrite(expectedRevision=_rev(s, pid), track="video",
                                      assetId="vidfixture", sourceEnd=2, atSeconds=3, useSyncLock=True))
    after = clips(s, pid)
    assert after[independent] == before[independent]
    assert after[audio] == before[audio]


@pytest.mark.parametrize("edge,target,ss,se,following_start", [
    ("end", 2, 10, 12, 2), ("end", 4, 10, 16, 4),
    ("start", 2, 12, 14, 2), ("start", 0, 8, 14, 4),
])
def test_ripple_trim_both_edges_speed_and_audio_offsets(suite, edge, target, ss, se, following_start):
    s, pid = suite
    v2 = extra(s, pid)
    selected = add(s, pid, "video", 1, 2, speed=2)
    following = add(s, pid, "video", 3)
    audio = add(s, pid, "voice", 3)
    independent = add(s, pid, v2, 3)
    flag(s, pid, "voice", syncLock=True)
    manager = EditCommandManager(s, get_history(s))
    before = clips(s, pid)
    manager.execute(pid, RippleTrimCommand(clip_id=selected, edge=edge, at_seconds=target))
    after = clips(s, pid)
    assert after[selected]["timelineStart"] == 1
    assert after[selected]["sourceStart"] == ss
    assert after[selected]["sourceEnd"] == se
    assert after[following]["timelineStart"] == after[audio]["timelineStart"] == following_start
    # order e um indice derivado por tipo; a faixa continua no mesmo lugar,
    # com a mesma geometria e todos os atributos de midia/efeitos.
    assert {k: v for k, v in after[independent].items() if k != "order"} == {
        k: v for k, v in before[independent].items() if k != "order"}
    assert after[audio]["sourceStart"] == before[audio]["sourceStart"]
    manager.undo(pid)
    assert clips(s, pid) == before
    manager.redo(pid)
    assert clips(s, pid) == after


def test_ripple_trim_collision_source_limit_and_locks_are_atomic(suite):
    s, pid = suite
    selected = add(s, pid, "video", 0, 2)
    add(s, pid, "video", 2)
    audio = add(s, pid, "voice", 0, 4)
    flag(s, pid, "voice", syncLock=True)
    before = s.get_project(pid)
    for edge, at in [("end", 1), ("start", 15), ("end", 110)]:
        with pytest.raises(EditorSuiteError):
            s.ripple_trim(pid, selected, ClipRippleTrim(expectedRevision=before["revision"],
                                                       edge=edge, atSeconds=at))
        assert s.get_project(pid) == before
    s.patch_clip(pid, audio, ClipPatch(expectedRevision=_rev(s, pid), locked=True))
    before = s.get_project(pid)
    with pytest.raises(EditorSuiteError):
        s.ripple_trim(pid, selected, ClipRippleTrim(expectedRevision=before["revision"], edge="end", atSeconds=3))
    assert s.get_project(pid) == before


def test_ripple_trim_extension_splits_crossing_follower_without_loss(suite):
    s, pid = suite
    selected = add(s, pid, "video", 0, 2)
    add(s, pid, "video", 2)
    audio = add(s, pid, "voice", 0, 4)
    flag(s, pid, "voice", syncLock=True)
    s.ripple_trim(pid, selected, ClipRippleTrim(expectedRevision=_rev(s, pid), edge="end", atSeconds=3))
    voice = sorted((c for c in clips(s, pid).values() if c["track"] == "voice"),
                   key=lambda c: c["timelineStart"])
    assert voice[0]["clipId"] == audio and voice[0]["sourceEnd"] == 12
    assert voice[1]["timelineStart"] == 3 and voice[1]["sourceStart"] == 12
    assert voice[1]["sourceEnd"] == 14


@pytest.mark.parametrize("reverse", [False, True])
def test_ripple_trim_ramp_maps_output_to_source_and_keeps_tail_speed(suite, reverse):
    s, pid = suite
    selected = add(s, pid, "video", 0, 6)
    following = add(s, pid, "video", 6)
    s.patch_clip(pid, selected, ClipPatch(expectedRevision=_rev(s, pid), reverse=reverse,
        speedRamp=[{"t": 0, "speed": 2}, {"t": 1, "speed": 1}]))
    # 6 s de fonte => 5 s de saida. Cortar o primeiro segundo consome 2 s
    # de fonte; a rampa remanescente e velocidade constante 1.
    s.ripple_trim(pid, selected, ClipRippleTrim(expectedRevision=_rev(s, pid), edge="start", atSeconds=1))
    after = clips(s, pid)
    assert after[selected]["sourceStart"] == (10 if reverse else 12)
    assert after[selected]["sourceEnd"] == (14 if reverse else 16)
    assert after[selected].get("speedRamp", []) == []
    assert after[selected]["speed"] == 1
    assert after[following]["timelineStart"] == 5


def test_insert_through_ramp_preserves_tail_source_and_duration(suite):
    s, pid = suite
    original = add(s, pid, "video", 0, 6)
    s.patch_clip(pid, original, ClipPatch(expectedRevision=_rev(s, pid),
        speedRamp=[{"t": 0, "speed": 2}, {"t": 1, "speed": 1}]))
    s.insert_clip(pid, ClipInsert(expectedRevision=_rev(s, pid), track="video", assetId="vidfixture",
                                 atSeconds=2, sourceEnd=1, useSyncLock=True))
    after = clips(s, pid)
    assert after[original]["sourceEnd"] == 13
    tail = next(c for c in after.values() if c["timelineStart"] == 3)
    assert tail["sourceStart"] == 13 and tail["sourceEnd"] == 16
    assert tail["speed"] == 1 and tail.get("speedRamp", []) == []
