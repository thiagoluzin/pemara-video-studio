"""Pemara Video Studio — camada de aplicacao desktop (Fase 0).

Este pacote e o futuro ponto de entrada do `PemaraVideoStudio.exe`.
Regra do plano de migracao: QML -> Controller -> Core/Tool -> Engine.
Nada aqui importa FastAPI; `backend/server.py` vira API opcional.
"""

from __future__ import annotations
