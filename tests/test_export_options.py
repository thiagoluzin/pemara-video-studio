"""Onda 5: resolucao, FPS, container e destino da exportacao.

Puro (sem FFmpeg): prova a precedencia dos parametros e que o grafo de
video muda de verdade quando o upscale e pedido. O teste ponta a ponta
com FFmpeg fica no verify_export.py e nao roda no CI.
"""

from __future__ import annotations

import unittest

from editor_core.common import (
    EXPORT_CONTAINERS,
    EXPORT_FPS_CHOICES,
    EXPORT_RESOLUTIONS,
    RenderCreate,
    _even,
    _export_container,
    _export_resolution,
)
from editor_core.render import RenderMixin
from editor_core.render_graph import build_video_graph


def geometry(settings, spec):
    # `_export_geometry` e staticmethod: nao precisa de um suite de verdade.
    return RenderMixin._export_geometry(settings, spec)


class ExportGeometryTest(unittest.TestCase):
    def setUp(self):
        self.settings = {"width": 1920, "height": 1080, "fps": 30.0}

    def test_sem_spec_herda_o_projeto(self):
        self.assertEqual(geometry(self.settings, None), (1920, 1080, 30.0, False))
        self.assertEqual(geometry(self.settings, {}), (1920, 1080, 30.0, False))

    def test_preset_qhd_e_4k_existem(self):
        self.assertEqual(geometry(self.settings, {"resolution": "qhd"})[:2], (2560, 1440))
        self.assertEqual(geometry(self.settings, {"resolution": "4k"})[:2], (3840, 2160))

    def test_source_usa_o_projeto(self):
        self.assertEqual(geometry(self.settings, {"resolution": "source"})[:2], (1920, 1080))

    def test_resolucao_desconhecida_cai_para_o_projeto(self):
        self.assertEqual(geometry(self.settings, {"resolution": "8k"})[:2], (1920, 1080))

    def test_explicito_ganha_do_preset(self):
        width, height, _, _ = geometry(
            self.settings, {"resolution": "4k", "width": 1000, "height": 1000}
        )
        self.assertEqual((width, height), (1000, 1000))

    def test_fps_aceita_120(self):
        self.assertEqual(geometry(self.settings, {"fps": 120})[2], 120.0)

    def test_dimensao_impar_vira_par(self):
        # yuv420p rejeita largura impar no libx264.
        width, height, _, _ = geometry(self.settings, {"width": 1281, "height": 721})
        self.assertEqual(width % 2, 0)
        self.assertEqual(height % 2, 0)

    def test_upscale_e_sinalizado(self):
        self.assertTrue(geometry(self.settings, {"upscale": True})[3])


class ExportCatalogTest(unittest.TestCase):
    def test_resolucoes_tem_qhd_e_4k(self):
        ids = {item["id"] for item in EXPORT_RESOLUTIONS}
        self.assertIn("qhd", ids)
        self.assertIn("4k", ids)
        self.assertIn("source", ids)

    def test_fps_tem_30_60_90_120(self):
        self.assertEqual({30.0, 60.0, 90.0, 120.0} - set(EXPORT_FPS_CHOICES), set())

    def test_containers_tem_mp4_mkv_mov(self):
        ids = {item["id"] for item in EXPORT_CONTAINERS}
        self.assertEqual({"mp4", "mkv", "mov"} - ids, set())
        for item in EXPORT_CONTAINERS:
            self.assertTrue(item["format"])
            self.assertTrue(item["extension"])
            self.assertTrue(item["mediaType"])

    def test_container_desconhecido_cai_para_mp4(self):
        self.assertEqual(_export_container("avi")["id"], "mp4")
        self.assertEqual(_export_container(None)["id"], "mp4")
        self.assertEqual(_export_container("MOV")["id"], "mov")

    def test_resolucao_vazia_e_none(self):
        self.assertIsNone(_export_resolution(""))
        self.assertIsNone(_export_resolution(None))

    def test_even_sempre_par_e_limitado(self):
        self.assertEqual(_even(3, 100, 2, 100), 2)
        self.assertEqual(_even("x", 100, 2, 100), 100)
        self.assertEqual(_even(99999, 100, 2, 7680), 7680)


class RenderCreateTest(unittest.TestCase):
    def test_padroes_nao_mudam_o_comportamento_antigo(self):
        spec = RenderCreate(expectedRevision=1)
        self.assertEqual(spec.container, "mp4")
        self.assertEqual(spec.resolution, "source")
        self.assertIsNone(spec.fps)
        self.assertFalse(spec.upscale)
        self.assertIsNone(spec.outputDir)

    def test_aceita_120_fps(self):
        spec = RenderCreate(expectedRevision=1, fps=120)
        self.assertEqual(spec.fps, 120.0)

    def test_rejeita_container_fora_da_lista(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            RenderCreate(expectedRevision=1, container="avi")


class UpscaleGraphTest(unittest.TestCase):
    def _spec(self):
        return [
            {
                "input": 0,
                "kind": "video",
                "sourceStart": 0.0,
                "duration": 2.0,
                "speed": 1.0,
            }
        ]

    def test_padrao_continua_igual(self):
        filters, _, _ = build_video_graph(self._spec(), 1920, 1080, 30.0)
        self.assertIn("scale=1920:1080:force_original_aspect_ratio=decrease", filters[0])
        self.assertNotIn("unsharp", filters[0])

    def test_upscale_usa_lanczos_e_nitidez(self):
        filters, _, _ = build_video_graph(
            self._spec(), 3840, 2160, 30.0, upscale=True
        )
        self.assertIn("scale=3840:2160:flags=lanczos", filters[0])
        self.assertIn("unsharp=", filters[0])


if __name__ == "__main__":
    unittest.main()
