"""Testes do grafo de sobreposicao (onda 6).

Comparacao de string: provam que a composicao de logo/marca d'agua/sticker
esta certa sem chamar o FFmpeg. O teste ponta a ponta com video real vive em
`.workbuddy-ai/verify_overlay.py` (le pixels do arquivo exportado).
"""

from __future__ import annotations

import math
import unittest

from editor_core.overlay_graph import (
    MIN_OVERLAY_SECONDS,
    OVERLAY_ANIMATION_SECONDS,
    OVERLAY_DEFAULTS,
    OVERLAY_FIELD_KEYS,
    build_overlay_graph,
    normalize_overlay_fields,
    overlay_fade_filters,
    overlay_scale_width,
    overlay_spec_params,
)


def spec(start: float = 1.0, end: float = 5.0, **extra):
    base = {"input": 1, "start": start, "end": end}
    base.update(extra)
    return base


class NormalizeOverlayTest(unittest.TestCase):
    def test_defaults_when_empty(self):
        result = normalize_overlay_fields({})
        self.assertEqual(result, OVERLAY_DEFAULTS)

    def test_non_dict_returns_defaults(self):
        self.assertEqual(normalize_overlay_fields(None), OVERLAY_DEFAULTS)
        self.assertEqual(normalize_overlay_fields("nada"), OVERLAY_DEFAULTS)

    def test_clamps_out_of_range(self):
        result = normalize_overlay_fields(
            {"overlayX": 9.0, "overlayY": -9.0, "overlayScale": 0.0, "overlayOpacity": 4.0}
        )
        self.assertEqual(result["overlayX"], 2.0)
        self.assertEqual(result["overlayY"], -1.0)
        self.assertEqual(result["overlayScale"], 0.02)
        self.assertEqual(result["overlayOpacity"], 1.0)

    def test_unknown_animation_falls_back_to_none(self):
        self.assertEqual(
            normalize_overlay_fields({"overlayAnimation": "explosao"})["overlayAnimation"],
            "none",
        )

    def test_known_animation_is_kept(self):
        self.assertEqual(
            normalize_overlay_fields({"overlayAnimation": "SLIDE"})["overlayAnimation"],
            "slide",
        )

    def test_garbage_numbers_use_default(self):
        result = normalize_overlay_fields({"overlayScale": "muito grande"})
        self.assertEqual(result["overlayScale"], OVERLAY_DEFAULTS["overlayScale"])

    def test_field_keys_cover_every_default(self):
        self.assertEqual(set(OVERLAY_FIELD_KEYS), set(OVERLAY_DEFAULTS))


class OverlaySpecParamsTest(unittest.TestCase):
    def test_maps_clip_keys_to_short_keys(self):
        params = overlay_spec_params(
            {
                "overlayX": 0.5,
                "overlayY": 0.25,
                "overlayScale": 0.3,
                "overlayOpacity": 0.4,
                "overlayRotation": 15,
                "overlayAnimation": "fade",
            }
        )
        self.assertEqual(
            params,
            {"x": 0.5, "y": 0.25, "scale": 0.3, "opacity": 0.4, "rotation": 15, "animation": "fade", "keyframes": {}},
        )


class OverlayScaleWidthTest(unittest.TestCase):
    def test_scales_with_frame_width(self):
        self.assertEqual(overlay_scale_width(1920, 0.25), 480)
        self.assertEqual(overlay_scale_width(640, 0.25), 160)

    def test_result_is_always_even(self):
        for width in (641, 853, 1920, 2560, 3840):
            for scale in (0.02, 0.07, 0.18, 0.333, 1.0):
                self.assertEqual(overlay_scale_width(width, scale) % 2, 0)

    def test_never_returns_zero(self):
        self.assertGreaterEqual(overlay_scale_width(320, 0.02), 2)


class OverlayFadeFiltersTest(unittest.TestCase):
    def test_none_and_unknown_produce_nothing(self):
        self.assertEqual(overlay_fade_filters("none", 0.0, 5.0), [])
        self.assertEqual(overlay_fade_filters("qualquer", 0.0, 5.0), [])

    def test_fade_has_in_and_out_with_alpha(self):
        filters = overlay_fade_filters("fade", 0.0, 5.0)
        self.assertEqual(len(filters), 2)
        self.assertIn("t=in:st=0", filters[0])
        self.assertIn("alpha=1", filters[0])
        self.assertIn(f"t=out:st={5.0 - OVERLAY_ANIMATION_SECONDS:.6f}", filters[1])

    def test_short_clip_shortens_the_animation(self):
        filters = overlay_fade_filters("slide", 0.0, 0.6)
        self.assertEqual(len(filters), 2)
        # span/3 = 0.2, bem menos que os 0.45 padrao.
        self.assertIn("d=0.200000", filters[0])

    def test_window_too_short_is_ignored(self):
        self.assertEqual(overlay_fade_filters("fade", 0.0, MIN_OVERLAY_SECONDS / 2), [])


class BuildOverlayGraphTest(unittest.TestCase):
    def test_no_specs_returns_base_untouched(self):
        filters, label = build_overlay_graph([], "vbase", 1920)
        self.assertEqual(filters, [])
        self.assertEqual(label, "vbase")

    def test_single_overlay_chain(self):
        filters, label = build_overlay_graph([spec()], "vbase", 1920)
        self.assertEqual(label, "vovl0")
        self.assertEqual(len(filters), 2)
        self.assertTrue(filters[0].startswith("[1:v]format=rgba,scale=346:-2,setsar=1"))
        self.assertIn("[vbase][ovl0]overlay=", filters[1])
        self.assertIn("enable='between(t,1.000000,5.000000)'", filters[1])
        self.assertTrue(filters[1].endswith("[vovl0]"))

    def test_position_is_fraction_of_free_space(self):
        filters, _label = build_overlay_graph(
            [spec(x=0.97, y=0.03)], "vbase", 1920
        )
        self.assertIn("x='(W-w)*0.970000'", filters[1])
        self.assertIn("y='(H-h)*0.030000'", filters[1])

    def test_default_position_when_missing(self):
        filters, _label = build_overlay_graph([spec()], "vbase", 1920)
        self.assertIn("x='(W-w)*0.030000'", filters[1])

    def test_opacity_below_one_adds_alpha_multiplier(self):
        filters, _label = build_overlay_graph([spec(opacity=0.5)], "vbase", 1920)
        self.assertIn("colorchannelmixer=aa=0.500000", filters[0])

    def test_full_opacity_skips_alpha_multiplier(self):
        filters, _label = build_overlay_graph([spec(opacity=1.0)], "vbase", 1920)
        self.assertNotIn("colorchannelmixer", filters[0])

    def test_fade_animation_is_applied_to_the_overlay_stream(self):
        filters, _label = build_overlay_graph([spec(animation="fade")], "vbase", 1920)
        self.assertIn("fade=t=in:st=0:d=0.450000:alpha=1", filters[0])
        self.assertIn("fade=t=out:st=3.550000:d=0.450000:alpha=1", filters[0])

    def test_slide_animation_moves_y_and_fades(self):
        filters, _label = build_overlay_graph([spec(animation="slide")], "vbase", 1920)
        self.assertIn("fade=t=in", filters[0])
        self.assertIn("(t-1.000000)/0.450000", filters[1])

    def test_no_animation_has_no_fade(self):
        filters, _label = build_overlay_graph([spec(animation="none")], "vbase", 1920)
        self.assertNotIn("fade", filters[0])

    def test_rotation_zero_skips_rotate_filter(self):
        filters, _label = build_overlay_graph([spec(rotation=0.0)], "vbase", 1920)
        self.assertNotIn("rotate=", filters[0])

    def test_rotation_adds_rotate_in_radians(self):
        filters, _label = build_overlay_graph([spec(rotation=90.0)], "vbase", 1920)
        self.assertIn(f"rotate={math.pi / 2:.6f}", filters[0])
        self.assertIn("c=none", filters[0])

    def test_window_shorter_than_minimum_is_dropped(self):
        filters, label = build_overlay_graph(
            [spec(start=0.0, end=MIN_OVERLAY_SECONDS / 2)], "vbase", 1920
        )
        self.assertEqual(filters, [])
        self.assertEqual(label, "vbase")

    def test_overlays_stack_in_order(self):
        filters, label = build_overlay_graph(
            [spec(input=1), spec(input=2)], "vbase", 1920
        )
        self.assertEqual(label, "vovl1")
        self.assertEqual(len(filters), 4)
        self.assertIn("[vbase][ovl0]overlay=", filters[1])
        self.assertIn("[vovl0][ovl1]overlay=", filters[3])

    def test_out_of_range_values_are_clamped_not_rejected(self):
        filters, _label = build_overlay_graph(
            [spec(x=5.0, y=-3.0, opacity=9.0, rotation=999.0, animation="xxx")],
            "vbase",
            1920,
        )
        self.assertIn("x='(W-w)*2.000000'", filters[1])
        self.assertIn("y='(H-h)*-1.000000'", filters[1])
        self.assertNotIn("colorchannelmixer", filters[0])
        self.assertIn("rotate=", filters[0])

    def test_input_index_defaults_to_position(self):
        filters, _label = build_overlay_graph(
            [{"start": 0.0, "end": 2.0}], "vbase", 1920
        )
        self.assertTrue(filters[0].startswith("[0:v]"))


if __name__ == "__main__":
    unittest.main()
