"""Trechos reais: invalidação, emendas A/V, corrupção, cancelamento e decoder Qt."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite
from desktop.controllers.player_controller import PlayerController
from desktop.controllers.timeline_controller import TimelineController
from editor_core.preview_cache import eligible, prune_segments, segment_plan
from editor_suite import ClipCreate, ClipPatch, GradePatch, PreviewCreate, ProjectCreate, ProjectPatch


def run(args):
    result = subprocess.run(args, check=True, capture_output=True, timeout=90)
    # FFmpeg pode retornar 0 mesmo recuperando quadros corrompidos. Todos os
    # comandos desta suíte usam -v error: stderr não vazio reprova o arquivo.
    assert not result.stderr.strip(), result.stderr[-4000:]
    return result


def wait(predicate, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        # Deixa os workers Python/FFmpeg progredirem entre os eventos Qt;
        # QTest.qWait neste loop pode reter o GIL e distorcer a espera.
        QGuiApplication.processEvents()
        time.sleep(.01)
    assert predicate(), "Prazo de render/decoder excedido"


@pytest.fixture()
def project(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    ff = resolve_ffmpeg()
    # Movimento detecta quadros repetidos/perdidos; frequências diferentes em
    # cada canal detectam emendas, canal trocado ou drift na concatenação.
    run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
         "testsrc2=size=320x240:rate=25:duration=9.6", "-f", "lavfi", "-i",
         "aevalsrc=0.1*sin(2*PI*437*t)|0.1*sin(2*PI*883*t):s=48000:d=9.6",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
         str(tmp_path / "base.mp4")])
    suite = create_suite(tmp_path / "editor_suite")
    pid = suite.create_project(ProjectCreate(name="Trechos", width=320, height=240, fps=25))["projectId"]
    asset = suite.add_local_file(pid, tmp_path / "base.mp4")
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                  track="video", assetId=asset["assetId"], timelineStart=0))
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                  track="caption", text="ANTES", timelineStart=4.6, duration=1))
    try:
        yield app, suite, pid, ff, tmp_path
    finally:
        shutdown_suite(suite)


def render(suite, pid, *, segmented=True, rebuild=False, divisor=1):
    revision = suite.get_project(pid)["revision"]
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=revision, resolutionDivisor=divisor,
                                              segmentCache=segmented, rebuildCache=rebuild,
                                              sourceKey=os.urandom(16).hex()))
    wait(lambda: suite.get_job(job["jobId"])["status"] in ("completed", "failed", "canceled"))
    result = suite.get_job(job["jobId"])
    assert result["status"] == "completed", result
    meta = result["result"]["preview"]
    return suite._preview_dir(pid) / meta["filename"], meta


def compare_media(ff, actual, expected, expected_frames=240, *, check_audio=True, size=(320, 240)):
    width, height = size
    def video(path):
        raw = run([ff, "-v", "error", "-i", str(path), "-an", "-pix_fmt", "rgb24",
                   "-f", "rawvideo", "pipe:1"]).stdout
        return np.frombuffer(raw, dtype=np.uint8).reshape(-1, height, width, 3)
    a, b = video(actual), video(expected)
    assert a.shape == b.shape == (expected_frames, height, width, 3)
    # Todos os quadros, incluindo os dois lados de cada emenda e da legenda.
    errors = np.abs(a.astype(np.int16) - b.astype(np.int16)).mean(axis=(1, 2, 3))
    assert errors.max() < 8, errors
    if not check_audio:
        return
    def audio(path):
        raw = run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", "48000",
                   "-f", "f32le", "pipe:1"]).stdout
        return np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
    a, b = audio(actual), audio(expected)
    assert abs(len(a) - len(b)) <= 1024  # Último frame AAC pode incluir padding.
    for center in (1, 3.999, 4.001, 5, 7.999, 8.001, 9):
        if center + .05 > min(len(a), len(b)) / 48000:
            continue
        start = int((center - .05) * 48000)
        for channel in (0, 1):
            x, y = a[start:start + 4800, channel], b[start:start + 4800, channel]
            assert np.corrcoef(x, y)[0, 1] > .98, (center, channel)
            assert abs(np.sqrt(np.mean(x*x)) - np.sqrt(np.mean(y*y))) < .01


@pytest.mark.parametrize("route", ["linked", "gapped", "music"])
def test_render_options_survive_audio_routing(project, route):
    _, suite, pid, ff, folder = project
    p = suite.get_project(pid)
    aid = p["assets"][0]["assetId"]
    if route == "music":
        music = folder / "music.m4a"
        run([ff, "-v", "error", "-y", "-i", str(folder / "base.mp4"), "-vn", "-c:a", "copy", str(music)])
        aid = suite.add_local_file(pid, music)["assetId"]
        p = suite.get_project(pid)
    if route != "linked":
        suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], assetId=aid,
                       track="music" if route == "music" else "video",
                       timelineStart=9.6, sourceEnd=9.6, audioLinked=route == "music"))
    work = folder / "encoding-options"
    work.mkdir()
    spec = {"resolutionDivisor": 1, "audioBitrateKbps": 256, "crf": 17,
            "preset": "ultrafast", "maxBitrateKbps": 2000}
    command, _ = suite._render_command(suite.get_project(pid), folder / "out.mp4",
        profile="quality", encoder="cpu", work_dir=work, spec=spec)
    for option, value in {"-b:a": "256k", "-crf": "17", "-preset": "ultrafast", "-maxrate": "2000k"}.items():
        assert command[command.index(option)+1] == value
    assert spec["audioBitrateKbps"] == 256


@pytest.mark.parametrize("divisor,window", [(1, None), (4, None), (1, (4, 8))])
@pytest.mark.parametrize("audio_kind", ["tone", "noise"])
def test_input_seek_preserves_every_decoded_frame_and_audio_sample(project, divisor, window, audio_kind):
    from editor_core.preview_cache import _local_video_spans, _preview_input_seeks
    _, suite, pid, ff, folder = project
    p = copy.deepcopy(suite.get_project(pid))
    clip = next(c for c in p["clips"] if c["track"] == "video")
    if audio_kind == "noise":
        # AAC PNS carrega estado pseudoaleatório além do overlap de um frame.
        # Tons puros não revelavam a diferença encontrada no FF8 real.
        noisy = folder / "noise.mp4"
        run([ff, "-v", "error", "-y", "-i", str(folder / "base.mp4"),
             "-f", "lavfi", "-i", "anoisesrc=color=white:amplitude=0.1:sample_rate=48000:duration=9.6:seed=42",
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-ac", "2",
             "-b:a", "96k", "-shortest", str(noisy)])
        asset = suite.add_local_file(pid, noisy)
        p = copy.deepcopy(suite.get_project(pid))
        clip = {**clip, "assetId": asset["assetId"]}
    first = {**clip, "sourceStart": 3.24, "duration": 4.0}
    second = {**clip, "clipId": "second-seek", "sourceStart": 5.2,
              "timelineStart": 4.0, "duration": 4.0,
              "effects": [{"type": "brightness", "value": .15}]}
    p["clips"] = [first, second] + [c for c in p["clips"] if c["track"] == "caption"]
    meta = {"fps": 25, "timeMap": [(0, 0), (8, 8)]}
    assert _local_video_spans(suite, p, meta)
    seeks = _preview_input_seeks(suite, p, 25)
    assert seeks == {clip["clipId"]: 2.0, "second-seek": 4.0}
    saved = copy.deepcopy(p)
    outputs = []
    for name, mapping in (("reference", {}), ("seek", seeks)):
        work = folder / name
        work.mkdir()
        output = work / "render.mp4"
        command, _ = suite._render_command(p, output, profile="preview", encoder="cpu",
            work_dir=work, preview=True, spec={"resolutionDivisor": divisor},
            output_window=window, preview_input_seeks=mapping)
        if mapping:
            assert command.count("-ss") == 2
            assert command.count("-i") == 4  # Áudio separado, sem seek, preserva estado AAC.
            graph = command[command.index("-filter_complex") + 1]
            # O silêncio inicial é materializado antes do corte. Conferir
            # a origem e o tempo sem exigir que atrim seja o primeiro filtro.
            audio_chains = graph.split(";")
            assert any(c.startswith("[1:a]") and "atrim=start=3.240000" in c for c in audio_chains)
            assert any(c.startswith("[3:a]") and "atrim=start=5.200000" in c for c in audio_chains)
        result = subprocess.run(command, capture_output=True, timeout=60)
        assert result.returncode == 0, result.stderr[-4000:]
        outputs.append(output)
    assert p == saved  # Nenhum trim persistido no projeto.
    for options in (("-an", "-f", "framemd5"), ("-vn", "-f", "f32le")):
        decoded = [run([ff, "-v", "error", "-i", str(path), *options, "pipe:1"]).stdout
                   for path in outputs]
        assert decoded[0] == decoded[1]
    export_command, _ = suite._render_command(p, folder / "export.mp4", profile="quality",
        encoder="cpu", work_dir=folder, spec={"resolutionDivisor": 1}, preview_input_seeks=seeks)
    assert "-ss" not in export_command  # A otimização não muda exportações.


@pytest.mark.slow
def test_matroska_hevc_eac3_seek_preserves_preview_audio_and_video(project):
    """Confere o perfil HDR/NLE mais relevante além do fixture MP4/H.264."""
    from editor_core.preview_cache import _preview_input_seeks

    _, suite, pid, ff, folder = project
    source = folder / "hevc-eac3-cfr.mkv"
    run([
        ff, "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=24000/1001:duration=10.01",
        "-f", "lavfi", "-i",
        "aevalsrc=0.05*sin(2*PI*311*t)|0.05*sin(2*PI*433*t)|0.05*sin(2*PI*557*t)|0.025*sin(2*PI*677*t)|0.025*sin(2*PI*791*t)|0.025*sin(2*PI*907*t):s=48000:d=10.01:c=5.1",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx265", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p10le",
        "-x265-params", "log-level=error:keyint=24:min-keyint=24:scenecut=0",
        "-c:a", "eac3", "-b:a", "384k", "-ac", "6", "-shortest", str(source),
    ])
    probe = json.loads(run([
        suite.ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source),
    ]).stdout)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert "matroska" in probe["format"]["format_name"]
    assert video["codec_name"] == "hevc" and video["avg_frame_rate"] == video["r_frame_rate"]
    assert audio["codec_name"] == "eac3" and audio["sample_rate"] == "48000"
    assert audio["channels"] == 6

    asset = suite.add_local_file(pid, source)
    p = copy.deepcopy(suite.get_project(pid))
    clip = next(c for c in p["clips"] if c["track"] == "video")
    clip = {**clip, "assetId": asset["assetId"], "timelineStart": 0,
            "sourceStart": 6, "sourceEnd": 10, "duration": 4}
    p["clips"] = [clip]
    seeks = _preview_input_seeks(suite, p, 25)
    assert seeks == {clip["clipId"]: 5.0}

    outputs = []
    for label, mapping in (("full-decode", {}), ("input-seek", seeks)):
        work = folder / ("hevc-eac3-" + label)
        work.mkdir()
        output = work / "preview.mp4"
        command, _ = suite._render_command(
            p, output, profile="preview", encoder="cpu", work_dir=work,
            preview=True, spec={"resolutionDivisor": 1}, preview_input_seeks=mapping,
        )
        result = subprocess.run(command, capture_output=True, timeout=90)
        assert result.returncode == 0, result.stderr[-4000:]
        outputs.append(output)

    decoded_video = [run([
        ff, "-v", "error", "-i", str(path), "-an", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ]).stdout for path in outputs]
    assert decoded_video[0] == decoded_video[1]
    decoded_audio = [run([
        ff, "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
    ]).stdout for path in outputs]
    assert decoded_audio[0] == decoded_audio[1]


@pytest.mark.slow
@pytest.mark.parametrize("case", ["vfr", "offset_clock"])
def test_unproven_vfr_and_stream_clock_use_full_decode(project, case):
    """Real irregular cadence and shifted timestamps must not gain a seek."""
    from editor_core.preview_cache import _preview_input_seeks

    _, suite, pid, ff, folder = project
    source = folder / ("vfr.mp4" if case == "vfr" else "offset_clock.mkv")
    base = folder / "base.mp4"
    if case == "vfr":
        run([
            ff, "-v", "error", "-y", "-i", str(base),
            "-vf", "select='not(mod(n,3))'", "-fps_mode", "vfr",
            "-c:v", "libx264", "-preset", "ultrafast", "-bf", "0",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "90000",
            "-c:a", "copy", "-shortest", str(source),
        ])
    else:
        run([
            ff, "-v", "error", "-y", "-i", str(base), "-itsoffset", "0.250", "-i", str(base),
            "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-shortest", str(source),
        ])
    probe = json.loads(run([
        suite.ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source),
    ]).stdout)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    if case == "vfr":
        assert video["avg_frame_rate"] != video["r_frame_rate"]
        assert float(video["start_time"]) == 0
        assert float(audio["start_time"]) == 0
    else:
        assert float(probe["format"]["start_time"]) == 0
        assert float(video["start_time"]) == 0
        assert float(audio["start_time"]) > 0

    asset = suite.add_local_file(pid, source)
    p = copy.deepcopy(suite.get_project(pid))
    clip = next(c for c in p["clips"] if c["track"] == "video")
    p["clips"] = [{**clip, "assetId": asset["assetId"], "timelineStart": 0,
                   "sourceStart": 3, "sourceEnd": 6, "duration": 3}]
    assert _preview_input_seeks(suite, p, 25) == {}
    output = folder / f"{case}-fallback-preview.mp4"
    work = folder / f"{case}-fallback-work"
    work.mkdir()
    command, _ = suite._render_command(
        p, output, profile="preview", encoder="cpu", work_dir=work,
        preview=True, spec={"resolutionDivisor": 1}, preview_input_seeks={},
    )
    assert "-ss" not in command
    result = subprocess.run(command, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr[-4000:]
    run([ff, "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"])


def test_input_seek_falls_back_for_unproved_clock(project, monkeypatch):
    from editor_core import preview_cache
    _, suite, pid, _, _ = project
    p = copy.deepcopy(suite.get_project(pid))
    p["clips"][0]["sourceStart"] = 3.24
    assert preview_cache._preview_input_seeks(suite, p, 0) == {}
    monkeypatch.setattr(preview_cache.subprocess, "run",
                        lambda *a, **kw: type("Result", (), {"stdout": b'{}', "stderr": b'', "returncode": 0})())
    assert preview_cache._preview_input_seeks(suite, p, 25) == {}


def test_cold_warm_local_update_corruption_and_audio_seams(project, monkeypatch):
    from editor_core import preview_cache
    original_run = preview_cache._run
    joins = []
    def capture_join(suite, job_id, command, *args):
        if "-c:a" in command and command[command.index("-c:a") + 1] == "aac":
            joins.append(command[command.index("-b:a") + 1])
        return original_run(suite, job_id, command, *args)
    monkeypatch.setattr(preview_cache, "_run", capture_join)
    _, suite, pid, ff, folder = project
    cold, meta = render(suite, pid)
    assert joins == ["192k"]
    assert meta["segmentCache"]["rendered"] == 3
    assert meta["segmentCache"]["reused"] == 0
    reference, _ = render(suite, pid, segmented=False)
    compare_media(ff, cold, reference)
    warm, meta = render(suite, pid)
    assert meta["segmentCache"]["reused"] == 3
    assert meta["segmentCache"]["rendered"] == 0
    assert meta["segmentCache"]["audioReused"]
    _, forced = render(suite, pid, rebuild=True)
    assert forced["segmentCache"]["rendered"] == 3
    assert forced["segmentCache"]["reused"] == 0
    assert not forced["segmentCache"]["audioReused"]
    assert not forced["segmentCache"].get("wholeReused")
    p = suite.get_project(pid)
    caption = next(c for c in p["clips"] if c["track"] == "caption")
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="DEPOIS"))
    updated, meta = render(suite, pid)
    assert meta["segmentCache"]["reused"] == 2
    assert meta["segmentCache"]["rendered"] == 1
    assert meta["segmentCache"]["audioReused"]
    assert meta["segmentCache"]["textFromCache"] == 1
    assert meta["segmentCache"]["baseRendered"] == 0
    reference, _ = render(suite, pid, segmented=False)
    compare_media(ff, updated, reference)
    saved_reference = folder / "repair-reference.mp4"
    saved_reference.write_bytes(reference.read_bytes())
    plan = segment_plan(suite, suite._load_project(pid), {"resolutionDivisor": 1}, meta)
    damaged = suite._preview_dir(pid) / "segments" / (plan[2]["key"] + ".nut")
    # Corrupção com mesmo tamanho também precisa ser detectada.
    with damaged.open("r+b") as file:
        file.write(b"BROKEN")
    # A composição pronta íntegra pode dispensar os trechos. Removê-la
    # deste cenário mantém a cobertura da reconstrução de trecho corrompido.
    for sidecar in suite._preview_dir(pid).glob("preview-r*.json"):
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        data.pop("compositionCache", None)
        sidecar.write_text(json.dumps(data), encoding="utf-8")
    repaired, meta = render(suite, pid)
    assert meta["segmentCache"]["reused"] == 2
    assert meta["segmentCache"]["rendered"] == 1
    compare_media(ff, repaired, saved_reference)
    assert suite.cache_info(pid)["cache"]["previews"]["bytes"] > meta["size"] + meta["segmentCache"]["bytes"]


def test_corrupt_complete_preview_is_rebuilt_from_verified_segments(project):
    _, suite, pid, ff, folder = project
    original, _ = render(suite, pid)
    reference = folder / "whole-before-corruption.mp4"
    reference.write_bytes(original.read_bytes())
    with original.open("r+b") as stream:
        stream.write(b"BROKEN")
    repaired, meta = render(suite, pid)
    assert not meta["segmentCache"].get("wholeReused")
    assert meta["segmentCache"]["reused"] == 3
    assert meta["segmentCache"]["rendered"] == 0
    compare_media(ff, repaired, reference)
    repaired_bytes = repaired.read_bytes()
    reused, meta = render(suite, pid)
    assert meta["segmentCache"]["wholeReused"]
    assert reused.read_bytes() == repaired_bytes


def test_canceled_complete_reuse_preserves_published_preview(project, monkeypatch):
    _, suite, pid, _, _ = project
    original, _ = render(suite, pid)
    contents = original.read_bytes()
    from editor_core import preview_cache
    checked = preview_cache._checked_digest
    def cancel(suite, job, path):
        digest = checked(suite, job, path)
        suite.cancel_job(job)
        return digest
    monkeypatch.setattr(preview_cache, "_checked_digest", cancel)
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
                             resolutionDivisor=1, segmentCache=True, sourceKey="d" * 32))
    wait(lambda: suite.get_job(job["jobId"])["status"] in ("completed", "canceled", "failed"))
    assert suite.get_job(job["jobId"])["status"] == "canceled"
    wait(lambda: not list(suite._preview_dir(pid).glob("*.partial.mp4")))
    assert list(suite._preview_dir(pid).glob("preview-r*.mp4")) == [original]
    assert original.read_bytes() == contents


def test_dependencies_moves_grade_assets_and_quality(project):
    _, suite, pid, _, _ = project
    _, meta = render(suite, pid)
    p = suite.get_project(pid)
    spec = {"resolutionDivisor": 1}
    def keys(value, options=spec):
        return [i["key"] for i in segment_plan(suite, value, options, meta)]
    before = keys(p)
    moved = copy.deepcopy(p)
    text = next(c for c in moved["clips"] if c["track"] == "caption")
    text["timelineStart"] = .5
    after = keys(moved)
    assert [a == b for a, b in zip(before, after, strict=True)] == [False, False, True]
    # Metadata administrativa/revisão não altera os pixels.
    renamed = {**p, "revision": 9999, "name": "Renomeado"}
    assert keys(renamed) == before
    normalized = copy.deepcopy(p)
    for track in normalized["tracks"]:
        track.update(blendMode="normal", effects=[])
    frozen = copy.deepcopy(normalized)
    assert keys(normalized) == before
    assert normalized == frozen  # O cache não reescreve o projeto/histórico.
    normalized["tracks"][0]["blendMode"] = "multiply"
    assert all(a != b for a, b in zip(before, keys(normalized), strict=True))
    normalized["tracks"][0]["blendMode"] = "normal"
    normalized["tracks"][0]["effects"] = [{"type": "brightness", "value": .1}]
    assert all(a != b for a, b in zip(before, keys(normalized), strict=True))
    assert all(a != b for a, b in zip(before, keys(p, {"resolutionDivisor": 2}), strict=True))
    suite.set_grade(pid, GradePatch(expectedRevision=p["revision"], enabled=True, brightness=.1))
    _, meta = render(suite, pid)
    assert meta["segmentCache"]["rendered"] == 3
    assert meta["segmentCache"]["reused"] == 0
    p = suite.get_project(pid)
    before = keys(p)
    source = suite._asset_local_path(p, p["assets"][0]["assetId"])
    stat = source.stat()
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert all(a != b for a, b in zip(before, keys(p), strict=True))
    assert eligible({"fps": 25, "duration": 9.6}, {"segmentCache": True})
    assert not eligible({"fps": 29.97, "duration": 20}, {"segmentCache": True})
    assert not eligible({"fps": 25, "duration": 3}, {"segmentCache": True})


def test_first_undo_redo_reuses_cache_despite_track_defaults(project):
    _, suite, pid, ff, folder = project
    original, _ = render(suite, pid)
    # A poda guarda só duas prévias; manter referência fora do diretório.
    reference = folder / "before-undo.mp4"
    reference.write_bytes(original.read_bytes())
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    try:
        caption = next(c for c in suite.get_project(pid)["clips"] if c["track"] == "caption")
        assert timeline.setClipText(caption["clipId"], "DEPOIS")
        updated, meta = render(suite, pid)
        assert meta["segmentCache"]["reused"] == 2
        changed = folder / "after-edit.mp4"
        changed.write_bytes(updated.read_bytes())
        assert timeline.undoLast()
        undone, meta = render(suite, pid)
        assert all(t["blendMode"] == "normal" for t in suite.get_project(pid)["tracks"])
        assert meta["segmentCache"]["reused"] == 3
        assert meta["segmentCache"]["rendered"] == 0
        assert meta["segmentCache"]["audioReused"]
        assert meta["segmentCache"]["wholeReused"]
        assert undone.read_bytes() == reference.read_bytes()
        compare_media(ff, undone, reference)
        assert timeline.redoLast()
        redone, meta = render(suite, pid)
        assert meta["segmentCache"]["reused"] == 3
        assert meta["segmentCache"]["audioReused"]
        assert meta["segmentCache"]["wholeReused"]
        assert redone.read_bytes() == changed.read_bytes()
        assert len(list(suite._preview_dir(pid).glob("preview-r*.mp4"))) == 2
        compare_media(ff, redone, changed)
    finally:
        timeline.setProjectId("")


@pytest.mark.parametrize("change,divisor", [
    ("brightness", 1), ("brightness", 2), ("fillFrame", 1), ("fillFrame", 2),
    ("contrast", 1), ("saturation", 1), ("blur", 1), ("temperature", 1), ("vignette", 1),
])
def test_spatial_effect_edit_undo_redo_rebuilds_only_local_video(project, divisor, change):
    _, suite, pid, ff, folder = project
    height = 320 if change == "fillFrame" else 240
    if change == "fillFrame":
        p = suite.get_project(pid)
        suite.patch_project(pid, ProjectPatch(expectedRevision=p["revision"], height=height))
    size = (320 // divisor, height // divisor)
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    try:
        first = next(c for c in suite.get_project(pid)["clips"] if c["track"] == "video")
        assert timeline.splitClip(first["clipId"], 4.4)
        second = next(c for c in suite.get_project(pid)["clips"]
                      if c["track"] == "video" and abs(c["timelineStart"] - 4.4) < .001)
        assert timeline.splitClip(second["clipId"], 6.4)
        middle = next(c for c in suite.get_project(pid)["clips"]
                      if c["track"] == "video" and abs(c["timelineStart"] - 4.4) < .001)
        original, meta = render(suite, pid, divisor=divisor)
        assert meta["segmentCache"]["dependencyMode"] == "local-text-spatial-video"
        before = folder / "before-effect.mp4"
        before.write_bytes(original.read_bytes())
        if change != "fillFrame":
            values = {"brightness": .2, "contrast": 1.6, "saturation": .2,
                      "blur": 4, "temperature": .7, "vignette": .8}
            assert timeline.addEffect(middle["clipId"], change, values[change])
        else:
            # Encaixe usa a mesma operação de modelo/histórico que o menu.
            from editor_core.edit_commands import SetClipFieldsCommand
            assert timeline._execute(SetClipFieldsCommand(
                clip_id=middle["clipId"], fields={"fillFrame": True}, label="Preencher quadro"))
        updated, meta = render(suite, pid, divisor=divisor)
        cache = meta["segmentCache"]
        assert (cache["reused"], cache["rendered"]) == (2, 1)
        assert cache["audioReused"]
        changed = folder / "after-effect.mp4"
        changed.write_bytes(updated.read_bytes())
        reference, _ = render(suite, pid, segmented=False, divisor=divisor)
        compare_media(ff, changed, reference, size=size)
        # A região editada muda de fato; aceitar imagem antiga não valida o cache.
        frames = []
        for path in (before, changed):
            raw = run([ff, "-v", "error", "-ss", "5.5", "-i", str(path), "-frames:v", "1",
                       "-an", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]).stdout
            frames.append(np.frombuffer(raw, dtype=np.uint8).astype(float))
        if change == "brightness":
            assert (frames[1] - frames[0]).mean() > 20
        else:
            assert np.abs(frames[1] - frames[0]).mean() > 2
        assert timeline.undoLast()
        undone, meta = render(suite, pid, divisor=divisor)
        assert meta["segmentCache"]["reused"] == 3
        compare_media(ff, undone, before, size=size)
        assert timeline.redoLast()
        redone, meta = render(suite, pid, divisor=divisor)
        assert meta["segmentCache"]["reused"] == 3
        compare_media(ff, redone, changed, size=size)
    finally:
        timeline.setProjectId("")


def test_all_text_segments_reuse_base_and_reduced_preview_uses_full_graph(project):
    _, suite, pid, ff, _ = project
    _, _ = render(suite, pid)
    p = suite.get_project(pid)
    caption = next(c for c in p["clips"] if c["track"] == "caption")
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"],
                                                    timelineStart=0, duration=9.6, text="TODA A TIMELINE"))
    updated, meta = render(suite, pid)
    assert meta["segmentCache"]["reused"] == 0
    assert meta["segmentCache"]["textFromCache"] == 3
    assert meta["segmentCache"]["baseRendered"] == 0
    reference, _ = render(suite, pid, segmented=False)
    compare_media(ff, updated, reference)
    _, small = render(suite, pid, divisor=2)
    assert (small["width"], small["height"]) == (160, 120)
    assert small["segmentCache"]["baseRendered"] == 0
    p = suite.get_project(pid)
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="REDUZIDA"))
    _, small = render(suite, pid, divisor=2)
    assert small["segmentCache"]["textFromCache"] == 0


def test_cancel_cached_text_never_publishes_new_caption(project, monkeypatch):
    _, suite, pid, _, _ = project
    _, meta = render(suite, pid)
    p = suite.get_project(pid)
    caption = next(c for c in p["clips"] if c["track"] == "caption")
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="CANCELADA"))
    current = suite._load_project(pid)
    plan = segment_plan(suite, current, {"resolutionDivisor": 1}, meta)
    original = suite._cached_text_command
    called = []
    def cancel(*args, **kwargs):
        called.append(True)
        suite.cancel_job(suite._preview_jobs[pid])
        return original(*args, **kwargs)
    monkeypatch.setattr(suite, "_cached_text_command", cancel)
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=current["revision"],
                                               resolutionDivisor=1, segmentCache=True, sourceKey="e" * 32))
    wait(lambda: suite.get_job(job["jobId"])["status"] in ("completed", "failed", "canceled"))
    assert suite.get_job(job["jobId"])["status"] == "canceled"
    assert called
    assert not (suite._preview_dir(pid) / "segments" / (plan[1]["key"] + ".nut")).exists()
    assert not list(suite._preview_dir(pid).glob("*eeee*.mp4"))


@pytest.mark.parametrize("transition", [False, True])
def test_text_on_clean_cached_picture_preserves_clock_and_audio(project, transition):
    _, suite, pid, ff, _ = project
    p = suite.get_project(pid)
    caption = next(c for c in p["clips"] if c["track"] == "caption")
    suite.delete_clip(pid, caption["clipId"], p["revision"])
    if transition:
        p = suite.get_project(pid)
        video = p["clips"][0]
        suite.patch_clip(pid, video["clipId"], ClipPatch(expectedRevision=p["revision"], sourceEnd=4.8))
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                      track="video", assetId=video["assetId"], sourceEnd=4.8,
                                      timelineStart=4.8, transitionIn={"type": "fade", "duration": .5}))
    # O cache já contém a grade: reaplicar daria brilho duplicado.
    suite.set_grade(pid, GradePatch(expectedRevision=suite.get_project(pid)["revision"],
                                   enabled=True, brightness=.1))
    _, clean_meta = render(suite, pid)
    clean_plan = segment_plan(suite, suite._load_project(pid), {"resolutionDivisor": 1}, clean_meta)
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                  track="caption", text="ANIMAÇÃO NO FINAL", timelineStart=5.2,
                                  duration=3.6))
    suite.set_caption_style(pid, [], {"animation": "fade"}, suite.get_project(pid)["revision"])
    frames = 228 if transition else 240
    for text in ("PRIMEIRA EDIÇÃO", "SEGUNDA EDIÇÃO"):
        p = suite.get_project(pid)
        caption = next(c for c in p["clips"] if c["track"] == "caption")
        suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text=text))
        updated, meta = render(suite, pid)
        assert meta["segmentCache"]["textFromCache"] == 2
        assert meta["segmentCache"]["reused"] == 1
        assert meta["segmentCache"]["audioReused"]
        reference, _ = render(suite, pid, segmented=False)
        compare_media(ff, updated, reference, expected_frames=frames)
    # Fonte composta sem texto corrompida: fallback ao grafo original.
    clean_path = suite._preview_dir(pid) / "segments" / (clean_plan[2]["key"] + ".nut")
    with clean_path.open("r+b") as file:
        file.write(b"BROKEN")
    p = suite.get_project(pid)
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="FALLBACK"))
    updated, meta = render(suite, pid)
    assert meta["segmentCache"]["textFromCache"] == 0
    assert meta["segmentCache"]["baseRendered"] == 2
    reference, _ = render(suite, pid, segmented=False)
    compare_media(ff, updated, reference, expected_frames=frames)


def test_cancel_never_publishes_and_qt_seeks_across_seams(project):
    _, suite, pid, _, _ = project
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
                                              resolutionDivisor=1, segmentCache=True, sourceKey="c" * 32))
    suite.cancel_job(job["jobId"])
    wait(lambda: suite.get_job(job["jobId"])["status"] in ("completed", "failed", "canceled"))
    assert suite.get_job(job["jobId"])["status"] == "canceled"
    assert not list(suite._preview_dir(pid).glob("*cccc*.mp4"))
    timeline = TimelineController(suite)
    timeline.setProjectId(pid)
    player = PlayerController()
    player.bindSuite(suite)
    player.preview._timer.setInterval(30)
    player.preview._debounce.setInterval(30)
    frames, errors = [], []
    player.videoSink.videoFrameChanged.connect(lambda f: frames.append(f.startTime()) if f.isValid() else None)
    player.errorOccurred.connect(errors.append)
    try:
        player.setProjectId(pid)
        player.setSequence(timeline.tracks, timeline.duration, timeline.fps)
        wait(lambda: player.preview.state in ("ready", "error"))
        assert player.preview.state == "ready", player.preview.message
        assert player._composed_meta["segmentCache"]["total"] == 3
        wait(lambda: bool(frames) and not player._preroll)
        for position in (3.96, .8, 4.04, 0.0, 7.96, 8.04, .817):
            count = len(frames)
            player.seekSequence(position)
            wait(lambda count=count: len(frames) > count and not player._preroll)
            assert abs(frames[-1] / 1e6 - position) < .08
        player.seekSequence(3.8)
        player.playSequence()
        wait(lambda: player.sequenceTime >= 4.3, seconds=10)
        player.pauseSequence()
        p = suite.get_project(pid)
        caption = next(c for c in p["clips"] if c["track"] == "caption")
        suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="EDIÇÃO QT"))
        player.refreshPreview()
        assert not player.composedActive
        wait(lambda: player.preview.state in ("ready", "error"))
        assert player.preview.state == "ready", player.preview.message
        assert player._composed_meta["segmentCache"]["reused"] == 2
        player.preview.retry()
        assert not player.composedActive
        wait(lambda: player.preview.state in ("ready", "error"))
        assert player.preview.state == "ready", player.preview.message
        assert player._composed_meta["segmentCache"]["reused"] == 0
        wait(lambda: not player._preroll)
        player.seekSequence(9.2)
        player.playSequence()
        wait(lambda: player.sequenceTime == 9.6 and not player.sequencePlaying, seconds=10)
        QTest.qWait(200)
        player.pauseSequence()  # K novamente no fim não deve abrir o primeiro quadro.
        QTest.qWait(200)
        assert frames[-1] / 1e6 > 9
        assert errors == []
    finally:
        player.preview.shutdown()
        player.pauseSequence()
        player._player.setSource(QUrl())
        QTest.qWait(50)


def test_configured_zero_budget_keeps_playable_composition(project):
    from editor_core.cache_policy import set_budget, clear_segments

    _, suite, pid, ff, _ = project
    first, _ = render(suite, pid)
    reference = first.read_bytes()
    set_budget(suite, 0)
    reused, metadata = render(suite, pid)
    assert metadata["segmentCache"]["wholeReused"]
    assert metadata["segmentCache"]["budgetBytes"] == 0
    assert metadata["segmentCache"]["bytes"] == 0
    assert reused.read_bytes() == reference
    rebuilt, metadata = render(suite, pid, rebuild=True)
    assert metadata["segmentCache"]["rendered"] > 0
    assert metadata["segmentCache"]["bytes"] == 0
    run([ff, "-v", "error", "-xerror", "-i", str(rebuilt), "-f", "null", "-"])
    assert clear_segments(suite, pid)["failed"] == 0
    assert rebuilt.is_file()


def test_lru_budget_including_orphans(tmp_path):
    for index in range(4):
        path = tmp_path / f"{index}.nut"
        path.write_bytes(b"x" * 100)
        os.utime(path, (index + 1, index + 1))
        if index:
            sidecar = path.with_suffix(".json")
            sidecar.write_text(json.dumps({"key": str(index)}))
            os.utime(sidecar, (index + 1, index + 1))
    assert prune_segments(tmp_path, protected=["1"], budget=200) == 200
    assert {p.stem for p in tmp_path.glob("*.nut")} == {"1", "3"}
    assert prune_segments(tmp_path, budget=0) == 0
    assert not list(tmp_path.iterdir())


def test_transition_uses_output_clock_for_local_cache(project):
    _, suite, pid, ff, _ = project
    p = suite.get_project(pid)
    clip = next(c for c in p["clips"] if c["track"] == "video")
    suite.patch_clip(pid, clip["clipId"], ClipPatch(expectedRevision=p["revision"], sourceEnd=4.8))
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                  track="video", assetId=clip["assetId"], sourceEnd=4.8,
                                  timelineStart=4.8, transitionIn={"type": "fade", "duration": .5}))
    p = suite.get_project(pid)
    caption = next(c for c in p["clips"] if c["track"] == "caption")
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"],
                                                    timelineStart=8.6, duration=.4))
    cold, meta = render(suite, pid)
    assert meta["duration"] == pytest.approx(9.1)
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=suite.get_project(pid)["revision"],
                                                    text="TRANSIÇÃO FINAL"))
    updated, meta = render(suite, pid)
    assert meta["segmentCache"]["reused"] == 2
    reference, _ = render(suite, pid, segmented=False)
    compare_media(ff, updated, reference, expected_frames=228)


def test_short_audio_keeps_silent_segments_and_local_updates(project):
    _, suite, pid, ff, folder = project
    p = suite.get_project(pid)
    clip = next(c for c in p["clips"] if c["track"] == "video")
    suite.patch_clip(pid, clip["clipId"], ClipPatch(expectedRevision=p["revision"], audioLinked=False))
    audio_path = folder / "short.wav"
    run([ff, "-v", "error", "-y", "-i", str(folder / "base.mp4"), "-vn", "-t", "1", str(audio_path)])
    audio_asset = suite.add_local_file(pid, audio_path)
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                  track="music", assetId=audio_asset["assetId"], sourceEnd=1, timelineStart=0))
    cold, meta = render(suite, pid)
    p = suite.get_project(pid)
    caption = next(c for c in p["clips"] if c["track"] == "caption")
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="SILÊNCIO"))
    updated, meta = render(suite, pid)
    assert meta["segmentCache"]["reused"] == 2
    for path in (cold, updated):
        raw = run([ff, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
                   "-f", "f32le", "pipe:1"]).stdout
        samples = np.frombuffer(raw, dtype="<f4")
        assert abs(len(samples) - 9.6 * 48000) <= 1024
        assert np.max(np.abs(samples[:48000])) > .01
        assert np.max(np.abs(samples[2 * 48000:])) < 1e-5


@pytest.mark.parametrize("fps,end,audio", [(24, 8, False), (60, 8 + 1/60, True), (25, 8.04, True)])
@pytest.mark.parametrize("clean_cache", [False, True])
def test_exact_and_tiny_last_segment(project, fps, end, audio, clean_cache):
    _, suite, _, ff, folder = project
    pid = suite.create_project(ProjectCreate(name="Borda", width=320, height=240, fps=fps))["projectId"]
    asset = suite.add_local_file(pid, folder / "base.mp4")
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                  track="video", assetId=asset["assetId"], sourceEnd=end,
                                  audioLinked=audio))
    suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                  track="caption", text="FINAL", timelineStart=7.5, duration=end-7.5))
    if clean_cache:
        # Manter a faixa C1 antes/depois; criar uma faixa é dependência global.
        p = suite.get_project(pid)
        caption = next(c for c in p["clips"] if c["track"] == "caption")
        suite.delete_clip(pid, caption["clipId"], p["revision"])
    cold, meta = render(suite, pid)
    assert meta["segmentCache"]["total"] == (2 if end == 8 else 3)
    if clean_cache:
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                                      track="caption", text="FINAL", timelineStart=7.5, duration=end-7.5))
    p = suite.get_project(pid)
    caption = next(c for c in p["clips"] if c["track"] == "caption")
    suite.patch_clip(pid, caption["clipId"], ClipPatch(expectedRevision=p["revision"], text="NOVO FINAL"))
    updated, meta = render(suite, pid)
    assert meta["segmentCache"]["reused"] == 1
    assert meta["segmentCache"]["textFromCache"] == meta["segmentCache"]["total"] - 1
    reference, _ = render(suite, pid, segmented=False)
    # Decodificação completa e número de quadros: um último trecho de 1/60 s
    # não pode falhar nem acrescentar uma cauda ou perder o último quadro.
    def hashes(path):
        lines = run([ff, "-v", "error", "-i", str(path), "-an", "-f", "framemd5", "pipe:1"]).stdout
        return [line for line in lines.splitlines() if not line.startswith(b"#")]
    assert len(hashes(updated)) == len(hashes(reference))
    assert abs(len(hashes(updated)) - end * fps) <= 1
    compare_media(ff, updated, reference, expected_frames=len(hashes(reference)), check_audio=audio)

