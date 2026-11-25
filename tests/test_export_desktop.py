"""Fase 5 (lento): render MP4 real via ExportController.

Checkpoint da secao 97 em forma de teste: importar -> timeline ->
exportar com progresso, saida existe no disco.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtCore = pytest.importorskip("PySide6.QtCore")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.export_controller import ExportController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_suite import (  # noqa: E402
    AssetRelink,
    ClipCreate,
    GradePatch,
    ProjectCreate,
    SequenceNest,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def test_export_mp4_com_progresso(tmp_path):
    _app()
    origin = tmp_path / "orig.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=320x240:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-shortest",
            str(origin),
        ],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="EXP"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)
        timeline = TimelineController(suite)
        timeline.setProjectId(pid)
        assert timeline.addClipFromAsset("video", asset["assetId"], 0.0) is True

        export = ExportController(suite)
        export.setProjectId(pid)
        events: dict = {}
        loop = QtCore.QEventLoop()
        export.exportFinished.connect(lambda p: (events.update(path=p), loop.quit()))
        export.exportFailed.connect(lambda m: (events.update(error=m), loop.quit()))
        assert export.startExport("480p", "mp4", "cpu", 30.0, str(tmp_path / "out")) is True
        QtCore.QTimer.singleShot(180000, loop.quit)
        loop.exec()

        assert "error" not in events, events.get("error")
        assert export.property("state") == "done"
        assert export.property("progress") == 100
        out = Path(events["path"])
        assert out.is_file() and out.stat().st_size > 0
        # FASE 11: o render aparece no JobService como completed.
        from desktop.controllers.jobs_controller import JobsController

        jobs = JobsController(suite)
        jobs.setProjectId(pid)
        renders = [j for j in jobs.property("jobs") if j["kind"] == "render"]
        assert renders and renders[0]["status"] == "completed"
        assert renders[0]["progress"] == 100
        # FASE 10: arquivo existe, duracao correta, audio presente, reproduz.
        probe = subprocess.run(
            [
                FFPROBE,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,codec_name",
                "-of",
                "json",
                str(out),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        import json as _json

        info = _json.loads(probe.stdout)
        kinds = {s.get("codec_type") for s in info.get("streams", [])}
        assert {"video", "audio"} <= kinds
        assert abs(float(info["format"]["duration"]) - 1.0) < 0.3
        _app()
        from desktop.controllers.player_controller import PlayerController

        player = PlayerController()
        played: list = []
        ploop = QtCore.QEventLoop()
        player.mediaLoaded.connect(lambda: (played.append(True), ploop.quit()))
        player.errorOccurred.connect(lambda _m: ploop.quit())
        assert player.playFile(str(out)) is True
        QtCore.QTimer.singleShot(20000, ploop.quit)
        ploop.exec()
        assert played, "MP4 exportado nao reproduziu"
        player.stop()
    finally:
        shutdown_suite(suite)


def test_cancel_no_meio_do_render(tmp_path):
    _app()
    origin = tmp_path / "longo.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=30:size=320x240:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=30",
            "-shortest",
            str(origin),
        ],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="CANCEL"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)
        timeline = TimelineController(suite)
        timeline.setProjectId(pid)
        assert timeline.addClipFromAsset("video", asset["assetId"], 0.0) is True

        export = ExportController(suite)
        export.setProjectId(pid)
        assert export.startExport("480p", "mp4", "cpu", 30.0, str(tmp_path / "out")) is True
        # Segundo start com job ativo e barrado (guarda anti duplo render).
        assert export.startExport("480p", "mp4", "cpu", 30.0, str(tmp_path / "out")) is False
        # Cancela com o job ativo (30 s de video nao terminam em ms).
        assert export.cancelExport() is True
        idle = QtCore.QEventLoop()
        export.exportStateChanged.connect(
            lambda: idle.quit() if export.property("state") == "idle" else None
        )
        QtCore.QTimer.singleShot(30000, idle.quit)
        idle.exec()
        assert export.property("state") == "idle"
    finally:
        shutdown_suite(suite)


def test_export_de_sequencia_aninhada(tmp_path):
    """Itens 12/13: a sequencia aninhada expande no render e o video sai."""
    _app()
    from editor_suite import RenderCreate

    origin = tmp_path / "orig.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=10",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-shortest", str(origin),
        ],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="NEST"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)
        for inicio, ss, se in ((0.0, 0.0, 1.0), (1.0, 1.0, 2.0)):
            suite.add_clip(
                pid,
                ClipCreate(
                    expectedRevision=int(suite.get_project(pid)["revision"]),
                    track="video",
                    assetId=asset["assetId"],
                    sourceStart=ss,
                    sourceEnd=se,
                    timelineStart=inicio,
                ),
            )
        ids = [c["clipId"] for c in suite.get_project(pid)["clips"]]
        suite.nest_clips(
            pid,
            SequenceNest(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                clipIds=ids,
                name="Bloco",
            ),
        )
        current = suite.get_project(pid)
        job = suite.start_render(
            pid,
            RenderCreate(
                expectedRevision=current["revision"], profile="preview", encoder="cpu"
            ),
        )
        deadline = time.time() + 90
        state = suite.get_job(job["jobId"])
        while time.time() < deadline and state["status"] not in {
            "completed", "failed", "canceled"
        }:
            time.sleep(0.1)
            state = suite.get_job(job["jobId"])
        assert state["status"] == "completed", state.get("error")
        export = state["result"]["export"]
        path, _meta = suite.export_path(pid, export["exportId"])
        probe = suite._probe(path)
        assert probe["hasVideo"]
        assert abs(probe["duration"] - 2.0) < 0.5
    finally:
        shutdown_suite(suite)


def _render_preview(suite, pid):
    from editor_suite import RenderCreate

    current = suite.get_project(pid)
    job = suite.start_render(
        pid,
        RenderCreate(
            expectedRevision=current["revision"], profile="preview", encoder="cpu"
        ),
    )
    deadline = time.time() + 90
    state = suite.get_job(job["jobId"])
    while time.time() < deadline and state["status"] not in {
        "completed", "failed", "canceled"
    }:
        time.sleep(0.1)
        state = suite.get_job(job["jobId"])
    assert state["status"] == "completed", state.get("error")
    export = state["result"]["export"]
    path, _meta = suite.export_path(pid, export["exportId"])
    return suite._probe(path)


def _asset_2s(tmp_path):
    origin = tmp_path / "orig.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=10",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-shortest", str(origin),
        ],
        check=True,
    )
    return origin


def test_export_reverse(tmp_path):
    """Item 18: clipe reverso renderiza e mantem a duracao."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="REV"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                track="video",
                assetId=asset["assetId"],
                sourceStart=0.0,
                sourceEnd=1.0,
                timelineStart=0.0,
                reverse=True,
            ),
        )
        probe = _render_preview(suite, pid)
        assert probe["hasVideo"]
        assert abs(probe["duration"] - 1.0) < 0.5
    finally:
        shutdown_suite(suite)


def test_export_freeze_ignora_velocidade(tmp_path):
    """Item 18: congelado segura a duracao cheia mesmo com speed=2."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="FRZ"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                track="video",
                assetId=asset["assetId"],
                sourceStart=0.0,
                sourceEnd=1.0,
                timelineStart=0.0,
                speed=2.0,
                freeze=True,
            ),
        )
        probe = _render_preview(suite, pid)
        assert probe["hasVideo"]
        # Sem o freeze, speed=2 daria 0.5 s; congelado mantem 1 s.
        assert abs(probe["duration"] - 1.0) < 0.5
    finally:
        shutdown_suite(suite)


def test_export_optical_flow_camera_lenta(tmp_path):
    """Item 19: camera lenta com optical flow rende e dobra a duracao."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="OF"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                track="video",
                assetId=asset["assetId"],
                sourceStart=0.0,
                sourceEnd=1.0,
                timelineStart=0.0,
                speed=0.5,
                timeInterpolation="optical_flow",
            ),
        )
        probe = _render_preview(suite, pid)
        assert probe["hasVideo"]
        # 1 s de fonte a 0.5x = 2 s de saida.
        assert abs(probe["duration"] - 2.0) < 0.6
    finally:
        shutdown_suite(suite)


def test_export_speed_ramp(tmp_path):
    """Item 18: speed ramp por degraus muda a duracao de saida."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="RAMP"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                track="video",
                assetId=asset["assetId"],
                sourceStart=0.0,
                sourceEnd=1.0,
                timelineStart=0.0,
                speed=1.0,
                speedRamp=[
                    {"t": 0.0, "speed": 1.0},
                    {"t": 0.5, "speed": 0.5},
                ],
            ),
        )
        probe = _render_preview(suite, pid)
        assert probe["hasVideo"]
        # 0-0.5 s a 1x (0,5 s de fonte) + 0,5 s de fonte a 0.5x (1 s) = 1,5 s.
        assert abs(probe["duration"] - 1.5) < 0.5
    finally:
        shutdown_suite(suite)


def test_detect_scenes_com_corte(tmp_path):
    """Item 21: um corte duro em 1 s e detectado."""
    _app()
    origin = tmp_path / "cut.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1:r=10",
            "-f", "lavfi", "-i", "color=c=white:s=160x120:d=1:r=10",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map", "[v]", "-pix_fmt", "yuv420p", str(origin),
        ],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="SCN"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)
        info = suite.detect_asset_scenes(pid, asset["assetId"], 0.3)
        assert info["count"] >= 1
        assert any(
            abs(item["time"] - 1.0) < 0.4 for item in info["scenes"]
        ), info["scenes"]
    finally:
        shutdown_suite(suite)


def test_auto_relink(tmp_path):
    """Item 142: reconecta os ausentes procurando pelo nome numa pasta."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="AUTO"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        caminho, _meta = suite.asset_path(pid, asset["assetId"])
        pasta = tmp_path / "achados"
        pasta.mkdir()
        shutil.copy2(caminho, pasta / str(asset["name"]))
        caminho.unlink()
        assert suite.offline_media(pid)["count"] == 1
        info = suite.auto_relink(pid, str(pasta))
        assert info["count"] == 1
        assert suite.offline_media(pid)["count"] == 0
    finally:
        shutdown_suite(suite)


def test_detect_black_frames(tmp_path):
    """Item 348: um trecho preto no fim e detectado."""
    _app()
    origin = tmp_path / "bk.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=160x120:d=1:r=10",
            "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1:r=10",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map", "[v]", "-pix_fmt", "yuv420p", str(origin),
        ],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="BLK"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)
        info = suite.detect_asset_black_frames(pid, asset["assetId"], 0.3, 0.10)
        assert info["count"] >= 1
        assert any(
            abs(item["start"] - 1.0) < 0.4 for item in info["blackFrames"]
        ), info["blackFrames"]
    finally:
        shutdown_suite(suite)


def test_relink_media(tmp_path):
    """Item 141: reconecta um asset offline a um arquivo do disco."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="RELINK"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        caminho, _meta = suite.asset_path(pid, asset["assetId"])
        copia = tmp_path / "novo.mp4"
        shutil.copy2(caminho, copia)
        caminho.unlink()
        assert suite.offline_media(pid)["count"] == 1
        suite.relink_media(
            pid,
            asset["assetId"],
            AssetRelink(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                path=str(copia),
            ),
        )
        assert suite.offline_media(pid)["count"] == 0
    finally:
        shutdown_suite(suite)


def test_create_subclip(tmp_path):
    """Item 246/306: recorta um trecho do asset como novo asset."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="SUB"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        sub = suite.create_subclip(pid, asset["assetId"], 0.5, 1.0)
        assert sub["source"] == "subclip"
        assert sub["clipRange"] == {"start": 0.5, "duration": 1.0}
        assert abs(float(sub["duration"]) - 1.0) < 0.35
    finally:
        shutdown_suite(suite)


def test_export_com_tone_map(tmp_path):
    """Item 48: HDR->SDR (zscale+tonemap) renderiza de ponta a ponta."""
    _app()
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="TMAP"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, _asset_2s(tmp_path))
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                track="video",
                assetId=asset["assetId"],
                sourceStart=0.0,
                sourceEnd=1.0,
                timelineStart=0.0,
            ),
        )
        suite.set_grade(
            pid,
            GradePatch(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                toneMap="hdr_to_sdr",
            ),
        )
        probe = _render_preview(suite, pid)
        assert probe["hasVideo"]
    finally:
        shutdown_suite(suite)


def test_add_scene_cuts_divide_o_clipe(tmp_path):
    """Item 21 (Add Cuts): o clipe vira dois nos cortes detectados."""
    _app()
    origin = tmp_path / "cut.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1:r=10",
            "-f", "lavfi", "-i", "color=c=white:s=160x120:d=1:r=10",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map", "[v]", "-pix_fmt", "yuv420p", str(origin),
        ],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="CUTS"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=int(suite.get_project(pid)["revision"]),
                track="video",
                assetId=asset["assetId"],
                sourceStart=0.0,
                sourceEnd=2.0,
                timelineStart=0.0,
            ),
        )
        clip_id = suite.get_project(pid)["clips"][0]["clipId"]
        info = suite.add_scene_cuts(pid, asset["assetId"], clip_id, 0.3)
        assert info["cuts"] >= 1
        assert info["clips"] == 2
    finally:
        shutdown_suite(suite)


def test_export_somente_regiao_in_out(tmp_path):
    """Item 364 (Render In/Out): so a janela marcada na timeline sai no arquivo.

    Caminho real do usuario: playhead + I/O na TimelineController, opcao
    ligada no ExportController e duracao medida com FFprobe — a timeline tem
    1 s, a regiao 0.25-0.75 e o arquivo tem de ter ~0.5 s.
    """
    _app()
    import json as _json

    origin = tmp_path / "regiao.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=1:size=320x240:rate=10",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-shortest", str(origin),
        ],
        check=True,
    )
    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="REGIAO"))
        pid = project["projectId"]
        asset = suite.add_local_file(pid, origin)
        timeline = TimelineController(suite)
        timeline.setProjectId(pid)
        assert timeline.addClipFromAsset("video", asset["assetId"], 0.0) is True

        # A regiao nasce exatamente como o usuario marca: playhead + I/O.
        timeline.setPlayhead(0.25)
        assert timeline.setRegionIn() is True
        timeline.setPlayhead(0.75)
        assert timeline.setRegionOut() is True

        export = ExportController(suite)
        export.setProjectId(pid)
        export.refreshRegion()  # o dialogo faz isso ao abrir (onOpened)
        regiao = export.property("region")
        assert abs(float(regiao["in"]) - 0.25) < 0.05, regiao
        assert abs(float(regiao["out"]) - 0.75) < 0.05, regiao
        export.setRegionOnly(True)

        events: dict = {}
        loop = QtCore.QEventLoop()
        export.exportFinished.connect(lambda p: (events.update(path=p), loop.quit()))
        export.exportFailed.connect(lambda m: (events.update(error=m), loop.quit()))
        assert export.startExport("480p", "mp4", "cpu", 30.0, str(tmp_path / "out")) is True
        QtCore.QTimer.singleShot(180000, loop.quit)
        loop.exec()

        assert "error" not in events, events.get("error")
        out = Path(events["path"])
        assert out.is_file() and out.stat().st_size > 0

        probe = subprocess.run(
            [
                FFPROBE, "-v", "error",
                "-show_entries", "format=duration:stream=codec_type",
                "-of", "json", str(out),
            ],
            capture_output=True, text=True, check=True,
        )
        info = _json.loads(probe.stdout)
        duracao = float(info["format"]["duration"])
        assert abs(duracao - 0.5) < 0.15, f"esperava ~0.5 s de regiao, veio {duracao}"
        kinds = {s.get("codec_type") for s in info.get("streams", [])}
        assert "video" in kinds
    finally:
        shutdown_suite(suite)

@pytest.mark.parametrize("encoder,tvbox,region", [("cpu",False,False), ("cpu",True,False), ("cpu",False,True), ("nvenc",False,False)])
def test_export_size_real_video_preserves_duration_audio(tmp_path, encoder, tvbox, region):
    import json
    from editor_suite import RegionPatch
    _app()
    origin = tmp_path / "size-source.mp4"
    subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=640x360:rate=30:duration=8", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=8", "-c:v", "libx264", "-c:a", "aac", str(origin)], check=True)
    suite = create_suite(tmp_path / "suite")
    try:
        pid = suite.create_project(ProjectCreate(name="Tamanho",width=640,height=360,fps=30))["projectId"]
        asset = suite.add_local_file(pid, origin)
        timeline = TimelineController(suite)
        timeline.setProjectId(pid)
        assert timeline.addClipFromAsset("video",asset["assetId"],0)
        if region:
            suite.set_region(pid,RegionPatch(expectedRevision=suite.get_project(pid)["revision"],regionIn=2,regionOut=6))
        ctl = ExportController(suite)
        ctl.setProjectId(pid)
        ctl.setRegionOnly(region)
        ctl.setTvBoxMode(tvbox)
        if encoder == "nvenc" and not ctl.exportOptions()["nvencAvailable"]:
            pytest.skip("NVENC indisponível")
        assert ctl.startExport("source","mp4",encoder,30,str(tmp_path),"equilibrado",0.7)
        deadline = time.monotonic()+90
        while ctl.state == "working" and time.monotonic()<deadline:
            QtCore.QCoreApplication.processEvents()
            ctl._poll()
            time.sleep(0.02)
        assert ctl.state == "done", ctl.message
        output = Path(ctl.outputPath)
        assert 0 < output.stat().st_size <= 700_000
        probe = json.loads(subprocess.check_output([FFPROBE,"-v","error","-show_format","-show_streams","-of","json",str(output)]))
        assert float(probe["format"]["duration"]) == pytest.approx(4 if region else 8,abs=0.15)
        assert {s["codec_type"] for s in probe["streams"]} >= {"video","audio"}
        subprocess.run([FFMPEG,"-v","error","-xerror","-i",str(output),"-f","null","-"],check=True,capture_output=True)
    finally:
        shutdown_suite(suite)
