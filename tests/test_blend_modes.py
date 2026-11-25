"""Itens 42/74: modos de mescla (blend modes) por FAIXA.

O que este modulo existe para provar, em ordem de importancia:

1. O FFmpeg ACEITA o grafo com `blend` + `maskedmerge` (comparar string nao
   prova nada -- foi assim que um `stop_color=` inventado passou por 654
   testes e quebrou o primeiro render com vazio);
2. O modo muda o PIXEL de fato (screen clareia, multiply escurece);
3. O VAZO da faixa continua transparente: com `blend` puro o buraco da faixa
   de cima viraria preto em vez de deixar a de baixo aparecer. E exatamente
   o defeito que o `maskedmerge` existe para evitar;
4. Modo desconhecido nao derruba a exportacao.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.render_graph import (  # noqa: E402
    BLEND_MODES,
    blend_filter,
    build_video_track_layers,
    normalize_blend_mode,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


def _spec(start: float, duration: float = 2.0, entrada: int = 1, **kw):
    """`entrada` = indice da fonte lavfi (0 = vermelho/base, 1 = cinza/topo)."""
    base = {
        "input": entrada,
        "sourceStart": 0.0,
        "duration": duration,
        "timelineStart": start,
        "speed": 1.0,
        "volume": 1.0,
    }
    base.update(kw)
    return base


class NormalizeTest(unittest.TestCase):
    def test_todos_os_modos_do_plano_existem(self):
        for modo in (
            "normal", "multiply", "screen", "overlay", "add", "subtract",
            "difference", "lighten", "darken", "colordodge", "colorburn",
            "softlight", "hardlight",
        ):
            self.assertIn(modo, BLEND_MODES, f"modo {modo!r} fora do registro")

    def test_aliases_com_espaco_e_traco(self):
        for escrita in ("color dodge", "color-dodge", "Color Dodge", "COLOR_DODGE"):
            self.assertEqual(normalize_blend_mode(escrita), "colordodge", escrita)

    def test_desconhecido_vira_normal(self):
        for ruim in ("lixo", "", "   ", None, 42, ["multiply"]):
            self.assertEqual(normalize_blend_mode(ruim), "normal", repr(ruim))

    def test_normal_nao_gera_filtro(self):
        """`normal` segue pelo `overlay` de sempre: nenhum filtro extra."""
        self.assertIsNone(blend_filter("normal"))
        self.assertIsNone(blend_filter("naoexiste"))

    def test_mapeia_para_o_nome_que_o_ffmpeg_aceita(self):
        self.assertEqual(blend_filter("add"), "addition")
        self.assertEqual(blend_filter("subtract"), "subtract")
        self.assertEqual(blend_filter("colordodge"), "dodge")
        self.assertEqual(blend_filter("colorburn"), "burn")


class GraphTest(unittest.TestCase):
    def _constroi(self, modos):
        specs = [[_spec(0.0, entrada=0)], [_spec(0.0)]]
        filters, current, total = build_video_track_layers(
            specs, 64, 64, 10.0, [(0.0, 0.0)], blend_modes=modos
        )
        return ";".join(filters), current, total

    def test_normal_usa_overlay(self):
        fc, _, _ = self._constroi(["normal", "normal"])
        self.assertIn("overlay=format=auto", fc)
        self.assertNotIn("blend=", fc)

    def test_modo_gera_blend_e_mascara(self):
        fc, _, _ = self._constroi(["normal", "multiply"])
        self.assertIn("blend=all_mode=multiply", fc)
        # A mascara e o que preserva o vazio da faixa.
        self.assertIn("alphaextract", fc)
        self.assertIn("maskedmerge", fc)

    def test_modo_na_faixa_de_baixo_e_ignorado_sem_quebrar(self):
        """A base nao tem o que mesclar: segue sem filtro extra."""
        fc, _, _ = self._constroi(["screen", "normal"])
        self.assertNotIn("blend=", fc)

    def test_lista_de_modos_menor_que_a_de_faixas(self):
        """Render pode passar menos modos que faixas (faixa sem clipe)."""
        specs = [[_spec(0.0, entrada=0)], [_spec(0.0)]]
        filters, _, _ = build_video_track_layers(
            specs, 64, 64, 10.0, [(0.0, 0.0)], blend_modes=[]
        )
        self.assertTrue(any("overlay" in f for f in filters))


@unittest.skipIf(shutil.which("ffmpeg") is None, "ffmpeg ausente")
class BlendExecutionTest(unittest.TestCase):
    """Roda o grafo de verdade: pixel por pixel."""

    def setUp(self):
        self.output_dir = tempfile.TemporaryDirectory(prefix="pvs-blend-")
        self.addCleanup(self.output_dir.cleanup)

    def _render(self, modo_top: str, duracao=2.0, vazio=False) -> str:
        """Base = vermelho; faixa de cima = cinza medio (128).

        Com `multiply` o cinza escurece o vermelho; com `screen` clareia; com
        `normal` o cinza COBRE o vermelho (opaco por cima).
        """
        topo = [_spec(0.0, duracao)] if not vazio else [_spec(1.0, duracao)]
        specs = [[_spec(0.0, duracao, entrada=0)], topo]
        # Mapa IDENTIDADE (0 da timeline = 0 na saida): passar `duracao` aqui
        # deslocaria os clipes e o pixel amostrado cairia no vazio.
        filters, current, total = build_video_track_layers(
            specs, 64, 64, 10.0, [(0.0, 0.0)], blend_modes=["normal", modo_top]
        )
        fc = ";".join(filters) + f";[{current}]format=yuv420p[out]"
        out = str(Path(self.output_dir.name) / f"blend_{modo_top}_{vazio}.mp4")
        cmd = [
            FFMPEG, "-hide_banner", "-v", "error", "-y",
            "-f", "lavfi", "-i", f"color=c=red:s=64x64:r=10:d={duracao}",
            "-f", "lavfi", "-i", f"color=c=gray:s=64x64:r=10:d={duracao}",
            "-filter_complex", fc, "-map", "[out]",
            "-t", f"{duracao:.3f}", "-pix_fmt", "yuv420p", out,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr[-900:])
        return out

    @staticmethod
    def _pixel(path: str, ts: float):
        proc = subprocess.run(
            [
                FFMPEG, "-hide_banner", "-v", "error", "-ss", f"{ts}", "-i", path,
                "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ],
            capture_output=True,
            timeout=30,
        )
        data = proc.stdout
        assert len(data) >= 64 * 64 * 3, f"frame nao lido em {ts}"
        idx = (32 * 64 + 32) * 3
        return data[idx], data[idx + 1], data[idx + 2]

    def test_ffmpega_aceita_todos_os_modos_registrados(self):
        """Cada modo do registro tem de passar pelo binario, um por um."""
        for modo in BLEND_MODES:
            with self.subTest(modo=modo):
                self._render(modo)

    def test_multiply_escurece_e_screen_clareia(self):
        """RGB screen/multiply: red*gray keeps gray R, screen lifts G/B.

        The historical YUV-plane blend produced (255,70,175), which is not
        RGB screen. Compare channel equations, with codec rounding tolerance.
        """
        r_norm, g_norm, b_norm = self._pixel(self._render("normal"), 1.0)
        r_mul, g_mul, b_mul = self._pixel(self._render("multiply"), 1.0)
        r_scr, g_scr, b_scr = self._pixel(self._render("screen"), 1.0)
        # normal: cinza opaco por cima -> canais iguais.
        self.assertLess(abs(r_norm - g_norm), 12, f"normal={r_norm,g_norm,b_norm}")
        self.assertLess(abs(g_norm - b_norm), 12, f"normal={r_norm,g_norm,b_norm}")
        # multiply: verde e azul somem (o vermelho da base sobrevive so no R).
        self.assertLess(g_mul, 40, f"multiply={r_mul,g_mul,b_mul}")
        self.assertLess(b_mul, 40, f"multiply={r_mul,g_mul,b_mul}")
        self.assertGreater(r_mul, g_mul + 60)
        # screen: estoura o vermelho e levanta o azul.
        self.assertGreater(r_scr, 200, f"screen={r_scr,g_scr,b_scr}")
        self.assertLess(abs(r_mul-r_norm),12,f"multiply={r_mul,g_mul,b_mul}")
        self.assertLess(abs(g_scr-g_norm),12,f"screen={r_scr,g_scr,b_scr}")
        self.assertLess(abs(b_scr-b_norm),12,f"screen={r_scr,g_scr,b_scr}")

    def test_vazo_da_faixa_de_cima_deixa_a_base_aparecer(self):
        """O defeito que o maskedmerge evita: com `blend` puro o vazio da
        faixa de cima (t=0..1) viraria sujeira/preto. Aqui a base vermelha
        TEM de aparecer antes do clipe comecar.
        """
        caminho = self._render("multiply", vazio=True)
        r, g, b = self._pixel(caminho, 0.5)
        # Vermelho da base aparece: R bem acima de G e B (medido 75,0,0 --
        # o limite e por DIFERENCA porque o encode em range limitado reduz
        # o valor absoluto).
        self.assertGreater(r - g, 40, f"vazio={r,g,b}")
        self.assertGreater(r - b, 40, f"vazio={r,g,b}")

    def test_modo_invalido_nao_quebra_o_render(self):
        self._render("naoexiste")


if __name__ == "__main__":
    unittest.main()
