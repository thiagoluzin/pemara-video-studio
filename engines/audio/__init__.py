"""Motor de audio (FASE 18, secao 64 do plano).

Operacoes nao-destrutivas via FFmpeg: normalize, denoise, silence,
compressor, limiter e ducking (sidechain). `filters.py` monta a cadeia
`-af` (pura, testavel sem FFmpeg); `processor.py` executa e analisa
(silencios, loudness). Caps: entrada <= 6 s? Nao — audios longos
sao legitimos; timeout de 10 min por job.
"""

from __future__ import annotations
