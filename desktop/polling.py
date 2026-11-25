"""Intervalo dos pollers dos controllers.

Os testes de maquina de estados esperam o poller disparar; com 1000 ms, cada
espera custa ~1 s e a suite fica lenta. `PVS_POLL_MS` permite encurtar o
intervalo SO em teste (a suite exporta ~20 ms), sem mudar o comportamento
padrao em producao.

Uso: `self._poller.setInterval(poll_interval(1000))`.
"""

from __future__ import annotations

import os

__all__ = ["poll_interval"]


def poll_interval(default_ms: int) -> int:
    """Intervalo em ms; `PVS_POLL_MS` (se valido) assume, limitado ao default.

    Nunca aumenta o intervalo pedido: so pode encurtar, para nao mascarar
    polls lentos de verdade.
    """
    try:
        pedido = int(os.environ.get("PVS_POLL_MS", "") or 0)
    except (TypeError, ValueError):
        pedido = 0
    if pedido <= 0:
        return int(default_ms)
    return max(1, min(pedido, int(default_ms)))
