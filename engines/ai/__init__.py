"""AI Video Bridge (FASE 23, secao 105 do plano).

H3, LTX, Wan e ComfyUI atras de UMA ponte com sonda. QML jamais chama
esses motores direto (secao 120): quando um dia houver UI, ela consulta
`probe_all()` e so oferece o que esta `available`. Sem motor = sem botao
(REGRA 5: nada fake). Geração real entra quando houver endpoint local.
"""

from __future__ import annotations
