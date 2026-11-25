"""Fase 4: TimelineController — edicao via nucleo, sem FFmpeg.

Truque: clipes de texto nao exigem asset; para a trilha `video` um
asset fake injetado no JSON basta (`_normalize_asset_span` so le o
dict — nunca sonda o disco aqui). Suite rapida.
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
from copilot.task_groups import TaskHistory  # noqa: E402
from desktop.controllers.timeline_controller import TRACK_ORDER, TimelineController  # noqa: E402
from editor_suite import (  # noqa: E402
    ClipCreate,
    ClipPatch,
    ClipReorder,
    EditorSuiteError,
    ProjectCreate,
)


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


@pytest.fixture()
def ctl(tmp_path):
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    # Relogio congelado: a coalescencia de gesto e por JANELA DE TEMPO
    # (`GESTO_SEGUNDOS`); sob carga (xdist) a janela expira entre os passos e
    # o teste vira flake. A semantica da janela e provada em test_task_groups
    # com relogio controlado; aqui so queremos o gesto inteiro deterministico.
    suite.task_history = TaskHistory(clock=lambda: 0.0)
    project = suite.create_project(ProjectCreate(name="TL"))
    controller = TimelineController(suite)
    controller.setProjectId(project["projectId"])
    yield suite, controller, project["projectId"]
    shutdown_suite(suite)


def _clips_of(controller, track):
    return next(t["clips"] for t in controller.property("tracks") if t["trackId"] == track)


def test_text_edit_validates_and_preserves_undo_redo(ctl):
    suite, controller, pid = ctl
    assert controller.addTextClip("Original", 1, 3)
    clip = next(c for t in controller.tracks for c in t["clips"])
    cid = clip["clipId"]
    assert controller.setClipText(cid, "Revisado\nSegunda linha")
    saved = suite.get_project(pid)["clips"][0]
    assert saved["text"] == "Revisado\nSegunda linha"
    assert saved["timelineStart"] == 1 and saved["duration"] == 3
    assert controller.undoLast()
    assert suite.get_project(pid)["clips"][0]["text"] == "Original"
    assert controller.redoLast()
    assert suite.get_project(pid)["clips"][0]["text"].startswith("Revisado")
    revision = suite.get_project(pid)["revision"]
    assert not controller.setClipText(cid, " ")
    assert not controller.setClipText(cid, "x" * 2001)
    assert not controller.setClipText("missing", "Texto")
    assert suite.get_project(pid)["revision"] == revision
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=revision, locked=True))
    controller.refresh()
    assert not controller.setClipText(cid, "Não permitido")


def _inject_video_asset(suite, project_id, asset_id="vidfake01", duration=10.0):
    path = suite.projects_root / project_id / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": "video", "duration": duration, "name": "fake.mp4"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")
    return asset_id


def test_modelo_vazio_tem_seis_trilhas(ctl):
    _suite, controller, _pid = ctl
    tracks = controller.property("tracks")
    assert [t["trackId"] for t in tracks] == list(TRACK_ORDER)
    assert all(t["clips"] == [] for t in tracks)
    assert controller.property("duration") == 0
    assert controller.property("playhead") == 0
    assert controller.property("selectedClipId") == ""


def test_playhead_can_reach_the_visible_clip_tail_after_overlap_transition(ctl):
    suite, controller, pid = ctl
    aid = _inject_video_asset(suite, pid, duration=1)
    for order in range(2):
        fields = {"transitionIn": {"type": "cross_dissolve", "duration": .4}} if order else {}
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
                       track="video", assetId=aid, timelineStart=order, duration=1, **fields))
    controller.refresh()
    assert suite.get_project(pid)["duration"] == pytest.approx(1.6)
    assert controller.duration == 2
    penultimate = 2 - 1 / controller.fps
    controller.setPlayhead(penultimate)
    assert controller.playhead == pytest.approx(penultimate)
    controller.stepPlayhead(1)
    assert controller.playhead == 2
    controller.setPlayhead(3)
    assert controller.playhead == 2
    # A duracao renderizada persiste no projeto; mover o cursor nao edita.
    assert suite.get_project(pid)["duration"] == pytest.approx(1.6)


def test_texto_add_move_split_delete(ctl):
    _suite, controller, _pid = ctl
    assert controller.addTextClip("Olá", 5.0, 2.0) is True
    assert controller.addTextClip("   ", 0.0, 1.0) is False  # vazio rejeitado
    clips = _clips_of(controller, "text")
    assert len(clips) == 1 and clips[0]["timelineStart"] == pytest.approx(5.0)

    clip_id = clips[0]["clipId"]
    controller.selectClip(clip_id)
    assert controller.property("selectedClipId") == clip_id

    assert controller.moveClip(clip_id, 7.5) is True
    assert _clips_of(controller, "text")[0]["timelineStart"] == pytest.approx(7.5)

    controller.setPlayhead(8.0)
    assert controller.splitSelectedAtPlayhead() is True
    assert len(_clips_of(controller, "text")) == 2
    assert controller.property("selectedClipId") == ""  # split limpa selecao

    first = _clips_of(controller, "text")[0]["clipId"]
    assert controller.deleteClip(first) is True
    assert len(_clips_of(controller, "text")) == 1
    assert controller.deleteSelected() is False  # nada selecionado


def test_video_move_muda_a_posicao_nao_a_ordem(ctl):
    """A V1 deixou de ser sequencial: mover e POSICIONAR (secao 7).

    Antes, mover na trilha principal trocava a `order` e o nucleo reescrevia
    o `timelineStart` a partir do cursor da trilha: arrastar para 12 s
    aterrissava em 10 s, e nao havia como existir um vazio entre dois clipes.
    Com o `timelineStart` reescrito a cada gravacao, o ima nao tinha o que
    encaixar -- era a causa raiz de "a timeline nao funciona com o ima".
    """
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid)
    _add_clip(controller, "video", asset, 0.0)
    _add_clip(controller, "video", asset, 0.0)
    assert controller.addClipFromAsset("bogus", "nao-existe", 0.0) is False
    clips = _clips_of(controller, "video")
    # Soltar o segundo no mesmo ponto nao empilha: ele anda para o primeiro
    # espaco livre. A V1 e uma trilha, nao uma pilha.
    assert [c["order"] for c in clips] == [0, 1]
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0, 10.0])

    primeiro, segundo = (c["clipId"] for c in clips)
    assert controller.moveClip(primeiro, 12.0) is True
    depois = {c["clipId"]: c for c in _clips_of(controller, "video")}
    assert depois[primeiro]["timelineStart"] == pytest.approx(12.0)
    assert depois[segundo]["timelineStart"] == pytest.approx(10.0)
    # `order` e derivada da posicao, so para o render ter ordem determinista.
    assert depois[segundo]["order"] == 0 and depois[primeiro]["order"] == 1


def test_speed_valida_e_limites(ctl):
    """FASE 8: velocidade via patch do core (sem logica duplicada)."""
    _suite, controller, _pid = ctl
    assert controller.addTextClip("V", 0.0, 4.0) is True
    clip_id = _clips_of(controller, "text")[0]["clipId"]
    assert controller.setClipSpeed(clip_id, 2.0) is True
    clips = _clips_of(controller, "text")
    assert clips[0]["speed"] == pytest.approx(2.0)
    # Modelo guarda a duracao fonte; speed entra no render/reflow.
    assert clips[0]["duration"] == pytest.approx(4.0)
    assert controller.setClipSpeed(clip_id, 0.0) is False
    assert controller.setClipSpeed(clip_id, 99.0) is False
    assert controller.setClipSpeed("inexistente", 1.5) is False
    assert _clips_of(controller, "text")[0]["speed"] == pytest.approx(2.0)


def test_volume_mute_trim(ctl):
    _suite, controller, _pid = ctl
    assert controller.addTextClip("Vol", 0.0, 4.0) is True
    clip_id = _clips_of(controller, "text")[0]["clipId"]
    assert controller.setClipVolume(clip_id, 0.5) is True
    assert _clips_of(controller, "text")[0]["volume"] == pytest.approx(0.5)
    assert controller.toggleClipMuted(clip_id) is True
    assert _clips_of(controller, "text")[0]["muted"] is True
    assert controller.toggleClipMuted(clip_id) is True
    assert controller.trimClip(clip_id, 1.0, 3.0) is True
    assert _clips_of(controller, "text")[0]["duration"] == pytest.approx(2.0)


def test_operacao_sobrevive_a_bump_externo(ctl):
    """Bin/Copiloto bumpam revisao fora do controller: a operacao seguinte
    usa revisao fresca em vez de falhar (bug real achado no debug)."""
    suite, controller, pid = ctl
    assert controller.addTextClip("R", 0.0, 1.0) is True
    clip_id = _clips_of(controller, "text")[0]["clipId"]
    revision_before = suite.get_project(pid)["revision"]
    # Bump externo direto no nucleo (como faz o MediaController ao importar).
    proj = suite.get_project(pid)
    proj.setdefault("clips", []).append(
        {"clipId": "externo", "track": "text", "text": "x", "timelineStart": 9.0, "duration": 1.0}
    )
    suite._save_project(proj)
    assert suite.get_project(pid)["revision"] == revision_before + 1
    # O controller nao ficou obsoleto: delete usa revisao fresca.
    assert controller.deleteClip(clip_id) is True
    remaining = [c["clipId"] for c in _clips_of(controller, "text")]
    assert clip_id not in remaining


def test_sem_projeto_nada_executa(tmp_path):
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    try:
        controller = TimelineController(suite)
        errors: list = []
        controller.errorOccurred.connect(errors.append)
        assert controller.addTextClip("X", 0.0, 1.0) is False
        assert controller.deleteClip("q") is False
        assert controller.moveClip("q", 1.0) is False
        assert errors
    finally:
        shutdown_suite(suite)


def test_timeline_qml_existe_e_respeita_regra():
    for name in ("Timeline.qml", "TimelineTrack.qml", "TimelineClip.qml"):
        qml = REPO_ROOT / "desktop" / "qml" / name
        assert qml.exists()
        text = qml.read_text(encoding="utf-8")
        assert "controller" in text
        for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
            assert banned not in text
    track = (REPO_ROOT / "desktop" / "qml" / "TimelineTrack.qml").read_text(encoding="utf-8")
    assert "DropArea" in track  # Bin -> timeline (Fase 2 paga aqui)
    clip = (REPO_ROOT / "desktop" / "qml" / "TimelineClip.qml").read_text(encoding="utf-8")
    assert "pxPerSecond" in clip and "selected" in clip


def test_geometria_visual_clip_playhead(tmp_path):
    """FASE 6: clip aparece na posicao e duracao certas; playhead e zoom movem."""
    from PySide6.QtCore import QObject, QEventLoop, QTimer
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem  # registra tipos p/ wrappers corretos!

    from desktop.controllers.copilot_controller import CopilotController
    from desktop.controllers.export_controller import ExportController
    from desktop.controllers.media_controller import MediaController
    from desktop.controllers.player_controller import PlayerController
    from desktop.controllers.project_controller import ProjectController
    from desktop.controllers.settings_controller import SettingsController
    from editor_suite import ProjectCreate

    _app()
    suite = create_suite(tmp_path / "editor_suite")
    try:
        project = suite.create_project(ProjectCreate(name="VIS"))
        projects = ProjectController(suite)
        projects.openProject(project["projectId"])
        media = MediaController(suite)
        media.setProjectId(project["projectId"])
        player = PlayerController()
        controller = TimelineController(suite)
        controller.setProjectId(project["projectId"])
        assert controller.addTextClip("Cinco", 5.0, 2.0) is True
        clip_id = _clips_of(controller, "text")[0]["clipId"]
        controller.setPlayhead(5.5)

        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("projectController", projects)
        engine.rootContext().setContextProperty("mediaController", media)
        engine.rootContext().setContextProperty("playerController", player)
        engine.rootContext().setContextProperty("timelineController", controller)
        engine.rootContext().setContextProperty("exportController", ExportController(suite))
        engine.rootContext().setContextProperty("copilotController", CopilotController(suite))
        engine.rootContext().setContextProperty("settingsController", SettingsController())
        engine.load(str(REPO_ROOT / "desktop" / "qml" / "Main.qml"))
        assert engine.rootObjects(), "Main.qml nao carregou"
        # Delegates do Repeater: travessia VISUAL a partir do item Timeline
        # (QQuickItem tipado — sem `QtQuick` importado o Shiboken embrulha
        # tudo como QObject/QWindow e childItems some; FASE 6: provado).
        engine_root = engine.rootObjects()[0]
        start_item = engine_root.findChild(QQuickItem, "timeline")
        assert start_item is not None, "item Timeline nao instanciado"

        # Travessia VISUAL (childItems): delegates do Repeater nao entram
        # na hierarquia QObject do findChildren (FASE 6: provado em debug).
        # Raiz e QQuickWindow (contentItem) ou QQuickItem (childItems).
        # Poll ate 5 s: 7 controllers deixam o load mais lento.
        def visual_kids(item):
            for method in ("childItems", "contentItem"):
                try:
                    kids = getattr(item, method)()
                except Exception:
                    continue
                if kids is None:
                    continue
                return kids if isinstance(kids, list) else [kids]
            return []

        def visual_find(item, name):
            for child in visual_kids(item):
                try:
                    if child.objectName() == name:
                        return child
                except Exception:
                    continue
                found = visual_find(child, name)
                if found is not None:
                    return found
            return None

        item = None
        for _ in range(50):
            item = visual_find(start_item, f"clip_{clip_id}")
            if item is not None:
                break
            pause = QEventLoop()
            QTimer.singleShot(100, pause.quit)
            pause.exec()
        assert item is not None, "delegado do clipe nao instanciado"
        assert float(item.property("x")) == pytest.approx(5.0 * 60)
        assert float(item.property("width")) == pytest.approx(2.0 * 60)

        playhead = visual_find(start_item, "playhead")
        assert playhead is not None
        assert float(playhead.property("x")) == pytest.approx(92 + 5.5 * 60)

        start_item.setProperty("pxPerSecond", 120.0)
        wait2 = QEventLoop()
        QTimer.singleShot(300, wait2.quit)
        wait2.exec()
        assert float(item.property("x")) == pytest.approx(5.0 * 120)
    finally:
        shutdown_suite(suite)


def test_undo_redo_grupo(ctl):
    """FASE 16: cada mutacao e um grupo; undo volta, redo refaz."""
    _suite, controller, _pid = ctl
    assert controller.canUndo() is False and controller.canRedo() is False
    assert controller.addTextClip("U1", 0.0, 1.0) is True
    assert controller.addTextClip("U2", 2.0, 1.0) is True
    assert len(_clips_of(controller, "text")) == 2
    assert controller.canUndo() is True

    undone = controller.undoLast()
    assert undone.get("ok") is True
    assert len(_clips_of(controller, "text")) == 1
    assert controller.canRedo() is True

    redone = controller.redoLast()
    assert redone.get("ok") is True
    assert len(_clips_of(controller, "text")) == 2
    # Nova mutacao limpa o redo.
    controller.selectClip(_clips_of(controller, "text")[0]["clipId"])
    assert controller.deleteSelected() is True
    assert controller.canRedo() is False


def test_undo_vazio_e_history_compartilhada(ctl, tmp_path):
    """Undo vazio erra limpo; dois controllers partilham o historico."""
    from desktop.controllers.timeline_controller import TimelineController

    suite, controller, _pid = ctl
    errors: list = []
    controller.errorOccurred.connect(errors.append)
    assert controller.undoLast() == {}
    assert errors and "Nada a desfazer" in errors[0]

    other = TimelineController(suite)
    other.setProjectId(controller.property("projectId"))
    assert controller.addTextClip("H", 0.0, 1.0) is True
    # O outro controller desfaz o que este fez: historico compartilhado.
    assert other.undoLast().get("ok") is True
    controller.refresh()  # cada controller tem seu snapshot (no app ha um so)
    assert _clips_of(controller, "text") == []


# -- clique nao e mutacao ----------------------------------------------
# O `onReleased` do `TimelineClip.qml` chama `moveClipSnapped` SEMPRE, mesmo
# quando o usuario so clicou para selecionar (o `drag.target: parent` nao move
# nada se o mouse nao andou). Se isso gravar mutacao, o usuario que clica em
# cinco clipes para olhar enche o desfazer de passos vazios — e o CTRL+Z parece
# nao fazer nada varias vezes antes de desfazer algo de verdade.


def _inject_audio_asset(suite, project_id, asset_id="audfake01", duration=8.0):
    path = suite.projects_root / project_id / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": "audio", "duration": duration, "name": "fake.wav"}
    )
    path.write_text(json.dumps(project), encoding="utf-8")
    return asset_id


def _add_clip(controller, track, asset_id, start=0.0):
    """Cria um clipe e, se falhar, MOSTRA o motivo.

    `_mutate` engole a excecao e devolve False: sem escutar `errorOccurred` a
    falha vira um `assert False is True` que nao diz nada — e ja aconteceu de a
    causa ser `WinError 5` de lock de arquivo sob `-n 12`, nao logica.
    """
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    ok = controller.addClipFromAsset(track, asset_id, start)
    assert ok is True, f"nao criou o clipe em {track!r}: {erros}"
    return ok


def _desfaz(controller):
    """Desfaz um grupo e, se falhar, MOSTRA o motivo.

    Mesma armadilha do `_add_clip`, do outro lado: `undoLast` engole a
    excecao e devolve `{}`, entao um desfazer que nao aconteceu aparece como
    `assert 1.75 == 1.5` — que nao aponta para causa nenhuma.
    """
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    grupo = controller.undoLast()
    assert grupo.get("ok") is True, f"o desfazer falhou: {erros}"
    return grupo


def test_soltar_o_clipe_onde_ele_ja_estava_nao_grava_mutacao(ctl):
    """Trilha livre: mesmo tempo de entrada = nada mudou."""
    suite, controller, pid = ctl
    asset = _inject_audio_asset(suite, pid)
    _add_clip(controller, "music", asset, 3.0)
    clip_id = _clips_of(controller, "music")[0]["clipId"]

    revisao_antes = controller.property("revision")
    assert controller.moveClipSnapped(clip_id, 3.0) is True
    assert controller.property("revision") == revisao_antes, (
        "soltar o clipe onde ele ja estava incrementou a revisao"
    )
    # E o desfazer tem de voltar ao passo ANTERIOR, nao a um passo fantasma.
    grupo = controller.undoLast()
    assert grupo.get("ok") is True
    assert grupo.get("label") != "Mover clipe"
    assert _clips_of(controller, "music") == []


def test_mover_o_clipe_para_outro_tempo_continua_gravando(ctl):
    """A guarda nao pode virar bloqueio: mover DE VERDADE tem de gravar."""
    suite, controller, pid = ctl
    asset = _inject_audio_asset(suite, pid)
    _add_clip(controller, "music", asset, 3.0)
    clip_id = _clips_of(controller, "music")[0]["clipId"]

    revisao_antes = controller.property("revision")
    assert controller.moveClipSnapped(clip_id, 9.0) is True
    assert controller.property("revision") > revisao_antes
    assert _clips_of(controller, "music")[0]["timelineStart"] == 9.0

    grupo = controller.undoLast()
    assert grupo.get("label") == "Mover clipe"
    assert _clips_of(controller, "music")[0]["timelineStart"] == 3.0


def test_video_soltar_na_mesma_ordem_nao_grava_mutacao(ctl):
    """Soltar o clipe ONDE ele ja estava nao muda posicao nenhuma."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid)
    _add_clip(controller, "video", asset, 0.0)
    _add_clip(controller, "video", asset, 0.0)
    primeira = _clips_of(controller, "video")[0]["clipId"]

    revisao_antes = controller.property("revision")
    assert controller.moveClipSnapped(primeira, 0.0) is True
    assert controller.property("revision") == revisao_antes


def test_video_mover_para_o_inicio_permite_sobreposicao(ctl):
    """A posicao e do usuario, inclusive sobre outro clipe.

    A secao 7 do plano pede que, com o ima DESLIGADO, o clipe possa assumir
    4.94 s -- ou seja, sobrepor o vizinho. Proibir no dado seria trocar um
    defeito por outro: o ima nao poderia ser desligado de verdade. O render
    resolve dois clipes no mesmo instante pela ordem.
    """
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid)
    _add_clip(controller, "video", asset, 0.0)
    _add_clip(controller, "video", asset, 0.0)
    primeiro, segundo = (c["clipId"] for c in _clips_of(controller, "video"))

    revisao_antes = controller.property("revision")
    assert controller.moveClipSnapped(segundo, 0.0) is True
    assert controller.property("revision") > revisao_antes

    por_id = {c["clipId"]: c for c in _clips_of(controller, "video")}
    assert por_id[segundo]["timelineStart"] == pytest.approx(0.0)
    assert por_id[primeiro]["timelineStart"] == pytest.approx(0.0)


# -- gesto continuo nao e N mutacoes -----------------------------------
# `Inspector.qml` (linha 150) e `Timeline.qml` (linha 94) ligam o slider de
# volume no `onMoved`, que dispara a CADA passo do arrasto. Cada passo
# chamava `_mutate` e virava um grupo proprio: medido neste teste antes da
# correcao, um arrasto de 1.00 ate 0.00 (0.05 por passo) criava **21 grupos**
# e 21 gravacoes em disco — 21 CTRL+Z para voltar, e o resto do desfazer
# soterrado. Agora o gesto inteiro e UM grupo.


def test_arrasto_do_slider_de_volume_e_um_passo_no_desfazer(ctl):
    """20 passos de slider = 1 grupo, e ele cobre o gesto inteiro."""
    suite, controller, pid = ctl
    asset = _inject_audio_asset(suite, pid)
    _add_clip(controller, "music", asset, 0.0)
    clip_id = _clips_of(controller, "music")[0]["clipId"]
    assert _clips_of(controller, "music")[0]["volume"] == 1.0

    for i in range(1, 21):
        assert controller.setClipVolume(clip_id, round(1.0 - 0.05 * i, 4)) is True
    assert _clips_of(controller, "music")[0]["volume"] == 0.0

    grupo = _desfaz(controller)
    assert grupo.get("label") == "Volume do clipe"
    assert _clips_of(controller, "music")[0]["volume"] == 1.0
    # E o desfazer parou no estado de ANTES do arrasto: o clipe continua la e
    # o grupo que o criou ainda esta na pilha.
    assert len(_clips_of(controller, "music")) == 1
    assert controller.canUndo() is True, "o grupo do clipe foi junto"


def test_volume_de_dois_clipes_sao_dois_passos(ctl):
    """A chave do gesto leva o alvo: um clipe nao absorve o arrasto do outro."""
    suite, controller, pid = ctl
    asset = _inject_audio_asset(suite, pid)
    _add_clip(controller, "music", asset, 0.0)
    _add_clip(controller, "music", asset, 5.0)
    primeiro, segundo = (c["clipId"] for c in _clips_of(controller, "music"))

    for valor in (0.9, 0.8):
        controller.setClipVolume(primeiro, valor)
    for valor in (0.5, 0.4):
        controller.setClipVolume(segundo, valor)

    assert _desfaz(controller).get("label") == "Volume do clipe"
    por_id = {c["clipId"]: c for c in _clips_of(controller, "music")}
    assert por_id[segundo]["volume"] == 1.0, "desfazer o 2o arrasto mexeu no 1o"
    assert por_id[primeiro]["volume"] == 0.8


def test_velocidade_e_acao_discreta_e_nao_se_funde(ctl):
    """O SpinBox da velocidade nao e arrasto: cada clique e um passo proprio.

    Coalescencia so onde existe gesto continuo. Se um dia isto virar um
    slider, o teste cai e obriga a decidir de novo.
    """
    suite, controller, pid = ctl
    asset = _inject_audio_asset(suite, pid)
    _add_clip(controller, "music", asset, 0.0)
    clip_id = _clips_of(controller, "music")[0]["clipId"]

    for valor in (1.25, 1.5, 1.75):
        assert controller.setClipSpeed(clip_id, valor) is True
    assert _clips_of(controller, "music")[0]["speed"] == 1.75

    _desfaz(controller)
    assert _clips_of(controller, "music")[0]["speed"] == 1.5
    _desfaz(controller)
    assert _clips_of(controller, "music")[0]["speed"] == 1.25


# -- trava de clipe ------------------------------------------------------
# Cadeado do Inspector: travado recusa mover/aparar/dividir/excluir/efeito
# com CLIP_LOCKED e so aceita destravar. O resto da timeline continua livre,
# e a trava entra no desfazer como qualquer outro campo.


def _trava(controller, clip_id):
    """Trava pelo slot do Inspector e, se falhar, MOSTRA o motivo."""
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    ok = controller.toggleClipLock(clip_id)
    assert ok is True, f"nao travou o clipe: {erros}"


def _recusado(controller, fn, *args):
    """Operacao barrada pela trava: False + CLIP_LOCKED no erro."""
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert fn(*args) is False
    assert any("CLIP_LOCKED" in erro for erro in erros), f"sem CLIP_LOCKED: {erros}"


def test_trava_bloqueia_edicao_e_destravar_libera(ctl):
    _suite, controller, _pid = ctl
    assert controller.addTextClip("T", 0.0, 4.0) is True
    clip_id = _clips_of(controller, "text")[0]["clipId"]
    _trava(controller, clip_id)
    assert _clips_of(controller, "text")[0]["locked"] is True

    revisao = controller.property("revision")
    _recusado(controller, controller.moveClip, clip_id, 2.0)
    _recusado(controller, controller.setClipVolume, clip_id, 0.5)
    _recusado(controller, controller.setClipSpeed, clip_id, 2.0)
    _recusado(controller, controller.toggleClipMuted, clip_id)
    _recusado(controller, controller.trimClip, clip_id, 0.0, 2.0)
    _recusado(controller, controller.splitClip, clip_id, 2.0)
    _recusado(controller, controller.deleteClip, clip_id)
    assert controller.property("revision") == revisao, "recusa gravou revisao"
    assert len(_clips_of(controller, "text")) == 1

    # Destravar e a unica escrita permitida — e libera o resto.
    assert controller.toggleClipLock(clip_id) is True
    assert _clips_of(controller, "text")[0]["locked"] is False
    assert controller.setClipVolume(clip_id, 0.5) is True
    assert _clips_of(controller, "text")[0]["volume"] == pytest.approx(0.5)


def test_trava_nao_prende_o_vizinho(ctl):
    suite, controller, pid = ctl
    assert controller.addTextClip("A", 0.0, 2.0) is True
    assert controller.addTextClip("B", 5.0, 2.0) is True
    primeiro, segundo = (c["clipId"] for c in _clips_of(controller, "text"))
    _trava(controller, primeiro)

    # O vizinho continua editavel.
    assert controller.moveClip(segundo, 7.0) is True

    # Reordenar deslocando o travado e barrado; mantendo-o no lugar, passa.
    revisao = int(suite.get_project(pid).get("revision") or 0)
    with pytest.raises(EditorSuiteError) as bravo:
        suite.reorder_clips(
            pid, ClipReorder(expectedRevision=revisao, track="text", clipIds=[segundo, primeiro])
        )
    assert bravo.value.code == "CLIP_LOCKED"
    revisao = int(suite.get_project(pid).get("revision") or 0)
    suite.reorder_clips(
        pid, ClipReorder(expectedRevision=revisao, track="text", clipIds=[primeiro, segundo])
    )
    assert controller.deleteClip(segundo) is True


def test_trava_vai_e_volta_no_desfazer(ctl):
    _suite, controller, _pid = ctl
    assert controller.addTextClip("T", 0.0, 4.0) is True
    clip_id = _clips_of(controller, "text")[0]["clipId"]
    _trava(controller, clip_id)
    assert _clips_of(controller, "text")[0]["locked"] is True

    grupo = _desfaz(controller)
    assert grupo.get("label") == "Trava do clipe"
    assert _clips_of(controller, "text")[0]["locked"] is False

    controller.redoLast()
    controller.refresh()
    assert _clips_of(controller, "text")[0]["locked"] is True


def test_trava_recusada_no_nucleo_com_codigo(ctl):
    """O slot engole a excecao: aqui a prova e direto no nucleo."""
    suite, _controller, pid = ctl
    revisao = int(suite.get_project(pid).get("revision") or 0)
    projeto = suite.add_clip(
        pid,
        ClipCreate(expectedRevision=revisao, track="text", text="N", timelineStart=0.0),
    )
    clip_id = projeto["clips"][0]["clipId"]
    revisao = int(projeto.get("revision") or 0)
    suite.patch_clip(pid, clip_id, ClipPatch(expectedRevision=revisao, locked=True))

    revisao = int(suite.get_project(pid).get("revision") or 0)
    with pytest.raises(EditorSuiteError) as bravo:
        suite.patch_clip(pid, clip_id, ClipPatch(expectedRevision=revisao, volume=0.2))
    assert bravo.value.code == "CLIP_LOCKED"


def test_trava_barra_colar_atributos_e_ripple(ctl):
    """Caminhos que nao passam pelo `patch_clip` tambem respeitam a trava:
    colar atributos no destino travado, remover atributos dele e ripple
    delete nele — todos com CLIP_LOCKED."""
    suite, controller, pid = ctl
    assert controller.addTextClip("A", 0.0, 2.0) is True
    assert controller.addTextClip("B", 5.0, 2.0) is True
    primeiro, segundo = (c["clipId"] for c in _clips_of(controller, "text"))
    _trava(controller, primeiro)

    from editor_suite import ClipPasteAttributes, ClipRemoveAttributes, ClipRipple

    revisao = int(suite.get_project(pid).get("revision") or 0)
    with pytest.raises(EditorSuiteError) as bravo:
        suite.paste_clip_attributes(
            pid,
            ClipPasteAttributes(
                expectedRevision=revisao, sourceClipId=segundo, targetClipIds=[primeiro]
            ),
        )
    assert bravo.value.code == "CLIP_LOCKED"

    revisao = int(suite.get_project(pid).get("revision") or 0)
    with pytest.raises(EditorSuiteError) as bravo2:
        suite.remove_attributes(
            pid, primeiro, ClipRemoveAttributes(expectedRevision=revisao, groups=["speed"])
        )
    assert bravo2.value.code == "CLIP_LOCKED"

    revisao = int(suite.get_project(pid).get("revision") or 0)
    with pytest.raises(EditorSuiteError) as bravo3:
        suite.ripple_delete(
            pid, primeiro, ClipRipple(expectedRevision=revisao, tracks=["text"])
        )
    assert bravo3.value.code == "CLIP_LOCKED"

# ---------------------------------------------------------------------
# Item 146 (Source In/Out): Insert/Overwrite com recorte de origem.
# O Source Monitor marca In/Out no arquivo e manda o TRECHO para a
# timeline no playhead. Sem sourceStart/sourceEnd no ClipInsert, o
# recorte se perdia e entrava o arquivo inteiro.
# ---------------------------------------------------------------------

def test_insert_com_recorte_de_origem(ctl):
    """Insert leva o trecho In/Out, nao o arquivo inteiro."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=10.0)
    assert controller.insertAssetRange(asset, "video", 0.0, 2.0, 5.0) is True
    clips = _clips_of(controller, "video")
    assert len(clips) == 1
    assert clips[0]["sourceStart"] == pytest.approx(2.0)
    assert clips[0]["sourceEnd"] == pytest.approx(5.0)
    assert clips[0]["duration"] == pytest.approx(3.0)
    assert clips[0]["timelineStart"] == pytest.approx(0.0)


def test_overwrite_com_recorte_apara_quem_colide(ctl):
    """Overwrite com recorte cobre o trecho e apara o vizinho."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=10.0)
    _add_clip(controller, "video", asset, 0.0)  # 0..10 na timeline
    assert controller.overwriteAssetRange(asset, "video", 4.0, 1.0, 3.0) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    # O novo cai no MEIO do que estava: sobram cabeca (0..4), novo (4..6) e
    # cauda (6..10) — o mesmo que o Premiere faz.
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0, 4.0, 6.0])
    novo = clips[1]
    assert novo["sourceStart"] == pytest.approx(1.0)
    assert novo["sourceEnd"] == pytest.approx(3.0)
    assert novo["duration"] == pytest.approx(2.0)


def test_insert_sem_recorte_e_arquivo_inteiro(ctl):
    """Negativos = arquivo inteiro (compat com chamadas sem In/Out)."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=10.0)
    assert controller.insertAssetRange(asset, "video", 0.0, -1.0, -1.0) is True
    clips = _clips_of(controller, "video")
    assert clips[0]["sourceStart"] == pytest.approx(0.0)
    assert clips[0]["sourceEnd"] == pytest.approx(10.0)


def test_recorte_fora_do_arquivo_e_recusado(ctl):
    """Out alem da duracao do arquivo nao entra na timeline."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=10.0)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.insertAssetRange(asset, "video", 0.0, 8.0, 50.0) is False
    assert any("TRIM_OUT_OF_RANGE" in e for e in erros), erros
    assert _clips_of(controller, "video") == []


# ---------------------------------------------------------------------
# Itens 15/78/80 (pilha composta): mestre (asset) + trilha via slots
# genericos com escopo. O clipe continua nos slots proprios; aqui o que
# se prova e que mestre/trilha gravam, validam, desfazem e normalizam.
# ---------------------------------------------------------------------

def test_pilha_mestre_grava_e_volta_no_desfazer(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=10.0)
    assert controller.stackFor("master", asset) == []
    assert controller.addStackEffect("master", asset, "brightness", 0.3) is True
    pilha = controller.stackFor("master", asset)
    assert len(pilha) == 1 and pilha[0]["type"] == "brightness"

    efeito_id = pilha[0]["id"]
    assert controller.setStackEffectValue("master", asset, efeito_id, 0.5) is True
    assert controller.stackFor("master", asset)[0]["value"] == pytest.approx(0.5)
    assert controller.setStackEffectEnabled("master", asset, efeito_id, False) is True
    assert controller.stackFor("master", asset)[0]["enabled"] is False
    assert controller.removeStackEffect("master", asset, efeito_id) is True
    assert controller.stackFor("master", asset) == []


def test_pilha_trilha_grava_na_faixa(ctl):
    _suite, controller, _pid = ctl
    assert controller.stackFor("track", "video") == []
    assert controller.addStackEffect("track", "video", "contrast", 1.2) is True
    pilha = controller.stackFor("track", "video")
    assert len(pilha) == 1 and pilha[0]["type"] == "contrast"
    faixa = next(t for t in controller.property("tracks") if t["trackId"] == "video")
    assert len(faixa["effects"]) == 1


def test_pilha_composta_recusa_tipo_e_escopo(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=10.0)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.addStackEffect("master", asset, "efeito-que-nao-existe", 0.0) is False
    assert controller.addStackEffect("vizinho", asset, "brightness", 0.1) is False
    assert controller.stackFor("track", "trilha-que-nao-existe") == []
    assert any("desconhecido" in e for e in erros), erros


def test_pilha_mestre_recusa_audio_e_revisao_velha(ctl):
    """Mestre e so video/imagem; revisao conta (otimismo, como o resto)."""
    from editor_suite import EditorSuiteError

    suite, controller, pid = ctl
    audio = _inject_audio_asset(suite, pid)
    assert controller.addStackEffect("master", audio, "brightness", 0.2) is False
    revisao = int(suite.get_project(pid).get("revision") or 0)
    with pytest.raises(EditorSuiteError) as bravo:
        suite.set_master_effects(pid, "vidfake01", revisao + 99, [])
    assert bravo.value.code == "REVISION_CONFLICT"


# ---------------------------------------------------------------------
# Item 24 (Text-Based Editing): extract de intervalo = "delete frase".
# ---------------------------------------------------------------------

def test_extract_parte_clipe_e_fecha_o_vazio(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    _add_clip(controller, "video", asset, 0.0)  # 0..20
    assert controller.extractRange(8.0, 4.0) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0, 8.0])
    assert [c["duration"] for c in clips] == pytest.approx([8.0, 8.0])
    # Janela da fonte recalculada: cabeca 0..8, cauda 12..20.
    assert clips[0]["sourceStart"] == pytest.approx(0.0)
    assert clips[0]["sourceEnd"] == pytest.approx(8.0)
    assert clips[1]["sourceStart"] == pytest.approx(12.0)
    assert clips[1]["sourceEnd"] == pytest.approx(20.0)
    assert controller.property("duration") == pytest.approx(16.0)


def test_extract_atravessa_clipes_e_puxa_o_resto(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=30.0)
    _add_clip(controller, "video", asset, 0.0)  # 0..30
    controller.addTextClip("legenda", 32.0, 4.0)  # texto depois
    assert controller.extractRange(10.0, 10.0) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0, 10.0])
    texto = _clips_of(controller, "text")
    assert texto[0]["timelineStart"] == pytest.approx(22.0)  # 32-10


def test_extract_com_trava_recusa_e_nao_mexe_em_nada(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    _add_clip(controller, "video", asset, 0.0)
    clip_id = _clips_of(controller, "video")[0]["clipId"]
    _trava(controller, clip_id)
    _recusado(controller, controller.extractRange, 5.0, 5.0)
    assert len(_clips_of(controller, "video")) == 1
    assert _clips_of(controller, "video")[0]["timelineStart"] == pytest.approx(0.0)


def test_extract_move_marcadores_e_apaga_os_de_dentro(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    _add_clip(controller, "video", asset, 0.0)
    controller.setPlayhead(3.0)
    assert controller.addMarkerAtPlayhead() is True
    controller.setPlayhead(9.0)
    assert controller.addMarkerAtPlayhead() is True
    controller.setPlayhead(18.0)
    assert controller.addMarkerAtPlayhead() is True
    assert controller.extractRange(8.0, 4.0) is True
    tempos = sorted(m["time"] for m in controller.property("markers"))
    assert tempos == pytest.approx([3.0, 14.0])  # dentro saiu, 18-4=14


def test_delete_frase_mapeia_fonte_para_timeline(ctl):
    """O trecho [3,4] do arquivo vira [6,7] na timeline e sai com ripple."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    _add_clip(controller, "video", asset, 5.0)  # fonte 0..20 em timeline 5..25
    assert controller.deleteTranscriptRange(asset, 3.0, 4.0) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    # Fonte [3,4] = timeline [8,9]: cabeca [5,8], cauda [9,25]->[8,24].
    assert [c["timelineStart"] for c in clips] == pytest.approx([5.0, 8.0])
    assert controller.property("duration") == pytest.approx(24.0)


def test_delete_frase_fora_da_timeline_e_recusado(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    _add_clip(controller, "video", asset, 0.0)
    # Fonte so tem 0..20; trecho 50..51 nao esta em clipe nenhum.
    assert controller.deleteTranscriptRange(asset, 50.0, 51.0) is False
    assert controller.extractRange(5.0, 0.0) is False  # duracao invalida


# ---------------------------------------------------------------------
# Item 25 (Paper Edit): linhas -> clipes em sequencia no playhead.
# ---------------------------------------------------------------------

def test_paper_edit_monta_linhas_em_ordem(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    controller.refresh()  # o inject escreve o JSON direto; o app recarrega via refresh
    faixas = [{"start": 2.0, "end": 4.0}, {"start": 10.0, "end": 13.0}]
    assert controller.paperEditAssemble(asset, faixas, 0.0) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0, 2.0])
    assert [(c["sourceStart"], c["sourceEnd"]) for c in clips] == [
        pytest.approx((2.0, 4.0)),
        pytest.approx((10.0, 13.0)),
    ]


def test_paper_edit_empurra_o_que_ja_estava(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    controller.refresh()
    _add_clip(controller, "video", asset, 0.0)  # 0..20 ocupando
    assert controller.paperEditAssemble(asset, [{"start": 1.0, "end": 2.0}], 5.0) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0, 5.0, 6.0])


def test_paper_edit_recusa_sem_linha_e_sem_asset(ctl):
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    controller.refresh()
    assert controller.paperEditAssemble(asset, [], 0.0) is False
    assert controller.paperEditAssemble(asset, [{"start": 5.0, "end": 5.0}], 0.0) is False
    assert controller.paperEditAssemble("naoexiste123456", [{"start": 1.0, "end": 2.0}], 0.0) is False
    assert _clips_of(controller, "video") == []


def test_remove_ranges_em_lote_tira_muletas(ctl):
    """Itens 26/27: N trechos saem da timeline com ripple."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    _add_clip(controller, "video", asset, 0.0)  # 0..20
    faixas = [{"start": 1.0, "end": 2.0}, {"start": 5.0, "end": 6.0}]
    assert controller.removeTranscriptRanges(asset, faixas) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0, 1.0, 4.0])
    assert controller.property("duration") == pytest.approx(18.0)
    assert controller.removeTranscriptRanges(asset, []) is False


def test_remove_silences_aplica_respiro_e_prende_no_zero(ctl):
    """Item 27: pad antes/depois preserva o ataque; inicio nao fica negativo."""
    suite, controller, pid = ctl
    asset = _inject_video_asset(suite, pid, duration=20.0)
    _add_clip(controller, "video", asset, 0.0)  # 0..20
    # Silencio [0.2,1.0] com respiro 0.5/0.5 -> remove [0,1.5].
    assert controller.removeSilences(asset, [{"start": 0.2, "end": 1.0}], 0.5, 0.5) is True
    clips = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert [c["timelineStart"] for c in clips] == pytest.approx([0.0])
    assert clips[0]["sourceStart"] == pytest.approx(1.5)
    assert controller.property("duration") == pytest.approx(18.5)
    assert controller.removeSilences(asset, [], 0.5, 0.5) is False
