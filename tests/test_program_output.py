"""Saída limpa compartilha decoder/áudio e recupera a tela interna."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402
from PySide6.QtMultimedia import QVideoFrame, QVideoSink  # noqa: E402

from desktop.controllers.player_controller import PlayerController  # noqa: E402

_APP = None


def player():
    global _APP
    _APP = QGuiApplication.instance() or QGuiApplication([])
    ctl = PlayerController()
    ctl._mode = "sequence"
    ctl._composed_path = "composed.mp4"
    return ctl


def frame():
    image = QImage(32, 18, QImage.Format.Format_RGB32)
    image.fill("red")
    result = QVideoFrame(image)
    result.setStartTime(240_000)
    return result


def test_saida_recebe_frame_pausado_e_tem_o_mesmo_decoder_audio_e_timestamp():
    ctl = player()
    primary = ctl.videoSink
    decoder, audio = ctl._player, ctl._audio
    secondary = QVideoSink()
    ctl.programOutput.attachSink(secondary)
    primary.setVideoFrame(frame())
    assert not secondary.videoFrame().isValid()
    assert ctl.programOutput.toggleSelected()
    output = secondary.videoFrame()
    assert output.startTime() == primary.videoFrame().startTime() == 240_000
    assert output.toImage() == primary.videoFrame().toImage()
    assert ctl._player is decoder and decoder.audioOutput() is audio
    assert decoder.videoSink() is primary
    ctl.programOutput.close()
    assert not secondary.videoFrame().isValid()
    assert primary.videoFrame().isValid()
    assert ctl.programOutput.toggleSelected()
    assert secondary.videoFrame().toImage() == primary.videoFrame().toImage()
    ctl.programOutput.close()


def test_invalidacao_apaga_frame_antigo_e_troca_de_modo_fecha_saida():
    ctl = player()
    sink = QVideoSink()
    ctl.programOutput.attachSink(sink)
    assert ctl.programOutput.toggleSelected()
    ctl.videoSink.setVideoFrame(frame())
    assert sink.videoFrame().isValid()
    ctl._invalidate_preview()
    assert not sink.videoFrame().isValid()
    assert ctl.programOutput.active
    ctl._set_mode("file")
    assert not ctl.programOutput.active


def test_desconexao_da_tela_fecha_saida_sem_alterar_decoder_ou_relogio():
    ctl = player()
    decoder = ctl._player
    ctl._seq_time = 7.25
    assert ctl.programOutput.toggleSelected()
    warnings = []
    ctl.errorOccurred.connect(warnings.append)
    target = _APP.screens()[ctl.programOutput.screenIndex]
    # Exercita o mesmo callback do sinal Qt sem desconectar hardware do usuário.
    ctl.programOutput._screen_removed(target)
    assert not ctl.programOutput.active and not ctl.programOutput.focused
    assert ctl._player is decoder and ctl.sequenceTime == 7.25
    assert warnings and "desconectada" in warnings[-1]


def test_tela_indisponivel_recusa_abertura_e_preserva_selecao():
    ctl = player()
    selected = ctl.programOutput.selectedIndex
    assert not ctl.programOutput.toggleScreenName("tela-inexistente")
    assert not ctl.programOutput.active
    assert ctl.programOutput.selectedIndex == selected
    assert not ctl.programOutput.selectScreen(999)


def test_sink_destruido_antes_do_controller_e_substituido_sem_callback_antigo():
    from shiboken6 import delete

    ctl = player()
    old_sink, current_sink = QVideoSink(), QVideoSink()
    ctl.programOutput.attachSink(old_sink)
    ctl.programOutput.attachSink(current_sink)
    assert ctl.programOutput.toggleSelected()
    # Destruir o sink substituído não deve apagar a referência ao sink atual.
    delete(old_sink)
    ctl.programOutput.present(frame())
    assert current_sink.videoFrame().isValid()
    delete(current_sink)
    assert ctl.programOutput._sink is None
    ctl.programOutput.clear()
    ctl.programOutput.present(frame())
    ctl.programOutput.close()
    assert ctl.programOutput.toggleSelected()
    replacement = QVideoSink()
    ctl.programOutput.attachSink(replacement)
    assert replacement.videoFrame().isValid()
    ctl.programOutput.attachSink(None)
    delete(replacement)
    ctl.programOutput.close()
