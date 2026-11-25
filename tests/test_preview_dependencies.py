"""Identidade de trechos: prova de independência sem FFmpeg/Qt/decodificação."""
import copy
import json
from types import SimpleNamespace

import pytest

from editor_core.preview_cache import _packet_grid_duration, segment_plan
from editor_core.render import RenderMixin


@pytest.fixture()
def setup_plan(tmp_path, monkeypatch):
    import text_overlay
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source identity")
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font identity")
    monkeypatch.setattr(text_overlay, "default_font", lambda: str(font))
    monkeypatch.setattr("editor_core.preview_cache._source_grid_durations",
                        lambda *_: {"a": 9.6})

    class Suite:
        _stacked_clip_effects = staticmethod(RenderMixin._stacked_clip_effects)

        def _asset_local_path(self, project, aid):
            return source

        def _video_clips(self, project):
            return sorted((c for c in project["clips"] if c["track"] == "video"),
                          key=lambda c: c["timelineStart"])

    project = {"assets": [{"assetId": "a", "kind": "video", "fps": 25}],
               "tracks": [{"trackId": "v", "kind": "video", "index": 0}],
               "settings": {"fps": 25}, "clips": []}
    for i, (start, end) in enumerate(((0, 2), (2, 4.4), (4.4, 6.4), (6.4, 9.6))):
        project["clips"].append(dict(clipId=str(i), track="video", trackId="v", assetId="a",
                                     timelineStart=start, duration=end-start, sourceStart=start,
                                     speed=1, effects=[], fillFrame=False, volume=1))
    meta = dict(width=320, height=240, fps=25, duration=9.6, timeMap=[[0, 0]])
    return Suite(), project, meta


def plan(setup, project=None):
    suite, original, meta = setup
    return segment_plan(suite, original if project is None else project,
                        {"resolutionDivisor": 1}, meta)


def test_sync_lock_flag_does_not_invalidate_pixels_but_ripple_position_does(setup_plan):
    before = plan(setup_plan)
    project = copy.deepcopy(setup_plan[1])
    project["tracks"][0]["syncLock"] = True
    assert plan(setup_plan, project) == before
    project["clips"][1]["timelineStart"] = 1.2
    after = plan(setup_plan, project)
    assert [p["key"] for p in after] != [p["key"] for p in before]


def test_inherited_composition_invalidates_all_members_and_undo_restores_identity(setup_plan):
    project = copy.deepcopy(setup_plan[1])
    project["compositionGroups"] = [{"groupId": "g", "parent": {"effects": []},
                                     "sequence": {"settings": {"fps": 25}}}]
    for clip in project["clips"]:
        clip["compositionGroupIds"] = ["g"]
    before = plan(setup_plan, project)
    changed = copy.deepcopy(project)
    changed["compositionGroups"][0]["parent"]["effects"] = [{"type": "brightness", "value": .3}]
    assert all(a["key"] != b["key"] for a, b in zip(before, plan(setup_plan, changed), strict=True))
    assert plan(setup_plan, project) == before


@pytest.mark.parametrize("field", ["clips", "settings", "tracks", "grade", "submixes"])
def test_nested_content_invalidates_parent_and_undo_restores_identity(setup_plan, field):
    project = copy.deepcopy(setup_plan[1])
    original = copy.deepcopy(project["clips"])
    project["activeSequenceId"] = "root"
    project["clips"] = [dict(clipId="group", track="video", trackId="v", sequenceId="child",
        timelineStart=0, sourceStart=0, duration=9.6, speed=1)]
    project["sequences"] = [dict(sequenceId="child", clips=original, tracks=project["tracks"],
        settings=project["settings"], grade={}, submixes=[])]
    before = plan(setup_plan, project)
    changed = copy.deepcopy(project)
    child = changed["sequences"][0]
    if field == "clips":
        child["clips"].append(dict(clipId="text", track="text", timelineStart=0, duration=1, text="Changed"))
    elif field == "settings":
        child[field]["fps"] = 30
    elif field == "tracks":
        child[field][0]["volume"] = .5
    elif field == "grade":
        child[field] = {"brightness": .3}
    else:
        child[field] = [{"id": "master", "volume": .5}]
    assert all(a["key"] != b["key"] for a, b in zip(before, plan(setup_plan, changed), strict=True))
    project["revision"] = 99
    project["sequences"][0]["revision"] = 42
    assert plan(setup_plan, project) == before


@pytest.mark.parametrize("previous_version", [5, 13])
def test_audio_and_freeze_migrations_change_segment_and_composition_identity(setup_plan, monkeypatch, previous_version):
    import editor_core.preview_cache as cache
    current = plan(setup_plan)
    assert cache.CACHE_VERSION >= 14
    monkeypatch.setattr(cache, "CACHE_VERSION", previous_version)
    previous = plan(setup_plan)
    assert current[0]["base"] != previous[0]["base"]
    assert all(a["key"] != b["key"] for a, b in zip(current, previous, strict=True))


@pytest.mark.parametrize("case", ["ok", "no_audio", "audio_offset", "video_offset",
                                  "container_offset", "unsupported_container", "mp3", "44100",
                                  "he_aac", "vfr", "missing_timestamp", "warning", "failed", "timeout",
                                  "eac3"])
def test_input_seek_origin_proof_and_fallback(setup_plan, monkeypatch, case):
    from editor_core import preview_cache
    suite, project, _ = setup_plan
    suite.ffprobe = "ffprobe"
    suite._asset = lambda p, aid: p["assets"][0]
    probe = {"format": {"format_name": "matroska,webm", "start_time": "0"},
             "streams": [{"codec_type": "video", "codec_name": "hevc", "start_time": "0",
                          "avg_frame_rate": "24000/1001", "r_frame_rate": "24000/1001"},
                         {"codec_type": "audio", "codec_name": "aac", "start_time": "0",
                          "sample_rate": "48000", "profile": "LC"}]}
    if case == "no_audio":
        probe["streams"].pop()
    elif case in ("audio_offset", "video_offset"):
        probe["streams"][1 if case == "audio_offset" else 0]["start_time"] = "0.125"
    elif case == "container_offset":
        probe["format"]["start_time"] = "-1"
    elif case == "unsupported_container":
        probe["format"]["format_name"] = "avi"
    elif case == "mp3":
        probe["streams"][1]["codec_name"] = "mp3"
    elif case == "44100":
        probe["streams"][1]["sample_rate"] = "44100"
    elif case == "he_aac":
        probe["streams"][1]["profile"] = "HE-AAC"
    elif case == "eac3":
        probe["streams"][1]["codec_name"] = "eac3"
        probe["streams"][1]["profile"] = "Dolby Digital Plus + Dolby Atmos"
    elif case == "vfr":
        probe["streams"][0]["avg_frame_rate"] = "24000/1001"
        probe["streams"][0]["r_frame_rate"] = "25/1"
    elif case == "missing_timestamp":
        probe["streams"][0].pop("start_time")
    calls = []
    def probe_run(*args, **kwargs):
        calls.append(args)
        if case == "timeout":
            raise preview_cache.subprocess.TimeoutExpired("ffprobe", 3)
        return SimpleNamespace(stdout=json.dumps(probe).encode(),
                               stderr=b"warning" if case == "warning" else b"",
                               returncode=1 if case == "failed" else 0)
    monkeypatch.setattr(preview_cache.subprocess, "run", probe_run)
    assert preview_cache._preview_input_seeks(suite, project, 0) == {}
    assert not calls
    expected = {"1": 1.0, "2": 3.0, "3": 5.0} if case in ("ok", "no_audio", "eac3") else {}
    assert preview_cache._preview_input_seeks(suite, project, 25) == expected
    assert preview_cache._preview_input_seeks(suite, project, 25) == expected
    assert len(calls) == 1  # A prova usa identidade da mídia e não repete FFprobe por clipe.
    source = suite._asset_local_path(project, "a")
    source.write_bytes(b"replacement source")
    preview_cache._preview_input_seeks(suite, project, 25)
    assert len(calls) == 2


@pytest.mark.parametrize("field,value", [
    ("effects", [{"type": "brightness", "value": .2}]),
    ("effects", [{"type": "blur", "value": 2}, {"type": "contrast", "value": 1.3}]),
    ("fillFrame", True),
])
def test_spatial_video_changes_only_intersecting_segment_and_keeps_audio(setup_plan, field, value):
    _, project, _ = setup_plan
    original = copy.deepcopy(project)
    before = plan(setup_plan)
    project["clips"][2][field] = value
    frozen = copy.deepcopy(project)
    after = plan(setup_plan)
    assert [a["key"] == b["key"] for a, b in zip(before, after, strict=True)] == [True, False, True]
    assert before[0]["base"] == after[0]["base"]  # Mix de áudio idêntico.
    assert all(i["localVideo"] for i in after)
    assert project == frozen  # Identidade nunca modifica o projeto/histórico.
    assert [i["key"] for i in plan(setup_plan, original)] == [i["key"] for i in before]


@pytest.mark.parametrize("case", ["transition", "speed", "ramp", "reverse", "freeze", "overlap",
                                  "second_track", "off_frame", "source_fps", "unknown_effect",
                                  "temporal_adjustment", "offset_start"])
def test_unproven_graphs_keep_global_invalidation(setup_plan, case):
    _, project, _ = setup_plan
    c = project["clips"][1]
    if case == "transition":
        c["transitionIn"] = {"type": "fade", "duration": .2}
    elif case == "speed":
        c["speed"] = .5
    elif case == "ramp":
        c["speedRamp"] = [{"time": 0, "speed": 1}, {"time": 1, "speed": 2}]
    elif case in ("reverse", "freeze"):
        c[case] = True
    elif case == "overlap":
        c["timelineStart"] = 1
    elif case == "second_track":
        c["trackId"] = "v2"
    elif case == "off_frame":
        c["sourceStart"] = .123
    elif case == "source_fps":
        project["assets"][0]["fps"] = 29.97
    elif case == "unknown_effect":
        c["effects"] = [{"type": "future_temporal_filter"}]
    elif case == "temporal_adjustment":
        project["tracks"].append({"kind": "adjustment", "effects": [{"type": "motion_blur"}]})
    elif case == "offset_start":
        project["clips"][0]["timelineStart"] = .04
    before = plan(setup_plan)
    project["clips"][2]["effects"] = [{"type": "brightness", "value": .2}]
    after = plan(setup_plan)
    assert not any(i["localVideo"] for i in after)
    assert all(a["key"] != b["key"] for a, b in zip(before, after, strict=True))


@pytest.mark.parametrize("field,value", [("volume", .3), ("sourceStart", .04),
                                       ("duration", 1.8), ("timelineStart", 4.6),
                                       ("audioEffects", [{"type": "echo"}])])
def test_audio_trim_and_structure_remain_global(setup_plan, field, value):
    before = plan(setup_plan)
    setup_plan[1]["clips"][2][field] = value
    after = plan(setup_plan)
    assert all(a["key"] != b["key"] for a, b in zip(before, after, strict=True))
    assert before[0]["base"] != after[0]["base"]


def test_boundary_rebuilds_neighbor_as_frame_guard(setup_plan):
    before = plan(setup_plan)
    setup_plan[1]["clips"][1]["fillFrame"] = True  # 2 até 4,4 s.
    after = plan(setup_plan)
    assert [a["key"] == b["key"] for a, b in zip(before, after, strict=True)] == [False, False, True]


@pytest.mark.parametrize("case", ["cfr_b_frames", "vfr_gap", "repeated", "offset", "missing",
                                  "other_codec", "wrong_duration"])
def test_packet_grid_requires_actual_constant_frame_timestamps(case):
    probe = {"streams": [{"codec_name": "h264", "time_base": "1/12800"}],
             "packets": [{"pts": p, "duration": 512} for p in (0, 1024, 512, 1536)]}
    if case == "vfr_gap":
        probe["packets"][-1]["pts"] = 2048
    elif case == "repeated":
        probe["packets"][-1]["pts"] = 512
    elif case == "offset":
        for p in probe["packets"]:
            p["pts"] += 512
    elif case == "missing":
        probe["packets"][0].pop("pts")
    elif case == "other_codec":
        probe["streams"][0]["codec_name"] = "av1"
    elif case == "wrong_duration":
        probe["packets"][1]["duration"] = 1024
    assert _packet_grid_duration(probe, 25) == (.16 if case == "cfr_b_frames" else None)


def test_source_packet_proof_reuses_stat_identity_and_rechecks_replaced_file(tmp_path, monkeypatch):
    from editor_core.preview_cache import _source_grid_durations
    source = tmp_path / "source.mp4"
    source.write_bytes(b"before")
    suite = SimpleNamespace(ffprobe="ffprobe", _asset_local_path=lambda *_: source)
    project = {"assets": [{"assetId": "a", "kind": "video"}]}
    videos = [{"assetId": "a"}]
    calls = []
    probe = {"streams": [{"codec_name": "h264", "time_base": "1/25"}],
             "packets": [{"pts": i, "duration": 1} for i in range(4)]}

    def invoke(*args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=json.dumps(probe).encode(), stderr=b"")

    monkeypatch.setattr("editor_core.preview_cache.subprocess.run", invoke)
    assert _source_grid_durations(suite, project, videos, 25) == {"a": .16}
    assert _source_grid_durations(suite, project, videos, 25) == {"a": .16}
    assert len(calls) == 1
    source.write_bytes(b"replaced source")
    probe["packets"][-1]["pts"] = 5
    assert _source_grid_durations(suite, project, videos, 25) == {}
    assert len(calls) == 2


@pytest.mark.parametrize("field,value", [("speed", "bad"), ("duration", float("nan")),
                                       ("sourceStart", 9), ("timelineStart", -1)])
def test_invalid_or_truncated_clip_cannot_use_local_identity(setup_plan, field, value):
    setup_plan[1]["clips"][2][field] = value
    assert not any(i["localVideo"] for i in plan(setup_plan))


def test_fractional_frame_cut_with_ffmpeg_rounding_keeps_global_identity(setup_plan):
    _, project, meta = setup_plan
    meta["fps"] = project["assets"][0]["fps"] = 60
    project["clips"][1]["sourceStart"] = 1 / 60
    assert not any(i["localVideo"] for i in plan(setup_plan))
