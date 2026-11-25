"""Scene Text — elementos presos ao espaco da filmagem (FASE 22).

Separado do HyperFrames (motion graphics). Ordem do plano: planar e
objeto primeiro; depth/occlusao/lighting depois (nao registrados ainda).

Pipeline desta fase: VIDEO -> TRACKING (template matching OpenCV) ->
CALLOUT (drawbox por trechos via enable=between) -> asset de video.
Sem modelo generativo: posicao vem do tracking real.
"""

from __future__ import annotations
