"""Item 121 (lento): estilo de legenda no render e na mutacao.

Roda com ffmpeg real: monta um projeto com um clipe de video + um clipe de
legenda estilizado (amarelo, topo, sem caixa de fundo) e (1) confere que o
grafo de drawtext gerado carrega o estilo, (2) renderiza de verdade e confere
que o arquivo final e reproduzivel. Tambem valida a mutacao set_caption_style.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from editor_suite import ClipCreate, EditorSuite, EditorSuiteError, ProjectCreate


class CaptionStyleRenderTest(unittest.TestCase):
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
        self.temp_dir.cleanup()

    def _sample_video(self) -> bytes:
        target = self.root / "sample.mp4"
        subprocess.run(
            [
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=#223344:s=320x240:d=0.8:r=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=0.8",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(target),
            ],
            check=True, timeout=60,
        )
        return target.read_bytes()

    def _upload(self, project_id: str):
        from types import SimpleNamespace
        from io import BytesIO

        upload = SimpleNamespace(
            filename="Cena.mp4",
            content_type="video/mp4",
            file=BytesIO(self._sample_video()),
        )
        return self.suite.add_upload(project_id, upload)

    def _build_project_with_styled_caption(self, style, track="text"):
        project = self.suite.create_project(
            ProjectCreate(name="Legenda estilizada", width=320, height=240, fps=24)
        )
        asset = self._upload(project["projectId"])
        current = self.suite.get_project(project["projectId"])
        self.suite.add_clip(
            project["projectId"],
            ClipCreate(
                expectedRevision=current["revision"],
                track="video",
                assetId=asset["assetId"],
                sourceStart=0,
                sourceEnd=0.6,
            ),
        )
        current = self.suite.get_project(project["projectId"])
        self.suite.add_clip(
            project["projectId"],
            ClipCreate(
                expectedRevision=current["revision"],
                track=track,
                text="Legenda amarela no topo",
                timelineStart=0.05,
                duration=0.5,
            ),
        )
        # add_clip devolve o projeto decorado (sem clipId proprio), entao
        # recarrega e localiza o clipe de texto para obter id + revisao reais.
        current = self.suite.get_project(project["projectId"])
        text_clip = next(
            c for c in current["clips"] if c.get("track") == track
        )
        clip_id = text_clip["clipId"]
        # Aplica o estilo via mutacao (item 121) e confere persistencia.
        self.suite.set_caption_style(
            project["projectId"], [clip_id], style, current["revision"]
        )
        return project, clip_id

    def test_set_caption_style_persists(self):
        style = {
            "fontSize": 0.08, "fontColor": "#FFFF00FF", "position": "top",
            "safeArea": True, "background": False, "strokeWidth": 0,
            "animation": "none",
        }
        project, clip_id = self._build_project_with_styled_caption(style)
        loaded = self.suite.get_project(project["projectId"])
        clip = next(c for c in loaded["clips"] if c.get("clipId") == clip_id)
        self.assertEqual(clip["captionStyle"]["position"], "top")
        self.assertEqual(clip["captionStyle"]["fontColor"], "#ffff00ff")
        self.assertEqual(clip["captionStyle"]["background"], False)
        self.assertEqual(clip["captionStyle"]["strokeWidth"], 0)

    def test_render_command_carries_styled_drawtext(self):
        style = {
            "fontSize": 0.08, "fontColor": "#FFFF00FF", "position": "top",
            "safeArea": True, "background": False, "strokeWidth": 0,
            "animation": "none",
        }
        project, _clip_id = self._build_project_with_styled_caption(style)
        loaded = self.suite.get_project(project["projectId"])
        out = self.root / "out.mp4"
        work = self.root / "work"
        work.mkdir()
        cmd, _duration = self.suite._render_command(
            loaded, out, profile="preview", encoder="cpu", work_dir=work
        )
        cmd_text = " ".join(str(c) for c in cmd)
        self.assertIn("drawtext=", cmd_text)
        # Estilo: amarelo, topo, sem caixa de fundo.
        self.assertIn("fontcolor=0xffff00ff", cmd_text)
        self.assertIn("y=h*0.1000", cmd_text)
        self.assertNotIn("box=1", cmd_text)
        self.assertNotIn("borderw=", cmd_text)

    def test_render_command_inclui_faixa_de_legenda(self):
        """Item 122: clipe na faixa "caption" tambem entra no drawtext."""
        style = {
            "fontSize": 0.08, "fontColor": "#FFFF00FF", "position": "top",
            "safeArea": True, "background": False, "strokeWidth": 0,
            "animation": "none",
        }
        project, _clip_id = self._build_project_with_styled_caption(
            style, track="caption"
        )
        loaded = self.suite.get_project(project["projectId"])
        self.assertTrue(any(t.get("kind") == "caption" for t in loaded["tracks"]))
        caption = next(c for c in loaded["clips"] if c.get("track") == "caption")
        lane = next(
            t for t in loaded["tracks"] if t.get("trackId") == caption.get("trackId")
        )
        self.assertEqual(lane.get("kind"), "caption")
        out = self.root / "out.mp4"
        work = self.root / "work-caption"
        work.mkdir()
        cmd, _duration = self.suite._render_command(
            loaded, out, profile="preview", encoder="cpu", work_dir=work
        )
        self.assertIn("drawtext=", " ".join(str(c) for c in cmd))

    def test_burn_captions_false_omite_a_legenda(self):
        """Item 125: burnCaptions=False tira a legenda do grafo drawtext."""
        style = {
            "fontSize": 0.08, "fontColor": "#FFFF00FF", "position": "top",
            "safeArea": True, "background": False, "strokeWidth": 0,
            "animation": "none",
        }
        project, _clip_id = self._build_project_with_styled_caption(
            style, track="caption"
        )
        loaded = self.suite.get_project(project["projectId"])
        out = self.root / "out.mp4"
        work = self.root / "work-burn"
        work.mkdir()
        sem = self.suite._render_command(
            loaded, out, profile="preview", encoder="cpu", work_dir=work,
            spec={"container": "mp4", "burnCaptions": False},
        )[0]
        self.assertNotIn("drawtext=", " ".join(str(c) for c in sem))
        com = self.suite._render_command(
            loaded, out, profile="preview", encoder="cpu", work_dir=work,
            spec={"container": "mp4", "burnCaptions": True},
        )[0]
        self.assertIn("drawtext=", " ".join(str(c) for c in com))

    def test_export_com_sidecar_grava_arquivo_de_legenda(self):
        """Item 126: exportar com captionSidecar grava o .srt ao lado do MP4."""
        style = {
            "fontSize": 0.08, "fontColor": "#FFFF00FF", "position": "top",
            "safeArea": True, "background": False, "strokeWidth": 0,
            "animation": "none",
        }
        project, _clip_id = self._build_project_with_styled_caption(
            style, track="caption"
        )
        current = self.suite.get_project(project["projectId"])
        job = self.suite.start_render(
            project["projectId"],
            RenderCreateSafe(
                expectedRevision=current["revision"], profile="preview",
                encoder="cpu", captionSidecar="srt",
            ),
        )
        deadline = time.time() + 90
        state = self.suite.get_job(job["jobId"])
        while time.time() < deadline and state["status"] not in {
            "completed", "failed", "canceled"
        }:
            time.sleep(0.1)
            state = self.suite.get_job(job["jobId"])
        self.assertEqual(state["status"], "completed", state.get("error"))
        export = state["result"]["export"]
        sidecar = export.get("captionSidecar")
        self.assertIsNotNone(sidecar, "sidecar nao foi registrado no export")
        self.assertEqual(sidecar["format"], "srt")
        caminho = Path(sidecar["path"])
        self.assertTrue(caminho.is_file(), caminho)
        self.assertIn("Legenda amarela", caminho.read_text(encoding="utf-8"))

    def test_render_styled_caption_is_playable(self):
        style = {
            "fontSize": 0.08, "fontColor": "#FFFF00FF", "position": "top",
            "safeArea": True, "background": False, "strokeWidth": 0,
            "animation": "none",
        }
        project, _clip_id = self._build_project_with_styled_caption(style)
        current = self.suite.get_project(project["projectId"])
        job = self.suite.start_render(
            project["projectId"],
            RenderCreateSafe(expectedRevision=current["revision"], profile="preview", encoder="cpu"),
        )
        deadline = time.time() + 60
        state = self.suite.get_job(job["jobId"])
        while time.time() < deadline and state["status"] not in {
            "completed", "failed", "canceled"
        }:
            time.sleep(0.1)
            state = self.suite.get_job(job["jobId"])
        self.assertEqual(state["status"], "completed", state.get("error"))
        export = state["result"]["export"]
        path, _meta = self.suite.export_path(project["projectId"], export["exportId"])
        self.assertGreater(path.stat().st_size, 1000)
        probe = self.suite._probe(path)
        self.assertTrue(probe["hasVideo"])
        self.assertGreater(probe["duration"], 0.4)


def RenderCreateSafe(**kwargs):
    """RenderCreate sem importar o modelo no topo do modulo (evita circular)."""
    from editor_suite import RenderCreate

    return RenderCreate(**kwargs)


if __name__ == "__main__":
    unittest.main()
