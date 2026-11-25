"""PTS integrais reais, pagina pequena, EOF e falhas sem publicar parcial."""
from fractions import Fraction
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import threading

import numpy as np
import pytest

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe
from editor_core.frame_index import FrameProbeError
from editor_core.frame_ordinals import FrameOrdinalIndex
from editor_core.frame_sampling import IndexedFrameSampleMap
from editor_core.render_graph import build_video_graph
from tests.test_group_composition import run


@pytest.fixture
def source(tmp_path):
    target = tmp_path / "long-vfr.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "nullsrc=s=16x16:r=60:d=60,geq=lum='mod(N,200)+16':cb=128:cr=128,setpts=(N+floor(N/3))/(60*TB)",
         "-fps_mode", "passthrough", "-c:v", "ffv1", str(target)])
    return target


def full_pts(source):
    probe = json.loads(run([resolve_ffprobe(), "-v", "error", "-select_streams", "v:0",
                           "-show_frames", "-show_streams", "-show_format", "-of", "json", str(source)]))
    tb = Fraction(probe["streams"][0]["time_base"])
    origin = Fraction(probe["format"]["start_time"])
    return tuple(int(row["pts"]) * tb - origin for row in probe["frames"])


def test_real_full_scan_and_paging_beyond_window_limits(source, tmp_path):
    expected = full_pts(source)
    progress = []
    with FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index", progress=progress.append) as index:
        assert index.count == len(expected) == 3600
        assert progress and all(b > a for a, b in zip(progress, progress[1:], strict=False))
        for ordinal in range(0, index.count, 127):
            assert index.pts_at(ordinal) == expected[ordinal]
            assert index.lower_bound(expected[ordinal]) == ordinal
            assert index.lower_bound(expected[ordinal] + Fraction(1, 1000000)) == ordinal + 1
        assert index.pts_at(index.count - 1) == expected[-1]
        assert index.lower_bound(expected[-1] + 1) == index.count
        assert len(index._pages) <= index.CACHE_PAGES
        assert sum(len(p) for p in index._pages.values()) <= index.PAGE_SIZE * index.CACHE_PAGES
        spec = {"sourceStart": .113, "duration": 71.5, "reverse": True}
        sampler = IndexedFrameSampleMap.from_clip(spec, index, output_fps=24)
        filters, label, _ = build_video_graph([{**spec, "input": 0, "kind": "video"}], 16, 16, 24)
        raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-filter_complex", ";".join(filters),
                   "-map", f"[{label}]", "-an", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"])
        native = np.frombuffer(raw, np.uint8).reshape(-1, 16 * 16 * 3 // 2)
        verified = 0
        for frame_number, frame in enumerate(native):
            output = Fraction(frame_number, 24)
            if output >= sampler.output_duration:
                continue
            ordinal = sampler.source_ordinal_at(output)
            assert expected[ordinal] == sampler.source_pts_at(output)
            assert int(frame[0]) == ordinal % 200 + 16, (frame_number, ordinal)
            verified += 1
        assert verified > 1700
        assert len(index._pages) <= index.CACHE_PAGES
        evidence = os.environ.get("PVS_SAMPLE_EVIDENCE")
        if evidence:
            target = Path(evidence)
            target.mkdir(parents=True, exist_ok=True)
            (target / "long_vfr_ordinals.json").write_text(json.dumps({
                "source_frames": index.count, "source_pts_match_full_ffprobe": True,
                "source_time_base": str(index.time_base), "source_origin": str(index.origin),
                "spec": spec, "output_fps": 24, "native_frames": len(native),
                "verified_frames": verified, "identity_encoding": "Y=16+ordinal%200",
                "cache_pages": len(index._pages), "cache_page_limit": index.CACHE_PAGES,
                "cached_pts": sum(len(p) for p in index._pages.values()),
                "cached_pts_limit": index.CACHE_PAGES * index.PAGE_SIZE,
                "limits": "Synthetic 16x16 VFR; bounded Python pages, not measured process/decoder RAM, native 4K/HDR or 60GB proof."
            }, indent=2), encoding="utf-8")
        assert sampler.source_at(sampler.output_duration - .001) >= float(expected[sampler.first_ordinal])
        with pytest.raises(ValueError):
            sampler.source_at(sampler.output_duration)
        with pytest.raises(ValueError):
            index.pts_at(-1)
        with pytest.raises(ValueError):
            index.pts_at(index.count)
    with pytest.raises(FrameProbeError, match="fechado"):
        index.pts_at(0)


def test_complete_index_reused_without_new_decoder_and_source_change_rejected(source, tmp_path):
    with FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index") as first:
        path = first.path
        with FrameOrdinalIndex.build("missing-ffprobe-must-not-launch", source, tmp_path / "index") as reused:
            assert reused.path == path and reused.count == first.count
        source.touch()
        with pytest.raises(FrameProbeError, match="fonte"):
            first.pts_at(0)
        with pytest.raises(FrameProbeError, match="fonte"):
            first.lower_bound(Fraction(0))
    with FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index") as changed:
        assert changed.path != path
        assert changed.count == 3600


def test_cancel_during_real_scan_closes_process_and_does_not_publish(source, tmp_path, monkeypatch):
    from editor_core import frame_index
    processes = []
    original = frame_index.subprocess.Popen

    def capture(*args, **kwargs):
        process = original(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(frame_index.subprocess, "Popen", capture)
    cancelled = threading.Event()
    directory = tmp_path / "index"
    with pytest.raises(FrameProbeError, match="cancelada"):
        FrameOrdinalIndex.build(resolve_ffprobe(), source, directory, cancelled=cancelled,
                                progress=lambda count: cancelled.set())
    assert len(processes) == 2 and all(p.poll() is not None for p in processes)
    assert not list(directory.iterdir())


def test_source_change_during_real_scan_cannot_publish(source, tmp_path):
    directory = tmp_path / "index"
    with pytest.raises(FrameProbeError, match="fonte"):
        FrameOrdinalIndex.build(resolve_ffprobe(), source, directory,
                                progress=lambda count: source.touch())
    assert not list(directory.iterdir())


def test_timeout_cannot_publish_index(source, tmp_path):
    directory = tmp_path / "index"
    with pytest.raises(FrameProbeError, match="tempo limite"):
        FrameOrdinalIndex.build(resolve_ffprobe(), source, directory, timeout_seconds=1e-8)
    assert not list(directory.iterdir())


def test_partial_cache_is_rebuilt_from_real_source(source, tmp_path):
    directory = tmp_path / "index"
    with FrameOrdinalIndex.build(resolve_ffprobe(), source, directory) as first:
        path = first.path
    with closing(sqlite3.connect(path)) as db:
        db.execute("DELETE FROM metadata")
        db.execute("DELETE FROM frames WHERE ordinal>2")
        db.commit()
    with FrameOrdinalIndex.build(resolve_ffprobe(), source, directory) as rebuilt:
        assert rebuilt.count == 3600 and rebuilt.path == path
        assert rebuilt.pts_at(3599) == full_pts(source)[-1]


def test_origin_and_freeze_last_real_frame(tmp_path):
    source = tmp_path / "offset.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "nullsrc=s=16x16:r=24:d=1", "-c:v", "ffv1", "-output_ts_offset", "5", str(source)])
    expected = full_pts(source)
    with FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index") as index:
        assert index.origin == 5
        assert [index.pts_at(i) for i in range(index.count)] == list(expected)
        sampler = IndexedFrameSampleMap.from_clip({"sourceStart": .958, "duration": 60,
                                                   "freeze": True, "reverse": True}, index, output_fps=60)
        assert sampler.source_at(0) == sampler.source_at(59.99) == float(expected[-1])
        with pytest.raises(ValueError):
            IndexedFrameSampleMap.from_clip({"sourceStart": 10, "duration": 1}, index, output_fps=24)
        with pytest.raises(ValueError, match="contribuintes"):
            IndexedFrameSampleMap.from_clip({"duration": 1, "timeInterpolation": "flow"}, index, output_fps=24)


def test_h264_b_frames_keep_presentation_ordinals_and_reverse_pixels(tmp_path):
    source = tmp_path / "b-frames.mp4"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
         "testsrc2=s=32x32:r=30:d=3",
         "-c:v", "libx264", "-qp", "18", "-g", "60", "-bf", "3",
         "-x264-params", "b-adapt=0:scenecut=0:min-keyint=60", str(source)])
    expected = full_pts(source)
    types = json.loads(run([resolve_ffprobe(), "-v", "error", "-select_streams", "v:0",
                           "-show_entries", "frame=pict_type", "-of", "json", str(source)]))
    assert any(row["pict_type"] == "B" for row in types["frames"])
    source_raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-an",
                      "-pix_fmt", "yuv420p", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"])
    source_frames = np.frombuffer(source_raw, np.uint8).reshape(-1, 32 * 32 * 3 // 2)
    with FrameOrdinalIndex.build(resolve_ffprobe(), source, tmp_path / "index") as index:
        assert index.count == 90
        assert [index.pts_at(i) for i in range(index.count)] == list(expected)
        spec = {"input": 0, "kind": "video", "sourceStart": .113, "duration": 2.4,
                "reverse": True, "speed": .5}
        sampler = IndexedFrameSampleMap.from_clip(spec, index, output_fps=24)
        filters, label, _ = build_video_graph([spec], 32, 32, 24)
        raw = run([resolve_ffmpeg(), "-v", "error", "-i", str(source), "-filter_complex", ";".join(filters),
                   "-map", f"[{label}]", "-an", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"])
        frames = np.frombuffer(raw, np.uint8).reshape(-1, 32 * 32 * 3 // 2)
        verified = 0
        for number, frame in enumerate(frames):
            output = Fraction(number, 24)
            if output >= sampler.output_duration:
                continue
            ordinal = sampler.source_ordinal_at(output)
            assert expected[ordinal] == sampler.source_pts_at(output)
            assert float(expected[ordinal]) == sampler.source_at(output)
            assert np.array_equal(frame, source_frames[ordinal]), (number, ordinal)
            verified += 1
        assert verified > 100
