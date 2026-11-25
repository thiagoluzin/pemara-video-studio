"""Legendas quando a midia esta na biblioteca mas ainda nao na timeline.

Cenario real que motivou esta suite: o usuario envia um video, ele aparece
na biblioteca (asset com hasAudio=True) e NADA desce para a timeline. O
copiloto respondia "o projeto esta vazio" e a transcricao morria em
CAPTION_SOURCE_HAS_NO_AUDIO — o arquivo tinha som, a mensagem mentia.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from editor_suite import EditorSuite


def _project(clips, assets) -> dict:
    return {
        "projectId": "9999999999999999",
        "name": "Teste",
        "revision": 1,
        "settings": {"width": 1920, "height": 1080, "fps": 30},
        "clips": clips,
        "assets": assets,
    }


class CaptionLibraryFallbackTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
            max_upload_bytes=8 * 1024 * 1024,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_biblioteca_sem_timeline_ainda_oferece_audio(self):
        """Sem nenhum clipe, cai para o arquivo com som da biblioteca."""
        sources = self.suite._caption_audio_clips(
            _project([], [{"assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "kind": "video", "name": "v.mp4",
                           "hasAudio": True, "duration": 12.0}])
        )
        self.assertEqual(len(sources), 1)
        self.assertTrue(sources[0]["clip"].get("fromLibrary"))
        self.assertEqual(sources[0]["asset"]["assetId"], "aaaa1111aaaa1111aaaa1111aaaa1111")

    def test_timeline_tem_precedencia_sobre_a_biblioteca(self):
        """Com clipe na timeline, a biblioteca e ignorada."""
        sources = self.suite._caption_audio_clips(
            _project(
                [{"clipId": "ffff6666ffff6666ffff6666ffff6666", "track": "video", "assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "volume": 1.0}],
                [
                    {"assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "kind": "video", "name": "a.mp4", "hasAudio": True, "duration": 5.0},
                    {"assetId": "bbbb2222bbbb2222bbbb2222bbbb2222", "kind": "video", "name": "b.mp4", "hasAudio": True, "duration": 9.0},
                ],
            )
        )
        self.assertEqual(len(sources), 1)
        self.assertIsNone(sources[0]["clip"].get("fromLibrary"))
        self.assertEqual(sources[0]["asset"]["assetId"], "aaaa1111aaaa1111aaaa1111aaaa1111")

    def test_prefere_video_a_audio_avulso_na_biblioteca(self):
        sources = self.suite._caption_audio_clips(
            _project(
                [],
                [
                    {"assetId": "cccc3333cccc3333cccc3333cccc3333", "kind": "audio", "name": "m.mp3", "hasAudio": True, "duration": 30.0},
                    {"assetId": "dddd4444dddd4444dddd4444dddd4444", "kind": "video", "name": "v.mp4", "hasAudio": True, "duration": 8.0},
                ],
            )
        )
        self.assertEqual(sources[0]["asset"]["assetId"], "dddd4444dddd4444dddd4444dddd4444")

    def test_sem_audio_em_lugar_nenhum_devolve_vazio(self):
        """Nem timeline nem biblioteca: lista vazia, quem chama monta o erro."""
        self.assertEqual(
            self.suite._caption_audio_clips(
                _project([], [{"assetId": "eeee5555eeee5555eeee5555eeee5555", "kind": "image", "name": "i.png", "hasAudio": False}])
            ),
            [],
        )

    def test_clipe_mutado_nao_conta(self):
        self.assertEqual(
            self.suite._caption_audio_clips(
                _project(
                    [{"clipId": "ffff6666ffff6666ffff6666ffff6666", "track": "video", "assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "muted": True}],
                    [{"assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "kind": "video", "name": "a.mp4", "hasAudio": True, "duration": 5.0}],
                )
            ),
            [],
        )


class AssistantLibraryContextTest(unittest.TestCase):
    """O copiloto precisa enxergar a biblioteca para nao dizer 'esta vazio'."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.suite = EditorSuite(
            self.root / "editor",
            ffmpeg=shutil.which("ffmpeg") or "ffmpeg",
            ffprobe=shutil.which("ffprobe") or "ffprobe",
            max_upload_bytes=8 * 1024 * 1024,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_contexto_expoe_biblioteca(self):
        context = self.suite._project_context(
            _project([], [{"assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "kind": "video", "name": "v.mp4",
                           "hasAudio": True, "duration": 12.0}])
        )
        self.assertEqual(len(context["assets"]), 1)
        self.assertFalse(context["assets"][0]["onTimeline"])
        self.assertTrue(context["assets"][0]["hasAudio"])
        self.assertEqual(context["clips"], [])

    def test_contexto_marca_o_que_ja_esta_na_timeline(self):
        context = self.suite._project_context(
            _project(
                [{"clipId": "ffff6666ffff6666ffff6666ffff6666", "track": "video", "assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "volume": 1.0}],
                [{"assetId": "aaaa1111aaaa1111aaaa1111aaaa1111", "kind": "video", "name": "a.mp4", "hasAudio": True, "duration": 5.0}],
            )
        )
        self.assertTrue(context["assets"][0]["onTimeline"])


if __name__ == "__main__":
    unittest.main()
