"""Cache de midia do editor (FASE 13, secoes 27-28 do plano).

Thumbnails e waveforms sao derivados baratos: gerados UMA vez e lidos
do disco depois. Nunca recalcular ao abrir o projeto. Raiz do cache:
`<data_root>/cache/{thumbnails,waveforms}/<assetId>.*`.
"""

from __future__ import annotations
