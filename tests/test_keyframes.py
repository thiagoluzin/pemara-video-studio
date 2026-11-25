"""Fase 2: keyframes de transform na sobreposicao (itens 16/89/90).

Regra do projeto: comparar a string do filtro nao basta -- a animacao so esta
certa se o FFmpeg O ACEITA e o pixel muda de fato. Por isso ha um teste que
EXECUTA o grafo (lavfi) e confere o pixel em dois tempos.

A animacao e feita por SEGMENTOS de valor constante com `enable='between(t,...)'`
(exatamente o padrao da Fase 1B): evita a armadilha do parser do FFmpeg, que
divide a expressao na virgula (`if(lt(t,0.5),0,1)` quebra o grafo).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in __import__("sys").path:
    __import__("sys").path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in __import__("sys").path:
    __import__("sys").path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.keyframes import (  # noqa: E402
    normalize_keyframes,
    keyframe_times,
    value_at,
)
from editor_core.overlay_graph import build_overlay_graph  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


class NormalizeTest(unittest.TestCase):
    def test_ordena_e_limita(self):
        kf = normalize_keyframes(
            {"opacity": [{"t": 2.0, "v": 5.0}, {"t": 0.0, "v": -3.0}]}
        )
        self.assertEqual(kf["opacity"][0]["t"], 0.0)
        self.assertEqual(kf["opacity"][0]["v"], 0.0)  # clamp 0..1
        self.assertEqual(kf["opacity"][1]["v"], 1.0)  # clamp 0..1

    def test_descarta_ponto_sem_t_ou_v_e_t_negativo(self):
        kf = normalize_keyframes(
            {"x": [{"v": 0.1}, {"t": -1.0, "v": 0.2}, {"t": 1.0, "v": 0.5}]}
        )
        self.assertEqual(len(kf["x"]), 1)
        self.assertEqual(kf["x"][0]["t"], 1.0)

    def test_propriedade_inexistente_e_ignorada(self):
        kf = normalize_keyframes({"nao_existe": [{"t": 0, "v": 1}]})
        self.assertEqual(kf, {})

    def test_keyframe_times_unicos_e_ordenados(self):
        kf = {"x": [{"t": 1, "v": 0}], "y": [{"t": 0.5, "v": 1}, {"t": 1, "v": 2}]}
        self.assertEqual(keyframe_times(kf), [0.5, 1.0])

    def test_value_at_interpola_e_nao_extrapola(self):
        pts = [{"t": 0.0, "v": 0.0}, {"t": 2.0, "v": 1.0}]
        self.assertAlmostEqual(value_at(pts, 1.0), 0.5, places=5)
        self.assertAlmostEqual(value_at(pts, -1.0), 0.0, places=5)  # antes do 1o
        self.assertAlmostEqual(value_at(pts, 9.0), 1.0, places=5)  # depois do ult


def _spec(opacity_kf=None, **kw):
    spec = {
        "input": 1,
        "start": 0.0,
        "end": 3.0,
        "x": 0.0,
        "y": 0.0,
        "scale": 1.0,
        "opacity": 1.0,
        "rotation": 0.0,
        "animation": "none",
    }
    spec.update(kw)
    if opacity_kf is not None:
        spec["keyframes"] = {"opacity": opacity_kf}
    return spec


class OverlayKeyframeGraphTest(unittest.TestCase):
    def test_estatico_continua_um_overlay(self):
        filters, _cur = build_overlay_graph([_spec()], "base", 64)
        # Sem keyframes: um so overlay (com enable de clipe, mas sem segmentacao).
        self.assertEqual(sum(1 for f in filters if "overlay=" in f), 1)
        # Sem keyframes nao ha enable de SEGMENTO com borda em 1.5/2.0 etc.
        self.assertNotIn("between(t,1.500000", ";".join(filters))

    def test_opacidade_linear_confere_no_inicio_meio_e_fim_do_trecho(self):
        runner=OverlayKeyframeExecutionTest()
        path=runner._render(_spec(opacity_kf=[{"t":0,"v":0},{"t":1.5,"v":1}]))
        for t in (.2,.6,1.0,1.4,2.0):
            red,_,blue=runner._center_pixel(path,t)
            expected=min(1,t/1.5)
            self.assertAlmostEqual(blue/255,expected,delta=.035)
            self.assertAlmostEqual(red/255,1-expected,delta=.035)

    def test_posicao_linear_nao_segura_o_meio_do_segmento(self):
        runner=OverlayKeyframeExecutionTest()
        path=runner._render(_spec(scale=.5,keyframes={"x":[{"t":0,"v":0},{"t":2,"v":1}]}))
        for t in (.2,.8,1.4):
            proc=subprocess.run([FFMPEG,"-v","error","-ss",str(t),"-i",path,
                                 "-frames:v","1","-f","rawvideo","-pix_fmt","rgb24","-"],
                                capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(proc.returncode,0)
            row=proc.stdout[16*64*3:17*64*3]
            xs=[x for x in range(64) if row[x*3+2]>180]
            self.assertTrue(xs)
            self.assertAlmostEqual(xs[0],32*t/2,delta=2)


@unittest.skipIf(shutil.which("ffmpeg") is None, "ffmpeg ausente")
class OverlayKeyframeExecutionTest(unittest.TestCase):
    """Executa o grafo num par de fontes coloridas e confere o pixel.

    base = vermelho (entra em [0:v]); overlay = azul (entra em [1:v]),
    cobrindo o quadro inteiro. Opacidade keyframada 0->1 de t=0 a t=1,5:
    em t=0,2 o azul e quase transparente (vermelho aparece); em t=2,0 o azul
    esta opaco (azul cobre). E a prova de que a animacao funciona.
    """

    def _render(self, spec, duration=3.0):
        filters, current = build_overlay_graph([spec], "base", 64)
        fc = ";".join(filters) + f";[{current}]format=yuv420p[out]"
        d = tempfile.mkdtemp()
        out = os.path.join(d, "out.mp4")
        cmd = [
            FFMPEG, "-hide_banner", "-y",
            "-f", "lavfi", "-i", f"color=c=red:s=64x64:r=10:d={duration}",
            "-f", "lavfi", "-i", f"color=c=blue:s=64x64:r=10:d={duration}",
            "-filter_complex", fc, "-map", "[out]",
            "-t", f"{duration:.3f}", "-pix_fmt", "yuv420p", out,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
        return out

    @staticmethod
    def _center_pixel(path, ts):
        cmd = [
            FFMPEG, "-hide_banner", "-ss", f"{ts}", "-i", path,
            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ]
        proc = subprocess.run(cmd, capture_output=True)
        data = proc.stdout
        assert len(data) >= 64 * 64 * 3, f"frame nao lido em {ts}: {len(data)} bytes"
        idx = (32 * 64 + 32) * 3
        return data[idx], data[idx + 1], data[idx + 2]

    def test_ffmpeg_aceita_e_animacao_muda_o_pixel(self):
        # 3 keyframes: transparente ate 1,0s, sobe ate 2,0s, opaco depois.
        # O primeiro segmento [0,1,0] fica com opacidade 0 (vermelho puro);
        # o ultimo [2,0,3,0] fica opaco (azul puro).
        spec = _spec(
            scale=1.0,
            opacity_kf=[
                {"t": 0.0, "v": 0.0},
                {"t": 1.0, "v": 0.0},
                {"t": 2.0, "v": 1.0},
            ],
        )
        out = self._render(spec)
        r_early, _, b_early = self._center_pixel(out, 0.3)
        r_late, _, b_late = self._center_pixel(out, 2.5)
        # t=0,3: azul transparente -> vermelho domina (R >> B).
        self.assertGreater(r_early - b_early, 60)
        # t=2,5: azul opaco -> azul domina (B >> R).
        self.assertGreater(b_late - r_late, 60)

    @unittest.skipIf(shutil.which("ffmpeg") is None, "ffmpeg ausente")
    def test_ffmpeg_hold_mantem_valor_ate_o_proximo(self):
        """Hold via render: a opacidade fica CONSTANTE em cada segmento,
        pulando para o proximo valor no proximo keyframe. Em t=1,3 (entre os
        pontos t=1.0 e t=2.0) o azul continua com a opacidade do ponto
        anterior (=0.0), nao no meio como faria linear.
        """
        spec = _spec(
            scale=1.0,
            opacity_kf=[
                {"t": 0.0, "v": 0.0, "type": "hold"},
                {"t": 1.0, "v": 1.0, "type": "hold"},
            ],
        )
        out = self._render(spec)
        # t=0.5 -> primeiro hold [0, 1.0]: v=0 -> vermelho domina.
        r1, _, b1 = self._center_pixel(out, 0.5)
        self.assertGreater(r1 - b1, 60, "antes do primeiro keyframe devia ser vermelho")
        # t=1.3 -> segundo hold [1.0, 2.0]: v=1 (hold do segundo) -> azul domina.
        r2, _, b2 = self._center_pixel(out, 1.3)
        self.assertGreater(b2 - r2, 60, "hold entre t=1 e t=2 devia estar opaco")


class KeyframeTypesTest(unittest.TestCase):
    """Itens 16/90 + 17: tipo de interpolacao por ponto.

    O padrao continua sendo linear (retrocompativel). Os novos campos
    ``type`` / ``in`` / ``out`` entram sem quebrar projetos antigos.

    Os tipos do item 17 (``ease-in``, ``ease-out``, ``auto-bezier``,
    ``continuous-bezier``) tem matematica PROPRIA -- ver o docstring do
    modulo `keyframes.py` para o defeito que isto corrige.
    """

    def test_sem_type_e_linear(self):
        norm = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0}, {"t": 2.0, "v": 1.0}]}
        )
        self.assertEqual(norm["opacity"][0]["type"], "linear")
        self.assertAlmostEqual(value_at(norm["opacity"], 1.0), 0.5, places=6)

    def test_hold_consta_ate_o_proximo(self):
        norm = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "hold"},
                         {"t": 1.0, "v": 1.0, "type": "hold"}]}
        )
        # Antes de t=1, valor do PRIMEIRO ponto (0). Sem variacao.
        self.assertAlmostEqual(value_at(norm["opacity"], 0.5), 0.0, places=6)
        self.assertAlmostEqual(value_at(norm["opacity"], 0.99), 0.0, places=6)
        # Em t=1 salta para 1.
        self.assertAlmostEqual(value_at(norm["opacity"], 1.0), 1.0, places=6)

    def test_aliases_viram_o_tipo_canonico(self):
        """Item 17: os nomes do plano sao tipos de verdade, nao rotulos.

        ANTES desta rodada os seis viravam ``bezier`` com handles 0 e o
        interpolador devolvia o MESMO 0.15625 para todos: o usuario escolhia
        "Ease Out" e recebia o S classico. Este teste afirmava justamente o
        comportamento errado (o nome canonico), por isso foi reescrito.
        """
        esperado = {
            "ease-in": "ease-in",
            "ease-out": "ease-out",
            "ease": "ease-in-out",
            "ease-in-out": "ease-in-out",
            "smooth": "ease-in-out",
            "auto-bezier": "auto-bezier",
            "auto": "auto-bezier",
            "continuous-bezier": "continuous-bezier",
            "continuous": "continuous-bezier",
            "LINEAR": "linear",
        }
        for alias, canonico in esperado.items():
            norm = normalize_keyframes(
                {"opacity": [{"t": 0.0, "v": 0.0, "type": alias},
                             {"t": 1.0, "v": 1.0, "type": alias}]}
            )
            self.assertEqual(norm["opacity"][0]["type"], canonico, repr(alias))
            # Idempotente: renomarlizar o dado nao troca o tipo escolhido.
            self.assertEqual(
                normalize_keyframes(norm)["opacity"][0]["type"], canonico
            )

    def test_tipos_da_item_17_dao_valores_diferentes(self):
        """A prova que faltava: cada tipo do seletor produz OUTRO numero.

        Um teste que so confere o nome do tipo passa mesmo com o interpolador
        errado -- foi exatamente o que aconteceu (os seis davam 0.15625).
        """
        def valor(kind, t=0.5):
            norm = normalize_keyframes(
                {"opacity": [{"t": 0.0, "v": 0.0, "type": kind},
                             {"t": 2.0, "v": 1.0, "type": kind}]}
            )
            return value_at(norm["opacity"], t)

        hold, ease_in, bezier, linear, ease_out = (
            valor("hold"),
            valor("ease-in"),
            valor("bezier"),
            valor("linear"),
            valor("ease-out"),
        )
        self.assertAlmostEqual(hold, 0.0, places=6)
        self.assertAlmostEqual(linear, 0.25, places=6)
        self.assertAlmostEqual(bezier, 0.15625, places=5)  # smoothstep
        # Ease-in ATRASA o comeco; ease-out ADIANTA. Opostos, como o nome diz.
        self.assertLess(ease_in, bezier)
        self.assertGreater(ease_out, linear)
        # Nenhum par colado: a diferenca e grande o bastante para se VER.
        valores = sorted([hold, ease_in, bezier, linear, ease_out])
        for a, b in zip(valores, valores[1:], strict=False):
            self.assertGreater(b - a, 0.02, f"tipos colados em {valores}")

    def test_ease_in_acelera_ao_longo_do_trecho(self):
        """Ease-in e sobre ACELERACAO, nao sobre estar acima/abaixo da reta no
        meio: a inclinacao do fim tem de ser bem maior que a do comeco."""
        pontos = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "ease-in"},
                         {"t": 2.0, "v": 1.0, "type": "ease-in"}]}
        )["opacity"]

        def inclinacao(t0, t1):
            return (value_at(pontos, t1) - value_at(pontos, t0)) / (t1 - t0)

        self.assertGreater(inclinacao(1.5, 1.9), 2 * inclinacao(0.1, 0.5))

    def test_continuous_bezier_suaviza_a_quina_do_ponto_do_meio(self):
        """Com TRES pontos fora da reta a tangente automatica passa pelo ponto
        do meio com a MESMA inclinacao dos dois lados (sem quina); a linear
        faz a quina. Com dois pontos a tangente coincide com a propria reta
        (uma reta ja e continua), por isso a prova precisa de tres.
        """
        base = [{"t": 0.0, "v": 0.0}, {"t": 1.0, "v": 1.0}, {"t": 2.0, "v": 0.0}]
        linear = normalize_keyframes(
            {"opacity": [dict(p, type="linear") for p in base]}
        )["opacity"]
        auto = normalize_keyframes(
            {"opacity": [dict(p, type="continuous-bezier") for p in base]}
        )["opacity"]

        def inclinacao(pontos, t0, t1):
            return (value_at(pontos, t1) - value_at(pontos, t0)) / (t1 - t0)

        def chegada_e_saida(pontos, eps=0.01):
            """Inclinacao chegando no ponto do meio e saindo dele.

            A janela tem de ser ESTREITA: com 0,1 s ela atravessa o topo e as
            duas medidas trocam de sinal (medido: +0,19 e -0,19), o que nao
            diz nada sobre haver ou nao quina.
            """
            return (
                inclinacao(pontos, 1.0 - eps, 1.0),
                inclinacao(pontos, 1.0, 1.0 + eps),
            )

        # Sem quina: os dois lados concordam (aqui, ambos ~0 -- topo achatado).
        auto_esq, auto_dir = chegada_e_saida(auto)
        self.assertAlmostEqual(auto_esq, auto_dir, delta=0.1)
        # A linear tem quina: chega a 1/s e sai a -1/s (diferenca de 2/s).
        lin_esq, lin_dir = chegada_e_saida(linear)
        self.assertGreater(abs(lin_esq - lin_dir), 1.0)
        # E a automatica NAO e reta: ela achata no topo (fica acima da linear).
        self.assertGreater(value_at(auto, 0.9), value_at(linear, 0.9))

    def test_bezier_sem_handles_e_smoothstep(self):
        """Handles 0 nos dois pontos: P1=P0 e P2=P3 -> a cubica produz o S
        classico (smoothstep): derivada zero nas pontas, sobe devagar nos
        extremos, dispara no meio. Em u=0.25 a curva ESTA ABAIXO da linear.
        """
        bezier = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "bezier"},
                         {"t": 2.0, "v": 1.0, "type": "bezier"}]}
        )
        linear = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "linear"},
                         {"t": 2.0, "v": 1.0, "type": "linear"}]}
        )
        # t=0.5 -> u=0.25: bezier 0.15625 < linear 0.25.
        self.assertLess(value_at(bezier["opacity"], 0.5), value_at(linear["opacity"], 0.5))
        # Simetrico: t=1.5 -> u=0.75: bezier 0.84375 > linear 0.75.
        self.assertGreater(value_at(bezier["opacity"], 1.5), value_at(linear["opacity"], 1.5))
        # No meio exato os dois se encontram.
        self.assertAlmostEqual(value_at(bezier["opacity"], 1.0), 0.5, places=6)

    def test_bezier_com_handle_out_e_ease_out(self):
        """`out > 0` empurra a tangente para cima na saida de `a`: o valor sobe
        rapido no comeco (slope inicial grande) e se aproxima de 1 cedo.
        """
        bezier = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "bezier", "out": 0.5},
                         {"t": 2.0, "v": 1.0, "type": "bezier", "in": 0.0}]}
        )
        linear = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "linear"},
                         {"t": 2.0, "v": 1.0, "type": "linear"}]}
        )
        # Em t=0.4 (u=0.2), ease-out esta visivelmente ACIMA da linear.
        self.assertGreater(
            value_at(bezier["opacity"], 0.4) - value_at(linear["opacity"], 0.4),
            0.05,
        )
        # Ease-out termina perto do alvo: em t=1.9 (u=0.95), bezier ja quase
        # no 1, linear ainda em 0.95 (distancia minima).
        self.assertGreater(value_at(bezier["opacity"], 1.9), 0.97)

    def test_bezier_com_handle_in_e_ease_in(self):
        """`in < 0` empurra a tangente para baixo na entrada de `b`: o valor
        demora no comeco e dispara perto do fim (ease-in classico)."""
        bezier = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "bezier", "out": 0.0},
                         {"t": 2.0, "v": 1.0, "type": "bezier", "in": -0.5}]}
        )
        linear = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "linear"},
                         {"t": 2.0, "v": 1.0, "type": "linear"}]}
        )
        # Em t=0.4 (u=0.2), ease-in esta visivelmente ABAIXO da linear.
        self.assertGreater(
            value_at(linear["opacity"], 0.4) - value_at(bezier["opacity"], 0.4),
            0.05,
        )
        # O que define ease-in e a ACELERACAO: a inclinacao comeca abaixo da
        # reta (0,5/s) e termina acima dela. A afirmacao antiga -- "bem acima
        # da linear em t=1,6" -- so passava porque o interpolador lia o handle
        # `in` do ponto ERRADO (o de `a`, nao o de `b`), entao o handle deste
        # teste nunca era usado e a curva saia como smoothstep.
        def inclinacao(t0, t1):
            return (
                value_at(bezier["opacity"], t1) - value_at(bezier["opacity"], t0)
            ) / (t1 - t0)

        self.assertLess(inclinacao(0.05, 0.4), 0.5, "comeco devia ser lento")
        self.assertGreater(inclinacao(1.6, 1.95), 0.5, "fim devia ser rapido")

    def test_handle_longe_da_faixa_vem_clamped(self):
        norm = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "bezier", "out": 99.0},
                         {"t": 1.0, "v": 1.0, "type": "bezier"}]}
        )
        self.assertLessEqual(norm["opacity"][0]["out"], 2.0)
        self.assertGreaterEqual(norm["opacity"][0]["out"], -2.0)

    def test_type_invalido_cai_em_linear(self):
        norm = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "explosao"},
                         {"t": 1.0, "v": 1.0}]}
        )
        self.assertEqual(norm["opacity"][0]["type"], "linear")

    def test_bezier_nao_adiciona_handles_quando_nao_e_bezier(self):
        """Mantem o payload enxuto: type=hold/linear nao expoe handles."""
        norm = normalize_keyframes(
            {"opacity": [{"t": 0.0, "v": 0.0, "type": "hold", "in": 5.0},
                         {"t": 1.0, "v": 1.0}]}
        )
        self.assertNotIn("in", norm["opacity"][0])


if __name__ == "__main__":
    unittest.main()
