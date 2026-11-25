"""Rota desktop do Slip (item 323): comando, dialogo QML, historico e recusas.

O que ja existia era o nucleo (`TrimOpsMixin.slip_clip`), o endpoint HTTP e a
ferramenta do copiloto. O que faltava era a acao da janela: comando nomeado,
slot, dialogo de delta e entrada na paleta/atalhos. Estes casos exercitam esse
caminho na cena QML real (offscreen), nao apenas chamando o slot Python.
"""
import json

import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest

from desktop.controllers.command_controller import SUPPORTED
from editor_core.common import ClipCreate, ClipPatch, TrackPatch
from tests.test_av_linked_qml import linked
from tests.test_commands_desktop import evaluate, key, project
from tests.test_commands_desktop import stage as shared_stage

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


def slip_dialog(stage):
    return stage["win"].findChild(QObject, "slipDialog")


def selected_pair(stage, tmp_path):
    """Cria uma fonte dupla (440/660 Hz) e um par A/V vinculado ja selecionado."""
    suite, pid, assembled = linked(stage, tmp_path)
    ctl = stage["timelineController"]
    ctl.selectClip(next(c["clipId"] for c in assembled["clips"] if c["avLinkRole"] == "video"))
    assert ctl.selectionCount == 2, "o par vinculado precisa expandir a selecao"
    return suite, pid, assembled, ctl


def test_slip_command_exists_without_stealing_a_shortcut(stage):
    """A acao entra no catalogo e na paleta, mas sem tomar tecla do usuario."""
    assert "timeline.slip" in SUPPORTED
    rows = {row["action"]: row for row in stage["projectController"].commands.actions}
    assert "timeline.slip" in rows
    assert rows["timeline.slip"]["shortcut"] == ""
    assert rows["timeline.slip"]["category"] == "Timeline"
    assert "Slip" in rows["timeline.slip"]["label"]


def test_slip_reason_explains_what_is_missing(stage):
    """Sem projeto, sem selecao e com clipe de texto a acao recusa com motivo."""
    assert "Abra um projeto" in evaluate(stage, 'commandReason("timeline.slip")')
    assert evaluate(stage, 'executeCommand("timeline.slip")') is False
    assert not slip_dialog(stage).property("visible")
    assert not stage["win"].property("dialogoAberto")

    ctl = project(stage)  # cria um clipe de TEXTO e o seleciona
    assert ctl.selectionCount == 1
    assert "mídia" in evaluate(stage, 'commandReason("timeline.slip")')
    assert evaluate(stage, 'executeCommand("timeline.slip")') is False
    assert not slip_dialog(stage).property("visible")
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("lock", ["clip", "track"])
def test_slip_locked_target_is_refused_by_the_palette(stage, tmp_path, lock):
    """Clipe/faixa travados aparecem como indisponiveis, sem tentar editar."""
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    alvo = next(c for c in assembled["clips"] if c["avLinkRole"] == "video")
    revision = suite.get_project(pid)["revision"]
    if lock == "clip":
        suite.patch_clip(pid, alvo["clipId"], ClipPatch(expectedRevision=revision, locked=True))
    else:
        suite.patch_track(pid, alvo["trackId"], TrackPatch(expectedRevision=revision, locked=True))
    ctl.refresh()
    QTest.qWait(40)
    before = suite._project_path(pid).read_bytes()
    history = ctl.historyIndex
    selection = list(ctl.selectedClipIds)
    playhead = ctl._playhead.time
    motivo = evaluate(stage, 'commandReason("timeline.slip")')
    assert "travad" in motivo, motivo
    assert evaluate(stage, 'executeCommand("timeline.slip")') is False
    assert suite._project_path(pid).read_bytes() == before
    assert ctl.historyIndex == history
    assert ctl._playhead.time == playhead
    assert list(ctl.selectedClipIds) == selection
    assert not stage["warnings"], stage["warnings"]


def test_slip_by_dialog_moves_both_members_in_one_history_entry(stage, tmp_path):
    """A jornada real: paleta -> dialogo -> aplicar -> undo/redo."""
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    ctl.setPlayhead(0.6)
    before = suite.get_project(pid)
    history = ctl.historyIndex
    selection = list(ctl.selectedClipIds)

    assert evaluate(stage, 'commandReason("timeline.slip")') == ""
    assert evaluate(stage, 'executeCommand("timeline.slip")')
    dialog = slip_dialog(stage)
    assert dialog.property("visible") and stage["win"].property("dialogoAberto")

    field = stage["win"].findChild(QObject, "slipDeltaField")
    apply_button = stage["win"].findChild(QObject, "applySlip")
    assert not apply_button.property("enabled")
    field.setProperty("text", "0,4")
    QTest.qWait(30)
    assert apply_button.property("enabled")
    apply_button.clicked.emit()
    QTest.qWait(60)
    assert not dialog.property("visible")

    after = suite.get_project(pid)
    assert after["revision"] == before["revision"] + 1
    assert ctl.historyIndex == history + 1, "um Slip logico = uma entrada de historico"
    assert "Slip" in json.dumps(ctl.historyItems, ensure_ascii=False)
    for old, new in zip(before["clips"], after["clips"], strict=True):
        assert (new["sourceStart"], new["sourceEnd"]) == pytest.approx((0.7, 1.9))
        # A janela de FONTE muda; tempo de saida, velocidade e faixa nao.
        assert new["timelineStart"] == pytest.approx(old["timelineStart"])
        assert new["duration"] == pytest.approx(old["duration"])
        assert new["trackId"] == old["trackId"]
        assert new["avLinkId"] == old["avLinkId"]
    assert list(ctl.selectedClipIds) == selection
    # Depois de editar, o player recarrega a sequencia e o cursor passa a seguir
    # o relogio dele -- o mesmo vale para split/trim, nao e especifico do Slip.
    # O que nao pode acontecer e cursor e relogio divergirem.
    assert ctl._playhead.time == pytest.approx(stage["playerController"].sequenceTime)
    assert ctl._playhead.time <= ctl.duration + 1e-6

    assert ctl.undoLast()["ok"]
    assert suite.get_project(pid)["clips"] == before["clips"]
    assert ctl.redoLast()["ok"]
    assert suite.get_project(pid)["clips"] == after["clips"]
    assert not stage["warnings"], stage["warnings"]


def test_slip_cancel_keeps_bytes_history_and_focus_guard(stage, tmp_path):
    """Cancelar, digitar ou teclar com o dialogo aberto nao edita clipe."""
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    selection = list(ctl.selectedClipIds)
    assert evaluate(stage, 'executeCommand("timeline.slip")')
    dialog = slip_dialog(stage)
    field = stage["win"].findChild(QObject, "slipDeltaField")
    field.setProperty("text", "1,25")
    QTest.qWait(20)
    assert evaluate(stage, "slipDialog.canApply")

    # Atalhos de edicao ficam desligados enquanto o dialogo esta aberto.
    key(stage, Qt.Key_Delete)
    key(stage, Qt.Key_S)
    assert path.read_bytes() == before
    assert ctl.historyIndex == history
    assert list(ctl.selectedClipIds) == selection

    stage["win"].findChild(QObject, "cancelSlip").clicked.emit()
    QTest.qWait(30)
    assert not dialog.property("visible")
    assert not stage["win"].property("dialogoAberto")
    assert path.read_bytes() == before
    assert ctl.historyIndex == history
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("texto", ["", "abc", "0", ",", "inf"])
def test_slip_dialog_refuses_delta_that_is_not_a_finite_number(stage, tmp_path, texto):
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    assert evaluate(stage, 'executeCommand("timeline.slip")')
    field = stage["win"].findChild(QObject, "slipDeltaField")
    field.setProperty("text", texto)
    QTest.qWait(20)
    assert evaluate(stage, "slipDialog.canApply") is False
    assert evaluate(stage, "slipDialog.apply()") is False
    assert path.read_bytes() == before
    assert ctl.historyIndex == history
    evaluate(stage, "slipDialog.close()")
    assert not stage["warnings"], stage["warnings"]


@pytest.mark.parametrize("delta", [0.0, float("nan"), 1e9, -1e9])
def test_slip_slot_validates_delta_on_the_controller(stage, tmp_path, delta):
    """Mesmo chamado direto, o slot recusa delta invalido sem escrever."""
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    assert ctl.slipSelected(delta) is False
    assert path.read_bytes() == before
    assert ctl.historyIndex == history
    assert ctl.slipSelected(delta, ctl.slipLogicalTargetId()) is False
    assert path.read_bytes() == before
    assert not stage["warnings"], stage["warnings"]


def test_slip_refuses_a_stale_target_instead_of_editing_another_clip(stage, tmp_path):
    """Trocar a selecao com o dialogo aberto nao pode editar o clipe novo."""
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    asset_id = assembled["clips"][0]["assetId"]
    assert evaluate(stage, 'executeCommand("timeline.slip")')
    campo = ctl.slipLogicalTargetId()
    assert campo

    outro = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
        track="video", assetId=asset_id, sourceStart=0.0, sourceEnd=0.8, timelineStart=3.0))
    novo_id = next(c["clipId"] for c in outro["clips"] if c["clipId"] != campo
                   and c["sourceStart"] == 0.0)
    ctl.refresh()
    ctl.selectClip(novo_id)
    QTest.qWait(40)
    assert ctl.slipLogicalTargetId() == novo_id
    assert evaluate(stage, 'commandReason("timeline.slip")') == ""
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    playhead = ctl._playhead.time
    selection = list(ctl.selectedClipIds)

    field = stage["win"].findChild(QObject, "slipDeltaField")
    field.setProperty("text", "0,3")
    QTest.qWait(20)
    assert evaluate(stage, "slipDialog.apply()") is False
    assert "mudou" in stage["win"].property("lastError")
    assert path.read_bytes() == before
    assert ctl.historyIndex == history
    assert ctl._playhead.time == playhead
    assert list(ctl.selectedClipIds) == selection
    evaluate(stage, "slipDialog.close()")
    assert not stage["warnings"], stage["warnings"]


def test_slip_refuses_more_than_one_logical_target(stage, tmp_path):
    """Dois pares exigiriam transacao de lote; o Slip recusa em vez de escolher."""
    suite, pid, assembled, ctl = selected_pair(stage, tmp_path)
    asset_id = assembled["clips"][0]["assetId"]
    outro = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)["revision"],
        track="video", assetId=asset_id, sourceStart=0.0, sourceEnd=0.4, timelineStart=3.0))
    novo_id = next(c["clipId"] for c in outro["clips"] if c["sourceStart"] == 0.0)
    ctl.refresh()
    ctl.toggleClipSelection(novo_id)
    QTest.qWait(40)
    assert ctl.selectionCount == 3
    path = suite._project_path(pid)
    before = path.read_bytes()
    history = ctl.historyIndex
    playhead = ctl._playhead.time
    selection = list(ctl.selectedClipIds)
    motivo = evaluate(stage, 'commandReason("timeline.slip")')
    assert "um trecho por vez" in motivo, motivo
    assert evaluate(stage, 'executeCommand("timeline.slip")') is False
    assert not slip_dialog(stage).property("visible")
    assert path.read_bytes() == before
    assert ctl.historyIndex == history
    assert ctl._playhead.time == playhead
    assert list(ctl.selectedClipIds) == selection
    assert not stage["warnings"], stage["warnings"]
