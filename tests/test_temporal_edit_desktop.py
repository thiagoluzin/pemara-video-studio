"""Actual QML parameter dialogs, atomic linked edits and expired-context refusals."""
import pytest
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest

from desktop.controllers.command_controller import SUPPORTED
from editor_core.av_links import validate_project
from editor_core.common import ClipPatch, TrackPatch
from tests.test_commands_desktop import evaluate, _click_project_button
from tests.test_commands_desktop import stage as shared_stage
from tests.test_av_linked_qml import source
from tests.test_linked_commands_contract import build, _link

stage = shared_stage
pytestmark = pytest.mark.ffmpeg
MODES = ("roll", "slide", "extend", "rate_stretch")


@pytest.mark.parametrize("speed", [.1, .5, 1.25, 4, 8, 16])
def test_selected_controls_follow_edit_selection_and_history_without_writing(stage, tmp_path, speed):
    suite, pid, target, ctl = setup(stage, tmp_path, "rate_stretch")
    timeline_speed = stage["win"].findChild(QObject, "timelineSelectionSpeed")
    inspector_speed = stage["win"].findChild(QObject, "inspectorClipSpeed")
    timeline_volume = stage["win"].findChild(QObject, "timelineSelectionVolume")
    assert timeline_speed is not None and inspector_speed is not None and timeline_volume is not None
    assert timeline_speed.property("value") == inspector_speed.property("value") == 100
    assert ctl.setClipSpeed(target["clipId"], speed)
    QTest.qWait(60)
    after_speed = suite.get_project(pid)
    for control in (timeline_speed, inspector_speed):
        assert control.property("value") == round(speed * 100)
    partner = next(c for c in after_speed["clips"] if c.get("avLinkId") == target["avLinkId"]
                   and c["clipId"] != target["clipId"])
    assert ctl.setClipVolume(partner["clipId"], .25)
    QTest.qWait(60)
    ctl.selectClip(partner["clipId"])
    QTest.qWait(60)
    saved = suite._project_path(pid).read_bytes()
    history_index = ctl.historyIndex
    assert timeline_volume.property("value") == pytest.approx(.25)
    ctl.refresh()
    QTest.qWait(60)
    assert suite._project_path(pid).read_bytes() == saved and ctl.historyIndex == history_index
    for control in (timeline_speed, inspector_speed):
        assert control.property("value") == round(speed * 100)
    assert ctl.undoLast()["ok"]  # audio gain
    assert ctl.undoLast()["ok"]  # speed
    QTest.qWait(60)
    assert timeline_speed.property("value") == inspector_speed.property("value") == 100
    assert ctl.redoLast()["ok"]
    QTest.qWait(60)
    assert timeline_speed.property("value") == inspector_speed.property("value") == round(speed * 100)
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("speed", [.05, .06, .099, 16.01, float("nan"), float("inf")])
def test_speed_outside_render_range_is_refused_without_project_or_history_changes(stage, tmp_path, speed):
    suite, pid, target, ctl = setup(stage, tmp_path, "rate_stretch")
    before = suite._project_path(pid).read_bytes()
    index = ctl.historyIndex
    assert not ctl.setClipSpeed(target["clipId"], speed)
    QTest.qWait(20)
    assert suite._project_path(pid).read_bytes() == before
    assert ctl.historyIndex == index
    for name in ("timelineSelectionSpeed", "inspectorClipSpeed"):
        assert stage["win"].findChild(QObject, name).property("value") == 100


def setup(stage, tmp_path, mode):
    suite, pid, asset = source(stage, tmp_path)
    target, _ = build(suite, pid, asset, mode, True)
    ctl = stage["timelineController"]
    ctl.refresh()
    ctl.selectClip(target["clipId"])
    QTest.qWait(60)
    ctl.refresh()
    return suite, pid, target, ctl


@pytest.mark.parametrize("mode", MODES)
def test_temporal_palette_dialog_real_click_and_one_undo_redo(stage, tmp_path, mode):
    suite, pid, target, ctl = setup(stage, tmp_path, mode)
    before = suite.get_project(pid)
    index = ctl.historyIndex
    assert f"timeline.{mode}" in SUPPORTED
    rows = {r["action"]: r for r in stage["projectController"].commands.actions}
    assert rows[f"timeline.{mode}"]["shortcut"] == ""
    assert evaluate(stage, f'executeCommand("timeline.{mode}")')
    dialog = stage["win"].findChild(QObject, "temporalDialog")
    assert dialog.property("visible") and evaluate(stage, "dialogoAberto")
    field = stage["win"].findChild(QObject, "temporalValueField")
    field.setProperty("text", "2,4" if mode == "rate_stretch" else "1,5" if mode == "extend" else "0,2")
    QTest.qWait(20)
    assert dialog.property("canApply")
    _click_project_button(stage, "applyTemporalEdit")
    assert not dialog.property("visible"), stage["win"].property("lastError")
    after = suite.get_project(pid)
    assert after["revision"] == before["revision"] + 1
    assert ctl.historyIndex == index + 1
    validate_project(after)
    old_target = next(c for c in before["clips"] if c["clipId"] == target["clipId"])
    new_target = next(c for c in after["clips"] if c["clipId"] == target["clipId"])
    if mode == "roll":
        assert new_target["sourceEnd"] == pytest.approx(old_target["sourceEnd"] + .2)
    elif mode == "slide":
        assert new_target["timelineStart"] == pytest.approx(old_target["timelineStart"] + .2)
    elif mode == "extend":
        assert new_target["sourceEnd"] == pytest.approx(1.8)
    else:
        assert new_target["speed"] == pytest.approx(.5)
    assert ctl.undoLast()["ok"]
    assert suite.get_project(pid)["clips"] == before["clips"]
    assert ctl.redoLast()["ok"]
    assert suite.get_project(pid)["clips"] == after["clips"]
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("scenario", ["video", "audio", "gain", "lock"])
def test_pair_join_real_button_preserves_both_lanes_or_refuses(stage, tmp_path, scenario):
    suite, pid, asset = source(stage, tmp_path)
    first = _link(suite, pid, asset, 0, .3, .9)
    second = _link(suite, pid, asset, .6, .9, 1.5)
    audio = next(c for c in second if c["avLinkRole"] == "audio")
    if scenario == "gain":
        suite.patch_clip(pid, audio["clipId"], ClipPatch(expectedRevision=suite.get_project(pid)["revision"], volume=.25))
    elif scenario == "lock":
        suite.patch_track(pid, audio["trackId"], TrackPatch(expectedRevision=suite.get_project(pid)["revision"], locked=True))
    ctl = stage["timelineController"]
    ctl.refresh()
    role = "audio" if scenario == "audio" else "video"
    ctl.selectClip(next(c for c in first if c["avLinkRole"] == role)["clipId"])
    ctl.addToSelection(next(c for c in second if c["avLinkRole"] == role)["clipId"])
    QTest.qWait(100)
    ctl.refresh()
    buttons = [b for b in stage["win"].findChildren(QObject)
        if b.property("text") == "🔗 Juntar" and b.metaObject().indexOfProperty("pressed") >= 0]
    assert len(buttons) == 1
    button = buttons[0]
    assert button.property("visible") and button.property("enabled")
    point = button.mapToScene(QPoint(round(button.property("width")/2), round(button.property("height")/2))).toPoint()
    assert 0 <= point.x() < stage["win"].width() and 0 <= point.y() < stage["win"].height()
    messages = []
    ctl.errorOccurred.connect(messages.append)
    with suite.lock:
        before = suite.get_project(pid)
        old_bytes = suite._project_path(pid).read_bytes()
        index = ctl.historyIndex
        QTest.mouseClick(stage["win"], Qt.LeftButton, Qt.NoModifier, point)
        QTest.qWait(30)
        after = suite.get_project(pid)
        if scenario in ("gain", "lock"):
            expected = "JOIN_PROPERTIES_MISMATCH" if scenario == "gain" else "TRACK_LOCKED"
            assert any(expected in m for m in messages), messages
            assert suite._project_path(pid).read_bytes() == old_bytes
            assert ctl.historyIndex == index
        else:
            assert not messages, messages
            assert len(after["clips"]) == 2 and ctl.historyIndex == index + 1
            assert after["revision"] == before["revision"] + 1
            validate_project(after)
            assert {c["avLinkRole"] for c in after["clips"]} == {"video", "audio"}
    if scenario in ("video", "audio"):
        assert ctl.undoLast()["ok"]
        assert suite.get_project(pid)["clips"] == before["clips"]
        assert ctl.redoLast()["ok"]
        assert suite.get_project(pid)["clips"] == after["clips"]
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("case", ["cancel", "selection", "revision", "partner_lock", "nan"])
def test_temporal_cancel_or_stale_context_never_writes(stage, tmp_path, mode, case):
    suite, pid, target, ctl = setup(stage, tmp_path, mode)
    assert evaluate(stage, f'executeCommand("timeline.{mode}")')
    dialog = stage["win"].findChild(QObject, "temporalDialog")
    token = dialog.property("contextToken")
    if case == "cancel":
        _click_project_button(stage, "cancelTemporalEdit")
    elif case == "selection":
        ctl.clearSelection()
    elif case == "revision":
        suite.patch_clip(pid, target["clipId"], ClipPatch(expectedRevision=suite.get_project(pid)["revision"], volume=.5))
    elif case == "partner_lock":
        partner = next(c for c in suite.get_project(pid)["clips"] if c.get("avLinkId") == target["avLinkId"] and c["clipId"] != target["clipId"])
        suite.patch_track(pid, partner["trackId"], TrackPatch(expectedRevision=suite.get_project(pid)["revision"], locked=True))
        ctl.refresh()
    before = suite._project_path(pid).read_bytes()
    history = ctl.historyIndex
    assert not ctl.applyTemporalEdit(token, float("nan") if case == "nan" else .2, "end")
    assert suite._project_path(pid).read_bytes() == before
    assert ctl.historyIndex == history
    evaluate(stage, "temporalDialog.close()")
    assert not stage["warnings"], stage["warnings"]
