"""Monitor de trim (P328): modo, limites de midia, gesto e saida.

O monitor de trim e a superficie onde o usuario apura as DUAS bordas de um
trecho vendo onde a midia acaba. Estes casos exercitam o caminho real: a
paleta abre o modo, o arrasto da borda acontece na cena QML (offscreen) e o
nucleo aplica o mesmo comando da timeline -- uma entrada de historico por
gesto, com trava, par A/V e limite de fonte valendo.

Com FFmpeg de verdade: a previa do monitor mostra o ARQUIVO, e um asset
falso nao provaria nada disso.
"""

import subprocess

import pytest
from PySide6.QtCore import QMetaObject, QObject, Qt, QPoint
from PySide6.QtTest import QTest

from editor_core.common import ClipPatch, ProjectCreate, TrackPatch
from tests.test_commands_desktop import evaluate, key, _visual_item
from tests.test_commands_desktop import stage as shared_stage
from tests.test_media_remove_qml import wait

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


def midia(stage, tmp_path):
    """Projeto aberto com um arquivo de video+audio real."""
    suite = stage["suite"]
    path = tmp_path / "trim.mkv"
    subprocess.run([suite.ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
        "color=c=blue:s=320x240:r=10:d=4", "-f", "lavfi", "-i",
        "sine=frequency=440:duration=4", "-c:v", "ffv1", "-c:a", "pcm_s16le",
        str(path)], check=True, capture_output=True, timeout=60)
    pid = suite.create_project(ProjectCreate(name="Trim", width=320, height=240,
                                            fps=10))["projectId"]
    asset = suite.add_local_file(pid, path)
    assert stage["projectController"].openProject(pid)
    wait(lambda: not stage["mediaController"]._backfill_pending)
    return suite, pid, asset


def trecho(stage, tmp_path, start=0.0):
    """Um clipe de video na timeline, selecionado."""
    suite, pid, asset = midia(stage, tmp_path)
    ctl = stage["timelineController"]
    assert ctl.addClipFromAsset("video", asset["assetId"], start) is True
    clip = next(c for t in ctl.tracks for c in t["clips"])
    ctl.selectClip(clip["clipId"])
    return suite, pid, clip, ctl


def _avisos(stage) -> list:
    """Avisos de QML do MONITOR de trim.

    A janela inteira produz avisos antigos (o painel de busca de conteudo
    com bindings ainda indefinidos durante o backfill da midia). Aqui so
    interessa o que o monitor de trim possa ter errado.
    """
    return [w for w in stage["warnings"] if "trim" in str(w).lower()]


def _arrasta(stage, nome, dx):
    """Arrasta uma borda do monitor de dx pixels (real, na cena QML)."""
    item = _visual_item(stage, nome)
    pos = item.mapToScene(QPoint(int(item.width() / 2), int(item.height() / 2))).toPoint()
    QTest.mousePress(stage["win"], Qt.LeftButton, Qt.NoModifier, pos)
    assert stage["timelineController"]._drag, "o arrasto nao comecou: " + nome
    for parte in (1, 2, 3):
        QTest.mouseMove(stage["win"], pos + QPoint(dx * parte // 3, 0), 30)
    QTest.mouseRelease(stage["win"], Qt.LeftButton, Qt.NoModifier, pos + QPoint(dx, 0))
    QTest.qWait(120)


# ---------------------------------------------------------------------------
# Recusas: o modo nao abre sem alvo valido
# ---------------------------------------------------------------------------


def test_monitor_recusa_sem_selecao(stage):
    suite = stage["suite"]
    pid = suite.create_project(ProjectCreate(name="Trim vazio"))["projectId"]
    assert stage["projectController"].openProject(pid)
    ctl = stage["timelineController"]

    motivo = evaluate(stage, 'commandReason("timeline.trim_monitor")')
    assert "Selecione" in motivo, motivo
    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")') is False
    assert not ctl.trimMonitorActive
    assert evaluate(stage, "abaMonitor") == 0


def test_monitor_recusa_trecho_sem_midia(stage):
    """Trecho de texto nao tem limite de midia para mostrar."""
    suite = stage["suite"]
    pid = suite.create_project(ProjectCreate(name="Trim texto"))["projectId"]
    assert stage["projectController"].openProject(pid)
    ctl = stage["timelineController"]
    assert ctl.addTextClip("Legenda", 0.0, 4.0) is True
    clip = next(c for t in ctl.tracks for c in t["clips"])
    ctl.selectClip(clip["clipId"])

    motivo = evaluate(stage, 'commandReason("timeline.trim_monitor")')
    assert "mídia" in motivo, motivo
    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")') is False
    assert not ctl.trimMonitorActive


@pytest.mark.parametrize("trava", ["clipe", "faixa"])
def test_monitor_recusa_trecho_travado(stage, tmp_path, trava):
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    revision = suite.get_project(pid)["revision"]
    if trava == "clipe":
        suite.patch_clip(pid, clip["clipId"],
                         ClipPatch(expectedRevision=revision, locked=True))
    else:
        suite.patch_track(pid, clip["trackId"],
                          TrackPatch(expectedRevision=revision, locked=True))
    ctl.refresh()
    QTest.qWait(60)

    motivo = evaluate(stage, 'commandReason("timeline.trim_monitor")')
    assert "travad" in motivo, motivo
    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")') is False
    assert not ctl.trimMonitorActive


# ---------------------------------------------------------------------------
# O modo: abre, mostra os limites e tem as duas bordas
# ---------------------------------------------------------------------------


def test_monitor_abre_mostra_os_limites_e_as_duas_bordas(stage, tmp_path):
    suite, pid, clip, ctl = trecho(stage, tmp_path)

    assert evaluate(stage, 'commandReason("timeline.trim_monitor")') == ""
    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")') is True
    QTest.qWait(120)

    assert evaluate(stage, "abaMonitor") == 3
    assert ctl.trimMonitorActive is True
    painel = stage["win"].findChild(QObject, "trimMonitor")
    assert painel is not None and painel.property("visible")
    # As duas bordas e as duas marcas de limite de midia estao na cena.
    assert _visual_item(stage, "trimMonitorIn") is not None
    assert _visual_item(stage, "trimMonitorOut") is not None
    assert _visual_item(stage, "trimMonitorLimitIn") is not None
    assert _visual_item(stage, "trimMonitorLimitOut") is not None

    info = ctl.trimMonitorInfo()
    assert info["active"] is True
    assert info["clipId"] == clip["clipId"]
    assert info["assetId"] == clip["assetId"]
    assert info["limitKind"] == "asset"
    assert info["handleBefore"] == pytest.approx(0.0)
    assert info["handleAfter"] == pytest.approx(0.0)
    assert info["limitInTime"] == pytest.approx(clip["timelineStart"])
    assert info["limitOutTime"] == pytest.approx(
        clip["timelineStart"] + clip["outputDuration"])
    assert not _avisos(stage), stage["warnings"]


# ---------------------------------------------------------------------------
# O gesto: apura de verdade e cabe numa entrada de historico
# ---------------------------------------------------------------------------


def test_arrastar_a_borda_no_monitor_apara_e_o_undo_desfaz(stage, tmp_path):
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(120)

    antes = suite.get_project(pid)["clips"]
    history = ctl.historyIndex
    _arrasta(stage, "trimMonitorIn", 60)

    depois = suite.get_project(pid)["clips"]
    clip_depois = next(c for c in depois if c["clipId"] == clip["clipId"])
    assert clip_depois["sourceStart"] > 0, "a borda de entrada nao andou"
    # A borda de entrada andou: a janela da fonte encolheu pela esquerda e
    # o trecho passou a comecar depois na timeline.
    assert clip_depois["sourceEnd"] == pytest.approx(clip["sourceEnd"])
    assert clip_depois["timelineStart"] > clip["timelineStart"]
    assert ctl.historyIndex == history + 1, "o gesto tem de ser UMA entrada"

    assert ctl.undoLast()["ok"]
    assert suite.get_project(pid)["clips"] == antes
    assert not _avisos(stage), stage["warnings"]


def test_arrastar_alem_do_limite_da_midia_nao_altera_o_projeto(stage, tmp_path):
    """No modo normal o nucleo LIMITA; no ripple ele RECUSA com motivo.

    O trecho comeca em 1 s da timeline, entao o limite da midia (o comeco do
    arquivo) NAO e o comeco da timeline: da para pedir um corte que passa do
    arquivo sem sair do comeco da timeline.
    """
    suite, pid, clip, ctl = trecho(stage, tmp_path, start=1.0)
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(120)

    antes = suite.get_project(pid)["clips"]
    # A borda de entrada e arrastada para a ESQUERDA do limite da midia.
    _arrasta(stage, "trimMonitorIn", -200)

    depois = suite.get_project(pid)["clips"]
    assert [c["sourceStart"] for c in depois] == [c["sourceStart"] for c in antes]
    assert [c["timelineStart"] for c in depois] == [c["timelineStart"] for c in antes]

    # No ripple o mesmo gesto e recusado com o motivo do limite.
    erros: list = []
    ctl.errorOccurred.connect(erros.append)
    ctl.rippleTrimEnabled = True
    bytes_antes = suite._project_path(pid).read_bytes()
    _arrasta(stage, "trimMonitorIn", -200)
    assert any("limite da midia" in str(e) for e in erros), erros
    assert suite._project_path(pid).read_bytes() == bytes_antes
    ctl.rippleTrimEnabled = False
    assert not _avisos(stage), stage["warnings"]


def test_previa_mostra_a_entrada_e_a_saida_adjacentes(stage, tmp_path):
    """A previa do monitor mostra a midia que existe ANTES do In e DEPOIS do Out."""
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    # O trecho passa a usar do 1 s ao 3 s do arquivo de 4 s: sobrou media
    # antes (entrada adjacente) e depois (saida adjacente).
    assert ctl.commitTrim(clip["clipId"], "end", 3.0) is True
    assert ctl.commitTrim(clip["clipId"], "start", 1.0) is True

    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(150)
    info = ctl.trimMonitorInfo()
    assert info["handleBefore"] == pytest.approx(1.0)
    assert info["handleAfter"] == pytest.approx(1.0)
    assert info["sourceAtIn"] == pytest.approx(1.0)
    assert info["sourceAtOut"] == pytest.approx(3.0)

    # A borda de entrada mostra a media que vem ANTES dela.
    entrada = ctl.trimMonitorSourceAt(info["timelineStart"] - 0.2)
    assert entrada == pytest.approx(0.8)
    # A borda de saida mostra a media que vem DEPOIS dela.
    saida = ctl.trimMonitorSourceAt(info["timelineEnd"] + 0.2)
    assert saida == pytest.approx(3.2)

    # O painel offers as duas entradas e a previa aponta para o arquivo.
    assert _visual_item(stage, "trimMonitorAdjacentIn") is not None
    assert _visual_item(stage, "trimMonitorAdjacentOut") is not None
    player = stage["win"].findChild(QObject, "trimMonitorMediaPlayer")
    assert player is not None
    assert str(player.property("source")).strip() != "", "a previa aponta para o arquivo"
    assert not _avisos(stage), stage["warnings"]


# ---------------------------------------------------------------------------
# Par A/V: o monitor apura os DOIS membros e nao quebra o vinculo
# ---------------------------------------------------------------------------


def test_monitor_apura_o_par_av_inteiro(stage, tmp_path):
    from tests.test_av_linked_qml import linked

    suite, pid, assembled = linked(stage, tmp_path)
    ctl = stage["timelineController"]
    alvo = next(c for c in assembled["clips"] if c["avLinkRole"] == "video")
    ctl.selectClip(alvo["clipId"])
    assert ctl.selectionCount == 2, "o par vinculado expande a selecao"

    assert evaluate(stage, 'commandReason("timeline.trim_monitor")') == ""
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(150)
    assert ctl.trimMonitorActive is True

    history = ctl.historyIndex
    _arrasta(stage, "trimMonitorIn", 40)

    depois = suite.get_project(pid)["clips"]
    for membro in assembled["clips"]:
        atual = next(c for c in depois if c["clipId"] == membro["clipId"])
        assert atual["sourceStart"] > membro["sourceStart"], membro["clipId"]
        assert atual["avLinkId"] == membro["avLinkId"]
    assert ctl.historyIndex == history + 1, "um gesto, uma entrada"
    assert not _avisos(stage), stage["warnings"]


# ---------------------------------------------------------------------------
# Trim dinamico (P329): a borda segue o playhead e grava UMA vez
# ---------------------------------------------------------------------------


def test_trim_dinamico_segue_o_playhead_e_grava_uma_vez(stage, tmp_path):
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(120)

    botao = stage["win"].findChild(QObject, "trimMonitorDynamic")
    assert botao is not None
    QMetaObject.invokeMethod(botao, "clicked")
    assert ctl.dynamicTrimEnabled is True

    history = ctl.historyIndex
    # O playhead anda (e o que o transporte faz): a borda de saida o segue.
    ctl.setPlayhead(2.0)
    QTest.qWait(60)
    assert ctl.dynamicTrimPending == pytest.approx(2.0)
    ctl.setPlayhead(3.0)
    QTest.qWait(60)
    assert ctl.dynamicTrimPending == pytest.approx(3.0)
    # Durante o transporte NADA e gravado: o corte fica pendente.
    assert ctl.historyIndex == history
    assert suite.get_project(pid)["clips"][0]["sourceEnd"] == pytest.approx(4.0)

    # O transporte para: o corte vira UMA entrada de historico.
    ctl.endDynamicTrim()
    QTest.qWait(60)
    clip_depois = next(c for c in suite.get_project(pid)["clips"]
                       if c["clipId"] == clip["clipId"])
    assert clip_depois["sourceEnd"] == pytest.approx(3.0)
    assert ctl.historyIndex == history + 1
    assert ctl.dynamicTrimPending == pytest.approx(-1.0)
    assert not _avisos(stage), stage["warnings"]


def test_trim_dinamico_para_no_limite_da_midia(stage, tmp_path):
    """A borda para onde a midia acaba, e o corte fica no limite."""
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(120)
    ctl.setDynamicTrim(True)

    # O playhead passa do fim do arquivo: a borda para no limite.
    ctl.setPlayhead(9.0)
    QTest.qWait(60)
    assert ctl.dynamicTrimPending == pytest.approx(4.0)
    ctl.endDynamicTrim()
    QTest.qWait(60)
    clip_depois = next(c for c in suite.get_project(pid)["clips"]
                       if c["clipId"] == clip["clipId"])
    assert clip_depois["sourceEnd"] == pytest.approx(4.0)
    assert not _avisos(stage), stage["warnings"]


def test_trim_dinamico_desligado_nao_move_a_borda(stage, tmp_path):
    """Fora do modo, o playhead mexe so o cursor."""
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(120)

    history = ctl.historyIndex
    ctl.setPlayhead(2.0)
    QTest.qWait(60)
    assert ctl.dynamicTrimPending == pytest.approx(-1.0)
    assert ctl.historyIndex == history
    assert suite.get_project(pid)["clips"][0]["sourceEnd"] == pytest.approx(4.0)


# ---------------------------------------------------------------------------
# JKL trim (P330): a tecla mexe na BORDA, e o transporte normal volta
# ---------------------------------------------------------------------------


def test_jkl_mexe_a_borda_so_no_modo_e_o_transporte_volta(stage, tmp_path):
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(120)
    antes = suite.get_project(pid)["clips"][0]["sourceEnd"]

    # Fora do modo, J e TRANSPORTE: a borda do trecho nao se mexe.
    key(stage, Qt.Key_J)
    QTest.qWait(60)
    assert suite.get_project(pid)["clips"][0]["sourceEnd"] == pytest.approx(antes)
    key(stage, Qt.Key_K)

    # No modo JKL trim, J mexe na borda de saida (um quadro para tras).
    botao = stage["win"].findChild(QObject, "trimMonitorJkl")
    assert botao is not None
    QMetaObject.invokeMethod(botao, "clicked")
    assert ctl.jklTrimEnabled is True
    history = ctl.historyIndex
    key(stage, Qt.Key_J)
    QTest.qWait(80)
    clip_depois = next(c for c in suite.get_project(pid)["clips"]
                       if c["clipId"] == clip["clipId"])
    assert clip_depois["sourceEnd"] < antes, "J nao moveu a borda"
    assert ctl.historyIndex == history + 1

    # K fecha o gesto; sair do modo devolve J/K/L ao transporte.
    key(stage, Qt.Key_K)
    QTest.qWait(60)
    ctl.setJklTrim(False)
    QTest.qWait(60)
    depois_do_modo = suite.get_project(pid)["clips"][0]["sourceEnd"]
    key(stage, Qt.Key_J)
    QTest.qWait(60)
    assert suite.get_project(pid)["clips"][0]["sourceEnd"] == pytest.approx(depois_do_modo)
    # E o transporte voltou a ser transporte.
    assert stage["playerController"].transportLabel != "", "o transporte nao voltou"
    key(stage, Qt.Key_K)
    assert not _avisos(stage), stage["warnings"]


def test_jkl_trim_respeita_o_limite_da_midia(stage, tmp_path):
    """A borda para onde a midia acaba: nao ha meio arquivo depois do fim."""
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(120)
    ctl.setJklTrim(True)
    ctl.setTrimEdge("end")

    # J recua a borda; L devolve. Passando do fim do arquivo, a borda para.
    key(stage, Qt.Key_J)
    QTest.qWait(60)
    recuado = suite.get_project(pid)["clips"][0]["sourceEnd"]
    assert recuado < 4.0
    for _ in range(8):
        key(stage, Qt.Key_L)
    QTest.qWait(80)
    assert suite.get_project(pid)["clips"][0]["sourceEnd"] == pytest.approx(4.0)
    key(stage, Qt.Key_K)
    ctl.setJklTrim(False)
    assert not _avisos(stage), stage["warnings"]


# ---------------------------------------------------------------------------
# Sair do modo devolve transporte e foco
# ---------------------------------------------------------------------------


def test_sair_do_monitor_devolve_transporte_e_foco(stage, tmp_path):
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    ctl.setPlayhead(1.0)

    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")') is True
    QTest.qWait(80)
    assert evaluate(stage, "abaMonitor") == 3
    assert ctl.trimMonitorActive is True

    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")') is True
    QTest.qWait(80)
    assert evaluate(stage, "abaMonitor") == 0
    assert ctl.trimMonitorActive is False
    assert ctl.playhead == pytest.approx(1.0)
    assert not _avisos(stage), stage["warnings"]


# Fechamento dirigido do L1: mesmo monitor + mídia/export e transporte composto.
def test_monitor_corte_previa_exportacao_com_undo_redo(stage, tmp_path):
    import json
    import numpy as np
    from editor_suite import PreviewCreate, RenderCreate
    from tests.test_nested_render import wait_job, run
    from app.bootstrap import resolve_ffprobe

    suite, pid, clip, ctl = trecho(stage, tmp_path)
    stage['playerController'].setMuted(True)
    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    QTest.qWait(100)
    before = suite.get_project(pid)['clips']
    history = ctl.historyIndex
    _arrasta(stage, 'trimMonitorOut', -75)
    after = suite.get_project(pid)['clips']
    edited = next(c for c in after if c['clipId'] == clip['clipId'])
    assert .1 < edited['sourceEnd'] < 3.9
    assert ctl.historyIndex == history + 1
    assert ctl.undoLast()['ok'] and suite.get_project(pid)['clips'] == before
    assert ctl.redoLast()['ok'] and suite.get_project(pid)['clips'] == after
    # Encerrar o agendador automático antes da comparação manual de render:
    # uma prévia agendada pela janela cancelaria o job explícito do mesmo projeto.
    stage['playerController'].preview.shutdown()
    revision = suite.get_project(pid)['revision']
    export = tmp_path / 'export-monitor'
    wait_job(suite, suite.start_render(pid, RenderCreate(expectedRevision=revision,
        encoder='cpu', profile='quality', outputDir=str(export)))['jobId'])
    meta = wait_job(suite, suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)["revision"],
        resolutionDivisor=1, sourceKey='a1c105e'))['jobId'])['result']['preview']
    evidence = []
    for path in (next(export.glob('*.mp4')), suite._preview_dir(pid) / meta['filename']):
        info = json.loads(run([resolve_ffprobe(), '-v', 'error', '-show_streams', '-of', 'json', str(path)]))
        video = next(x for x in info['streams'] if x['codec_type'] == 'video')
        assert (video['width'], video['height']) == (320, 240)
        assert abs(float(video['duration']) - (edited['sourceEnd'] - edited['sourceStart'])) <= .11
        frames = np.frombuffer(run([suite.ffmpeg, '-v', 'error', '-i', str(path), '-an',
            '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1']), dtype=np.uint8).reshape(-1, 240, 320, 3)
        assert np.max(np.abs(frames[:, 120, 160].astype(float) - [0, 0, 254])) < 8
        pcm = np.frombuffer(run([suite.ffmpeg, '-v', 'error', '-i', str(path), '-vn', '-ac', '1',
            '-ar', '48000', '-f', 'f32le', 'pipe:1']), dtype='<f4')
        assert len(pcm) > 4800
        frequencies = np.fft.rfftfreq(len(pcm), 1/48000)
        dominant = float(frequencies[np.argmax(np.abs(np.fft.rfft(pcm)))])
        assert abs(dominant - 440) < 2
        evidence.append({'frames': len(frames), 'duration': float(video['duration']), 'tone': dominant})
    assert abs(evidence[0]['frames'] - evidence[1]['frames']) <= 1
    (tmp_path / 'monitor-render-result.json').write_text(json.dumps(evidence, indent=2))
    assert not _avisos(stage), stage['warnings']


def test_trim_dinamico_com_transporte_composto_real(stage, tmp_path):
    suite, pid, clip, ctl = trecho(stage, tmp_path)
    player = stage['playerController']
    player.setMuted(True)  # decoder real, nenhuma reprodução audível.
    player.preview._debounce.setInterval(30)
    assert evaluate(stage, 'executeCommand("timeline.trim_monitor")')
    ctl.setTrimEdge('end')
    ctl.setDynamicTrim(True)
    history = ctl.historyIndex
    frames = []
    player.videoSink.videoFrameChanged.connect(lambda f: frames.append(f.startTime()) if f.isValid() else None)
    assert player.playSequence()
    try:
        wait(lambda: player.composedActive and player.playing and ctl.playhead > .5 and len(frames) > 2, 35)
        assert .4 < ctl.dynamicTrimPending < 4
        assert ctl.historyIndex == history
        assert suite.get_project(pid)['clips'][0]['sourceEnd'] == pytest.approx(4)
    finally:
        player.pauseSequence()
    wait(lambda: ctl.dynamicTrimPending < 0 and ctl.historyIndex == history + 1, 10)
    edited = next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == clip['clipId'])
    assert .4 < edited['sourceEnd'] < 4
    assert ctl.undoLast()['ok']
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == clip['clipId'])['sourceEnd'] == pytest.approx(4)
    assert not _avisos(stage), stage['warnings']

