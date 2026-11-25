"""Testes das ondas 0 a 3 do plano NLE.

Cobre o que o cliente faz de verdade: dividir, desfazer, reordenar, aplicar
efeito/velocidade/transicao e ver o preview -- tudo sem IA.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
import unittest
import unittest.mock
import wave
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from editor_suite import (
    ClipCreate,
    ClipPatch,
    ClipReorder,
    ClipSplit,
    EditorSuite,
    EditorSuiteError,
    PreviewCreate,
    ProjectCreate,
    ProjectRestore,
    RenderCreate,
    TrackCreate,
)


class NleTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        self.ffprobe = shutil.which("ffprobe") or "ffprobe"
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=self.ffmpeg,
            ffprobe=self.ffprobe,
            max_upload_bytes=32 * 1024 * 1024,
        )

    def tearDown(self):
        self.suite.shutdown()
        self.temp_dir.cleanup()

    # -- fabricas ---------------------------------------------------------

    def _new_project(self, name: str = "Corte"):
        return self.suite.create_project(
            ProjectCreate(name=name, width=320, height=240, fps=24)
        )

    def _make_video(self, path: Path, duration: float = 2.0, with_audio: bool = True, color: str = "#224466"):
        command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
        command += ["-f", "lavfi", "-i", f"color=c={color}:s=320x240:d={duration}:r=24"]
        if with_audio:
            command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}"]
        command += ["-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
        command += ["-c:a", "aac"] if with_audio else []
        command += [str(path)]
        subprocess.run(command, check=True, timeout=60)

    def _make_audio(self, path: Path, duration: float = 2.0):
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(44100)
            handle.writeframes(b"\x00\x00" * int(44100 * duration))

    def _upload_video(self, project_id: str, name: str = "cena.mp4", **kwargs):
        source = self.root / name
        self._make_video(source, **kwargs)
        payload = source.read_bytes()
        return self.suite.add_upload(
            project_id,
            SimpleNamespace(
                filename=name,
                content_type="video/mp4",
                file=BytesIO(payload),
            ),
        )

    def _upload_audio(self, project_id: str, name: str = "voz.wav"):
        source = self.root / name
        self._make_audio(source)
        return self.suite.add_upload(
            project_id,
            SimpleNamespace(filename=name, content_type="audio/wav", file=BytesIO(source.read_bytes())),
        )

    def _add_video_clip(self, project, asset, **extra):
        # O upload ja gravou o projeto: a revisao que temos na mao esta
        # obsoleta, entao relemos antes de enviar expectedRevision.
        project = self.suite.get_project(project["projectId"])
        body = {"track": "video", "assetId": asset["assetId"]}
        body.update(extra)
        return self.suite.add_clip(
            project["projectId"],
            ClipCreate(expectedRevision=project["revision"], **body),
        )

    def _wait_job(self, job_id: str, timeout: float = 90.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = self.suite.get_job(job_id)
            if state["status"] in {"completed", "failed", "canceled", "interrupted"}:
                return state
            time.sleep(0.05)
        return self.suite.get_job(job_id)

    def _render(self, project, **extra) -> dict:
        body = {"profile": "preview", "encoder": "cpu"}
        body.update(extra)
        job = self.suite.start_render(
            project["projectId"],
            RenderCreate(expectedRevision=project["revision"], **body),
        )
        state = self._wait_job(job["jobId"])
        self.assertEqual(state["status"], "completed", state.get("error") or state.get("message"))
        return state

    # -- 1.1 dividir clipe ------------------------------------------------

    def test_split_video_clip_in_two(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=4.0)
        project = self._add_video_clip(project, asset)

        project = self.suite.split_clip(
            project["projectId"],
            project["clips"][0]["clipId"],
            ClipSplit(expectedRevision=project["revision"], atSeconds=1.5),
        )
        clips = project["clips"]
        self.assertEqual(len(clips), 2)
        self.assertAlmostEqual(clips[0]["duration"], 1.5, places=3)
        self.assertAlmostEqual(clips[0]["timelineStart"], 0.0, places=3)
        self.assertAlmostEqual(clips[1]["timelineStart"], 1.5, places=3)
        self.assertAlmostEqual(clips[1]["duration"], 2.5, places=3)
        self.assertAlmostEqual(project["duration"], 4.0, places=2)

    def test_split_rejects_edges(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=2.0)
        project = self._add_video_clip(project, asset)
        clip_id = project["clips"][0]["clipId"]
        for at in (0.0, 0.01, 1.97, 5.0):
            with self.assertRaises(EditorSuiteError) as ctx:
                self.suite.split_clip(
                    project["projectId"],
                    clip_id,
                    ClipSplit(expectedRevision=project["revision"], atSeconds=at),
                )
            self.assertEqual(ctx.exception.code, "INVALID_SPLIT_POINT")

    def test_split_text_clip(self):
        project = self._new_project()
        project = self.suite.add_clip(
            project["projectId"],
            ClipCreate(
                expectedRevision=project["revision"],
                track="text",
                text="Legenda manual",
                timelineStart=1.0,
                duration=4.0,
            ),
        )
        project = self.suite.split_clip(
            project["projectId"],
            project["clips"][0]["clipId"],
            ClipSplit(expectedRevision=project["revision"], atSeconds=2.0),
        )
        self.assertEqual(len(project["clips"]), 2)
        self.assertEqual(project["clips"][0]["text"], "Legenda manual")
        self.assertEqual(project["clips"][1]["text"], "Legenda manual")
        self.assertAlmostEqual(project["clips"][1]["timelineStart"], 2.0, places=3)

    def test_split_second_half_does_not_inherit_transition(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=4.0)
        project = self._add_video_clip(
            project, asset, transitionIn={"type": "fade", "duration": 0.5}
        )
        project = self.suite.split_clip(
            project["projectId"],
            project["clips"][0]["clipId"],
            ClipSplit(expectedRevision=project["revision"], atSeconds=2.0),
        )
        self.assertIsNotNone(project["clips"][0]["transitionIn"])
        self.assertIsNone(project["clips"][1]["transitionIn"])

    # -- 1.2 desfazer por snapshot ----------------------------------------

    def test_undo_round_trip(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=3.0)
        project = self._add_video_clip(project, asset)
        snapshot = {key: value for key, value in project.items()}

        project = self.suite.split_clip(
            project["projectId"],
            project["clips"][0]["clipId"],
            ClipSplit(expectedRevision=project["revision"], atSeconds=1.0),
        )
        self.assertEqual(len(project["clips"]), 2)

        restored = self.suite.restore_project(
            project["projectId"],
            ProjectRestore(expectedRevision=project["revision"], project=snapshot),
        )
        self.assertEqual(len(restored["clips"]), 1)
        # Grava como revisao nova: nunca volta a revisao antiga.
        self.assertGreater(restored["revision"], project["revision"])

    def test_restore_revalidates_clips(self):
        project = self._new_project()
        bad = {"projectId": project["projectId"], "name": "x", "clips": [{"track": "video"}]}
        with self.assertRaises(EditorSuiteError):
            self.suite.restore_project(
                project["projectId"],
                ProjectRestore(expectedRevision=project["revision"], project=bad),
            )
        bad_duration = {
            "projectId": project["projectId"],
            "clips": [{"clipId": "a" * 32, "track": "text", "text": "oi", "duration": 0.0}],
        }
        with self.assertRaises(EditorSuiteError):
            self.suite.restore_project(
                project["projectId"],
                ProjectRestore(expectedRevision=project["revision"], project=bad_duration),
            )

    def test_restore_rejects_other_project(self):
        project = self._new_project()
        with self.assertRaises(EditorSuiteError) as ctx:
            self.suite.restore_project(
                project["projectId"],
                ProjectRestore(
                    expectedRevision=project["revision"], project={"projectId": "b" * 32}
                ),
            )
        self.assertEqual(ctx.exception.code, "INVALID_PROJECT")

    # -- 1.5 reordenar ----------------------------------------------------

    def test_reorder_is_one_revision(self):
        project = self._new_project()
        asset_a = self._upload_video(project["projectId"], "a.mp4", duration=2.0)
        asset_b = self._upload_video(project["projectId"], "b.mp4", duration=2.0)
        project = self._add_video_clip(project, asset_a)
        project = self._add_video_clip(project, asset_b)
        first, second = [clip["clipId"] for clip in project["clips"]]
        revision = project["revision"]

        project = self.suite.reorder_clips(
            project["projectId"],
            ClipReorder(expectedRevision=revision, clipIds=[second, first]),
        )
        self.assertEqual(project["revision"], revision + 1)
        self.assertEqual([clip["clipId"] for clip in project["clips"]], [second, first])
        self.assertAlmostEqual(project["clips"][1]["timelineStart"], 2.0, places=3)

    def test_reorder_rejects_unknown_clip(self):
        project = self._new_project()
        with self.assertRaises(EditorSuiteError) as ctx:
            self.suite.reorder_clips(
                project["projectId"],
                ClipReorder(expectedRevision=project["revision"], clipIds=["x" * 32]),
            )
        self.assertEqual(ctx.exception.code, "CLIP_NOT_FOUND")

    # -- 2.2 transicoes ---------------------------------------------------

    def test_render_with_transition_shortens_output(self):
        project = self._new_project()
        asset_a = self._upload_video(project["projectId"], "a.mp4", duration=2.0)
        asset_b = self._upload_video(project["projectId"], "b.mp4", duration=2.0)
        project = self._add_video_clip(project, asset_a)
        project = self._add_video_clip(
            project, asset_b, transitionIn={"type": "fade", "duration": 0.5}
        )
        self.assertAlmostEqual(project["duration"], 3.5, places=2)

        state = self._render(project)
        export = state["result"]["export"]
        self.assertAlmostEqual(float(export["duration"]), 3.5, delta=0.35)

    def test_three_clips_with_two_transitions(self):
        """O caso que quebrou o xfade: o segundo da cadeia exige timebase igual."""
        project = self._new_project()
        assets = [
            self._upload_video(project["projectId"], f"c{index}.mp4", duration=2.0)
            for index in range(3)
        ]
        for index, asset in enumerate(assets):
            extra = {}
            if index:
                extra["transitionIn"] = {"type": "fade", "duration": 0.4}
            project = self._add_video_clip(project, asset, **extra)
        self.assertAlmostEqual(project["duration"], 6.0 - 0.8, places=2)

        state = self._render(project)
        export = state["result"]["export"]
        self.assertAlmostEqual(float(export["duration"]), 5.2, delta=0.4)

    def test_render_with_transition_keeps_audio(self):
        project = self._new_project()
        asset_a = self._upload_video(project["projectId"], "a.mp4", duration=2.0)
        asset_b = self._upload_video(project["projectId"], "b.mp4", duration=2.0)
        project = self._add_video_clip(project, asset_a)
        project = self._add_video_clip(
            project, asset_b, transitionIn={"type": "fade", "duration": 0.4}
        )
        state = self._render(project)
        export = state["result"]["export"]
        path, _meta = self.suite.export_path(project["projectId"], export["exportId"])
        probe = self.suite._probe(path)
        self.assertTrue(probe["hasAudio"], "a transicao nao pode silenciar o video")

    # -- 0.7 audio do proprio clipe de video -------------------------------

    def test_video_clip_audio_reaches_the_render(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=2.0, with_audio=True)
        project = self._add_video_clip(project, asset)
        state = self._render(project)
        export = state["result"]["export"]
        path, _meta = self.suite.export_path(project["projectId"], export["exportId"])
        self.assertTrue(self.suite._probe(path)["hasAudio"])

    # -- 3.1 / 3.2 efeitos e velocidade ------------------------------------

    def test_effects_and_speed_survive_normalization(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=2.0)
        project = self._add_video_clip(project, asset)
        clip_id = project["clips"][0]["clipId"]
        project = self.suite.patch_clip(
            project["projectId"],
            clip_id,
            ClipPatch(
                expectedRevision=project["revision"],
                speed=2.0,
                effects=[{"type": "brightness", "value": 0.2}, {"type": "blur", "value": 1.5}],
            ),
        )
        clip = project["clips"][0]
        self.assertEqual(clip["speed"], 2.0)
        self.assertEqual(len(clip["effects"]), 2)
        # Velocidade 2x corta a duracao pela metade.
        self.assertAlmostEqual(project["duration"], 1.0, places=2)

    def test_render_with_effects_and_speed(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=2.0)
        project = self._add_video_clip(project, asset)
        project = self.suite.patch_clip(
            project["projectId"],
            project["clips"][0]["clipId"],
            ClipPatch(
                expectedRevision=project["revision"],
                speed=2.0,
                effects=[{"type": "saturation", "value": 1.4}, {"type": "vignette", "value": 0.5}],
            ),
        )
        state = self._render(project)
        self.assertAlmostEqual(
            float(state["result"]["export"]["duration"]), 1.0, delta=0.3
        )

    def test_clear_effects_and_transition(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=2.0)
        project = self._add_video_clip(
            project,
            asset,
            effects=[{"type": "blur", "value": 1.0}],
            transitionIn={"type": "fade", "duration": 0.5},
        )
        self.assertTrue(project["clips"][0]["effects"])
        project = self.suite.patch_clip(
            project["projectId"],
            project["clips"][0]["clipId"],
            ClipPatch(
                expectedRevision=project["revision"],
                clearEffects=True,
                clearTransition=True,
            ),
        )
        self.assertEqual(project["clips"][0]["effects"], [])
        self.assertIsNone(project["clips"][0]["transitionIn"])

    # -- 2.1 preview -------------------------------------------------------

    def test_preview_does_not_change_revision(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=2.0)
        project = self._add_video_clip(project, asset)
        revision = project["revision"]

        self.assertIsNone(self.suite.preview_state(project["projectId"]))
        job = self.suite.start_preview(
            project["projectId"], PreviewCreate(expectedRevision=revision)
        )
        state = self._wait_job(job["jobId"])
        self.assertEqual(state["status"], "completed", state.get("error") or state.get("message"))

        preview = self.suite.preview_state(project["projectId"])
        self.assertIsNotNone(preview)
        self.assertEqual(preview["revision"], revision)
        # O preview NAO pode tocar no projeto, senao invalida a si mesmo.
        self.assertEqual(self.suite.get_project(project["projectId"])["revision"], revision)
        self.assertTrue(self.suite.preview_file(project["projectId"]).is_file())

    def test_newer_preview_supersedes_older(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=2.0)
        project = self._add_video_clip(project, asset)
        first = self.suite.start_preview(
            project["projectId"], PreviewCreate(expectedRevision=project["revision"])
        )
        project = self.suite.patch_clip(
            project["projectId"],
            project["clips"][0]["clipId"],
            ClipPatch(expectedRevision=project["revision"], volume=0.4),
        )
        second = self.suite.start_preview(
            project["projectId"], PreviewCreate(expectedRevision=project["revision"])
        )
        self.assertNotEqual(first["jobId"], second["jobId"])
        state = self._wait_job(second["jobId"])
        self.assertEqual(state["status"], "completed", state.get("error") or state.get("message"))
        # O preview anterior foi cancelado; esperamos ele terminar tambem,
        # senao o worker ainda esta gravando quando o teste desmonta.
        self._wait_job(first["jobId"])
        self.assertEqual(
            self.suite.preview_state(project["projectId"])["revision"], project["revision"]
        )

    # -- Fase 1B: empilhar multiplas faixas de video no render ------------

    def _extract_frame_means(self, out: Path, t: float):
        """Devolve (r_mean, g_mean, b_mean) de um frame em t (rawvideo rgb24)."""
        raw = subprocess.run(
            [self.ffmpeg, "-hide_banner", "-y", "-ss", f"{t}", "-i", str(out),
             "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
            capture_output=True, check=True,
        )
        data = raw.stdout
        n = len(data) // 3
        r = sum(data[0::3]) / n
        g = sum(data[1::3]) / n
        b = sum(data[2::3]) / n
        return r, g, b

    def test_render_empilha_duas_faixas_de_video(self):
        """V1 (vermelho, 0..2s) e V2 (verde, 1..3s) empilhadas.

        Em 0,5s so a V1 esta visivel (vermelho); em 1,5s a V2 esta por cima
        (verde). E a prova de ponta a ponta de que o render.py agrupa por
        trackId e chama o empilhamento RGBA -- nao so o construtor puro.
        """
        project = self._new_project()
        a1 = self._upload_video(project["projectId"], name="v1.mp4", duration=2.0, with_audio=True, color="red")
        project = self._add_video_clip(project, a1, timelineStart=0.0)

        # Cria a faixa V2 e poe o clipe verde por cima.
        self.suite.add_track(
            project["projectId"], TrackCreate(expectedRevision=project["revision"], kind="video")
        )
        a2 = self._upload_video(project["projectId"], name="v2.mp4", duration=2.0, with_audio=True, color="green")
        project = self.suite.get_project(project["projectId"])
        project = self.suite.add_clip(
            project["projectId"],
            ClipCreate(
                expectedRevision=project["revision"], track="video",
                trackId="video:2", assetId=a2["assetId"], timelineStart=1.0,
            ),
        )

        state = self._render(project, profile="preview", encoder="cpu")
        out, _info = self.suite.export_path(project["projectId"], state["result"]["export"]["exportId"])
        self.assertTrue(out.is_file() and out.stat().st_size > 0)

        r05, g05, b05 = self._extract_frame_means(out, 0.5)
        self.assertGreater(r05, g05 + 30)
        self.assertGreater(r05, b05 + 30)
        r15, g15, b15 = self._extract_frame_means(out, 1.5)
        self.assertGreater(g15, r15 + 30)
        self.assertGreater(g15, b15 + 30)

        # O audio das DUAS faixas entra no mix (Fase 1B): mesmo mudando a V1,
        # o da V2 ainda esta la. Probe confirma stream de audio presente.
        probe = subprocess.run(
            [self.ffprobe, "-v", "error", "-show_entries", "stream=codec_type",
             "-of", "json", str(out)],
            capture_output=True, text=True, check=True,
        )
        import json as _json

        kinds = {s["codec_type"] for s in _json.loads(probe.stdout).get("streams", [])}
        self.assertIn("audio", kinds)

    # -- 0.4 job nunca fica preso -------------------------------------------

    def test_failed_worker_leaves_terminal_state(self):
        project = self._new_project()
        job = self.suite._create_job(project["projectId"], "render", "teste")

        def boom():
            raise RuntimeError("estourou")

        with self.assertRaises(RuntimeError):
            try:
                boom()
            finally:
                self.suite._finalize_job(job["jobId"])
        state = self.suite.get_job(job["jobId"])
        self.assertIn(state["status"], {"failed", "interrupted"})
        self.assertIsNotNone(state["error"])
        self.assertNotEqual(state["status"], "running")

    # -- 0.2 upload sem segurar o lock global -------------------------------

    def test_upload_does_not_hold_the_global_lock(self):
        import threading

        import editor_core.assets as assets_module

        project = self._new_project()
        source = self.root / "lock.mp4"
        self._make_video(source, duration=1.0)
        upload = SimpleNamespace(
            filename="lock.mp4", content_type="video/mp4", file=BytesIO(source.read_bytes())
        )
        started = threading.Event()
        release = threading.Event()
        real_copy = assets_module._bounded_copy

        def slow_copy(target_upload, target, max_bytes):
            started.set()
            release.wait(10)
            return real_copy(target_upload, target, max_bytes)

        worker = None
        with unittest.mock.patch.object(assets_module, "_bounded_copy", slow_copy):
            worker = threading.Thread(
                target=lambda: self.suite.add_upload(project["projectId"], upload)
            )
            worker.start()
            self.assertTrue(started.wait(10), "a copia nao comecou")
            # Se o lock estivesse preso durante a copia de um arquivo grande,
            # a interface inteira congelaria — isto prova que nao esta.
            acquired = self.suite.lock.acquire(timeout=0.5)
            if acquired:
                self.suite.lock.release()
            release.set()
            worker.join(10)
        self.assertTrue(acquired, "o lock global ficou preso durante o upload")

    # -- limpeza do upload nunca mascara o erro real ------------------------

    def test_upload_invalido_nao_mascara_o_erro_original(self):
        """Se a remocao do temporario falhar, o erro original deve sobreviver.

        O caso real: um arquivo que nao e video falhava com INVALID_MEDIA,
        mas o ``unlink`` da limpeza levantava OSError e o usuario recebia
        "operacao de exclusao falhou" em vez do motivo verdadeiro.
        """
        project = self._new_project()
        upload = SimpleNamespace(
            filename="falso.mp4",
            content_type="video/mp4",
            file=BytesIO(b"isto nao e um video"),
        )

        def unlink_que_falha(self, *args, **kwargs):
            raise OSError("[safe-delete] falha simulada")

        with unittest.mock.patch.object(Path, "unlink", unlink_que_falha):
            with self.assertRaises(EditorSuiteError) as ctx:
                self.suite.add_upload(project["projectId"], upload)

        self.assertEqual(ctx.exception.code, "INVALID_MEDIA")
        self.assertNotIsInstance(ctx.exception, OSError)

    def test_discard_temp_ignora_falha_de_remocao(self):
        """``_discard_temp`` e best-effort: nunca levanta."""
        import editor_core.common as common_module

        class PathFalso:
            def unlink(self, missing_ok=False):
                raise OSError("sem permissao")

        common_module._discard_temp(PathFalso())  # nao deve levantar

    # -- 0.5 nenhum processo filho sobrevive ---------------------------------

    def test_shutdown_terminates_registered_processes(self):
        import subprocess
        import sys

        job = self.suite._create_job("x" * 32, "render", "teste")
        process = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(120)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.suite.register_process(job["jobId"], process)
        self.assertEqual(self.suite.shutdown(timeout=5), 1)
        self.assertIsNotNone(process.poll(), "o processo filho sobreviveu ao shutdown")

    # -- 1.6 / 3.3 texto manual ---------------------------------------------

    def test_manual_text_clip_renders(self):
        project = self._new_project()
        asset = self._upload_video(project["projectId"], duration=3.0)
        project = self._add_video_clip(project, asset)
        project = self.suite.add_clip(
            project["projectId"],
            ClipCreate(
                expectedRevision=project["revision"],
                track="text",
                text="Legenda escrita a mao",
                timelineStart=0.5,
                duration=2.0,
            ),
        )
        state = self._render(project)
        self.assertEqual(state["status"], "completed", state.get("error") or state.get("message"))


    # -- excluir projeto ----------------------------------------------------

    def test_delete_project_remove_pasta_e_indice(self):
        project = self._new_project("Temporario")
        asset = self._upload_video(project["projectId"], duration=1.0)
        self._add_video_clip(project, asset)
        project_dir = self.suite._project_dir(project["projectId"])
        self.assertTrue(project_dir.exists())

        result = self.suite.delete_project(project["projectId"])

        self.assertTrue(result["ok"])
        self.assertFalse(project_dir.exists(), "a pasta do projeto ficou no disco")
        listed = self.suite.list_projects(1, 100)
        self.assertNotIn(
            project["projectId"],
            [item["projectId"] for item in listed["items"]],
        )
        with self.assertRaises(EditorSuiteError) as caught:
            self.suite.get_project(project["projectId"])
        self.assertEqual(caught.exception.code, "NOT_FOUND")

    def test_delete_project_cancela_job_em_andamento(self):
        project = self._new_project("Com job")
        job = self.suite._create_job(project["projectId"], "render", "exportando")
        self.suite._update_job(job["jobId"], status="running")
        self.assertEqual(self.suite.get_job(job["jobId"])["status"], "running")

        self.suite.delete_project(project["projectId"])

        self.assertEqual(self.suite.get_job(job["jobId"])["status"], "canceling")

    def test_delete_project_inexistente_falha_com_404(self):
        with self.assertRaises(EditorSuiteError) as caught:
            self.suite.delete_project("f" * 32)
        self.assertEqual(caught.exception.code, "NOT_FOUND")
        self.assertEqual(caught.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
