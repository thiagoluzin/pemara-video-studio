"""Consulta real limitada, PTS fracionarios/VFR, cache e encerramento de processos."""
from fractions import Fraction
import json
import threading

import pytest

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe
from editor_core.frame_index import BoundedFrameProbe, FrameProbeError, FrameProbeLimits
from editor_core.frame_sampling import FrameSampleMap
from tests.test_group_composition import run


@pytest.fixture
def source(tmp_path):
    path = tmp_path/"source with spaces.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "testsrc2=s=32x32:r=30000/1001:d=6", "-c:v", "ffv1", str(path)])
    return path


def full_pts(path):
    info = json.loads(run([resolve_ffprobe(), "-v", "error", "-select_streams", "v:0",
        "-show_frames", "-show_streams", "-of", "json", str(path)]))
    tb = Fraction(info["streams"][0]["time_base"])
    return tuple(int(f["pts"])*tb for f in info["frames"])


@pytest.mark.parametrize("start,end", [(".113", ".5"), ("3.123", "3.6"), ("5.81", "6.1")])
def test_bounded_window_matches_full_decode_fractional_pts(source, start, end):
    probe = BoundedFrameProbe(resolve_ffprobe())
    window = probe.read(source, start, end)
    assert window.pts == tuple(p for p in full_pts(source) if Fraction(start) <= p < Fraction(end)), window
    assert window.scanned_frames <= probe.limits.frames
    assert window.probe_output_bytes <= probe.limits.bytes


def test_bounded_vfr_window_matches_full_decode_and_freeze_sample(tmp_path):
    path = tmp_path/"vfr.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=s=32x32:r=30:d=3,setpts=(N+floor(N/3))/(30*TB)",
        "-fps_mode", "passthrough", "-c:v", "ffv1", str(path)])
    window = BoundedFrameProbe(resolve_ffprobe()).read(path, .113, .6)
    assert window.pts == tuple(p for p in full_pts(path) if Fraction(".113") <= p < Fraction(".6"))
    sample = FrameSampleMap.from_clip({"sourceStart": .113, "duration": 60, "freeze": True}, window.pts,
        source_time_base=window.time_base, output_fps=20)
    assert sample.source_at(59) == float(window.pts[0])


def test_cache_is_bounded_and_source_change_invalidates_it(source):
    probe = BoundedFrameProbe(resolve_ffprobe(), FrameProbeLimits(cache_entries=2))
    first = probe.read(source, 0, .3)
    assert probe.read(source, 0, .3) is first
    source.touch()
    changed = probe.read(source, 0, .3)
    assert changed is not first
    assert changed.source_fingerprint != first.source_fingerprint
    probe.read(source, 1, 1.3)
    probe.read(source, 2, 2.3)
    assert len(probe._cache) == 2


@pytest.mark.parametrize("limits,error", [(FrameProbeLimits(frames=1), "quadros"),
    (FrameProbeLimits(bytes=1), "bytes"), (FrameProbeLimits(line_bytes=1), "bytes"),
    (FrameProbeLimits(packets=1), "pacotes")])
def test_exceeded_limits_kill_actual_probe_and_do_not_cache_partial_result(source, monkeypatch, limits, error):
    import editor_core.frame_index as module
    create = module.subprocess.Popen
    processes = []
    def tracked(*args, **kwargs):
        proc = create(*args, **kwargs)
        processes.append(proc)
        return proc
    monkeypatch.setattr(module.subprocess, "Popen", tracked)
    probe = BoundedFrameProbe(resolve_ffprobe(), limits)
    with pytest.raises(FrameProbeError, match=error):
        probe.read(source, 0, 1)
    assert not probe._cache
    assert processes and all(p.poll() is not None for p in processes)


def test_cancelled_request_does_not_start_process_or_return_cached_result(source):
    probe = BoundedFrameProbe(resolve_ffprobe())
    probe.read(source, 0, .3)
    event = threading.Event()
    event.set()
    with pytest.raises(FrameProbeError, match="cancelada"):
        probe.read(source, 0, .3, cancelled=event)


def test_large_window_is_rejected_before_decode(source):
    with pytest.raises(ValueError, match="limite"):
        BoundedFrameProbe(resolve_ffprobe()).read(source, 0, 3600)


def test_nonzero_origin_is_explicit_and_matches_normalized_decoder_clock(tmp_path):
    path = tmp_path/"offset.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=s=32x32:r=30:d=2", "-fps_mode", "passthrough", "-c:v", "ffv1", "-output_ts_offset", "5", str(path)])
    probe = BoundedFrameProbe(resolve_ffprobe())
    with pytest.raises(FrameProbeError, match="Origem"):
        probe.read(path, .113, .6, source_origin=0)
    window = probe.read(path, .113, .6, source_origin=5)
    assert probe.read(path, .113, .6).pts == window.pts
    assert window.pts == tuple(p-5 for p in full_pts(path) if Fraction(".113") <= p-5 < Fraction(".6"))


def test_trim_rounding_can_select_observed_preroll_frame(source):
    window = BoundedFrameProbe(resolve_ffprobe()).read(source, .1333, .5)
    assert window.preroll_pts == (Fraction(".133"),)
    sample = FrameSampleMap.from_clip({"sourceStart": .1333, "duration": 1, "freeze": True}, window.decoder_pts,
        source_time_base=window.time_base, output_fps=20)
    assert sample.source_at(0) == .133


def test_gop_preroll_and_b_frames_match_full_decode(tmp_path):
    path = tmp_path/"h264.mp4"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=32x32:r=30:d=6",
        "-c:v", "libx264", "-g", "60", "-bf", "3", "-threads", "1", str(path)])
    window = BoundedFrameProbe(resolve_ffprobe()).read(path, 3.123, 3.6)
    assert window.pts == tuple(p for p in full_pts(path) if Fraction("3.123") <= p < Fraction("3.6"))


def test_cancel_after_native_process_start_closes_it(source, monkeypatch):
    import editor_core.frame_index as module
    create = module.subprocess.Popen
    event, processes = threading.Event(), []
    def start_and_cancel(*args, **kwargs):
        proc = create(*args, **kwargs)
        processes.append(proc)
        event.set()
        return proc
    monkeypatch.setattr(module.subprocess, "Popen", start_and_cancel)
    probe = BoundedFrameProbe(resolve_ffprobe())
    with pytest.raises(FrameProbeError, match="cancelada"):
        probe.read(source, 0, 1, cancelled=event)
    assert processes and all(p.poll() is not None for p in processes)
    assert not probe._cache


def test_source_modified_during_query_does_not_cache_stale_window(source, monkeypatch):
    import editor_core.frame_index as module
    fingerprint = module._fingerprint
    calls = 0
    def change_on_second_call(path):
        nonlocal calls
        calls += 1
        if calls == 2:
            path.touch()
        return fingerprint(path)
    monkeypatch.setattr(module, "_fingerprint", change_on_second_call)
    probe = BoundedFrameProbe(resolve_ffprobe())
    with pytest.raises(FrameProbeError, match="mudou"):
        probe.read(source, 0, 1)
    assert not probe._cache


def test_corrupt_source_is_not_cached_as_an_empty_window(tmp_path):
    source = tmp_path/"bad.mkv"
    source.write_bytes(b"not a video")
    probe = BoundedFrameProbe(resolve_ffprobe())
    with pytest.raises(FrameProbeError):
        probe.read(source, 0, 1)
    assert not probe._cache


def test_timeout_closes_native_probe_and_does_not_cache(source, monkeypatch):
    import editor_core.frame_index as module
    create, processes = module.subprocess.Popen, []
    def tracked(*args, **kwargs):
        proc = create(*args, **kwargs)
        processes.append(proc)
        return proc
    monkeypatch.setattr(module.subprocess, "Popen", tracked)
    probe = BoundedFrameProbe(resolve_ffprobe(), FrameProbeLimits(timeout_seconds=1e-8))
    with pytest.raises(FrameProbeError, match="tempo limite"):
        probe.read(source, 0, 1)
    assert processes and all(p.poll() is not None for p in processes)
    assert not probe._cache
