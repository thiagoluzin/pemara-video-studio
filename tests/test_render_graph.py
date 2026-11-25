"""Testes do construtor de grafo (onda 2.3).

Sao testes de comparacao de string: provam que o grafo esta certo sem
chamar o FFmpeg. E o que torna transicao e efeito seguros de mexer.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from editor_core.render_graph import (
    EFFECT_TYPES,
    TRANSITION_TYPES,
    atempo_chain,
    build_audio_graph,
    build_video_graph,
    build_video_track_layers,
    clip_output_duration,
    clip_positions,
    effects_filter,
    gap_before,
    normalize_effects,
    normalize_transition,
    timeline_time_map,
    to_output_time,
    transition_durations,
)


def video_spec(duration: float, **extra):
    spec = {
        "input": 0,
        "kind": "video",
        "sourceStart": 0.0,
        "duration": duration,
        "speed": 1.0,
    }
    spec.update(extra)
    return spec


class GraphBasicsTest(unittest.TestCase):
    def test_single_clip_has_no_concat(self):
        filters, label, total = build_video_graph([video_spec(5.0)], 1920, 1080, 30)
        self.assertEqual(label, "v0")
        self.assertAlmostEqual(total, 5.0, places=5)
        self.assertEqual(len(filters), 1)
        self.assertNotIn("concat", filters[0])

    def test_two_clips_without_transition_use_concat(self):
        filters, label, total = build_video_graph(
            [video_spec(5.0), dict(video_spec(4.0), input=1)], 1920, 1080, 30
        )
        self.assertEqual(label, "vbase")
        self.assertAlmostEqual(total, 9.0, places=5)
        self.assertIn("concat=n=2:v=1:a=0[vbase]", filters[-1])

    def test_prepare_filter_scales_pads_and_normalizes(self):
        filters, _label, _total = build_video_graph([video_spec(1.0)], 640, 360, 25)
        self.assertTrue(filters[0].startswith("[0:v]trim=start=0.000000:duration=1.000000"))
        self.assertIn("scale=640:360:force_original_aspect_ratio=decrease", filters[0])
        self.assertIn("pad=640:360:(ow-iw)/2:(oh-ih)/2:black", filters[0])
        self.assertIn("setsar=1", filters[0])
        self.assertIn("fps=25.000000", filters[0])
        self.assertIn("format=yuv420p[v0]", filters[0])

    def test_image_clip_trims_by_duration_only(self):
        filters, _label, _total = build_video_graph(
            [dict(video_spec(3.0), kind="image")], 1280, 720, 30
        )
        self.assertIn("trim=duration=3.000000", filters[0])
        self.assertNotIn("trim=start", filters[0])


class TransitionTest(unittest.TestCase):
    def test_xfade_offset_discounts_previous_transitions(self):
        specs = [
            video_spec(5.0),
            dict(video_spec(4.0), input=1, transitionIn={"type": "fade", "duration": 0.6}),
            dict(video_spec(3.0), input=2, transitionIn={"type": "wipeleft", "duration": 0.5}),
        ]
        filters, _label, total = build_video_graph(specs, 1920, 1080, 30)
        self.assertIn(
            "[v0][v1]xfade=transition=fade:duration=0.600000:offset=4.400000,settb=1/30[vx1]",
            filters,
        )
        # 5 + 4 - 0.6 = 8.4 -> proximo offset = 8.4 + 3 - 0.5 = 10.9
        self.assertIn(
            "[vx1][v2]xfade=transition=wipeleft:duration=0.500000:offset=7.900000,settb=1/30[vx2]",
            filters,
        )
        self.assertAlmostEqual(total, 5 + 4 + 3 - 0.6 - 0.5, places=5)

    def test_transition_never_longer_than_the_shortest_side(self):
        specs = [
            video_spec(0.5),
            dict(video_spec(10.0), input=1, transitionIn={"type": "fade", "duration": 4.0}),
        ]
        durations = transition_durations(specs)
        self.assertLessEqual(durations[1], 0.5)
        filters, _label, total = build_video_graph(specs, 640, 360, 30)
        self.assertGreater(total, 0.0)
        self.assertIn("xfade", filters[-1])

    def test_first_clip_never_has_transition(self):
        durations = transition_durations(
            [dict(video_spec(5.0), transitionIn={"type": "fade", "duration": 1.0})]
        )
        self.assertEqual(durations[0], 0.0)

    def test_unknown_transition_falls_back_to_a_real_one(self):
        # Item 44: o catalogo deixou de ser uma lista fixa de nove nomes. O
        # que importa nao e o nome do padrao, e que a saida seja SEMPRE um id
        # do registro -- nunca uma string que o FFmpeg rejeite.
        padrao = normalize_transition({"type": "nope", "duration": 1.0})["type"]
        self.assertEqual(padrao, "cross_dissolve")
        self.assertIn(padrao, TRANSITION_TYPES)
        self.assertIsNone(normalize_transition({"type": "fade", "duration": 0.01}))
        self.assertIsNone(normalize_transition("fade"))
        for kind in TRANSITION_TYPES:
            self.assertEqual(normalize_transition({"type": kind, "duration": 0.5})["type"], kind)

    def test_nome_legado_vira_familia_sem_perder_a_direcao(self):
        """`wiperight` (projeto antigo) nao pode virar um wipe para a esquerda."""
        self.assertEqual(
            normalize_transition({"type": "wiperight", "duration": 0.5}),
            {
                "type": "wipe",
                "duration": 0.5,
                "direction": "right",
                "alignment": "end",
                "easing": "linear",
                "params": {},
            },
        )


class SpeedTest(unittest.TestCase):
    def test_speed_changes_output_duration(self):
        self.assertAlmostEqual(clip_output_duration({"duration": 10.0, "speed": 2.0}), 5.0)
        self.assertAlmostEqual(clip_output_duration({"duration": 10.0, "speed": 0.5}), 20.0)

    def test_setpts_applied_on_video(self):
        filters, _label, total = build_video_graph(
            [dict(video_spec(10.0), speed=2.0)], 1280, 720, 30
        )
        self.assertIn("setpts=(PTS-STARTPTS)/2.000000", filters[0])
        self.assertAlmostEqual(total, 5.0, places=5)

    def test_freeze_ignora_velocidade_e_segura_o_quadro(self):
        # Item 18: congelar mantem a duracao cheia (a velocidade nao encurta).
        self.assertEqual(
            clip_output_duration({"duration": 4.0, "speed": 2.0, "freeze": True}), 4.0
        )
        self.assertAlmostEqual(clip_output_duration({"duration": 4.0, "speed": 2.0}), 2.0)
        filters, _label, total = build_video_graph(
            [dict(video_spec(3.0), freeze=True, sourceStart=1.0)], 320, 240, 10
        )
        filtro = " ".join(filters)
        self.assertIn("tpad=stop_mode=clone", filtro)
        self.assertNotIn("setpts=(PTS-STARTPTS)/", filtro)
        self.assertAlmostEqual(total, 3.0, places=5)

    def test_reverse_adiciona_filtro_reverse(self):
        filters, _label, _total = build_video_graph(
            [dict(video_spec(2.0), reverse=True)], 320, 240, 10
        )
        self.assertIn("reverse", " ".join(filters))

    def test_fill_frame_usa_increase_e_crop(self):
        """Itens 338/339: fillFrame preenche e apara; padrao mantem barras."""
        padrao = " ".join(build_video_graph([video_spec(1.0)], 1920, 1080, 30)[0])
        self.assertIn("force_original_aspect_ratio=decrease", padrao)
        self.assertIn("pad=1920:1080", padrao)
        cheio = " ".join(
            build_video_graph([dict(video_spec(1.0), fillFrame=True)], 1920, 1080, 30)[0]
        )
        self.assertIn("force_original_aspect_ratio=increase", cheio)
        self.assertIn("crop=1920:1080", cheio)
        self.assertNotIn("pad=1920:1080", cheio)

    def test_optical_flow_em_camera_lenta_usa_minterpolate(self):
        filters, _label, _total = build_video_graph(
            [dict(video_spec(2.0), speed=0.5, timeInterpolation="optical_flow")],
            320, 240, 30,
        )
        self.assertIn(
            "minterpolate=fps=30.000000:mi_mode=mci", " ".join(filters)
        )

    def test_blending_usa_mi_mode_blend(self):
        filters, _label, _total = build_video_graph(
            [dict(video_spec(2.0), speed=0.5, timeInterpolation="blending")],
            320, 240, 30,
        )
        self.assertIn("mi_mode=blend", " ".join(filters))

    def test_sampling_nao_interpola(self):
        filters, _label, _total = build_video_graph(
            [dict(video_spec(2.0), speed=0.5)], 320, 240, 30
        )
        self.assertNotIn("minterpolate", " ".join(filters))

    def test_interpolacao_nao_entra_acelerando(self):
        filters, _label, _total = build_video_graph(
            [dict(video_spec(2.0), speed=2.0, timeInterpolation="optical_flow")],
            320, 240, 30,
        )
        self.assertNotIn("minterpolate", " ".join(filters))

    def test_speed_ramp_duracao_e_expressao(self):
        # Fonte de 2 s: 0-1 s a 1x consome 1 s de fonte; o resto (1 s) a 0.5x
        # leva 2 s de saida -> T = 3 s.
        clip = {
            "duration": 2.0,
            "speed": 1.0,
            "speedRamp": [{"t": 0, "speed": 1.0}, {"t": 1, "speed": 0.5}],
        }
        self.assertAlmostEqual(clip_output_duration(clip), 3.0, places=5)
        filtros, _label, _total = build_video_graph(
            [
                dict(
                    video_spec(2.0),
                    speed=1.0,
                    speedRamp=[{"t": 0, "speed": 1.0}, {"t": 1, "speed": 0.5}],
                )
            ],
            320,
            240,
            30,
        )
        texto = " ".join(filtros)
        self.assertIn("setpts=(if(lt(PTS*TB\\,", texto)

    def test_rampa_com_um_ponto_vira_velocidade_fixa(self):
        clip = {"duration": 4.0, "speed": 2.0, "speedRamp": [{"t": 0, "speed": 3.0}]}
        self.assertAlmostEqual(clip_output_duration(clip), 2.0, places=5)

    def test_atempo_chains_outside_supported_range(self):
        self.assertEqual(atempo_chain(1.0), "atempo=1.000000")
        self.assertEqual(atempo_chain(2.0), "atempo=2.000000")
        self.assertEqual(atempo_chain(4.0), "atempo=2.000000,atempo=2.000000")
        self.assertEqual(atempo_chain(0.25), "atempo=0.500000,atempo=0.500000")

    def test_atempo_present_on_audio(self):
        filters, label = build_audio_graph(
            [{"input": 0, "sourceStart": 0, "duration": 4, "speed": 2.0, "volume": 1.0}],
            chained=True,
            out_label="achain",
        )
        self.assertIn("atempo=2.000000", filters[0])
        self.assertEqual(label, "achain")


class EffectsTest(unittest.TestCase):
    def test_eq_merges_three_controls(self):
        raw = [
            {"type": "brightness", "value": 0.1},
            {"type": "contrast", "value": 1.2},
            {"type": "saturation", "value": 0.8},
        ]
        self.assertEqual(
            effects_filter(normalize_effects(raw)),
            "eq=brightness=0.100000:contrast=1.200000:saturation=0.800000",
        )

    def test_blur_uses_gblur(self):
        self.assertEqual(
            effects_filter(normalize_effects([{"type": "blur", "value": 2}])),
            "gblur=sigma=2.000000",
        )

    def test_temperature_uses_colorbalance(self):
        result = effects_filter(normalize_effects([{"type": "temperature", "value": 0.5}]))
        self.assertIn("colorbalance=", result)
        self.assertIn("bs=-0.250000", result)
        # Sombras, medios e altos: o colorbalance pesa cada faixa pela
        # luminosidade e, so com sombras, um quadro de tom medio nao muda.
        self.assertIn("rm=0.250000", result)
        self.assertIn("rh=0.250000", result)
        self.assertIn("bm=-0.250000", result)
        self.assertIn("bh=-0.250000", result)

    def test_vignette_uses_vignette(self):
        result = effects_filter(normalize_effects([{"type": "vignette", "value": 1.0}]))
        self.assertTrue(result.startswith("vignette=angle="))

    def test_values_are_clamped(self):
        normalized = normalize_effects([{"type": "brightness", "value": 99}])
        self.assertEqual(normalized[0]["value"], 1.0)
        # saturacao 0 e preto e branco -- efeito valido, nao deve ser descartado.
        normalized = normalize_effects([{"type": "saturation", "value": -50}])
        self.assertEqual(normalized[0]["value"], 0.0)

    def test_noop_effects_are_dropped(self):
        self.assertEqual(normalize_effects([{"type": "brightness", "value": 0}]), [])
        self.assertEqual(normalize_effects([{"type": "blur", "value": 0}]), [])
        self.assertEqual(normalize_effects([{"type": "uva", "value": 1}]), [])
        self.assertEqual(normalize_effects("nada"), [])

    def test_every_supported_effect_renders(self):
        for kind in EFFECT_TYPES:
            self.assertTrue(effects_filter(normalize_effects([{"type": kind, "value": 0.4}])))


class AudioGraphTest(unittest.TestCase):
    def test_chain_uses_acrossfade_on_transition(self):
        specs = [
            {"input": 0, "sourceStart": 0, "duration": 5, "volume": 1.0},
            {
                "input": 1,
                "sourceStart": 0,
                "duration": 4,
                "volume": 0.5,
                "transitionIn": {"type": "fade", "duration": 0.6},
            },
        ]
        filters, label = build_audio_graph(specs, chained=True, out_label="achain")
        self.assertIn("acrossfade=d=0.600000:c1=tri:c2=tri", filters[-2])
        self.assertEqual(label, "achain")

    def test_chain_without_transition_uses_concat(self):
        specs = [
            {"input": 0, "sourceStart": 0, "duration": 5, "volume": 1.0},
            {"input": 1, "sourceStart": 0, "duration": 4, "volume": 1.0},
        ]
        filters, _label = build_audio_graph(specs, chained=True)
        self.assertTrue(any("concat=n=2:v=0:a=1" in item for item in filters))

    def test_mix_delays_each_track(self):
        specs = [
            {"input": 1, "sourceStart": 0, "duration": 3, "volume": 1.0, "delay": 2.5},
            {"input": 2, "sourceStart": 0, "duration": 3, "volume": 0.4, "delay": 0.0},
        ]
        filters, label = build_audio_graph(specs)
        self.assertIn("aresample=48000,adelay=120000S:all=1", filters[2])
        self.assertIn("amix=inputs=2", filters[-1])
        self.assertEqual(label, "aout")

    def test_empty_audio_graph_is_inert(self):
        self.assertEqual(build_audio_graph([]), ([], ""))


class TimelineMapTest(unittest.TestCase):
    def test_alignment_consumption_matches_video_output(self):
        for alignment, expected in (("end", 3.5), ("center", 3.75), ("start", 4)):
            specs = [video_spec(2, timelineStart=0), video_spec(2, input=1, timelineStart=2,
                transitionIn={"type": "fade", "duration": .5, "alignment": alignment})]
            _filters, _label, duration = build_video_graph(specs, 320, 240, 20)
            self.assertEqual(duration, expected)
            self.assertEqual(to_output_time(4, timeline_time_map(specs)), expected)

    def test_output_time_discounts_transitions(self):
        specs = [
            video_spec(5.0),
            dict(video_spec(4.0), input=1, transitionIn={"type": "fade", "duration": 0.6}),
        ]
        points = timeline_time_map(specs)
        self.assertAlmostEqual(to_output_time(0.0, points), 0.0, places=5)
        self.assertAlmostEqual(to_output_time(3.0, points), 3.0, places=5)
        # Depois do corte em 5 s crus, a saida ja perdeu 0.6 s.
        self.assertAlmostEqual(to_output_time(6.0, points), 5.4, places=5)
        self.assertAlmostEqual(to_output_time(9.0, points), 8.4, places=5)

    def test_without_transition_output_equals_input(self):
        points = timeline_time_map([video_spec(5.0), dict(video_spec(4.0), input=1)])
        for value in (0.0, 2.5, 5.0, 9.0):
            self.assertAlmostEqual(to_output_time(value, points), value, places=5)


class GapTest(unittest.TestCase):
    """O vazio entre dois clipes da V1 e TEMPO REAL (secao 7).

    Antes a trilha principal era uma fila: o `timelineStart` era reescrito a
    cada gravacao e dois clipes nunca podiam estar separados. Como o grafo
    `concat` encosta os trechos, o vazio tem de virar preto explicitamente --
    senao o clipe seguinte apareceria colado no anterior.
    """

    def test_posicoes_vem_do_timeline_start(self):
        specs = [
            video_spec(5.0, timelineStart=0.0),
            dict(video_spec(4.0), input=1, timelineStart=8.0),
        ]
        self.assertEqual(clip_positions(specs), [0.0, 8.0])
        self.assertEqual(gap_before(specs), [0.0, 3.0])

    def test_vazio_inicial_preserva_origem_antes_da_composicao(self):
        for specs, expected in [
            ([video_spec(1.5, timelineStart=1)], 2.5),
            ([video_spec(2, timelineStart=1), dict(video_spec(2), input=1, timelineStart=3)], 5),
            ([video_spec(2, timelineStart=1), dict(video_spec(2), input=1, timelineStart=3,
               transitionIn={"type": "fade", "duration": .5})], 4.5),
        ]:
            with self.subTest(specs=specs):
                filters, label, duration = build_video_graph(specs, 320, 240, 20)
                self.assertEqual(duration, expected)
                self.assertEqual(label, "vorigin")
                self.assertIn("color=c=black:s=320x240:r=20", ";".join(filters))
                self.assertEqual(to_output_time(1, timeline_time_map(specs)), 1)

    def test_sem_timeline_start_cai_no_modo_encostado(self):
        specs = [video_spec(5.0), dict(video_spec(4.0), input=1)]
        self.assertEqual(clip_positions(specs), [0.0, 5.0])
        self.assertEqual(gap_before(specs), [0.0, 0.0])

    def test_o_vazio_entra_no_grafo_como_preto(self):
        specs = [
            video_spec(5.0, timelineStart=0.0),
            dict(video_spec(4.0), input=1, timelineStart=8.0),
        ]
        filters, _label, total = build_video_graph(specs, 1920, 1080, 30)
        juntos = ";".join(filters)
        self.assertIn("tpad", juntos)
        # A opcao de preenchimento do `tpad` chama `color`; `stop_color` nao
        # existe e o FFmpeg recusa o filtro inteiro com o nome errado.
        self.assertIn("color=black", juntos)
        self.assertNotIn("stop_color", juntos)
        # 5 + 3 de vazio + 4 = 12 s de filme, nao 9.
        self.assertAlmostEqual(total, 12.0, places=5)

    def test_clipes_encostados_nao_geram_tpad(self):
        specs = [
            video_spec(5.0, timelineStart=0.0),
            dict(video_spec(4.0), input=1, timelineStart=5.0),
        ]
        filters, _label, total = build_video_graph(specs, 1920, 1080, 30)
        self.assertNotIn("tpad", ";".join(filters))
        self.assertAlmostEqual(total, 9.0, places=5)

    def test_transicao_nao_atravessa_o_vazio(self):
        """`xfade` sobre um buraco misturaria imagem com um preto que nao existe."""
        specs = [
            video_spec(5.0, timelineStart=0.0),
            dict(
                video_spec(4.0),
                input=1,
                timelineStart=8.0,
                transitionIn={"type": "fade", "duration": 0.6},
            ),
        ]
        self.assertEqual(transition_durations(specs), [0.0, 0.0])

    def test_o_mapa_de_tempo_respeita_o_vazio(self):
        specs = [
            video_spec(5.0, timelineStart=0.0),
            dict(video_spec(4.0), input=1, timelineStart=8.0),
        ]
        points = timeline_time_map(specs)
        # Um tempo dentro do vazio continua sendo ele mesmo na saida.
        self.assertAlmostEqual(to_output_time(6.5, points), 6.5, places=5)
        self.assertAlmostEqual(to_output_time(8.0, points), 8.0, places=5)
        self.assertAlmostEqual(to_output_time(10.0, points), 10.0, places=5)


class VideoTrackLayersTest(unittest.TestCase):
    """Fase 1B: multiplas faixas de video empilhadas como camadas RGBA.

    Regra do projeto: o grafo so esta certo se o FFmpeg O ACEITA de verdade --
    comparar a string nao basta (foi assim que um `tpad=stop_color` falso passou
    por 654 testes e quebrou o primeiro render). Por isso ha um teste que
    EXECUTA o filtro e confere o pixel.
    """

    def test_duas_faixas_empilham_com_base_transparente_e_overlay(self):
        tracks = [
            [video_spec(2.0, input=0, timelineStart=0.0)],
            [video_spec(2.0, input=1, timelineStart=1.0)],
        ]
        filters, label, total = build_video_track_layers(tracks, 320, 240, 30, [(0.0, 0.0)])
        juntos = ";".join(filters)
        # Tela transparente (alpha zerado) como base.
        self.assertIn("colorchannelmixer=aa=0", juntos)
        # Pelo menos um overlay de camada posicionado no tempo.
        self.assertIn("overlay=format=auto", juntos)
        self.assertIn("enable='gte(t,1.000000)*lt(t,3.000000)'", juntos)
        # total = max(2.0, 1.0+2.0) = 3.0.
        self.assertAlmostEqual(total, 3.0, places=5)
        self.assertEqual(label, "vs1")

    def test_faixa_unica_tem_o_mesmo_total_da_build_video_graph(self):
        tracks = [[video_spec(5.0, input=0)]]
        _f, _l, total = build_video_track_layers(tracks, 1920, 1080, 30, [(0.0, 0.0)])
        self.assertAlmostEqual(total, 5.0, places=5)

    def test_vazio_da_faixa_de_cima_revela_a_de_baixo(self):
        # V1: 0..5; V2: 3..5 (vazio na V2 entre 0 e 3). Onde a V2 nao tem
        # clipe, a V1 tem de aparecer.
        tracks = [
            [video_spec(5.0, input=0, timelineStart=0.0)],
            [video_spec(2.0, input=1, timelineStart=3.0)],
        ]
        filters, _l, total = build_video_track_layers(tracks, 320, 240, 30, [(0.0, 0.0)])
        self.assertAlmostEqual(total, 5.0, places=5)
        self.assertIn("enable='between(t,3.000000,5.000000)'", ";".join(filters))

    def test_ffmpeg_aceita_e_empilha_de_verdade(self):
        """Executa o grafo num par de fontes coloridas e confere o pixel.

        V1 = vermelho (0..2s); V2 = azul (1..3s). Em 0,5s so a V1 esta visivel
        (vermelho); em 1,5s a V2 esta por cima (azul). E a prova de que o
        empilhamento funciona, nao so de que o texto do filtro compila.
        """
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        tracks = [
            [video_spec(2.0, input=0, timelineStart=0.0)],
            [video_spec(2.0, input=1, timelineStart=1.0)],
        ]
        filters, label, total = build_video_track_layers(tracks, 160, 120, 30, [(0.0, 0.0)])
        fc = ";".join(filters) + f";[{label}]format=yuv420p[out]"
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out.mp4"
            cmd = [
                ffmpeg, "-hide_banner", "-y",
                "-f", "lavfi", "-i", "color=c=red:s=160x120:r=30:d=2",
                "-f", "lavfi", "-i", "color=c=blue:s=160x120:r=30:d=2",
                "-filter_complex", fc, "-map", "[out]",
                "-t", f"{total:.3f}", "-pix_fmt", "yuv420p", str(out),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(out.is_file())
            for ts, esperado in ((0.5, "red"), (1.5, "blue")):
                raw = subprocess.run(
                    [ffmpeg, "-hide_banner", "-y", "-ss", f"{ts}", "-i", str(out),
                     "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                    capture_output=True,
                )
                self.assertEqual(raw.returncode, 0, raw.stderr)
                data = raw.stdout
                n = 160 * 120
                self.assertEqual(len(data), n * 3, f"frame em t={ts} veio truncado")
                rmean = sum(data[0::3]) / n
                bmean = sum(data[2::3]) / n
                if esperado == "red":
                    self.assertGreater(rmean, bmean + 40, f"t={ts} deveria ser vermelho")
                else:
                    self.assertGreater(bmean, rmean + 40, f"t={ts} deveria ser azul")


class EffectStackTest(unittest.TestCase):
    """Itens 77/79: pilha de efeitos -- ordem, desligar sem remover, id."""

    def test_efeito_ligado_e_neutro_continua_descartado(self):
        """Compatibilidade: brilho 0 ligado nao tem efeito e sai do modelo."""
        self.assertEqual(normalize_effects([{"type": "brightness", "value": 0.0}]), [])

    def test_efeito_desligado_persiste_no_modelo(self):
        """Desligar NAO e remover: o efeito continua na pilha com o valor."""
        norm = normalize_effects(
            [{"type": "brightness", "value": 0.0, "enabled": False}]
        )
        self.assertEqual(len(norm), 1)
        self.assertEqual(norm[0]["type"], "brightness")
        self.assertIs(norm[0]["enabled"], False)

    def test_efeito_desligado_nao_entra_no_filtro(self):
        norm = normalize_effects(
            [
                {"type": "blur", "value": 2.0, "enabled": False},
                {"type": "vignette", "value": 0.5},
            ]
        )
        filtro = effects_filter(norm)
        self.assertNotIn("gblur", filtro)
        self.assertIn("vignette", filtro)

    def test_ordem_da_pilha_e_preservada(self):
        """A ordem da lista e a ordem da pilha: blur antes da vinheta e vice-versa."""
        blur_antes = effects_filter(
            normalize_effects(
                [{"type": "blur", "value": 1.0}, {"type": "vignette", "value": 0.5}]
            )
        )
        self.assertLess(blur_antes.index("gblur"), blur_antes.index("vignette"))
        vinheta_antes = effects_filter(
            normalize_effects(
                [{"type": "vignette", "value": 0.5}, {"type": "blur", "value": 1.0}]
            )
        )
        self.assertLess(vinheta_antes.index("vignette"), vinheta_antes.index("gblur"))

    def test_id_do_efeito_e_preservado(self):
        norm = normalize_effects([{"type": "blur", "value": 1.0, "id": "fx01"}])
        self.assertEqual(norm[0]["id"], "fx01")

    def test_formato_antigo_nao_ganha_chaves_novas(self):
        """Projeto antigo: so type/value, sem `id` nem `enabled`."""
        norm = normalize_effects([{"type": "blur", "value": 1.0}])
        self.assertEqual(norm, [{"type": "blur", "value": 1.0}])

    def test_build_video_graph_ignora_efeito_desligado(self):
        filters, _label, _total = build_video_graph(
            [video_spec(2.0, effects=[{"type": "blur", "value": 2.0, "enabled": False}])],
            320,
            240,
            30,
        )
        self.assertNotIn("gblur", ";".join(filters))


if __name__ == "__main__":
    unittest.main()
