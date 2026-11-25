"""Nucleo da timeline: modelo temporal, selecao, playhead e ima (secoes 2-13).

Testes PUROS: sem Qt, sem disco, sem FFmpeg. Cada modulo desta correcao tem
o seu aqui, porque a regra da secao 3 -- "o ima nao e o motor" -- so se
sustenta se der para provar que a resolucao de encaixe e uma funcao pura do
estado, e nao um efeito colateral de mover clipe.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.playhead import Playhead  # noqa: E402
from editor_core.selection import SelectionModel  # noqa: E402
from editor_core.snap_engine import (  # noqa: E402
    KIND_CLIP_END,
    KIND_CLIP_START,
    KIND_MARKER,
    KIND_PLAYHEAD,
    KIND_REGION_IN,
    SnapEngine,
    SnapTarget,
    collect_targets,
)
from editor_core.time_model import (  # noqa: E402
    MIN_PX_PER_SECOND,
    TimeMapper,
    frame_to_time,
    is_frame_aligned,
    normalize_fps,
    quantize_time,
    same_time,
    time_to_frame,
    time_to_ticks,
)

FPS60 = 60.0
# O video de regressao do usuario: 2560x1440, 60 fps, ~8,1667 s, 490 frames.
DURACAO_490 = 490 / FPS60


# ======================================================================
# Secao 2 e 12 — modelo temporal e frame accuracy
# ======================================================================


class TestModeloTemporal:
    def test_frame_to_time_60fps(self):
        assert frame_to_time(0, FPS60) == 0.0
        assert frame_to_time(1, FPS60) == pytest.approx(1 / 60)
        assert frame_to_time(2, FPS60) == pytest.approx(2 / 60)
        assert frame_to_time(120, FPS60) == pytest.approx(2.0)
        assert frame_to_time(490, FPS60) == pytest.approx(DURACAO_490)

    def test_time_to_frame_e_volta(self):
        for frame in (0, 1, 59, 120, 489, 490):
            assert time_to_frame(frame_to_time(frame, FPS60), FPS60) == frame

    def test_frame_dentro_do_frame_conta_para_baixo(self):
        """2,004 s ainda e o frame 120: a fronteira manda."""
        assert time_to_frame(2.004, FPS60) == 120
        assert time_to_frame(2.016, FPS60) == 120
        assert time_to_frame(2.017, FPS60) == 121

    def test_quantize_alinha_a_fronteira(self):
        assert quantize_time(2.004, FPS60) == pytest.approx(2.0)
        assert quantize_time(2.030, FPS60, mode="round") == pytest.approx(2.0333333, abs=1e-6)

    def test_is_frame_aligned(self):
        assert is_frame_aligned(2.0, FPS60) is True
        assert is_frame_aligned(2.001, FPS60) is False

    def test_ticks_sao_a_comparacao_exata(self):
        assert time_to_ticks(2.0) == 2_000_000
        assert same_time(2.0, 2.0 + 1e-12) is True
        assert same_time(2.0, 2.01) is False

    def test_fps_invalido_cai_no_padrao(self):
        assert normalize_fps(0) == 30.0
        assert normalize_fps(-1) == 30.0
        assert normalize_fps("lixo") == 30.0
        assert normalize_fps(1000) == 120.0


class TestTimeMapper:
    def test_tempo_para_pixel_e_volta(self):
        mapper = TimeMapper(60.0)
        assert mapper.time_to_pixel(2.0) == pytest.approx(120.0)
        assert mapper.pixel_to_time(120.0) == pytest.approx(2.0)

    def test_tolerancia_do_ima_muda_com_o_zoom(self):
        """8 px sao 8 px em qualquer zoom (secao 5)."""
        longe = TimeMapper(MIN_PX_PER_SECOND)
        perto = TimeMapper(240.0)
        assert longe.pixels_to_seconds(8.0) == pytest.approx(8 / 15)
        assert perto.pixels_to_seconds(8.0) == pytest.approx(8 / 240)

    def test_zoom_ancorado_nao_move_o_ponto_sob_o_mouse(self):
        mapper = TimeMapper(60.0)
        # O tempo 3 s esta em 180 px; ampliando 4x, ele tem de continuar ali.
        mapper.set_zoom(240.0, anchor_time=3.0, anchor_px=180.0)
        assert mapper.time_to_pixel(3.0) == pytest.approx(180.0)

    def test_zoom_zero_nao_gera_tolerancia_infinita(self):
        mapper = TimeMapper(0.0)
        assert mapper.px_per_second == pytest.approx(MIN_PX_PER_SECOND)


# ======================================================================
# Secao 13 — selecao como estado do editor
# ======================================================================


class TestSelecao:
    def test_clique_simples_substitui(self):
        sel = SelectionModel()
        assert sel.select_only("A") is True
        assert sel.ids == ("A",)
        assert sel.select_only("B") is True
        assert sel.ids == ("B",)
        assert sel.primary == "B"

    def test_ctrl_clique_adiciona_e_tira(self):
        sel = SelectionModel(["A"])
        assert sel.toggle("B") is True
        assert sel.ids == ("A", "B")
        assert sel.toggle("A") is True
        assert sel.ids == ("B",)

    def test_clique_no_vazio_limpa(self):
        sel = SelectionModel(["A", "B"])
        assert sel.clear() is True
        assert sel.ids == ()
        assert sel.clear() is False  # ja estava vazia: sem mudanca

    def test_primario_e_o_ultimo_entrado(self):
        sel = SelectionModel(["A", "B", "C"])
        assert sel.primary == "C"
        sel.toggle("C")
        assert sel.primary == "B"

    def test_prune_descarta_id_morto(self):
        sel = SelectionModel(["A", "B", "C"])
        assert sel.prune(["A", "C"]) is True
        assert sel.ids == ("A", "C")
        assert sel.prune(["A", "C"]) is False

    def test_retangulo_pega_quem_ele_toca(self):
        sel = SelectionModel()
        caixas = [
            {"clipId": "A", "x": 0, "y": 0, "w": 100, "h": 50},
            {"clipId": "B", "x": 200, "y": 0, "w": 100, "h": 50},
            {"clipId": "C", "x": 50, "y": 60, "w": 100, "h": 50},
        ]
        assert sel.select_in_rect(caixas, (40, -10, 60, 20)) is True
        assert sel.ids == ("A",)

    def test_retangulo_cobre_duas_pistas(self):
        sel = SelectionModel()
        caixas = [
            {"clipId": "A", "x": 0, "y": 0, "w": 100, "h": 50},
            {"clipId": "C", "x": 50, "y": 60, "w": 100, "h": 50},
            {"clipId": "B", "x": 900, "y": 0, "w": 100, "h": 50},
        ]
        assert sel.select_in_rect(caixas, (0, 0, 200, 120)) is True
        assert set(sel.ids) == {"A", "C"}

    def test_retangulo_aditivo_soma(self):
        sel = SelectionModel(["B"])
        caixas = [{"clipId": "A", "x": 0, "y": 0, "w": 100, "h": 50}]
        assert sel.select_in_rect(caixas, (0, 0, 10, 10), additive=True) is True
        assert set(sel.ids) == {"A", "B"}


# ======================================================================
# Secao 11 — playhead
# ======================================================================


class TestPlayhead:
    def test_move_livre_e_nao_passa_dos_limites(self):
        ph = Playhead(0.0, fps=FPS60, duration=10.0)
        assert ph.set(3.3) is True
        assert ph.time == pytest.approx(3.3)
        assert ph.set(-5.0) is True
        assert ph.time == 0.0
        assert ph.set(999.0) is True
        assert ph.time == pytest.approx(10.0)

    def test_set_para_o_mesmo_tempo_nao_muda(self):
        ph = Playhead(3.0, fps=FPS60)
        assert ph.set(3.0) is False

    def test_modo_preso_a_frame(self):
        ph = Playhead(0.0, fps=FPS60, quantized=True)
        ph.set(2.004)
        assert ph.time == pytest.approx(2.0)
        assert ph.frame == 120

    def test_passo_frame_a_frame(self):
        ph = Playhead(0.0, fps=FPS60, duration=10.0)
        ph.step(1)
        assert ph.frame == 1
        ph.step(-1)
        assert ph.frame == 0
        ph.step(120)
        assert ph.time == pytest.approx(2.0)

    def test_duracao_menor_reencaixa(self):
        ph = Playhead(8.0, fps=FPS60, duration=10.0)
        assert ph.set_duration(4.0) is True
        assert ph.time == pytest.approx(4.0)

    def test_ima_nao_impede_o_playhead(self):
        """O motor de encaixe devolve um tempo; quem decide e quem chama."""
        engine = SnapEngine(8.0)
        alvos = collect_targets([("A", "video", 0.0, 5.0)], playhead=0.0)
        ph = Playhead(0.0, fps=FPS60, duration=20.0)
        resolvido = engine.resolve(5.03, alvos, px_per_second=100.0)
        assert ph.set(resolvido.time) is True
        assert ph.time == pytest.approx(5.0)
        # Sem ima, o mesmo movimento acontece -- so que no tempo cru.
        ph.set(5.03)
        assert ph.time == pytest.approx(5.03)


# ======================================================================
# Secoes 3 a 5 — SnapEngine (SNAP-001 a SNAP-012)
# ======================================================================


def _alvos(spans, **kw):
    return collect_targets(spans, **kw)


class TestSnapEngine:
    """Os casos SNAP-001 a SNAP-012 do plano de correcao."""

    def test_snap_001_inicio_de_clipe_encaixa_no_fim_de_outro(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0)])
        r = engine.resolve(5.05, alvos, px_per_second=100.0)
        assert r.snapped is True
        assert r.time == pytest.approx(5.0)
        assert r.target.kind == KIND_CLIP_END
        assert r.target.ref == "A"

    def test_snap_002_fim_de_clipe_encaixa_no_inicio_de_outro(self):
        """B arrastado de 12 s para tras: o FIM de B encaixa no inicio de A."""
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 5.0, 9.0)])
        # B tem 4 s e seu fim esta em 5,05 -> o inicio dele fica em 1,05.
        r = engine.resolve(1.05, alvos, px_per_second=100.0, offset=4.0)
        assert r.snapped is True
        assert r.time == pytest.approx(1.0)  # 5.0 - 4.0
        assert r.target.kind == KIND_CLIP_START

    def test_snap_003_clipe_encaixa_no_playhead(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([], playhead=9.0)
        r = engine.resolve(8.96, alvos, px_per_second=100.0)
        assert r.snapped is True
        assert r.time == pytest.approx(9.0)
        assert r.target.kind == KIND_PLAYHEAD

    def test_snap_004_clipe_encaixa_em_marcador(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([], markers=[("m1", 6.5)])
        r = engine.resolve(6.53, alvos, px_per_second=100.0)
        assert r.snapped is True
        assert r.time == pytest.approx(6.5)
        assert r.target.kind == KIND_MARKER

    def test_snap_004b_clipe_encaixa_na_regiao_in_out(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([], region=(2.0, 7.0))
        assert engine.resolve(2.04, alvos, px_per_second=100.0).time == pytest.approx(2.0)
        r = engine.resolve(7.03, alvos, px_per_second=100.0)
        assert r.time == pytest.approx(7.0)

    def test_snap_005_aparar_o_inicio_encaixa_no_vizinho(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0), ("B", "video", 8.0, 12.0)], skip=("B",))
        r = engine.resolve(5.02, alvos, px_per_second=100.0)
        assert r.time == pytest.approx(5.0)

    def test_snap_006_aparar_o_fim_encaixa_no_vizinho(self):
        """Aparar o FIM de A ate o INICIO de B: e o caso do `ripple` manual."""
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0), ("B", "video", 8.0, 12.0)], skip=("A",))
        r = engine.resolve(7.97, alvos, px_per_second=100.0)
        assert r.snapped is True
        assert r.time == pytest.approx(8.0)
        assert r.target.ref == "B"

    def test_snap_007_desligado_devolve_o_tempo_cru(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0)])
        r = engine.resolve(5.05, alvos, px_per_second=100.0, enabled=False)
        assert r.snapped is False
        assert r.time == pytest.approx(5.05)
        assert r.target is None

    def test_snap_008_zoom_minimo_tolerancia_maior(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0)])
        # A 15 px/s, 8 px = 0,533 s: 5,4 ainda encaixa.
        assert engine.resolve(5.4, alvos, px_per_second=MIN_PX_PER_SECOND).time == pytest.approx(5.0)
        # A 240 px/s, 8 px = 0,033 s: 5,4 nao encaixa.
        assert engine.resolve(5.4, alvos, px_per_second=240.0).snapped is False

    def test_snap_009_zoom_maximo_tolerancia_menor(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0)])
        assert engine.resolve(5.02, alvos, px_per_second=240.0).snapped is True
        assert engine.resolve(5.05, alvos, px_per_second=240.0).snapped is False

    def test_snap_010_multi_track_qualquer_borda_e_alvo(self):
        engine = SnapEngine(8.0)
        alvos = _alvos(
            [
                ("A", "video", 0.0, 5.0),
                ("V", "voice", 2.0, 4.0),
                ("M", "music", 7.0, 9.0),
            ]
        )
        assert engine.resolve(4.03, alvos, px_per_second=100.0).time == pytest.approx(4.0)
        assert engine.resolve(7.02, alvos, px_per_second=100.0).time == pytest.approx(7.0)

    def test_snap_011_clipe_de_audio(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A1", "voice", 0.0, 5.0), ("A2", "music", 5.0, 9.0)])
        r = engine.resolve(4.97, alvos, px_per_second=100.0)
        assert r.snapped is True
        assert r.time == pytest.approx(5.0)

    def test_snap_012_video_e_audio_vinculados_no_mesmo_alvo(self):
        """O par A/V encaixa no MESMO ponto: nao pode haver deriva (secao 22)."""
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0)])
        video = engine.resolve(5.04, alvos, px_per_second=100.0)
        audio = engine.resolve(5.03, alvos, px_per_second=100.0)
        assert video.time == pytest.approx(5.0)
        assert audio.time == pytest.approx(5.0)
        assert video.time == audio.time  # zero deriva

    def test_clipe_nao_gruda_em_si_mesmo(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0), ("B", "video", 5.0, 9.0)], skip=("B",))
        assert engine.resolve(5.02, alvos, px_per_second=100.0).time == pytest.approx(5.0)
        # Sem o skip, B encaixaria no proprio inicio e nunca sairia do lugar.
        sem_skip = _alvos([("A", "video", 0.0, 5.0), ("B", "video", 5.0, 9.0)])
        assert engine.resolve(5.02, sem_skip, px_per_second=100.0).target.ref in {"A", "B"}

    def test_empate_desempata_por_prioridade(self):
        engine = SnapEngine(8.0)
        alvos = [
            SnapTarget(5.0, KIND_MARKER, "m1"),
            SnapTarget(5.0, KIND_CLIP_START, "A"),
        ]
        r = engine.resolve(5.02, alvos, px_per_second=100.0)
        assert r.target.kind == KIND_CLIP_START

    def test_alvo_negativo_e_ignorado(self):
        engine = SnapEngine(8.0)
        assert engine.resolve(0.02, [SnapTarget(-1.0, KIND_CLIP_START)], px_per_second=100.0).snapped is False

    def test_tolerancia_zero_nao_encaixa(self):
        engine = SnapEngine(0.0)
        alvos = _alvos([("A", "video", 0.0, 5.0)])
        assert engine.resolve(5.0, alvos, px_per_second=100.0).snapped is False

    def test_zoom_invalido_nao_gera_tolerancia_infinita(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([("A", "video", 0.0, 5.0)])
        assert engine.threshold_seconds(0.0) == 0.0
        assert engine.resolve(5.0, alvos, px_per_second=0.0).snapped is False

    def test_alvos_incluem_inicio_da_sequencia(self):
        alvos = _alvos([])
        assert any(alvo.time == 0.0 for alvo in alvos)

    def test_alvos_incluem_fim_da_sequencia(self):
        alvos = _alvos([], sequence_end=12.0)
        assert any(alvo.time == pytest.approx(12.0) for alvo in alvos)

    def test_grade_opcional(self):
        engine = SnapEngine(8.0)
        alvos = _alvos([], grid_step=1.0, grid_end=10.0)
        r = engine.resolve(3.04, alvos, px_per_second=100.0)
        assert r.time == pytest.approx(3.0)
