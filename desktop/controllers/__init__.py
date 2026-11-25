"""Controllers Qt — unica ponte entre QML e EditorSuite (plano, secao 120).

Regra: `QML -> Controller -> Tool/Core -> Engine`. QML nunca importa
modulos do backend; controllers expoem slots/properties/signals.
"""

from __future__ import annotations
