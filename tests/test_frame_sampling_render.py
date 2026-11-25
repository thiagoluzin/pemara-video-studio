"""Identidade de quadros reais, separada das bordas continuas de edicao."""
from fractions import Fraction
import json
import os
from pathlib import Path
import numpy as np
import pytest

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe
from editor_core.composition_views import project_composition_members
from editor_core.frame_sampling import FrameSampleMap
from editor_core.frame_sampling import IndexedFrameSampleMap
from editor_core.frame_ordinals import FrameOrdinalIndex
from editor_core.render_graph import build_video_graph
from tests.test_composition_views import project
from tests.test_group_composition import run


def test_reversed_held_contributor_matches_last_decoded_frame(tmp_path):
    source = tmp_path/"numbered.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "nullsrc=s=32x32:r=20:d=8,geq=lum='N+16':cb=128:cr=128",
         "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(source)])
    spec = {"input": 0, "kind": "video", "sourceStart": 5, "duration": 2, "reverse": True}
    filters, label, _ = build_video_graph([spec], 32, 32, 20)
    raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-filter_complex", ";".join(filters),
               "-map", f"[{label}]", "-an", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"])
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 32*32*3//2)
    assert len(frames) == 40
    source_pts = (int(frames[-1, 0])-16)/20
    assert source_pts == 5
    p = project({"sourceStart": 2.1, "sourceEnd": 3.1, "duration": 1, "freeze": True})
    p["clips"][0]["reverse"] = True
    p["clips"][1]["timelineStart"] = 11.75
    p["clips"][1]["transitionIn"]["alignment"] = "center"
    samples = FrameSampleMap.from_clip(p["clips"][0], [Fraction(i, 20) for i in range(160)],
                                      source_time_base=Fraction(1, 1000), output_fps=20)
    view = next(v for v in project_composition_members(p, "g", frame_samples={"a": samples}).views if v.member_id == "a")
    assert view.held_contributor
    assert view.sampled_source_verified
    assert view.source_start == source_pts, (view.source_start, source_pts)
    fallback = next(v for v in project_composition_members(p, "g").views if v.member_id == "a")
    assert not fallback.sampled_source_verified


@pytest.mark.parametrize("input_rate,vfr,output_rate", [
    ("20", False, "20"), ("24", False, "30000/1001"),
    ("30000/1001", False, "24"), ("30", True, "20")])
@pytest.mark.parametrize("fields", [
    {}, {"reverse": True}, {"reverse": True, "speed": 2},
    {"reverse": True, "speed": .5},
    {"reverse": True, "speedRamp": [{"t": 0, "speed": .5}, {"t": .35, "speed": 2}]},
    {"freeze": True}])
def test_sample_identity_matches_every_native_frame_across_rates_and_vfr(tmp_path, request, input_rate, vfr, output_rate, fields):
    source = tmp_path/"identities.mkv"
    generator = f"nullsrc=s=32x32:r={input_rate}:d=2,geq=lum='N+16':cb=128:cr=128"
    if vfr:
        generator += ",setpts=(N+floor(N/3))/(30*TB)"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", generator,
         "-fps_mode", "passthrough", "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(source)])
    info = json.loads(run([resolve_ffprobe(), "-v", "error", "-select_streams", "v:0", "-show_frames",
                          "-show_streams", "-of", "json", str(source)]))
    tb = Fraction(info["streams"][0]["time_base"])
    pts = tuple(int(f["pts"])*tb for f in info["frames"])
    spec = {"input": 0, "kind": "video", "sourceStart": .113, "sourceEnd": 1.817,
            "duration": 1.704, **fields}
    fps = Fraction(output_rate)
    filters, label, _ = build_video_graph([spec], 32, 32, float(fps))
    raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-filter_complex", ";".join(filters),
               "-map", f"[{label}]", "-an", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"])
    native = np.frombuffer(raw, np.uint8).reshape(-1, 32*32*3//2)
    sample_map = FrameSampleMap.from_clip(spec, pts, source_time_base=tb, output_fps=float(fps))
    disk_index = FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index")
    request.addfinalizer(disk_index.close)
    indexed_map = IndexedFrameSampleMap.from_clip(spec, disk_index, output_fps=float(fps))
    verified = []
    for i, frame in enumerate(native):
        output = Fraction(i, 1)/Fraction(str(float(fps)))
        if output >= sample_map.output_duration:
            continue  # borda continua nao inclui o arredondamento final do container
        identity = int(frame[0])-16
        assert sample_map.source_at(output) == float(pts[identity]), (i, identity, spec, pts)
        assert indexed_map.source_at(output) == float(pts[identity]), (i, identity, spec, pts)
        verified.append({"output_frame": i, "source_identity": identity, "source_pts": str(pts[identity])})
    target = os.environ.get("PVS_SAMPLE_EVIDENCE")
    if target:
        directory = Path(target)
        directory.mkdir(parents=True, exist_ok=True)
        name = f"{input_rate.replace('/', '_')}_{int(vfr)}_{output_rate.replace('/', '_')}_{fields}"
        import hashlib
        name = hashlib.sha256(name.encode()).hexdigest()[:16]
        (directory/(name+".json")).write_text(json.dumps({"spec": spec,
            "input_rate": input_rate, "output_rate": output_rate, "vfr": vfr,
            "source_time_base": str(tb), "source_pts": [str(p) for p in pts],
            "native_frames": len(native), "verified_frames": verified,
            "outside_continuous_duration": len(native)-len(verified)}, indent=2), encoding="utf-8")
