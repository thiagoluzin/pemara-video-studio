"""Freeze deve conter somente o primeiro quadro aceito, mesmo com FPS distinto."""
import numpy as np
import math
import pytest

from app.bootstrap import resolve_ffmpeg
from editor_core.render_graph import build_video_graph
from editor_suite import ProjectCreate, ClipCreate, ClipPatch
from tests.test_group_composition import run, media_suite, worker_files, inspect, save_evidence


@pytest.mark.parametrize("input_fps,output_fps", [(20, 20), (60, 20), (30, 24), (24, 60)])
def test_freeze_has_one_source_identity_at_all_output_frames(tmp_path, input_fps, output_fps):
    source = tmp_path/"ids.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         f"nullsrc=s=32x32:r={input_fps}:d=2,geq=lum='N+16':cb=128:cr=128",
         "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(source)])
    spec = {"input": 0, "kind": "video", "sourceStart": .113, "duration": 1, "freeze": True}
    filters, label, _ = build_video_graph([spec], 32, 32, output_fps)
    raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-filter_complex", ";".join(filters),
               "-map", f"[{label}]", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"])
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 32*32*3//2)
    assert len(frames) == output_fps
    assert len(set(frames[:, 0])) == 1, sorted(set(frames[:, 0]))
    assert int(frames[0, 0])-16 == math.ceil(.113*input_fps)


def test_freeze_preview_and_export_preserve_first_frame_and_exact_duration(media_suite, tmp_path):  # noqa: F811
    suite, _ = media_suite
    source = tmp_path/"fps30.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "nullsrc=s=320x240:r=30:d=2,geq=lum='N+16':cb=128:cr=128",
         "-c:v", "ffv1", "-pix_fmt", "yuv420p", str(source)])
    first = np.frombuffer(run([resolve_ffmpeg(), "-v", "error", "-ss", "0.113", "-i", str(source),
        "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]), np.uint8).reshape(240, 320, 3)
    p = suite.create_project(ProjectCreate(name="Freeze cross FPS", width=320, height=240, fps=24))
    pid = p["projectId"]
    asset = suite.add_local_file(pid, source)["assetId"]
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"], track="video",
        assetId=asset, sourceStart=.113, sourceEnd=1.113))
    suite.patch_clip(pid, p["clips"][0]["clipId"], ClipPatch(expectedRevision=p["revision"], freeze=True))
    files = worker_files(suite, pid, tmp_path, "freeze_first_frame")
    evidence = {"scope": "actual export/preview workers; 30 FPS input, 24 FPS project, off-frame sourceStart"}
    for kind, path in files.items():
        stream, frames = inspect(path)
        assert len(frames) == 24
        assert float(stream["duration"]) == 1
        error = float(np.abs(frames.astype(float)-first.astype(float)).mean())
        assert error < 2, (kind, error)
        assert len({f.tobytes() for f in frames}) == 1
        evidence[kind] = {"frames": 24, "duration": 1, "rgb_mean_error": error}
    save_evidence("freeze_first_frame", files, evidence)
