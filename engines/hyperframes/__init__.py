"""HyperFrames — motion graphics programatico, headless (FASES 19-20).

Motor OFICIAL (Remotion fora do nucleo). Tudo renderizado com FFmpeg
(drawtext/drawbox/color): nenhum Chromium visivel, nenhuma janela de
browser — mesmo que um dia o runtime use Chromium, sera headless.

Dois modos (secoes 56-57):
* TEMPLATE (padrao): `template + dados` validados. Edicao = trocar
  parametros e re-renderizar (o asset guarda template+parameters, NAO
  so o mp4 — secao 55).
* CREATIVE (FASE 21): composicao gerada passa por sandbox+validacao+preview.
"""

from __future__ import annotations
