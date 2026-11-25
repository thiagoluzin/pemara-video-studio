"""Ampliacao do contrato: hierarquia, oclusao e handles da transicao."""
import pytest

from editor_core.common import EditorSuiteError
from editor_core.composition_views import project_composition_members
from tests.test_composition_views import project


@pytest.mark.parametrize("levels", [2, 8, 9])
def test_live_member_inverse_survives_nested_reverses_without_another_content_list(levels):
    metadata = {"tracks": [{"kind": "video", "trackId": "v"}], "settings": {"fps": 20}}
    groups = []
    for level in range(levels):
        gid = f"g{level}"
        group = {"groupId": gid, "timelineOrigin": 10 if level == levels-1 else 0,
            "windowMode": "mapped", "parent": {"sourceStart": 0, "sourceEnd": 2, "duration": 2,
                "reverse": True, "speed": 2 if level == levels-1 else 1}, "sequence": metadata}
        groups.append(group)
        metadata = {"tracks": [{"kind": "video", "trackId": "v"}], "settings": {"fps": 20},
                    "compositionGroups": [group]}
    p = {"compositionGroups": [groups[-1]], "clips": [{"clipId": "original", "assetId": "media",
         "timelineStart": 10, "track": "video", "trackId": "v", "sourceStart": 5,
         "sourceEnd": 7, "duration": 2, "compositionGroupIds": [g["groupId"] for g in groups]}]}
    projection = project_composition_members(p, groups[-1]["groupId"])
    assert (projection.output_start, projection.output_end) == (10, 11)
    assert len(projection.views) == 1 and not projection.outside_member_ids
    view = projection.views[0]
    assert view.member_id == "original"
    assert view.group_path == tuple(g["groupId"] for g in reversed(groups))
    assert (view.source_start, view.source_end) == ((7, 5) if levels % 2 else (5, 7))
    assert view.member_time_at(10.5) == 1
    assert all("clips" not in g["sequence"] for g in groups)


def test_cycle_is_rejected_before_recursive_source_clock():
    p = project()
    p["clips"][0]["compositionGroupIds"] = ["g", "g"]
    with pytest.raises(EditorSuiteError) as error:
        project_composition_members(p, "g")
    assert error.value.code == "SEQUENCE_CYCLE"


def test_occluded_tail_is_a_source_handle_not_a_visible_contributor():
    p = project()
    p["clips"][1]["transitionIn"] = None
    projection = project_composition_members(p, "g")
    assert projection.outside_member_ids == ("a",)
    assert {v.member_id for v in projection.views} == {"b"}
    assert {c["clipId"] for c in p["clips"]} == {"a", "b"}


def test_frozen_frame_inside_extended_transition_keeps_held_left_contributor():
    p = project({"sourceStart": 2.1, "sourceEnd": 3.1, "duration": 1, "freeze": True})
    p["clips"][1]["timelineStart"] = 11.75
    p["clips"][1]["transitionIn"]["alignment"] = "center"
    projection = project_composition_members(p, "g")
    assert {v.member_id for v in projection.views} == {"a", "b"}
    left = next(v for v in projection.views if v.member_id == "a")
    assert left.source_start == left.source_end == pytest.approx(6.95)
