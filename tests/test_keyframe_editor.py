"""Item 17 -- Editor de Curvas (Graph Editor): o nucleo PURO.

Duas provas importam aqui:

1. **A curva do grafico e a curva do render.** `graph_data` amostra com o
   MESMO `value_at` que monta os filtros do FFmpeg; o teste compara amostra por
   amostra. Se alguem criar uma segunda matematica para desenhar, este teste
   cai -- e era exatamente o risco (grafico bonito, pixel diferente).
2. **As operacoes do editor nao tem acao morta.** Criar no mesmo instante
   substitui; apagar o que nao existe nao muda o dado (`same_keyframes`);
   arrastar por cima de outro nao deixa dois pontos no mesmo tempo.

Sem FFmpeg e sem Qt: roda na suite rapida.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from editor_core.keyframe_editor import (  # noqa: E402
    DEFAULT_SAMPLES,
    PROP_FIELDS,
    PROP_ORDER,
    add_keyframe,
    graph_data,
    graph_point_to_keyframe,
    keyframe_range,
    move_keyframe,
    points_of,
    remove_keyframe,
    same_keyframes,
    sample_curve,
    set_keyframe_type,
    static_value,
    toggle_keyframe,
)
from editor_core.keyframes import (  # noqa: E402
    EDITOR_TYPES,
    KEYFRAME_PROPS,
    KEYFRAME_RANGES,
    normalize_keyframes,
    value_at,
)
from editor_core.overlay_graph import (  # noqa: E402
    OVERLAY_DEFAULTS,
    OVERLAY_RANGES,
    overlay_spec_params,
)

CLIPE = {
    "clipId": "clp_00000001",
    "track": "overlay",
    "overlayX": 0.25,
    "overlayY": 0.5,
    "overlayScale": 0.4,
    "overlayOpacity": 0.8,
    "overlayRotation": 10.0,
    "duration": 4.0,
    "speed": 1.0,
    "outputDuration": 4.0,
}


def clipe(**campos):
    base = dict(CLIPE)
    base.update(campos)
    return base


class FaixasTest(unittest.TestCase):
    """A faixa que o editor usa e a faixa que o RENDER usa."""

    def test_faixa_e_a_mesma_do_render(self):
        for prop in KEYFRAME_PROPS:
            campo = PROP_FIELDS[prop]
            self.assertEqual(keyframe_range(prop), OVERLAY_RANGES[campo])
            self.assertEqual(keyframe_range(prop), KEYFRAME_RANGES[prop])

    def test_propriedades_do_editor_sao_as_do_nucleo(self):
        self.assertEqual(set(PROP_FIELDS), set(KEYFRAME_PROPS) | {"volume"})
        self.assertEqual(set(PROP_ORDER), set(KEYFRAME_PROPS) | {"volume"})
        self.assertEqual(keyframe_range("volume"), (0.0, 4.0))
        self.assertEqual(PROP_FIELDS["volume"], "volume")
        # A ligacao curta -> campo do clipe e a MESMA que o grafo de render faz:
        # overlay_spec_params({"overlayX": 0.25}) -> {"x": 0.25}.
        spec = overlay_spec_params({"overlayX": 0.25, "overlayScale": 0.4})
        self.assertEqual(spec["x"], 0.25)
        self.assertEqual(PROP_FIELDS["x"], "overlayX")
        self.assertEqual(spec["scale"], 0.4)
        self.assertEqual(PROP_FIELDS["scale"], "overlayScale")

    def test_opcoes_do_seletor_sao_as_sete_do_plano(self):
        self.assertEqual(
            list(EDITOR_TYPES),
            ["linear", "hold", "bezier", "ease-in", "ease-out",
             "auto-bezier", "continuous-bezier"],
        )


class ValorEstaticoTest(unittest.TestCase):
    def test_le_o_campo_do_clipe(self):
        self.assertAlmostEqual(static_value(CLIPE, "opacity"), 0.8, places=5)
        self.assertAlmostEqual(static_value(CLIPE, "x"), 0.25, places=5)
        self.assertAlmostEqual(static_value(CLIPE, "rotation"), 10.0, places=5)

    def test_sem_campo_usa_o_padrao_do_render(self):
        self.assertAlmostEqual(
            static_value({}, "opacity"), OVERLAY_DEFAULTS["overlayOpacity"], places=5
        )
        self.assertAlmostEqual(
            static_value({}, "scale"), OVERLAY_DEFAULTS["overlayScale"], places=5
        )

    def test_valor_fora_da_faixa_e_trazido_para_dentro(self):
        self.assertAlmostEqual(static_value(clipe(overlayOpacity=9.0), "opacity"), 1.0)
        self.assertAlmostEqual(static_value(clipe(overlayX=-9.0), "x"), -1.0)


class OperacoesTest(unittest.TestCase):
    def test_adicionar_ordena_e_nao_duplica_no_mesmo_tempo(self):
        kf = add_keyframe({}, "opacity", 2.0, 1.0)
        kf = add_keyframe(kf, "opacity", 1.0, 0.0)
        self.assertEqual([p["t"] for p in kf["opacity"]], [1.0, 2.0])
        # Mesmo instante = o MESMO ponto com outro valor (nao um segundo ponto).
        kf = add_keyframe(kf, "opacity", 2.0, 0.3)
        self.assertEqual(len(kf["opacity"]), 2)
        self.assertAlmostEqual(kf["opacity"][1]["v"], 0.3, places=6)

    def test_adicionar_preserva_handles_do_mesmo_tipo(self):
        kf = normalize_keyframes(
            {"opacity": [{"t": 1.0, "v": 0.5, "type": "bezier", "out": 0.7}]}
        )
        kf = add_keyframe(kf, "opacity", 1.0, 0.9, "bezier")
        self.assertAlmostEqual(kf["opacity"][0]["out"], 0.7, places=6)
        self.assertAlmostEqual(kf["opacity"][0]["v"], 0.9, places=6)

    def test_mover_por_cima_do_vizinho_nao_deixa_dois_no_mesmo_tempo(self):
        kf = add_keyframe({}, "opacity", 1.0, 0.0)
        kf = add_keyframe(kf, "opacity", 2.0, 1.0)
        kf = move_keyframe(kf, "opacity", 1.0, 2.0, duration=4.0)
        self.assertEqual(len(kf["opacity"]), 1)
        self.assertAlmostEqual(kf["opacity"][0]["t"], 2.0, places=6)

    def test_mover_respeita_a_duracao_do_clipe(self):
        kf = add_keyframe({}, "opacity", 1.0, 0.0)
        kf = move_keyframe(kf, "opacity", 1.0, 99.0, duration=4.0)
        self.assertAlmostEqual(kf["opacity"][0]["t"], 4.0, places=6)

    def test_losango_cria_e_apaga(self):
        kf = toggle_keyframe({}, "opacity", 1.0, 0.4)
        self.assertEqual(len(kf["opacity"]), 1)
        # O valor foi o INTERPOLADO que a tela mostrava -- nao um chute.
        self.assertAlmostEqual(kf["opacity"][0]["v"], 0.4, places=6)
        kf = toggle_keyframe(kf, "opacity", 1.0, 0.4)
        self.assertEqual(kf, {})

    def test_apagar_o_que_nao_existe_e_acao_morta(self):
        kf = add_keyframe({}, "opacity", 1.0, 0.0)
        igual = remove_keyframe(kf, "opacity", 3.0)
        self.assertTrue(same_keyframes(kf, igual))
        self.assertFalse(same_keyframes(kf, remove_keyframe(kf, "opacity", 1.0)))

    def test_trocar_tipo_tira_handles_dos_tipos_calculados(self):
        kf = normalize_keyframes(
            {"opacity": [{"t": 1.0, "v": 0.5, "type": "bezier", "out": 0.7}]}
        )
        kf = set_keyframe_type(kf, "opacity", 1.0, "ease-out")
        ponto = kf["opacity"][0]
        self.assertEqual(ponto["type"], "ease-out")
        self.assertNotIn("out", ponto)
        # E o bezier continua guardando os handles dele.
        kf = set_keyframe_type(kf, "opacity", 1.0, "bezier")
        self.assertIn("out", kf["opacity"][0])

    def test_operacao_sem_ponto_e_identidade(self):
        vazio = {}
        self.assertTrue(
            same_keyframes(set_keyframe_type(vazio, "x", 1.0, "hold"), vazio)
        )
        self.assertTrue(same_keyframes(move_keyframe(vazio, "x", 1.0, 2.0), vazio))
        self.assertTrue(
            same_keyframes(add_keyframe(vazio, "nao_existe", 1.0, 1.0), vazio)
        )

    def test_nao_muta_o_dicionario_do_chamador(self):
        kf = add_keyframe({}, "opacity", 1.0, 0.0)
        antes = repr(kf)
        add_keyframe(kf, "opacity", 2.0, 1.0)
        remove_keyframe(kf, "opacity", 1.0)
        set_keyframe_type(kf, "opacity", 1.0, "hold")
        self.assertEqual(repr(kf), antes, "alguma operacao mutou a entrada")

    def test_outras_propriedades_do_clipe_sobrevivem(self):
        kf = add_keyframe({"x": [{"t": 0.0, "v": 0.0}]}, "opacity", 1.0, 0.5)
        self.assertIn("x", kf)
        self.assertIn("opacity", kf)
        # E apagar a ultima de uma propriedade tira a chave (nao deixa lista vazia).
        kf = remove_keyframe(kf, "opacity", 1.0)
        self.assertNotIn("opacity", kf)
        self.assertIn("x", kf)


class GraficoTest(unittest.TestCase):
    """A curva desenhada e a curva que o FFmpeg vai executar."""

    def _kf(self, tipo="linear"):
        kf = {}
        for t, v in ((0.0, 0.0), (1.0, 0.4), (3.0, 1.0)):
            kf = add_keyframe(kf, "opacity", t, v, tipo)
        return kf

    def test_curva_amostra_com_o_mesmo_interpolador_do_render(self):
        kf = self._kf("ease-out")
        dados = graph_data(clipe(keyframes=kf), "opacity")
        pontos = points_of(kf, "opacity")
        for amostra in dados["curva"]:
            self.assertAlmostEqual(
                amostra["v"], value_at(pontos, amostra["t"]), places=6
            )

    def test_curva_de_hold_nao_vira_rampa(self):
        """O degrau tem de APARECER: por isso os tempos de keyframe entram na
        malha de amostragem (uma malha so uniforme desenharia uma reta entre
        0,4 e 1,0 e esconderia o salto)."""
        kf = add_keyframe({}, "opacity", 1.0, 0.0, "hold")
        kf = add_keyframe(kf, "opacity", 2.0, 1.0, "hold")
        curva = sample_curve(points_of(kf, "opacity"), 3.0, 8, 0.0, "opacity")
        tempos = [p["t"] for p in curva]
        self.assertIn(1.0, tempos)
        self.assertIn(2.0, tempos)
        # Nos dois lados do degrau o valor e 0 e 1 -- sem rampa no meio.
        antes = [p["v"] for p in curva if p["t"] < 2.0]
        self.assertTrue(all(v == 0.0 for v in antes), antes)

    def test_sem_keyframes_o_grafico_mostra_o_valor_atual_do_clipe(self):
        dados = graph_data(CLIPE, "scale")
        self.assertFalse(dados["temKeyframes"])
        self.assertEqual(dados["pontos"], [])
        self.assertTrue(all(p["v"] == dados["estatico"] for p in dados["curva"]))
        self.assertAlmostEqual(dados["estatico"], 0.4, places=5)

    def test_coordenadas_normalizadas_ficam_entre_zero_e_um(self):
        dados = graph_data(clipe(keyframes=self._kf()), "opacity")
        for ponto in dados["curva"] + dados["pontos"]:
            self.assertGreaterEqual(ponto["x"], 0.0)
            self.assertLessEqual(ponto["x"], 1.0)
            self.assertGreaterEqual(ponto["y"], 0.0)
            self.assertLessEqual(ponto["y"], 1.0)
        # O diamante do meio esta em 1s de 4s = 25% da largura.
        self.assertAlmostEqual(dados["pontos"][1]["x"], 0.25, places=5)

    def test_painel_recebe_o_catalogo_e_a_faixa(self):
        dados = graph_data(CLIPE, "rotation")
        self.assertEqual(dados["rotulo"], "Rotação")
        self.assertEqual(dados["campo"], "overlayRotation")
        self.assertEqual(dados["faixa"], [-180.0, 180.0])
        self.assertEqual(dados["tipos"], list(EDITOR_TYPES))
        self.assertAlmostEqual(dados["duracao"], 4.0, places=5)

    def test_duracao_do_grafico_e_a_de_saida(self):
        """Clipe em 2x dura metade: o keyframe e relativo ao tempo de SAIDA."""
        dados = graph_data(clipe(outputDuration=2.0, duration=4.0, speed=2.0), "x")
        self.assertAlmostEqual(dados["duracao"], 2.0, places=5)
        # Sem `outputDuration` no dicionario, a conta cai em duration/speed.
        sem = clipe(outputDuration=None, duration=4.0, speed=4.0)
        sem.pop("outputDuration")
        self.assertAlmostEqual(graph_data(sem, "x")["duracao"], 1.0, places=5)

    def test_clique_vira_tempo_e_valor(self):
        # Canto inferior esquerdo = inicio, valor minimo; canto superior direito
        # = fim, valor maximo. E o inverso exato da normalizacao da curva.
        baixo = graph_point_to_keyframe(0, 120, 240, 120, 4.0, "opacity")
        self.assertAlmostEqual(baixo["t"], 0.0, places=6)
        self.assertAlmostEqual(baixo["v"], 0.0, places=6)
        cima = graph_point_to_keyframe(240, 0, 240, 120, 4.0, "opacity")
        self.assertAlmostEqual(cima["t"], 4.0, places=6)
        self.assertAlmostEqual(cima["v"], 1.0, places=6)
        # Fora da area satura no extremo (nao gera tempo negativo nem valor solto).
        fora = graph_point_to_keyframe(-50, 400, 240, 120, 4.0, "opacity")
        self.assertAlmostEqual(fora["t"], 0.0, places=6)
        self.assertAlmostEqual(fora["v"], 0.0, places=6)

    def test_ponto_e_diamante_da_curva_concordam(self):
        """O diamante e a amostra da curva no mesmo instante: se divergissem, o
        usuario veria o ponto fora da propria linha que arrasta."""
        kf = self._kf("ease-in")
        dados = graph_data(clipe(keyframes=kf), "opacity")
        for diamante in dados["pontos"]:
            self.assertAlmostEqual(
                diamante["y"],
                next(
                    p["y"] for p in dados["curva"] if abs(p["t"] - diamante["t"]) < 1e-6
                ),
                places=6,
            )

    def test_amostras_padrao_e_o_piso(self):
        dados = graph_data(clipe(keyframes=self._kf()), "opacity")
        self.assertGreaterEqual(len(dados["curva"]), DEFAULT_SAMPLES)
        # Duracao zero (clipe degenerado) nao pode estourar nem dividir por zero.
        curva = sample_curve(points_of(self._kf(), "opacity"), 0.0, 4, 0.0, "opacity")
        self.assertTrue(all(p["x"] == 0.0 for p in curva))

    def test_nucleo_nao_depende_de_qt_nem_de_ffmpeg(self):
        """Guarda de classe: o editor tem de continuar puro (suite rapida)."""
        fonte = (REPO_ROOT / "backend" / "editor_core" / "keyframe_editor.py").read_text(
            encoding="utf-8"
        )
        for proibido in ("PySide6", "subprocess", "shutil", "QtCore"):
            self.assertNotIn(proibido, fonte)


if __name__ == "__main__":
    unittest.main()
