"""Edicao da timeline pelo controlador: o ima nao e o motor (secoes 7-22).

A regra que estes testes existem para defender: **toda operacao funciona com
o ima ligado e desligado**. Antes, mover/cortar/aparar so aconteciam por
caminhos que passavam pelo `SnapManager`; com o ima fora do circuito, a
timeline ficava inutilizavel. Aqui cada operacao e exercitada nos dois
estados, e o resultado tem de ser o mesmo -- com a diferenca, e so ela, de
que com o ima ligado o tempo encaixa.

Sem FFmpeg: os assets sao injetados no JSON do projeto (o nucleo so le o
dict do asset, nunca sonda o disco).
"""

from __future__ import annotations

import inspect
import json
import os
import re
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
from editor_core.common import MAX_EFFECTS  # noqa: E402
from editor_core.audio_registry import MAX_AUDIO_EFFECTS  # noqa: E402
from editor_core.effects_registry import EFFECTS  # noqa: E402
from editor_core.time_model import quantize_time  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

FPS = 30.0


def _app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])


@pytest.fixture()
def ctl(tmp_path):
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    project = suite.create_project(ProjectCreate(name="ED"))
    controller = TimelineController(suite)
    controller.setProjectId(project["projectId"])
    yield suite, controller, project["projectId"]
    shutdown_suite(suite)


def _clips_of(controller, track):
    return next(t["clips"] for t in controller.property("tracks") if t["trackId"] == track)


def _asset_id(apelido):
    """Converte o apelido curto do teste num id valido para o nucleo.

    `editor_core.common._safe_id` exige de 8 a 80 caracteres em
    `[A-Za-z0-9_-]`, entao `"a"`/`"v"` sao recusados com INVALID_ID. Os testes
    usam apelidos curtos porque sao legiveis; a traducao fica aqui, num lugar
    so, em vez de espalhar `"fakea000"` por 40 testes.
    """
    return f"fake{apelido}".ljust(8, "0")


def _inject_asset(suite, project_id, apelido, kind, duration, name="fake"):
    asset_id = _asset_id(apelido)
    path = suite.projects_root / project_id / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": kind, "duration": duration, "name": name}
    )
    path.write_text(json.dumps(project), encoding="utf-8")
    return asset_id


def _audio(suite, pid, apelido="aud", duration=5.0):
    return _inject_asset(suite, pid, apelido, "audio", duration, "fake.wav")


def _video(suite, pid, apelido="vid", duration=10.0):
    return _inject_asset(suite, pid, apelido, "video", duration, "fake.mp4")


def _add(controller, track, asset_id, start=0.0):
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    ok = controller.addClipFromAsset(track, asset_id, start)
    assert ok is True, f"nao criou o clipe em {track!r}: {erros}"
    return _clips_of(controller, track)[-1]["clipId"]


def _desfaz(controller):
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    grupo = controller.undoLast()
    assert grupo.get("ok") is True, f"o desfazer falhou: {erros}"
    return grupo


def _recusa(controller, acao):
    """Executa algo que DEVE falhar e devolve o motivo."""
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert acao() is False
    assert erros, "falhou sem dizer por que"
    return erros[0]


def _por_id(controller, track):
    return {c["clipId"]: c for c in _clips_of(controller, track)}


# ======================================================================
# Secao 7 — mover com e sem ima
# ======================================================================


def test_secao_7_mover_com_ima_encaixa_exatamente(ctl):
    """CLIP A 0-5, CLIP B 8-12: B arrastado para o fim de A encaixa em 5.000.

    Resultado esperado pelo plano: A 0,000 -> 5,000 e B 5,000 -> 9,000, sem
    gap e sem sobreposicao.
    """
    suite, controller, pid = ctl
    a = _audio(suite, pid, "a", 5.0)
    b = _audio(suite, pid, "b", 4.0)
    id_a = _add(controller, "music", a, 0.0)
    id_b = _add(controller, "music", b, 8.0)
    assert _por_id(controller, "music")[id_b]["timelineStart"] == pytest.approx(8.0)

    controller.setPxPerSecond(100.0)  # 8 px = 0,08 s
    assert controller.dragBegin(id_b) is True
    resolvido = controller.dragTo(5.05, "move")
    assert resolvido == pytest.approx(5.0)
    assert controller.property("snapIndicatorVisible") is True
    assert controller.property("snapIndicatorTime") == pytest.approx(5.0)
    assert controller.dragCommit() is True

    depois = _por_id(controller, "music")
    assert depois[id_a]["timelineStart"] == pytest.approx(0.0)
    assert depois[id_a]["timelineEnd"] == pytest.approx(5.0)
    assert depois[id_b]["timelineStart"] == pytest.approx(5.0)
    assert depois[id_b]["timelineEnd"] == pytest.approx(9.0)
    # Sem gap e sem sobreposicao.
    assert depois[id_b]["timelineStart"] == pytest.approx(depois[id_a]["timelineEnd"])
    # A linha do ima some ao terminar o gesto: sem linha fantasma.
    assert controller.property("snapIndicatorVisible") is False


def test_secao_7_mover_sem_ima_fica_livre(ctl):
    """Com o ima desligado B NAO gruda em 5,0 -- passa por perto."""
    suite, controller, pid = ctl
    a = _audio(suite, pid, "a", 5.0)
    b = _audio(suite, pid, "b", 4.0)
    _add(controller, "music", a, 0.0)
    id_b = _add(controller, "music", b, 8.0)

    controller.setPxPerSecond(100.0)
    controller.setSnapEnabled(False)
    assert controller.dragBegin(id_b) is True
    resolvido = controller.dragTo(5.05, "move")
    assert resolvido != pytest.approx(5.0), "o ima agiu com ele desligado"
    # Sem ima o tempo e o candidato alinhado ao frame (secao 12): 5,05 cai em
    # 5,0667 a 30 fps. Nada de "quase 5,0".
    assert resolvido == pytest.approx(quantize_time(5.05, FPS))
    assert resolvido > 5.0
    assert controller.property("snapIndicatorVisible") is False
    assert controller.dragCommit() is True
    assert _por_id(controller, "music")[id_b]["timelineStart"] == pytest.approx(
        quantize_time(5.05, FPS)
    )


def test_precisao_de_frame_desligada_deixa_o_tempo_cru(ctl):
    suite, controller, pid = ctl
    a = _audio(suite, pid, "a", 5.0)
    b = _audio(suite, pid, "b", 4.0)
    _add(controller, "music", a, 0.0)
    id_b = _add(controller, "music", b, 8.0)

    controller.setFrameAccuracy(False)
    controller.setSnapEnabled(False)
    controller.dragBegin(id_b)
    assert controller.dragTo(5.05, "move") == pytest.approx(5.05)
    controller.dragCommit()
    assert _por_id(controller, "music")[id_b]["timelineStart"] == pytest.approx(5.05)


def test_mover_na_v1_permite_vazio_entre_clipes(ctl):
    """O vazio na trilha principal e tempo real (secao 7)."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    assert _por_id(controller, "video")[id_b]["timelineStart"] == pytest.approx(5.0)

    assert controller.moveClip(id_b, 8.0) is True
    depois = _por_id(controller, "video")
    assert depois[id_a]["timelineStart"] == pytest.approx(0.0)
    assert depois[id_b]["timelineStart"] == pytest.approx(8.0)
    assert controller.property("duration") == pytest.approx(13.0)


def test_mover_entre_trilhas(ctl):
    suite, controller, pid = ctl
    a = _audio(suite, pid, "a", 5.0)
    clip_id = _add(controller, "voice", a, 0.0)
    assert controller.moveClipToTrack(clip_id, "music") is True
    assert len(_clips_of(controller, "voice")) == 0
    assert len(_clips_of(controller, "music")) == 1
    # Trilha incompativel (categoria de midia): o nucleo recusa a mudanca
    # de audio->texto pela faixa, nao por "faltar texto".
    motivo = _recusa(controller, lambda: controller.moveClipToTrack(clip_id, "text"))
    assert "nao aceita" in motivo


def test_mover_sem_ima_e_com_ima_gravam_o_mesmo_tipo_de_passo(ctl):
    """A operacao nao depende do ima: os dois caminhos criam UM passo."""
    suite, controller, pid = ctl
    a = _audio(suite, pid, "a", 5.0)
    id_a = _add(controller, "music", a, 0.0)

    controller.setSnapEnabled(True)
    assert controller.moveClipSnapped(id_a, 2.0) is True
    assert _desfaz(controller).get("label") == "Mover clipe"
    assert _por_id(controller, "music")[id_a]["timelineStart"] == pytest.approx(0.0)

    controller.setSnapEnabled(False)
    assert controller.moveClipSnapped(id_a, 2.0) is True
    assert _por_id(controller, "music")[id_a]["timelineStart"] == pytest.approx(2.0)


# ======================================================================
# Secao 8 — corte
# ======================================================================


def test_secao_8_corte_mantem_fonte_e_propriedades(ctl):
    """Clipe 0->8 cortado em 3,5 s vira 0->3,5 e 3,5->8, mesma fonte."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 8.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.setClipVolume(clip_id, 0.5)

    assert controller.splitClip(clip_id, 3.5) is True
    clipes = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert len(clipes) == 2
    cabeca, cauda = clipes
    assert cabeca["timelineStart"] == pytest.approx(0.0)
    assert cabeca["timelineEnd"] == pytest.approx(3.5)
    assert cauda["timelineStart"] == pytest.approx(3.5)
    assert cauda["timelineEnd"] == pytest.approx(8.0)
    # Mesmo arquivo, janelas continuas, nenhum frame perdido nem repetido.
    assert cabeca["assetId"] == cauda["assetId"] == v
    assert cabeca["sourceStart"] == pytest.approx(0.0)
    assert cabeca["sourceEnd"] == pytest.approx(3.5)
    assert cauda["sourceStart"] == pytest.approx(3.5)
    assert cauda["sourceEnd"] == pytest.approx(8.0)
    # Volume e propriedades pertinentes seguem nos dois lados.
    assert cabeca["volume"] == pytest.approx(0.5)
    assert cauda["volume"] == pytest.approx(0.5)


def test_corte_funciona_com_ima_ligado_e_desligado(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 8.0)
    for ligado in (True, False):
        controller.setSnapEnabled(ligado)
        clip_id = _add(controller, "video", v, 0.0)
        assert controller.splitClip(clip_id, 4.0) is True
        clipes = _clips_of(controller, "video")
        assert len(clipes) == 2, f"o corte falhou com o ima ligado={ligado}"
        for clip in clipes:
            assert controller.deleteClip(clip["clipId"]) is True


def test_corte_no_meio_do_clipe_com_playhead(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 8.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.selectClip(clip_id)
    controller.setPlayhead(3.5)
    assert controller.splitSelectedAtPlayhead() is True
    assert len(_clips_of(controller, "video")) == 2


def test_dividir_tudo_sob_o_playhead(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    _add(controller, "video", v, 0.0)
    _add(controller, "voice", _audio(suite, pid, "a", 10.0), 0.0)
    controller.setPlayhead(4.0)
    assert controller.splitAllAtPlayhead() is True
    assert len(_clips_of(controller, "video")) == 2
    assert len(_clips_of(controller, "voice")) == 2


def test_corte_fora_do_clipe_e_recusado_com_motivo(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 8.0)
    clip_id = _add(controller, "video", v, 0.0)
    motivo = _recusa(controller, lambda: controller.splitClip(clip_id, 0.0))
    assert "INVALID_SPLIT_POINT" in motivo


# ======================================================================
# Secao 9 — aparar
# ======================================================================


def test_aparar_a_borda_direita_encurta_a_fonte(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)

    controller.dragBegin(clip_id)
    controller.dragTo(6.0, "end")
    assert controller.dragCommit() is True

    clip = _por_id(controller, "video")[clip_id]
    assert clip["timelineStart"] == pytest.approx(0.0)
    assert clip["sourceStart"] == pytest.approx(0.0)
    assert clip["sourceEnd"] == pytest.approx(6.0)
    assert clip["timelineEnd"] == pytest.approx(6.0)


def test_aparar_a_borda_esquerda_mexe_em_start_e_source_in(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)

    controller.dragBegin(clip_id)
    controller.dragTo(2.0, "start")
    assert controller.dragCommit() is True

    clip = _por_id(controller, "video")[clip_id]
    assert clip["timelineStart"] == pytest.approx(2.0)
    assert clip["sourceStart"] == pytest.approx(2.0)
    assert clip["sourceEnd"] == pytest.approx(10.0)
    assert clip["timelineEnd"] == pytest.approx(10.0)


def test_aparar_nao_passa_da_duracao_da_fonte(ctl):
    """A borda direita nao pode inventar 3 s de video que nao existem."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)

    controller.dragBegin(clip_id)
    controller.dragTo(99.0, "end")
    assert controller.dragCommit() is True
    clip = _por_id(controller, "video")[clip_id]
    assert clip["sourceEnd"] == pytest.approx(10.0)
    assert clip["timelineEnd"] == pytest.approx(10.0)


def test_aparar_com_ima_encaixa_na_borda_do_vizinho(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    assert _por_id(controller, "video")[id_b]["timelineStart"] == pytest.approx(10.0)

    controller.setPxPerSecond(100.0)
    controller.dragBegin(id_a)
    resolvido = controller.dragTo(9.97, "end")
    assert resolvido == pytest.approx(10.0)
    assert controller.dragCommit() is True
    # Encostou: o fim de A encontra o inicio de B sem sobra.
    depois = _por_id(controller, "video")
    assert depois[id_a]["timelineEnd"] == pytest.approx(10.0)
    assert depois[id_b]["timelineStart"] == pytest.approx(10.0)


def test_aparar_com_ima_desligado_continua_funcionando(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.setSnapEnabled(False)
    controller.dragBegin(clip_id)
    controller.dragTo(4.0, "end")
    assert controller.dragCommit() is True
    assert _por_id(controller, "video")[clip_id]["timelineEnd"] == pytest.approx(4.0)


def test_aparar_texto_ajusta_duracao(ctl):
    suite, controller, pid = ctl
    assert controller.addTextClip("T", 0.0, 6.0) is True
    clip_id = _clips_of(controller, "text")[0]["clipId"]
    assert controller.trimClip(clip_id, 0.0, 4.0) is True
    assert _clips_of(controller, "text")[0]["duration"] == pytest.approx(4.0)


@pytest.mark.parametrize("track", ["video", "overlay"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("edge,target,ss,se,head,span", [
    ("start", 2, 4, 8, 1, 3.5),
    ("start", 3, 5.5, 8, 2, 2.5),
    ("end", 4, 2, 6.5, 0, 3),
])
def test_trim_gesture_ramp_reverse_curves_history(ctl, track, reverse, edge, target, ss, se, head, span):
    from editor_suite import ClipPatch
    from editor_core.keyframes import value_at
    suite, controller, pid = ctl
    aid = _video(suite, pid, "ramp", 10)
    cid = _add(controller, track, aid, 1)
    follower = _add(controller, track, aid, 12)
    p = suite.get_project(pid)
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p["revision"], sourceStart=2, sourceEnd=8,
        reverse=reverse, speedRamp=[{"t": 0, "speed": 2}, {"t": 1.5, "speed": 1}],
        keyframes={"opacity": [{"t": 0, "v": .2, "type": "ease-in-out"},
                              {"t": 2, "v": .8, "type": "auto-bezier"}, {"t": 4.5, "v": .1}],
                   "volume": [{"t": 0, "v": .3}, {"t": 4.5, "v": .9}]}))
    controller.setProjectId(pid)
    controller.refresh()
    controller.setSnapEnabled(False)
    before = suite.get_edit_state(pid)
    original = next(c for c in before["clips"] if c["clipId"] == cid)
    history = controller.historyIndex
    assert controller.dragBegin(cid)
    controller.dragTo(target, edge)
    assert controller.dragCommit()
    after = suite.get_edit_state(pid)
    clip = next(c for c in after["clips"] if c["clipId"] == cid)
    if reverse:
        ss, se = 10-se, 10-ss  # espelho independente da fonte [2,8]
    assert (clip["sourceStart"], clip["sourceEnd"]) == pytest.approx((ss, se))
    assert _por_id(controller, track)[cid]["outputDuration"] == pytest.approx(span)
    assert clip["timelineStart"] == (target if edge == "start" else 1)
    assert next(c for c in after["clips"] if c["clipId"] == follower)["timelineStart"] == 12
    assert clip["retimeAudioMuted"] is True
    assert after["revision"] == before["revision"]+1
    assert controller.historyIndex == history+1
    for prop in (("opacity", "volume") if track == "overlay" else ("volume",)):
        for i in range(41):
            t = i*span/40
            assert value_at(clip["keyframes"][prop], t) == pytest.approx(
                value_at(original["keyframes"][prop], head+t), abs=2e-6)
    assert controller.undoLast()["ok"]
    assert suite.get_edit_state(pid)["sequenceState"] == before["sequenceState"]
    assert controller.redoLast()["ok"]
    assert suite.get_edit_state(pid)["sequenceState"] == after["sequenceState"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("edge,target,ss,se,start,end", [
    ("start", 0, 0, 8, 0, 5.5),
    ("end", 99, 2, 10, 1, 7.5),
])
def test_trim_gesture_extension_ramp_stops_at_source_handles(ctl, reverse, edge, target, ss, se, start, end):
    from editor_suite import ClipPatch
    suite, controller, pid = ctl
    cid = _add(controller, "video", _video(suite, pid, "handles", 10), 1)
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)["revision"],
        sourceStart=2, sourceEnd=8, reverse=reverse,
        speedRamp=[{"t": 0, "speed": 2}, {"t": 1.5, "speed": 1}]))
    controller.setProjectId(pid)
    controller.refresh()
    assert controller.commitTrim(cid, edge, target)
    clip = _por_id(controller, "video")[cid]
    if reverse:
        ss, se = 10-se, 10-ss
    assert (clip["sourceStart"], clip["sourceEnd"]) == pytest.approx((ss, se))
    assert (clip["timelineStart"], clip["timelineEnd"]) == pytest.approx((start, end))


def test_trim_freeze_keeps_anchor_and_can_extend_hold_past_source(ctl):
    from editor_suite import ClipPatch
    suite, controller, pid = ctl
    cid = _add(controller, "video", _video(suite, pid, "freeze", 10), 1)
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)["revision"],
        sourceStart=2, sourceEnd=8, freeze=True, speed=2))
    controller.setProjectId(pid)
    controller.refresh()
    assert controller.commitTrim(cid, "start", 3)
    clip = _por_id(controller, "video")[cid]
    assert (clip["sourceStart"], clip["sourceEnd"], clip["timelineEnd"]) == (2, 6, 7)
    assert controller.commitTrim(cid, "end", 20)
    clip = _por_id(controller, "video")[cid]
    assert (clip["sourceStart"], clip["sourceEnd"], clip["outputDuration"]) == (2, 19, 17)
    assert controller.undoLast()["ok"]
    assert _por_id(controller, "video")[cid]["timelineEnd"] == 7


def test_trim_normal_respects_track_lock_and_invalid_edge(ctl):
    from editor_suite import TrackPatch
    suite, controller, pid = ctl
    cid = _add(controller, "video", _video(suite, pid, "locked", 10), 0)
    suite.patch_track(pid, "video", TrackPatch(expectedRevision=suite.get_project(pid)["revision"], locked=True))
    controller.setProjectId(pid)
    controller.refresh()
    before = suite.get_edit_state(pid)
    _recusa(controller, lambda: controller.commitTrim(cid, "end", 5))
    _recusa(controller, lambda: controller.commitTrim(cid, "invalid", 5))
    assert suite.get_edit_state(pid) == before


@pytest.mark.parametrize("reverse", [False, True])
def test_trim_nested_gesture_uses_child_timeline_and_reopens(ctl, reverse):
    from editor_suite import ClipPatch, SequenceNest
    suite, controller, pid = ctl
    original = _add(controller, "video", _video(suite, pid, "child", 8), 0)
    p = suite.patch_clip(pid, original, ClipPatch(expectedRevision=suite.get_project(pid)["revision"], speed=2))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"], clipIds=[original]))
    cid = p["clips"][0]["clipId"]
    p = suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p["revision"], sourceStart=.5, sourceEnd=3.5,
        reverse=reverse, speedRamp=[{"t": 0, "speed": 1}, {"t": .5, "speed": 2}]))
    controller.setProjectId(pid)
    controller.refresh()
    errors = []
    controller.errorOccurred.connect(errors.append)
    assert controller.commitTrim(cid, "start", 1), errors
    after = suite.get_edit_state(pid)
    parent = after["clips"][0]
    assert (parent["sourceStart"], parent["sourceEnd"]) == ((.5, 2) if reverse else (2, 3.5))
    assert parent["timelineStart"] == 1
    assert _por_id(controller, "video")[cid]["outputDuration"] == pytest.approx(.75)
    expanded = suite.expand_nested_sequences(suite._load_project(pid))["clips"][0]
    assert (expanded["sourceStart"], expanded["sourceEnd"]) == ((1, 4) if reverse else (4, 7))
    assert expanded["reverse"] == reverse
    controller.setProjectId("")
    controller.setProjectId(pid)
    controller.refresh()
    assert suite.get_edit_state(pid)["sequenceState"] == after["sequenceState"]
    assert controller.undoLast()["ok"]
    assert suite.get_project(pid)["clips"][0]["sourceStart"] == .5


def test_trim_extension_consumes_ramp_knot_beyond_original_end(ctl):
    from editor_suite import ClipPatch
    suite, controller, pid = ctl
    cid = _add(controller, "video", _video(suite, pid, "later_knot", 10), 1)
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=suite.get_project(pid)["revision"],
        sourceStart=2, sourceEnd=4, speedRamp=[{"t": 0, "speed": 1}, {"t": 3, "speed": 2}]))
    controller.setProjectId(pid)
    controller.refresh()
    assert controller.commitTrim(cid, "end", 99)
    clip = _por_id(controller, "video")[cid]
    assert (clip["sourceStart"], clip["sourceEnd"], clip["timelineEnd"]) == (2, 10, 6.5)


# ======================================================================
# Secoes 14 e 15 — excluir e ripple
# ======================================================================


def test_secao_14_delete_nao_desloca_o_resto(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    id_c = _add(controller, "video", v, 0.0)

    assert controller.deleteClip(id_b) is True
    depois = _por_id(controller, "video")
    assert set(depois) == {id_a, id_c}
    # O buraco FICA: C continua em 10 s.
    assert depois[id_c]["timelineStart"] == pytest.approx(10.0)
    assert controller.property("duration") == pytest.approx(15.0)


def test_secao_15_ripple_delete_fecha_o_buraco(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    id_c = _add(controller, "video", v, 0.0)

    assert controller.rippleDeleteClip(id_b) is True
    depois = _por_id(controller, "video")
    assert set(depois) == {id_a, id_c}
    assert depois[id_a]["timelineStart"] == pytest.approx(0.0)
    assert depois[id_c]["timelineStart"] == pytest.approx(5.0)


def test_ripple_delete_nao_mexe_nos_offsets_internos(ctl):
    """Ripple muda POSICAO; a janela da fonte continua a mesma (secao 15)."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    id_c = _add(controller, "video", v, 0.0)
    antes = _por_id(controller, "video")[id_c]

    assert controller.rippleDeleteClip(id_b) is True
    depois = _por_id(controller, "video")[id_c]
    assert depois["sourceStart"] == pytest.approx(antes["sourceStart"])
    assert depois["sourceEnd"] == pytest.approx(antes["sourceEnd"])
    assert depois["timelineStart"] == pytest.approx(5.0)


def test_ripple_delete_de_um_vazio(ctl):
    """[A][B][---gap---][C] -> ripple do gap -> [A][B][C]."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    id_c = _add(controller, "video", v, 0.0)
    assert controller.moveClip(id_c, 14.0) is True  # abre um vazio de 4 s (10->14)

    assert controller.rippleDeleteGapAt("video", 12.0) is True
    depois = _por_id(controller, "video")
    assert depois[id_a]["timelineStart"] == pytest.approx(0.0)
    assert depois[id_b]["timelineStart"] == pytest.approx(5.0)
    assert depois[id_c]["timelineStart"] == pytest.approx(10.0)


def test_ripple_delete_do_gap_sem_gap_recusa_com_motivo(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    _add(controller, "video", v, 0.0)
    motivo = _recusa(controller, lambda: controller.rippleDeleteGapAt("video", 2.0))
    assert "NO_GAP" in motivo


def test_ripple_delete_por_selecao(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    controller.selectClip(id_a)
    controller.toggleClipSelection(id_b)
    assert controller.property("selectionCount") == 2
    assert controller.rippleDeleteSelected() is True
    assert _clips_of(controller, "video") == []


# ======================================================================
# FASE D — insert, overwrite e join
# ======================================================================


def test_insert_empurra_o_que_estava_em_cima(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    b = _video(suite, pid, "b", 4.0)
    _add(controller, "video", v, 0.0)

    assert controller.insertAsset(b, "video", 5.0) is True
    clipes = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert len(clipes) == 3
    assert clipes[0]["timelineStart"] == pytest.approx(0.0)
    assert clipes[0]["timelineEnd"] == pytest.approx(5.0)
    assert clipes[1]["timelineStart"] == pytest.approx(5.0)
    assert clipes[1]["timelineEnd"] == pytest.approx(9.0)
    assert clipes[2]["timelineStart"] == pytest.approx(9.0)
    assert clipes[2]["timelineEnd"] == pytest.approx(14.0)
    # Nenhum frame inventado: a cauda continua a fonte de onde saiu.
    assert clipes[2]["sourceStart"] == pytest.approx(5.0)
    assert clipes[2]["sourceEnd"] == pytest.approx(10.0)


def test_overwrite_apara_o_que_colidir(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    b = _video(suite, pid, "b", 4.0)
    _add(controller, "video", v, 0.0)

    assert controller.overwriteAsset(b, "video", 3.0) is True
    clipes = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert len(clipes) == 3
    assert clipes[0]["timelineEnd"] == pytest.approx(3.0)
    assert clipes[1]["timelineStart"] == pytest.approx(3.0)
    assert clipes[1]["timelineEnd"] == pytest.approx(7.0)
    assert clipes[2]["timelineStart"] == pytest.approx(7.0)
    assert clipes[2]["timelineEnd"] == pytest.approx(10.0)


def test_overwrite_engole_o_clipe_inteiro(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    b = _video(suite, pid, "b", 10.0)
    _add(controller, "video", v, 0.0)
    assert controller.overwriteAsset(b, "video", 0.0) is True
    assert len(_clips_of(controller, "video")) == 1


def test_secao_10_encostar_nao_e_juntar(ctl):
    """Dois clipes encostados continuam dois clipes."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    b = _video(suite, pid, "b", 5.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", b, 0.0)
    controller.selectClip(id_a)
    controller.toggleClipSelection(id_b)
    # Arquivos diferentes: nao sao segmentos compativeis.
    motivo = _recusa(controller, controller.joinSelected)
    assert "JOIN_DIFFERENT_SOURCE" in motivo
    assert len(_clips_of(controller, "video")) == 2


def test_secao_10_join_real_restaura_o_trecho(ctl):
    """Corte em 5 s + Join = clipe unico de 0 a 10, sem renderizar de novo."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.splitClip(clip_id, 5.0) is True
    clipes = _clips_of(controller, "video")
    assert len(clipes) == 2

    controller.selectClip(clipes[0]["clipId"])
    controller.toggleClipSelection(clipes[1]["clipId"])
    assert controller.joinSelected() is True

    final = _clips_of(controller, "video")
    assert len(final) == 1
    assert final[0]["timelineStart"] == pytest.approx(0.0)
    assert final[0]["timelineEnd"] == pytest.approx(10.0)
    assert final[0]["sourceStart"] == pytest.approx(0.0)
    assert final[0]["sourceEnd"] == pytest.approx(10.0)


def test_join_recusa_trechos_descontinuos_no_arquivo(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)
    # A janela da fonte de B foi deslocada: nao sao vizinhos no arquivo.
    assert controller.trimClip(id_b, 2.0, 7.0) is True
    assert controller.moveClip(id_b, 5.0) is True
    controller.selectClip(id_a)
    controller.toggleClipSelection(id_b)
    motivo = _recusa(controller, controller.joinSelected)
    assert "JOIN_" in motivo


# ======================================================================
# Secao 18 — copiar, colar, duplicar
# ======================================================================


def test_copiar_colar_no_playhead(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.selectClip(clip_id)
    assert controller.copySelected() is True

    # O playhead nao passa do fim da sequencia (secao 11): colar "no fim" e
    # o caso util -- anexar depois do ultimo clipe.
    controller.setPlayhead(99.0)
    assert controller.property("playhead") == pytest.approx(5.0)
    assert controller.pasteAtPlayhead() is True
    clipes = _clips_of(controller, "video")
    assert len(clipes) == 2
    assert sorted(c["timelineStart"] for c in clipes) == pytest.approx([0.0, 5.0])


def test_duplicar_coloca_logo_depois(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.selectClip(clip_id)
    assert controller.duplicateSelected() is True
    clipes = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    assert len(clipes) == 2
    assert clipes[1]["timelineStart"] == pytest.approx(5.0)


def test_colar_sem_copia_recusa_com_motivo(ctl):
    suite, controller, pid = ctl
    _video(suite, pid, "v", 5.0)
    motivo = _recusa(controller, controller.pasteAtPlayhead)
    assert "transferencia" in motivo


# ======================================================================
# Secoes 16 e 18 — desfazer/refazer por operacao
# ======================================================================


def test_toda_operacao_entra_no_desfazer(ctl):
    """Cada operacao vira UM grupo com o proprio rotulo (secao 16).

    O teste desfaz tudo em ordem inversa e confere, grupo a grupo, que o
    rotulo e o que o usuario ve no menu e que o estado voltou ao de antes.
    """
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    a = _audio(suite, pid, "a", 10.0)

    passos = []

    def registra(nome, acao, conferir):
        assert acao() is True, nome
        passos.append((nome, conferir))

    clip_id = _add(controller, "video", v, 0.0)
    passos.append(("Adicionar a timeline", lambda: len(_clips_of(controller, "video")) == 0))

    registra("Mover clipe", lambda: controller.moveClip(clip_id, 3.0),
             lambda: _por_id(controller, "video")[clip_id]["timelineStart"] == pytest.approx(0.0))
    # `trimClip` e por JANELA DE FONTE: 0..6 deixa o clipe em 3..9 na timeline.
    registra("Aparar clipe", lambda: controller.trimClip(clip_id, 0.0, 6.0),
             lambda: _por_id(controller, "video")[clip_id]["timelineEnd"] == pytest.approx(13.0))
    registra("Dividir clipe", lambda: controller.splitClip(clip_id, 6.0),
             lambda: len(_clips_of(controller, "video")) == 1)
    registra("Volume do clipe", lambda: controller.setClipVolume(clip_id, 0.25),
             lambda: _por_id(controller, "video")[clip_id]["volume"] == pytest.approx(1.0))
    registra("Mudo do clipe", lambda: controller.toggleClipMuted(clip_id),
             lambda: _por_id(controller, "video")[clip_id]["muted"] is False)
    registra("Velocidade do clipe", lambda: controller.setClipSpeed(clip_id, 2.0),
             lambda: _por_id(controller, "video")[clip_id]["speed"] == pytest.approx(1.0))
    registra("Desvincular audio", lambda: controller.setAudioLinked(clip_id, False),
             lambda: _por_id(controller, "video")[clip_id]["audioLinked"] is True)

    # Abre um vazio e fecha: sao duas operacoes distintas (secao 15).
    cauda = next(c for c in _clips_of(controller, "video") if c["clipId"] != clip_id)
    registra("Mover clipe", lambda: controller.moveClip(cauda["clipId"], 8.0),
             lambda: _por_id(controller, "video")[cauda["clipId"]]["timelineStart"]
             == pytest.approx(6.0))
    registra("Fechar vazio", lambda: controller.rippleDeleteGapAt("video", 7.0),
             lambda: _por_id(controller, "video")[cauda["clipId"]]["timelineStart"]
             == pytest.approx(8.0))

    audio_id = _add(controller, "music", a, 0.0)
    passos.append(("Adicionar a timeline", lambda: len(_clips_of(controller, "music")) == 0))
    registra("Ripple delete", lambda: controller.rippleDeleteClip(audio_id),
             lambda: len(_clips_of(controller, "music")) == 1)
    registra("Adicionar marcador", lambda: controller.addMarkerAt(4.0),
             lambda: len(controller.property("markers")) == 0)
    registra("Regiao In/Out", lambda: controller.setRegionIn(),
             lambda: controller.property("region") == {})

    for nome, conferir in reversed(passos):
        grupo = _desfaz(controller)
        assert grupo.get("label") == nome, f"{nome}: veio {grupo.get('label')!r}"
        if conferir is not None:
            assert conferir(), f"o desfazer de {nome!r} nao restaurou o estado"


def test_refazer_devolve_a_operacao(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.splitClip(clip_id, 4.0) is True
    assert len(_clips_of(controller, "video")) == 2

    _desfaz(controller)
    assert len(_clips_of(controller, "video")) == 1

    assert controller.redoLast().get("ok") is True
    assert len(_clips_of(controller, "video")) == 2
    assert controller.canRedo() is False


def test_historico_sobrevive_a_operacao_com_ima(ctl):
    """O ima nao cria nem some com passos do desfazer."""
    suite, controller, pid = ctl
    a = _audio(suite, pid, "a", 5.0)
    id_a = _add(controller, "music", a, 0.0)

    controller.setSnapEnabled(True)
    controller.dragBegin(id_a)
    controller.dragTo(1.0, "move")
    controller.dragCommit()
    controller.dragBegin(id_a)
    controller.dragTo(2.0, "move")
    controller.dragCommit()

    assert controller.property("revision") > 0
    _desfaz(controller)
    assert _por_id(controller, "music")[id_a]["timelineStart"] == pytest.approx(1.0)
    _desfaz(controller)
    assert _por_id(controller, "music")[id_a]["timelineStart"] == pytest.approx(0.0)


# ======================================================================
# Secao 24 — painel de depuracao
# ======================================================================


def test_debug_mostra_o_que_a_timeline_esta_fazendo(ctl):
    """CLIP A 0-5 e CLIP B 8-12: arrastar B para 4,97 encaixa no FIM de A."""
    suite, controller, pid = ctl
    a = _audio(suite, pid, "a", 5.0)
    b = _audio(suite, pid, "b", 4.0)
    _add(controller, "music", a, 0.0)
    id_b = _add(controller, "music", b, 8.0)
    controller.setPxPerSecond(100.0)
    controller.setPlayhead(2.0)

    # O QML seleciona no `onPressed` antes de comecar o arrasto; o painel de
    # debug le a selecao, entao o teste faz o mesmo.
    controller.selectClip(id_b)
    controller.dragBegin(id_b)
    controller.dragTo(4.97, "move")
    estado = controller.debugState()
    for chave in (
        "mouseTime",
        "candidateTime",
        "resolvedTime",
        "snapEnabled",
        "snapTarget",
        "selectedClip",
        "clipStart",
        "clipEnd",
        "sourceIn",
        "sourceOut",
        "playheadTime",
        "zoom",
        "trackId",
    ):
        assert chave in estado, f"o painel de debug nao expoe {chave!r}"
    assert estado["mouseTime"] == pytest.approx(4.97)
    # O candidato ja vem alinhado ao frame (secao 12): 4,97 -> 4,9667 a 30 fps.
    assert estado["candidateTime"] == pytest.approx(quantize_time(4.97, FPS))
    assert estado["resolvedTime"] == pytest.approx(5.0)
    # O alvo e a BORDA do vizinho, nao o fim da sequencia (secao 4).
    assert estado["snapTarget"] == "clipEnd"
    assert estado["snapEnabled"] is True
    assert estado["zoom"] == pytest.approx(100.0)
    assert estado["trackId"] == "music"
    assert estado["clipStart"] == pytest.approx(8.0)
    assert estado["clipEnd"] == pytest.approx(12.0)
    assert estado["sourceIn"] == pytest.approx(0.0)
    assert estado["sourceOut"] == pytest.approx(4.0)
    assert estado["playheadTime"] == pytest.approx(2.0)
    assert estado["selectedClip"] == id_b
    controller.dragCommit()


# ======================================================================
# Secao 22 — A/V vinculado
# ======================================================================


def test_estado_linked_e_unlinked_e_explicito(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert _por_id(controller, "video")[clip_id]["audioLinked"] is True
    assert controller.toggleAudioLinked(clip_id) is True
    assert _por_id(controller, "video")[clip_id]["audioLinked"] is False
    assert controller.toggleAudioLinked(clip_id) is True
    assert _por_id(controller, "video")[clip_id]["audioLinked"] is True


def test_mover_video_nao_gera_deriva_no_audio(ctl):
    """O audio de um video mora no mesmo clipe: nao ha como separar (secao 22)."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.splitClip(clip_id, 3.0) is True
    clipes = sorted(_clips_of(controller, "video"), key=lambda c: c["timelineStart"])
    # Corte no mesmo instante para imagem e som: as duas metades se encostam.
    assert clipes[0]["timelineEnd"] == pytest.approx(clipes[1]["timelineStart"])


# ======================================================================
# Secao 13 — selecao no controlador
# ======================================================================


def test_selecao_multipla_e_primario(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    id_a = _add(controller, "video", v, 0.0)
    id_b = _add(controller, "video", v, 0.0)

    controller.selectClip(id_a)
    assert controller.property("selectedClipId") == id_a
    controller.toggleClipSelection(id_b)
    assert controller.property("selectionCount") == 2
    assert controller.property("selectedClipId") == id_b  # primario = ultimo
    controller.toggleClipSelection(id_b)
    assert controller.property("selectionCount") == 1
    controller.clearSelection()
    assert controller.property("selectionCount") == 0


def test_selecao_por_retangulo_no_controlador(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    _add(controller, "video", v, 0.0)
    _add(controller, "video", v, 0.0)
    controller.setPxPerSecond(60.0)
    # Retangulo cobrindo os 2 primeiros segundos da primeira pista.
    assert controller.selectInRect(92.0, 26.0, 92.0 + 120.0, 26.0 + 40.0, 92.0, 58.0) is True
    assert controller.property("selectionCount") == 1


def test_selecao_de_clipe_excluido_some_sozinha(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 5.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.selectClip(clip_id)
    assert controller.deleteClip(clip_id) is True
    assert controller.property("selectedClipId") == ""
    assert controller.property("selectionCount") == 0


def _inject_video_file(suite, project_id, apelido, duration, *, has_audio=True):
    """Asset de video COM arquivo no disco.

    O `_render_command` resolve o caminho real do arquivo, entao aqui -- e so
    aqui -- o teste precisa de bytes no disco. O conteudo nao importa: nada e
    executado, o teste compara o COMANDO montado.
    """
    asset_id = _asset_id(apelido)
    project_dir = suite.projects_root / project_id
    media = project_dir / "media"
    media.mkdir(parents=True, exist_ok=True)
    (media / f"{apelido}.mp4").write_bytes(b"\x00" * 64)
    path = project_dir / "project.json"
    project = json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {
            "assetId": asset_id,
            "kind": "video",
            "duration": duration,
            "name": f"{apelido}.mp4",
            "relativePath": f"media/{apelido}.mp4",
            "hasAudio": has_audio,
        }
    )
    path.write_text(json.dumps(project), encoding="utf-8")
    return asset_id


def _comando_de_exportacao(suite, pid, tmp_path):
    """Monta o comando do FFmpeg sem executar nada."""
    cmd, total = suite._render_command(
        suite.get_project(pid),
        tmp_path / "saida.mp4",
        profile="quality",
        encoder="cpu",
        work_dir=tmp_path,
    )
    return " ".join(cmd), total


def test_exportacao_respeita_o_vazio_da_v1(ctl, tmp_path):
    """O arquivo final tem o mesmo vazio que o usuario viu (secoes 7 e 23).

    O `concat` encosta os trechos: sem o preenchimento explicito, um clipe
    separado por 3 s apareceria colado no anterior no arquivo exportado.
    """
    suite, controller, pid = ctl
    a = _inject_video_file(suite, pid, "a", 10.0)
    b = _inject_video_file(suite, pid, "b", 4.0)
    id_a = _add(controller, "video", a, 0.0)
    assert controller.trimClip(id_a, 0.0, 5.0) is True
    id_b = _add(controller, "video", b, 8.0)
    assert _por_id(controller, "video")[id_b]["timelineStart"] == pytest.approx(8.0)

    comando, total = _comando_de_exportacao(suite, pid, tmp_path)
    assert "tpad" in comando and "color=black" in comando
    assert total == pytest.approx(12.0)  # 5 + 3 de vazio + 4


def test_exportacao_sem_vazio_nao_inventa_preto(ctl, tmp_path):
    suite, controller, pid = ctl
    a = _inject_video_file(suite, pid, "a", 5.0)
    b = _inject_video_file(suite, pid, "b", 4.0)
    _add(controller, "video", a, 0.0)
    _add(controller, "video", b, 0.0)

    comando, total = _comando_de_exportacao(suite, pid, tmp_path)
    assert "tpad" not in comando
    assert total == pytest.approx(9.0)


def test_exportacao_descarta_o_audio_desvinculado(ctl, tmp_path):
    """UNLINKED nao e so um rotulo na tela: o som sai do arquivo (secao 22)."""
    suite, controller, pid = ctl
    a = _inject_video_file(suite, pid, "a", 6.0)
    clip_id = _add(controller, "video", a, 0.0)

    comando, _total = _comando_de_exportacao(suite, pid, tmp_path)
    assert "[aout]" in comando, "o video tem som e ele deveria ser misturado"
    assert " -an" not in comando

    assert controller.setAudioLinked(clip_id, False) is True
    comando, _total = _comando_de_exportacao(suite, pid, tmp_path)
    assert " -an" in comando
    assert "[aout]" not in comando


# ======================================================================
# Secao 23 — nada de gambiarra: a edicao nao chama FFmpeg
# ======================================================================


# ----------------------------------------------------------------------
# mesa de audio (itens 58/59/60): ganho e pan por FAIXA
# ----------------------------------------------------------------------
def _track_of(controller, track_id):
    return next(t for t in controller.property("tracks") if t["trackId"] == track_id)


def test_mesa_de_audio_ganho_e_pan_da_faixa(ctl):
    """O fader escreve na FAIXA, e a faixa chega ao QML com o valor."""
    suite, controller, pid = ctl
    assert controller.setTrackVolume("music", 0.35) is True
    assert controller.setTrackPan("music", -0.8) is True
    track = _track_of(controller, "music")
    assert track["volume"] == pytest.approx(0.35)
    assert track["pan"] == pytest.approx(-0.8)
    # Persistiu no projeto, nao so na memoria do controller.
    gravado = next(
        t for t in suite.get_project(pid)["tracks"] if t["trackId"] == "music"
    )
    assert gravado["volume"] == pytest.approx(0.35)
    assert gravado["pan"] == pytest.approx(-0.8)


def test_mesa_de_audio_recusa_faixa_inexistente(ctl):
    suite, controller, pid = ctl
    erros = []
    controller.errorOccurred.connect(erros.append)
    # Volume/pan validos mas faixa fora do projeto: o erro vem do nucleo.
    assert controller.toggleTrackMuted("music:99") is False
    assert controller.toggleTrackSolo("music:99") is False
    assert len(erros) == 2


def test_mesa_de_audio_arrastar_o_fader_nao_vira_um_passo_por_passo(ctl):
    """Gesto continuo de 30 passos NAO pode virar 30 itens no historico.

    A garantia EXATA ("30 passos = UM item") e provada sem relogio de verdade
    em `tests/test_task_groups.py`, que injeta o relogio -- ali e
    deterministico. Aqui a prova e de INTEGRACAO, com o `fsync` real no meio:
    o que se exige e que o gesto COLAPSE e que desfazer o gesto inteiro
    devolva o valor de antes do arrasto.

    Nao se exige exatamente 1: a janela de gesto e de tempo, e sob contencao
    de disco (4 workers gravando ao mesmo tempo) um passo pode demorar mais
    que a janela. O proprio `TaskHistory` documenta que isso "degrada para o
    comportamento antigo, nunca para algo errado" -- entao o teste cobra o
    que o produto promete, nao o que o disco permite.
    """
    suite, controller, pid = ctl
    for passo in range(30):
        controller.setTrackVolume("music", 0.5 + passo * 0.01)
    assert _track_of(controller, "music")["volume"] == pytest.approx(0.79)
    rotulos = [item["label"] for item in controller.historyStack()]
    do_gesto = rotulos.count("Ganho da faixa")
    assert do_gesto <= 10, f"gesto de 30 passos fragmentou em {do_gesto} grupos"
    # Desfaz o GESTO INTEIRO -- todos os grupos dele -- e volta ao inicio.
    for _ in range(do_gesto):
        controller.undoLast()
    assert _track_of(controller, "music")["volume"] == pytest.approx(1.0)


def test_mesa_de_audio_mute_e_solo_sao_acoes_discretas(ctl):
    """Clique nao e gesto: cada um vira um passo proprio no desfazer."""
    suite, controller, pid = ctl
    assert controller.toggleTrackMuted("music") is True
    assert controller.toggleTrackSolo("music") is True
    track = _track_of(controller, "music")
    assert track["muted"] is True
    assert track["solo"] is True
    rotulos = [item["label"] for item in controller.historyStack()]
    assert rotulos.count("Mudo da faixa") == 1
    assert rotulos.count("Solo da faixa") == 1
    controller.undoLast()
    assert _track_of(controller, "music")["solo"] is False
    assert _track_of(controller, "music")["muted"] is True


def test_mesa_de_audio_valores_fora_da_faixa_nao_chegam_ao_nucleo(ctl):
    suite, controller, pid = ctl
    erros = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setTrackVolume("music", 99.0) is False
    assert controller.setTrackPan("music", -5.0) is False
    assert erros and all("entre" in e for e in erros)
    # Nada foi gravado.
    track = _track_of(controller, "music")
    assert track["volume"] == pytest.approx(1.0)
    assert track["pan"] == pytest.approx(0.0)


def test_mesa_de_audio_faixas_distintas_nao_se_fundem(ctl):
    """A chave do gesto leva o alvo: mexer em duas faixas sao dois passos."""
    suite, controller, pid = ctl
    controller.setTrackVolume("music", 0.6)
    controller.setTrackVolume("voice", 0.4)
    rotulos = [item["label"] for item in controller.historyStack()]
    assert rotulos.count("Ganho da faixa") == 2
    controller.undoLast()
    assert _track_of(controller, "voice")["volume"] == pytest.approx(1.0)
    assert _track_of(controller, "music")["volume"] == pytest.approx(0.6)


def test_modo_de_mescla_da_faixa(ctl):
    """Itens 42/74: o modo e gravado na faixa e chega ao QML."""
    suite, controller, pid = ctl
    # Primeira faixa do projeto recem-criado (sem depender do id fixo).
    alvo = controller.property("tracks")[0]["trackId"]
    assert controller.setTrackBlendMode(alvo, "color dodge") is True
    faixa = _track_of(controller, alvo)
    assert faixa["blendMode"] == "colordodge"
    gravado = next(
        t for t in suite.get_project(pid)["tracks"] if t["trackId"] == alvo
    )
    assert gravado["blendMode"] == "colordodge"


def test_modo_de_mescla_desconhecido_vira_normal(ctl):
    """Modo inventado nao derruba a edicao: cai para `normal`."""
    suite, controller, pid = ctl
    alvo = controller.property("tracks")[0]["trackId"]
    assert controller.setTrackBlendMode(alvo, "naoexiste") is True
    assert _track_of(controller, alvo)["blendMode"] == "normal"


def test_editar_nao_chama_ffmpeg(ctl, monkeypatch):
    """Arrastar, cortar e aparar trabalham com METADADOS."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "v", 10.0)
    clip_id = _add(controller, "video", v, 0.0)

    chamadas: list = []
    original = suite.processes.__class__

    def espiao(*args, **kwargs):
        chamadas.append(args)
        raise AssertionError("a edicao chamou um processo externo")

    monkeypatch.setattr("subprocess.Popen", espiao)
    monkeypatch.setattr("subprocess.run", espiao)

    controller.setPxPerSecond(60.0)
    controller.dragBegin(clip_id)
    controller.dragTo(2.0, "move")
    controller.dragCommit()
    controller.splitClip(clip_id, 4.0)
    controller.selectClip(clip_id)
    controller.trimClip(clip_id, 0.0, 3.0)
    # Fechar um vazio tambem e metadado: so posicoes mudam.
    cauda = next(c for c in _clips_of(controller, "video") if c["clipId"] != clip_id)
    assert controller.moveClip(cauda["clipId"], 9.0) is True
    assert controller.rippleDeleteGapAt("video", 6.0) is True

    assert chamadas == []
    assert original is suite.processes.__class__


# ----------------------------------------------------------------------
# pilha de efeitos (itens 77/79)
# ----------------------------------------------------------------------
def _clip_por_id(controller, clip_id):
    for faixa in controller.property("tracks"):
        for c in faixa["clips"]:
            if c["clipId"] == clip_id:
                return c
    raise AssertionError(f"clipe {clip_id} nao esta na timeline")


def _clip(controller, track="video"):
    return _clips_of(controller, track)[0]


def test_pilha_de_efeitos_adiciona_no_topo(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipef01", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.addEffect(clip_id, "brightness", 0.2) is True
    assert controller.addEffect(clip_id, "blur", 1.5) is True
    pilha = controller.effectStack(clip_id)
    assert [e["type"] for e in pilha] == ["brightness", "blur"]
    # Cada efeito tem id proprio: e o que permite desligar um sem mexer no outro.
    assert pilha[0]["id"] != pilha[1]["id"]


def test_desligar_nao_e_remover(ctl):
    """O valor continua no modelo quando o efeito e desligado."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipef02", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addEffect(clip_id, "brightness", 0.42)
    eid = controller.effectStack(clip_id)[0]["id"]
    assert controller.setEffectEnabled(clip_id, eid, False) is True
    efeito = controller.effectStack(clip_id)[0]
    assert efeito["enabled"] is False
    assert efeito["value"] == pytest.approx(0.42), "desligar apagou o valor"
    # Religar devolve o mesmo valor.
    controller.setEffectEnabled(clip_id, eid, True)
    assert controller.effectStack(clip_id)[0]["value"] == pytest.approx(0.42)


def test_arrastar_o_slider_do_efeito_nao_vira_um_passo_por_passo(ctl):
    """20 passos do slider de efeito tem de colapsar no historico.

    Mesma logica do fader da mesa de audio: a garantia exata esta em
    `tests/test_task_groups.py` com relogio injetado; aqui se prova que o
    gesto nao vira um CTRL+Z por passo e que desfaze-lo inteiro volta ao
    valor de quando o arrasto comecou.
    """
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipef03", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    # 0.1 e nao 0.0: efeito ligado e neutro e descartado pelo nucleo.
    controller.addEffect(clip_id, "brightness", 0.1)
    eid = controller.effectStack(clip_id)[0]["id"]
    token = controller.beginParameterGesture(f"effect:{clip_id}:{eid}")
    for passo in range(20):
        controller.setEffectValue(clip_id, eid, 0.1 + 0.01 * passo)
    controller.endParameterGesture(token)
    rotulos = [i["label"] for i in controller.historyStack()]
    do_gesto = rotulos.count("Valor do efeito")
    assert do_gesto == 1, f"gesto de 20 passos fragmentou em {do_gesto} grupos"
    # Desfaz o GESTO INTEIRO: volta ao valor de quando o arrasto comecou.
    for _ in range(do_gesto):
        controller.undoLast()
    assert controller.effectStack(clip_id)[0]["value"] == pytest.approx(0.1)


def test_reordenar_muda_a_ordem_da_pilha(ctl):
    """A ordem importa: blur antes de brightness nao e o mesmo resultado."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipef04", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addEffect(clip_id, "brightness", 0.1)
    controller.addEffect(clip_id, "blur", 1.0)
    pilha = controller.effectStack(clip_id)
    assert [e["type"] for e in pilha] == ["brightness", "blur"]
    assert controller.moveEffect(clip_id, pilha[1]["id"], -1) is True
    assert [e["type"] for e in controller.effectStack(clip_id)] == ["blur", "brightness"]


def test_mover_efeito_da_ponta_devolve_false_sem_erro(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipef05", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addEffect(clip_id, "brightness", 0.1)
    eid = controller.effectStack(clip_id)[0]["id"]
    erros = []
    controller.errorOccurred.connect(erros.append)
    # So existe um efeito: nao ha para onde ir, e isso nao e erro de usuario.
    assert controller.moveEffect(clip_id, eid, -1) is False
    assert erros == []


def test_remover_efeito_tira_da_pilha(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipef06", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addEffect(clip_id, "brightness", 0.1)
    controller.addEffect(clip_id, "blur", 1.0)
    alvo = controller.effectStack(clip_id)[0]["id"]
    assert controller.removeEffect(clip_id, alvo) is True
    assert [e["type"] for e in controller.effectStack(clip_id)] == ["blur"]


def test_limite_de_efeitos_por_clipe(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipef07", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    # Valores NAO neutros: um efeito ligado e neutro e descartado pelo nucleo
    # (nao muda o pixel), entao comecar em 0.0 nao encheria a pilha.
    for i in range(MAX_EFFECTS):
        assert controller.addEffect(clip_id, "brightness", 0.01 * (i + 1)) is True
    erros = []
    controller.errorOccurred.connect(erros.append)
    assert controller.addEffect(clip_id, "blur", 1.0) is False
    assert erros and "Limite" in erros[0]


# ----------------------------------------------------------------------
# registro de efeitos pela ponte (item 43)
# ----------------------------------------------------------------------
def test_catalogo_de_efeitos_chega_ao_qml(ctl):
    suite, controller, pid = ctl
    catalogo = controller.property("effectCatalog")
    categorias = controller.property("effectCategories")
    assert len(catalogo) == 64
    assert len(categorias) == 13
    # Cada ficha tem o que a interface precisa para montar o slider.
    for item in catalogo:
        assert item["id"] and item["label"] and item["category"]
        assert isinstance(item["estrutural"], bool)
        for parametro in item["params"]:
            assert parametro["key"] and parametro["label"]
            assert parametro["min"] < parametro["max"]
    for item in categorias:
        assert item["id"] and item["effectIds"]


def test_toda_propriedade_de_lista_do_controlador_devolve_lista(ctl):
    """Guarda da classe de defeito, nao de um caso.

    `effectCategories` era `QVariantList` alimentada por um dict: o Shiboken
    falhava a conversao, escrevia um aviso no stderr e o QML recebia lista
    VAZIA -- nada na tela dizia que havia algo errado. Aqui toda declaracao
    de propriedade do controlador e confrontada com o que o getter devolve.
    """
    suite, controller, pid = ctl
    fonte = Path(inspect.getsourcefile(TimelineController)).read_text(encoding="utf-8")
    pares = re.findall(
        r'Property\("(QVariantList|QVariantMap)",\s*(_get_\w+)', fonte
    )
    assert len(pares) >= 7, f"a varredura achou poucas propriedades: {pares}"
    esperado = {"QVariantList": list, "QVariantMap": dict}
    for tipo, getter in pares:
        assert hasattr(controller, getter), f"{getter} nao existe no controlador"
        valor = getattr(controller, getter)()
        assert isinstance(valor, esperado[tipo]), (
            f"{getter} esta declarado {tipo} mas devolve {type(valor).__name__}: "
            "a conversao falha em silencio e o QML recebe vazio"
        )


def test_efeito_do_registro_entra_na_pilha_com_os_parametros_padrao(ctl):
    """Sem os padroes preenchidos os sliders nasceriam sem valor."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipreg01", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.addRegistryEffect(clip_id, "pixelate") is True
    efeito = controller.effectStack(clip_id)[0]
    assert efeito["type"] == "pixelate"
    assert "value" not in efeito, "efeito do registro tem parametros, nao valor unico"
    padroes = {p.key: p.padrao for p in EFFECTS["pixelate"].params}
    assert efeito["params"] == pytest.approx(padroes)


def test_efeito_desconhecido_e_recusado_com_mensagem(ctl):
    """Antes a string era gravada e o render a descartava calada."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipreg02", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.addEffect(clip_id, "efeito_inventado", 1.0) is False
    assert controller.effectStack(clip_id) == []
    assert any("desconhecido" in e for e in erros), erros


def test_nada_entra_depois_de_um_efeito_estrutural(ctl):
    """Efeito estrutural muda a contagem de quadros: tem de ser o ultimo."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipreg03", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.addRegistryEffect(clip_id, "speed") is True
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.addEffect(clip_id, "brightness", 0.2) is False
    assert [e["type"] for e in controller.effectStack(clip_id)] == ["speed"]
    assert any("ultimo efeito" in e for e in erros), erros


def test_parametro_do_efeito_do_registro_muda_e_fica_no_limite(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipreg04", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    eid = controller.effectStack(clip_id)[0]["id"]
    assert controller.setEffectParam(clip_id, eid, "size", 24.0) is True
    assert controller.effectStack(clip_id)[0]["params"]["size"] == pytest.approx(24.0)
    # Fora da faixa: preso no limite do registro, nao recusado.
    assert controller.setEffectParam(clip_id, eid, "size", 9999.0) is True
    limite = next(p for p in EFFECTS["pixelate"].params if p.key == "size")
    assert controller.effectStack(clip_id)[0]["params"]["size"] == pytest.approx(
        limite.maximo
    )
    assert controller.setEffectParam(clip_id, eid, "size", -50.0) is True
    assert controller.effectStack(clip_id)[0]["params"]["size"] == pytest.approx(
        limite.minimo
    )


def test_parametro_em_efeito_de_valor_unico_avisa(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipreg05", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addEffect(clip_id, "brightness", 0.2)
    eid = controller.effectStack(clip_id)[0]["id"]
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setEffectParam(clip_id, eid, "size", 12.0) is False
    assert any("valor so" in e for e in erros), erros


def test_parametro_de_efeito_inexistente_avisa(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipreg06", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setEffectParam(clip_id, "nao-existe", "size", 12.0) is False
    assert any("nao encontrado" in e for e in erros), erros


def test_arrastar_parametro_do_efeito_nao_vira_um_passo_por_passo(ctl):
    """20 passos do slider de parametro tem de colapsar no historico.

    A garantia exata da janela esta em `tests/test_task_groups.py` com relogio
    injetado; aqui se prova que o gesto nao vira um CTRL+Z por passo e que
    desfaze-lo inteiro volta ao valor de quando o arrasto comecou.
    """
    suite, controller, pid = ctl
    v = _video(suite, pid, "clipreg07", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    eid = controller.effectStack(clip_id)[0]["id"]
    for passo in range(20):
        controller.setEffectParam(clip_id, eid, "size", 10.0 + passo)
    assert controller.effectStack(clip_id)[0]["params"]["size"] == pytest.approx(29.0)
    rotulos = [i["label"] for i in controller.historyStack()]
    do_gesto = rotulos.count("Valor do efeito")
    assert do_gesto <= 7, f"gesto de 20 passos fragmentou em {do_gesto} grupos"
    for _ in range(do_gesto):
        controller.undoLast()
    padrao = next(p for p in EFFECTS["pixelate"].params if p.key == "size").padrao
    assert controller.effectStack(clip_id)[0]["params"]["size"] == pytest.approx(padrao)


# ----------------------------------------------------------------------
# audio: catalogo e cadeia do clipe pela ponte (item 61)
# ----------------------------------------------------------------------
def test_o_catalogo_de_audio_chega_ao_qml(ctl):
    """Os dezoito efeitos e as sete categorias, pela ponte."""
    suite, controller, pid = ctl
    catalogo = controller.property("audioEffectCatalog")
    assert len(catalogo) == 18, [i["id"] for i in catalogo]
    for item in catalogo:
        assert item["id"] and item["label"] and item["category"]
        assert item["params"], item["id"]
        for parametro in item["params"]:
            assert set(parametro) == {"key", "label", "min", "max", "default", "unit"}
    categorias = controller.property("audioEffectCategories")
    assert isinstance(categorias, list) and len(categorias) == 7
    for categoria in categorias:
        assert isinstance(categoria["effectIds"], list) and categoria["effectIds"]


def test_o_catalogo_de_audio_nao_e_o_de_video(ctl):
    """Contra-prova: os dois catalogos existem e sao diferentes."""
    suite, controller, pid = ctl
    video = {i["id"] for i in controller.property("effectCatalog")}
    audio = {i["id"] for i in controller.property("audioEffectCatalog")}
    assert len(audio) == 18
    assert not (video & audio), video & audio


def test_adicionar_efeito_de_audio_preenche_os_padroes(ctl):
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00001", 6.0), 0.0)
    assert controller.addAudioEffect(clip_id, "compressor") is True
    cadeia = controller.audioEffectStack(clip_id)
    assert [e["type"] for e in cadeia] == ["compressor"]
    assert cadeia[0]["params"]["razao"] == 3
    assert cadeia[0]["enabled"] is True
    assert cadeia[0]["id"], "sem id os controles nao acham o efeito"


def test_efeito_de_audio_desconhecido_e_recusado_com_mensagem(ctl):
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00002", 6.0), 0.0)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.addAudioEffect(clip_id, "reverb_de_catedral") is False
    assert any("desconhecido" in e for e in erros), erros
    assert controller.audioEffectStack(clip_id) == []


def test_a_cadeia_de_audio_respeita_o_teto(ctl):
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00003", 6.0), 0.0)
    for _ in range(MAX_AUDIO_EFFECTS):
        assert controller.addAudioEffect(clip_id, "limiter") is True
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.addAudioEffect(clip_id, "limiter") is False
    assert any("Limite" in e for e in erros), erros


def test_parametro_da_cadeia_de_audio_fica_no_limite(ctl):
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00004", 6.0), 0.0)
    controller.addAudioEffect(clip_id, "parametric_eq")
    eid = controller.audioEffectStack(clip_id)[0]["id"]
    controller.setAudioEffectParam(clip_id, eid, "ganho", 900)
    assert controller.audioEffectStack(clip_id)[0]["params"]["ganho"] == 24
    controller.setAudioEffectParam(clip_id, eid, "ganho", -900)
    assert controller.audioEffectStack(clip_id)[0]["params"]["ganho"] == -24


def test_parametro_de_audio_inexistente_avisa(ctl):
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00005", 6.0), 0.0)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setAudioEffectParam(clip_id, "nao_existe", "ganho", 1.0) is False
    assert erros, "falhou calado"


def test_desligar_efeito_de_audio_nao_remove(ctl):
    """O valor tem de continuar la: o usuario religa e esta tudo."""
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00006", 6.0), 0.0)
    controller.addAudioEffect(clip_id, "loudness")
    eid = controller.audioEffectStack(clip_id)[0]["id"]
    controller.setAudioEffectParam(clip_id, eid, "lufs", -20.0)
    assert controller.setAudioEffectEnabled(clip_id, eid, False) is True
    cadeia = controller.audioEffectStack(clip_id)
    assert len(cadeia) == 1, "desligar removeu"
    assert cadeia[0]["enabled"] is False
    assert cadeia[0]["params"]["lufs"] == pytest.approx(-20.0)
    controller.setAudioEffectEnabled(clip_id, eid, True)
    assert controller.audioEffectStack(clip_id)[0]["enabled"] is True


def test_reordenar_a_cadeia_de_audio(ctl):
    """A ordem muda o resultado: limitador depois do compressor, nao antes."""
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00007", 6.0), 0.0)
    controller.addAudioEffect(clip_id, "compressor")
    controller.addAudioEffect(clip_id, "limiter")
    primeiro = controller.audioEffectStack(clip_id)[0]["id"]
    assert controller.moveAudioEffect(clip_id, primeiro, 1) is True
    assert [e["type"] for e in controller.audioEffectStack(clip_id)] == [
        "limiter",
        "compressor",
    ]
    # Na ponta nao ha o que mover, e isso NAO e erro.
    assert controller.moveAudioEffect(clip_id, primeiro, 1) is False


def test_remover_e_limpar_a_cadeia_de_audio(ctl):
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00008", 6.0), 0.0)
    controller.addAudioEffect(clip_id, "compressor")
    controller.addAudioEffect(clip_id, "limiter")
    eid = controller.audioEffectStack(clip_id)[0]["id"]
    assert controller.removeAudioEffect(clip_id, eid) is True
    assert [e["type"] for e in controller.audioEffectStack(clip_id)] == ["limiter"]
    assert controller.clearAudioEffects(clip_id) is True
    assert controller.audioEffectStack(clip_id) == []


def test_a_cadeia_de_audio_atravessa_o_projeto(ctl):
    """Contra-prova do buraco que ja custou caro: a ponte lia vazio.

    O `_snapshot` monta o clipe com uma lista EXPLICITA de campos. Sem
    `audioEffects` nessa lista o nucleo guardava a cadeia, a interface lia
    vazio e o usuario achava que o efeito nao pegou -- sem erro nenhum.
    """
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00009", 6.0), 0.0)
    controller.addAudioEffect(clip_id, "high_pass")
    # Direto do projeto, sem passar pela projecao da ponte.
    guardado = next(
        c for c in suite.get_project(pid)["clips"] if c["clipId"] == clip_id
    )
    assert [e["type"] for e in guardado["audioEffects"]] == ["high_pass"]
    # E pela projecao da ponte (o caminho que estava quebrado).
    do_controlador = next(
        c
        for t in controller.property("tracks")
        for c in t["clips"]
        if c["clipId"] == clip_id
    )
    assert [e["type"] for e in do_controlador["audioEffects"]] == ["high_pass"]


def test_arrastar_parametro_de_audio_nao_vira_um_passo_por_passo(ctl):
    """20 passos do slider colapsam no historico, como nos efeitos de video."""
    suite, controller, pid = ctl
    clip_id = _add(controller, "video", _video(suite, pid, "aud00010", 6.0), 0.0)
    controller.addAudioEffect(clip_id, "parametric_eq")
    eid = controller.audioEffectStack(clip_id)[0]["id"]
    for passo in range(20):
        controller.setAudioEffectParam(clip_id, eid, "ganho", -6.0 + passo * 0.5)
    assert controller.audioEffectStack(clip_id)[0]["params"]["ganho"] == pytest.approx(3.5)
    rotulos = [i["label"] for i in controller.historyStack()]
    do_gesto = rotulos.count("Ajustar efeito de audio")
    assert do_gesto <= 7, f"gesto de 20 passos fragmentou em {do_gesto} grupos"


def test_o_navegador_traz_os_efeitos_de_audio(ctl):
    """O separador Audio Effects deixou de estar vazio (item 61)."""
    suite, controller, pid = ctl
    biblioteca = controller.property("browserLibrary")
    assert len(biblioteca["audioEffects"]) == 18
    for item in biblioteca["audioEffects"]:
        assert item["kind"] == "audioEffect", item
        assert item["sub"], item
        assert item["favorito"] is False


def test_a_estrela_de_um_efeito_de_audio_e_por_tipo(ctl):
    """A gaveta do favorito tem de ser a do AUDIO, nao a do video."""
    suite, controller, pid = ctl
    assert controller.toggleFavoriteAudioEffect("limiter") is True
    favoritos = suite.list_favorites()
    assert favoritos["audioEffect"] == ["limiter"], favoritos
    assert favoritos["effect"] == [], favoritos


def test_o_tipo_de_favorito_aceita_qualquer_caixa(ctl):
    """O store normalizava para minusculas e a lista tinha camelCase.

    Resultado: `audioEffect` era recusado como desconhecido e a estrela nao
    marcava nada, sem mensagem na tela.
    """
    suite, controller, pid = ctl
    from editor_core.favorites_store import tipo_canonico

    assert tipo_canonico("audioEffect") == "audioEffect"
    assert tipo_canonico("audioeffect") == "audioEffect"
    assert tipo_canonico("AUDIOEFFECT") == "audioEffect"
    assert tipo_canonico("Effect") == "effect"
    assert tipo_canonico("nao_existe") is None
    suite.toggle_favorite("AUDIOEFFECT", "limiter")
    assert suite.list_favorites()["audioEffect"] == ["limiter"]


def test_o_navegador_mostra_o_efeito_de_audio_favoritado(ctl):
    suite, controller, pid = ctl
    controller.toggleFavorite("audioEffect", "limiter")
    marcados = [
        item for item in controller.property("browserLibrary")["audioEffects"]
        if item["favorito"]
    ]
    assert [item["id"] for item in marcados] == ["limiter"]


def test_favorito_de_audio_que_sumiu_aparece_riscado(ctl):
    suite, controller, pid = ctl
    controller.toggleFavorite("audioEffect", "efeito_de_audio_que_sumiu")
    favoritos = controller.property("browserLibrary")["favorites"]
    assert len(favoritos) == 1
    assert favoritos[0]["aplicavel"] is False
    assert favoritos[0]["kind"] == "audioEffect"
    assert favoritos[0]["motivo"]


# ----------------------------------------------------------------------
# presets pela ponte (itens 45 e 82)
# ----------------------------------------------------------------------
def _biblioteca(controller):
    return controller.property("presetLibrary")


def _ficha(controller, preset_id):
    for item in _biblioteca(controller)["presets"]:
        if item["id"] == preset_id:
            return item
    raise AssertionError(f"preset {preset_id} nao esta na biblioteca")


def test_a_biblioteca_de_presets_chega_ao_qml(ctl):
    suite, controller, pid = ctl
    biblioteca = _biblioteca(controller)
    assert isinstance(biblioteca, dict), "a propriedade e QVariantMap"
    assert set(biblioteca) == {"presets", "kinds", "invalidos"}
    assert len(biblioteca["presets"]) == 21
    assert {k["id"] for k in biblioteca["kinds"]} == {
        "effect", "animation", "color", "audio",
    }
    for item in biblioteca["presets"]:
        assert item["id"] and item["label"] and item["kindLabel"]
        assert isinstance(item["builtin"], bool)


def test_o_preset_de_cor_diz_em_que_porta_bater(ctl):
    """A interface nao pode descobrir isso cortando string no QML."""
    suite, controller, pid = ctl
    for item in _biblioteca(controller)["presets"]:
        if item["kind"] == "color":
            assert item["gradePreset"], item["id"]
            assert not item["id"].startswith("cor_cor_")
        else:
            assert "gradePreset" not in item


def test_salvar_a_pilha_do_clipe_vira_preset_do_usuario(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre01", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    assert controller.savePresetFromClip(clip_id, "Meu pixelado") is True
    biblioteca = _biblioteca(controller)
    assert len(biblioteca["presets"]) == 22
    novo = next(p for p in biblioteca["presets"] if p["label"] == "Meu pixelado")
    assert novo["builtin"] is False
    assert [e["type"] for e in novo["campos"]["effects"]] == ["pixelate"]


def test_salvar_pilha_vazia_avisa(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre02", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    motivo = _recusa(controller, lambda: controller.savePresetFromClip(clip_id, "Nada"))
    assert "nada a salvar" in motivo


def test_salvar_preset_sem_nome_avisa(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre03", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    motivo = _recusa(controller, lambda: controller.savePresetFromClip(clip_id, "   "))
    assert "nome" in motivo


def test_nao_da_para_sombrear_um_preset_de_fabrica(ctl):
    """Salvar por cima trocaria o significado de um preset que o usuario conhece."""
    suite, controller, pid = ctl
    from editor_core.common import EditorSuiteError
    from editor_core.presets import preset_from_stack

    forjado = preset_from_stack(
        [{"type": "pixelate"}], label="Disfarcado", preset_id="pixelizar"
    )
    with pytest.raises(EditorSuiteError) as erro:
        suite.save_preset(forjado)
    assert "fabrica" in str(erro.value)
    assert len(_biblioteca(controller)["presets"]) == 21


def test_aplicar_preset_de_efeito_e_um_so_passo_no_desfazer(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre05", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.applyPresetToClip(clip_id, "pixelizar", "substituir") is True
    pilha = controller.effectStack(clip_id)
    assert [e["type"] for e in pilha] == ["pixelate"]
    assert pilha[0]["params"]["size"] == pytest.approx(32.0)
    rotulos = [i["label"] for i in controller.historyStack()]
    assert rotulos.count("Aplicar preset 'Pixelizar forte'") == 1
    _desfaz(controller)
    assert controller.effectStack(clip_id) == []


def test_aplicar_preset_acrescentando_soma_a_pilha(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre06", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addEffect(clip_id, "brightness", 0.1)
    assert controller.applyPresetToClip(clip_id, "pixelizar", "acrescentar") is True
    assert [e["type"] for e in controller.effectStack(clip_id)] == ["brightness", "pixelate"]


def test_substituir_troca_a_pilha_inteira(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre07", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addEffect(clip_id, "brightness", 0.1)
    controller.applyPresetToClip(clip_id, "pixelizar", "substituir")
    assert [e["type"] for e in controller.effectStack(clip_id)] == ["pixelate"]


def test_aplicar_preset_de_cor_no_clipe_e_recusado_com_motivo(ctl):
    """O preset de cor mexe na camada do PROJETO; aplicar no clipe seria mentir."""
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre08", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    motivo = _recusa(
        controller, lambda: controller.applyPresetToClip(clip_id, "cor_cinema", "substituir")
    )
    assert "painel de cor" in motivo


def test_aplicar_preset_de_animacao_escreve_a_sobreposicao(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre09", 6.0)
    clip_id = _add(controller, "overlay", v, 0.0)
    assert controller.applyPresetToClip(clip_id, "canto_inferior_direito", "substituir") is True
    clipe = _clip_por_id(controller, clip_id)
    assert clipe["overlayX"] == pytest.approx(1.0)
    assert clipe["overlayY"] == pytest.approx(1.0)
    assert clipe["overlayScale"] == pytest.approx(0.35)


def test_aplicar_preset_de_audio_muda_o_volume(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre10", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    assert controller.applyPresetToClip(clip_id, "audio_fundo", "substituir") is True
    assert _clip_por_id(controller, clip_id)["volume"] == pytest.approx(0.35)


def test_aplicar_preset_inexistente_avisa(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre11", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    motivo = _recusa(
        controller, lambda: controller.applyPresetToClip(clip_id, "nao_existe", "substituir")
    )
    assert "nao encontrado" in motivo


def test_modo_invalido_avisa_em_vez_de_escolher_por_conta_propria(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre12", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    motivo = _recusa(
        controller, lambda: controller.applyPresetToClip(clip_id, "pixelizar", "misturar")
    )
    assert "modo desconhecido" in motivo
    assert controller.effectStack(clip_id) == [], "mexeu na pilha mesmo com modo invalido"


def test_apagar_preset_do_usuario(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre13", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    controller.savePresetFromClip(clip_id, "Descartavel")
    alvo = next(
        p for p in _biblioteca(controller)["presets"] if p["label"] == "Descartavel"
    )
    assert controller.deletePreset(alvo["id"]) is True
    assert len(_biblioteca(controller)["presets"]) == 21


def test_preset_de_fabrica_nao_pode_ser_apagado(ctl):
    suite, controller, pid = ctl
    motivo = _recusa(controller, lambda: controller.deletePreset("pixelizar"))
    assert "fabrica" in motivo


def test_apagar_preset_inexistente_avisa(ctl):
    suite, controller, pid = ctl
    motivo = _recusa(controller, lambda: controller.deletePreset("nao_existe_mesmo"))
    assert "nao encontrado" in motivo


def test_exportar_e_importar_preset_pela_ponte(ctl, tmp_path):
    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre14", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    controller.savePresetFromClip(clip_id, "Viajante")
    alvo = next(p for p in _biblioteca(controller)["presets"] if p["label"] == "Viajante")
    destino = str(tmp_path / "para_o_colega")
    assert controller.exportPreset(alvo["id"], destino) is True
    arquivo = tmp_path / "para_o_colega.pvs.json"
    assert arquivo.is_file(), sorted(p.name for p in tmp_path.iterdir())
    assert controller.deletePreset(alvo["id"]) is True
    assert controller.importPreset(str(arquivo)) is True
    assert len(_biblioteca(controller)["presets"]) == 22


def test_a_ponte_aceita_o_caminho_como_o_qml_manda(ctl, tmp_path):
    """O QML entrega `file:///...`; `str(QUrl)` no PySide6 devolve o repr."""
    from PySide6.QtCore import QUrl

    suite, controller, pid = ctl
    v = _video(suite, pid, "clippre15", 6.0)
    clip_id = _add(controller, "video", v, 0.0)
    controller.addRegistryEffect(clip_id, "pixelate")
    controller.savePresetFromClip(clip_id, "Do QML")
    alvo = next(p for p in _biblioteca(controller)["presets"] if p["label"] == "Do QML")
    arquivo = tmp_path / "do_qml.pvs.json"
    url = QUrl.fromLocalFile(str(arquivo)).toString()
    assert url.startswith("file:"), url
    assert controller.exportPreset(alvo["id"], url) is True
    assert arquivo.is_file(), "o caminho do QML nao chegou ao disco"
    controller.deletePreset(alvo["id"])
    assert controller.importPreset(QUrl.fromLocalFile(str(arquivo)).toString()) is True


def test_ler_arquivo_de_preset_nao_guarda_na_biblioteca(ctl, tmp_path):
    """Ler e importar sao coisas diferentes.

    `read_preset_file` e leitura pura -- serve para mostrar o que vem no
    arquivo antes de decidir. `import_preset` e que guarda. Se os dois
    guardassem, nao haveria como pre-visualizar sem sujar a biblioteca.
    """
    suite, controller, pid = ctl
    arquivo = tmp_path / "so_leitura.pvs.json"
    suite.export_preset("pixelizar", str(arquivo))
    info = suite.read_preset_file(str(arquivo))
    assert info["preset"]["label"] == "Pixelizar forte"
    assert info["avisos"] == []
    assert len(_biblioteca(controller)["presets"]) == 21, "a leitura guardou sozinha"


def test_importar_preset_de_fora_avisa_o_que_faltou(ctl, tmp_path):
    """O usuario tem de saber que aplicou parte do preset, nao descobrir na tela."""
    import json

    from editor_core.presets import MARCA, PRESET_VERSION

    suite, controller, pid = ctl
    documento = {
        MARCA: PRESET_VERSION,
        "id": "do_colega",
        "label": "Look do colega",
        "kind": "effect",
        "campos": {"effects": [
            {"type": "pixelate", "params": {"size": 20.0}},
            {"type": "efeito_do_futuro"},
        ]},
    }
    arquivo = tmp_path / "colega.pvs.json"
    arquivo.write_text(json.dumps(documento), encoding="utf-8")
    avisos: list = []
    controller.infoOccurred.connect(avisos.append)
    assert controller.importPreset(str(arquivo)) is True
    assert any("efeito_do_futuro" in a for a in avisos), avisos
    novo = next(p for p in _biblioteca(controller)["presets"] if p["id"] == "do_colega")
    assert len(novo["campos"]["effects"]) == 1


def test_importar_arquivo_que_nao_e_preset_avisa(ctl, tmp_path):
    suite, controller, pid = ctl
    arquivo = tmp_path / "outra_coisa.json"
    arquivo.write_text('{"nome": "nada a ver"}', encoding="utf-8")
    motivo = _recusa(controller, lambda: controller.importPreset(str(arquivo)))
    assert "marca" in motivo


def test_exportar_sem_destino_avisa(ctl):
    suite, controller, pid = ctl
    motivo = _recusa(controller, lambda: controller.exportPreset("pixelizar", ""))
    assert "destino" in motivo


def test_arquivo_de_preset_quebrado_nao_derruba_a_biblioteca(ctl):
    """Um arquivo ruim vira uma entrada em `invalidos`, nao um sumico calado."""
    suite, controller, pid = ctl
    (suite.presets_root / "quebrado.pvs.json").write_text("{isso nao e json", encoding="utf-8")
    biblioteca = _biblioteca(controller)
    assert len(biblioteca["presets"]) == 21, "os de fabrica continuam la"
    assert len(biblioteca["invalidos"]) == 1
    assert biblioteca["invalidos"][0]["arquivo"] == "quebrado.pvs.json"
    assert biblioteca["invalidos"][0]["motivo"]


# ----------------------------------------------------------------------
# alinhar / distribuir (item 31)
# ----------------------------------------------------------------------
def _tres_overlays(controller, suite, pid):
    """Tres clipes na V2 (`overlay`), a unica faixa com overlayX/overlayY.

    Alinhar/distribuir mexe em `overlayX`/`overlayY`, e `setOverlayField`
    recusa qualquer clipe fora da V2 -- entao o cenario tem de ser montado
    nessa faixa, nao na de texto.
    """
    v = _video(suite, pid, "alignsrc1", 10.0)
    ids = [_add(controller, "overlay", v, float(i)) for i in range(3)]
    controller.clearSelection()
    for cid in ids:
        controller.addToSelection(cid)
    return ids


def test_align_selection_centraliza_no_eixo_horizontal(ctl):
    suite, controller, pid = ctl
    ids = _tres_overlays(controller, suite, pid)
    assert controller.alignSelection("horizontal", "center") is True
    for cid in ids:
        assert _clip_por_id(controller, cid)["overlayX"] == pytest.approx(0.5)


def test_align_selection_esquerda_e_direita(ctl):
    suite, controller, pid = ctl
    ids = _tres_overlays(controller, suite, pid)
    assert controller.alignSelection("horizontal", "start") is True
    assert all(
        _clip_por_id(controller, cid)["overlayX"] == pytest.approx(0.0) for cid in ids
    )
    assert controller.alignSelection("horizontal", "end") is True
    assert all(
        _clip_por_id(controller, cid)["overlayX"] == pytest.approx(1.0) for cid in ids
    )


def test_align_selection_eixo_vertical(ctl):
    suite, controller, pid = ctl
    ids = _tres_overlays(controller, suite, pid)
    assert controller.alignSelection("vertical", "end") is True
    for cid in ids:
        assert _clip_por_id(controller, cid)["overlayY"] == pytest.approx(1.0)


def test_distribute_espicha_entre_as_pontas(ctl):
    suite, controller, pid = ctl
    ids = _tres_overlays(controller, suite, pid)
    # Pontas em 0.1 e 0.9: o do meio TEM de parar em 0.5.
    controller.setOverlayField(ids[0], "overlayX", 0.1)
    controller.setOverlayField(ids[2], "overlayX", 0.9)
    controller.setOverlayField(ids[1], "overlayX", 0.85)
    assert controller.alignSelection("horizontal", "distribute") is True
    valores = [_clip_por_id(controller, cid)["overlayX"] for cid in ids]
    assert valores[0] == pytest.approx(0.1), "a ponta inicial andou"
    assert valores[-1] == pytest.approx(0.9), "a ponta final andou"
    assert valores[1] == pytest.approx(0.5, abs=1e-6)


def test_distribute_precisa_de_tres(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "alignsrc2", 10.0)
    a = _add(controller, "overlay", v, 0.0)
    b = _add(controller, "overlay", v, 1.0)
    controller.clearSelection()
    controller.addToSelection(a)
    controller.addToSelection(b)
    erros = []
    controller.errorOccurred.connect(erros.append)
    assert controller.alignSelection("horizontal", "distribute") is False
    assert erros and "tres" in erros[0]


def test_align_sem_selecao_avisa(ctl):
    suite, controller, pid = ctl
    controller.clearSelection()
    erros = []
    controller.errorOccurred.connect(erros.append)
    assert controller.alignSelection("horizontal", "center") is False
    assert erros and "Selecione" in erros[0]


def test_align_eixo_ou_modo_invalido(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "alignsrc3", 10.0)
    cid = _add(controller, "overlay", v, 0.0)
    controller.selectClip(cid)
    erros = []
    controller.errorOccurred.connect(erros.append)
    assert controller.alignSelection("diagonal", "center") is False
    assert controller.alignSelection("horizontal", "teleporte") is False
    assert len(erros) == 2


def test_align_e_um_so_passo_no_desfazer(ctl):
    """Varios clipes mexidos juntos: um CTRL+Z devolve todos."""
    suite, controller, pid = ctl
    ids = _tres_overlays(controller, suite, pid)
    assert controller.alignSelection("horizontal", "start") is True
    rotulos = [i["label"] for i in controller.historyStack()]
    assert sum(1 for r in rotulos if r.startswith("Esquerda/Topo")) == 1
    controller.undoLast()
    for cid in ids:
        assert _clip_por_id(controller, cid)["overlayX"] != pytest.approx(0.0)



def test_align_aceita_os_nomes_do_premiere(ctl):
    """left/right/top/bottom/middle sao sinonimos de start/end/center."""
    suite, controller, pid = ctl
    ids = _tres_overlays(controller, suite, pid)
    assert controller.alignSelection("horizontal", "left") is True
    assert all(_clip_por_id(controller, c)["overlayX"] == pytest.approx(0.0) for c in ids)
    assert controller.alignSelection("horizontal", "RIGHT") is True
    assert all(_clip_por_id(controller, c)["overlayX"] == pytest.approx(1.0) for c in ids)
    assert controller.alignSelection("vertical", "Top") is True
    assert all(_clip_por_id(controller, c)["overlayY"] == pytest.approx(0.0) for c in ids)
    assert controller.alignSelection("vertical", "bottom") is True
    assert all(_clip_por_id(controller, c)["overlayY"] == pytest.approx(1.0) for c in ids)



# ---------------------------------------------------------------------------
# Transicoes (item 44): a ponte expoe o catalogo e valida antes de gravar
# ---------------------------------------------------------------------------


def _dois_clipes_video(controller, suite, pid):
    v = _video(suite, pid, "vidt", 6.0)
    primeiro = _add(controller, "video", v, 0.0)
    segundo = _add(controller, "video", v, 6.0)
    return primeiro, segundo


def test_catalogo_de_transicoes_chega_ao_qml(ctl):
    """As doze categorias do plano e os parametros, pela ponte."""
    suite, controller, pid = ctl
    catalogo = controller.property("transitionCatalog")
    categorias = controller.property("transitionCategories")
    assert len(categorias) == 12
    assert {c["id"] for c in categorias} == {
        "dissolve", "wipe", "slide", "push", "zoom", "spin",
        "blur", "light_leak", "film", "glitch", "3d", "morph",
    }
    assert len(catalogo) >= 40, len(catalogo)
    for item in catalogo:
        assert item["id"] and item["label"] and item["direcoes"]
    # O que a interface precisa para montar os controles.
    assert set(controller.property("transitionAlignments")) == {"start", "center", "end"}
    assert "ease_in_out" in controller.property("transitionEasings")


def test_aplicar_transicao_no_segundo_clipe(ctl):
    suite, controller, pid = ctl
    _primeiro, segundo = _dois_clipes_video(controller, suite, pid)
    assert controller.setClipTransition(
        segundo, "wipe_diagonal", 0.8, "br", "center", "ease_in_out"
    ) is True
    guardado = controller.clipTransition(segundo)
    assert guardado["type"] == "wipe_diagonal"
    assert guardado["direction"] == "br"
    assert guardado["alignment"] == "center"
    assert guardado["easing"] == "ease_in_out"
    assert guardado["duration"] == pytest.approx(0.8)


def test_transicao_no_primeiro_clipe_e_recusada_com_motivo(ctl):
    """Nao ha clipe antes: o nucleo ignoraria calado. A ponte AVISA."""
    suite, controller, pid = ctl
    primeiro, _segundo = _dois_clipes_video(controller, suite, pid)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setClipTransition(primeiro, "cross_dissolve", 0.5) is False
    assert any("primeiro clipe" in e for e in erros), erros


def test_transicao_de_nome_desconhecido_e_recusada(ctl):
    """O nucleo cai no padrao; a interface nao pode trocar a escolha calada."""
    suite, controller, pid = ctl
    _primeiro, segundo = _dois_clipes_video(controller, suite, pid)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setClipTransition(segundo, "transicao_inventada", 0.5) is False
    assert controller.clipTransition(segundo) == {}
    assert any("desconhecida" in e for e in erros), erros


def test_transicao_em_clipe_de_audio_e_recusada(ctl):
    suite, controller, pid = ctl
    _dois_clipes_video(controller, suite, pid)
    aud = _audio(suite, pid, "audt", 4.0)
    # `music` nao aceita transicao de video.
    faixa = _add(controller, "music", aud, 0.0)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setClipTransition(faixa, "cross_dissolve", 0.5) is False
    assert any("clipe de video" in e for e in erros), erros


def test_remover_transicao_e_um_passo_proprio(ctl):
    suite, controller, pid = ctl
    _primeiro, segundo = _dois_clipes_video(controller, suite, pid)
    controller.setClipTransition(segundo, "cross_dissolve", 0.5)
    assert controller.clearClipTransition(segundo) is True
    assert controller.clipTransition(segundo) == {}
    rotulos = [i["label"] for i in controller.historyStack()]
    assert rotulos.count("Aplicar transicao") == 1
    assert rotulos.count("Remover transicao") == 1
    # Desfazer a remocao traz a transicao de volta, inteira.
    controller.undoLast()
    assert controller.clipTransition(segundo)["type"] == "cross_dissolve"


def test_arrastar_a_duracao_da_transicao_nao_vira_um_passo_por_passo(ctl):
    suite, controller, pid = ctl
    _primeiro, segundo = _dois_clipes_video(controller, suite, pid)
    controller.setClipTransition(segundo, "cross_dissolve", 0.5, "", "end", "linear")
    for passo in range(15):
        controller.setClipTransitionDuration(segundo, 0.3 + passo * 0.02)
    assert controller.clipTransition(segundo)["duration"] == pytest.approx(0.58)
    rotulos = [i["label"] for i in controller.historyStack()]
    do_gesto = rotulos.count("Aplicar transicao")
    assert do_gesto <= 6, f"gesto de 15 passos fragmentou em {do_gesto} grupos"
    for _ in range(do_gesto):
        controller.undoLast()
    assert controller.clipTransition(segundo) == {}


def test_duracao_da_transicao_sem_transicao_avisa(ctl):
    suite, controller, pid = ctl
    _primeiro, segundo = _dois_clipes_video(controller, suite, pid)
    erros: list = []
    controller.errorOccurred.connect(erros.append)
    assert controller.setClipTransitionDuration(segundo, 0.5) is False
    assert any("Aplique a transicao" in e for e in erros), erros


def test_nome_antigo_de_transicao_continua_aceito_pela_ponte(ctl):
    """Projeto gravado antes do item 44 tem de continuar abrindo."""
    suite, controller, pid = ctl
    _primeiro, segundo = _dois_clipes_video(controller, suite, pid)
    assert controller.setClipTransition(segundo, "wiperight", 0.5) is True
    guardado = controller.clipTransition(segundo)
    assert guardado["type"] == "wipe"
    assert guardado["direction"] == "right", "o lado do wipe nao pode se perder"


# ======================================================================
# Itens 302 (Match Frame) e 317/318 (Track Select Forward/Backward)
# ======================================================================


def _add_range(suite, controller, pid, asset_id, start, dur, track="video"):
    from editor_suite import ClipCreate

    rev = int(suite.get_project(pid).get("revision") or 0)
    suite.add_clip(
        pid,
        ClipCreate(
            expectedRevision=rev,
            track=track,
            assetId=asset_id,
            sourceStart=1.0,
            sourceEnd=1.0 + dur,
            timelineStart=start,
        ),
    )
    controller.refresh()
    return controller.property("tracks")


def test_track_select_forward_e_backward(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v1")
    _add_range(suite, controller, pid, v, 0.0, 2.0)
    _add_range(suite, controller, pid, v, 3.0, 1.0)
    _add_range(suite, controller, pid, v, 5.0, 1.0)
    ids = [c["clipId"] for c in _clips_of(controller, "video")]
    a, b, c = ids
    controller.selectClip(a)
    controller.setPlayhead(2.5)
    assert controller.trackSelectForward() is True
    assert set(controller.property("selectedClipIds")) == {b, c}
    controller.selectClip(c)
    controller.setPlayhead(3.5)
    assert controller.trackSelectBackward() is True
    assert set(controller.property("selectedClipIds")) == {a, b}


def test_match_frame_devolve_o_tempo_de_origem(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v1")
    _add_range(suite, controller, pid, v, 0.0, 2.0)
    clip_id = _clips_of(controller, "video")[0]["clipId"]
    controller.setPlayhead(0.5)
    info = controller.matchFrame()
    assert info["clipId"] == clip_id
    # Fonte comeca em 1.0; 0.5 s de timeline -> 1.5 s de origem.
    assert abs(info["sourceTime"] - 1.5) < 1e-6


def test_match_frame_sem_clipe_devolve_vazio(ctl):
    _suite, controller, _pid = ctl
    controller.setPlayhead(99.0)
    assert controller.matchFrame() == {}


def test_default_transition_set_e_apply(ctl):
    suite, controller, pid = ctl
    v = _video(suite, pid, "v1")
    _add(controller, "video", v, 0.0)
    segundo = _add(controller, "video", v, 2.0)
    assert controller.setDefaultTransition("wipe", 0.8, "left") is True
    info = controller.defaultTransition()
    assert info["type"] == "wipe"
    assert abs(info["duration"] - 0.8) < 1e-6
    controller.selectClip(segundo)
    assert controller.applyDefaultTransition() is True
    guardado = controller.clipTransition(segundo)
    assert guardado["type"] == "wipe"


def test_inspector_tem_controles_de_transicao():
    texto = (REPO_ROOT / "desktop" / "qml" / "Inspector.qml").read_text(
        encoding="utf-8"
    )
    assert "transicaoTipo" in texto and "transicaoDuracao" in texto
    assert "transicaoAlinhamento" in texto and "transicaoEasing" in texto
    assert "transicaoDirecao" in texto
    assert "clearClipTransition" in texto and "setDefaultTransition" in texto


def test_regiao_in_out_mantem_os_dois_pontos(ctl):
    """Item 364: I e depois O FECHA a regiao (None nao apaga o outro ponto).

    `RegionPatch` trata None como "apaga" — era o defeito que fazia o O
    somar em cima do I e deixar so o O: a regiao nunca fechava, e o Render
    In/Out (item 364) nao tinha janela para exportar.
    """
    _suite, controller, _pid = ctl
    assert controller.property("region") == {}
    controller.setPlayhead(1.5)
    assert controller.setRegionIn() is True
    regiao = controller.property("region")
    assert set(regiao) == {"in"} and regiao["in"] == pytest.approx(1.5)

    controller.setPlayhead(4.0)
    assert controller.setRegionOut() is True
    regiao = controller.property("region")
    assert regiao["in"] == pytest.approx(1.5)
    assert regiao["out"] == pytest.approx(4.0)

    # O limpar continua limpando os dois: `clearRegion` envia os dois None.
    assert controller.clearRegion() is True
    assert controller.property("region") == {}

