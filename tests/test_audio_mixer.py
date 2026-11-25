"""Itens 58/59/60: mesa de audio por faixa — ganho, pan, mute e solo.

O risco desta fatia e o `pan`: o filtro referencia `c1`, que NAO existe em
audio mono. Sem o `aformat=channel_layouts=stereo` antes, um arquivo de um
canal so derruba a exportacao inteira. Por isso ha teste que EXECUTA o FFmpeg
com uma fonte MONO.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.render_graph import build_audio_sources  # noqa: E402
from editor_core.render import _track_audio_gain  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


class TrackAudioGainTest(unittest.TestCase):
    """O ganho vem da FAIXA do clipe, com fallback para o tipo."""

    def _projeto(self, tracks):
        return {"tracks": tracks, "clips": []}

    def test_ganho_e_pan_da_faixa(self):
        projeto = self._projeto(
            [{"trackId": "music", "kind": "music", "volume": 0.5, "pan": -0.25}]
        )
        clip = {"clipId": "c1", "track": "music", "trackId": "music"}
        volume, pan, muted, solo = _track_audio_gain(projeto, clip)
        self.assertAlmostEqual(volume, 0.5, places=5)
        self.assertAlmostEqual(pan, -0.25, places=5)
        self.assertFalse(muted)
        self.assertFalse(solo)

    def test_cai_no_tipo_quando_nao_acha_o_trackid(self):
        projeto = self._projeto([{"trackId": "voice", "kind": "voice", "volume": 0.25}])
        clip = {"clipId": "c1", "track": "voice", "trackId": "voice:9"}
        volume, _pan, _m, _s = _track_audio_gain(projeto, clip)
        self.assertAlmostEqual(volume, 0.25, places=5)

    def test_sem_faixa_devolve_neutro(self):
        projeto = {"tracks": [], "clips": []}
        volume, pan, muted, solo = _track_audio_gain(projeto, {"track": "music"})
        self.assertEqual((volume, pan, muted, solo), (1.0, 0.0, False, False))

    def test_mute_e_solo_da_faixa_aparecem(self):
        projeto = self._projeto(
            [{"trackId": "sfx", "kind": "sfx", "muted": True, "solo": True}]
        )
        _v, _p, muted, solo = _track_audio_gain(projeto, {"track": "sfx", "trackId": "sfx"})
        self.assertTrue(muted)
        self.assertTrue(solo)


class PanFilterTest(unittest.TestCase):
    def test_sem_pan_nao_tem_filtro_de_pan(self):
        filters, _labels = build_audio_sources([{"input": 0, "duration": 1.0}])
        self.assertNotIn("pan=", ";".join(filters))

    def test_pan_para_a_direita_atenua_a_esquerda(self):
        filters, _labels = build_audio_sources(
            [{"input": 0, "duration": 1.0, "pan": 0.5}]
        )
        juntos = ";".join(filters)
        self.assertIn("pan=stereo|c0=0.500000*c0|c1=1.0*c1", juntos)

    def test_pan_para_a_esquerda_atenua_a_direita(self):
        filters, _labels = build_audio_sources(
            [{"input": 0, "duration": 1.0, "pan": -0.5}]
        )
        juntos = ";".join(filters)
        self.assertIn("pan=stereo|c0=1.0*c0|c1=0.500000*c1", juntos)

    def test_pan_normaliza_para_stereo_antes(self):
        """Sem isso o `c1` nao existe em mono e o FFmpeg recusa o grafo."""
        filters, _labels = build_audio_sources(
            [{"input": 0, "duration": 1.0, "pan": 1.0}]
        )
        juntos = ";".join(filters)
        self.assertIn("aformat=channel_layouts=stereo", juntos)
        self.assertLess(juntos.index("aformat="), juntos.index("pan=stereo"))

    def test_ganho_da_faixa_entra_no_volume(self):
        filters, _labels = build_audio_sources(
            [{"input": 0, "duration": 1.0, "volume": 0.5}]
        )
        self.assertIn("volume=0.500000", ";".join(filters))


@unittest.skipIf(shutil.which("ffmpeg") is None, "ffmpeg ausente")
class PanExecutionTest(unittest.TestCase):
    """Executa o filtro de pan contra uma fonte MONO — o caso que quebraria."""

    def _roda(self, fonte: str, pan: float) -> int:
        filters, labels = build_audio_sources(
            [{"input": 0, "duration": 1.0, "pan": pan}]
        )
        fc = ";".join(filters)
        proc = subprocess.run(
            [
                FFMPEG, "-hide_banner", "-v", "error",
                "-f", "lavfi", "-i", fonte,
                "-filter_complex", fc,
                "-map", f"[{labels[0]}]",
                "-f", "null", "-",
            ],
            capture_output=True,
            text=True,
        )
        return proc.returncode, proc.stderr

    def test_pan_aceito_com_entrada_mono(self):
        codigo, erro = self._roda("sine=frequency=440:duration=1", 0.75)
        self.assertEqual(codigo, 0, erro[-800:])

    def test_pan_aceito_com_entrada_stereo(self):
        codigo, erro = self._roda(
            "sine=frequency=440:duration=1:sample_rate=48000", -0.75
        )
        self.assertEqual(codigo, 0, erro[-800:])

    def test_pan_nos_dois_extremos(self):
        for pan in (-1.0, 1.0):
            codigo, erro = self._roda("sine=frequency=440:duration=1", pan)
            self.assertEqual(codigo, 0, f"pan={pan}: {erro[-600:]}")


if __name__ == "__main__":
    unittest.main()
