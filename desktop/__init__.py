"""Pemara Video Studio — interface desktop nativa (Fase 1, secao 88+).

Regra de dependencia do plano (secao 120):

    QML -> Controller -> Tool/Core -> Engine

* `desktop/controllers/`: camada entre QML e EditorSuite. QML nunca
  importa modulos do backend diretamente; controllers expoem
  slots/properties/signals Qt.
* `desktop/models/`: TimelineModel/Qt derivado do estado do projeto.
* `desktop/qml/`: Main, Welcome, MediaBin, Player, Timeline, Inspector,
  CopilotPanel, JobPanel, ExportDialog, Settings, SetupWizard.

Fase 1 começa aqui: janela Qt que instancia `PemaraEditorSuite`
direto via `app.bootstrap.create_suite`, sem FastAPI.
"""

from __future__ import annotations
