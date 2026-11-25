"""Join must preserve media settings and the complete A/V relation atomically."""
import pytest

from copilot.task_groups import get_history
from editor_core.av_links import validate_project
from editor_core.common import ClipJoin, ClipPatch, EditorSuiteError, TrackPatch
from editor_core.edit_commands import EditCommandManager, JoinClipsCommand
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from tests.test_linked_commands_contract import _add, _link

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg


@pytest.mark.parametrize("field,value", [("volume", .25), ("muted", True), ("audioStream", 1), ("reverse", True)])
def test_join_refuses_settings_that_would_change_the_second_piece(bilingual, field, value):
    suite, pid, asset, _ = bilingual
    left = _add(suite, pid, asset, "video", 0, .3, .9)
    right = _add(suite, pid, asset, "video", .6, .9, 1.5)
    suite.patch_clip(pid, right["clipId"], ClipPatch(expectedRevision=suite.get_project(pid)["revision"], **{field: value}))
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.join_clips(pid, ClipJoin(expectedRevision=suite.get_project(pid)["revision"], clipIds=[left["clipId"], right["clipId"]]))
    assert error.value.code in ("JOIN_PROPERTIES_MISMATCH", "JOIN_TEMPORAL_UNSUPPORTED")
    assert suite._project_path(pid).read_bytes() == before


@pytest.mark.parametrize("selected_roles", [("video",), ("audio",), ("video", "audio")])
def test_join_complete_pairs_one_history_preserves_roles_tracks_and_undo(bilingual, selected_roles):
    suite, pid, asset, _ = bilingual
    _link(suite, pid, asset, 0, .3, .9)
    _link(suite, pid, asset, .6, .9, 1.5)
    before = suite.get_project(pid)
    ids = [c["clipId"] for c in before["clips"] if c["avLinkRole"] in selected_roles]
    history = get_history(suite)
    manager = EditCommandManager(suite, history)
    start = manager.states(pid)["index"]
    manager.execute(pid, JoinClipsCommand(clip_ids=tuple(ids)))
    after = suite.get_project(pid)
    validate_project(after)
    assert len(after["clips"]) == 2
    assert manager.states(pid)["index"] == start + 1
    assert after["revision"] == before["revision"] + 1
    assert {c["avLinkRole"] for c in after["clips"]} == {"video", "audio"}
    assert len({c["avLinkId"] for c in after["clips"]}) == 1
    for clip in after["clips"]:
        original = next(c for c in before["clips"] if c["clipId"] == clip["clipId"])
        assert clip["trackId"] == original["trackId"]
        assert clip["audioStream"] == original["audioStream"] == 1
        assert (clip["sourceStart"], clip["sourceEnd"], clip["timelineStart"]) == pytest.approx((.3, 1.5, 0))
        assert clip["duration"] == pytest.approx(1.2)
    manager.undo(pid)
    assert suite.get_project(pid)["clips"] == before["clips"]
    manager.redo(pid)
    assert suite.get_project(pid)["clips"] == after["clips"]


@pytest.mark.parametrize("lock", ["clip", "track"])
def test_join_pairs_refuses_a_late_audio_lock_without_writes(bilingual, lock):
    suite, pid, asset, _ = bilingual
    _link(suite, pid, asset, 0, .3, .9)
    second = _link(suite, pid, asset, .6, .9, 1.5)
    audio = next(c for c in second if c["avLinkRole"] == "audio")
    rev = suite.get_project(pid)["revision"]
    if lock == "clip":
        suite.patch_clip(pid, audio["clipId"], ClipPatch(expectedRevision=rev, locked=True))
    else:
        suite.patch_track(pid, audio["trackId"], TrackPatch(expectedRevision=rev, locked=True))
    before = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.join_clips(pid, ClipJoin(expectedRevision=suite.get_project(pid)["revision"], clipIds=[c["clipId"] for c in suite.get_project(pid)["clips"]]))
    assert error.value.code in ("CLIP_LOCKED", "TRACK_LOCKED")
    assert suite._project_path(pid).read_bytes() == before
