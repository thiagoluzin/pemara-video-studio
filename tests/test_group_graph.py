"""Namespace de grafos e dependencia hierarquica, sem executar FFmpeg."""
import copy

import pytest

from editor_core.common import EditorSuiteError
from editor_core.group_composition import (command_graph, labels, merge, sequence_dependencies,
                                          sequence_source_clock, _prepare_continuity_spans, prepare_flatten_groups)


def command(inputs, graph, audio=True):
    return ["ffmpeg", "-hide_banner", "-y", *inputs, "-filter_complex", graph,
            "-map", "[vout]", *(["-map", "[aout]"] if audio else []), "-c:v", "libx264", "out.mp4"]


@pytest.mark.parametrize("start,fade,audio_end,expected", [
    (2, .5, 0, 3.5), (3, .5, 0, 5), (2, 20, 0, 2.05), (2, .5, 6, 5.5)])
def test_source_clock_respects_effective_transition_gap_and_audio_tail(start, fade, audio_end, expected):
    clips = [{"clipId": "a", "track": "video", "trackId": "video", "timelineStart": 0, "duration": 2},
             {"clipId": "b", "track": "video", "trackId": "video", "timelineStart": start, "duration": 2,
              "transitionIn": {"type": "fade", "duration": fade}}]
    if audio_end:
        clips.append({"track": "music", "timelineStart": 0, "duration": audio_end})
    clock = sequence_source_clock({"clips": clips, "tracks": [{"kind": "video", "trackId": "empty", "index": 0},
        {"kind": "video", "trackId": "video", "index": 1}]})
    assert clock.duration == pytest.approx(expected)


@pytest.mark.parametrize("alignment,expected", [("end", 3.5), ("center", 3.75), ("start", 4)])
def test_source_clock_uses_actual_alignment_consumption(alignment, expected):
    clips = [{"track": "video", "timelineStart": 0, "duration": 2},
             {"track": "video", "timelineStart": 2, "duration": 2,
              "transitionIn": {"type": "fade", "duration": .5, "alignment": alignment}}]
    assert sequence_source_clock({"clips": clips}).duration == expected


def test_already_overlapped_transition_does_not_shift_following_events_twice():
    from editor_core.render_graph import timeline_time_map, to_output_time
    clips = [{"track": "video", "timelineStart": 0, "duration": 2},
             {"track": "video", "timelineStart": 1.5, "duration": 2,
              "transitionClock": "composed", "transitionIn": {"type": "fade", "duration": .5}},
             {"track": "video", "timelineStart": 3.5, "duration": 2,
              "transitionIn": {"type": "fade", "duration": .25}}]
    points = timeline_time_map(clips)
    assert to_output_time(3, points) == 3
    assert to_output_time(5.5, points) == 5.25
    assert sequence_source_clock({"clips": clips}).duration == 5.25


@pytest.mark.parametrize("duration", [None, .25, .75])
def test_composed_join_keeps_visible_cut_when_transition_changes(duration):
    from editor_core.render_graph import clip_chain_timing
    clips = [{"track": "video", "timelineStart": 0, "duration": 2},
             {"track": "video", "timelineStart": 1.5, "duration": 2, "transitionClock": "composed",
              "transitionIn": {"type": "fade", "duration": duration} if duration else None}]
    joins, total = clip_chain_timing(clips)
    assert joins[1] == (1.5, 1.5+(duration or 0))
    assert total == sequence_source_clock({"clips": clips}).duration == 3.5


def test_composed_hard_cut_does_not_restore_an_occluded_previous_tail():
    clips = [{"track": "video", "timelineStart": 0, "duration": 2},
             {"track": "video", "timelineStart": 1.5, "duration": .1, "transitionClock": "composed"}]
    assert sequence_source_clock({"clips": clips}).duration == 1.6
    clips.append({"track": "music", "timelineStart": 1.6, "duration": .2})
    assert sequence_source_clock({"clips": clips}).duration == 1.8


def test_origin_migration_uses_each_nested_context_without_copying_member_content():
    from editor_core.group_composition import upgrade_composition_origins
    group = {"groupId": "outer", "timelineOrigin": 10, "sequence": {
        "compositionGroups": [{"groupId": "inner", "firstStart": 1, "sequence": {}, "parent": {}}]}, "parent": {}}
    clips = [{"clipId": "member", "assetId": "original", "timelineStart": 15,
              "compositionGroupIds": ["inner", "outer"]}]
    before = copy.deepcopy(clips)
    context = {"compositionGroups": [group], "clips": clips}
    assert upgrade_composition_origins(context)
    assert group["sequence"]["compositionGroups"][0]["timelineOrigin"] == 4
    assert context["clips"] == before
    assert not upgrade_composition_origins(context)
    assert "clips" not in group["sequence"]


def test_inherited_composition_uses_live_sources_and_has_no_clip_snapshot():
    project = {"settings": {"fps": 20}, "compositionGroups": [{"groupId": "g", "firstStart": 0,
        "parent": {"track": "video", "trackId": "video", "effects": [{"type": "brightness", "value": .3}], "volume": .6},
        "sequence": {"tracks": [{"trackId": "video", "kind": "video"}], "settings": {"fps": 25}}}],
        "clips": [{"clipId": "a", "assetId": "original", "track": "video", "trackId": "video",
                   "timelineStart": 1, "duration": 2, "sourceStart": 0, "compositionGroupIds": ["g"]},
                  {"clipId": "b", "assetId": "original", "track": "video", "trackId": "video",
                   "timelineStart": 2.5, "duration": 2, "sourceStart": 0, "transitionClock": "composed",
                   "transitionIn": {"type": "fade", "duration": .5}, "compositionGroupIds": ["g"]}]}
    original = copy.deepcopy(project)
    prepared = prepare_flatten_groups(project)
    assert project == original and "clips" not in project["compositionGroups"][0]["sequence"]
    assert prepared["clips"][0]["timelineStart"] == 1
    assert prepared["clips"][0]["sourceEnd"] == 3.5
    assert prepared["sequences"][0]["settings"] == {"fps": 25}
    project["clips"][0].update(assetId="relinked", sourceStart=.2, effects=[{"type": "contrast", "value": 1.2}])
    project["clips"].pop()
    changed = prepare_flatten_groups(project)
    assert changed["sequences"][0]["clips"][0]["assetId"] == "relinked"
    assert changed["sequences"][0]["clips"][0]["sourceStart"] == .2
    assert changed["clips"][0]["sourceEnd"] == 2


@pytest.mark.parametrize("tail_start,tail_track,transition,expected", [
    (1.8, "video", None, 2), (1.9, "video", None, 3), (1.8, "other", None, 3),
    (1.8, "video", {"type": "fade", "duration": .1}, 3)])
def test_continuity_requires_same_track_no_gap_and_no_new_transition(tail_start, tail_track, transition, expected):
    from editor_core.render_graph import continuity_runs
    clips = [{"clipId": "a", "track": "video", "trackId": "video", "duration": 1.8,
              "timelineStart": 0, "renderSpanId": "split_a"},
             {"clipId": "b", "track": "video", "trackId": "video", "duration": 2,
              "timelineStart": 1.5, "transitionClock": "composed",
              "transitionIn": {"type": "fade", "duration": .5}},
             {"clipId": "a_tail", "track": "video", "trackId": tail_track, "duration": .2,
              "timelineStart": tail_start, "renderSpanId": "split_a", "transitionIn": transition}]
    original = copy.deepcopy(clips)
    runs = continuity_runs(clips)
    assert len(runs) == expected
    if expected == 2:
        assert [c["clipId"] for c in runs[0]] == ["a", "a_tail"]
        assert sequence_source_clock({"clips": clips}).duration == 3.5
    assert clips == original


def test_span_compilation_keeps_source_edits_and_neutralizes_only_synthetic_track():
    clips = [{"clipId": "a", "assetId": "original", "track": "video", "trackId": "video",
              "timelineStart": 0, "duration": 1.8, "sourceStart": 0, "renderSpanId": "span",
              "effects": [{"type": "blur", "radius": 2}], "volume": .4},
             {"clipId": "tail", "assetId": "original", "track": "video", "trackId": "video",
              "timelineStart": 1.8, "duration": .2, "sourceStart": 1.8, "renderSpanId": "span",
              "effects": [{"type": "brightness", "value": .2}], "volume": .7}]
    project = {"clips": clips, "tracks": [{"trackId": "video", "kind": "video", "volume": .5,
                "effects": [{"type": "contrast", "value": 1.2}]}], "settings": {"width": 320, "height": 240, "fps": 20}}
    original = copy.deepcopy(project)
    prepared = _prepare_continuity_spans(project)
    assert project == original
    assert prepared["tracks"] == original["tracks"]
    assert len(prepared["clips"]) == 1
    child = prepared["sequences"][0]
    assert child["tracks"][0]["volume"] == 1 and not child["tracks"][0].get("effects")
    assert [c["assetId"] for c in child["clips"]] == ["original", "original"]
    assert [c["effects"] for c in child["clips"]] == [c["effects"] for c in clips]
    assert [c["volume"] for c in child["clips"]] == [.4, .7]
    assert not any(c.get("renderSpanId") for c in child["clips"])
    assert prepared["clips"][0]["duration"] == 2


def test_namespaces_preserve_literal_brackets_and_input_stream_indices():
    child = command(["-ss", "1", "-i", "real.mkv"],
        "[0:v]drawtext=text='[literal]':x='if(gt(t,1),5,0)'[vout];[0:a:1]anull[aout]")
    parent = command(["-i", "other.mp4", "-i", "virtual.mkv"],
        "[1:v]null[vout];[1:a]anull[aout];[0:v]nullsink")
    merged = merge(parent, {"virtual.mkv": child})
    graph = command_graph(merged)
    assert graph.inputs == [["-i", "other.mp4"], ["-ss", "1", "-i", "real.mkv"]]
    assert "text='[literal]'" in graph.filters
    assert "[1:a:1]anull[group1_aout]" in graph.filters
    assert "[group1_vout]null[vout]" in graph.filters
    assert "virtual.mkv" not in merged
    assert merged.count("libx264") == 1


def test_repeated_group_instances_are_independent_and_unused_audio_is_drained():
    child = command(["-i", "real.mp4"], "[0:v]null[vout];[0:a]anull[aout]")
    parent = command(["-i", "group", "-i", "group"],
        "[0:v][1:v]concat=n=2:v=1:a=0[vout]", audio=False)
    graph = command_graph(merge(parent, {"group": child}))
    assert len(graph.inputs) == 2
    assert "[group0_aout]anullsink" in graph.filters
    assert "[group1_aout]anullsink" in graph.filters
    assert "[group0_vout][group1_vout]concat" in graph.filters


def test_multiple_consumers_get_split_and_asplit_ports():
    child = command(["-i", "real"], "[0:v]null[vout];[0:a]anull[aout]")
    parent = command(["-i", "group"],
        "[0:v]null[x];[0:v]null[y];[x][y]hstack[vout];[0:a][0:a]amix=inputs=2[aout]")
    graph = command_graph(merge(parent, {"group": child})).filters
    assert "[group0_vout]split=2[group0_vport0][group0_vport1]" in graph
    assert "[group0_aout]asplit=2[group0_aport0][group0_aport1]" in graph


@pytest.mark.parametrize("invalid", [[], ["f", "-hide_banner", "-y", "-i", "-filter_complex", "x"],
    ["f", "-hide_banner", "-y", "-filter_complex"]])
def test_invalid_commands_fail_before_execution(invalid):
    with pytest.raises(EditorSuiteError, match="composicao"):
        command_graph(invalid)


def test_external_seek_cannot_be_applied_to_virtual_group_input():
    child = command(["-i", "real"], "[0:v]null[vout]", audio=False)
    with pytest.raises(EditorSuiteError) as exc:
        merge(command(["-ss", "1", "-i", "group"], "[0:v]null[vout]", audio=False), {"group": child})
    assert exc.value.code == "GROUP_INPUT_OPTIONS"


def test_escaped_brackets_are_not_stream_references():
    assert labels(r"[0:v]drawtext=text=\[literal\][out]", lambda s: "new_"+s) == \
        r"[new_0:v]drawtext=text=\[literal\][new_out]"


def test_only_used_sequences_enter_recursive_identity_and_cycles_are_rejected():
    project = dict(activeSequenceId="root", clips=[{"sequenceId": "a"}], sequences=[
        dict(sequenceId="a", revision=7, name="A", clips=[{"sequenceId": "b"}], tracks=[], settings={"fps": 25}),
        dict(sequenceId="b", clips=[{"assetId": "source"}], tracks=[], settings={"fps": 30}),
        dict(sequenceId="unused", clips=[{"assetId": "other"}])])
    before = sequence_dependencies(project)
    changed = copy.deepcopy(project)
    changed["sequences"][0].update(revision=8, name="Renamed")
    changed["sequences"][2]["clips"].clear()
    assert sequence_dependencies(changed) == before
    changed["sequences"][1]["settings"]["fps"] = 24
    assert sequence_dependencies(changed) != before
    changed["sequences"][1]["clips"] = [{"sequenceId": "a"}]
    with pytest.raises(EditorSuiteError) as exc:
        sequence_dependencies(changed)
    assert exc.value.code == "SEQUENCE_CYCLE"


@pytest.mark.parametrize("depth", [8, 9])
def test_depth_limit_matches_renderer(depth):
    project = dict(activeSequenceId="root", clips=[{"sequenceId": "1"}], sequences=[
        dict(sequenceId=str(i), clips=[{"sequenceId": str(i+1)}] if i < depth else [])
        for i in range(1, depth+1)])
    if depth == 8:
        assert len(sequence_dependencies(project)) == 8
    else:
        with pytest.raises(EditorSuiteError) as exc:
            sequence_dependencies(project)
        assert exc.value.code == "SEQUENCE_CYCLE"
