"""Item 32: graficos responsivos (16:9 / 9:16 / 1:1 / 4:5).

Dois niveis:

1. `test_*` puros -- a matematica do reenquadramento (preservar o tamanho
   relativo ao lado MENOR, nao a fracao da largura);
2. `test_*_no_projeto` -- a troca REAL via controlador: a proporcao muda, a
   marca d'agua acompanha, e um so CTRL+Z devolve os dois.

Sem FFmpeg: a prova e no modelo e no grafo, nao no pixel.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_core.overlay_graph import overlay_scale_width  # noqa: E402
from editor_core.responsive import (  # noqa: E402
    ASPECT_PRESETS,
    aspect_of,
    normalize_aspect,
    preset_dimensions,
    reframe_overlays,
    responsive_scale,
)
from editor_suite import ProjectCreate  # noqa: E402

# Todos os presets tem o lado menor em 1080: e o que faz a conta fechar.
LADO_MENOR = 1080


@pytest.fixture()
def ctl(tmp_path):
    _app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    project = suite.create_project(ProjectCreate(name="RG"))
    pid = project["projectId"]
    caminho = suite.projects_root / pid / "project.json"
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    dados.setdefault("assets", []).append(
        {"assetId": "fakelinha000", "kind": "video", "duration": 10.0, "name": "linha"}
    )
    caminho.write_text(json.dumps(dados), encoding="utf-8")
    controller = TimelineController(suite)
    controller.setProjectId(pid)
    yield suite, controller, pid
    shutdown_suite(suite)


def _overlay(controller, start=0.0):
    assert controller.addClipFromAsset("overlay", "fakelinha000", start) is True
    return next(
        t["clips"][-1]["clipId"]
        for t in controller.property("tracks")
        if t["trackId"] == "overlay"
    )


def _clip(controller, cid):
    for faixa in controller.property("tracks"):
        for c in faixa["clips"]:
            if c["clipId"] == cid:
                return c
    raise AssertionError(f"clipe {cid} sumiu")


# ----------------------------------------------------------------------
# puro
# ----------------------------------------------------------------------
def test_quatro_presets_com_o_lado_menor_em_1080():
    for chave in ("16:9", "9:16", "1:1", "4:5"):
        largura, altura = preset_dimensions(chave)
        assert min(largura, altura) == LADO_MENOR, chave


def test_normalize_aspect_aceita_apelidos_e_recusa_o_resto():
    assert normalize_aspect("16:9") == "16:9"
    assert normalize_aspect(" 9:16 ") == "9:16"
    assert normalize_aspect("vertical") == "9:16"
    assert normalize_aspect("square") == "1:1"
    assert normalize_aspect("3:1") == ""
    assert normalize_aspect(None) == ""
    assert preset_dimensions("nao-existe") is None


def test_aspect_of_reconhece_resolucao_e_respeita_a_propria():
    assert aspect_of(1920, 1080) == "16:9"
    assert aspect_of(1080, 1920) == "9:16"
    assert aspect_of(1080, 1080) == "1:1"
    assert aspect_of(1080, 1350) == "4:5"
    # 2560x1440 e 16:9 mas nao e o preset (outra resolucao): a casa.
    assert aspect_of(2560, 1440) == "16:9"
    # Proporcao propria: nao e nenhum dos quatro.
    assert aspect_of(2000, 1000) == ""


def test_reenquadrar_preserva_o_tamanho_em_pixels():
    """16:9 -> 9:16: a fracao muda, a largura EM PIXELS fica."""
    original = 0.18
    novo = responsive_scale(original, (1920, 1080), (1080, 1920))
    assert novo != pytest.approx(original), "a fracao tem de mudar"
    px_antes = overlay_scale_width(1920, original)
    px_depois = overlay_scale_width(1080, novo)
    assert abs(px_depois - px_antes) <= 2, (px_antes, px_depois)


@pytest.mark.parametrize("destino", ["9:16", "1:1", "4:5"])
def test_reenquadrar_vale_para_todos_os_presets(destino):
    original = 0.18
    largura, altura = preset_dimensions(destino)
    novo = responsive_scale(original, (1920, 1080), (largura, altura))
    assert abs(overlay_scale_width(largura, novo)
               - overlay_scale_width(1920, original)) <= 2


def test_a_fracao_da_largura_faria_o_logo_encolher():
    """A regra ingenua (manter a fracao) e o bug que este item evita."""
    original = 0.18
    px_certo = overlay_scale_width(1080, responsive_scale(original, (1920, 1080), (1080, 1920)))
    px_ingenuo = overlay_scale_width(1080, original)
    assert px_ingenuo < px_certo * 0.7, "a fracao fixa encolhe demais"


def test_reenquadrar_fica_dentro_da_faixa_do_ffmpeg():
    # Um grafico ja no teto nao pode virar 3x e quebrar o filtro.
    assert responsive_scale(2.0, (1080, 1920), (1920, 1080)) <= 2.0
    assert responsive_scale(0.02, (1920, 1080), (1080, 1920)) >= 0.02


def test_reframe_overlays_ignora_quem_nao_e_sobreposicao():
    clips = [
        {"clipId": "a", "track": "overlay", "overlayScale": 0.2},
        {"clipId": "b", "track": "video", "overlayScale": 0.2},
        {"clipId": "c", "track": "overlay"},
        "lixo",
    ]
    saida = reframe_overlays(clips, (1920, 1080), (1080, 1920))
    assert [item["clipId"] for item in saida] == ["a", "c"]


def test_reframe_overlays_devolve_vazio_sem_clipes():
    assert reframe_overlays(None, (1920, 1080), (1080, 1920)) == []


# ----------------------------------------------------------------------
# controlador
# ----------------------------------------------------------------------
def test_projeto_nasce_em_16_9(ctl):
    suite, controller, pid = ctl
    assert controller.property("aspectRatio") == "16:9"


def test_presets_existem_para_a_ui(ctl):
    suite, controller, pid = ctl
    presets = controller.property("aspectPresets")
    assert [p["id"] for p in presets] == list(ASPECT_PRESETS)
    assert all(p["width"] > 0 and p["height"] > 0 for p in presets)


def test_trocar_proporcao_muda_o_projeto_e_a_marca_dagua(ctl):
    suite, controller, pid = ctl
    cid = _overlay(controller)
    antes = _clip(controller, cid)["overlayScale"]
    assert controller.setAspectRatio("9:16") is True
    projeto = suite.get_project(pid)
    assert (projeto["settings"]["width"], projeto["settings"]["height"]) == (1080, 1920)
    assert controller.property("aspectRatio") == "9:16"
    depois = _clip(controller, cid)["overlayScale"]
    assert depois != pytest.approx(antes), "a marca d'agua nao acompanhou"
    assert abs(overlay_scale_width(1080, depois)
               - overlay_scale_width(1920, antes)) <= 2


def test_trocar_proporcao_e_um_so_passo_no_desfazer(ctl):
    suite, controller, pid = ctl
    cid = _overlay(controller)
    antes = _clip(controller, cid)["overlayScale"]
    assert controller.setAspectRatio("9:16") is True
    erros = []
    controller.errorOccurred.connect(erros.append)
    assert controller.undoLast().get("ok") is True, erros
    projeto = suite.get_project(pid)
    assert (projeto["settings"]["width"], projeto["settings"]["height"]) == (1920, 1080)
    assert _clip(controller, cid)["overlayScale"] == pytest.approx(antes)


def test_proporcao_invalida_e_recusada(ctl):
    suite, controller, pid = ctl
    erros = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setAspectRatio("3:1") is False
    assert erros and "Proporcao invalida" in erros[0]


def test_repetir_a_mesma_proporcao_nao_suja_o_historico(ctl):
    suite, controller, pid = ctl
    pilha_antes = len(controller.historyStack())
    assert controller.setAspectRatio("16:9") is True
    assert len(controller.historyStack()) == pilha_antes


def test_volta_para_16_9_devolve_o_tamanho_original(ctl):
    """Ida e volta: o grafico termina do tamanho que comecou."""
    suite, controller, pid = ctl
    cid = _overlay(controller)
    original = _clip(controller, cid)["overlayScale"]
    assert controller.setAspectRatio("4:5") is True
    assert controller.setAspectRatio("16:9") is True
    assert _clip(controller, cid)["overlayScale"] == pytest.approx(original, abs=2e-4)
