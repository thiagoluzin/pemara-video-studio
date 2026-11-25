"""A/B sequencial da busca de entrada, sem tocar nos projetos do usuário."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/validation/20260927_seek"
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
sys.path.append(str(ROOT / "build/cache_visual_20260924/diagnostics"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["PEMARA_EDITOR_CONFIG"] = str(OUT / "config.json")
shutil.copy2(ROOT / "artifacts/validation/20260926_4k/profile/config.json", OUT / "config.json")
import psutil
from PySide6.QtGui import QGuiApplication
from app.bootstrap import create_suite, shutdown_suite
from desktop.controllers.timeline_controller import TimelineController
from editor_core import preview_cache
from editor_suite import ClipCreate, PreviewCreate, ProjectCreate

app = QGuiApplication.instance() or QGuiApplication([])
report = {"native4k": False, "cases": [], "projects": {}}
process = psutil.Process()
original_seek = preview_cache._preview_input_seeks
fixed = "--fixed" in sys.argv


def save():
    (OUT / ("benchmark_fixed.json" if fixed else "benchmark.json")).write_text(json.dumps(report, indent=2), encoding="utf8")


def preview(suite, pid, name, divisor=1):
    start = time.perf_counter()
    job = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
        resolutionDivisor=divisor, segmentCache=True, sourceKey=os.urandom(16).hex()))
    peak = 0
    while time.perf_counter() - start < 2400:
        state = suite.get_job(job["jobId"])
        if state["status"] in ("completed", "failed", "canceled"):
            break
        rss = 0
        for child in [process] + process.children(recursive=True):
            try:
                rss += child.memory_info().rss
            except psutil.Error:
                pass
        peak = max(peak, rss)
        app.processEvents()
        time.sleep(.25)
    result = {"name": name, "seconds": round(time.perf_counter()-start, 3),
              "peak_rss_bytes": peak, "status": state["status"], "jobId": job["jobId"]}
    report["cases"].append(result)
    save()
    assert state["status"] == "completed", state
    meta = state["result"]["preview"]
    path = suite._preview_dir(pid) / meta["filename"]
    # Hardlink preserva os resultados mesmo quando a retenção remove a entrada.
    target = OUT / (name + ".mp4")
    os.link(path, target)
    result.update(meta=meta, path=str(target))
    with target.open("rb") as f:
        result["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    save()
    print(name, result["seconds"], round(peak/1024**2), meta.get("segmentCache"), flush=True)
    return result


try:
    for variant in (("seek_fixed",) if fixed else ("baseline", "seek")):
        preview_cache._preview_input_seeks = original_seek if variant.startswith("seek") else lambda *a: {}
        suite = create_suite(OUT / variant / "editor_suite")
        try:
            pid = suite.create_project(ProjectCreate(name="FF8 4K - busca " + variant,
                    width=3840, height=2160, fps=60))["projectId"]
            report["projects"][variant] = pid
            asset = suite.add_local_file(pid, ROOT / "artifacts/media/FF8 Intro - 4K60 ampliado de 1440p.mp4")
            suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                track="video", assetId=asset["assetId"], sourceEnd=150.25, timelineStart=0))
            ctl = TimelineController(suite)
            ctl.setProjectId(pid)
            first = suite.get_project(pid)["clips"][0]
            assert ctl.splitClip(first["clipId"], 72)
            middle = next(c for c in suite.get_project(pid)["clips"] if c["timelineStart"] == 72)
            assert ctl.splitClip(middle["clipId"], 76)
            cold = preview(suite, pid, variant + "_cold")
            assert ctl.addEffect(middle["clipId"], "brightness", .15)
            edited = preview(suite, pid, variant + "_edit")
            if variant.startswith("seek"):
                assert ctl.undoLast()
                undo = preview(suite, pid, variant + "_undo")
                assert undo["sha256"] == cold["sha256"]
                assert ctl.redoLast()
                redo = preview(suite, pid, variant + "_redo")
                assert redo["sha256"] == edited["sha256"]
                preview(suite, pid, variant + "_quarter", 4)
        finally:
            shutdown_suite(suite)
    report["ok"] = True
    save()
except BaseException:
    report["error"] = traceback.format_exc()
    save()
    raise
finally:
    preview_cache._preview_input_seeks = original_seek
