"""Item 17 na PONTE: o Editor de Curvas pelo caminho que a UI usa.

O nucleo puro esta em `test_keyframe_editor.py`. Aqui se prova o que so a
ponte pode provar:

1. **A projecao do clipe traz os keyframes.** Sem a linha nova no `_snapshot`,
   o painel abriria VAZIO com o dado gravado no projeto e o render animando --
   a mesma familia de defeito do `effects`/`tracks` que a memoria registra.
2. **O losango nao inventa valor**: cria no valor que a tela mostra.
3. **Guards**: so a V2 anima, acao morta nao entra no historico.
4. **Arrastar o ponto e UM passo de desfazer** (coalescencia), com a suite de
   verdade -- e um teste que desfaz de fato.

Sem FFmpeg: o asset e injetado no JSON do projeto.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from threading import RLock

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from copilot.task_groups import TaskHistory  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_core.keyframes import EDITOR_TYPES  # noqa: E402
from editor_core.storage import StorageMixin  # noqa: E402
from editor_suite import ClipCreate, ProjectCreate  # noqa: E402


class FakeSuite:
    """Suite minima: um clipe de video e um de sobreposicao."""

    def __init__(self):
        self.lock = RLock()
        self.project = {
            "projectId": "p1",
            "revision": 1,
            "duration": 6.0,
            "clips": [
                {
                    "clipId": "c-video",
                    "track": "video",
                    "assetId": "a1",
                    "order": 0,
                    "timelineStart": 0.0,
                    "duration": 2.0,
                    "sourceStart": 0.0,
                    "volume": 1.0,
                    "muted": False,
                    "speed": 1.0,
                    "label": "",
                },
                {
                    "clipId": "c-ov",
                    "track": "overlay",
                    "assetId": "a2",
                    "order": 0,
                    "timelineStart": 0.5,
                    "duration": 1.5,
                    "sourceStart": 0.0,
                    "volume": 1.0,
                    "muted": False,
                    "speed": 1.0,
                    "label": "",
                    "overlayX": 0.03,
                    "overlayY": 0.03,
                    "overlayScale": 0.5,
                    "overlayOpacity": 0.8,
                    "overlayRotation": 0.0,
                    "overlayAnimation": "none",
                },
            ],
        }
        self.patched: list = []

    def get_project(self, _pid):
        return self.project

    _load_project = get_project
    _check_revision = StorageMixin._check_revision

    def patch_clip(self, _pid, clip_id, patch):
        self.patched.append(patch)
        data = patch.model_dump(exclude_none=True)
        data.pop("expectedRevision", None)
        for clip in self.project["clips"]:
            if clip["clipId"] == clip_id:
                clip.update(data)
        self.project["revision"] += 1
        return self.project


def _app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])


def _ctl():
    _app()
    suite = FakeSuite()
    ctl = TimelineController(suite)
    avisos: list = []
    ctl.errorOccurred.connect(avisos.append)
    ctl.setProjectId("p1")
    return suite, ctl, avisos


def _clip(suite, clip_id):
    return next(c for c in suite.project["clips"] if c["clipId"] == clip_id)


def _selecionar_sobreposicao(suite, ctl):
    ctl.selectClip("c-ov")
    ctl.setProperty("keyframeProp", "opacity")
    return suite, ctl


@pytest.fixture()
def suite_real(tmp_path):
    _app()
    s = create_suite(tmp_path / "editor_suite")
    # Relogio congelado: o gesto continuo coalesce por JANELA DE TEMPO; sob
    # carga (xdist) a janela expira e o teste vira flake. A janela em si e
    # provada em test_task_groups (relogio controlado).
    s.task_history = TaskHistory(clock=lambda: 0.0)
    project = s.create_project(ProjectCreate(name="KF"))
    yield s, project["projectId"]
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _inject_asset(suite, pid, asset_id, kind, duration):
    path = suite.projects_root / pid / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": kind, "duration": duration, "name": f"{asset_id}.png"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")


def test_painel_sem_clipe_nao_mente():
    _suite, ctl, _avisos = _ctl()
    grafo = ctl.property("keyframeGraph")
    assert grafo["temClipe"] is False
    assert grafo["animavel"] is False
    assert grafo["curva"] == []
    assert grafo["tipos"] == list(EDITOR_TYPES)
    catalogo = ctl.property("keyframeProps")
    assert [i["prop"] for i in catalogo] == ["opacity", "x", "y", "scale", "rotation"]
    assert [i["rotulo"] for i in catalogo][0] == "Opacidade"
def test_automacao_off_nao_grava():
    _suite, ctl, avisos = _ctl()
    _selecionar_sobreposicao(_suite, ctl)
    ctl.setAutomationMode("off")
    assert ctl.recordAutomationAtPlayhead() is False
    assert avisos


def test_automacao_write_captura_e_grava():
    suite, ctl, _avisos = _ctl()
    _selecionar_sobreposicao(suite, ctl)
    ctl.setAutomationMode("write")
    assert ctl.startAutomation() is True
    ctl.setPlayhead(0.5)  # tempo 0.0 no clipe
    assert ctl.automationSample(0.2) is True
    ctl.setPlayhead(1.0)  # tempo 0.5 no clipe
    assert ctl.automationSample(0.9) is True
    assert ctl.stopAutomation() is True
    pontos = _clip(suite, "c-ov")["keyframes"]["opacity"]
    assert [round(p["t"], 2) for p in pontos] == [0.0, 0.5]
    assert [round(p["v"], 2) for p in pontos] == [0.2, 0.9]


def test_automacao_touch_preserva_fora_da_janela():
    suite, ctl, _avisos = _ctl()
    _selecionar_sobreposicao(suite, ctl)
    ctl.setClipKeyframes(
        "c-ov",
        {
            "opacity": [
                {"t": 0.0, "v": 0.1},
                {"t": 0.5, "v": 0.5},
                {"t": 1.0, "v": 0.9},
            ]
        },
    )
    ctl.setAutomationMode("touch")
    ctl.setPlayhead(0.9)  # tempo 0.4 no clipe
    assert ctl.startAutomation() is True
    assert ctl.automationSample(0.8) is True
    assert ctl.stopAutomation() is True
    pontos = _clip(suite, "c-ov")["keyframes"]["opacity"]
    # Fora da janela (0.4 s ± 20 ms) os pontos antigos continuam; dentro, o
    # novo valor substitui. Por isso 0.0, 0.5 e 1.0 sobrevivem.
    assert [round(p["t"], 2) for p in pontos] == [0.0, 0.4, 0.5, 1.0]
    assert pontos[1]["v"] == 0.8


def test_automacao_read_nao_grava_mas_aceita_modo():
    _suite, ctl, avisos = _ctl()
    _selecionar_sobreposicao(_suite, ctl)
    ctl.setAutomationMode("read")
    assert ctl.property("automationMode") == "read"
    assert ctl.startAutomation() is False
    assert avisos


def test_automacao_modo_invalido_vira_off():
    _suite, ctl, _avisos = _ctl()
    ctl.setAutomationMode("qualquer")
    assert ctl.property("automationMode") == "off"


def test_projecao_traz_os_keyframes_que_estao_no_projeto():
    """O defeito que este teste tranca: a projecao do clipe no `_snapshot`
    descartava `keyframes`. O painel abriria sem diamante nenhum enquanto o
    render animava o clipe -- "a tela diz que nao tem nada e o video anima"."""
    suite, ctl = _ctl()[:2]
    _clip(suite, "c-ov")["keyframes"] = {
        "opacity": [{"t": 0.0, "v": 0.0}, {"t": 1.0, "v": 1.0}]
    }
    ctl.refresh()
    ctl.selectClip("c-ov")
    grafo = ctl.property("keyframeGraph")
    assert grafo["temKeyframes"] is True
    assert [p["t"] for p in grafo["pontos"]] == [0.0, 1.0]
    assert grafo["duracao"] == pytest.approx(1.5)  # tempo de SAIDA do clipe


def test_losango_cria_com_o_valor_da_tela_e_apaga():
    suite, ctl = _ctl()[:2]
    _selecionar_sobreposicao(suite, ctl)
    # Sem keyframes, o valor da tela e o estatico do clipe (0.8).
    assert ctl.toggleKeyframe(0.7) is True
    ponto = _clip(suite, "c-ov")["keyframes"]["opacity"][0]
    assert ponto["t"] == pytest.approx(0.7)
    assert ponto["v"] == pytest.approx(0.8)
    # Segundo toque no losango do MESMO instante: apaga.
    assert ctl.toggleKeyframe(0.7) is True
    assert _clip(suite, "c-ov")["keyframes"] == {}
    assert ctl.property("keyframeGraph")["temKeyframes"] is False


def test_adicionar_pelo_grafico_grava_e_aparece_na_curva():
    suite, ctl = _ctl()[:2]
    _selecionar_sobreposicao(suite, ctl)
    assert ctl.addKeyframe(0.0, 0.0) is True
    assert ctl.addKeyframe(1.5, 1.0) is True
    grafo = ctl.property("keyframeGraph")
    assert grafo["temKeyframes"] is True
    assert len(grafo["pontos"]) == 2
    # O diamante do fim cai na borda direita (1,5 s de 1,5 s).
    assert grafo["pontos"][-1]["x"] == pytest.approx(1.0)
    assert grafo["pontos"][0]["y"] == pytest.approx(0.0)


def test_mover_apagar_e_trocar_o_tipo():
    suite, ctl = _ctl()[:2]
    _selecionar_sobreposicao(suite, ctl)
    ctl.addKeyframe(0.2, 0.2)
    ctl.addKeyframe(1.0, 0.9)
    assert ctl.moveKeyframe(0.2, 0.4, 0.35) is True
    pontos = _clip(suite, "c-ov")["keyframes"]["opacity"]
    assert [p["t"] for p in pontos] == [0.4, 1.0]
    assert pontos[0]["v"] == pytest.approx(0.35)
    assert ctl.setKeyframeType(0.4, "ease-out") is True
    # Reler: o patch SUBSTITUI a lista de keyframes, a referencia antiga fica
    # apontando para o dado de antes.
    pontos = _clip(suite, "c-ov")["keyframes"]["opacity"]
    assert pontos[0]["type"] == "ease-out"
    # Tipo fora do catalogo do item 17 e recusado com mensagem.
    assert ctl.setKeyframeType(0.4, "explosao") is False
    assert ctl.removeKeyframe(0.4) is True
    assert len(_clip(suite, "c-ov")["keyframes"]["opacity"]) == 1


def test_video_anima_mas_sem_selecao_e_trava_continuam_recusados():
    suite, ctl, avisos = _ctl()
    assert ctl.toggleKeyframe(0.5) is False
    ctl.selectClip("c-video")
    assert ctl.property("keyframeGraph")["animavel"] is True
    assert ctl.addKeyframe(0.5, 0.5) is True
    _clip(suite,"c-video")["locked"] = True
    ctl.refresh()
    assert ctl.addKeyframe(1.0,0.8) is False
    assert len(_clip(suite,"c-video")["keyframes"]["opacity"]) == 1
    assert avisos


def test_acao_morta_nao_grava_nem_entra_no_historico():
    suite, ctl, avisos = _ctl()
    _selecionar_sobreposicao(suite, ctl)
    revisao = suite.project["revision"]
    assert ctl.removeKeyframe(0.5) is False
    assert ctl.moveKeyframe(0.5, 1.0, 0.2) is False
    assert ctl.setKeyframeType(0.5, "hold") is False
    assert suite.project["revision"] == revisao
    assert _clip(suite, "c-ov").get("keyframes") in (None, {})
    assert len(avisos) == 3


def test_ponto_do_grafico_usa_a_duracao_de_saida_do_clipe():
    _suite, ctl = _ctl()[:2]
    _selecionar_sobreposicao(_suite, ctl)
    # Clique no canto superior direito: fim do clipe, valor maximo da faixa.
    canto = ctl.keyframeFromGraph(240.0, 0.0, 240.0, 120.0)
    assert canto["t"] == pytest.approx(1.5)
    assert canto["v"] == pytest.approx(1.0)
    # E o tempo do playhead chega como tempo RELATIVO ao clipe (0,5 s = inicio).
    ctl.setPlayhead(0.5)
    assert ctl.keyframeTime() == pytest.approx(0.0)


def test_propriedade_escolhida_troca_curva_rotulo_e_faixa():
    suite, ctl = _ctl()[:2]
    _selecionar_sobreposicao(suite, ctl)
    ctl.addKeyframe(0.5, 0.4)
    ctl.setProperty("keyframeProp", "scale")
    grafo = ctl.property("keyframeGraph")
    assert grafo["rotulo"] == "Escala"
    assert grafo["campo"] == "overlayScale"
    assert grafo["faixa"] == [0.02, 2.0]
    # A opacidade tinha um keyframe; a escala nao -- cada propriedade tem a sua.
    assert grafo["pontos"] == []
    # Propriedade invalida nao troca nada.
    ctl.setProperty("keyframeProp", "nao_existe")
    assert ctl.property("keyframeProp") == "scale"


def test_escrita_de_keyframes_por_patch_nao_e_recusada(suite_real):
    """O defeito caro que o painel revelou.

    `ClipPatch.keyframes` estava tipado como `Dict[str, List[Dict[str, float]]]`
    e o campo `type` ("ease-in") NAO e float: o pydantic recusava a escrita
    inteira com `1 validation error`. O caminho de escrita (PATCH /clips/{id} e
    `setClipKeyframes`) nunca funcionou -- e passou despercebido porque os
    testes de keyframe exercitavam o nucleo puro, sem passar por ClipPatch.
    """
    suite, pid = suite_real
    _inject_asset(suite, pid, "imgfake01", "image", 10.0)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="overlay",
            assetId="imgfake01",
            timelineStart=0.0,
        ),
    )
    ctl = TimelineController(suite)
    ctl.setProjectId(pid)
    clip_id = next(
        c["clipId"]
        for t in ctl.property("tracks")
        if t["trackId"] == "overlay"
        for c in t["clips"]
    )
    animacao = {
        "opacity": [
            {"t": 0.0, "v": 0.0, "type": "ease-in"},
            {"t": 1.0, "v": 1.0, "type": "ease-in"},
        ]
    }
    assert ctl.setClipKeyframes(clip_id, animacao) is True
    clip = next(c for c in suite.get_project(pid)["clips"] if c["clipId"] == clip_id)
    # O tipo escolhido sobrevive a escrita e a normalizacao.
    assert [p["type"] for p in clip["keyframes"]["opacity"]] == ["ease-in", "ease-in"]


def test_arrastar_o_ponto_vira_um_passo_no_historico(suite_real):
    """O gesto de arrastar entra no historico como UM passo.

    O QML manda sempre o tempo de ORIGEM do gesto; depois do primeiro passo o
    ponto ja andou. Duas coisas sao provadas juntas: o arrasto continua
    funcionando (a ponte lembra onde o ponto esta) e ele NAO empilha um
    "desfazer" por pixel -- sem coalescencia o usuario precisaria de dezenas de
    CTRL+Z para voltar ao ponto de partida.
    """
    suite, pid = suite_real
    _inject_asset(suite, pid, "imgfake01", "image", 10.0)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=_rev(suite, pid),
            track="overlay",
            assetId="imgfake01",
            timelineStart=0.0,
        ),
    )
    ctl = TimelineController(suite)
    ctl.setProjectId(pid)
    clip_id = next(
        c["clipId"]
        for t in ctl.property("tracks")
        if t["trackId"] == "overlay"
        for c in t["clips"]
    )
    ctl.selectClip(clip_id)
    assert ctl.toggleKeyframe(0.0) is True
    passos = len(ctl.historyStack())

    for destino in (0.2, 0.4, 0.6):
        assert ctl.moveKeyframe(0.0, destino, 0.5) is True
    assert len(ctl.historyStack()) == passos + 1

    def ponto():
        return next(
            c for c in suite.get_project(pid)["clips"] if c["clipId"] == clip_id
        )["keyframes"]["opacity"][0]

    assert ponto()["t"] == pytest.approx(0.6)
    # Um desfazer devolve o ponto para o inicio do gesto (nao para 0,4).
    assert ctl.undoLast()["label"] == "Keyframe movido"
    assert ponto()["t"] == pytest.approx(0.0)
