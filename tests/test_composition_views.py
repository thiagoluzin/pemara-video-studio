"""Fonte/saida e identidade das vistas, sem snapshots de membros."""
import copy

import pytest

from editor_core.common import EditorSuiteError
from editor_core.composition_views import project_composition_members
from editor_core.group_composition import prepare_flatten_groups


def project(parent=None):
    return {"settings": {"fps": 20}, "compositionGroups": [{"groupId": "g", "timelineOrigin": 10,
        "windowMode": "mapped", "parent": {"timelineStart": 10, "sourceStart": 1.75,
        "sourceEnd": 3, "duration": 1.25, "speed": 1, **(parent or {})},
        "sequence": {"tracks": [{"trackId": "v", "kind": "video"}], "settings": {"fps": 20}}}],
        "clips": [{"clipId": "a", "assetId": "real-a", "track": "video", "trackId": "v",
            "timelineStart": 10, "sourceStart": 5, "sourceEnd": 7, "duration": 2, "compositionGroupIds": ["g"]},
            {"clipId": "b", "assetId": "real-b", "track": "video", "trackId": "v",
            "timelineStart": 11.5, "sourceStart": 20, "sourceEnd": 22, "duration": 2,
            "compositionGroupIds": ["g"], "transitionClock": "composed", "transitionIn": {"type": "fade", "duration": .5}}]}


def test_crop_inside_fade_keeps_full_current_members_and_parent_window_in_render_context():
    p = project()
    before = copy.deepcopy(p)
    prepared = prepare_flatten_groups(p)
    assert p == before
    parent = prepared["clips"][0]
    assert (parent["sourceStart"], parent["sourceEnd"], parent["duration"]) == (1.75, 3, 1.25)
    members = prepared["sequences"][0]["clips"]
    assert [(c["sourceStart"], c["sourceEnd"], c["timelineStart"]) for c in members] == [(5, 7, 0), (20, 22, 1.5)]
    assert "clips" not in p["compositionGroups"][0]["sequence"]
    p["clips"][1]["assetId"] = "relinked"
    p["clips"][1]["effects"] = [{"type": "brightness", "value": .5}]
    assert prepare_flatten_groups(p)["sequences"][0]["clips"][1]["assetId"] == "relinked"
    assert prepare_flatten_groups(p)["sequences"][0]["clips"][1]["effects"] == p["clips"][1]["effects"]


@pytest.mark.parametrize("reverse", [False, True])
def test_crop_views_identify_overlapping_contributors_and_inverse_member_clock(reverse):
    p = project({"reverse": reverse})
    before = copy.deepcopy(p)
    projection = project_composition_members(p, "g")
    assert p == before
    assert (projection.output_start, projection.output_end) == (10, 11.25)
    assert not projection.outside_member_ids
    a, b = [next(v for v in projection.views if v.member_id == cid) for cid in ("a", "b")]
    if reverse:
        assert (a.output_start, a.output_end, a.source_start, a.source_end) == (11, 11.25, 7, 6.75)
        assert b.member_time_at(10.5) == 1
    else:
        assert (a.output_start, a.output_end, a.source_start, a.source_end) == (10, 10.25, 6.75, 7)
        assert b.member_time_at(10.5) == .75
    assert a.group_path == b.group_path == ("g",)
    assert project_composition_members(p, "g").views == projection.views
    assert a.view_id != b.view_id


def test_ramp_fragments_have_one_live_identity_and_different_inverse_intervals():
    p = project({"sourceStart": .5, "sourceEnd": 3, "duration": 2.5,
                 "speedRamp": [{"t": 0, "speed": 1}, {"t": .5, "speed": 2}]})
    projection = project_composition_members(p, "g")
    assert projection.output_end == 11.5
    a = [v for v in projection.views if v.member_id == "a"]
    assert len(a) == 2 and len({v.view_id for v in a}) == 2
    assert a[0].member_time_at(10.25) == .75
    assert a[1].member_time_at(10.75) == 1.5


def test_parent_freeze_exposes_contributors_and_rejects_temporal_inverse():
    p = project({"sourceStart": 1.75, "sourceEnd": 5.75, "duration": 4, "freeze": True})
    projection = project_composition_members(p, "g")
    assert projection.output_end == 14
    assert {v.member_id for v in projection.views} == {"a", "b"}
    for view in projection.views:
        assert view.frozen_contributor and view.source_start == view.source_end
        with pytest.raises(EditorSuiteError, match="contribuintes"):
            view.member_time_at(12)


def test_outside_members_remain_accessible_by_identity_without_storing_another_clip_list():
    p = project({"sourceStart": 2.5, "sourceEnd": 3.5, "duration": 1})
    projection = project_composition_members(p, "g")
    assert projection.outside_member_ids == ("a",)
    assert [v.member_id for v in projection.views] == ["b"]
    assert len(p["clips"]) == 2 and "clips" not in p["compositionGroups"][0]["sequence"]
    with pytest.raises(EditorSuiteError, match="fora da vista"):
        projection.views[0].member_time_at(50)


def test_child_freeze_keeps_wait_clock_unambiguous_when_parent_is_moving():
    p = project()
    p["clips"][1]["freeze"] = True
    projection = project_composition_members(p, "g")
    view = next(v for v in projection.views if v.member_id == "b")
    assert not view.frozen_contributor and view.source_start == view.source_end == 20
    assert view.member_time_at(10.5) == .75


def test_invalid_window_is_reported_without_discarding_original_member_content():
    p = project({"sourceStart": 3, "sourceEnd": 4, "duration": 1})
    before = copy.deepcopy(p)
    with pytest.raises(EditorSuiteError) as error:
        project_composition_members(p, "g")
    assert error.value.code == "TRIM_OUT_OF_RANGE"
    assert p == before
