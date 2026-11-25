"""Playhead — o cursor temporal (secao 11).

Regras que este modulo concentra:

* o playhead anda LIVRE. O ima nao o impede de funcionar -- quando o ima
  esta ligado, ele apenas sugere uma fronteira proxima, e a decisao de
  aceitar essa sugestao e de quem chama;
* ele nunca passa de zero nem da duracao conhecida da sequencia;
* opcionalmente ele "trava" na fronteira de frame (`quantize`), que e o
  comportamento util ao posicionar um corte.

Puro: sem Qt, sem disco, sem timer.
"""

from __future__ import annotations

from typing import Any

from .time_model import (
    DEFAULT_FPS,
    frame_to_time,
    normalize_fps,
    quantize_time,
    time_to_frame,
)

# O playhead nao tem duracao propria: quando o projeto nao informa duracao,
# este e o teto para nao deixar o cursor ir ao infinito.
FALLBACK_DURATION = 86400.0


class Playhead:
    __slots__ = ("_time", "_fps", "_duration", "_quantized")

    def __init__(
        self,
        time: Any = 0.0,
        *,
        fps: Any = DEFAULT_FPS,
        duration: Any = 0.0,
        quantized: bool = False,
    ) -> None:
        self._fps = normalize_fps(fps)
        self._duration = max(0.0, _num(duration))
        self._quantized = bool(quantized)
        self._time = self._clamp(_num(time))
        if self._quantized:
            self._time = quantize_time(self._time, self._fps, mode="round")

    # -- leitura ------------------------------------------------------
    @property
    def time(self) -> float:
        return self._time

    @property
    def frame(self) -> int:
        return time_to_frame(self._time, self._fps, mode="floor")

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def quantized(self) -> bool:
        """O playhead esta preso a fronteira de frame?"""
        return self._quantized

    def _clamp(self, value: float) -> float:
        ceiling = self._duration if self._duration > 0.0 else FALLBACK_DURATION
        return max(0.0, min(ceiling, value))

    # -- configuracao -------------------------------------------------
    def set_fps(self, fps: Any) -> None:
        self._fps = normalize_fps(fps)
        if self._quantized:
            self._time = quantize_time(self._time, self._fps, mode="round")

    def set_duration(self, duration: Any) -> bool:
        """A duracao mudou (clipe adicionado/removido): reencaixa o cursor.

        Devolve True quando o playhead se moveu -- o QML precisa redesenhar
        a linha, e um sinal a mais por nada custa um frame de repintura.
        """
        previous = self._time
        self._duration = max(0.0, _num(duration))
        self._time = self._clamp(self._time)
        return self._time != previous

    def set_quantized(self, quantized: Any) -> bool:
        value = bool(quantized)
        if value == self._quantized:
            return False
        self._quantized = value
        if value:
            self._time = quantize_time(self._time, self._fps, mode="round")
        return True

    # -- movimento ----------------------------------------------------
    def set(self, time: Any, *, quantize: Any = None) -> bool:
        """Move o cursor. `quantize` sobrepoe o modo preso-a-frame."""
        want_quantize = self._quantized if quantize is None else bool(quantize)
        value = _num(time)
        if want_quantize:
            value = quantize_time(value, self._fps, mode="round")
        value = self._clamp(value)
        if value == self._time:
            return False
        self._time = value
        return True

    def step(self, frames: Any) -> bool:
        """Anda N frames (negativo volta). Usado pelas setas do teclado."""
        try:
            count = int(frames)
        except (TypeError, ValueError):
            return False
        if count == 0:
            return False
        target = frame_to_time(self.frame + count, self._fps)
        return self.set(target)

    def at_end(self, tolerance: float = 1e-6) -> bool:
        return self._duration > 0.0 and self._time >= self._duration - tolerance


def _num(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float(default)
    if result != result:  # NaN
        return float(default)
    return result
