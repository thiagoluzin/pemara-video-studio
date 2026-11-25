"""Modelo temporal unico da timeline (FASE A da correcao).

Regra que este modulo existe para impor:

* a timeline **nao tem posicao em pixels**. Tempo e a unica grandeza real;
  pixel e uma PROJECAO do tempo, e a projecao mora toda aqui;
* conversao frame <-> tempo tambem mora toda aqui. Nenhum componente
  calcula `1/fps` por conta propria -- era assim que o corte deixava de ser
  frame-accurate sem ninguem perceber.

Por que a unidade e float de segundos e nao ticks inteiros: o projeto ja
persiste segundos em JSON (`timelineStart`, `duration`, `sourceStart`), e
trocar a unidade de gravacao invalidaria todo projeto salvo. O que a secao 2
do plano pede -- "unidade temporal unica" -- e satisfeito por ter **uma**
conversao centralizada, e nao por trocar o tipo do dado. Ticks existem como
representacao canonica para comparacao exata (`time_to_ticks`), usada quando
igualdade de tempo importa (juncao de clipes, deduplicacao de alvos de snap).
"""

from __future__ import annotations

import math
from typing import Any, Optional

# Ticks por segundo: 1 us. Escolhido para caber qualquer fps comercial
# (inclusive 23.976) sem erro de arredondamento visivel.
TICKS_PER_SECOND = 1_000_000

DEFAULT_FPS = 30.0
MIN_FPS = 1.0
MAX_FPS = 120.0

# Faixa de zoom aceita (px por segundo). O piso NAO e um epsilon: a
# tolerancia do ima e em PIXELS, entao com zoom quase zero ela viraria
# dezenas de segundos e o clipe "grudaria" em qualquer posicao -- pior que
# nao ter ima. 15 px/s e o minimo real do slider da Timeline.qml.
MIN_PX_PER_SECOND = 15.0
MAX_PX_PER_SECOND = 4000.0

# Tolerancia de comparacao de tempo. 1 us e a resolucao dos ticks; abaixo
# disso a diferenca e ruido de ponto flutuante.
EPSILON = 1.0 / TICKS_PER_SECOND

# O tempo trafega arredondado a 6 decimais (e o formato do `project.json`),
# entao o erro de representacao e de ate 5e-7 s. Em frames isso importa:
# `5.033333 * 30` da 150,99999 e nao 151, e sem margem o PISO caia um frame
# abaixo. Como a quantizacao acontece duas vezes no caminho normal (o arrasto
# quantiza o candidato para o ima, o `moveClip` quantiza de novo para gravar),
# a segunda passada arrastava o clipe um frame para tras sozinho -- o clipe
# "andava" ao soltar sem ninguem tocar nele. A margem e o erro maximo do
# tempo convertido em frames.
TOLERANCIA_TEMPO = 5e-7


def _tolerancia_frames(fps: float) -> float:
    """Erro de representacao do tempo, medido em frames."""
    return max(1e-9, TOLERANCIA_TEMPO * fps)


def normalize_fps(value: Any, default: float = DEFAULT_FPS) -> float:
    """fps utilizavel: finito e dentro da faixa que o FFmpeg aceita."""
    try:
        fps = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(fps) or fps <= 0.0:
        return float(default)
    return max(MIN_FPS, min(MAX_FPS, fps))


def frame_to_time(frame: Any, fps: Any) -> float:
    """Tempo (s) da fronteira do frame `frame`."""
    rate = normalize_fps(fps)
    try:
        index = int(frame)
    except (TypeError, ValueError):
        index = 0
    return max(0.0, index) / rate


def time_to_frame(time: Any, fps: Any, *, mode: str = "floor") -> int:
    """Indice do frame que contem `time`.

    `mode`:
      * `"floor"`  -- o frame em que o tempo cai (fronteira <= tempo);
      * `"round"`  -- o frame mais proximo (usado ao encaixar o playhead);
      * `"ceil"`   -- a primeira fronteira >= tempo (usado para nao cortar
        antes do ponto pedido pelo usuario).

    A conversao e IDEMPOTENTE: quantizar um tempo ja quantizado devolve o
    mesmo frame. Sem isso o tempo de 6 decimais do projeto (`5.033333`) caia
    um frame abaixo na segunda passada.
    """
    rate = normalize_fps(fps)
    try:
        value = float(time)
    except (TypeError, ValueError):
        value = 0.0
    if not math.isfinite(value) or value <= 0.0:
        return 0
    exact = value * rate
    tolerance = _tolerancia_frames(rate)
    if mode == "round":
        index = int(math.floor(exact + 0.5))
    elif mode == "ceil":
        index = int(math.ceil(exact - tolerance))
    else:
        index = int(math.floor(exact + tolerance))
    return max(0, index)


def quantize_time(time: Any, fps: Any, *, mode: str = "floor") -> float:
    """Tempo alinhado a fronteira de frame (secao 12)."""
    return frame_to_time(time_to_frame(time, fps, mode=mode), fps)


def snap_to_frame(time: Any, fps: Any) -> float:
    """Fronteira de frame mais proxima."""
    return quantize_time(time, fps, mode="round")


def is_frame_aligned(time: Any, fps: Any) -> bool:
    """O tempo esta em cima de uma fronteira de frame?"""
    rate = normalize_fps(fps)
    try:
        value = float(time)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(value) or value < 0.0:
        return False
    return abs(value * rate - round(value * rate)) < 1e-6


def time_to_ticks(time: Any) -> int:
    """Representacao inteira canonica (comparacao exata)."""
    try:
        value = float(time)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(value):
        return 0
    return int(round(value * TICKS_PER_SECOND))


def ticks_to_time(ticks: Any) -> float:
    try:
        value = int(ticks)
    except (TypeError, ValueError):
        return 0.0
    return value / TICKS_PER_SECOND


def same_time(left: Any, right: Any, tolerance: float = EPSILON) -> bool:
    """Igualdade de tempo tolerante a ruido de float."""
    return abs(_as_float(left) - _as_float(right)) <= tolerance


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(result):
        return float(default)
    return result


class TimeMapper:
    """Projecao tempo <-> pixel, com o zoom no unico lugar que pode estar.

    Antes o zoom era lido em varios pontos (o slider da Timeline, o snap, o
    posicionamento dos clipes) e cada um refazia `tempo * pxPorSegundo`.
    Aqui ha uma conta so, e o `set_zoom` mantem um ponto fixo da tela -- que
    e o que faz o zoom "no mouse" em vez de "no canto".
    """

    __slots__ = ("_px_per_second", "_origin_px")

    def __init__(self, px_per_second: float = 60.0, origin_px: float = 0.0) -> None:
        self._px_per_second = self._clamp_zoom(px_per_second)
        self._origin_px = _as_float(origin_px)

    @staticmethod
    def _clamp_zoom(value: Any) -> float:
        zoom = _as_float(value, 60.0)
        return max(MIN_PX_PER_SECOND, min(MAX_PX_PER_SECOND, zoom))

    @property
    def px_per_second(self) -> float:
        return self._px_per_second

    @property
    def origin_px(self) -> float:
        return self._origin_px

    def set_origin(self, origin_px: Any) -> None:
        self._origin_px = _as_float(origin_px)

    def set_zoom(
        self,
        px_per_second: Any,
        *,
        anchor_px: Optional[float] = None,
        anchor_time: Optional[float] = None,
    ) -> None:
        """Troca o zoom mantendo `anchor_time` sob `anchor_px`.

        Sem ancora o zoom muda em torno do canto esquerdo, e o clipe que o
        usuario estava olhando sai da tela -- o defeito classico de zoom em
        timeline.
        """
        if anchor_time is not None and anchor_px is not None:
            time_under_anchor = _as_float(anchor_time)
            new_zoom = self._clamp_zoom(px_per_second)
            self._origin_px = _as_float(anchor_px) - time_under_anchor * new_zoom
            self._px_per_second = new_zoom
            return
        self._px_per_second = self._clamp_zoom(px_per_second)

    def time_to_pixel(self, time: Any) -> float:
        return self._origin_px + _as_float(time) * self._px_per_second

    def pixel_to_time(self, pixel: Any) -> float:
        return max(0.0, (_as_float(pixel) - self._origin_px) / self._px_per_second)

    def pixel_to_time_unclamped(self, pixel: Any) -> float:
        """Como `pixel_to_time`, mas deixa passar valor negativo.

        Usado no arrasto: o clipe pode sair pela esquerda da tela, e o
        controlador e quem decide travar em zero -- se a projecao cortasse
        antes, o arrasto para a esquerda ficaria "sem reacao".
        """
        return (_as_float(pixel) - self._origin_px) / self._px_per_second

    def seconds_to_pixels(self, seconds: Any) -> float:
        return _as_float(seconds) * self._px_per_second

    def pixels_to_seconds(self, pixels: Any) -> float:
        """Delta de pixel -> delta de tempo (para a tolerancia do ima)."""
        return _as_float(pixels) / self._px_per_second
