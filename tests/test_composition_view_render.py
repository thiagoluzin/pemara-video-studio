"""Prototipo isolado: fronteira viva + janela do pai, sem ativacao de UI."""
import copy
import uuid

import numpy as np

from app.bootstrap import resolve_ffmpeg
from editor_suite import ClipCreate, ClipPatch, SequenceNest
from editor_core.composition_views import project_composition_members
from tests.test_group_composition import media_suite, run, seed, worker_files, inspect, pcm, save_evidence  # noqa: F401


def _rgb_error(actual, expected, count):
    """Invariantes temporais/áudio rigorosos; devolve o erro RGB médio."""
    video, frames = inspect(actual)
    _, reference = inspect(expected)
    assert len(frames) == len(reference) == count
    assert float(video["duration"]) == count/20
    a, b = pcm(actual), pcm(expected)
    assert len(a) == len(b)
    assert float(np.sqrt(np.mean((a-b)**2))) < .001
    return float(np.abs(frames.astype(float)-reference.astype(float)).mean())


def mapped_prototype(suite, pid):
    """Somente para o ensaio; NAO valida o comando publico de Achatar."""
    p = suite._load_project(pid)
    parent = copy.deepcopy(p["clips"][0])
    child = next(s for s in p["sequences"] if s["sequenceId"] == parent["sequenceId"])
    members = suite._composed_sequence_clips(child)
    original = [(c["assetId"], c["sourceStart"], c["sourceEnd"]) for c in members]
    gid = uuid.uuid4().hex
    for c in members:
        c["timelineStart"] += parent["timelineStart"]
        c["compositionGroupIds"] = [*(c.get("compositionGroupIds") or []), gid]
        c["clipId"] = uuid.uuid4().hex
    p["clips"] = members
    p["compositionGroups"] = [{"groupId": gid, "timelineOrigin": parent["timelineStart"],
        "windowMode": "mapped", "parent": parent,
        "sequence": {k: copy.deepcopy(v) for k, v in child.items() if k not in ("clips", "sequenceId", "name")}}]
    p["sequences"] = [s for s in p["sequences"] if s["sequenceId"] != child["sequenceId"]]
    suite._save_project(p)
    loaded = suite.get_project(pid)
    assert [(c["assetId"], c["sourceStart"], c["sourceEnd"]) for c in loaded["clips"]] == original
    assert "clips" not in loaded["compositionGroups"][0]["sequence"]
    return project_composition_members(loaded, gid)


def test_mapped_live_composition_crop_reverse_ramp_freeze_against_independent_boundary(media_suite, tmp_path):  # noqa: F811
    suite, source = media_suite
    boundary = tmp_path/"fade.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-i", str(source),
        "-filter_complex", "[0:v]settb=1/20[v0];[1:v]settb=1/20[v1];"
        "[v0][v1]xfade=transition=fade:duration=0.5:offset=1.5[v];"
        "[0:a]atrim=duration=2,asetpts=PTS-STARTPTS[a0];"
        "[1:a]atrim=duration=2,asetpts=PTS-STARTPTS[a1];"
        "[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[a]", "-map", "[v]", "-map", "[a]",
        "-c:v", "ffv1", "-pix_fmt", "yuv420p", "-c:a", "pcm_f32le", "-t", "3.5", str(boundary)])
    center = tmp_path/"center.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-i", str(source),
        "-filter_complex", "[0:v]settb=1/20,tpad=stop_mode=clone:stop_duration=0.25[v0];"
        "[1:v]settb=1/20[v1];[v0][v1]xfade=transition=fade:duration=0.5:offset=1.75[v];"
        "[0:a]apad,atrim=duration=2.25,asetpts=PTS-STARTPTS[a0];"
        "[1:a]atrim=duration=2,asetpts=PTS-STARTPTS[a1];"
        "[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[a]", "-map", "[v]", "-map", "[a]",
        "-c:v", "ffv1", "-pix_fmt", "yuv420p", "-c:a", "pcm_f32le", "-t", "3.75", str(center)])
    states = [
        ("crop_fade", {"sourceStart": 1.75, "sourceEnd": 3}, 25),
        ("reverse", {"sourceStart": 0, "sourceEnd": 3.5, "reverse": True}, 70),
        ("ramp_fade", {"sourceStart": 1.75, "sourceEnd": 3.5,
                       "speedRamp": [{"t": 0, "speed": 1}, {"t": .25, "speed": 2}]}, 20),
        ("freeze_fade", {"sourceStart": 1.75, "sourceEnd": 3.75, "freeze": True}, 40),
        ("center_freeze_hold", {"sourceStart": 2.1, "sourceEnd": 3.1, "freeze": True}, 20),
        ("center_crop_hold", {"sourceStart": 2.05, "sourceEnd": 2.2}, 3)]
    for name, fields, count in states:
        pid, _ = seed(suite, source, "Mapped "+name)
        p = suite.get_project(pid)
        p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video", assetId=p["clips"][0]["assetId"],
            sourceStart=0, sourceEnd=2, timelineStart=2, transitionIn={"type": "fade", "duration": .5,
                "alignment": "center" if name.startswith("center_") else "end"}))
        p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[c["clipId"] for c in p["clips"]]))
        reference, ref_id = seed(suite, center if name.startswith("center_") else boundary, "Independent "+name)
        parent_fields = {**fields, "effects": [{"type": "brightness", "value": .3}], "volume": .6,
            "keyframes": {"volume": [{"t": 0, "v": .2}, {"t": 2, "v": .8}]}}
        for project_id, clip_id in ((pid, p["clips"][0]["clipId"]), (reference, ref_id)):
            suite.patch_clip(project_id, clip_id, ClipPatch(expectedRevision=suite.get_project(project_id)["revision"], **parent_fields))
        projection = mapped_prototype(suite, pid)
        assert abs(projection.output_end-projection.output_start-count/20) < 1e-6
        assert projection.views
        if name.startswith("center_"):
            assert len({v.member_id for v in projection.views}) == 2
            assert any(v.held_contributor for v in projection.views)
        actual = worker_files(suite, pid, tmp_path, "mapped_"+name)
        expected = worker_files(suite, reference, tmp_path, "reference_"+name)

        # Oráculo: o custo RGB da FONTE VIRTUAL é medido no próprio estado,
        # com a mesma janela/relógio e sem o efeito de brilho. A fronteira
        # FFV1 independente permanece yuv420p: forçá-la a RGBA->709 ainda
        # deixa ~2.7 em crop_fade e exigiria duplicar o grafo de produção
        # (oráculo tautológico). Comparamos o acréscimo do efeito ao baseline.
        without = suite._load_project(pid)
        without["compositionGroups"][0]["parent"]["effects"] = []
        suite._save_project(without)
        suite.patch_clip(reference, ref_id, ClipPatch(
            expectedRevision=suite.get_project(reference)["revision"], effects=[]))
        base_actual = worker_files(suite, pid, tmp_path, "mapped_base_"+name)
        base_expected = worker_files(suite, reference, tmp_path, "reference_base_"+name)

        values = {"scope": "isolated mapped group context/views; public Flatten and UI not activated",
                  "views": len(projection.views), "oracle": "virtual-source baseline + effect margin"}
        for kind, path in actual.items():
            difference = _rgb_error(path, expected[kind], count)
            baseline = _rgb_error(base_actual[kind], base_expected[kind], count)
            assert baseline < 2.0, (name, kind, 'baseline', baseline)
            assert difference < baseline + 2.0, (name, kind, difference, baseline)
            values[kind] = {"frames": count, "rgb_mean_error": difference,
                            "rgb_baseline": baseline, "pcm_rms_checked": True}
        save_evidence("mapped_"+name, actual, values)


def test_synthetic_group_views_do_not_consume_user_depth_in_real_renderer(media_suite, tmp_path):  # noqa: F811
    suite, source = media_suite
    pid, _ = seed(suite, source, "Nine inherited boundaries")
    p = suite._load_project(pid)
    metadata = {"tracks": copy.deepcopy(p["tracks"]), "settings": copy.deepcopy(p["settings"])}
    groups = []
    for level in range(9):
        group = {"groupId": f"group{level}", "timelineOrigin": 0, "windowMode": "mapped",
            "parent": {"track": "video", "trackId": p["clips"][0]["trackId"],
                "sourceStart": 0, "sourceEnd": 2, "duration": 2, "reverse": True,
                "speed": 2 if level == 8 else 1, "volume": 1, "audioLinked": True}, "sequence": metadata}
        groups.append(group)
        metadata = {"tracks": copy.deepcopy(p["tracks"]), "settings": copy.deepcopy(p["settings"]),
                    "compositionGroups": [group]}
    p["clips"][0]["compositionGroupIds"] = [g["groupId"] for g in groups]
    p["compositionGroups"] = [groups[-1]]
    suite._save_project(p)
    projection = project_composition_members(suite.get_project(pid), "group8")
    assert len(projection.views) == 1 and projection.output_end == 1
    assert projection.views[0].member_id == p["clips"][0]["clipId"]
    reference, ref_id = seed(suite, source, "Independent reverse x2")
    suite.patch_clip(reference, ref_id, ClipPatch(expectedRevision=suite.get_project(reference)["revision"], reverse=True, speed=2))
    actual = worker_files(suite, pid, tmp_path, "nine_groups")
    expected = worker_files(suite, reference, tmp_path, "reference_nine_groups")
    values = {"scope": "Nine synthetic inherited groups; public Flatten/gestures not activated"}
    for kind, path in actual.items():
        video, frames = inspect(path)
        _, baseline = inspect(expected[kind])
        assert len(frames) == len(baseline) == 20 and float(video["duration"]) == 1
        diff = float(np.abs(frames.astype(float)-baseline.astype(float)).mean())
        assert diff < 2
        a, b = pcm(path), pcm(expected[kind])
        assert len(a) == len(b)
        error = float(np.sqrt(np.mean((a-b)**2)))
        assert error < .001
        values[kind] = {"frames": 20, "rgb_mean_error": diff, "pcm_rms_error": error}
    save_evidence("mapped_nine_groups", actual, values)
