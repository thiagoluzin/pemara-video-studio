"""Fase 3: PlayerController — transporte sem midia (suite rapida).

Playback real com arquivo gerado vive em `tests/test_media_bin.py`
(`test_bin_asset_plays_in_player`): precisa de FFmpeg, logo e lento.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
pytest.importorskip("PySide6.QtMultimedia")

from desktop.controllers.player_controller import FrameDropCounter, PlayerController  # noqa: E402
from tests import test_source_assembly_qml as source_qml_tests  # noqa: E402

player_qml_stage = source_qml_tests.stage
player_qml_files = source_qml_tests.files


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def test_preroll_ignores_frame_queued_before_seek():
    from PySide6.QtMultimedia import QVideoFrame

    _app()
    ctl = PlayerController()
    ctl._seq_time = 3.96
    ctl._composed_meta = {"fps": 25, "timeMap": [[0, 0]]}
    ctl._preroll = True
    picture = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB32)
    picture.fill(0)
    old = QVideoFrame(picture)
    old.setStartTime(40000)
    ctl._on_preview_frame(old)
    assert ctl._preroll  # O quadro de 0,04 s não conclui a busca por 3,96 s.
    requested = QVideoFrame(picture)
    requested.setStartTime(3960000)
    ctl._on_preview_frame(requested)
    assert not ctl._preroll


def test_preroll_rejects_adjacent_frame_even_when_it_is_within_one_frame():
    from PySide6.QtMultimedia import QVideoFrame

    _app()
    ctl = PlayerController()
    ctl._seq_time = .6
    ctl._composed_meta = {"fps": 20, "timeMap": [[0, 0]], "duration": 1.6}
    ctl._preroll = True
    picture = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB32)
    picture.fill(0)
    for pts in (550000, 650000):
        stale = QVideoFrame(picture)
        stale.setStartTime(pts)
        ctl._on_preview_frame(stale)
        assert ctl._preroll
    wanted = QVideoFrame(picture)
    wanted.setStartTime(600000)
    ctl._on_preview_frame(wanted)
    assert not ctl._preroll


def test_paused_preroll_does_not_change_transport_inside_frame_signal():
    from types import SimpleNamespace
    from PySide6.QtMultimedia import QVideoFrame

    _app()
    ctl = PlayerController()
    ctl._seq_time = .8
    ctl._composed_meta = {"fps": 25, "timeMap": [[0, 0]]}
    ctl._preroll = True
    actions = []
    ctl._player = SimpleNamespace(
        pause=lambda: actions.append("pause"),
        position=lambda: 800,
        setPosition=lambda ms: actions.append(ms),
    )
    picture = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB32)
    picture.fill(0)
    frame = QVideoFrame(picture)
    frame.setStartTime(800000)
    ctl._on_preview_frame(frame)
    assert actions == []  # pause() não pode ser reentrante no sinal do quadro.
    assert not ctl._preroll


def test_frame_drop_counter_uses_cfr_timestamps_and_restarts_baseline():
    counter = FrameDropCounter()
    assert counter.observe(0, 25, 0.0)
    assert counter.observe(40_000, 25, .04)
    assert counter.observe(120_000, 25, .12)
    assert (counter.received, counter.expected, counter.dropped) == (3, 4, 1)
    assert counter.measured_fps == pytest.approx(2 / .12)

    # Repetição e timestamp reiniciado não viram falsos quadros omitidos.
    assert not counter.observe(120_000, 25)
    assert not counter.observe(80_000, 25)
    assert counter.dropped == 1

    # Um seek ou pausa separa janelas sem apagar o acumulado.
    counter.reset_baseline()
    assert counter.observe(8_000_000, 25, 2.0)
    assert (counter.received, counter.expected, counter.dropped) == (4, 5, 1)
    assert counter.measurement_frames == 1
    assert counter.measured_fps == 0
    counter.reset()
    assert (counter.received, counter.expected, counter.dropped) == (0, 0, 0)


def test_drop_indicator_counts_only_frames_during_composed_sequence_playback():
    from PySide6.QtMultimedia import QVideoFrame

    _app()
    ctl = PlayerController()
    ctl._mode = "sequence"
    ctl._seq_playing = True
    ctl._composed_path = "preview.mp4"
    ctl._composed_meta = {"fps": 25}
    image = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB32)
    image.fill(0)

    for timestamp in (0, 40_000, 120_000):
        frame = QVideoFrame(image)
        frame.setStartTime(timestamp)
        ctl._on_preview_frame(frame)
    metrics = dict(ctl.frameDropMetrics)
    assert metrics["received"] == 3 and metrics["expected"] == 4
    assert metrics["dropped"] == 1 and metrics["rate"] == .25
    assert metrics["measurementFrames"] == 3
    assert metrics["measuredFps"] > 0

    ctl._seq_playing = False
    paused = QVideoFrame(image)
    paused.setStartTime(240_000)
    ctl._on_preview_frame(paused)
    assert ctl.frameDropMetrics["dropped"] == 1

    ctl.resetFrameDropMetrics()
    assert dict(ctl.frameDropMetrics) == {
        "received": 0, "expected": 0, "dropped": 0, "rate": 0.0,
        "measuredFps": 0.0, "measurementFrames": 0, "measurementSeconds": 0.0,
    }


def test_defaults_sem_midia():
    _app()
    ctl = PlayerController()
    assert ctl.property("source") == ""
    assert ctl.property("playing") is False
    assert ctl.property("position") == 0
    assert ctl.property("duration") == 0
    assert ctl.property("hasMedia") is False
    assert ctl.property("volume") == pytest.approx(0.8)
    assert ctl.property("muted") is False
    assert ctl.property("videoSink") is not None


def test_playfile_invalido_nao_quebra(tmp_path):
    _app()
    ctl = PlayerController()
    errors: list = []
    ctl.errorOccurred.connect(errors.append)
    assert ctl.playFile("") is False
    assert ctl.playFile(str(tmp_path / "nada.mp4")) is False
    assert len(errors) == 2
    assert ctl.property("playing") is False
    assert ctl.property("hasMedia") is False


def test_transporte_sem_midia_nao_quebra():
    _app()
    ctl = PlayerController()
    ctl.play()
    ctl.toggle()
    ctl.pause()
    ctl.seek(5000)
    ctl.stop()
    assert ctl.property("playing") is False
    assert ctl.property("position") == 0


def test_volume_mute():
    _app()
    ctl = PlayerController()
    ctl.setVolume(1.5)
    assert ctl.property("volume") == pytest.approx(1.0)
    ctl.setVolume(-2.0)
    assert ctl.property("volume") == pytest.approx(0.0)
    ctl.setMuted(True)
    assert ctl.property("muted") is True
    ctl.setMuted(False)
    assert ctl.property("muted") is False


def test_mpv_info_shape():
    _app()
    info = PlayerController().mpvInfo()
    assert set(info) == {"available", "dll", "mpvBinary", "pythonMpv", "backend"}
    assert info["backend"] == "qtmultimedia"


def test_probe_bin_dll_sem_mpv_rodando():
    """Probe nao importa mpv: seguro em qualquer thread (usado em --check)."""
    from engines.player.mpv_bridge import probe_mpv

    info = probe_mpv()
    assert set(info) == {"available", "dll", "mpvBinary", "pythonMpv", "backend"}


def test_player_qml_existe_e_respeita_regra():
    qml = REPO_ROOT / "desktop" / "qml" / "Player.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "VideoOutput" in text
    assert "videoSink" in text
    assert "controller" in text
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in text
    assert 'objectName: "droppedFrameIndicator"' in text
    assert 'objectName: "resetDroppedFrameIndicator"' in text
    assert 'objectName: "previewCompositionCost"' in text
    assert 'objectName: "previewFrameRate"' in text
    assert 'objectName: "decoderAccelerationStatus"' in text


# ---------------------------------------------------------------------
# Previa da TIMELINE (o defeito "poe o clipe e nao da play")
#
# O `QMediaPlayer` de verdade e substituido por um falso: o que pode errar
# aqui e a DECISAO (qual clipe, que ponto do arquivo, quando trocar), nao o
# decodificador. Tocar video real num teste unitario seria lento e dependente
# de codec — isso fica na regressao com arquivo de verdade.
# ---------------------------------------------------------------------
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink  # noqa: E402


class PlayerFalso:
    """Dublê do `QMediaPlayer`: registra o que foi pedido, na ordem.

    `playbackState()` devolve o ENUM do Qt, nao um inteiro: no PySide6 6.x
    `PlaybackState` e um `enum.Enum` de verdade, e `1 == PlayingState` da
    False. Um falso com inteiro faria o controlador parecer quebrado.
    """

    PARADO = QMediaPlayer.PlaybackState.StoppedState
    TOCANDO = QMediaPlayer.PlaybackState.PlayingState

    def __init__(self, *, posicao: int = 0, tocando: bool = False) -> None:
        self.posicao = posicao
        self.estado = self.TOCANDO if tocando else self.PARADO
        self.fonte = ""
        self.chamadas: list[tuple[str, object]] = []
        self._sink = QVideoSink()

    # -- o que o controlador chama
    def playbackState(self):
        return self.estado

    def position(self):
        return self.posicao

    def source(self):
        return QUrl.fromLocalFile(self.fonte) if self.fonte else QUrl()

    def setSource(self, url):
        self.fonte = url.toLocalFile()
        self.estado = self.PARADO
        self.chamadas.append(("source", self.fonte))

    def setPosition(self, ms):
        self.posicao = int(ms)
        self.chamadas.append(("position", int(ms)))

    def play(self):
        self.estado = self.TOCANDO
        self.chamadas.append(("play", None))

    def pause(self):
        self.estado = self.PARADO
        self.chamadas.append(("pause", None))

    def stop(self):
        self.estado = self.PARADO
        self.posicao = 0
        self.chamadas.append(("stop", None))

    def setPlaybackRate(self, rate):
        self.chamadas.append(("rate", rate))

    def setVideoSink(self, _sink):
        pass

    def videoSink(self):
        return self._sink

    def errorString(self):
        return ""

    # -- atalhos de leitura do teste
    def fontes(self) -> list[str]:
        return [valor for nome, valor in self.chamadas if nome == "source"]

    def contou(self, nome: str) -> int:
        return len([1 for chamada, _v in self.chamadas if chamada == nome])


class RelogioFalso:
    """Relogio de parede deterministico para o tempo dos VAZIOS."""

    def __init__(self, ms: int = 100) -> None:
        self.ms = ms

    def restart(self) -> int:
        return self.ms


def _clipe(
    clip_id: str,
    start: float,
    end: float,
    *,
    asset: str = "assetvid1",
    source_start: float | None = None,
    speed: float = 1.0,
    track: str = "video",
    kind: str = "video",
    audio_linked: bool = True,
):
    return {
        "clipId": clip_id,
        "track": track,
        "assetId": asset,
        "kind": kind,
        "timelineStart": start,
        "timelineEnd": end,
        "duration": (end - start) * speed,
        "sourceStart": start if source_start is None else source_start,
        "sourceEnd": end,
        "speed": speed,
        "volume": 1.0,
        "muted": False,
        "audioLinked": audio_linked,
    }


def _tracks(*clipes):
    return [{"trackId": "video", "clips": list(clipes)}]


def _preparado(*clipes, duration=None, resolver=None):
    """Controlador com player falso, resolvedor e a timeline ja carregada."""
    _app()
    ctl = PlayerController()
    falso = PlayerFalso()
    ctl._player = falso
    ctl.bindAssetResolver(resolver or (lambda asset: f"X:/midia/{asset}.mp4"))
    total = duration if duration is not None else max(c["timelineEnd"] for c in clipes)
    ctl.setSequence(_tracks(*clipes), total, 30.0)
    return ctl, falso


def _carregou(ctl):
    """Simula o `LoadedMedia` do Qt: sem ele o seek pendente nao aplica."""
    ctl._on_status_changed(QMediaPlayer.MediaStatus.LoadedMedia)
    _app().processEvents()


def test_seek_windows_reuses_url_and_keeps_latest_loading_request():
    ctl, player = _preparado(
        _clipe("vid1", 0.0, 12.0),
        resolver=lambda _: r"X:\midia\video.mp4",
    )
    ctl.seekSequence(3.96)
    ctl.seekSequence(.8)  # Ainda carregando: prevalece o pedido mais recente.
    _carregou(ctl)
    assert player.position() == 800
    ctl.seekSequence(3.96)
    ctl.seekSequence(.8)
    assert player.position() == 800
    assert player.contou("source") == 1
    assert player.contou("play") == 0


def test_colocar_clipe_na_timeline_ja_deixa_a_previa_pronta():
    """O defeito do usuario: clipe na timeline e o play nao fazia nada."""
    ctl, _falso = _preparado(_clipe("vid1", 0.0, 5.0))
    assert ctl.property("mode") == "sequence"
    assert ctl.property("hasMedia") is True
    assert ctl.property("duration") == 5000


def test_play_sequence_carrega_a_fonte_e_toca():
    ctl, falso = _preparado(_clipe("vid1", 0.0, 5.0))
    assert ctl.playSequence() is True
    _carregou(ctl)
    assert falso.fontes() == ["X:/midia/assetvid1.mp4"]
    assert ("position", 0) in falso.chamadas
    assert falso.contou("play") >= 1
    assert ctl.property("sequencePlaying") is True


def test_playhead_segue_o_decodificador_em_tempo_real():
    ctl, falso = _preparado(_clipe("vid1", 0.0, 5.0))
    ctl.playSequence()
    _carregou(ctl)
    falso.posicao = 3000  # o decodificador chegou em 3 s do arquivo
    ctl._on_tick()
    assert ctl.property("sequenceTime") == pytest.approx(3.0)


def test_jkl_forward_and_shuttle_accelerate_and_pause_resets_rate():
    ctl, falso = _preparado(_clipe("vid1", 0.0, 5.0))
    assert ctl.jklForward()
    assert ctl.transportLabel == "1×"
    _carregou(ctl)
    assert ctl.jklForward()
    assert ctl.transportLabel == "2×"
    assert ctl.jklForward()
    assert ctl.transportLabel == "4×"
    assert ctl.jklForward()
    assert ctl.transportLabel == "4×"
    rates = [value for name, value in falso.chamadas if name == "rate"]
    assert 1.0 in rates and 2.0 in rates and 4.0 in rates
    assert rates[-1] == 4.0

    ctl.pauseSequence()
    assert not ctl.sequencePlaying
    assert ctl.transportLabel == ""
    assert [value for name, value in falso.chamadas if name == "rate"][-1] == 1.0


def test_jkl_reverse_mutes_audio_crosses_gaps_and_stops_at_zero():
    ctl, _falso = _preparado(
        _clipe("first", 0.0, 1.0),
        _clipe("second", 2.0, 4.0),
        duration=4.0,
    )
    ctl._seq_time = 2.1  # começa no segundo clipe
    assert ctl.jklReverse()
    assert ctl.transportLabel == "−1× · sem áudio"
    assert ctl._audio.isMuted()

    ctl._advance_reverse(.2)
    assert ctl.sequenceTime == pytest.approx(1.9)
    assert ctl._active is None  # cruzou para o gap sem avançar o áudio
    assert ctl._audio.isMuted()

    ctl._advance_reverse(1.0)
    assert ctl.sequenceTime == pytest.approx(.9)
    assert ctl._active is not None and ctl._active.clip_id == "first"
    assert ctl._audio.isMuted()

    ctl._advance_reverse(2.0)
    assert ctl.sequenceTime == 0.0
    assert not ctl.sequencePlaying
    assert ctl.transportLabel == ""
    assert not ctl._audio.isMuted()


def test_forward_shuttle_advances_wall_clock_gaps_at_selected_rate():
    ctl, _falso = _preparado(
        _clipe("first", 0.0, 1.0),
        _clipe("second", 3.0, 5.0),
        duration=5.0,
    )
    ctl._seq_time = 1.0
    assert ctl.shuttleForward()
    assert ctl.transportLabel == "2×"
    ctl._clock = RelogioFalso(100)
    ctl._on_tick()
    assert ctl.sequenceTime == pytest.approx(1.2)
    ctl.pauseSequence()


def test_reverse_shuttle_rate_accelerates_and_drop_counter_ignores_seeks():
    ctl, _falso = _preparado(_clipe("vid1", 0.0, 5.0))
    assert ctl.shuttleReverse()
    assert ctl.transportLabel == "−2× · sem áudio"
    assert ctl.shuttleReverse()
    assert ctl.transportLabel == "−4× · sem áudio"
    ctl.pauseSequence()

    ctl._mode = "sequence"
    ctl._seq_playing = True
    ctl._composed_path = "preview.mp4"
    ctl._composed_meta = {"fps": 25}
    ctl._jkl_direction = -1
    from PySide6.QtMultimedia import QVideoFrame

    image = QtGui.QImage(16, 16, QtGui.QImage.Format.Format_RGB32)
    frame = QVideoFrame(image)
    frame.setStartTime(0)
    ctl._on_preview_frame(frame)
    assert ctl.frameDropMetrics["expected"] == 0
    ctl.pauseSequence()


def test_preview_invalidation_preserves_active_jkl_transport():
    from types import SimpleNamespace

    ctl, _falso = _preparado(_clipe("vid1", 0.0, 5.0))
    ctl._preview = SimpleNamespace(managed=False)
    ctl._mode = "sequence"
    ctl._seq_playing = True
    ctl._jkl_direction = -1
    ctl._jkl_rate_index = 1
    ctl._jkl_rate = 2.0
    ctl._composed_path = "preview.mp4"

    ctl._invalidate_preview()

    assert ctl._resume_preview
    assert not ctl._seq_playing
    assert ctl.transportLabel == "−2× · sem áudio"


def test_fim_normal_nao_vira_timeout():
    ctl, _ = _preparado(_clipe("vid1", 0.0, 2.0))
    errors = []
    ctl.errorOccurred.connect(errors.append)
    ctl.playSequence()
    _carregou(ctl)
    ctl._on_status_changed(QMediaPlayer.MediaStatus.EndOfMedia)
    assert ctl.sequenceTime == 2.0
    assert not ctl.sequencePlaying
    ctl._on_tick()
    assert errors == []


def test_playhead_respeita_a_velocidade_do_clipe():
    ctl, falso = _preparado(_clipe("vid1", 0.0, 5.0, speed=2.0))
    ctl.playSequence()
    _carregou(ctl)
    falso.posicao = 3000
    ctl._on_tick()
    assert ctl.property("sequenceTime") == pytest.approx(1.5)


def test_vazio_para_o_player_e_o_tempo_corre_no_relogio():
    ctl, falso = _preparado(
        _clipe("a", 0.0, 5.0), _clipe("b", 8.0, 12.0, source_start=0.0), duration=12.0
    )
    ctl._clock = RelogioFalso(100)
    ctl.seekSequence(5.0)  # inicio do vazio
    ctl.playSequence()
    ctl._on_tick()
    assert ctl.property("sequenceTime") == pytest.approx(5.1)
    assert falso.contou("pause") >= 1


def test_emenda_do_mesmo_arquivo_nao_recarrega():
    """Corte no meio: o segundo pedaco continua no MESMO decodificador.

    Recarregar daria um engasgo em cada emenda. A prova e o SILENCIO: nenhum
    `setPosition` novo no instante da troca — o decodificador ja esta no
    ponto certo. So contar `setSource` nao bastaria: como a fonte e a mesma,
    o controlador tambem nao recarregaria pelo outro caminho, e o teste
    passaria com o defeito presente.
    """
    ctl, falso = _preparado(
        _clipe("a", 0.0, 5.0, source_start=0.0),
        _clipe("b", 5.0, 9.0, source_start=5.0),
        duration=9.0,
    )
    ctl.playSequence()
    _carregou(ctl)
    assert falso.fontes() == ["X:/midia/assetvid1.mp4"]
    seeks_antes = falso.contou("position")
    falso.posicao = 5000
    ctl._on_tick()
    assert ctl.property("sequenceTime") == pytest.approx(5.0)
    assert ctl._active.clip_id == "b"  # trocou de clipe
    assert falso.fontes() == ["X:/midia/assetvid1.mp4"]  # nao recarregou
    assert falso.contou("position") == seeks_antes  # nem reposicionou


def test_trocar_de_arquivo_carrega_a_nova_fonte():
    ctl, falso = _preparado(
        _clipe("a", 0.0, 5.0, asset="assetvid1"),
        _clipe("b", 5.0, 9.0, asset="assetvid2", source_start=0.0),
        duration=9.0,
    )
    ctl.playSequence()
    _carregou(ctl)
    falso.posicao = 5000
    ctl._on_tick()
    _carregou(ctl)
    assert falso.fontes() == ["X:/midia/assetvid1.mp4", "X:/midia/assetvid2.mp4"]


def test_playhead_espera_a_fonte_carregar():
    """Trocar de fonte leva tempo; o cursor NAO pode correr sozinho.

    Se o relogio de parede andasse enquanto o decodificador carrega o arquivo
    novo, a barra chegaria ao fim antes da imagem aparecer.
    """
    ctl, falso = _preparado(
        _clipe("a", 0.0, 5.0, asset="assetvid1"),
        _clipe("b", 5.0, 9.0, asset="assetvid2", source_start=0.0),
        duration=9.0,
    )
    ctl.playSequence()
    _carregou(ctl)
    falso.posicao = 5000
    ctl._on_tick()  # chega na emenda: troca de arquivo, fonte carregando
    assert falso.estado == PlayerFalso.PARADO
    assert ctl.property("sequenceTime") == pytest.approx(5.0)
    ctl._clock = RelogioFalso(500)
    ctl._on_tick()
    assert ctl.property("sequenceTime") == pytest.approx(5.0)  # esperou


def test_fonte_que_nao_abre_nao_trava_a_previa():
    """Arquivo que nunca carrega: espera o limite e SEGUE, com aviso."""
    ctl, falso = _preparado(
        _clipe("a", 0.0, 5.0, asset="assetvid1"),
        _clipe("b", 5.0, 9.0, asset="assetvid2", source_start=0.0),
        duration=9.0,
    )
    avisos: list[str] = []
    ctl.errorOccurred.connect(avisos.append)
    ctl.playSequence()
    _carregou(ctl)
    falso.posicao = 5000
    ctl._on_tick()  # troca para o assetvid2, que nunca carrega
    ctl._clock = RelogioFalso(1000)
    ctl._on_tick()  # 1 s esperando
    assert avisos == []
    ctl._on_tick()  # 2 s: estourou o limite, o clipe sai da fila
    assert avisos and "carregar" in avisos[-1]
    ctl._on_tick()  # agora o tempo corre
    assert ctl.property("sequenceTime") > 5.0


def test_fim_da_sequencia_para_no_ultimo_frame():
    ctl, falso = _preparado(_clipe("vid1", 0.0, 5.0))
    ctl.playSequence()
    _carregou(ctl)
    falso.posicao = 6000  # passou do fim
    ctl._on_tick()
    assert ctl.property("sequencePlaying") is False
    assert ctl.property("sequenceTime") == pytest.approx(5.0)


def test_seek_com_o_player_parado_mostra_o_quadro_sem_tocar():
    ctl, falso = _preparado(_clipe("vid1", 2.0, 7.0, source_start=10.0))
    ctl.seekSequence(3.0)
    _carregou(ctl)
    assert ("position", 11000) in falso.chamadas
    assert falso.estado == PlayerFalso.PARADO  # scrub, nao play
    assert ctl.property("sequenceTime") == pytest.approx(3.0)


def test_stop_volta_para_o_comeco():
    ctl, _falso = _preparado(_clipe("vid1", 0.0, 5.0))
    ctl.seekSequence(3.0)
    positions = []
    ctl.positionChanged.connect(lambda: positions.append(ctl.position))
    ctl.stopSequence()
    assert ctl.property("sequenceTime") == pytest.approx(0.0)
    assert ctl.property("sequencePlaying") is False
    assert positions[-1] == 0


def test_troca_projeto_notifica_posicao_e_duracao_sem_decoder():
    class PreviewFalso:
        _project_id = "anterior"
        managed = False

        def setProjectId(self, project_id):
            self._project_id = project_id

        def setPlaybackActive(self, _active):
            pass

    ctl, _falso = _preparado(_clipe("vid1", 0.0, 20.0))
    ctl.seekSequence(15.0)
    ctl._preview = PreviewFalso()
    positions, durations = [], []
    ctl.positionChanged.connect(lambda: positions.append(ctl.position))
    ctl.durationChanged.connect(lambda: durations.append(ctl.duration))
    ctl.setProjectId("vertical")
    assert positions[-1] == 0
    assert durations[-1] == 0
    ctl._preview = None
    ctl.setSequence(_tracks(_clipe("vid2", 0.0, 10.0)), 10.0, 60.0)
    assert positions[-1] == 0
    assert durations[-1] == 10000


def test_encurtar_e_reiniciar_sequencia_notifica_transporte():
    ctl, _falso = _preparado(_clipe("vid1", 0.0, 20.0))
    ctl.seekSequence(15.0)
    positions, durations = [], []
    ctl.positionChanged.connect(lambda: positions.append(ctl.position))
    ctl.durationChanged.connect(lambda: durations.append(ctl.duration))
    ctl.setSequence(_tracks(_clipe("vid1", 0.0, 5.0)), 5.0, 30.0)
    assert positions[-1] == 5000
    assert durations[-1] == 5000
    ctl.playSequence()
    assert positions[-1] == 0
    ctl.pauseSequence()


def test_sequencia_vazia_nao_entra_em_modo_timeline():
    _app()
    ctl = PlayerController()
    erros: list[str] = []
    ctl.errorOccurred.connect(erros.append)
    ctl.setSequence([], 0.0, 30.0)
    assert ctl.property("mode") == "file"
    assert ctl.property("hasMedia") is False
    assert ctl.playSequence() is False
    assert erros and "vazia" in erros[-1]


def test_sem_resolvedor_avisa_e_nao_quebra():
    _app()
    ctl = PlayerController()
    falso = PlayerFalso()
    ctl._player = falso
    erros: list[str] = []
    ctl.errorOccurred.connect(erros.append)
    ctl.setSequence(_tracks(_clipe("vid1", 0.0, 5.0)), 5.0, 30.0)
    ctl.playSequence()
    assert erros and "nao encontrado" in erros[-1]
    assert falso.fontes() == []


def test_audio_desvinculado_silencia_a_saida_da_previa():
    ctl, _falso = _preparado(_clipe("vid1", 0.0, 5.0, audio_linked=False))
    ctl.seekSequence(1.0)
    assert ctl._audio.isMuted() is True
    ctl2, _f2 = _preparado(_clipe("vid1", 0.0, 5.0))
    ctl2.seekSequence(1.0)
    assert ctl2._audio.isMuted() is False


def test_mudo_do_usuario_nao_e_desfeito_pelo_clipe():
    ctl, _falso = _preparado(_clipe("vid1", 0.0, 5.0))
    ctl.setMuted(True)
    ctl.seekSequence(1.0)
    assert ctl.property("muted") is True
    assert ctl._audio.isMuted() is True


def test_frame_at_alinha_ao_frame_do_projeto():
    ctl, _falso = _preparado(_clipe("vid1", 0.0, 5.0))
    assert ctl.frameAt(1.017) == pytest.approx(1.0)  # 30 fps: piso do frame
    assert ctl.frameAt(99.0) == pytest.approx(5.0)  # clamp na duracao


def test_modo_arquivo_da_biblioteca_continua_valendo(tmp_path):
    _app()
    ctl = PlayerController()
    arquivo = tmp_path / "clipe.mp4"
    arquivo.write_bytes(b"\x00")
    assert ctl.playFile(str(arquivo)) is True
    assert ctl.property("mode") == "file"
    assert ctl.property("source") == str(arquivo)


def test_editar_a_timeline_nao_interrompe_a_reproducao():
    """setSequence roda a cada edicao; nao pode parar o video na cara."""
    ctl, falso = _preparado(_clipe("vid1", 0.0, 5.0))
    ctl.playSequence()
    _carregou(ctl)
    falso.posicao = 2000
    ctl._on_tick()
    ctl.setSequence(_tracks(_clipe("vid1", 0.0, 5.0)), 5.0, 30.0)
    assert ctl.property("sequencePlaying") is True
    assert ctl.property("sequenceTime") == pytest.approx(2.0)


@pytest.mark.ffmpeg
def test_timeline_qml_pede_a_previa_e_o_espaco_toca(player_qml_stage, player_qml_files, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtMultimedia import QMediaPlayer
    from tests.test_commands_desktop import evaluate, key
    from tests.test_media_remove_qml import wait

    stage = player_qml_stage
    pid, _, _, _, source_player = source_qml_tests.open_source(stage, player_qml_files, tmp_path)
    evaluate(stage, 'abaMonitor = 0; contentItem.forceActiveFocus()')
    timeline, program = stage['timelineController'], stage['playerController']
    before = stage['suite']._project_path(pid).read_bytes()
    initial = timeline.playhead
    key(stage, Qt.Key_Space)
    wait(lambda: program.sequencePlaying)
    wait(lambda: program._player.playbackState() == QMediaPlayer.PlayingState
         and program.videoSink.videoFrame().isValid())
    wait(lambda: program.sequenceTime > initial + .1)
    assert timeline.playhead > initial
    assert source_player.property('playbackState') != QMediaPlayer.PlayingState
    key(stage, Qt.Key_K)
    wait(lambda: not program.sequencePlaying)
    assert stage['suite']._project_path(pid).read_bytes() == before
    assert not stage['warnings'], stage['warnings']
