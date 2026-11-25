"""Testes da camada global de cor (onda 7).

Comparacao de string: provam que a composicao do ajuste esta certa sem
chamar o FFmpeg. Cobre tres coisas que ja deram errado em camadas
anteriores: valor fora de faixa aceito, filtro emitido com parametro que o
FFmpeg rejeita (gblur com sigma 0 e o caso classico) e ordem da cadeia.
"""

from __future__ import annotations

import math
import unittest

from editor_core.grade_graph import (
    GRADE_DEFAULTS,
    GRADE_FIELD_KEYS,
    GRADE_PRESET_LABELS,
    GRADE_PRESETS,
    GRADE_RANGES,
    GRADE_UI,
    build_grade_filters,
    grade_fields,
    grade_is_neutral,
    grade_payload,
    grade_to_ui,
    normalize_grade,
    ui_to_grade,
)


class NormalizeGradeTest(unittest.TestCase):
    def test_defaults_when_empty(self):
        self.assertEqual(normalize_grade({}), {**GRADE_DEFAULTS, "toneMap": "none"})

    def test_non_dict_returns_defaults(self):
        esperado = {**GRADE_DEFAULTS, "toneMap": "none"}
        self.assertEqual(normalize_grade(None), esperado)
        self.assertEqual(normalize_grade("nada"), esperado)
        self.assertEqual(normalize_grade([1, 2]), esperado)

    def test_clamps_out_of_range(self):
        result = normalize_grade(
            {
                "enabled": True,
                "brightness": 9.0,
                "contrast": -4.0,
                "saturation": 40.0,
                "blur": -1.0,
                "vignette": 3.0,
            }
        )
        self.assertEqual(result["brightness"], 1.0)
        self.assertEqual(result["contrast"], 0.0)
        # Saturacao para em 2.0: o `eq` aceita 3.0, mas ali a imagem vira
        # desenho. O teto e da camada global, nao do FFmpeg.
        self.assertEqual(result["saturation"], 2.0)
        self.assertEqual(result["blur"], 0.0)
        self.assertEqual(result["vignette"], 1.0)

    def test_garbage_numbers_use_default(self):
        result = normalize_grade({"enabled": True, "contrast": "muito alto"})
        self.assertEqual(result["contrast"], GRADE_DEFAULTS["contrast"])

    def test_enabled_is_always_bool(self):
        self.assertIs(normalize_grade({})["enabled"], False)
        self.assertIs(normalize_grade({"enabled": "sim"})["enabled"], True)

    def test_field_keys_cover_every_range(self):
        self.assertEqual(set(GRADE_FIELD_KEYS), set(GRADE_RANGES))
        self.assertEqual(set(GRADE_FIELD_KEYS) | {"enabled"}, set(GRADE_DEFAULTS))


class GradeNeutralTest(unittest.TestCase):
    def test_disabled_is_neutral(self):
        self.assertTrue(grade_is_neutral({"enabled": False, "brightness": 0.5}))

    def test_enabled_but_untouched_is_neutral(self):
        self.assertTrue(grade_is_neutral({"enabled": True}))
        self.assertTrue(grade_is_neutral(GRADE_DEFAULTS))

    def test_any_change_breaks_neutrality(self):
        for key in GRADE_FIELD_KEYS:
            with self.subTest(key=key):
                value = 2.0 if key in {"contrast", "saturation"} else 0.5
                self.assertFalse(grade_is_neutral({"enabled": True, key: value}))

    def test_neutral_grade_emits_nothing(self):
        filters, label = build_grade_filters({"enabled": True}, "v0")
        self.assertEqual(filters, [])
        self.assertEqual(label, "v0")

    def test_tone_map_desconhecido_vira_none(self):
        self.assertEqual(normalize_grade({"toneMap": "xyz"})["toneMap"], "none")
        self.assertEqual(normalize_grade({})["toneMap"], "none")

    def test_tone_map_quebra_neutralidade(self):
        self.assertFalse(grade_is_neutral({"enabled": True, "toneMap": "hdr_to_sdr"}))

    def test_tone_map_entra_primeiro_na_cadeia(self):
        filters, _label = build_grade_filters(
            {"enabled": True, "toneMap": "hdr_to_sdr", "brightness": 0.2}, "v0"
        )
        self.assertEqual(len(filters), 1)
        self.assertIn("zscale=transfer=linear", filters[0])
        self.assertIn("tonemap=hable", filters[0])
        # O tone map vem antes do ajuste criativo (eq).
        self.assertLess(filters[0].index("zscale"), filters[0].index("eq="))


class ColorBlocksTest(unittest.TestCase):
    """Itens 47/50/51/52 integrados ao grade global."""

    def test_blocos_neutros_nao_entram_no_projeto(self):
        clean = normalize_grade(
            {
                "curves": {},
                "wheels": {"gain": {"r": 0.0}},
                "hslSecondary": {},
                "colorManagement": {"enabled": False},
            }
        )
        for key in ("curves", "wheels", "hslSecondary", "colorManagement"):
            self.assertNotIn(key, clean)

    def test_curva_identidade_nao_entra(self):
        clean = normalize_grade({"curves": {"master": [[0, 0], [1, 1]]}})
        self.assertNotIn("curves", clean)

    def test_curva_com_pontos_gera_filtro(self):
        grade = {"enabled": True, "curves": {"master": [[0, 0], [0.5, 0.8], [1, 1]]}}
        self.assertIn("curves", normalize_grade(grade))
        filters, _ = build_grade_filters(grade, "v0")
        self.assertTrue(any("curves=" in f for f in filters), filters)

    def test_rodas_geram_colorbalance(self):
        grade = {"enabled": True, "wheels": {"gain": {"r": 0.2}}}
        self.assertIn("wheels", normalize_grade(grade))
        filters, _ = build_grade_filters(grade, "v0")
        self.assertTrue(any("colorbalance=" in f for f in filters), filters)

    def test_hsl_secondary_gera_huesaturation(self):
        grade = {"enabled": True, "hslSecondary": {"red": {"hue": 30}}}
        self.assertIn("hslSecondary", normalize_grade(grade))
        filters, _ = build_grade_filters(grade, "v0")
        self.assertTrue(any("huesaturation=" in f for f in filters), filters)

    def test_lut_de_entrada_entra_no_grade(self):
        grade = {"enabled": True, "lut": {"path": "C:/luts/id.cube", "intensity": 1.0}}
        self.assertIn("lut", normalize_grade(grade))
        filters, _ = build_grade_filters(grade, "v0")
        self.assertTrue(any("lut3d" in f for f in filters), filters)

    def test_lut_sem_caminho_nao_entra(self):
        self.assertNotIn("lut", normalize_grade({"lut": {"intensity": 0.5}}))

    def test_lut_parcial_usa_ramo_de_mistura(self):
        grade = {"enabled": True, "lut": {"path": "C:/luts/id.cube", "intensity": 0.5}}
        filters, _ = build_grade_filters(grade, "v0")
        self.assertTrue(any("blend=" in f for f in filters), filters)

    def test_color_management_usa_colorspace(self):
        grade = {
            "enabled": True,
            "colorManagement": {
                "enabled": True, "input": "bt709", "working": "bt2020", "output": "bt709",
            },
        }
        self.assertIn("colorManagement", normalize_grade(grade))
        filters, _ = build_grade_filters(grade, "v0")
        self.assertTrue(any("colorspace" in f for f in filters), filters)
        # O gerenciamento substitui o tone map legado (que usava zscale).
        self.assertFalse(any("zscale" in f for f in filters), filters)


class BuildGradeFiltersTest(unittest.TestCase):
    def test_disabled_emits_nothing(self):
        filters, label = build_grade_filters(
            {"enabled": False, "brightness": 0.4}, "v0"
        )
        self.assertEqual(filters, [])
        self.assertEqual(label, "v0")

    def test_brightness_only(self):
        filters, label = build_grade_filters(
            {"enabled": True, "brightness": 0.25}, "v0"
        )
        self.assertEqual(len(filters), 1)
        self.assertIn("eq=brightness=0.250000", filters[0])
        self.assertEqual(label, "vgrade")

    def test_custom_output_label(self):
        _, label = build_grade_filters({"enabled": True, "brightness": 0.1}, "v1", "vcor")
        self.assertEqual(label, "vcor")

    def test_eq_groups_three_controls(self):
        filters, _ = build_grade_filters(
            {
                "enabled": True,
                "brightness": 0.1,
                "contrast": 1.2,
                "saturation": 0.8,
            },
            "v0",
        )
        self.assertIn("eq=brightness=0.100000:contrast=1.200000:saturation=0.800000", filters[0])

    def test_temperature_uses_colorbalance(self):
        filters, _ = build_grade_filters({"enabled": True, "temperature": 0.45}, "v0")
        # As tres faixas (sombra, medio, alto): so sombra deixa o efeito
        # invisivel em quadro de tom medio.
        self.assertIn("colorbalance=rs=0.225000:rm=0.225000:rh=0.225000", filters[0])
        self.assertIn("bs=-0.225000:bm=-0.225000:bh=-0.225000", filters[0])

    def test_blur_never_gets_zero_sigma(self):
        """`gblur` rejeita sigma 0; o filtro nao pode ser emitido a esmo."""
        filters, _ = build_grade_filters({"enabled": True, "blur": 0.0}, "v0")
        self.assertEqual(filters, [])
        filters, _ = build_grade_filters({"enabled": True, "blur": 1.2}, "v0")
        self.assertIn("gblur=sigma=1.200000", filters[0])
        self.assertNotIn("sigma=0.000000", filters[0])

    def test_sharpen_uses_unsharp(self):
        filters, _ = build_grade_filters({"enabled": True, "sharpen": 0.25}, "v0")
        self.assertIn("unsharp=5:5:0.250000:5:5:0.0", filters[0])

    def test_vignette_angle_is_within_ffmpeg_range(self):
        filters, _ = build_grade_filters({"enabled": True, "vignette": 1.0}, "v0")
        angle = float(filters[0].split("vignette=angle=")[1].split("[")[0])
        self.assertLess(angle, math.pi / 2)

    def test_chain_order_eq_then_color_then_blur_then_sharpen_then_vignette(self):
        filters, _ = build_grade_filters(
            {
                "enabled": True,
                "brightness": 0.1,
                "temperature": -0.5,
                "blur": 2.0,
                "sharpen": 0.5,
                "vignette": 0.5,
            },
            "v0",
        )
        chain = filters[0]
        self.assertIn("eq=", chain)
        self.assertIn("colorbalance=", chain)
        self.assertIn("gblur=", chain)
        self.assertIn("unsharp=", chain)
        self.assertIn("vignette=", chain)
        self.assertLess(chain.index("eq="), chain.index("colorbalance="))
        self.assertLess(chain.index("colorbalance="), chain.index("gblur="))
        self.assertLess(chain.index("gblur="), chain.index("unsharp="))
        self.assertLess(chain.index("unsharp="), chain.index("vignette="))

    def test_chain_uses_in_and_out_labels(self):
        filters, label = build_grade_filters(
            {"enabled": True, "blur": 1.0}, "vbase", "vsaida"
        )
        self.assertTrue(filters[0].startswith("[vbase]"))
        self.assertTrue(filters[0].endswith("[vsaida]"))
        self.assertEqual(label, "vsaida")


class GradePresetsTest(unittest.TestCase):
    def test_neutro_matches_defaults(self):
        neutro = {key: GRADE_DEFAULTS[key] for key in GRADE_FIELD_KEYS}
        self.assertEqual(GRADE_PRESETS["neutro"], neutro)

    def test_every_preset_stays_in_range(self):
        for name, values in GRADE_PRESETS.items():
            with self.subTest(preset=name):
                self.assertEqual(set(values), set(GRADE_FIELD_KEYS))
                for key, value in values.items():
                    low, high = GRADE_RANGES[key]
                    self.assertGreaterEqual(value, low, f"{name}.{key}")
                    self.assertLessEqual(value, high, f"{name}.{key}")

    def test_every_preset_has_a_label(self):
        self.assertEqual(set(GRADE_PRESET_LABELS), set(GRADE_PRESETS))

    def test_presets_are_visible_not_decorative(self):
        """Preset que nao muda nada e botao morto na interface."""
        for name, values in GRADE_PRESETS.items():
            if name == "neutro":
                continue
            with self.subTest(preset=name):
                self.assertFalse(grade_is_neutral({"enabled": True, **values}), name)


class GradeUiScaleTest(unittest.TestCase):
    def test_neutral_ui_is_zero(self):
        for key in GRADE_FIELD_KEYS:
            with self.subTest(key=key):
                self.assertEqual(grade_to_ui(key, GRADE_DEFAULTS[key]), 0.0)
                self.assertEqual(ui_to_grade(key, 0.0), GRADE_DEFAULTS[key])

    def test_ui_max_is_strong_and_never_out_of_range(self):
        """O topo do slider tem de ser visivel e aceito pelo FFmpeg.

        Saturacao e a excecao de proposito: a interface para em 2.0 (acima
        disso a imagem vira desenho) embora o `eq` aceite ate 3.0.
        """
        for key in GRADE_FIELD_KEYS:
            with self.subTest(key=key):
                value = ui_to_grade(key, 100.0)
                low, high = GRADE_RANGES[key]
                self.assertGreaterEqual(value, low)
                self.assertLessEqual(value, high)
                self.assertNotEqual(value, GRADE_DEFAULTS[key])

    def test_round_trip(self):
        # Cada controle tem faixa propria: desfoque/nitidez/vinheta comecam
        # em 0, brilho/temperatura vao de -100 a 100.
        for key in GRADE_FIELD_KEYS:
            _, ui_min, ui_max = GRADE_UI[key]
            for percent in (ui_min, ui_min / 2, 0.0, ui_max / 2, ui_max):
                with self.subTest(key=key, percent=percent):
                    self.assertAlmostEqual(
                        grade_to_ui(key, ui_to_grade(key, percent)), percent, places=2
                    )

    def test_fields_cover_every_control(self):
        fields = grade_fields()
        self.assertEqual([item["key"] for item in fields], list(GRADE_FIELD_KEYS))
        for item in fields:
            self.assertLess(item["min"], item["max"])
            self.assertGreaterEqual(item["default"], item["min"])
            self.assertLessEqual(item["default"], item["max"])


class GradePayloadTest(unittest.TestCase):
    def test_payload_carries_both_scales(self):
        payload = grade_payload({"enabled": True, "vignette": 0.5})
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload["vignette"], 0.5)
        self.assertEqual(payload["ui"]["vignette"], 50.0)

    def test_payload_survives_missing_grade(self):
        self.assertEqual(grade_payload(None)["enabled"], False)


if __name__ == "__main__":
    unittest.main()
