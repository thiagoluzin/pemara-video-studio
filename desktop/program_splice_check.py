"""Private Main.qml journey for Program cuts, independent sources and real media."""

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import traceback


def run(data_dir, source_dir):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Fusion"
    from app.bootstrap import ensure_backend_on_path

    ensure_backend_on_path()
    from desktop.window import run_desktop
    from PySide6.QtCore import QCoreApplication, QObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    import numpy as np

    root = Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):
        raise ValueError("Use uma pasta privada nova para a jornada.")
    root.mkdir(parents=True, exist_ok=True)
    source = Path(source_dir).resolve(strict=True)
    report = dict(
        ok=False,
        mode="program-splice-check",
        noScreen=True,
        noMicrophone=True,
        noAudibleSound=True,
        noNeural=True,
    )
    original_volume = QAudioOutput.setVolume
    QAudioOutput.setVolume = lambda output, value: original_volume(output, 0)

    def ready(suite, engine, app):
        ctx = engine.rootContext()
        window = engine.rootObjects()[0]
        projects = ctx.contextProperty("projectController")
        timeline = ctx.contextProperty("timelineController")
        media = ctx.contextProperty("mediaController")
        player = ctx.contextProperty("playerController")
        warnings = []
        engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))

        def wait(test, seconds=30):
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                if test():
                    return
                QCoreApplication.processEvents()
                time.sleep(0.004)
            assert test(), "Condição não chegou no prazo"

        def evaluate(code):
            expression = QQmlExpression(QQmlEngine.contextForObject(window), window, code)
            value = expression.evaluate()
            assert not expression.hasError(), expression.error().toString()
            return value

        def item(name):
            pending = [window.contentItem()]
            while pending:
                obj = pending.pop()
                if obj.objectName() == name:
                    return obj
                pending.extend(obj.childItems())
            raise AssertionError(name)

        def command(cmd):
            run = subprocess.run(
                cmd, capture_output=True, timeout=90, creationflags=subprocess.CREATE_NO_WINDOW
            )
            assert run.returncode == 0, run.stderr[-4000:].decode(errors="replace")
            return run.stdout

        def render(name):
            work = root / name
            work.mkdir()
            target = work / "output.nut"
            cmd, duration = suite._render_command(
                suite._load_project(pid),
                target,
                profile="quality",
                encoder="cpu",
                work_dir=work,
                spec=dict(resolution="480p", container="mp4"),
            )
            cmd[cmd.index("-c:v") + 1] = "ffv1"
            cmd[cmd.index("-c:a") + 1] = "pcm_f32le"
            for option in ("-preset", "-crf", "-b:a", "-movflags"):
                if option in cmd:
                    index = cmd.index(option)
                    del cmd[index : index + 2]
            index = max(i for i, x in enumerate(cmd) if x == "-f")
            cmd[index + 1] = "nut"
            cmd[1:1] = ["-filter_complex_threads", "1"]
            command(cmd)
            rgb = np.frombuffer(
                command(
                    [
                        suite.ffmpeg,
                        "-v",
                        "error",
                        "-xerror",
                        "-i",
                        str(target),
                        "-an",
                        "-pix_fmt",
                        "rgb24",
                        "-f",
                        "rawvideo",
                        "-",
                    ]
                ),
                dtype=np.uint8,
            ).reshape(-1, 480, 854, 3)
            pcm = np.frombuffer(
                command(
                    [
                        suite.ffmpeg,
                        "-v",
                        "error",
                        "-xerror",
                        "-i",
                        str(target),
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "48000",
                        "-f",
                        "f32le",
                        "-",
                    ]
                ),
                dtype="<f4",
            )
            return rgb, pcm, target, duration

        try:
            evaluate("setupWizard.close()")
            for name in ("sourceMediaPlayer", "multicamMediaPlayer"):
                output = window.findChild(QObject, name).property("audioOutput")
                output.setProperty("muted", True)
                output.setProperty("volume", 0)
            player.setMuted(True)
            original = json.loads((source / "project.json").read_text(encoding="utf-8"))
            pid = original["projectId"]
            target = suite.projects_root / pid
            assert not target.exists()
            shutil.copytree(source, target)
            assert projects.openProject(pid)
            wait(lambda: not media.tasks.active)
            original = copy.deepcopy(suite._load_project(pid))
            before = render("before")
            evaluate("captionDialog.open()")
            dialog = window.findChild(QObject, "captionDialog")
            dialog.setProperty("assetIndex", 0)
            item("loadSavedTranscript").clicked.emit()
            item("deleteTranscriptSegment_0").clicked.emit()
            changed = copy.deepcopy(suite._load_project(pid))
            after = render("after")
            assert abs(before[3] - after[3] - 0.2) < 1e-6
            for field in ("tracks", "submixes", "grade", "timecode", "captionStyle"):
                assert changed.get(field) == original.get(field), field
            assert any(c["track"] == "caption" for c in changed["clips"])
            rgb = np.concatenate([before[0][:42], before[0][48:]])
            pcm = np.concatenate([before[1][:67200], before[1][76800:]])
            assert after[0].shape == rgb.shape and len(after[1]) == len(pcm)
            pixel = float(abs(after[0].astype(float) - rgb.astype(float)).mean())
            rms = float(np.sqrt(np.mean((after[1] - pcm) ** 2)))
            assert pixel < 0.01 and rms < 0.0001, (pixel, rms)
            assert timeline.undoLast()["ok"]
            undo = render("undo")
            assert np.array_equal(before[0], undo[0]) and np.array_equal(before[1], undo[1])
            assert timeline.redoLast()["ok"]
            redo = render("redo")
            assert np.array_equal(after[0], redo[0]) and np.array_equal(after[1], redo[1])
            parents = sorted(
                (c for c in changed["clips"] if c["track"] == "video"),
                key=lambda c: c["timelineStart"],
            )
            known = {s["sequenceId"]: s for s in changed["sequences"]}
            other = copy.deepcopy(known[parents[0]["sequenceId"]])
            sid = parents[1]["sequenceId"]
            while True:
                refs = [c["sequenceId"] for c in known[sid]["clips"] if c.get("sequenceId")]
                if not refs:
                    break
                sid = refs[0]
            assert projects.openSequence(sid)
            wait(lambda: not media.tasks.active)
            local = suite._load_project(pid)
            clip = local["clips"][0]
            old_volume = clip["volume"]
            assert timeline.setClipVolume(clip["clipId"], 0.13)
            assert suite._load_project(pid)["clips"][0]["volume"] == 0.13
            assert timeline.undoLast()["ok"]
            assert suite._load_project(pid)["clips"][0]["volume"] == old_volume
            assert timeline.redoLast()["ok"]
            assert suite._load_project(pid)["clips"][0]["volume"] == 0.13
            assert projects.openSequence(original["activeSequenceId"])
            wait(lambda: not media.tasks.active)
            p = suite._load_project(pid)
            assert (
                next(s for s in p["sequences"] if s["sequenceId"] == other["sequenceId"]) == other
            )
            assert p["submixes"] == original["submixes"]
            edited = render("independent-source")
            assert np.array_equal(edited[0], after[0]) and np.array_equal(
                edited[1][:67200], after[1][:67200]
            )
            assert not np.array_equal(edited[1][67200:], after[1][67200:])
            reopened = suite._load_project(pid)
            assert reopened["clips"] == p["clips"]
            mp4 = root / "final.mp4"
            work = root / "mp4-work"
            work.mkdir()
            cmd, _ = suite._render_command(
                reopened,
                mp4,
                profile="quality",
                encoder="cpu",
                work_dir=work,
                spec=dict(resolution="480p", container="mp4"),
            )
            command(cmd)
            probe = json.loads(
                command(
                    [
                        suite.ffprobe,
                        "-v",
                        "error",
                        "-show_streams",
                        "-show_format",
                        "-of",
                        "json",
                        str(mp4),
                    ]
                )
            )
            video = next(x for x in probe["streams"] if x["codec_type"] == "video")
            audio = next(x for x in probe["streams"] if x["codec_type"] == "audio")
            assert (
                video["codec_name"],
                video["width"],
                video["height"],
                int(video["nb_frames"]),
            ) == ("h264", 854, 480, 99)
            assert audio["codec_name"] == "aac"
            command([suite.ffmpeg, "-v", "error", "-xerror", "-i", str(mp4), "-f", "null", "-"])
            report.update(
                ok=True,
                projectId=pid,
                rootSequenceId=original["activeSequenceId"],
                pixelError=pixel,
                pcmRmsError=rms,
                frames=len(after[0]),
                samples=len(after[1]),
                qmlDelete=True,
                sourceEditIndependent=True,
                undoRedoExact=True,
                sourceUndoRedo=True,
                reopened=True,
                qmlWarnings=warnings,
                files={
                    str(x[2]): hashlib.sha256(x[2].read_bytes()).hexdigest()
                    for x in (before, after, undo, redo, edited)
                },
                mp4=dict(
                    path=str(mp4),
                    sha256=hashlib.sha256(mp4.read_bytes()).hexdigest(),
                    fullDecode=True,
                    probe=probe,
                ),
            )
        except Exception as exc:
            report.update(error=str(exc), traceback=traceback.format_exc(), qmlWarnings=warnings)
        finally:
            media.shutdown()
            ctx.contextProperty("multicamController").shutdown()
            player.pauseSequence()
            window.close()
            app.quit()

    try:
        code = run_desktop(root / "data", on_ready=ready)
        report["exitCode"] = code
    finally:
        QAudioOutput.setVolume = original_volume
    (root / "result.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report["ok"] else 1
