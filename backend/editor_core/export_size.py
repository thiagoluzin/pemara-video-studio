"""Orçamento de exportação em MB decimais, incluindo áudio e contêiner."""
import math


def video_budget_kbps(size_mb: float, duration: float, audio_kbps: int) -> int:
    if not math.isfinite(size_mb) or size_mb <= 0:
        raise ValueError("Informe um tamanho maior que zero, em MB.")
    if duration <= 0 or not math.isfinite(duration):
        raise ValueError("A sequência precisa ter duração para calcular o tamanho.")
    # Reserva 8% para muxing e variação do encoder, mais o buffer de 2 s.
    rate = int((size_mb * 8000 * 0.92 - audio_kbps * duration) / (duration + 2))
    if rate < 120:
        raise ValueError("Tamanho muito pequeno para esta duração. Aumente o limite em MB.")
    return min(200000, rate)
