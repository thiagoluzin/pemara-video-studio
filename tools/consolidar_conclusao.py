"""Gera a lista unica de conclusao a partir da matriz historica reconciliada.

Entrada: o JSON de 10/10 (166 criterios) e o mapa de reconciliacao deste
arquivo. Saida: um Markdown unico (docs/CONCLUSAO-CONSOLIDADA-*.md) e o
JSON equivalente. Nao aprova nada por inferencia: o mapa so promove um
criterio quando existe prova objetiva no repositorio.

Regras que o gerador garante (falha com codigo 1 se nao valer):
- cada criterio tem referencias de modulos e testes proprias (nada herdado
  da linha anterior);
- toda evidencia citada como caminho tem de existir no disco;
- os 166 IDs sao unicos e as contagens por estado batem com as tabelas.

Uso:  python tools/consolidar_conclusao.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
HISTORICO = ROOT / "docs/reports/MATRIZ-ACEITE-PVS-VOICE-2026-10-10.json"
DATA = "2026-10-20"
REVISAO = "2026-10-31"

# ---------------------------------------------------------------------------
# Estados unicos do contrato.
ESTADOS = {
    "entregue": "Implementado e verificado com prova objetiva no repositório.",
    "entregue parcial": "O caminho existe e foi verificado; falta uma parte do critério.",
    "homologação humana pendente": "Implementado e verificado tecnicamente; falta aprovação humana (auditiva ou física).",
    "evidência histórica": "Há prova em revisão anterior; não foi revalidada nos bytes atuais.",
    "pendente": "Não implementado ou não verificado.",
    "adiado": "Adiado por decisão registrada.",
}

# Estado herdado da matriz de 10/10 quando o criterio nao foi tocado aqui.
HERANCA = {
    "installed_evidence_verified": "entregue",
    "partial_revision_evidence": "entregue parcial",
    "historical_evidence_recorded": "evidência histórica",
    "pending_reconciliation": "pendente",
    "deferred_extension": "adiado",
}

# Quem pode fechar cada lacuna especifica.
RESPONSAVEL = {
    "V03.05": "humano (escuta)",
    "V06.01": "corpus (textos e referencias)",
    "V06.02": "humano (escuta)",
    "V06.03": "corpus (textos e referencias)",
    "V06.04": "corpus (textos e referencias)",
    "V06.07": "humano (escuta)",
    "V07.02": "implementação",
    "V08.05": "humano (escuta) e videos reais",
    "P127": "corpus (textos e referencias)",
    "P129": "corpus (rotulos)",
    "P200": "humano (microfone)",
    "P201": "humano (microfone)",
    "F08.02": "humano (microfone)",
    "F08.03": "humano (microfone e medicao de latencia)",
    "F08.04": "humano (troca de dispositivo)",
    "P202": "humano (microfone)",
}

DELIVERY = "docs/ENTREGA-FINAL-VOZ-EDITOR-2026-10-16.md"
CORRECAO = "docs/ENTREGA-CORRECAO-500-CENAS-2026-10-20.md"
CORRECAO_RECEBIDO = "docs/reports/ENTREGA-CORRECAO-500-CENAS-2026-10-20.json"
SEMANTICA = "docs/ENTREGA-BUSCA-SEMANTICA-2026-10-20.md"
SEMANTICA_RECEBIDO = "docs/reports/ENTREGA-BUSCA-SEMANTICA-2026-10-20.json"
TECNICO = "docs/FINALIZACAO-VOZ-EDITOR-2026-10-16.md"
MANUAL = "docs/FINALIZACAO-MANUAL-EDITOR-2026-10-10.md"
RECEBIDO = "docs/reports/ENTREGA-FINAL-VOZ-EDITOR-2026-10-16.json"
LIMITE = "docs/ENTREGA-FINAL-VOZ-EDITOR-2026-10-16.md"
GRAVACAO = "artifacts/final_delivery_20261016/recording-r2.json"
GRAVACAO_PASTA = "artifacts/final_delivery_20261016/profile-recording-r2"
INDEX_R6 = "artifacts/final_delivery_20261016/index-path-r6/result.json"

# Modulos e testes citados varias vezes; a lista fica curta e sem repeticao.
BUSCA_MODULOS = [
    "backend/editor_core/content_index.py",
    "desktop/controllers/content_search_controller.py",
    "desktop/qml/ContentSearchPanel.qml",
]
BUSCA_TESTES = ["tests/test_content_index_limits.py", "tests/test_content_index_delivery.py"]
GRAVA_MODULOS = [
    "desktop/controllers/recording_controller.py",
    "desktop/qml/RecordingPanel.qml",
    "backend/editor_core/voice.py",
]
GRAVA_TESTES = ["tests/test_recording_delivery.py"]

# ---------------------------------------------------------------------------
# Reconciliacao: o que a entrega de 16/10 (e a correcao de 20/10) mudou.
# Cada linha carrega o proprio estado, evidencia, lacuna, modulos e testes.
RECONCILIACAO = {
    "P404": dict(estado="entregue", evidencias=["docs/ENTREGA-LAYOUTS-L3-2026-10-23.md", "docs/reports/ENTREGA-LAYOUTS-L3-2026-10-23.json"], lacuna="",
                 modulos=["desktop/controllers/workspace_controller.py","desktop/qml/PanelHost.qml","desktop/qml/LayoutDialog.qml"], testes=["tests/test_workspace_docking.py"]),
    "P406": dict(estado="entregue", evidencias=["docs/ENTREGA-LAYOUTS-L3-2026-10-23.md", "docs/reports/ENTREGA-LAYOUTS-L3-2026-10-23.json"], lacuna="",
                 modulos=["desktop/qml/PanelHost.qml","desktop/qml/Main.qml"], testes=["tests/test_workspace_docking.py"]),
    "F14.02": dict(estado="entregue parcial", evidencias=["docs/ENTREGA-LAYOUTS-L3-2026-10-23.md", "docs/reports/ENTREGA-LAYOUTS-L3-2026-10-23.json"],
                   lacuna="Destaque/reencaixe dos quatro grupos, layout completo e reinício comprovados offscreen; usabilidade física e troca real de monitores/DPI pendentes.",
                   modulos=["desktop/controllers/workspace_controller.py","desktop/qml/PanelHost.qml","desktop/qml/Main.qml"], testes=["tests/test_workspace_docking.py"]),
    "F14.05": dict(estado="homologação humana pendente",
                   evidencias=["docs/ENTREGA-F14-05-DPI-2026-11-23.md",
                               "docs/reports/ENTREGA-F14-05-DPI-2026-11-23.json",
                               "artifacts/f14_05/validacao.json"],
                   lacuna="Matriz técnica fechada em QML offscreen: 1366×768, 1920×1080 e 2560×1440 × 100/125/150/200%, sem painel abaixo dos mínimos lógicos, sem sobreposição e com timeline/monitores operáveis e dentro da janela; timeline deixou de ser empurrada para fora em 1366×768. Escala Windows emulada por QT_SCALE_FACTOR, não hardware real: falta aceite físico em Windows com DPI verdadeiro.",
                   modulos=["desktop/qml/Main.qml", "desktop/controllers/workspace_controller.py", "tools/f14_05_probe.py"],
                   testes=["tests/test_f14_05_resolution_dpi_qml.py", "tests/test_p405_p407_workspace_dpi.py"]),
    # --- Voz: preparo e runtime -------------------------------------------
    "V01.01": dict(estado="entregue", evidencias=[f"{TECNICO}", "artifacts/final_delivery_20261016/frozen.json"], lacuna="",
                   modulos=["backend/editor_core/voice.py"], testes=["tests/test_voice_profile_delivery.py"]),
    "V01.02": dict(estado="entregue", evidencias=[f"{TECNICO}", "desktop/controllers/voice_controller.py"], lacuna="",
                   modulos=["desktop/controllers/voice_controller.py", "desktop/qml/VoicePanel.qml"], testes=["tests/test_voice_desktop.py"]),
    "V01.03": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/baseline.json", "artifacts/final_delivery_20261016/source"], lacuna="",
                   modulos=[], testes=["tests/test_voice_profile_delivery.py"]),
    "V02.01": dict(estado="entregue", evidencias=["omnivoice_runtime.json", "dados/runtime/omnivoice-0.2.1-r2"], lacuna="",
                   modulos=["backend/editor_core/omnivoice_runtime.py"], testes=[]),
    "V02.02": dict(estado="entregue", evidencias=["omnivoice_runtime.json", f"{MANUAL}"], lacuna="",
                   modulos=["backend/editor_core/omnivoice_runtime.py"], testes=[]),
    "V02.03": dict(estado="entregue", evidencias=[f"{MANUAL}", "omnivoice_runtime.json"], lacuna="",
                   modulos=["backend/editor_core/omnivoice_runtime.py"], testes=[]),
    "V02.04": dict(estado="entregue parcial", evidencias=["artifacts/final_delivery_20261016/lifecycle-r1/result.json", f"{TECNICO}"],
                   lacuna="Falta exercitar OOM e timeout de inferência como falha real.",
                   modulos=["backend/editor_core/owned_process.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    # --- Voz: perfis -------------------------------------------------------
    "V03.01": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/profile-profile-r3", "desktop/controllers/voice_controller.py"], lacuna="",
                   modulos=["desktop/controllers/voice_controller.py"], testes=["tests/test_voice_profile_delivery.py"]),
    "V03.02": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/profile-profile-r3"], lacuna="",
                   modulos=["desktop/controllers/voice_controller.py"], testes=["tests/test_voice_profile_delivery.py"]),
    "V03.03": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/profile-profile-r3"], lacuna="",
                   modulos=["backend/editor_core/voice.py"], testes=["tests/test_voice_profile_delivery.py"]),
    "V03.04": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/profile-profile-r3"], lacuna="",
                   modulos=["backend/editor_core/voice.py"], testes=["tests/test_voice_profile_delivery.py"]),
    "V03.05": dict(estado="homologação humana pendente", evidencias=["artifacts/final_delivery_20261016/profile-profile-r3", "docs/reports/VOICE-SAMPLE-USER-LISTENING-R1-2026-10-10.json"],
                   lacuna="O aceite auditivo cobre uma amostra; não cobre todos os perfis.",
                   modulos=["desktop/controllers/voice_controller.py"], testes=["tests/test_voice_profile_delivery.py"]),
    # --- Voz: conversao local ---------------------------------------------
    "V04.01": dict(estado="entregue", evidencias=["voice_conversion_runtime.json", "omnivoice_runtime.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V04.02": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/conversion-real-r1/result.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py", "backend/editor_core/voice_conversion_worker.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V04.03": dict(estado="entregue", evidencias=["backend/editor_core/voice_conversion.py", "artifacts/final_delivery_20261016/lifecycle-r1/result.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V04.04": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/lifecycle-r1/result.json"], lacuna="",
                   modulos=["backend/editor_core/owned_process.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V04.05": dict(estado="entregue parcial", evidencias=["artifacts/final_delivery_20261016/history-replay-after/result.json", "voice_conversion_runtime.json"],
                   lacuna="Falta exercitar disco cheio e projeto/revisão conflitante.",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V04.06": dict(estado="entregue parcial", evidencias=[RECEBIDO, "artifacts/final_delivery_20261016/final-20261016-package-cli.json"],
                   lacuna="A jornada real foi offline; falta simular falha e recuperação no meio do percurso.",
                   modulos=["app/bootstrap.py"], testes=[]),
    # --- Voz: aplicacao ----------------------------------------------------
    "V05.01": dict(estado="entregue", evidencias=["desktop/qml/VoicePanel.qml", "desktop/controllers/voice_controller.py"], lacuna="",
                   modulos=["desktop/controllers/voice_controller.py", "desktop/qml/VoicePanel.qml"], testes=["tests/test_voice_desktop.py", "tests/test_voice_profile_delivery.py"]),
    "V05.02": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/profile-conversion-r1"], lacuna="",
                   modulos=["desktop/controllers/voice_controller.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V05.03": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/history-replay-after/result.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py", "backend/editor_core/edit_commands.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V05.04": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/lifecycle-r1/result.json"], lacuna="",
                   modulos=["desktop/controllers/voice_controller.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    # --- Voz: corpus e qualidade ------------------------------------------
    "V06.01": dict(estado="pendente", evidencias=[LIMITE], lacuna="Corpus versionado de 40 textos e referências não executado.",
                   modulos=[], testes=[]),
    "V06.02": dict(estado="pendente", evidencias=[LIMITE], lacuna="Audição cega depende de avaliação humana.",
                   modulos=[], testes=[]),
    "V06.03": dict(estado="entregue parcial", evidencias=["artifacts/final_delivery_20261016/conversion-real-r1/result.json", f"{MANUAL}"],
                   lacuna="Medido em uma conversão real; sem corpus.",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V06.04": dict(estado="entregue parcial", evidencias=[f"{MANUAL}", LIMITE],
                   lacuna="Não repetido após a entrega de 16/10.",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=[]),
    "V06.05": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/conversion-real-r1/result.json", f"{MANUAL}"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V06.06": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/lifecycle-r1/result.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V06.07": dict(estado="pendente", evidencias=["docs/reports/VOICE-SAMPLE-USER-LISTENING-R1-2026-10-10.json"],
                   lacuna="Aceite auditivo do usuário para os demais perfis.",
                   modulos=[], testes=[]),
    # --- Voz: instalacao e entrega -----------------------------------------
    "V07.01": dict(estado="entregue parcial", evidencias=[RECEBIDO, "docs/licenses", f"{MANUAL}"],
                   lacuna="Hashes, manifesto e licenças conferidos; instalador reiniciável não verificado.",
                   modulos=["packaging/pvs_raiz.spec"], testes=["tests/test_verifica_exe.py"]),
    "V07.02": dict(estado="pendente", evidencias=[LIMITE], lacuna="Download interrompido e rollback não implementados nem verificados.",
                   modulos=[], testes=[]),
    "V07.03": dict(estado="entregue", evidencias=[DELIVERY, RECEBIDO], lacuna="",
                   modulos=["packaging/pvs_raiz.spec"], testes=["tests/test_verifica_exe.py"]),
    "V07.04": dict(estado="entregue parcial", evidencias=[f"{DELIVERY}", "artifacts/final_delivery_20261016/final-20261016-package-cli.json"],
                   lacuna="Caminho com espaços e acentos não exercitado.",
                   modulos=["app/bootstrap.py"], testes=[]),
    "V07.05": dict(estado="entregue parcial", evidencias=["artifacts/final_delivery_20261016/conversion-path-finished.json", "artifacts/final_delivery_20261016/history-replay-after/result.json"],
                   lacuna="Escutar segue sem aprovação auditiva; seletor de Salvar WAV teve aceite físico interrompido.",
                   modulos=["desktop/controllers/voice_controller.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V07.06": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/final-20261016-package-bundle.json", "artifacts/final_delivery_20261016/cli-ffprobe.json"], lacuna="",
                   modulos=["tools/verifica_exe.py"], testes=["tests/test_verifica_exe.py"]),
    # --- Voz: conversao fala->fala ----------------------------------------
    "V08.01": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/conversion-real-r1/result.json", "voice_conversion_runtime.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V08.02": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/conversion-real-r1/result.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py", "backend/editor_core/voice_conversion_worker.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V08.03": dict(estado="entregue parcial", evidencias=["artifacts/final_delivery_20261016/conversion-real-r1/result.json", "artifacts/final_delivery_20261016/conversion-path-finished.json"],
                   lacuna="Não demonstrado em vídeo real com múltiplas faixas e mapas temporais.",
                   modulos=["backend/editor_core/voice_conversion.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V08.04": dict(estado="entregue", evidencias=["artifacts/final_delivery_20261016/history-replay-after/result.json", "artifacts/final_delivery_20261016/conversion-path-finished.json"], lacuna="",
                   modulos=["backend/editor_core/voice_conversion.py", "backend/editor_core/edit_commands.py"], testes=["tests/test_voice_conversion_delivery.py"]),
    "V08.05": dict(estado="pendente", evidencias=[LIMITE], lacuna="Aceite auditivo e sincronização em vídeos reais com múltiplas faixas.",
                   modulos=[], testes=[]),
    "V09.01": dict(estado="adiado", evidencias=["docs/MATRIZ-ACEITE-PVS-VOICE-2026-10-05.md"], lacuna="",
                   modulos=[], testes=[]),
    "V09.02": dict(estado="adiado", evidencias=["docs/MATRIZ-ACEITE-PVS-VOICE-2026-10-05.md"], lacuna="",
                   modulos=[], testes=[]),
    # --- Editor: audio e gravacao ------------------------------------------
    "F08.01": dict(estado="entregue parcial", evidencias=["docs/LOTE-AUDIO-IDENTIDADE-2026-10-14.md", "docs/LOTE-AUDIO-EQUALIZACAO-2026-10-14.md", "backend/editor_core/audio_meters.py"],
                   lacuna="Ganho, fade, pan, mute/solo, buses e medidores não foram medidos todos contra o arquivo exportado.",
                   modulos=["backend/editor_core/audio_meters.py", "backend/editor_core/audio_registry.py"], testes=["tests/test_audio_meters.py", "tests/test_audio.py"]),
    "F08.02": dict(estado="entregue parcial", evidencias=[GRAVACAO, GRAVACAO_PASTA, "tests/test_recording_delivery.py"],
                   lacuna="Captura por dispositivo real não exercitada: a prova usa PCM sintético e não abre entrada de áudio.",
                   modulos=GRAVA_MODULOS, testes=GRAVA_TESTES),
    "F08.03": dict(estado="entregue parcial", evidencias=[GRAVACAO, GRAVACAO_PASTA],
                   lacuna="Recuperação e inserção no tempo exato estão demonstradas; a latência física não é medida (a prova usa alignmentMs=0 e ajuste manual).",
                   modulos=GRAVA_MODULOS, testes=GRAVA_TESTES),
    "F08.04": dict(estado="entregue parcial", evidencias=[GRAVACAO, GRAVACAO_PASTA],
                   lacuna="Formatos PCM e cancelamento têm guarda; troca física de dispositivo não exercitada.",
                   modulos=GRAVA_MODULOS, testes=GRAVA_TESTES),
    # --- Editor: busca por conteudo ----------------------------------------
    "F12.01": dict(estado="entregue", evidencias=[INDEX_R6, "artifacts/final_delivery_20261016/lifecycle-r1/result.json"], lacuna="",
                   modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "F12.02": dict(estado="entregue", evidencias=[INDEX_R6, CORRECAO_RECEBIDO, SEMANTICA_RECEBIDO, "tests/test_content_index_limits.py"],
                   lacuna="", modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "F12.03": dict(estado="entregue parcial", evidencias=["desktop/qml/ContentSearchPanel.qml", LIMITE],
                   lacuna="Qualidade sobre corpus com respostas conhecidas não medida.",
                   modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "F12.04": dict(estado="entregue", evidencias=[INDEX_R6], lacuna="",
                   modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    # --- Pendencias originais ligadas a voz e busca -------------------------
    "P5": dict(estado="entregue", evidencias=[INDEX_R6], lacuna="",
               modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P113": dict(estado="entregue parcial", evidencias=[INDEX_R6],
                 lacuna="Avaliação de sobreposição e silêncio não medida.",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P127": dict(estado="entregue parcial", evidencias=[SEMANTICA_RECEBIDO, "artifacts/ensaios"],
                 lacuna="A busca semantica local encontra parafrases; falta o corpus rotulado para medir a qualidade.",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P128": dict(estado="entregue", evidencias=[INDEX_R6], lacuna="",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P129": dict(estado="entregue parcial", evidencias=[INDEX_R6],
                 lacuna="Sem corpus rotulado para medir.",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P130": dict(estado="entregue parcial", evidencias=[INDEX_R6, SEMANTICA_RECEBIDO],
                 lacuna="A descrição visual real e a paráfrase funcionam; o painel mostra tempo e texto, não a miniatura do trecho.",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P131": dict(estado="entregue", evidencias=[INDEX_R6, "backend/editor_core/content_index.py"], lacuna="",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P132": dict(estado="entregue", evidencias=[INDEX_R6, "desktop/qml/ContentSearchPanel.qml"], lacuna="",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P134": dict(estado="entregue", evidencias=[INDEX_R6, "backend/editor_core/content_index.py"], lacuna="",
                 modulos=BUSCA_MODULOS, testes=BUSCA_TESTES),
    "P200": dict(estado="entregue parcial", evidencias=[GRAVACAO, GRAVACAO_PASTA, f"{TECNICO}"],
                 lacuna="Captura pelo microfone real não exercitada pelo agente.",
                 modulos=GRAVA_MODULOS, testes=GRAVA_TESTES),
    "P201": dict(estado="entregue parcial", evidencias=["desktop/controllers/recording_controller.py", f"{TECNICO}"],
                 lacuna="Escuta e troca de dispositivo não homologadas fisicamente.",
                 modulos=GRAVA_MODULOS, testes=GRAVA_TESTES),
    "P202": dict(estado="entregue parcial", evidencias=[GRAVACAO, GRAVACAO_PASTA],
                 lacuna="Contagem e limites são configuráveis e validados no código; a contagem real não foi exercitada (prova com PCM sintético).",
                 modulos=GRAVA_MODULOS, testes=GRAVA_TESTES),
    # --- Trim avancado: monitor, trim dinamico e JKL trim (P328/P329/P330)
    "P340": dict(estado="entregue", evidencias=["docs/ENTREGA-AUTO-REFRAME-L2-2026-10-22.md", "docs/reports/ENTREGA-AUTO-REFRAME-L2-2026-10-22.json", "tests/test_auto_reframe.py"], lacuna="", modulos=["backend/editor_core/auto_reframe.py", "desktop/controllers/auto_reframe_controller.py", "desktop/qml/AutoReframePanel.qml"], testes=["tests/test_auto_reframe.py"]),
    "P328": dict(estado="entregue",
                 evidencias=["docs/L1-TRIM-AVANCADO-2026-10-21.md",
                             "desktop/qml/TrimMonitor.qml",
                             "tests/test_trim_monitor.py", "tests/test_trim_limits.py"],
                 lacuna="",
                 modulos=["desktop/qml/TrimMonitor.qml",
                          "desktop/controllers/timeline_controller.py",
                          "backend/editor_core/timeline.py"],
                 testes=["tests/test_trim_monitor.py", "tests/test_trim_limits.py"]),
    "P329": dict(estado="entregue",
                 evidencias=["docs/L1-TRIM-AVANCADO-2026-10-21.md",
                             "tests/test_trim_monitor.py"],
                 lacuna="",
                 modulos=["desktop/qml/TrimMonitor.qml",
                          "desktop/controllers/timeline_controller.py"],
                 testes=["tests/test_trim_monitor.py"]),
    "P330": dict(estado="entregue",
                 evidencias=["docs/L1-TRIM-AVANCADO-2026-10-21.md",
                             "tests/test_trim_monitor.py"],
                 lacuna="",
                 modulos=["desktop/qml/TrimMonitor.qml",
                          "desktop/qml/Main.qml",
                          "desktop/controllers/timeline_controller.py"],
                 testes=["tests/test_trim_monitor.py"]),
}

FECHAMENTO = "docs/ENTREGA-FECHAMENTO-2026-10-26.md"
FECHAMENTO_RECIBO = "docs/reports/ENTREGA-FECHAMENTO-2026-10-26.json"
RECONCILIACAO.update({
    "P408": dict(estado="entregue", evidencias=["docs/ENTREGA-LAYOUTS-L3-2026-10-23.md",
                  "artifacts/l3_finish_20261023/focused-r4.json", "artifacts/finish_20261026/layout-proof-reuse.json"], lacuna="",
                  modulos=["desktop/controllers/workspace_controller.py", "desktop/qml/PanelHost.qml", "desktop/qml/LayoutDialog.qml"],
                  testes=["tests/test_workspace_docking.py"]),
    "P325": dict(estado="entregue", evidencias=[FECHAMENTO, FECHAMENTO_RECIBO,
                  "artifacts/finish_20261026/volume-final.xml", "artifacts/finish_20261026/volume-60fps.xml",
                  "artifacts/release_finish-r2/package-journey.json"], lacuna="",
                  modulos=["backend/editor_core/keyframes.py", "backend/editor_core/keyframe_editor.py",
                           "desktop/controllers/timeline_controller.py", "desktop/qml/KeyframeGraphEditor.qml"],
                  testes=["tests/test_volume_editor.py"]),
    "V07.02": dict(estado="entregue", evidencias=[FECHAMENTO, "artifacts/finish_20261026/installer-r2.xml",
                    "artifacts/release_finish-r2/package-journey.json"], lacuna="",
                    modulos=["app/release_manager.py", "packaging/INSTALAR-RELEASE.ps1"],
                    testes=["tests/test_release_manager.py"]),
    "V07.01": dict(estado="entregue parcial", evidencias=[FECHAMENTO, "artifacts/finish_20261026/installer-r2.xml", "docs/licenses"],
                    lacuna="Staging, hashes, retomada, recuperação e rollback comprovados; instalação dos modelos e espaço em outro computador sem aceite físico.",
                    modulos=["app/release_manager.py", "packaging/INSTALAR-RUNTIMES.ps1"], testes=["tests/test_release_manager.py"]),
    "F10.01": dict(estado="entregue parcial", evidencias=["artifacts/finish_20261026/project-paths.xml", FECHAMENTO],
                    lacuna="Aninhar/abrir/flatten e referências exercitados; propagação da alteração da filha até prévia/exportação não aprovada por este ensaio.",
                    modulos=["backend/editor_core/sequences.py"], testes=["tests/test_sequences.py"]),
    "F10.03": dict(estado="entregue parcial", evidencias=["artifacts/finish_20261026/multicam-export-r1/result.json", "artifacts/finish_20261026/multicam-export-r1/all-frames.json"],
                    lacuna="Dois ângulos, cortes, reabertura e exportações reais aprovados; troca ao vivo durante reprodução e todos os ajustes não cobertos.",
                    modulos=["backend/editor_core/multicam.py"], testes=[]),
    "F13.02": dict(estado="entregue parcial", evidencias=["artifacts/finish_20261026/multicam-export-r1/result.json", "artifacts/finish_20261026/multicam-export-r1/all-frames.json"],
                    lacuna="H.264/AAC 1080p CPU e 4K NVENC comprovados em saídas reais de três segundos; outros codecs anunciados não exercitados aqui.",
                    modulos=["backend/editor_core/render.py"], testes=[]),
    "F13.03": dict(estado="entregue parcial", evidencias=["artifacts/finish_20261026/multicam-export-r1/result.json", "artifacts/finish_20261026/multicam-export-r1/all-frames.json"],
                    lacuna="CPU e NVENC conservaram duração e os 90 quadros dos cortes; falha concreta de encoder e sincronismo amplo não exercitados neste lote.",
                    modulos=["backend/editor_core/render.py"], testes=[]),
    "F15.01": dict(estado="entregue parcial", evidencias=["artifacts/finish_20261026/project-paths.xml", "artifacts/release_finish-r2/package-journey.json"],
                    lacuna="Recuperação de projeto inválido, referências, histórico e reabertura aprovados; encerramento forçado real do aplicativo não exercitado aqui.",
                    modulos=["backend/editor_core/project_recovery.py", "backend/editor_core/storage.py"], testes=[]),
    "F15.04": dict(estado="entregue parcial", evidencias=[FECHAMENTO_RECIBO, "artifacts/release_finish-r2/package-journey.json", "artifacts/finish_20261026/installer-r2.xml"],
                    lacuna="Backup, atualização e rollback com WIP preservado comprovados; migração ampla de preferências entre versões não exercitada.",
                    modulos=["app/release_manager.py"], testes=["tests/test_release_manager.py"]),
})

PORTATIL = "docs/reports/ENTREGA-RUNTIMES-PORTATEIS-2026-10-26.json"
if (ROOT / PORTATIL).is_file():
    portatil = json.loads((ROOT / PORTATIL).read_bytes())
    if portatil.get("status") != "portable_runtime_relocated_and_exercised":
        raise ValueError("O recibo portátil não confirma execução real.")
    RECONCILIACAO.update({
        "V07.01": dict(estado="entregue parcial", evidencias=[FECHAMENTO, PORTATIL, "artifacts/finish_20261026/installer-r2.xml", "docs/licenses"],
                        lacuna="Staging, hashes, instalação/retomada real do complemento, licenças e recuperação comprovados; espaço insuficiente não foi provocado nesta entrega.",
                        modulos=["app/release_manager.py", "packaging/INSTALAR-RUNTIMES.ps1"], testes=["tests/test_release_manager.py"]),
        "V07.04": dict(estado="entregue", evidencias=[FECHAMENTO, PORTATIL, "artifacts/release_finish-r2/package-journey.json"], lacuna="",
                        modulos=["app/bootstrap.py", "backend/editor_core/omnivoice_runtime.py", "packaging/INSTALAR-RUNTIMES.ps1"], testes=[]),
        "F15.03": dict(estado="entregue parcial", evidencias=[FECHAMENTO, PORTATIL, "artifacts/release_finish-r2/package-journey.json"],
                        lacuna="Editor/FFmpeg em perfil privado sem PATH de desenvolvimento e voz com Python próprio em outro caminho comprovados; segundo computador físico e instalação externa do Ollama não exercitados.",
                        modulos=["app/bootstrap.py", "packaging/INSTALAR-RELEASE.ps1", "packaging/INSTALAR-RUNTIMES.ps1"], testes=[]),
    })

BIBLIOTECA = "docs/ENTREGA-BIBLIOTECA-2026-10-30.md"
BIBLIOTECA_RECIBO = "docs/reports/ENTREGA-BIBLIOTECA-2026-10-30.json"
if (ROOT / BIBLIOTECA_RECIBO).is_file():
    biblioteca = json.loads((ROOT / BIBLIOTECA_RECIBO).read_bytes())
    if biblioteca.get("status") != "delivered_and_installed" or biblioteca.get("focusUniquePassedCases") != 8:
        raise ValueError("O recibo da biblioteca não confirma esta entrega.")
    RECONCILIACAO.update({
        "F02.03": dict(estado="entregue", evidencias=[BIBLIOTECA, BIBLIOTECA_RECIBO], lacuna="",
                        modulos=["desktop/qml/MediaBin.qml", "desktop/controllers/media_controller.py", "desktop/controllers/media_library_controller.py"],
                        testes=["tests/test_media_library_qml.py", "tests/test_media_remove_qml.py"]),
        "F14.02": dict(estado="entregue parcial", evidencias=["docs/ENTREGA-LAYOUTS-L3-2026-10-23.md", BIBLIOTECA, BIBLIOTECA_RECIBO],
                        lacuna="Destaque/reencaixe/layout/reinício e biblioteca em 1000×720 comprovados offscreen; usabilidade física, troca real de monitores e DPI permanecem sem aceite.",
                        modulos=["desktop/controllers/workspace_controller.py", "desktop/qml/PanelHost.qml", "desktop/qml/MediaBin.qml"],
                        testes=["tests/test_workspace_docking.py", "tests/test_media_library_qml.py"]),
    })

TRANSPORTE = "docs/ENTREGA-TRANSPORTE-2026-10-30.md"
TRANSPORTE_RECIBO = "docs/reports/ENTREGA-TRANSPORTE-2026-10-30.json"
if (ROOT / TRANSPORTE_RECIBO).is_file():
    transporte = json.loads((ROOT / TRANSPORTE_RECIBO).read_bytes())
    if transporte.get("status") != "delivered_and_installed" or transporte.get("focusUniquePassedCases") != 20:
        raise ValueError("O recibo de transporte não confirma esta entrega.")
    for ident in ("P292", "P293"):
        RECONCILIACAO[ident] = dict(estado="entregue", evidencias=[TRANSPORTE, TRANSPORTE_RECIBO], lacuna="",
                                  modulos=["desktop/controllers/player_controller.py", "desktop/qml/Player.qml", "desktop/qml/Main.qml"],
                                  testes=["tests/test_reverse_transport_clock.py", "tests/test_player.py", "tests/test_commands_desktop.py"])
    RECONCILIACAO["F04.05"] = dict(estado="entregue parcial", evidencias=[TRANSPORTE, TRANSPORTE_RECIBO],
                                 lacuna="J/K/L e shuttle do monitor Programa/timeline, teclado, indicação, clipes/gap e retorno comprovados; passos por frame, demais ferramentas/menu/paleta/foco em todos os contextos não são aprovados por este lote.",
                                 modulos=["desktop/controllers/player_controller.py", "desktop/qml/Main.qml"],
                                 testes=["tests/test_commands_desktop.py", "tests/test_reverse_transport_clock.py"])

SYNC_SCOPE = "docs/ENTREGA-SYNC-LOCK-2026-10-30.md"
SYNC_SCOPE_RECIBO = "docs/reports/ENTREGA-SYNC-LOCK-2026-10-30.json"
if (ROOT / SYNC_SCOPE_RECIBO).is_file():
    sync_scope = json.loads((ROOT / SYNC_SCOPE_RECIBO).read_bytes())
    if sync_scope.get("status") != "delivered_and_installed" or sync_scope.get("focusUniquePassedCases") != 68:
        raise ValueError("O recibo de Sync Lock não confirma esta entrega.")
    for ident in ("P315", "F04.03"):
        RECONCILIACAO[ident] = dict(estado="entregue", evidencias=[SYNC_SCOPE, SYNC_SCOPE_RECIBO], lacuna="",
            modulos=["backend/editor_core/timeline.py", "backend/editor_core/av_links.py", "backend/editor_core/source_av.py", "desktop/controllers/timeline_controller.py"],
            testes=["tests/test_ripple_sync_scope.py", "tests/test_sync_lock.py", "tests/test_source_av_transaction.py", "tests/test_commands_desktop.py"])

QUADROS = "docs/ENTREGA-QUADROS-2026-10-30.md"
QUADROS_RECIBO = "docs/reports/ENTREGA-QUADROS-2026-10-30.json"
if (ROOT / QUADROS_RECIBO).is_file():
    quadros = json.loads((ROOT / QUADROS_RECIBO).read_bytes())
    if quadros.get("status") != "delivered_and_installed" or quadros.get("focusUniquePassedCases") != 53:
        raise ValueError("O recibo de navegação por quadros não confirma esta entrega.")
    RECONCILIACAO["F04.05"] = dict(estado="entregue parcial",
        evidencias=[TRANSPORTE, TRANSPORTE_RECIBO, QUADROS, QUADROS_RECIBO],
        lacuna="J/K/L/shuttle e passos de um/dez quadros do Programa comprovados, incluindo pausa, quadro exibido após busca livre, teclado/paleta, texto e saída destacada. Menus, outras ferramentas e todos os contextos de foco continuam sem aprovação por estes lotes.",
        modulos=["backend/editor_core/playhead.py", "desktop/controllers/player_controller.py", "desktop/qml/Main.qml"],
        testes=["tests/test_frame_navigation_qml.py", "tests/test_reverse_transport_clock.py", "tests/test_commands_desktop.py"])

MENU = "docs/ENTREGA-MENU-2026-10-30.md"
MENU_RECIBO = "docs/reports/ENTREGA-MENU-2026-10-30.json"
if (ROOT / MENU_RECIBO).is_file():
    menu = json.loads((ROOT / MENU_RECIBO).read_bytes())
    if menu.get("status") != "delivered_and_installed" or menu.get("focusUniquePassedCases") != 9:
        raise ValueError("O recibo do menu não confirma esta entrega.")
    RECONCILIACAO["P291"] = dict(estado="entregue", evidencias=[MENU, MENU_RECIBO], lacuna="",
        modulos=["backend/editor_core/shortcuts_store.py", "desktop/controllers/command_controller.py", "desktop/qml/ShortcutEditor.qml", "desktop/qml/CommandMenu.qml"],
        testes=["tests/test_commands_desktop.py", "tests/test_command_menu_qml.py"])
    RECONCILIACAO["F04.05"] = dict(estado="entregue parcial",
        evidencias=[TRANSPORTE, TRANSPORTE_RECIBO, QUADROS, QUADROS_RECIBO, MENU, MENU_RECIBO],
        lacuna="J/K/L/shuttle, passos por quadro, teclado/paleta, texto, saída destacada e menu do catálogo comum comprovados. Mapa de atalhos com persistência/restauração/conflitos verificado em fonte/QML e bundle. Outras ferramentas e todos os contextos de foco não são aprovados por estes lotes.",
        modulos=["backend/editor_core/playhead.py", "desktop/controllers/command_controller.py", "desktop/controllers/player_controller.py", "desktop/qml/Main.qml", "desktop/qml/TopBar.qml", "desktop/qml/CommandMenu.qml"],
        testes=["tests/test_command_menu_qml.py", "tests/test_frame_navigation_qml.py", "tests/test_reverse_transport_clock.py", "tests/test_commands_desktop.py"])

FERRAMENTAS = "docs/ENTREGA-FERRAMENTAS-2026-10-30.md"
FERRAMENTAS_RECIBO = "docs/reports/ENTREGA-FERRAMENTAS-2026-10-30.json"
if (ROOT / FERRAMENTAS_RECIBO).is_file():
    ferramentas = json.loads((ROOT / FERRAMENTAS_RECIBO).read_bytes())
    if ferramentas.get("status") != "delivered_and_installed" or ferramentas.get("focusUniquePassedCases") != 16:
        raise ValueError("O recibo de ferramentas não confirma esta entrega.")
    RECONCILIACAO["P409"] = dict(estado="entregue", evidencias=[FERRAMENTAS, FERRAMENTAS_RECIBO], lacuna="",
        modulos=["desktop/qml/CommandPalette.qml", "desktop/qml/Main.qml", "desktop/controllers/command_controller.py", "backend/editor_core/shortcuts_store.py"],
        testes=["tests/test_tool_commands_qml.py", "tests/test_commands_desktop.py"])
    RECONCILIACAO["F04.05"] = dict(estado="entregue parcial",
        evidencias=[TRANSPORTE, TRANSPORTE_RECIBO, QUADROS, QUADROS_RECIBO, MENU, MENU_RECIBO, FERRAMENTAS, FERRAMENTAS_RECIBO],
        lacuna="Transporte, quadros, menu/paleta e nove ferramentas antes exclusivas da barra comprovados, com atalhos configuráveis, contexto e proteção de texto/CSV. Edição temporal (roll/slip/slide/extend/rate stretch), gesto JKL trim e foco nos demais controles/painéis não são rehomologados por estes lotes.",
        modulos=["backend/editor_core/playhead.py", "backend/editor_core/shortcuts_store.py", "desktop/controllers/command_controller.py", "desktop/controllers/player_controller.py", "desktop/qml/Main.qml", "desktop/qml/Timeline.qml", "desktop/qml/CommandMenu.qml"],
        testes=["tests/test_tool_commands_qml.py", "tests/test_command_menu_qml.py", "tests/test_frame_navigation_qml.py", "tests/test_reverse_transport_clock.py", "tests/test_commands_desktop.py"])

FOCO_GANHO = "docs/ENTREGA-FOCO-GANHO-2026-10-30.md"
FOCO_GANHO_RECIBO = "docs/reports/ENTREGA-FOCO-GANHO-2026-10-30.json"
if (ROOT / FOCO_GANHO_RECIBO).is_file():
    foco_ganho = json.loads((ROOT / FOCO_GANHO_RECIBO).read_bytes())
    if foco_ganho.get("status") != "delivered_and_installed" or foco_ganho.get("focusUniquePassedCases") != 32:
        raise ValueError("O recibo de foco/ganho não confirma esta entrega.")
    RECONCILIACAO["F04.05"] = dict(estado="entregue parcial",
        evidencias=[TRANSPORTE, TRANSPORTE_RECIBO, QUADROS, QUADROS_RECIBO, MENU, MENU_RECIBO, FERRAMENTAS, FERRAMENTAS_RECIBO, FOCO_GANHO, FOCO_GANHO_RECIBO],
        lacuna="Programa/timeline, ferramentas temporais/JKL trim, parâmetros/botões, atalhos e texto em janelas destacadas comprovados. O Fonte ainda aceita só Space/K/Home/End pelo catálogo; J/L, shuttle e passos por quadro continuam recusados. Ampliar o transporte do monitor ativo sem mover a timeline oculta.",
        modulos=["desktop/qml/Main.qml", "desktop/qml/PvsSlider.qml", "desktop/qml/PvsButton.qml", "desktop/controllers/player_controller.py", "desktop/controllers/workspace_controller.py"],
        testes=["tests/test_control_navigation_qml.py", "tests/test_temporal_edit_desktop.py", "tests/test_slip_desktop.py", "tests/test_trim_monitor.py", "tests/test_commands_desktop.py", "tests/test_workspace_docking.py"])
    RECONCILIACAO["F08.01"] = dict(estado="entregue parcial",
        evidencias=["docs/LOTE-AUDIO-IDENTIDADE-2026-10-14.md", "docs/LOTE-AUDIO-EQUALIZACAO-2026-10-14.md", "backend/editor_core/audio_meters.py", FOCO_GANHO, FOCO_GANHO_RECIBO],
        lacuna="Ganho estático do fader, unidade/teto do limitador final e latência medidos contra PCM/prévia/export. Fades, pan, mute/solo, efeitos, buses/medidores e escuta ainda não homologados integralmente.",
        modulos=["backend/editor_core/render_graph.py", "backend/editor_core/audio_meters.py", "desktop/controllers/audio_controller.py"],
        testes=["tests/test_master_gain.py", "tests/test_audio_latency.py", "tests/test_control_navigation_qml.py"])

FONTE_TRANSPORTE = "docs/ENTREGA-FONTE-2026-10-30.md"
FONTE_TRANSPORTE_RECIBO = "docs/reports/ENTREGA-FONTE-2026-10-30.json"
if (ROOT / FONTE_TRANSPORTE_RECIBO).is_file():
    fonte_transporte = json.loads((ROOT / FONTE_TRANSPORTE_RECIBO).read_bytes())
    if fonte_transporte.get("status") != "delivered_and_installed" or fonte_transporte.get("focusUniquePassedCases") != 24:
        raise ValueError("O recibo do Fonte não confirma esta entrega.")
    RECONCILIACAO["F03.01"] = dict(estado="entregue", evidencias=[FONTE_TRANSPORTE, FONTE_TRANSPORTE_RECIBO], lacuna="",
        modulos=["desktop/qml/SourceMonitor.qml", "desktop/controllers/source_transport_controller.py", "backend/editor_core/source_navigation.py", "backend/editor_core/source_av.py"],
        testes=["tests/test_source_advanced_transport.py", "tests/test_source_assembly_qml.py", "tests/test_source_audio_selection.py", "desktop/source_transport_check.py"])
    RECONCILIACAO["F03.02"] = dict(estado="entregue parcial", evidencias=[FONTE_TRANSPORTE, FONTE_TRANSPORTE_RECIBO],
        lacuna="Fonte/Programa independentes, cursor oculto, marcas, pausa e áudio escolhido preservados. Alternância com Multicam, seleção e áudio de seu monitor ainda não homologados por este lote.",
        modulos=["desktop/qml/Main.qml", "desktop/qml/SourceMonitor.qml", "desktop/controllers/source_transport_controller.py"],
        testes=["tests/test_source_transport_qml.py", "tests/test_source_advanced_transport.py", "tests/test_source_audio_selection.py"])
    RECONCILIACAO["F04.05"]["evidencias"] += [FONTE_TRANSPORTE, FONTE_TRANSPORTE_RECIBO]
    RECONCILIACAO["F04.05"]["lacuna"] = "Programa e Fonte possuem J/K/L/shuttle e passos observados pelo catálogo comum; ferramentas, menu/paleta e proteção de parâmetros/texto têm provas focadas. Comandos/contexto do Multicam e demais combinações de foco não são aprovados por estes lotes. Não exige corpus ou suíte ampla na rota mínima."
    RECONCILIACAO["F04.05"]["modulos"] += ["desktop/controllers/source_transport_controller.py", "backend/editor_core/source_navigation.py", "desktop/qml/SourceMonitor.qml"]
    RECONCILIACAO["F04.05"]["testes"] += ["tests/test_source_advanced_transport.py", "tests/test_source_boundaries_qml.py", "desktop/source_transport_check.py"]

MULTICAM_MONITOR = "docs/ENTREGA-MULTICAM-MONITOR-2026-10-30.md"
MULTICAM_MONITOR_RECIBO = "docs/reports/ENTREGA-MULTICAM-MONITOR-2026-10-30.json"
if (ROOT / MULTICAM_MONITOR_RECIBO).is_file():
    entrega_multicam = json.loads((ROOT / MULTICAM_MONITOR_RECIBO).read_bytes())
    if entrega_multicam.get("status") != "delivered_and_installed" or entrega_multicam.get("focusUniquePassedCases") != 22:
        raise ValueError("O recibo do monitor Multicam não confirma esta entrega.")
    RECONCILIACAO["F03.02"] = dict(estado="entregue", evidencias=[FONTE_TRANSPORTE,FONTE_TRANSPORTE_RECIBO,MULTICAM_MONITOR,MULTICAM_MONITOR_RECIBO],lacuna="",
        modulos=["desktop/qml/Main.qml","desktop/qml/MulticamMonitor.qml","desktop/controllers/multicam_transport_controller.py","desktop/controllers/source_transport_controller.py"],
        testes=["tests/test_monitor_handoff.py","tests/test_multicam_monitor_qml.py","tests/test_source_transport_qml.py","desktop/multicam_check.py"])
    RECONCILIACAO["F04.05"]["evidencias"] += [MULTICAM_MONITOR,MULTICAM_MONITOR_RECIBO]
    RECONCILIACAO["F04.05"]["estado"] = "entregue"
    RECONCILIACAO["F04.05"]["lacuna"] = ""
    RECONCILIACAO["F04.05"]["modulos"] += ["desktop/qml/MulticamMonitor.qml","desktop/controllers/multicam_transport_controller.py","backend/editor_core/shortcuts_store.py","desktop/controllers/command_controller.py"]
    RECONCILIACAO["F04.05"]["testes"] += ["tests/test_multicam_monitor_qml.py","tests/test_command_menu_qml.py","desktop/multicam_check.py"]

CORTES_MESTRE = "docs/ENTREGA-CORTES-MESTRE-2026-10-30.md"
CORTES_MESTRE_RECIBO = "docs/reports/ENTREGA-CORTES-MESTRE-2026-10-30.json"
if (ROOT / CORTES_MESTRE_RECIBO).is_file():
    cortes_mestre = json.loads((ROOT / CORTES_MESTRE_RECIBO).read_bytes())
    if cortes_mestre.get("status") != "delivered_and_installed" or cortes_mestre.get("focusUniquePassedCases") != 29:
        raise ValueError("O recibo de cortes/mestre não confirma esta entrega.")
    RECONCILIACAO["F10.02"] = dict(estado="entregue",evidencias=[CORTES_MESTRE,CORTES_MESTRE_RECIBO],lacuna="",
        modulos=["backend/editor_core/multicam.py","backend/editor_core/multicam_edit.py","backend/editor_core/multicam_sync.py","desktop/controllers/multicam_controller.py","desktop/qml/MulticamCreateDialog.qml","desktop/qml/MulticamSettingsDialog.qml"],
        testes=["tests/test_multicam_edit.py","tests/test_multicam_edit_qml.py","artifacts/multicam_edit_20261030/test_audio_create_real.py","desktop/multicam_edit_check.py"])
    RECONCILIACAO["F10.03"] = dict(estado="entregue parcial",evidencias=[MULTICAM_MONITOR,MULTICAM_MONITOR_RECIBO,CORTES_MESTRE,CORTES_MESTRE_RECIBO],
        lacuna="Troca de câmera ao reproduzir, fila manual, aplicação atômica com destinos/áudio mestre/histórico, roll posterior, reabertura e prévia/export com pixels/FFT comprovados. Gravação automática das trocas ao vivo e demais ajustes pós-corte ainda pendentes; não exigir corpus ou suítes amplas na rota mínima.",
        modulos=["backend/editor_core/multicam_edit.py","backend/editor_core/edit_commands.py","copilot/task_groups.py","desktop/controllers/multicam_controller.py","desktop/controllers/multicam_transport_controller.py","desktop/qml/MulticamMonitor.qml"],
        testes=["tests/test_multicam_edit.py","tests/test_multicam_edit_qml.py","tests/test_multicam_monitor_qml.py","desktop/multicam_edit_check.py"])

MULTICAM_LIVE = "docs/ENTREGA-MULTICAM-AO-VIVO-2026-10-31.md"
MULTICAM_LIVE_RECIBO = "docs/reports/ENTREGA-MULTICAM-AO-VIVO-2026-10-31.json"
if (ROOT / MULTICAM_LIVE_RECIBO).is_file():
    live = json.loads((ROOT / MULTICAM_LIVE_RECIBO).read_bytes())
    if live.get("status") != "delivered_and_installed" or not live.get("liveRecorded") or not live.get("draftRecovered"):
        raise ValueError("O recibo multicam ao vivo não confirma a entrega.")
    RECONCILIACAO["F10.03"] = dict(estado="entregue",evidencias=[CORTES_MESTRE,CORTES_MESTRE_RECIBO,MULTICAM_LIVE,MULTICAM_LIVE_RECIBO],lacuna="",
        modulos=["desktop/controllers/multicam_recording.py","desktop/controllers/multicam_live_take.py","desktop/controllers/multicam_controller.py","desktop/controllers/multicam_transport_controller.py","backend/editor_core/multicam_drafts.py","desktop/qml/MulticamMonitor.qml","desktop/qml/MulticamCutDialog.qml"],
        testes=["tests/test_multicam_live.py","tests/test_multicam_controller.py","tests/test_multicam_monitor_qml.py","desktop/multicam_live_check.py"])

PROJECT_OPEN = "docs/ENTREGA-ABERTURA-PROJETOS-2026-10-31.md"
PROJECT_OPEN_RECIBO = "docs/reports/ENTREGA-ABERTURA-PROJETOS-2026-10-31.json"
if (ROOT / PROJECT_OPEN_RECIBO).is_file():
    opened = json.loads((ROOT / PROJECT_OPEN_RECIBO).read_bytes())
    if opened.get("status") != "delivered_and_installed" or not opened.get("legacyOpened") or not opened.get("recoveryPreserved"):
        raise ValueError("O recibo de abertura de projetos não confirma a entrega.")
    RECONCILIACAO["F01.05"] = dict(estado="entregue",evidencias=[PROJECT_OPEN,PROJECT_OPEN_RECIBO],lacuna="",
        modulos=["backend/editor_core/storage.py","backend/editor_core/project_recovery.py","backend/editor_core/sequences.py","desktop/controllers/project_controller.py","desktop/qml/ProjectRepairDialog.qml"],
        testes=["tests/test_project_open_preservation.py","tests/test_project_legacy_open.py","tests/test_project_recovery.py","desktop/project_open_check.py"])

MEDIA_IMPORT = "docs/ENTREGA-IMPORTACAO-METADADOS-2026-10-31.md"
MEDIA_IMPORT_RECIBO = "docs/reports/ENTREGA-IMPORTACAO-METADADOS-2026-10-31.json"
if (ROOT / MEDIA_IMPORT_RECIBO).is_file():
    imported = json.loads((ROOT / MEDIA_IMPORT_RECIBO).read_bytes())
    if imported.get("status") != "delivered_and_installed" or not imported.get("metadataVerified") or not imported.get("importContextVerified"):
        raise ValueError("O recibo de importação/metadados não confirma a entrega.")
    modules=["desktop/controllers/media_controller.py","backend/editor_core/assets.py","desktop/qml/MediaBin.qml"]
    checks=["tests/test_import_project_context.py","tests/test_import_timeline_qml.py","desktop/media_import_check.py"]
    RECONCILIACAO["F02.02"] = dict(estado="entregue",evidencias=[MEDIA_IMPORT,MEDIA_IMPORT_RECIBO],lacuna="",modulos=modules,testes=checks)
    RECONCILIACAO["F02.01"] = dict(estado="entregue parcial",evidencias=[MEDIA_IMPORT,MEDIA_IMPORT_RECIBO],
        lacuna="Callbacks QML de seleção e corpo compartilhado do drop, URLs com espaços/acentos/#/% e mídia externa passaram; lote fica no projeto de origem e cancela ao trocar. A entrega do evento pelo Windows e o seletor físico não foram homologados sem uso da tela.",modulos=modules,testes=checks)

MEDIA_TASKS = "docs/ENTREGA-PREVIAS-PROXIES-2026-10-31.md"
MEDIA_TASKS_RECIBO = "docs/reports/ENTREGA-PREVIAS-PROXIES-2026-10-31.json"
if (ROOT / MEDIA_TASKS_RECIBO).is_file():
    tasks = json.loads((ROOT / MEDIA_TASKS_RECIBO).read_bytes())
    if tasks.get("status") != "delivered_and_installed" or not tasks.get("cancelReaped") or not tasks.get("retryVerified"):
        raise ValueError("O recibo de prévias/proxies não confirma a entrega.")
    RECONCILIACAO["F02.04"] = dict(estado="entregue",evidencias=[MEDIA_TASKS,MEDIA_TASKS_RECIBO],lacuna="",
        modulos=["engines/media/process.py","engines/media/thumbnails.py","engines/media/waveform.py","backend/editor_core/assets.py","desktop/controllers/media_tasks_controller.py","desktop/controllers/media_controller.py","desktop/qml/MediaBin.qml"],
        testes=["tests/test_media_tasks.py","tests/test_media_tasks_qml.py","tests/test_media_bin.py","desktop/media_tasks_check.py"])

MEDIA_RELINK = "docs/ENTREGA-RELIGACAO-MIDIA-2026-10-31.md"
MEDIA_RELINK_RECIBO = "docs/reports/ENTREGA-RELIGACAO-MIDIA-2026-10-31.json"
if (ROOT / MEDIA_RELINK_RECIBO).is_file():
    relinked = json.loads((ROOT / MEDIA_RELINK_RECIBO).read_bytes())
    if relinked.get("status") != "delivered_and_installed" or not relinked.get("relinkVerified") or not relinked.get("movedMediaRecovered"):
        raise ValueError("O recibo de religação de mídia não confirma a entrega.")
    RECONCILIACAO["F02.05"] = dict(estado="entregue",evidencias=[MEDIA_RELINK,MEDIA_RELINK_RECIBO],lacuna="",
        modulos=["backend/editor_core/media_relink.py","desktop/controllers/media_relink_controller.py","desktop/qml/MediaBin.qml","desktop/qml/SourceMonitor.qml","desktop/qml/Main.qml"],
        testes=["tests/test_relink_multicam_guard.py","tests/test_media_relink.py","tests/test_media_relink_controller.py","tests/test_media_relink_qml.py","desktop/media_relink_check.py"])

ASSET_PLACEMENT = "docs/ENTREGA-INSERCAO-TIMELINE-2026-10-31.md"
ASSET_PLACEMENT_RECIBO = "docs/reports/ENTREGA-INSERCAO-TIMELINE-2026-10-31.json"
if (ROOT / ASSET_PLACEMENT_RECIBO).is_file():
    placement = json.loads((ROOT / ASSET_PLACEMENT_RECIBO).read_bytes())
    if (placement.get("status") != "delivered_and_installed" or not placement.get("placementVerified")
            or not placement.get("stillDurationPersisted") or not placement.get("linkedAudioVerified")):
        raise ValueError("O recibo de inserção não confirma a entrega.")
    RECONCILIACAO["F03.03"] = dict(estado="entregue", evidencias=[ASSET_PLACEMENT, ASSET_PLACEMENT_RECIBO], lacuna="",
        modulos=["backend/editor_core/timeline.py", "backend/editor_core/edit_commands.py",
                 "desktop/controllers/timeline_controller.py", "desktop/qml/TimelineTrack.qml",
                 "desktop/qml/MediaBin.qml", "desktop/qml/SourceMonitor.qml"],
        testes=["tests/test_asset_placement.py", "tests/test_asset_drop_qml.py", "desktop/asset_placement_check.py"])

HISTORY_SELECTION = "docs/ENTREGA-HISTORICO-SELECAO-2026-10-31.md"
HISTORY_SELECTION_RECIBO = "docs/reports/ENTREGA-HISTORICO-SELECAO-2026-10-31.json"
if (ROOT / HISTORY_SELECTION_RECIBO).is_file():
    selection_history = json.loads((ROOT / HISTORY_SELECTION_RECIBO).read_bytes())
    if (selection_history.get("status") != "delivered_and_installed"
            or not selection_history.get("historySelectionVerified") or not selection_history.get("historyJumpVerified")):
        raise ValueError("O recibo de histórico/seleção não confirma a entrega.")
    RECONCILIACAO["F04.04"] = dict(estado="entregue", evidencias=[HISTORY_SELECTION, HISTORY_SELECTION_RECIBO], lacuna="",
        modulos=["copilot/task_groups.py", "backend/editor_core/edit_commands.py",
                 "desktop/controllers/timeline_controller.py", "desktop/qml/HistoryPanel.qml"],
        testes=["tests/test_history_selection.py", "tests/test_history_selection_av.py",
                "tests/test_history_selection_qml.py", "desktop/history_selection_check.py"])

SELECTION_EDIT = "docs/ENTREGA-SELECAO-GRUPOS-2026-10-31.md"
SELECTION_EDIT_RECIBO = "docs/reports/ENTREGA-SELECAO-GRUPOS-2026-10-31.json"
if (ROOT / SELECTION_EDIT_RECIBO).is_file():
    selection_edit = json.loads((ROOT / SELECTION_EDIT_RECIBO).read_bytes())
    if (selection_edit.get("status") != "delivered_and_installed" or not selection_edit.get("selectionEditingVerified")
            or not selection_edit.get("groupMoveVerified") or not selection_edit.get("independentGroupCopies")):
        raise ValueError("O recibo de seleção/grupos não confirma a entrega.")
    RECONCILIACAO["F04.01"] = dict(estado="entregue", evidencias=[SELECTION_EDIT, SELECTION_EDIT_RECIBO], lacuna="",
        modulos=["backend/editor_core/selection_edit.py", "backend/editor_core/av_links.py",
                 "backend/editor_core/edit_commands.py", "desktop/controllers/timeline_controller.py",
                 "desktop/qml/TimelineClip.qml", "desktop/qml/Timeline.qml", "desktop/qml/Main.qml"],
        testes=["tests/test_selection_edit.py", "tests/test_selection_edit_av.py",
                "tests/test_selection_edit_qml.py", "desktop/selection_edit_check.py"])

CUT_WORKFLOW = "docs/ENTREGA-CORTES-VINCULADOS-2026-10-31.md"
CUT_WORKFLOW_RECIBO = "docs/reports/ENTREGA-CORTES-VINCULADOS-2026-10-31.json"
if (ROOT / CUT_WORKFLOW_RECIBO).is_file():
    cut_workflow = json.loads((ROOT / CUT_WORKFLOW_RECIBO).read_bytes())
    if (cut_workflow.get("status") != "delivered_and_installed" or not cut_workflow.get("cutWorkflowVerified")
            or not cut_workflow.get("linkedAudioVerified") or not cut_workflow.get("effectiveSinkVerified")):
        raise ValueError("O recibo de cortes vinculados não confirma a entrega.")
    RECONCILIACAO["F04.02"] = dict(estado="entregue", evidencias=[CUT_WORKFLOW, CUT_WORKFLOW_RECIBO], lacuna="",
        modulos=["desktop/controllers/timeline_controller.py", "backend/editor_core/edit_commands.py",
                 "backend/editor_core/timeline.py", "backend/editor_core/trim_ops.py", "backend/editor_core/av_links.py"],
        testes=["tests/test_selected_cut.py", "tests/test_selected_cut_qml.py", "tests/test_cut_neighbor_locks.py",
                "tests/test_av_linked_core.py", "tests/test_temporal_edit_desktop.py", "desktop/cut_workflow_check.py"])

TEMPORAL_CURVES = "docs/ENTREGA-CURVAS-TEMPORAIS-2026-10-31.md"
TEMPORAL_CURVES_RECIBO = "docs/reports/ENTREGA-CURVAS-TEMPORAIS-2026-10-31.json"
if (ROOT / TEMPORAL_CURVES_RECIBO).is_file():
    temporal_curves = json.loads((ROOT / TEMPORAL_CURVES_RECIBO).read_bytes())
    if (temporal_curves.get("status") != "delivered_and_installed"
            or not temporal_curves.get("nestedCurvesVerified")
            or not temporal_curves.get("independentReferenceVerified")
            or not temporal_curves.get("childUnchanged")):
        raise ValueError("O recibo de curvas temporais não confirma a entrega parcial.")
    RECONCILIACAO["F04.06"] = dict(estado="entregue parcial",
        evidencias=[TEMPORAL_CURVES, TEMPORAL_CURVES_RECIBO],
        lacuna="Cópias de composição achatada e restante da matriz de ações aninhadas ainda sem prova própria; sem aceite físico/auditivo.",
        modulos=["backend/editor_core/trim_ops.py", "backend/editor_core/timeline.py",
                 "desktop/controllers/timeline_controller.py", "backend/editor_core/temporal_map.py"],
        testes=["tests/test_temporal_curves.py", "tests/test_temporal_edit_desktop.py",
                "tests/test_cut_neighbor_locks.py", "desktop/temporal_curves_check.py"])

COMPOSITION_COPY = "docs/ENTREGA-COPIAS-COMPOSICAO-2026-10-31.md"
COMPOSITION_COPY_RECIBO = "docs/reports/ENTREGA-COPIAS-COMPOSICAO-2026-10-31.json"
if (ROOT / COMPOSITION_COPY_RECIBO).is_file():
    composition_copy = json.loads((ROOT / COMPOSITION_COPY_RECIBO).read_bytes())
    if (composition_copy.get("status") != "delivered_and_installed"
            or not composition_copy.get("compositionCopiesVerified")
            or not composition_copy.get("independentReferenceVerified")
            or not composition_copy.get("capturedParentVerified")):
        raise ValueError("O recibo de cópias de composição não confirma a entrega parcial.")
    RECONCILIACAO["F04.06"] = dict(estado="entregue parcial",
        evidencias=[TEMPORAL_CURVES, TEMPORAL_CURVES_RECIBO, COMPOSITION_COPY, COMPOSITION_COPY_RECIBO],
        lacuna="Restante da matriz de ações aninhadas/múltiplos níveis e transformação mapped ao cruzar zero não comprovados; sem aceite físico/auditivo.",
        modulos=["backend/editor_core/trim_ops.py", "backend/editor_core/timeline.py",
                 "backend/editor_core/av_links.py", "backend/editor_core/group_composition.py",
                 "backend/editor_core/preview_cache.py", "backend/editor_core/audio_automation.py",
                 "desktop/controllers/timeline_controller.py"],
        testes=["tests/test_temporal_curves.py", "tests/test_composition_copy.py",
                "tests/test_audio_automation.py", "desktop/temporal_curves_check.py", "desktop/composition_copy_check.py"])

ONBOARDING_SUPPORT = "docs/ENTREGA-ABERTURA-DIAGNOSTICO-2026-10-31.md"
ONBOARDING_SUPPORT_RECIBO = "docs/reports/ENTREGA-ABERTURA-DIAGNOSTICO-2026-10-31.json"
if (ROOT / ONBOARDING_SUPPORT_RECIBO).is_file():
    onboarding_support = json.loads((ROOT / ONBOARDING_SUPPORT_RECIBO).read_bytes())
    if (onboarding_support.get("status") != "delivered_and_installed"
            or not all(onboarding_support.get(key) for key in
                ("noAiVerified", "noAiDispatchRefused", "unavailableProviderVerified",
                 "projectManagementVerified", "dependenciesVerified", "supportBundleVerified"))):
        raise ValueError("O recibo de abertura/diagnóstico não confirma os fluxos técnicos.")
    for onboarding_id in ("F01.01", "F01.02", "F01.03", "F01.04", "F11.01", "F15.05"):
        RECONCILIACAO[onboarding_id] = dict(estado="entregue",
            evidencias=[ONBOARDING_SUPPORT, ONBOARDING_SUPPORT_RECIBO], lacuna="",
            modulos=["desktop/controllers/project_controller.py", "desktop/controllers/app_controller.py",
                     "desktop/controllers/settings_controller.py", "desktop/controllers/copilot_controller.py",
                     "backend/ai_bridge.py", "app/log_safety.py", "app/logging_setup.py", "app/support_bundle.py",
                     "desktop/qml/Main.qml", "desktop/qml/SetupWizard.qml", "desktop/qml/Settings.qml"],
            testes=["tests/test_support_diagnostics.py", "tests/test_no_ai_delivery.py",
                    "tests/test_project_format_qml.py", "tests/test_setup_wizard.py",
                    "desktop/onboarding_support_check.py"])

PREVIEW_QUALITY = "docs/ENTREGA-QUALIDADE-PREVIA-2026-10-31.md"
PREVIEW_QUALITY_RECIBO = "docs/reports/ENTREGA-QUALIDADE-PREVIA-2026-10-31.json"
if (ROOT / PREVIEW_QUALITY_RECIBO).is_file():
    preview_quality = json.loads((ROOT / PREVIEW_QUALITY_RECIBO).read_bytes())
    if (preview_quality.get("status") != "delivered_and_installed"
            or not all(preview_quality.get(key) for key in
                ("previewQualityVerified", "resolutionsVerified", "pausedClockVerified",
                 "cacheControlsAndInvalidationVerified", "exportUnchanged", "queueQualityDedupVerified"))):
        raise ValueError("O recibo de qualidade da prévia não confirma os fluxos técnicos.")
    for preview_id in ("F05.03", "F05.05", "P368", "P369", "P370"):
        RECONCILIACAO[preview_id] = dict(estado="entregue",
            evidencias=[PREVIEW_QUALITY, PREVIEW_QUALITY_RECIBO], lacuna="",
            modulos=["backend/editor_core/common.py", "backend/editor_core/render.py",
                     "backend/editor_core/preview_cache.py", "desktop/controllers/preview_controller.py",
                     "desktop/controllers/player_controller.py", "desktop/qml/Player.qml"],
            testes=["tests/test_preview_quality.py", "desktop/preview_quality_check.py"])

DECODER_SCOPE = "docs/ENTREGA-DECODE-FALLBACK-2026-10-31.md"
DECODER_SCOPE_RECIBO = "docs/reports/ENTREGA-DECODE-FALLBACK-2026-10-31.json"
if (ROOT / DECODER_SCOPE_RECIBO).is_file():
    decoder_scope = json.loads((ROOT / DECODER_SCOPE_RECIBO).read_bytes())
    if (decoder_scope.get("status") != "delivered_and_installed"
            or not all(decoder_scope.get(key) for key in
                ("codecSeekVerified", "decodeStateVerified", "softwareFallbackVerified",
                 "concurrentAttributionRefused", "forcedSoftwareVerified"))):
        raise ValueError("O recibo de decode não confirma atribuição, seek e fallback reais.")
    for decoder_id in ("F05.04", "P361"):
        RECONCILIACAO[decoder_id] = dict(estado="entregue",
            evidencias=[DECODER_SCOPE, DECODER_SCOPE_RECIBO], lacuna="",
            modulos=["desktop/controllers/decoder_acceleration.py", "desktop/controllers/player_controller.py",
                     "desktop/qml/SourceMonitor.qml", "desktop/qml/MulticamMonitor.qml",
                     "desktop/qml/TrimMonitor.qml", "desktop/qml/AutoReframePanel.qml"],
            testes=["tests/test_decoder_scope.py", "tests/test_decoder_acceleration.py",
                    "desktop/decoder_scope_check.py"])

EFFECTS_WORKFLOW = "docs/ENTREGA-EFEITOS-PRESETS-2026-10-31.md"
EFFECTS_WORKFLOW_RECIBO = "docs/reports/ENTREGA-EFEITOS-PRESETS-2026-10-31.json"
if (ROOT / EFFECTS_WORKFLOW_RECIBO).is_file():
    effects_workflow = json.loads((ROOT / EFFECTS_WORKFLOW_RECIBO).read_bytes())
    if (effects_workflow.get("status") != "delivered_and_installed"
            or not all(effects_workflow.get(key) for key in
                ("effectsUiVerified", "presetsShareVerified", "parameterScopesVerified",
                 "historyAndIdentityVerified", "renderOrderVerified", "persistenceVerified"))):
        raise ValueError("O recibo de efeitos não confirma pilhas, presets, parâmetros e resultado real.")
    RECONCILIACAO["F06.01"] = dict(estado="entregue parcial",
        evidencias=[EFFECTS_WORKFLOW, EFFECTS_WORKFLOW_RECIBO],
        lacuna="Fluxo de efeitos/presets de vídeo entregue. Edição/ordem e presets da pilha audioEffects ainda precisam de controles e prova; verificar junto de F08.01.",
        modulos=["backend/editor_core/effect_stack.py", "backend/editor_core/presets.py",
                 "backend/editor_core/presets_store.py", "backend/editor_core/render_graph.py",
                 "backend/editor_core/edit_commands.py", "copilot/task_groups.py",
                 "desktop/controllers/timeline_controller.py", "desktop/qml/Inspector.qml",
                 "desktop/qml/EffectParameters.qml", "desktop/qml/EffectsBrowser.qml"],
        testes=["tests/test_effect_delivery.py", "tests/test_presets.py",
                "desktop/effects_workflow_check.py"])

AUDIO_STACK = "docs/ENTREGA-PILHA-AUDIO-2026-10-31.md"
AUDIO_STACK_RECIBO = "docs/reports/ENTREGA-PILHA-AUDIO-2026-10-31.json"
if (ROOT / AUDIO_STACK_RECIBO).is_file():
    audio_stack = json.loads((ROOT / AUDIO_STACK_RECIBO).read_bytes())
    if (audio_stack.get("status") != "delivered_and_installed"
            or not all(audio_stack.get(key) for key in
                ("audioEffectsUiVerified", "audioPresetsVerified", "historyAndIdentityVerified",
                 "renderOrderVerified", "limiterCeilingVerified", "noAudioClipRefused",
                 "videoScopeCatalogVerified", "persistenceVerified", "videoWorkflowVerified", "cacheUpgradeVerified"))):
        raise ValueError("O recibo da pilha de áudio não confirma os dois domínios de efeitos.")
    common_audio_evidence = [AUDIO_STACK, AUDIO_STACK_RECIBO, EFFECTS_WORKFLOW, EFFECTS_WORKFLOW_RECIBO]
    RECONCILIACAO["F06.01"] = dict(estado="entregue",
        evidencias=common_audio_evidence, lacuna="",
        modulos=["backend/editor_core/presets.py", "backend/editor_core/audio_registry.py",
                 "desktop/controllers/timeline_controller.py", "desktop/qml/AudioEffectStack.qml",
                 "desktop/qml/Inspector.qml", "desktop/qml/EffectsBrowser.qml"],
        testes=["tests/test_audio_stack_delivery.py", "tests/test_effect_delivery.py",
                "desktop/audio_stack_check.py", "desktop/effects_workflow_check.py"])
    RECONCILIACAO["F08.01"] = dict(estado="entregue parcial",
        evidencias=[AUDIO_STACK, AUDIO_STACK_RECIBO],
        lacuna="Pilha de efeitos, presets, teto e amostras do limitador comprovados. Falta reconciliar ganho/fades/pan/mute/solo, buses, medidores e a avaliação auditiva no escopo integral de mixagem.",
        modulos=["backend/editor_core/audio_registry.py", "backend/editor_core/captions.py",
                 "engines/audio/filters.py", "desktop/qml/AudioEffectStack.qml"],
        testes=["tests/test_audio_stack_delivery.py", "tests/test_audio_latency.py", "desktop/audio_stack_check.py"])

PROGRAM_METER = "docs/ENTREGA-MEDIDORES-PROGRAMA-2026-10-31.md"
PROGRAM_METER_RECEIPT = "docs/reports/ENTREGA-MEDIDORES-PROGRAMA-2026-10-31.json"
if (ROOT / PROGRAM_METER_RECEIPT).is_file():
    meter = json.loads((ROOT / PROGRAM_METER_RECEIPT).read_bytes())
    if (meter.get("status") != "delivered_and_installed"
            or not all(meter.get(key) for key in
                ("pcmCompared", "channelSeparationVerified", "preListeningGainVerified",
                 "transportResetVerified", "otherPlayerIgnored", "meterUiPresent"))):
        raise ValueError("O recibo dos medidores não confirma PCM e ciclo de transporte reais.")
    row = RECONCILIACAO["F08.01"]
    row["evidencias"] = [*row["evidencias"], PROGRAM_METER, PROGRAM_METER_RECEIPT]
    row["lacuna"] = ("Pilha de efeitos/presets/limitador e medidores do PCM real do Programa "
                     "comprovados. Falta mesa de buses/roteamento/histórico, reconciliação "
                     "completa de ganho/fades/pan/mute/solo e avaliação auditiva. "
                     "O tap é anterior ao volume/mudo de escuta, não mede saída física ou cada bus/faixa.")
    row["modulos"] = [*row["modulos"], "desktop/controllers/program_audio_meter.py",
                      "desktop/qml/ProgramAudioMeter.qml", "desktop/controllers/player_controller.py"]
    row["testes"] = [*row["testes"], "tests/test_program_audio_meter.py", "desktop/program_meter_check.py"]

AUDIO_MIXER = "docs/ENTREGA-MESA-MIXAGEM-2026-10-31.md"
AUDIO_MIXER_RECEIPT = "docs/reports/ENTREGA-MESA-MIXAGEM-2026-10-31.json"
if (ROOT / AUDIO_MIXER_RECEIPT).is_file():
    mixer = json.loads((ROOT / AUDIO_MIXER_RECEIPT).read_bytes())
    if (mixer.get("status") != "delivered_and_installed"
            or not all(mixer.get(key) for key in
                ("mixerUiVerified", "sharedHistoryVerified", "closedSequenceRoutesVerified",
                 "invalidGraphRefused", "busEffectsVerified", "masterMuteVerified",
                 "hierarchicalSoloVerified", "trackSoloVerified", "persistenceVerified", "layoutTabRestored"))):
        raise ValueError("O recibo da mesa não confirma controles, composição e reabertura reais.")
    row = RECONCILIACAO["F08.01"]
    row["evidencias"] = [*row["evidencias"], AUDIO_MIXER, AUDIO_MIXER_RECEIPT]
    row["lacuna"] = ("Pilha/presets, medidores PCM do Programa e mesa com buses/roteamento/histórico, "
                     "ganho/pan/mute/solo por faixa/bus comprovados. Falta reconciliar fades/curvas "
                     "do clipe e contrato completo de escuta; tap pré-volume de escuta não mede "
                     "dispositivo físico nem cada faixa/bus.")
    row["modulos"] = [*row["modulos"], "backend/editor_core/audio_mix_edit.py",
                      "backend/editor_core/submix.py", "backend/editor_core/render_graph.py",
                      "copilot/task_groups.py", "desktop/qml/AudioMixPanel.qml"]
    row["testes"] = [*row["testes"], "tests/test_audio_mix_edit.py", "desktop/audio_mixer_check.py"]

AUDIO_ENVELOPE = "docs/ENTREGA-CURVAS-AUDIO-2026-10-31.md"
AUDIO_ENVELOPE_RECEIPT = "docs/reports/ENTREGA-CURVAS-AUDIO-2026-10-31.json"
if (ROOT / AUDIO_ENVELOPE_RECEIPT).is_file():
    envelope = json.loads((ROOT / AUDIO_ENVELOPE_RECEIPT).read_bytes())
    if (envelope.get("status") != "delivered_and_installed"
            or not all(envelope.get(key) for key in
                ("curveUiVerified", "historyVerified", "linearFadesVerified", "holdVerified",
                 "pulse60fpsVerified", "splitPreservesEnvelope", "pcmMeterVerified",
                 "audioOnlyStackAndTrackGainVerified", "persistenceVerified"))):
        raise ValueError("O recibo das curvas não confirma controles, PCM e reabertura reais.")
    row = RECONCILIACAO["F08.01"]
    row["estado"] = "homologação humana pendente"
    row["evidencias"] = [*row["evidencias"], AUDIO_ENVELOPE, AUDIO_ENVELOPE_RECEIPT]
    row["lacuna"] = ("Mixagem reconciliada tecnicamente: ganho, fades/curvas por amostra/60fps, "
                     "pan, mute/solo, efeitos, buses/histórico e PCM do Programa contra prévia/export. "
                     "Falta escuta e aceite do dispositivo físico; não aprovados sem uso de som/tela. "
                     "Tap anterior ao volume/mudo de escuta, sem medição por faixa/bus/dispositivo.")
    row["modulos"] = [*row["modulos"], "backend/editor_core/audio_automation.py", "backend/editor_core/render.py"]
    row["testes"] = [*row["testes"], "tests/test_audio_envelope_samples.py", "desktop/audio_envelope_check.py"]
    RESPONSAVEL["F08.01"] = "humano (escuta/dispositivo)"
    row = RECONCILIACAO["F06.01"]
    row["evidencias"] = [*row["evidencias"], AUDIO_ENVELOPE, AUDIO_ENVELOPE_RECEIPT]
    row["modulos"] = [*row["modulos"], "backend/editor_core/render.py"]
    row["testes"] = [*row["testes"], "desktop/audio_envelope_check.py"]

VISUAL_COMPOSITION = "docs/ENTREGA-COMPOSICAO-VISUAL-2026-10-31.md"
VISUAL_COMPOSITION_RECEIPT = "docs/reports/ENTREGA-COMPOSICAO-VISUAL-2026-10-31.json"
if (ROOT / VISUAL_COMPOSITION_RECEIPT).is_file():
    visual = json.loads((ROOT / VISUAL_COMPOSITION_RECEIPT).read_bytes())
    if (visual.get("status") != "delivered_and_installed"
            or not all(visual.get(key) for key in
                ("visualUiVerified", "alphaIntersectionVerified", "maskInvertVerified",
                 "transformCropVerified", "rgbBlendVerified", "trackMatteAlphaLumaVerified",
                 "matteTimingAndShowSourceVerified", "historyAndRefusalVerified",
                 "exportMaskScalingVerified", "emptyFirstTrackGainVerified",
                 "decodedFrameSamplesVerified", "persistenceVerified"))
            or len(visual.get("states", [])) != 7
            or len(visual.get("qtCpuImageComparisons", [])) != 7
            or any(item.get("status") != "not_approved"
                   for item in visual["qtCpuImageComparisons"])):
        raise ValueError("O recibo visual não confirma composição real e limitação CPU conservada.")
    RECONCILIACAO["F06.02"] = dict(estado="entregue",
        evidencias=[VISUAL_COMPOSITION, VISUAL_COMPOSITION_RECEIPT],
        lacuna="Caminhos estáticos de transform/crop/blend/chroma/máscaras/track matte comprovados "
               "entre faixas de vídeo. Não aprova animação F06.03, desenho por gesto, HDR ou monitor físico. "
               "Qt CPU toImage offscreen tem negativo BT709 preservado em F05.02.",
        modulos=["backend/editor_core/render.py", "backend/editor_core/render_graph.py",
                 "backend/editor_core/mask_graph.py", "backend/editor_core/track_mattes.py",
                 "backend/editor_core/visual_transform.py", "backend/editor_core/visual_controls.py",
                 "backend/desktop/controllers/timeline_controller.py", "desktop/qml/VisualCompositionPanel.qml"],
        testes=["tests/test_visual_composition_delivery.py", "tests/test_mask_graph.py",
                "tests/test_blend_modes.py", "desktop/visual_composition_check.py"])
    RECONCILIACAO["F05.02"] = dict(estado="entregue parcial",
        evidencias=[VISUAL_COMPOSITION, VISUAL_COMPOSITION_RECEIPT],
        lacuna="Prévia/export e planos reais do sink conferem sete composições SDR BT709. "
               "Qt6.11.2 toImage CPU sem RHI diverge por coeficientes BT601 apesar de metadata BT709; "
               "negativo preservado, não corrigido nem aprovado. Demais efeitos/transições/texto/cor/HDR "
               "e apresentação física continuam fora dessa prova.",
        modulos=["backend/editor_core/render.py", "backend/editor_core/render_graph.py",
                 "desktop/visual_composition_check.py"],
        testes=["tests/test_visual_composition_delivery.py", "desktop/visual_composition_check.py"])

FRAME_ANIMATION = "docs/ENTREGA-ANIMACAO-QUADROS-2026-10-31.md"
FRAME_ANIMATION_RECEIPT = "docs/reports/ENTREGA-ANIMACAO-QUADROS-2026-10-31.json"
if (ROOT / FRAME_ANIMATION_RECEIPT).is_file():
    animation = json.loads((ROOT / FRAME_ANIMATION_RECEIPT).read_bytes())
    if (animation.get("status") != "delivered_and_installed"
            or animation.get("focusPassedCases") != 25
            or not all(animation.get(key) for key in
                ("curveUiVerified", "curveFramePtsVerified", "pulse60fpsVerified",
                 "copyRetimeSplitVerified", "independentVolumePreserved", "historyVerified",
                 "overlayAspectAndSourceTimeVerified", "decodedFrameSamplesVerified", "persistenceVerified"))
            or len(animation.get("states", [])) != 4):
        raise ValueError("O recibo de animação não confirma curvas reais, cópia/tempo e reabertura.")
    RECONCILIACAO["F06.03"] = dict(estado="entregue",
        evidencias=[FRAME_ANIMATION, FRAME_ANIMATION_RECEIPT, AUDIO_ENVELOPE, AUDIO_ENVELOPE_RECEIPT],
        lacuna="Curvas de transformação de vídeo/overlay por quadro e volume por amostra reconciliadas: "
               "preview/export, edição QML, Hold/60fps, cópia, split, rate stretch e histórico. "
               "Não aprova desenho físico, desempenho prolongado, HDR nem Qt CPU toImage (F05.02).",
        modulos=["backend/editor_core/frame_animation.py", "backend/editor_core/keyframes.py",
                 "backend/editor_core/keyframe_editor.py", "backend/editor_core/timeline.py",
                 "backend/editor_core/render.py", "backend/editor_core/render_graph.py",
                 "backend/editor_core/overlay_graph.py", "desktop/controllers/timeline_controller.py",
                 "desktop/qml/KeyframeGraphEditor.qml"],
        testes=["tests/test_frame_animation.py", "tests/test_keyframes.py", "tests/test_attributes.py",
                "tests/test_timeline_keyframes.py", "desktop/frame_animation_check.py"])
    RECONCILIACAO["F05.02"]["evidencias"] += [FRAME_ANIMATION, FRAME_ANIMATION_RECEIPT]

GRADE_HISTORY = "docs/ENTREGA-COR-HISTORICO-2026-10-31.md"
GRADE_HISTORY_RECEIPT = "docs/reports/ENTREGA-COR-HISTORICO-2026-10-31.json"
if (ROOT / GRADE_HISTORY_RECEIPT).is_file():
    grade_history=json.loads((ROOT/GRADE_HISTORY_RECEIPT).read_bytes())
    if (grade_history.get("status")!="delivered_and_installed"
            or grade_history.get("focusPassedCases")!=12
            or not all(grade_history.get(key) for key in
                ("gradeQmlGestureVerified", "combinedPreviewExportVerified",
                 "effectTransitionMaskGradeVerified", "textTemporalWitnessVerified",
                 "mixedAudioReferenceVerified", "cacheInvalidationVerified", "gradeUndoVerified",
                 "decodedFrameSamplesVerified", "matchingSourceWindowVerified",
                 "ownExeCheckpointVerified", "ownExeReopenVerified"))
            or len(grade_history.get("states",[]))!=2):
        raise ValueError("O recibo de cor não confirma histórico/cena combinada e gates próprios do pacote.")
    row=RECONCILIACAO["F05.02"]
    row["estado"]="entregue"
    row["evidencias"] += [GRADE_HISTORY,GRADE_HISTORY_RECEIPT]
    row["lacuna"]=("Fluxo SDR combinado reconciliado: prévia/export de efeito, transição, máscara, texto, cor e mixagem, "
                   "referência independente, cache invalidado e undo de cor. Cena na janela de fontes idênticas, "
                   "Python/Qt iguais ao bundle; próprio EXE passou checkpoint/reabertura. Não é cena executada no EXE, "
                   "HDR/corpus de codecs ou apresentação física. QtCPU toImage negativo QA conservado.")
    row["modulos"] += ["backend/editor_core/grade_edit.py", "desktop/controllers/grade_controller.py",
                        "copilot/task_groups.py", "desktop/window.py", "desktop/qml/GradePanel.qml"]
    row["testes"] += ["tests/test_grade_history.py", "artifacts/composed_preview_20261031/working-r5/checker.py"]
    row=RECONCILIACAO["F04.04"]
    row["evidencias"] += [GRADE_HISTORY,GRADE_HISTORY_RECEIPT]
    row["lacuna"]="Histórico manual inclui cor por delta, gestos/recusas/controle atualizado; copiloto/rollback de grade tem escopo próprio ainda aberto em F11.03."
    row["modulos"] += ["backend/editor_core/grade_edit.py", "desktop/controllers/grade_controller.py"]
    row["testes"] += ["tests/test_grade_history.py"]

COPILOT_HISTORY = "docs/ENTREGA-COPILOTO-HISTORICO-2026-10-31.md"
COPILOT_HISTORY_RECEIPT = "docs/reports/ENTREGA-COPILOTO-HISTORICO-2026-10-31.json"
if (ROOT/COPILOT_HISTORY_RECEIPT).is_file():
    copilot_history=json.loads((ROOT/COPILOT_HISTORY_RECEIPT).read_bytes())
    if (copilot_history.get("status")!="delivered_and_installed"
            or copilot_history.get("focusPassedCases")!=16
            or not all(copilot_history.get(key) for key in
                ("copilotGradeTaskVerified", "gradeUndoVerified", "mixedTaskUndoVerified",
                 "failedMixedTaskRecovered", "matchingSourceWindowVerified",
                 "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo do copiloto não confirma histórico/recuperação e pacote próprios.")
    for criterion in ("F11.03", "F11.04"):
        row=RECONCILIACAO.setdefault(criterion,dict(evidencias=[],modulos=[],testes=[]))
        row["estado"]="entregue parcial"
        row["evidencias"] += [COPILOT_HISTORY,COPILOT_HISTORY_RECEIPT]
        row["modulos"] += ["copilot/autonomous.py", "copilot/task_groups.py", "desktop/controllers/copilot_controller.py"]
        row["testes"] += ["tests/test_copilot_grade_history.py", "artifacts/copilot_grade_20261031/scene-r3/checker.py"]
    RECONCILIACAO["F11.03"]["lacuna"]=("Grade/timeline compartilham histórico e recuperação verificada; falha de rollback é explícita. "
        "Planos QA tipados injetados, sem avaliação LLM. Revisão integral de propostas/aplicação coerente e demais ferramentas/jobs/assets ainda abertos; commits por ferramenta.")
    RECONCILIACAO["F11.04"]["lacuna"]=("Autônomo recusa revisão mudada desde proposta/entre passos; rollback recusa apagar edição independente. "
        "Nesse caso passos anteriores podem permanecer e falha é informada. Demais rotas de proposta/revisão continuam abertas.")
    RECONCILIACAO["F04.04"]["evidencias"] += [COPILOT_HISTORY,COPILOT_HISTORY_RECEIPT]
    RECONCILIACAO["F04.04"]["lacuna"]="Cor manual e tarefas grade/timeline do copiloto usam histórico comum. F11.03/F11.04 parciais por demais ferramentas, revisão de propostas e concorrência."

PROPOSAL_REVIEW = "docs/ENTREGA-PROPOSTAS-REVISADAS-2026-10-31.md"
PROPOSAL_REVIEW_RECEIPT = "docs/reports/ENTREGA-PROPOSTAS-REVISADAS-2026-10-31.json"
if (ROOT/PROPOSAL_REVIEW_RECEIPT).is_file():
    proposal_review=json.loads((ROOT/PROPOSAL_REVIEW_RECEIPT).read_bytes())
    if (proposal_review.get("status")!="delivered_and_installed"
            or proposal_review.get("focusPassedCases")!=24
            or proposal_review.get("reviewedTextFrames")!=[81,82,83]
            or not all(proposal_review.get(key) for key in
                ("exactReviewedTextVerified", "storedInvalidPlanRefused", "reviewedTextAudioUnchanged",
                 "matchingSourceWindowVerified", "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo de propostas não confirma ações revisadas, duração e pacote próprios.")
    for criterion in ("F11.03", "F11.04"):
        row=RECONCILIACAO[criterion]
        row["evidencias"] += [PROPOSAL_REVIEW,PROPOSAL_REVIEW_RECEIPT]
        row["modulos"] += ["backend/editor_core/assistant_edits.py", "backend/editor_core/assistant.py", "desktop/qml/CopilotPanel.qml"]
        row["testes"] += ["tests/test_assistant_exact_apply.py", "artifacts/proposal_apply_20261031/scene-r3/checker.py"]
    RECONCILIACAO["F11.03"]["lacuna"]=("Proposta salva mostra valores/defaults, aplica lote numa revisão com travas e recusa atômica; Undo/Redo. "
        "Texto0,1s conferido em3quadros após fade; fim exclusivo/caches19/26. Planos injetados, sem LLM. "
        "Todas14 ações em mídias/faixas/aninhadas/curvas e demais ferramentas/jobs ainda não reconciliadas.")
    RECONCILIACAO["F11.04"]["lacuna"] += " Origem/igualdade das ações e revisão atual de proposta salva recusadas sem gravar; rota autônoma mantém os limites de concorrência documentados."
    RECONCILIACAO["F05.02"]["evidencias"] += [PROPOSAL_REVIEW,PROPOSAL_REVIEW_RECEIPT]

ASSISTANT_MEDIA = "docs/ENTREGA-COPILOTO-MIDIA-2026-10-31.md"
ASSISTANT_MEDIA_RECEIPT = "docs/reports/ENTREGA-COPILOTO-MIDIA-2026-10-31.json"
if (ROOT/ASSISTANT_MEDIA_RECEIPT).is_file():
    assistant_media=json.loads((ROOT/ASSISTANT_MEDIA_RECEIPT).read_bytes())
    if (assistant_media.get("status")!="delivered_and_installed"
            or assistant_media.get("focusPassedCases")!=28
            or len(assistant_media.get("legacyActionTypes",[]))!=13
            or len(assistant_media.get("states",[]))!=3
            or not all(assistant_media.get(key) for key in
                ("pairedReorderVerified", "curveTrimPcmVerified", "historyVerified",
                 "matchingSourceWindowVerified", "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo de mídia do copiloto não confirma matriz, faixa/par, curva e pacote próprios.")
    row=RECONCILIACAO["F11.03"]
    row["evidencias"] += [ASSISTANT_MEDIA,ASSISTANT_MEDIA_RECEIPT]
    row["modulos"] += ["backend/editor_core/temporal_map.py", "backend/editor_core/timeline.py"]
    row["testes"] += ["tests/test_assistant_media_edits.py", "artifacts/assistant_media_20261031/scene-r1/checker.py"]
    row["lacuna"]=("Matriz de modelo/controller cobre13 tipos legados com histórico/Undo/Redo e preservação de outra faixa. "
        "Reordenação concreta/A-V e trim com curvas/reverso/rampa/aninhado/handles verificados; três estados de mídia têm referências independentes. "
        "Cena de mídia não cobre todos13, nem prova LLM/provedor/concorrência ou todos contextos de composição. Freeze de fonte é ambíguo e recusado. "
        "Fluxos mais amplos e ferramentas/jobs continuam abertos;14 em textos anteriores era erro de contagem.")
    RECONCILIACAO["F04.04"]["evidencias"] += [ASSISTANT_MEDIA,ASSISTANT_MEDIA_RECEIPT]

ASSISTANT_CONCURRENCY = "docs/ENTREGA-COPILOTO-CONCORRENCIA-2026-10-31.md"
ASSISTANT_CONCURRENCY_RECEIPT = "docs/reports/ENTREGA-COPILOTO-CONCORRENCIA-2026-10-31.json"
if (ROOT/ASSISTANT_CONCURRENCY_RECEIPT).is_file():
    assistant_concurrency=json.loads((ROOT/ASSISTANT_CONCURRENCY_RECEIPT).read_bytes())
    if (assistant_concurrency.get("status")!="delivered_and_installed"
            or assistant_concurrency.get("focusPassedCases")!=10
            or assistant_concurrency.get("independentLockAvailable")!=[False]
            or assistant_concurrency.get("concurrentHistoryLabels")!=["AI TASK #2","Texto independente"]
            or not all(assistant_concurrency.get(key) for key in
                ("concurrentHistoryWindowVerified", "historyVerified", "matchingSourceWindowVerified",
                 "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo de concorrência não confirma ordem real de histórico e pacote próprios.")
    for criterion in ("F11.03","F11.04"):
        row=RECONCILIACAO[criterion]
        row["evidencias"] += [ASSISTANT_CONCURRENCY,ASSISTANT_CONCURRENCY_RECEIPT]
        row["testes"] += ["tests/test_assistant_concurrency.py", "artifacts/assistant_concurrency_20261031/scene-r1/checker.py"]
        row["lacuna"] += (" Apply assistido serializa captura/aplicação/histórico com comando independente; Undo/Redo seguem ordem real. "
            "Projeto/proposta congelados para aplicar, sem apagar proposta nova. Contexto de análise/autônomo em andamento na troca de projeto, "
            "falha de registro/no-op e demais fluxos ainda não reconciliados.")

ASSISTANT_CONTEXT = "docs/ENTREGA-COPILOTO-CONTEXTO-2026-10-31.md"
ASSISTANT_CONTEXT_RECEIPT = "docs/reports/ENTREGA-COPILOTO-CONTEXTO-2026-10-31.json"
if (ROOT/ASSISTANT_CONTEXT_RECEIPT).is_file():
    assistant_context=json.loads((ROOT/ASSISTANT_CONTEXT_RECEIPT).read_bytes())
    if (assistant_context.get("status")!="delivered_and_installed"
            or assistant_context.get("focusPassedCases")!=16
            or assistant_context.get("criterionF1104")!="technically_delivered"
            or not all(assistant_context.get(key) for key in
                ("requestContextWindowVerified", "requestUiThreadVerified", "oldProjectPreserved",
                 "obsoleteRevisionGuardVerified", "matchingSourceWindowVerified",
                 "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo de contexto não confirma revisão/projeto guardados e pacote próprios.")
    row=RECONCILIACAO["F11.04"]
    row["estado"]="entregue"
    row["evidencias"] += [ASSISTANT_CONTEXT,ASSISTANT_CONTEXT_RECEIPT]
    row["modulos"] += ["copilot/autonomous.py", "desktop/controllers/copilot_controller.py"]
    row["testes"] += ["tests/test_assistant_request_context.py", "artifacts/assistant_context_20261031/scene-r1/checker.py"]
    row["lacuna"]=("Contrato técnico de recusar revisão/projeto obsoleto verificado no assistido e autônomo. "
        "Pedidos vinculados a contexto/token; resposta antiga descartada e GUI enfileirada; cancelamento antes de ferramenta/commit. "
        "Cancelamento é cooperativo, sem promessa de interrupção de provedor/rede; qualidade de provedor, efeitos externos e F11.03 têm critérios próprios.")
    row=RECONCILIACAO["F11.03"]
    row["evidencias"] += [ASSISTANT_CONTEXT,ASSISTANT_CONTEXT_RECEIPT]
    row["lacuna"]=("Matriz13 de ações e histórico/Undo/Redo, faixas/pares/curvas e aplicação concorrente verificados nos escopos dos recibos; "
        "projeto/revisão de pedidos reconciliados em F11.04. Falha no registro do histórico após aplicação, no-op, "
        "demais ferramentas/jobs e validação semântica/provedores continuam abertos.")

ASSISTANT_COMMIT = "docs/ENTREGA-COPILOTO-RECUPERACAO-2026-10-31.md"
ASSISTANT_COMMIT_RECEIPT = "docs/reports/ENTREGA-COPILOTO-RECUPERACAO-2026-10-31.json"
if (ROOT/ASSISTANT_COMMIT_RECEIPT).is_file():
    assistant_commit=json.loads((ROOT/ASSISTANT_COMMIT_RECEIPT).read_bytes())
    if (assistant_commit.get("status")!="delivered_and_installed"
            or assistant_commit.get("focusPassedCases")!=18
            or not all(assistant_commit.get(key) for key in
                ("assistantNoOpWindowVerified", "assistantCommitFailureWindowVerified", "historyBlockedUiVerified",
                 "matchingSourceWindowVerified", "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo de recuperação não confirma no-op, falhas protegidas e pacote próprios.")
    row=RECONCILIACAO["F11.03"]
    row["evidencias"] += [ASSISTANT_COMMIT,ASSISTANT_COMMIT_RECEIPT]
    row["testes"] += ["tests/test_assistant_commit_recovery.py", "artifacts/assistant_commit_20261031/scene-r1/checker.py"]
    row["lacuna"]=("Aplicação assistida sem alteração preserva revisão/Redo; falha de registro tenta restauração protegida. "
        "Falha de restauração/conflito conserva dados e entradas, bloqueando replay/nova mutação IA por projeto/sessão com aviso. "
        "Rotas autônomas legadas, demais ferramentas/jobs e validação semântica/provedores continuam sem reconciliação completa. "
        "Não há garantia de rollback genérico de efeitos externos nem aprovação física/auditiva.")

ASSISTANT_ACTIONS = "docs/ENTREGA-COPILOTO-ACOES-2026-10-31.md"
ASSISTANT_ACTIONS_RECEIPT = "docs/reports/ENTREGA-COPILOTO-ACOES-2026-10-31.json"
if (ROOT/ASSISTANT_ACTIONS_RECEIPT).is_file():
    assistant_actions=json.loads((ROOT/ASSISTANT_ACTIONS_RECEIPT).read_bytes())
    if (assistant_actions.get("status")!="delivered_and_installed"
            or assistant_actions.get("focusPassedCases")!=28
            or assistant_actions.get("criterionF1103")!="technically_delivered"
            or not all(assistant_actions.get(key) for key in
                ("automaticMediaActionsWindowVerified", "assistantNoOpWindowVerified", "historyVerified",
                 "pairedReorderVerified", "curveTrimPcmVerified", "matchingSourceWindowVerified",
                 "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo das ações não confirma matriz13, histórico e mídia próprios.")
    row=RECONCILIACAO["F11.03"]
    row["estado"]="entregue"
    row["evidencias"] += [ASSISTANT_ACTIONS,ASSISTANT_ACTIONS_RECEIPT]
    row["testes"] += ["tests/test_assistant_automatic_actions.py", "artifacts/assistant_autonomous_20261031/scene-r1/checker.py"]
    row["lacuna"]=("Contrato técnico das13 ações do modelo: escopo/valores revisáveis, aplicação protegida, "
        "um grupo coerente e Undo/Redo nos modos assistido/automático. Faixas/pares/curvas e no-op reconciliados; "
        "falha assistida de histórico tem recuperação protegida/fence explícito. "
        "Ferramentas com namespace/jobs e provedores têm contratos separados; não há promessa de rollback genérico "
        "de efeitos externos nem aprovação de qualidade LLM, física ou escuta.")

TRANSITION_CAPTION = "docs/ENTREGA-TRANSICOES-LEGENDAS-2026-10-31.md"
TRANSITION_CAPTION_RECEIPT = "docs/reports/ENTREGA-TRANSICOES-LEGENDAS-2026-10-31.json"
if (ROOT/TRANSITION_CAPTION_RECEIPT).is_file():
    transition_caption=json.loads((ROOT/TRANSITION_CAPTION_RECEIPT).read_bytes())
    criteria={"F06.04","F09.01","F09.02"}
    if (transition_caption.get("status")!="delivered_and_installed"
            or transition_caption.get("focusPassedCases")!=26
            or set(transition_caption.get("criteriaTechnicallyDelivered",[]))!=criteria
            or transition_caption.get("previewIdentityVersion")!=20
            or transition_caption.get("segmentCacheVersion")!=27
            or not all(transition_caption.get(key) for key in
                ("creationTransitionGuardVerified", "transitionAvailabilityVerified", "transitionPixelsVerified", "captionManualEditVerified",
                 "captionStyleHistoryVerified", "captionSafeAreaVerified", "captionMultilineFontVerified",
                 "captionFormatsVerified", "matchingSourceWindowVerified", "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo não confirma transições, legendas, histórico, mídia e pacote próprios.")
    for criterion in criteria:
        row=RECONCILIACAO.setdefault(criterion,dict(estado="pendente",evidencias=[],testes=[],modulos=[],lacuna=""))
        row["estado"]="entregue"
        row["evidencias"] += [TRANSITION_CAPTION,TRANSITION_CAPTION_RECEIPT]
        row["testes"] += ["tests/test_transition_caption_workflow.py", "artifacts/transition_caption_20261031/scene-r4/checker.py", "artifacts/transition_caption_20261031/format-import-r2.json"]
        row["modulos"] += (["backend/editor_core/transition_edit.py", "desktop/controllers/timeline_controller.py", "desktop/qml/Inspector.qml"]
            if criterion=="F06.04" else ["backend/editor_core/captions.py", "backend/editor_core/caption_style.py", "backend/editor_core/caption_edit.py", "desktop/controllers/caption_controller.py", "desktop/qml/CaptionDialog.qml"])
    RECONCILIACAO["F06.04"]["lacuna"]=("Contrato técnico: criação e edição de emenda em faixa de vídeo validam primeiro/vazio/limite pela duração de saída, "
        "distingue duração efetiva/salva do legado e explica recusa de camada sem cadeia xfade. Dissolve e regressões de endpoints reais; "
        "matriz aninhada ampla pertence a F04.06. Não é nova aprovação de todas as famílias ou apresentação física.")
    RECONCILIACAO["F09.01"]["lacuna"]=("Texto manual editado pelo Inspetor, duração/movimento/Undo/Redo, estilo/padrão/apply-all atômicos e travas verificados. "
        "Fonte escolhida, duas linhas e margens topo/rodapé medidas no preview/export; cache20/27. Sem seletor físico/monitor/avaliação de legibilidade humana.")
    RECONCILIACAO["F09.02"]["lacuna"]=("SRT/VTT/ASS/SSA exportados e reimportados pelo controller real, acentos/duas linhas/cue fracionário retidos. "
        "Precisão de milissegundo em SRT/VTT e centissegundo em ASS/SSA; não promete precisão que o formato não representa. Sem seletor nativo.")

COLOR_WORKFLOW = "docs/ENTREGA-COR-AVANCADA-2026-10-31.md"
COLOR_WORKFLOW_RECEIPT = "docs/reports/ENTREGA-COR-AVANCADA-2026-10-31.json"
if (ROOT/COLOR_WORKFLOW_RECEIPT).is_file():
    color_workflow=json.loads((ROOT/COLOR_WORKFLOW_RECEIPT).read_bytes())
    criteria={"F07.01","F07.04"}
    if (color_workflow.get("status")!="delivered_and_installed"
            or color_workflow.get("focusPassedCases")!=34
            or set(color_workflow.get("criteriaTechnicallyDelivered",[]))!=criteria
            or color_workflow.get("previewIdentityVersion")!=21
            or color_workflow.get("segmentCacheVersion")!=28
            or not all(color_workflow.get(key) for key in
                ("colorControlsVerified", "advancedGradePixelsVerified", "lutIntensityVerified", "referenceMatchVerified",
                 "colorCopyResetHistoryVerified", "matchingSourceWindowVerified", "ownExeCheckpointVerified",
                 "ownExeReopenVerified", "ownExeCopyReopenVerified"))):
        raise ValueError("O recibo não confirma controles, cor independente, histórico e pacote próprios.")
    for criterion in criteria:
        row=RECONCILIACAO.setdefault(criterion,dict(estado="pendente",evidencias=[],testes=[],modulos=[],lacuna=""))
        row["estado"]="entregue"
        row["evidencias"] += [COLOR_WORKFLOW,COLOR_WORKFLOW_RECEIPT]
        row["testes"] += ["tests/test_color_workflow.py", "artifacts/color_workflow_20261031/scene-r3/checker.py"]
        row["modulos"] += ["desktop/controllers/grade_controller.py", "desktop/qml/GradePanel.qml", "desktop/qml/ColorCurveEditor.qml", "backend/editor_core/grade_graph.py", "backend/editor_core/grade_edit.py", "backend/editor_core/grade_controls.py", "backend/editor_core/color_reference.py"]
    RECONCILIACAO["F07.01"]["lacuna"]=("Contrato técnicoSDR: exposiçãoEV, brilho/contraste/temperatura, curvas master/RGB, rodas/HSL, LUT/intensidade e antes/depois da camada "
        "com arquivo/preview contra referência literal. PlanosYUV Qt iguais ao decode; não aprova apresentação física, HDR ou todos os tipos de material.")
    RECONCILIACAO["F07.04"]["lacuna"]=("Cópia/colagem de correção global criativa com LUT própria no destino, referênciaRGB medida, reset e histórico/Undo/Redo guardados; keyframes preservados. "
        "Conversão técnica da sequência mantida. Referência mede fonte antes dos efeitos e usa aproximação por área64x64; sem promessa de reconstruir canais clipados, calibração física ou relocação/consolidação de projetos.")

VIDEO_SCOPES = "docs/ENTREGA-SCOPES-PROGRAMA-2026-10-31.md"
VIDEO_SCOPES_RECEIPT = "docs/reports/ENTREGA-SCOPES-PROGRAMA-2026-10-31.json"
if (ROOT/VIDEO_SCOPES_RECEIPT).is_file():
    video_scopes=json.loads((ROOT/VIDEO_SCOPES_RECEIPT).read_bytes())
    if (video_scopes.get("status")!="delivered_and_installed"
            or video_scopes.get("focusPassedCases")!=24
            or video_scopes.get("sourceFiles")!=594
            or video_scopes.get("criteriaPartiallyDelivered")!=["F07.03"]
            or video_scopes.get("hdrAbsoluteLuminanceVerified") is not False
            or video_scopes.get("hdrTransformsVerified") is not False
            or not all(video_scopes.get(key) for key in
                ("scopesVerified", "allFourQmlViews", "independentCodeSamplesVerified",
                 "matchingSourceWindowVerified", "ownExeCheckpointVerified", "ownExeReopenVerified"))):
        raise ValueError("O recibo não confirma os scopes de sinal reais ou seus limites HDR.")
    RECONCILIACAO["F07.03"]=dict(estado="entregue parcial",
        evidencias=[VIDEO_SCOPES,VIDEO_SCOPES_RECEIPT],
        modulos=["desktop/controllers/program_video_scopes.py","desktop/controllers/player_controller.py","desktop/qml/VideoScopesPanel.qml","desktop/qml/GradePanel.qml"],
        testes=["tests/test_program_video_scopes.py","artifacts/video_scopes_20261031/scene-r4/checker.py"],
        lacuna="Scopes de amostras nativas do Programa, grade até192×108/4Hz automático, waveform/parade/vectorscope/histograma com PTS/faixa/matriz/transferência/profundidade, níveis SDR e códigos10bit PQ/HLG reais. "
               "HDR em percentagem codificada, sem nits; faltam luminância absoluta/transformações HDR e apresentação física, associados a F07.02. RGB/planos GPU inacessíveis recusam; subamostragem pode omitir extremos fora da grade.")

HDR_PIPELINE = "docs/ENTREGA-HDR-POR-MIDIA-2026-10-31.md"
HDR_PIPELINE_RECEIPT = "docs/reports/ENTREGA-HDR-POR-MIDIA-2026-10-31.json"
if (ROOT/HDR_PIPELINE_RECEIPT).is_file():
    hdr_pipeline=json.loads((ROOT/HDR_PIPELINE_RECEIPT).read_bytes())
    if (hdr_pipeline.get("status")!="delivered_and_installed"
            or hdr_pipeline.get("focusPassedCases")!=23 or hdr_pipeline.get("sourceFiles")!=597
            or hdr_pipeline.get("criteriaPartiallyDelivered")!=["F07.02","F07.03"]
            or hdr_pipeline.get("previewIdentityVersion")!=22 or hdr_pipeline.get("segmentCacheVersion")!=29
            or hdr_pipeline.get("nativeHdrOutputVerified") is not False
            or not all(hdr_pipeline.get(key) for key in
                ("hdrBeforeCompositionVerified","mixedSdrHdrVerified","creativeComparisonKeepsConversion",
                 "legacyHdrIndicationVerified","independentCodeSamplesVerified","pqAndHlgNeutralReferenceVerified",
                 "fullRangeSdrBeforeMixVerified","matchingSourceWindowVerified","ownExeCheckpointVerified","ownExeReopenVerified"))):
        raise ValueError("O recibo não confirma a interpretação por fonte, referências e pacote SDR próprios.")
    RECONCILIACAO["F07.02"]=dict(estado="entregue parcial",evidencias=[HDR_PIPELINE,HDR_PIPELINE_RECEIPT],
        modulos=["backend/editor_core/color_pipeline.py","backend/editor_core/render.py","backend/editor_core/render_graph.py","desktop/controllers/grade_controller.py","desktop/qml/ColorManagementPanel.qml"],
        testes=["tests/test_hdr_pipeline.py","artifacts/hdr_pipeline_20261031/scene-r2/checker.py"],
        lacuna="Interpretação explícita/por metadados por fonte, PQ/HLG→float/tone mapping antes de composição/8bits, SDR completo normalizado, trabalho/saída SDR Rec.709/BT.1886 mostrados, antes/depois mantém técnica e legado/personalizado são indicados corretamente. "
               "HDR nativo, trabalho de gamut amplo, DV, compressão perceptual de gamut, composição gerenciada e todo alfa ainda não aprovados; combinações indisponíveis recusam. Nits são referência, não medição de monitor ou MaxCLL automático.")
    if "F07.03" in RECONCILIACAO:
        RECONCILIACAO["F07.03"]["evidencias"] += [HDR_PIPELINE,HDR_PIPELINE_RECEIPT]
        RECONCILIACAO["F07.03"]["testes"] += ["tests/test_hdr_pipeline.py","artifacts/hdr_pipeline_20261031/retained-levels-r3.json"]
        RECONCILIACAO["F07.03"]["lacuna"] += (" Transformações PQ/Hable/BT.1886 e HLG neutro foram verificadas em padrões conhecidos no pipeline SDR; cena mista e níveis contra referência independente, erro médio≤0,31código8bit. "
            "Isso não transforma o scope HDR percentual em leitura de nits/monitor físico nem aprova HDR nativo.")

HDR_NITS = "docs/ENTREGA-SCOPES-HDR-NITS-2026-11-01.md"
HDR_NITS_RECEIPT = "docs/reports/ENTREGA-SCOPES-HDR-NITS-2026-11-01.json"
if (ROOT/HDR_NITS_RECEIPT).is_file():
    hdr_nits=json.loads((ROOT/HDR_NITS_RECEIPT).read_bytes())
    if (hdr_nits.get("status")!="delivered_and_installed"
            or hdr_nits.get("focusPassedCases")!=22 or hdr_nits.get("sourceFiles")!=599
            or hdr_nits.get("criteriaTechnicallyDelivered")!=["F07.03","P218"]
            or hdr_nits.get("physicalLuminanceMeasured") is not False
            or hdr_nits.get("nativeHdrOutputVerified") is not False
            or not 0 <= hdr_nits.get("maximumReferenceErrorNits",float("inf")) < 1
            or not all(hdr_nits.get(key) for key in
                ("hdrNitsVerified","primariesNotMatrixVerified","hlgReferenceVerified",
                 "allSixQmlViews","hdrToSdrClearsNits","projectRevisionUnchangedByScopes",
                 "matchingSourceWindowVerified","ownExeCheckpointVerified","ownExeReopenVerified"))):
        raise ValueError("O recibo não confirma scopes HDR com metadados, referências e pacote próprios.")
    for criterion in ("F07.03","P218"):
        RECONCILIACAO[criterion]=dict(estado="entregue",evidencias=[HDR_NITS,HDR_NITS_RECEIPT],
            modulos=["desktop/controllers/hdr_luminance.py","desktop/controllers/program_video_scopes.py","desktop/controllers/player_controller.py","desktop/qml/VideoScopesPanel.qml"],
            testes=["tests/test_hdr_luminance_scopes.py","artifacts/hdr_scopes_20261031/scene-r1/checker.py"],
            lacuna="Contrato técnico de scopes do sinal entregue: amostras reais, metadados/faixa confirmados, primárias independentes da matriz, PQ absoluto e HLG com referência explícita1000nits/gama1,2 e OOTF compartilhada. Padrões conhecidos e referências independentes; SDR limpa nits antigos. Grade amostral≤192×108/4Hz não mede monitor nem necessariamente todos os extremos do vídeo. HDR nativo/gamut/composição gerenciada de F07.02 e apresentação física permanecem fora desta aprovação.")

EXPORT_SAFETY = "docs/ENTREGA-EXPORTACAO-SEGURA-2026-11-01.md"
EXPORT_SAFETY_RECEIPT = "docs/reports/ENTREGA-EXPORTACAO-SEGURA-2026-11-01.json"
if (ROOT/EXPORT_SAFETY_RECEIPT).is_file():
    export_safety=json.loads((ROOT/EXPORT_SAFETY_RECEIPT).read_bytes())
    if (export_safety.get("status")!="delivered_and_installed"
            or export_safety.get("focusPassedCases")!=10 or export_safety.get("sourceFiles")!=600
            or export_safety.get("criteriaPartiallyDelivered")!=["F13.04"]
            or not all(export_safety.get(key) for key in
                ("destinationCapacityRechecked","noClobberPublicationVerified","concurrentPublishersVerified",
                 "failedWorkCleanupVerified","realCancellationVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma publicação sem substituição, destino e falhas próprios.")
    RECONCILIACAO["F13.04"]=dict(estado="entregue parcial",evidencias=[EXPORT_SAFETY,EXPORT_SAFETY_RECEIPT],
        modulos=["backend/editor_core/render.py","backend/editor_core/job_service.py","desktop/controllers/export_controller.py"],
        testes=["tests/test_export_publication_safety.py","tests/test_export_desktop.py::test_cancel_no_meio_do_render","tests/test_export.py::test_destination_write_failure_is_actionable"],
        lacuna="Fila de render: destino/raiz com reserva mínima512MB antes da fila e ao iniciar, publicação atômica sem sobrescrever concorrentes, nome com sufixo, cancelamento real e limpeza de falhas de espaço/permissão demonstrados. Reserva não garante tamanhoCRF nem impede outro programa de ocupar disco. Matriz completa de fila/demais rotas de exportação ainda não comprovada; sem aprovação física.")

SELECTION_EXPORT = "docs/ENTREGA-EXPORTACAO-SELECAO-2026-11-01.md"
SELECTION_EXPORT_RECEIPT = "docs/reports/ENTREGA-EXPORTACAO-SELECAO-2026-11-01.json"
if (ROOT/SELECTION_EXPORT_RECEIPT).is_file():
    selection_export=json.loads((ROOT/SELECTION_EXPORT_RECEIPT).read_bytes())
    if (selection_export.get("status")!="delivered_and_installed"
            or selection_export.get("focusPassedCases")!=9 or selection_export.get("sourceFiles")!=601
            or selection_export.get("criteriaPartiallyDelivered")!=["F13.01"]
            or not all(selection_export.get(key) for key in
                ("selectionInNormalQueueVerified","selectionIdsCapturedVerified","selectionGapAudioVideoVerified",
                 "inoutClockVerified","qmlSelectionActionVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma seleção na fila, relógio In/Out e pacote próprios.")
    RECONCILIACAO["F13.01"]=dict(estado="entregue parcial",evidencias=[SELECTION_EXPORT,SELECTION_EXPORT_RECEIPT],
        modulos=["backend/editor_core/common.py","backend/editor_core/render.py","desktop/controllers/export_controller.py","desktop/window.py","desktop/qml/ExportDialog.qml"],
        testes=["tests/test_selection_export_queue.py","tests/test_export.py::test_export_sem_regiao_falha_na_hora"],
        lacuna="Sequência inteira, seleção e In/Out comuns demonstrados: seleção capturada pela fila normal/opções/progresso/cancelamento, sem mover relógios originais; QML envia IDs reais, seleção preserva intervalos/imagem/áudio e In/Out recorta relógio correto. Matriz completa de legendas/áudio/opções e seleções com composição/transições avançadas não aprovada por esta amostra; API síncrona histórica permanece distinta.")

CAPTION_DELIVERY = "docs/ENTREGA-LEGENDAS-2026-11-01.md"
CAPTION_DELIVERY_RECEIPT = "docs/reports/ENTREGA-LEGENDAS-2026-11-01.json"
if (ROOT/CAPTION_DELIVERY_RECEIPT).is_file():
    caption_delivery=json.loads((ROOT/CAPTION_DELIVERY_RECEIPT).read_bytes())
    if (caption_delivery.get("status")!="delivered_and_installed"
            or caption_delivery.get("focusPassedCases")!=15 or caption_delivery.get("sourceFiles")!=603
            or caption_delivery.get("criteriaTechnicallyDelivered")!=["F09.04"]
            or not all(caption_delivery.get(key) for key in
                ("burnSidecarNoneMediaVerified","composedCaptionClockVerified","nestedSpeedMediaVerified",
                 "legacyCaptionNoneVerified","sidecarNoClobberVerified","sidecarWarningsVerified",
                 "qmlCaptionOptionsVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma os três modos de legenda, relógios, falhas e pacote próprios.")
    RECONCILIACAO["F09.04"]=dict(estado="entregue",evidencias=[CAPTION_DELIVERY,CAPTION_DELIVERY_RECEIPT],
        modulos=["backend/editor_core/caption_delivery.py","backend/editor_core/captions.py","backend/editor_core/render.py","desktop/qml/ExportDialog.qml"],
        testes=["tests/test_caption_delivery.py"],
        lacuna="Contrato técnico queimada/separada/nenhuma demonstrado em mídia real e controles QML: RGB/pixels/tempos, SRT/VTT/ASS, janela de seleção/In-Out, aninhada2× e AAC/decode. Sidecar usa relógio composto/filhas/trim/rampa/reverso/freeze, publicação sem substituir e aviso quando pedido falha; legado none mantém títulos comuns. Não aprova corpus inteiro, toda matriz aninhada F04.06, SSA em render novo, todos estilos gráficos no sidecar, apresentação física ou voz.")

SMART_EXPORT = "docs/ENTREGA-SMART-RENDER-2026-11-01.md"
SMART_EXPORT_RECEIPT = "docs/reports/ENTREGA-SMART-RENDER-2026-11-01.json"
if (ROOT/SMART_EXPORT_RECEIPT).is_file():
    smart_export=json.loads((ROOT/SMART_EXPORT_RECEIPT).read_bytes())
    if (smart_export.get("status")!="delivered_and_installed"
            or smart_export.get("focusPassedCases")!=14 or smart_export.get("sourceFiles")!=605
            or smart_export.get("criteriaTechnicallyDelivered")!=["F13.05"]
            or not all(smart_export.get(key) for key in
                ("coldWarmAndLocalReuseExactRgbPcmVerified","colourMetadataVerified","corruptCacheRebuiltVerified",
                 "sourceHashBeyondStatVerified","cancelHashVerified","audioTailAndNoAudioVerified",
                 "qmlSmartOptionVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma Smart Rendering compatível, referência e pacote próprios.")
    RECONCILIACAO["F13.05"]=dict(estado="entregue",evidencias=[SMART_EXPORT,SMART_EXPORT_RECEIPT],
        modulos=["backend/editor_core/smart_export.py","backend/editor_core/common.py","backend/editor_core/render.py","desktop/controllers/export_controller.py","desktop/qml/ExportDialog.qml"],
        testes=["tests/test_smart_export.py"],
        lacuna="Contrato técnico de reuso compatível/íntegro demonstrado: frio/quente/edição local contra render integral com RGB/PCM exatos e tags, hash de fontes/runtime/cache, corrupção/JSON inválido, cancelamento/quota0 e áudio ausente/curto. FFV1/Matroska+ordinalCFR e PCM contínuo/AAC uma vez. Opt-in CPU/sequência inteira/FPSinteiro/≥8s; outros contextos render integral com motivo. Não é stream-copy de fontes nem promessa de desempenho; primeiro preparo/hash pode custar mais. Não aprova corpus inteiro de codecs/perfis, física ou voz.")

EXPORT_WORKFLOW = "docs/ENTREGA-FLUXO-EXPORTACAO-2026-11-01.md"
EXPORT_WORKFLOW_RECEIPT = "docs/reports/ENTREGA-FLUXO-EXPORTACAO-2026-11-01.json"
if (ROOT/EXPORT_WORKFLOW_RECEIPT).is_file():
    export_workflow=json.loads((ROOT/EXPORT_WORKFLOW_RECEIPT).read_bytes())
    if (export_workflow.get("status")!="delivered_and_installed"
            or export_workflow.get("focusPassedCases")!=20 or export_workflow.get("sourceFiles")!=607
            or export_workflow.get("criteriaTechnicallyDelivered")!=["F13.01","F13.02","F13.04"]
            or export_workflow.get("criteriaPartiallyDelivered")!=["F13.03"]
            or export_workflow.get("actualNvencOutputApproved") is not False
            or not all(export_workflow.get(key) for key in
                ("effectiveReadOnlyPlanVerified","audioPoliciesVerified","cpu1080And4kCutsAndPcmVerified",
                 "advertisedContainersVerified","fifoCancelAndShutdownVerified","queuedDiskAndPermissionFailureVerified",
                 "snapshotCpuRetryAndStaleRefusalVerified","asyncRealNvencProbeVerified","capturedRetrySummaryVerified","atomicProbeRegistrationVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma resumo/áudio/fila/CPU/ausênciaNVENC e pacote próprios.")
    flow_modules=["backend/editor_core/render.py","backend/editor_core/common.py","backend/editor_core/job_service.py","backend/editor_core/encoder_probe.py","backend/editor_core/capabilities.py","desktop/controllers/export_controller.py","desktop/controllers/jobs_controller.py","desktop/qml/ExportDialog.qml","desktop/qml/JobsPanel.qml"]
    for criterion,scope in {
        "F13.01":"Sequência inteira, seleção e In/Out na mesma fila com pedido capturado e resumo efetivo readonly de proporção/geometria/FPS/container/encoder/áudio/legendas. Mono/estéreo/semáudio correspondem a arquivo real/FFprobe; opçõesQML e contextos obsoletos verificados. A matriz aninhada inteira F04.06 e avaliação física não são aprovadas por esta amostra.",
        "F13.02":"H264/AAC CPU1080 eCPU4K comprovados em mídia real:60quadros/2s/30fps/cortes/RGB/660+880Hz/PCM igual. MP4/MKV/MOV anunciados passaram; estes últimos são contêineres, não outros codecs. Não há novo codecHEVC/ProRes anunciado no export atual. NVENC real indisponível aqui, sem aprovação de sua saída/desempenho.",
        "F13.04":"Dois slots/FIFO na chegada à porta de mídia/posição/cancelamento/shutdown definidos; canceling mantém polling. Espaço acaba na espera, retry, recusaEACCES e arquivo existente preservado demonstrados; limites de disco não são previsão/reserva de tamanhoCRF. Não alteradas ACLs nem preenchido disco; falhas de espaço/permissão injetadas privadamente. Não promete ordem de criação de threads concorrentes nem aprova todos os dispositivos físicos.",
    }.items():
        RECONCILIACAO[criterion]=dict(estado="entregue",evidencias=[EXPORT_WORKFLOW,EXPORT_WORKFLOW_RECEIPT],modulos=flow_modules,testes=["tests/test_export_workflow.py"],lacuna=scope)
    RECONCILIACAO["F13.03"]=dict(estado="entregue parcial",evidencias=[EXPORT_WORKFLOW,EXPORT_WORKFLOW_RECEIPT],modulos=flow_modules,testes=["tests/test_export_workflow.py"],
        lacuna="CPU1080/4K preservou cortes/duração/sincronia medida; falha real induzida de encoder mostra causa e permite retryCPU do pedido capturado, recusando revisão nova. NVENC real em4K falhou porCannot load nvcuda.dll; probe64×64 confirmou indisponibilidade e agora a informa sem inferir suporte pela compilação. SaídaNVENC atual NÃO aprovada, nenhum driver instalado/alterado e sem aprovação por transferência histórica.")

PROCESS_RECOVERY = "docs/ENTREGA-ENCERRAMENTO-PROCESSOS-2026-11-01.md"
PROCESS_RECOVERY_RECEIPT = "docs/reports/ENTREGA-ENCERRAMENTO-PROCESSOS-2026-11-01.json"
if (ROOT/PROCESS_RECOVERY_RECEIPT).is_file():
    process_recovery=json.loads((ROOT/PROCESS_RECOVERY_RECEIPT).read_bytes())
    if (process_recovery.get("status")!="delivered_and_installed"
            or process_recovery.get("focusPassedCases")!=14 or process_recovery.get("sourceFiles")!=608
            or process_recovery.get("forcedParentDeathCleanupApproved") is not False
            or not all(process_recovery.get(key) for key in
                ("atomicWorkerCreationVerified","creationShutdownRaceReproduced","terminalAndCancelRefusalVerified",
                 "registrationErrorChildCleanupVerified","voiceWorkerProtocolVerified",
                 "exportCancellationAndCacheRegressionVerified","injectedWriteAndRecoveryFailureVerified","forcedCommittedReopenVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma criação/registro/coleta e pacote próprios.")
    for criterion,scope in {
        "F15.01":"Criação/registro dos workers agora partilha lock da coleta do shutdown; corrida reproduzida e reparada, recusa terminal/cancelado/fechado/filho ativo e limpeza na falha de registro. Dez novos/quatro regressões, pacote/checkpoint próprios. EXE privado encerrado à força pela árvore do harness durante export: cortes/ganho/revisão11/mídia/dez revisões conservaram bytes e núcleo congelado reabriu com job interrupted. Não exercita morte dentro de fsync/replace ou gesto não confirmado, nem limpeza automática de descendentes após morte do pai. F15.01 permanece parcial.",
        "F15.02":"Regressões selecionadas de falha de replace com limpeza de temporário e ENOSPC privado no fsync da recuperação preservando arquivo original/retry passaram nos mesmos fontes congelados. Não preenche disco nem altera ACL; não aprova matriz completa de comandos de salvamento nem recuperação de toda falha de I/O. F15.02 permanece parcial.",
    }.items():
        old=RECONCILIACAO.get(criterion,{})
        RECONCILIACAO[criterion]=dict(estado="entregue parcial",evidencias=list(dict.fromkeys([*old.get("evidencias",[]),PROCESS_RECOVERY,PROCESS_RECOVERY_RECEIPT])),
            modulos=["backend/editor_core/job_service.py","backend/editor_core/jobs.py","backend/editor_core/render.py","backend/editor_core/preview_cache.py","backend/editor_core/common.py","backend/editor_core/project_recovery.py"],
            testes=["tests/test_process_start_lifecycle.py","tests/test_atomic_json.py","tests/test_project_recovery.py"],lacuna=scope)

PERSISTENCE = "docs/ENTREGA-PERSISTENCIA-2026-11-01.md"
PERSISTENCE_RECEIPT = "docs/reports/ENTREGA-PERSISTENCIA-2026-11-01.json"
if (ROOT/PERSISTENCE_RECEIPT).is_file():
    persistence=json.loads((ROOT/PERSISTENCE_RECEIPT).read_bytes())
    if (persistence.get("status")!="technically_reconciled_on_installed_release"
            or persistence.get("criteriaTechnicallyDelivered")!=["F15.01","F15.02"]
            or persistence.get("sourceFiles")!=608
            or not all(persistence.get(key) for key in
                ("automaticCommittedMutationsPersistedVerified","forcedOwnExeReopenVerified",
                 "committedCutsGainAssetsHistoryMediaExact","lastIntactStateAfterWriteFailureVerified",
                 "successfulRetryVerified","corruptProjectRecoveryPreservesOriginalVerified"))):
        raise ValueError("O recibo não confirma persistência/reabertura/falhas privadas próprias.")
    for criterion,scope in {
        "F15.01":"Alterações confirmadas do próprio EXE salvas automaticamente em revisão11/dez versões de histórico; árvore privada encerrada à força durante export e núcleo congelado reabriu cortes/ganho/asset/revisão/mídia/histórico com bytes exatos, render interrupted. Backup/configurações conferidos. Não gesto não confirmado, timer periódico novo, morte dentro de fsync/replace, falha elétrica/dispositivo físico ou coleta automática de descendentes. Contrato técnico representativo com testes mínimos, sem aprovação física/voz/editor completo.",
        "F15.02":"ENOSPC injetado no fsync e EACCES nas tentativas de replace de patch_project mantiveram último projeto íntegro/revisão11/cortes/ganho/asset/histórico/mídia; sem temporários, reabertura e retry12. JSON danificado preservado byte a byte e restauração explícita do histórico passou. Sem disco cheio físico/ACL alterada, corpus ou todo ponto de escrita; contrato técnico representativo conforme testes mínimos autorizados.",
    }.items():
        old=RECONCILIACAO.get(criterion,{})
        RECONCILIACAO[criterion]=dict(estado="entregue",evidencias=list(dict.fromkeys([*old.get("evidencias",[]),PERSISTENCE,PERSISTENCE_RECEIPT])),
            modulos=old["modulos"],testes=old["testes"],lacuna=scope)

PROVIDER_READINESS = "docs/ENTREGA-PRONTIDAO-IA-2026-11-01.md"
PROVIDER_READINESS_RECEIPT = "docs/reports/ENTREGA-PRONTIDAO-IA-2026-11-01.json"
if (ROOT/PROVIDER_READINESS_RECEIPT).is_file():
    readiness=json.loads((ROOT/PROVIDER_READINESS_RECEIPT).read_bytes())
    if (readiness.get("status")!="delivered_and_installed" or readiness.get("focusPassedCases")!=17
            or readiness.get("sourceFiles")!=610 or readiness.get("criteriaTechnicallyDelivered")!=["F11.02"]
            or readiness.get("privateProtocolAdaptersVerified")!=["OpenAI-compatible","Anthropic","Gemini","Ollama"]
            or not all(readiness.get(key) for key in
                ("explicitDraftJsonProbeVerified","asyncQtAndStaleDraftRefusalVerified",
                 "catalogueProvenanceAndNoMediaCapabilityGuessVerified","modelCacheContextAndFailureVerified",
                 "savedChoiceMatchingKeyPrivacyVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma provedor/modelo/estado/limites e pacote próprios.")
    RECONCILIACAO["F11.02"]=dict(estado="entregue",evidencias=[PROVIDER_READINESS,PROVIDER_READINESS_RECEIPT],
        modulos=["backend/provider_readiness.py","backend/providers.py","backend/ai_bridge.py","desktop/controllers/settings_controller.py","desktop/controllers/copilot_controller.py","desktop/qml/Settings.qml","desktop/qml/CopilotPanel.qml"],
        testes=["tests/test_provider_readiness.py","tests/test_ai_bridge.py"],
        lacuna="Escolher/salvar provedor/modelo e teste explícito assíncrono JSON com nonce, sem projeto/mídia, recusa de rascunho antigo e chave branca só no mesmo endpoint. Catálogo/inventário/resposta e capacidades distintos; cache por contexto/credencial/ABA/erro, fonte/estado no copiloto. HTTP privado dos quatro protocolos,17focados/pacote próprios; não qualidade/inferência de modelo real ou nuvem real. Não infere visão/imagem/vídeo/voz. Descoberta/listagem legadas síncronas não tiveram desempenho corrigido; timeout por requisição não prazo total contra servidor arbitrário. Sem física/voz/editor completo.")

AI_JOBS = "docs/ENTREGA-TAREFAS-IA-2026-11-01.md"
AI_JOBS_RECEIPT = "docs/reports/ENTREGA-TAREFAS-IA-2026-11-01.json"
if (ROOT/AI_JOBS_RECEIPT).is_file():
    ai_jobs=json.loads((ROOT/AI_JOBS_RECEIPT).read_bytes())
    if (ai_jobs.get("status")!="delivered_and_installed" or ai_jobs.get("focusPassedCases")!=29
            or ai_jobs.get("sourceFiles")!=613 or ai_jobs.get("criteriaTechnicallyDelivered")!=["F11.05"]
            or len(ai_jobs.get("replayKinds",[]))!=10
            or not all(ai_jobs.get(key) for key in
                ("capturedTypedReplayAndIdempotenceVerified","projectRevisionSequenceReplayFencesVerified",
                 "allActiveJobsAndOlderPagesVerified","structuredErrorAndQmlRetryVerified",
                 "assistantReplayRequiresReviewVerified","realRenderReplayAndDecodeVerified",
                 "autonomousJobHistoryCancelRecoveryVerified","lateCancelAndFailedRollbackTruthVerified",
                 "queuedRevisionAndHandoffRefusalVerified","textPayloadAndDestinationDisclosureVerified",
                 "providerContextSealBeforeSendVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma fila/erro/repetição/autônomo/envio e pacote próprios.")
    RECONCILIACAO["F11.05"]=dict(estado="entregue",evidencias=[AI_JOBS,AI_JOBS_RECEIPT],
        modulos=["backend/editor_core/job_replay.py","backend/editor_core/job_service.py","backend/editor_core/jobs.py","backend/editor_core/assistant_tasks.py","backend/assistant_transport.py","backend/ai_bridge.py","desktop/controllers/jobs_controller.py","desktop/controllers/copilot_controller.py","desktop/qml/JobsPanel.qml","desktop/qml/CopilotPanel.qml","copilot/autonomous.py"],
        testes=["tests/test_ai_job_replay.py","tests/test_jobs_panel.py"],
        lacuna="Dez kinds de pedidos capturados/repetição idempotente e cercas de projeto/revisão/sequência; todos ativos visíveis/terminais paginados/erros sanitizados e proposta repetida exige revisão. Autônomo é job/histórico, com cancelamento/commit tardio/rollback falho/not-started/handoff honestos. Aviso anterior e payload observado de texto/contexto/transcrição, sem binários originais, com selo de destino antes do envio.29focados/613fontes/pacote próprio. Históricos sem pedido e tipos externos usam painel original; não congela bytes externos nem garante abortar rede. Despacho não aprova execução de todos os motores neurais/ASR/voz ou qualidade/nuvem real; sem física/corpus/editor completo.")

VOICE_PUBLICATION = "docs/ENTREGA-PUBLICACAO-VOZ-2026-11-01.md"
VOICE_PUBLICATION_RECEIPT = "docs/reports/ENTREGA-PUBLICACAO-VOZ-2026-11-01.json"
if (ROOT/VOICE_PUBLICATION_RECEIPT).is_file():
    voice_publication=json.loads((ROOT/VOICE_PUBLICATION_RECEIPT).read_bytes())
    if (voice_publication.get("status")!="delivered_and_installed" or voice_publication.get("focusPassedCases")!=19
            or voice_publication.get("sourceFiles")!=616 or voice_publication.get("criteriaPartiallyDelivered")!=["F11.06"]
            or voice_publication.get("currentCudaAvailable") is not False
            or voice_publication.get("newRealNeuralVoiceGenerationApproved") is not False
            or not all(voice_publication.get(key) for key in
                ("voicePublicationCancelCommitBoundaryVerified","invalidAudioAndSaveFailureNoEmptyClipVerified",
                 "staleInsertionAndIndependentLibraryMergeVerified","outputHashAndProvenanceVerified",
                 "normalizationOwnedAndCanceledVerified","interruptedAndDevicePollingVerified",
                 "runtimeCudaProbeAndAdmissionVerified","ownExeCheckpointVerified"))):
        raise ValueError("O recibo não confirma publicação de voz/limites reais de dispositivo e pacote próprios.")
    RECONCILIACAO["F11.06"]=dict(estado="entregue parcial",evidencias=[VOICE_PUBLICATION,VOICE_PUBLICATION_RECEIPT],
        modulos=["backend/editor_core/voice.py","backend/editor_core/voice_output.py","backend/editor_core/voice_device.py","backend/editor_core/omnivoice_adapter.py","backend/editor_core/voice_conversion.py","desktop/controllers/voice_controller.py"],
        testes=["tests/test_voice_publication.py","tests/test_voice_export.py"],
        lacuna="Publicação normal/cancelamento/proveniência/hash/áudio válido/revisão/inserção/biblioteca/limpeza e normalização owned demonstrados com provider sintético e FFmpeg/WAV reais.19focados/pacote próprios. Observação real dos runtimes validados: CUDA indisponível, nenhuma SAPI PT-BR selecionável aqui; clone/conversão recusam VOICE_DEVICE_UNAVAILABLE sem criar job. Não há geração neural/nuvem/qualidade nova aprovada; arquivos presentes não comprovam hardware. Adaptadores de outras mídias/P396 continuam pendentes. Não atribuir causa específica ou transferir CUDA10/10 ao ambiente atual.")
    old=RECONCILIACAO.get("V02.03",{})
    RECONCILIACAO["V02.03"]=dict(estado="evidência histórica",evidencias=list(dict.fromkeys([*old.get("evidencias",[]),VOICE_PUBLICATION,VOICE_PUBLICATION_RECEIPT])),
        modulos=["backend/editor_core/voice_device.py","backend/editor_core/omnivoice_runtime.py","backend/editor_core/omnivoice_adapter.py"],
        testes=["tests/test_voice_publication.py"],
        lacuna="A geração CUDA real registrada em10/10 é preservada como prova histórica. No processo/runtime atual, torch reportou cudaAvailable=false/deviceCount0; observação dos fontes congelados confirmou indisponibilidade e recusa. Não houve carregamento de modelo/geração neural nova, reparo de driver ou diagnóstico de causa física. Requer prova real após disponibilidade do ambiente, sem substituir por PCM sintético.")

MOTION = "docs/ENTREGA-MOVIMENTO-CPU-2026-11-01.md"
MOTION_RECEIPT = "docs/reports/ENTREGA-MOVIMENTO-CPU-2026-11-01.json"
if (ROOT/MOTION_RECEIPT).is_file():
    motion=json.loads((ROOT/MOTION_RECEIPT).read_bytes())
    if (motion.get("status")!="delivered_and_installed" or motion.get("focusPassedCases")!=9
            or motion.get("sourceFiles")!=621 or motion.get("rollingShutterApproved") is not False
            or not all(motion.get(key) for key in ("trackingSimilarityVerified","fixedFramingVerified",
                "autoScaleBudgetAndBordersVerified","cacheIdentityAndCorruptionRecoveryVerified",
                "cancelLossStaleAndLockRefusalsVerified","sourceTimeTrimRetimeVerified",
                "historyAndReopenVerified","ownExeMotionVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma movimento/estabilização e próprio pacote.")
    modules=["backend/editor_core/motion_analysis.py","backend/editor_core/render.py","backend/editor_core/render_graph.py",
             "desktop/controllers/motion_controller.py","desktop/qml/MotionPanel.qml","desktop/motion_check.py"]
    descriptions={
        "P240":"No Motion fixa no primeiro quadro; trajetória LK/RANSAC independente de transform/áudio, com histórico e revisão. Jitter medido no próprio EXE contra fonte conhecida, prévia/export480p/reabertura. Limites/crop/teto visíveis; similaridade/CFR30fps, sem corpus, rolling shutter ou física.",
        "P241":"Envelope dos cantos define ampliação com margem, teto1–2× respeitado e risco explícito quando insuficiente/desligado. Oráculo independente de matriz/imagem/bordas no próprio EXE e caso de teto1.01 insuficiente. Sampler pode repetir bordas se limitado; não inventa conteúdo nem aprova toda câmera real.",
        "P242":"Janela de suavização ajustável, No Motion e Auto Scale/teto independentes; diferença de recorte/estabilidade medida nos MP4s fixo/suavizado da jornada própria. É observação localizada, não promessa de monotonicidade para qualquer trajetória ou desempenho prolongado.",
        "P358":"Cache com SHA integral/tamanho/mtime da fonte, ROI/intervalo/algoritmo/OpenCV e checksum; reutilização real e reconstrução de checksum/JSON quebrados. Mudança de mídia/revisão/trava/intervalo recusa aplicação ou render. UI lê metadados/amostra; hash integral nos workers, sem congelar arquivo externo/runtime do decoder.9focados/621fontes/pacote próprios."}
    for key in ("P240","P241","P242","P358"):
        RECONCILIACAO[key]=dict(estado="entregue" if key in motion["criteriaTechnicallyDelivered"] else "entregue parcial",
            evidencias=[MOTION,MOTION_RECEIPT],modulos=modules,testes=["tests/test_motion_analysis.py"],lacuna=descriptions[key])
    RECONCILIACAO["F06.05"]=dict(estado="entregue parcial",evidencias=[MOTION,MOTION_RECEIPT],modulos=modules,
        testes=["tests/test_motion_analysis.py","tests/test_auto_reframe.py"],
        lacuna="Tracking por similaridade/ROI, estabilização fixa/suave, crop/teto/cache/cancelamento/histórico e próprios prévia/export/EXE demonstrados; Auto Reframe conserva entrega anterior. Rolling shutter continua sem análise/correção própria. Não aprova malha, oclusão, corpus/câmera real,10min/4K/desempenho ou apresentação física; vídeo normalizado30fps e sampler8bits após cor.")

ROLLING = "docs/ENTREGA-ROLLING-SHUTTER-2026-11-01.md"
ROLLING_RECEIPT = "docs/reports/ENTREGA-ROLLING-SHUTTER-2026-11-01.json"
if (ROOT/ROLLING_RECEIPT).is_file():
    rolling=json.loads((ROOT/ROLLING_RECEIPT).read_bytes())
    if (rolling.get("status")!="delivered_and_installed" or rolling.get("focusPassedCases")!=7
            or rolling.get("sourceFiles")!=624 or rolling.get("arbitraryRapidWobbleOrOcclusionApproved") is not False
            or rolling.get("criteriaTechnicallyDelivered")!=["P233","P238"]
            or not all(rolling.get(key) for key in ("calibratedLinearScanlineCorrectionVerified","knownDistortionAndAdjustmentVerified",
                "rotationSamplerReferenceVerified","quadraticCropBoundFourDirectionsVerified","zeroReadoutAndDisabledLegacyVerified",
                "cameraPanPreserved","analysisProgressCacheCancelInvalidationVerified","ownExeRollingVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma correção linear do sensor e limites/pacote próprios.")
    modules=["backend/editor_core/rolling_shutter.py","backend/editor_core/motion_analysis.py",
             "desktop/controllers/motion_controller.py","desktop/qml/MotionPanel.qml","desktop/rolling_shutter_check.py"]
    RECONCILIACAO["P233"]=dict(estado="entregue",evidencias=[ROLLING,ROLLING_RECEIPT],modulos=modules,
        testes=["tests/test_rolling_shutter.py"],
        lacuna="Correção de imagem por leitura linear calibrada0–33,333ms/quatrodireções usando velocidade de poses reais. Padrão conhecido/leitura0-metade-completa corrige inclinação e conserva pan; mapa rotacional independente/envelope quadrático, próprio EXE/QML/4MP4s480p/histórico/reabertura.7focados/624fontes/pacote próprios. Aproximação de primeira ordem entre frames30fps; não estima readout ou movimento intraframe rápido, nem aprova wobble geral/oclusão/paralaxe/corpus/HDR-alpha amplo/física.")
    RECONCILIACAO["P238"]=dict(estado="entregue",evidencias=[ROLLING,ROLLING_RECEIPT,MOTION,MOTION_RECEIPT],modulos=modules,
        testes=["tests/test_motion_analysis.py","tests/test_rolling_shutter.py"],
        lacuna="Análise real LK/RANSAC com progresso, cancelamento cooperativo/processo próprio/prazo, cache de SHA da fonte/ROI/intervalo/versão/checksum, reconstrução e recusas de identidade/revisão/trava. CodeType dos três métodos de job e dependências do pai idênticos, mais cancelamento/mídia atuais e reutilização no próprio EXE. Leitura/direção ajustáveis reutilizam trajetória; igualdade do protocolo não transfere prova ao sampler novo. Limite600s/30fps/640px de análise, sem promessa de desempenho4K/10min/corpus ou congelamento de arquivo externo.")
    RECONCILIACAO["P239"]=dict(estado="entregue parcial",evidencias=[MOTION,MOTION_RECEIPT,ROLLING,ROLLING_RECEIPT],modulos=modules,
        testes=["tests/test_motion_analysis.py","tests/test_rolling_shutter.py"],
        lacuna="Suavização temporal implementada; amostra sintética da entrega de movimento mediu redução de jitter e diferença de recorte. Esta entrega preserva o fluxo e verifica regressão de mídia/retiming, sem corpus. O corpus exigido de câmeras/cenas reais e sua continuidade entre quadros não foi executado/aprovado; amostras curtas e igualdade de protocolo não substituem esse requisito.")
    RECONCILIACAO["F06.05"]=dict(estado="entregue parcial",evidencias=[MOTION,MOTION_RECEIPT,ROLLING,ROLLING_RECEIPT],modulos=modules,
        testes=["tests/test_motion_analysis.py","tests/test_rolling_shutter.py","tests/test_auto_reframe.py"],
        lacuna="Tracking/estabilização/cache/cancelamento/histórico e Auto Reframe existentes; leitura linear calibrada agora corrige padrão conhecido no próprio EXE e mantém pan, com ajustes e reabertura. Modelo por velocidade observada30fps e readout manual, não solução geral para wobble intraframe rápido/oclusão/paralaxe/3D. Corpus de câmeras reais, limites amplos/desempenho/HDR-alpha/10min/4K e apresentação física continuam sem aprovação. Não transferir aprovação da amostra linear ao fluxo amplo.")

MESH_WARP = "docs/ENTREGA-MALHA-WARP-2026-11-01.md"
MESH_WARP_RECEIPT = "docs/reports/ENTREGA-MALHA-WARP-2026-11-01.json"
if (ROOT/MESH_WARP_RECEIPT).is_file():
    mesh_warp=json.loads((ROOT/MESH_WARP_RECEIPT).read_bytes())
    if (mesh_warp.get("status")!="delivered_and_installed" or mesh_warp.get("focusPassedCases")!=9
            or mesh_warp.get("sourceFiles")!=629 or mesh_warp.get("criteriaTechnicallyDelivered")!=["P231"]
            or mesh_warp.get("physicalGestureApproved") is not False
            or not all(mesh_warp.get(key) for key in ("ninePointTriangularMeshVerified","inverseSamplerIndependentReferenceVerified",
                "alphaLowerLayerRevealVerified","identityDisabledAndFoldRefusalsVerified","historyAttributesCopyClearLockedTrackVerified",
                "metadataDraftAndTargetContextVerified","overlayStaticAndOpacityKeyframePathsVerified","ownExeMeshVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma malha Warp e pacote próprios.")
    RECONCILIACAO["P231"]=dict(estado="entregue",evidencias=[MESH_WARP,MESH_WARP_RECEIPT],
        modulos=["backend/editor_core/mesh_warp.py","backend/editor_core/timeline.py","backend/editor_core/render.py",
                 "backend/editor_core/render_graph.py","backend/editor_core/overlay_graph.py","desktop/controllers/warp_controller.py",
                 "desktop/qml/WarpPanel.qml","desktop/mesh_warp_check.py"],
        testes=["tests/test_mesh_warp.py","tests/test_attributes.py","tests/test_visual_composition_delivery.py"],
        lacuna="Malha estática3×3/oito triângulos, nove pontos X/Y, alfa revela faixa inferior e dobra/crossing recusam. Histórico/cópia/limpeza/trava/draft contextual; overlay estático e com keyframe de opacidade usa mesma fonte deformada.9focados/629fontes/pacote e próprio EXE/QML/5MP4s480p/60quadros/2s/660Hz/.25/decode/reabertura, referência OpenCV e preview/export comparados. Não aprova nós animados/spline/dobra3D, gesto físico/Windows/DPI, HDR-alpha-container amplo/corpus/desempenho; não transferir ao editor completo.")

TIMELINE_HAND = "docs/ENTREGA-MAO-TIMELINE-2026-11-01.md"
TIMELINE_HAND_RECEIPT = "docs/reports/ENTREGA-MAO-TIMELINE-2026-11-01.json"
if (ROOT/TIMELINE_HAND_RECEIPT).is_file():
    timeline_hand=json.loads((ROOT/TIMELINE_HAND_RECEIPT).read_bytes())
    if (timeline_hand.get("status")!="delivered_and_installed" or timeline_hand.get("focusPassedCases")!=7
            or timeline_hand.get("sourceFiles")!=631 or timeline_hand.get("criteriaTechnicallyDelivered")!=["P326"]
            or timeline_hand.get("physicalMouseApproved") is not False
            or not all(timeline_hand.get(key) for key in ("middleAndHandViewportPanVerified","rulerAndBoundsVerified",
                "projectSelectionHistoryPlayheadIntegrityVerified","escapeDuringGrabAndProjectResetVerified",
                "toolbarMenuPaletteKeyboardAndTextFocusVerified","shortcutRemapAndConflictVerified","legacyLeftClipDragVerified",
                "ownExeHandVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma navegação Mão e pacote próprios.")
    RECONCILIACAO["P326"]=dict(estado="entregue",evidencias=[TIMELINE_HAND,TIMELINE_HAND_RECEIPT],
        modulos=["desktop/qml/Timeline.qml","desktop/qml/Main.qml","desktop/controllers/timeline_controller.py",
                 "backend/editor_core/shortcuts_store.py","desktop/timeline_hand_check.py"],
        testes=["tests/test_timeline_hand.py","tests/test_commands_desktop.py"],
        lacuna="Pan temporário central/modo Mão-H no corpo/régua com limitesXY; Escape durante grab/sair do modo preserva seleção e trocar projeto reseta. Nenhuma mudança em SHA do projeto/histórico/seleção/primário/playhead; drag normal de clipe preservado. Toolbar/menu/paleta/H/remapeamento/conflito/foco textual usam mesma ação, sem aprovar todoF14.7focados/631fontes/pacote e própria janela EXE com inputQt offscreen, checkpoint480p/decode. Não mouse físico/Windows/DPI/touch/trackpad ou editor completo aprovados.")

PIXEL_VIEWPORT = "docs/ENTREGA-PIXELS-MONITOR-2026-11-01.md"
PIXEL_VIEWPORT_RECEIPT = "docs/reports/ENTREGA-PIXELS-MONITOR-2026-11-01.json"
if (ROOT/PIXEL_VIEWPORT_RECEIPT).is_file():
    pixels=json.loads((ROOT/PIXEL_VIEWPORT_RECEIPT).read_bytes())
    if (pixels.get("status")!="delivered_and_installed" or pixels.get("focusPassedCases")!=8
            or pixels.get("sourceFiles")!=634 or pixels.get("criteriaTechnicallyDelivered")!=["P237"]
            or pixels.get("qtScales")!=[1,1.5,2] or pixels.get("physicalDpiApproved") is not False
            or not all(pixels.get(key) for key in ("nativePixelScaleVerified","panCenterBoundsVerified","rotationSarVerified",
                "viewCoordinatesVerified","keyboardToolbarRevealVerified","projectFrameAndDecoderUnchanged",
                "ownExePixelsVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma pixels/DPR e pacote próprios.")
    RECONCILIACAO["P237"]=dict(estado="entregue",evidencias=[PIXEL_VIEWPORT,PIXEL_VIEWPORT_RECEIPT],
        modulos=["desktop/qml/PixelViewport.qml","desktop/qml/Player.qml","desktop/pixel_viewport_check.py"],
        testes=["tests/test_pixel_viewport.py","tests/test_commands_desktop.py","tests/test_program_output.py"],
        lacuna="Zoom100/200 usa pixels apresentados/DPR, não tamanho do painel; Ajustar/pan/centro/limites/resize/barras e coordenadas. SAR/rotação, toolbar rolável/foco, mesmo sink/decoder/áudio e projeto/quadro intactos.8focados/634fontes/pacote e próprio EXE em escalasQt1/1.5/2 com9casos de mídia, checkpoint480p/decode. Técnico entregue; não DPI/Windows/gesto/cor físicos nem precisão RGB, original atrás de proxy/prévia reduzida, QtCPU BT601/BT709 histórico, todoF14, voz/editor completo aprovados.")

MASK_TRACKING = "docs/ENTREGA-MASCARA-RASTREADA-2026-11-01.md"
MASK_TRACKING_RECEIPT = "docs/reports/ENTREGA-MASCARA-RASTREADA-2026-11-01.json"
if (ROOT/MASK_TRACKING_RECEIPT).is_file():
    tracked_mask=json.loads((ROOT/MASK_TRACKING_RECEIPT).read_bytes())
    if (tracked_mask.get("status")!="delivered_and_installed" or tracked_mask.get("focusPassedCases")!=10
            or tracked_mask.get("sourceFiles")!=639 or tracked_mask.get("criteriaPartiallyDelivered")!=["P69"]
            or tracked_mask.get("analysisDecodeClock")!="trim-reset-v2"
            or tracked_mask.get("physicalGestureApproved") is not False
            or not all(tracked_mask.get(key) for key in ("measuredTargetMaskVerified","manualSourceCorrectionsVerified",
                "sourceClockPreviewExportVerified","oneCommitUndoRedoReopenVerified","legacyTrimClockRepaired",
                "oldTrimmedAnalysisRetainedNeedsReanalysis","oldCacheFilesRetained","ownExeTrackingVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma alvo real/correções/relógio/pacote da máscara.")
    RECONCILIACAO["P69"]=dict(estado="entregue parcial",evidencias=[MASK_TRACKING,MASK_TRACKING_RECEIPT],
        modulos=["backend/editor_core/mask_tracking.py","backend/editor_core/motion_analysis.py","backend/editor_core/render_graph.py",
            "desktop/controllers/mask_tracking_controller.py","desktop/qml/MaskTrackingPanel.qml","desktop/mask_tracking_check.py"],
        testes=["tests/test_mask_tracking_delivery.py","tests/test_motion_analysis.py","tests/test_visual_composition_delivery.py"],
        lacuna="Alvo real medido LK/RANSAC, forma/correções no tempo da fonte, preview/export/histórico/recusas/reabertura demonstrados;10focados/639fontes e próprio EXE com7MP4/42quadros/1,4s/FFT/ganho/decode/referência independente. Corrigido rawdecode com começo>0(setpts/clock na chave), legado recortado mantido mas exige reanálise; cache23/30. P69 continua parcial: backward ancorado no playhead e mattes intermediários optical flow/combinações amplas abertos, matte usa sampling. Reverse de reprodução não é tracking backward; item38 histórico/helper não é prova de análise real. Referência exclui3pixels do padding inferior comum, não o contorno. Não corpus/HDR/4K/10min/perf/gesto/cor físicos, voz/editor completo aprovados.")

MASK_ANCHOR = "docs/ENTREGA-MASCARA-ANCORADA-2026-11-01.md"
MASK_ANCHOR_RECEIPT = "docs/reports/ENTREGA-MASCARA-ANCORADA-2026-11-01.json"
if (ROOT/MASK_ANCHOR_RECEIPT).is_file():
    anchored_mask=json.loads((ROOT/MASK_ANCHOR_RECEIPT).read_bytes())
    if (anchored_mask.get("status")!="delivered_and_installed" or anchored_mask.get("focusPassedCases")!=8
            or anchored_mask.get("sourceFiles")!=641 or anchored_mask.get("criteriaTechnicallyDelivered")!=["P69"]
            or anchored_mask.get("cacheIdentityVersion")!=24 or anchored_mask.get("segmentCacheVersion")!=31
            or anchored_mask.get("physicalGestureApproved") is not False
            or not all(anchored_mask.get(key) for key in ("bidirectionalImagePairsVerified","playheadAnchorSourceMapVerified",
                "anchorCacheSeparationVerified","retryAnchorRoutingUnitVerified","interpolatedTextureAlphaVerified",
                "authoredAlphaPixelReferenceVerified","oneCommitUndoRedoReopenVerified","ownExeAnchorVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma referência real/backward/alfa interpolado e pacote próprios.")
    RECONCILIACAO["P69"]=dict(estado="entregue",evidencias=[MASK_TRACKING,MASK_TRACKING_RECEIPT,MASK_ANCHOR,MASK_ANCHOR_RECEIPT],
        modulos=["backend/editor_core/motion_analysis.py","backend/editor_core/mask_tracking.py","backend/editor_core/render_graph.py",
            "backend/editor_core/job_replay.py","desktop/controllers/mask_tracking_controller.py","desktop/qml/MaskTrackingPanel.qml","desktop/mask_anchor_check.py"],
        testes=["tests/test_mask_anchor.py","tests/test_mask_tracking_delivery.py"],
        lacuna="Contrato técnico de P69/item38: alvo real/forma/correções/source-clock/histórico e agora referência no playhead com pares de imagem forward/backward, cache/retry com referência e alfa intermediário mantendo textura RGB/formato comum no interpolador.8focados/641fontes/próprio EXE QML10MP4+2FFV1 autorados, preview/export/FFT/decode/reabertura; referencia por pixel de alfa sem poses do produto. R2/R3 optical MP4 mesmo SHA: antigo oráculo rígido de centro substituído por referência correta de compensação local, limiares mantidos/negativos preservados. Análise30Hz, sem identidade ordinalVFR/segmentação neural/corpus/câmeras/4K/HDR/10min/perf/gesto/cor físicos. Rampas variáveis/matriz temporal ampla seguem F04.06/F06.05, não aprovados por inferência; voz/editor completo abertos.")

REGIONAL_PREVIEW = "docs/ENTREGA-PREVIA-REGIAO-2026-11-01.md"
REGIONAL_PREVIEW_RECEIPT = "docs/reports/ENTREGA-PREVIA-REGIAO-2026-11-01.json"
if (ROOT/REGIONAL_PREVIEW_RECEIPT).is_file():
    regional_preview=json.loads((ROOT/REGIONAL_PREVIEW_RECEIPT).read_bytes())
    if (regional_preview.get("status")!="delivered_and_installed" or regional_preview.get("focusPassedCases")!=6
            or regional_preview.get("sourceFiles")!=643 or regional_preview.get("criteriaTechnicallyDelivered")!=["P365"]
            or regional_preview.get("cacheIdentityVersion")!=25 or regional_preview.get("segmentCacheVersion")!=31
            or regional_preview.get("regionIntermediateSegmentReuse") is not False
            or regional_preview.get("prefixDecodeAvoidanceClaimed") is not False
            or regional_preview.get("physicalUiApproved") is not False
            or not all(regional_preview.get(key) for key in ("regionOnlyFileCacheVerified","regionClockAndTransportVerified",
                "wholeFileReuseVerified","changedMarksVerified","realCrossfadeRegionVerified","ordinaryExportUnaffected",
                "ownExeRegionVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma região/relógio/cache/xfade/export/pacote próprios.")
    RECONCILIACAO["P365"]=dict(estado="entregue",evidencias=[REGIONAL_PREVIEW,REGIONAL_PREVIEW_RECEIPT],
        modulos=["backend/editor_core/common.py","backend/editor_core/render.py","backend/editor_core/preview_cache.py",
            "desktop/controllers/preview_controller.py","desktop/controllers/player_controller.py","desktop/qml/Player.qml","desktop/region_preview_check.py"],
        testes=["tests/test_region_preview.py","tests/test_preview_quality.py"],
        lacuna="Contrato técnico de P365: arquivo de prévia guarda somente janela In/Out CFR, origem global/clock local, busca e play/reverso limitados, fora limpa imagem/áudio, identidade por marcas/opções, reuso do arquivo pronto e export comum íntegro.6focados/643fontes/próprio EXE QML/6MP4/xfade/FFT/decode/checkpoint. Segmentos intermediários desabilitados nesse modo; grafo pode processar prefixo por estado temporal, sem promessa de desempenho. Bordas arredondam para próximo quadro; inversa de crossfade existente escolhe membro posterior. Referência de pixels é fatia do mesmo grafo inteiro, não oráculo independente de efeitos/HDR. Sem físico/corpus/voz/editor completo aprovados; P357/P366 permanecem abertos.")

INTERPOLATION_CACHE = "docs/ENTREGA-CACHE-INTERPOLACAO-2026-11-01.md"
INTERPOLATION_CACHE_RECEIPT = "docs/reports/ENTREGA-CACHE-INTERPOLACAO-2026-11-01.json"
if (ROOT/INTERPOLATION_CACHE_RECEIPT).is_file():
    cache_delivery=json.loads((ROOT/INTERPOLATION_CACHE_RECEIPT).read_bytes())
    if (cache_delivery.get("status")!="delivered_and_installed" or cache_delivery.get("focusPassedCases")!=8
            or cache_delivery.get("sourceFiles")!=646 or cache_delivery.get("criteriaTechnicallyDelivered")!=["P357","P366"]
            or cache_delivery.get("cacheIdentityVersion")!=26 or cache_delivery.get("segmentCacheVersion")!=32
            or cache_delivery.get("sourceVectorsCachedIndependently") is not False or cache_delivery.get("sourceMonitoringContinuous") is not False
            or cache_delivery.get("physicalUiApproved") is not False
            or not all(cache_delivery.get(key) for key in ("interpolationResourceHashesVerified","interpolationTransactionalPublicationFocused",
                "interpolationCancelFocused","interpolatedRegionFocused","wholeInterpolationReuseVerified","interpolatedBaseReusedForLocalText",
                "rateAndMethodInvalidationVerified","sameSizeMtimeSourceInvalidationVerified","sourceMirrorReferenceVerified",
                "qmlSmartExportVerified","smartColdWarmLocalVerified","smartFullMediaCompatibilityVerified","ownExeCacheVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma cache/interpolação/recursos/trechos/exportação/pacote próprios.")
    RECONCILIACAO["P357"]=dict(estado="entregue",evidencias=[INTERPOLATION_CACHE,INTERPOLATION_CACHE_RECEIPT],
        modulos=["backend/editor_core/interpolation_cache.py","backend/editor_core/preview_cache.py","backend/editor_core/render.py",
            "desktop/controllers/preview_controller.py","desktop/cache_delivery_check.py"],
        testes=["tests/test_interpolation_cache.py","tests/test_smart_export.py"],
        lacuna="P357 técnico: reuso de pixels interpolados/MP4 íntegro/bases limpas, inclusive edição local de legenda; hash integral dos recursos no worker, fonte com imagem diferente/mesmo tamanho+mtime e velocidade/método invalidam. Publicação transacional só após revalidar, mudança real pós-render e cancelamento recusam sem publicar.8focados/646fontes/próprio EXE13MP4/referência espelhada/FFT/decode. Não é cache independente de vetores de movimento nem monitoramento contínuo contra mudanças externas ocultas. Hash por solicitação pode custar I/O; efeitos não auditados invalidam conservadoramente. Sem corpus/4K/HDR/performance/kill forçado/escuta/físico/voz/editor completo aprovados.")
    RECONCILIACAO["P366"]=dict(estado="entregue",evidencias=[INTERPOLATION_CACHE,INTERPOLATION_CACHE_RECEIPT],
        modulos=["backend/editor_core/smart_export.py","backend/editor_core/preview_cache.py","backend/editor_core/cache_policy.py",
            "backend/editor_core/render.py","desktop/controllers/export_controller.py","desktop/qml/ExportDialog.qml","desktop/cache_delivery_check.py"],
        testes=["tests/test_smart_export.py","tests/test_interpolation_cache.py"],
        lacuna="P366 técnico: Smart FFV1/yuv420p/Matroska e PCM contínuo separados da prévia com perdas; hashes de recursos, cache frio/quente/legenda local, corrupção e fonte mesmo tamanho/data conferidos. Próprio diálogo QML/EXE:2trechos frios,2reusados quentes,1reusado/1render local/áudio reusado;5exports854x480/240quadros8s30fpsH264/AAC comparados em todos os pixels/PCM/durações/tags com render integral, decode limpo. Elegibilidade conservadora/fallback existentes preservados; prova CPU30fps480pMP4, sem todos os perfis/containers/clocks/corpus/escuta/físico/voz/editor completo aprovados.")
    if "P365" in RECONCILIACAO:
        RECONCILIACAO["P365"]["lacuna"]=RECONCILIACAO["P365"]["lacuna"].replace("P357/P366 permanecem abertos.",
            "P357/P366 reconciliados na entrega de cache de01/11; regressão focal de região interpolada59quadros/origem61/30/cache verificado incluída, sem transferir aprovação física.")
        RECONCILIACAO["P365"]["evidencias"] += [INTERPOLATION_CACHE,INTERPOLATION_CACHE_RECEIPT]

SEQUENCE_COPY = "docs/ENTREGA-SEQUENCIAS-2026-11-01.md"
SEQUENCE_COPY_RECEIPT = "docs/reports/ENTREGA-SEQUENCIAS-2026-11-01.json"
if (ROOT/SEQUENCE_COPY_RECEIPT).is_file():
    sequence_copy=json.loads((ROOT/SEQUENCE_COPY_RECEIPT).read_bytes())
    if (sequence_copy.get("status")!="delivered_and_installed" or sequence_copy.get("focusPassedCases")!=9
            or sequence_copy.get("sourceFiles")!=648 or sequence_copy.get("criteriaTechnicallyDelivered")!=["F10.01"]
            or sequence_copy.get("criteriaPartiallyDelivered")!=["F04.06"] or sequence_copy.get("physicalUiApproved") is not False
            or not all(sequence_copy.get(key) for key in ("completeLocalStateVerified","ownedClipIdsRenewed","sharedNestedReferencesPreserved",
                "sourceAndLeafUnchanged","independentDuplicateEditVerified","persistedDescriptorVerified","createNestSwitchOpenCoreVerified",
                "childPublicEditPropagatesVerified","programLatestSourceAndPtsVerified","pendingSequenceEditsCommitFocused",
                "pendingCommitFailurePreservesDraftFocused","clipboardSurvivesSequenceSwitchFocused","sameProjectSequenceRefreshVerified",
                "qmlOneArgumentOverloadVerified","qmlDuplicateVerified","ownExeSequenceVerified","ownExeCheckpointVerified"))):
        raise ValueError("Recibo não confirma duplicação/contexto/propagação/estado local/pacote próprios.")
    old_sequence_evidence=RECONCILIACAO.get("F10.01",{}).get("evidencias",[])
    RECONCILIACAO["F10.01"]=dict(estado="entregue",evidencias=[*old_sequence_evidence,SEQUENCE_COPY,SEQUENCE_COPY_RECEIPT],
        modulos=["backend/editor_core/sequences.py","desktop/controllers/project_controller.py","desktop/controllers/timeline_controller.py",
            "desktop/window.py","desktop/qml/SequencesPanel.qml","desktop/sequence_duplicate_check.py"],
        testes=["tests/test_sequence_duplicate_state.py","tests/test_sequences.py","tests/test_composition_copy.py"],
        lacuna="F10.01 técnico: criar/aninhar/abrir/alternar sequências, duplicação QML funcional com assinatura1/2args e descritor local completo; IDs próprios novos, referências filhas compartilhadas. Troca no mesmo projeto atualiza vista/pausa/cursor0/seleção/gestos, clipboard preservado; ajustes antigos gravados no dono antes da troca e falha conserva draft/recusa troca.9focados/648fontes/próprio EXE2níveis/7MP4/RGB/PCM/FFT/decode/arquivo e PTS do Programa. Edição pública da filha alterou prévia/export da raiz, cópia antes da edição teve pixels/PCM equivalentes e original/folha intactos. Grade UI comum global; atributos locais explícitos/importados preservados. Não é cópia recursiva independente de todas as filhas, restauração de metadados perdidos em cópias antigas, estado UI persistido por sequência ou toda matriz F04.06/mapped cruzando zero/físico/voz/editor completo aprovados.")
    old_nested=RECONCILIACAO.get("F04.06",{})
    RECONCILIACAO["F04.06"]=dict(estado="entregue parcial",
        evidencias=[*old_nested.get("evidencias",[]),SEQUENCE_COPY,SEQUENCE_COPY_RECEIPT],
        modulos=["backend/editor_core/sequences.py","backend/editor_core/group_composition.py","backend/editor_core/composition_views.py",
            "desktop/controllers/timeline_controller.py","desktop/sequence_duplicate_check.py"],
        testes=["tests/test_sequence_duplicate_state.py","tests/test_sequences.py","tests/test_nested_render.py","tests/test_composition_views.py"],
        lacuna="Duplicação/estado local/alternância e edição pública de filha em2níveis propagada a prévia/export/Programa conferidas na entrega de sequências. Restante da matriz de ações aninhadas/keyframes/transições/áudio automatizado, múltiplos níveis amplos e transformação mapped ao cruzar zero não comprovados; sem aceite físico/auditivo nem editor completo.")

SAFE_FLATTEN = "docs/ENTREGA-ACHATAMENTO-SEGURO-2026-11-01.md"
SAFE_FLATTEN_RECEIPT = "docs/reports/ENTREGA-ACHATAMENTO-SEGURO-2026-11-01.json"
if (ROOT/SAFE_FLATTEN_RECEIPT).is_file():
    safe_flatten=json.loads((ROOT/SAFE_FLATTEN_RECEIPT).read_bytes())
    if (safe_flatten.get("status")!="delivered_and_installed" or safe_flatten.get("focusPassedCases")!=6
            or safe_flatten.get("sourceFiles")!=649 or safe_flatten.get("criteriaTechnicallyDelivered")!=[]
            or safe_flatten.get("criteriaPartiallyDelivered")!=["F04.06"]
            or safe_flatten.get("publicMappedFlattenEnabled") is not False
            or safe_flatten.get("unsafePublicFlattenRefusedWithoutWrites") is not True
            or safe_flatten.get("editorComplete") is not False
            or safe_flatten.get("internalMappedRendererExactCases")!=["freeze","reverse-fast","ramp"]):
        raise ValueError("Recibo nao confirma achatamento seguro e limites do mapa interno.")
    old_nested=RECONCILIACAO["F04.06"]
    RECONCILIACAO["F04.06"]={**old_nested,"estado":"entregue parcial",
        "evidencias":[*old_nested.get("evidencias",[]),SAFE_FLATTEN,SAFE_FLATTEN_RECEIPT],
        "testes":[*old_nested.get("testes",[]),"tests/test_flatten_temporal_preservation.py"],
        "lacuna":old_nested.get("lacuna","")+" Em01/11, perda real ao achatar janela freeze/efeitos/automacao foi reproduzida e a rota destrutiva passou a recusar sem alterar projeto/historico, inclusive QML no proprio EXE. Helper mapped interno preservou RGB/PCM em3casos,6MP4,6focados649fontes. Nao habilitado publicamente: faltam vistas/gestos/acoes na timeline contra relogio mapped; nao equivale a F04.06 completo."}

# Reconciliation checkpoint: preserve the authoritative November state before
# applying this receipt. Older per-feature tables remain historical inputs.
OPERATIONAL_RELEASE = None
LATEST_SPLICE_RECEIPT = "docs/reports/ENTREGA-CORTES-SOBREPOSICOES-2026-11-02.json"
if (ROOT / LATEST_SPLICE_RECEIPT).is_file():
    latest = json.loads((ROOT / LATEST_SPLICE_RECEIPT).read_bytes())
    if (latest.get("status") != "delivered_and_installed" or latest.get("editorComplete") is not False
            or latest.get("uniquePassedCases") != 64 or not latest.get("ownExeQmlJourney")
            or not latest.get("installedSmoke") or latest.get("criterionF0406") != "entregue parcial"):
        raise ValueError("O recibo de cortes não comprova a entrega parcial instalada.")
    parent_info = latest["contractParent"]
    parent_path = Path(parent_info["path"]).resolve()
    if not parent_path.is_relative_to(ROOT.resolve()):
        raise ValueError("Checkpoint de contrato fora do projeto.")
    parent_bytes = parent_path.read_bytes()
    if hashlib.sha256(parent_bytes).hexdigest() != parent_info["sha256"]:
        raise ValueError("Checkpoint anterior do contrato alterado.")
    parent_rows = json.loads(parent_bytes)["rows"]
    if len(parent_rows) != 166 or len({row["id"] for row in parent_rows}) != 166:
        raise ValueError("Checkpoint anterior precisa conter os166 critérios únicos.")
    for row in parent_rows:
        if row["estado"] not in ESTADOS:
            raise ValueError("Estado desconhecido no checkpoint do contrato.")
        RECONCILIACAO[row["id"]] = dict(estado=row["estado"], evidencias=list(row["evidencias"]),
            lacuna=row["lacuna"], modulos=[v.strip() for v in row["modulos_para_conferir"].split(";") if v.strip()],
            testes=[v.strip() for v in row["testes_para_conferir"].split(";") if v.strip()])
    row = RECONCILIACAO["F04.06"]
    row["evidencias"] += ["docs/ENTREGA-CORTES-SOBREPOSICOES-2026-11-02.md", LATEST_SPLICE_RECEIPT]
    row["modulos"] += ["backend/editor_core/program_splice.py", "backend/editor_core/overlay_window.py", "backend/editor_core/edit_publication.py"]
    row["testes"] += ["tests/test_program_splice.py", "desktop/program_splice_check.py"]
    row["lacuna"] = ("Corte de Programa em dissolve/sobreposição livre, duas faixas, duas sequências aninhadas, dono achatado, A/V separado, "
        "overlays/keyframes, faders, efeitos locais, um quadro e publicação/undo/redo/reabertura comprovados na entrega de02/11; "
        "24cenários novos+37regressões e jornada QML/FFV1/PCM/H264/AAC no próprio EXE, RGB0 e PCM RMS1.51e-10. "
        "Extração geral ROOT projeta segmentos da régua e une aliases; seleção explícita por faixas/compositionPath conserva o escopo anterior. "
        "Restante da matriz de relógios/FPS/VFR/rampas/efeitos temporais, contextos e desempenho longo não certificado. "
        "Achatar mapped público bloqueado; sem aceite físico/auditivo ou editor completo.")
    OPERATIONAL_RELEASE = dict(receipt=str(ROOT / LATEST_SPLICE_RECEIPT),
        receiptSha256=hashlib.sha256((ROOT / LATEST_SPLICE_RECEIPT).read_bytes()).hexdigest(),
        exeSha256=latest["exeSha256"], editorComplete=False, publicMappedFlattenEnabled=False,
        criteriaStatesChanged=[], contractParent=parent_info)
    REVISAO = "2026-11-02"


# F14.05 entra DEPOIS do checkpoint de contrato: as linhas congeladas da
# entrega 02/11 sobrescrevem RECONCILIACAO e, sem este bloco, o criterio
# continuaria "pendente" mesmo com a matriz QML e o EXE instalados.
F1405_DOC = "docs/ENTREGA-F14-05-DPI-2026-11-23.md"
F1405_RECEIPT = "docs/reports/ENTREGA-F14-05-DPI-2026-11-23.json"
if (ROOT / F1405_RECEIPT).is_file() and (ROOT / F1405_DOC).is_file():
    f1405 = json.loads((ROOT / F1405_RECEIPT).read_bytes())
    installed_exe = ROOT / "PemaraVideoStudio.exe"
    installed_hash = (hashlib.sha256(installed_exe.read_bytes()).hexdigest()
                      if installed_exe.is_file() else "")
    delivery_exe = ROOT / "entrega/PemaraVideoStudio-2026-11-23-F14-05/PemaraVideoStudio.exe"
    delivery_hash = (hashlib.sha256(delivery_exe.read_bytes()).hexdigest()
                     if delivery_exe.is_file() else "")
    reconciles = f1405.get("contractReconciliation") or {}
    matrix = f1405.get("qmlValidation") or {}
    hashes_exe = {
        f1405.get("exe", {}).get("installed", {}).get("sha256"),
        f1405.get("exe", {}).get("candidate", {}).get("sha256"),
    }
    # O EXE da raiz pode ter sido substituido por builds posteriores; o recibo
    # F14.05 atesta a matriz no EXE antigo e a cadeia seguinte atesta cada troca.
    for build_posterior, esperado_anterior in (
        ("docs/reports/ENTREGA-BUILD-FIXDPI-CHECKPOINT-2026-11-23.json", F1405_RECEIPT),
        ("docs/reports/ENTREGA-BUILD-FASE4-2026-11-24.json",
         "docs/reports/ENTREGA-BUILD-FIXDPI-CHECKPOINT-2026-11-23.json"),
        ("docs/reports/ENTREGA-BUILD-FASE5-2026-11-24.json",
         "docs/reports/ENTREGA-BUILD-FASE4-2026-11-24.json"),
        ("docs/reports/ENTREGA-BUILD-FASE6-2026-12-02.json",
         "docs/reports/ENTREGA-BUILD-FASE5-2026-11-24.json"),
    ):
        if not (ROOT / build_posterior).is_file():
            continue
        posterior = json.loads((ROOT / build_posterior).read_bytes())
        exe_posterior = posterior.get("exe", {})
        valida_posterior = posterior.get("validation", {})
        logs_posterior = [
            exe_posterior.get("candidate", {}).get("buildLog", ""),
            valida_posterior.get("smoke", {}).get("log", ""),
            valida_posterior.get("check", {}).get("log", ""),
            valida_posterior.get("checkpoint", {}).get("log", ""),
            valida_posterior.get("bundle", {}).get("log", ""),
        ]
        entrega_posterior = exe_posterior.get("deliveryCopy")
        if isinstance(entrega_posterior, dict):
            logs_posterior.append(entrega_posterior.get("smokeLog", ""))
            entrega_arq = ROOT / str(entrega_posterior.get("path", ""))
            if (not entrega_arq.is_file()
                    or hashlib.sha256(entrega_arq.read_bytes()).hexdigest()
                    != entrega_posterior.get("sha256")):
                raise ValueError("A copia de entrega do build posterior divergiu.")
        if (posterior.get("status") != "installed_and_validated_after_f1405"
                or posterior.get("previousReceipt") != esperado_anterior
                or exe_posterior.get("backup", {}).get("sha256") not in hashes_exe
                or (exe_posterior.get("candidate", {}).get("sha256")
                    != exe_posterior.get("installed", {}).get("sha256"))
                or any(not caminho or not (ROOT / caminho).is_file() for caminho in logs_posterior)
                or not valida_posterior.get("smoke", {}).get("ok")
                or not valida_posterior.get("checkpoint", {}).get("ok")
                or not valida_posterior.get("bundle", {}).get("passou")):
            raise ValueError("O recibo do build posterior nao confirma a substituicao do EXE.")
        hashes_exe.add(exe_posterior["installed"]["sha256"])
    if (f1405.get("status") != "installed_with_physical_windows_approval_pending"
            or reconciles.get("criterion") != "F14.05"
            or reconciles.get("previousState") != "pendente"
            or reconciles.get("newState") != "homologação humana pendente"
            or matrix.get("cells") != 12 or matrix.get("passed") != 12
            or matrix.get("failed") != 0
            or f1405.get("exe", {}).get("deliveryCopy", {}).get("sha256") != delivery_hash
            or installed_hash not in hashes_exe):
        raise ValueError("O recibo F14.05 nao confirma a matriz e o EXE instalado.")
    RECONCILIACAO["F14.05"] = dict(
        estado="homologação humana pendente",
        evidencias=[F1405_DOC, F1405_RECEIPT, "artifacts/f14_05/validacao.json"],
        lacuna="Matriz técnica fechada em QML offscreen: 1366×768, 1920×1080 e 2560×1440 × 100/125/150/200%, sem painel abaixo dos mínimos lógicos, sem sobreposição e com timeline/monitores operáveis e dentro da janela; timeline deixou de ser empurrada para fora em 1366×768. Escala Windows emulada por QT_SCALE_FACTOR, não hardware real: falta aceite físico em Windows com DPI verdadeiro.",
        modulos=["desktop/qml/Main.qml", "desktop/controllers/workspace_controller.py", "tools/f14_05_probe.py"],
        testes=["tests/test_f14_05_resolution_dpi_qml.py", "tests/test_p405_p407_workspace_dpi.py"])


# Fase 2 (23/11/2026): os quatro criterios de voz/instalador estavam
# "entregue parcial" apenas por falta de falha induzida. entra depois do
# checkpoint de contrato para nao ser sobrescrito pelas linhas de 02/11.
F2_DOC = "docs/ENTREGA-FASE2-ROBUSTEZ-VOZ-INSTALADOR-2026-11-23.md"
F2_RECEIPT = "docs/reports/ENTREGA-FASE2-ROBUSTEZ-VOZ-INSTALADOR-2026-11-23.json"
if (ROOT / F2_DOC).is_file() and (ROOT / F2_RECEIPT).is_file():
    import xml.etree.ElementTree as ET

    fase2 = json.loads((ROOT / F2_RECEIPT).read_bytes())
    linhas_f2 = fase2.get("contractReconciliation") or []
    validacao_f2 = fase2.get("validation") or {}
    if (fase2.get("status") != "induced_failure_gaps_closed"
            or [row.get("criterion") for row in linhas_f2]
               != ["V02.04", "V04.05", "V04.06", "V07.01"]
            or any(row.get("previousState") != "entregue parcial"
                   or row.get("newState") != "entregue" for row in linhas_f2)
            or sum(row.get("cases", 0) for row in linhas_f2) != 11
            or validacao_f2.get("focusedTests") != 11
            or any(validacao_f2.get(chave) != 0 for chave in ("failures", "errors", "skipped"))):
        raise ValueError("O recibo da Fase 2 nao confirma os quatro criterios.")
    for row in linhas_f2:
        caminho_teste = ROOT / row["testFile"]
        caminho_junit = ROOT / row["junit"]
        if (not caminho_teste.is_file() or not caminho_junit.is_file()
                or hashlib.sha256(caminho_teste.read_bytes()).hexdigest() != row["testFileSha256"]):
            raise ValueError(f"Evidencia da Fase 2 divergente: {row['criterion']}")
        raiz_xml = ET.parse(caminho_junit).getroot()
        pacote = raiz_xml if raiz_xml.tag == "testsuite" else raiz_xml.find("testsuite")
        if (pacote is None or int(pacote.attrib.get("tests", 0)) != row["cases"]
                or any(int(pacote.attrib.get(chave, 0)) for chave in ("failures", "errors", "skipped"))):
            raise ValueError(f"JUnit da Fase 2 divergente: {row['criterion']}")
    limites_f2 = {
        "V02.04": ("OOM e timeout induzidos em subprocesso/guard reais, sem CUDA: filho morto, slot liberado e "
                   "diretorio de trabalho limpo. OOM fisico de VRAM segue fora."),
        "V04.05": ("ENOSPC na escrita do WAV com arquivo parcial removido e conflito real de sequencia/revisao "
                   "com VOICE_PUBLICATION_STALE; projeto e troca do usuario preservados."),
        "V04.06": ("Falha no meio da jornada offline (normalizacao e motor de conversao) com retry tipado, "
                   "projeto intacto e exportacao WAV real. Sintese PCM privado nao aprova qualidade/audicao."),
        "V07.01": ("Espaco insuficiente no pre-check, no staging (.part retomado) e na ativacao (.pvs-new) do "
                   "instalador, com rollback e reinstalacao. Nao inclui instalacao fisica em outro computador."),
    }
    modulos_f2 = {
        "V02.04": ["backend/editor_core/voice_conversion.py", "backend/editor_core/voice_cpu.py",
                   "backend/editor_core/owned_process.py"],
        "V04.05": ["backend/editor_core/voice_output.py", "backend/editor_core/voice.py"],
        "V04.06": ["backend/editor_core/voice.py", "backend/editor_core/job_replay.py",
                   "desktop/controllers/voice_controller.py"],
        "V07.01": ["app/release_manager.py", "packaging/INSTALAR-RUNTIMES.ps1"],
    }
    for row in linhas_f2:
        ident = row["criterion"]
        anterior = RECONCILIACAO.get(ident, {})
        RECONCILIACAO[ident] = dict(
            estado="entregue",
            evidencias=list(dict.fromkeys([*anterior.get("evidencias", []), F2_DOC, F2_RECEIPT])),
            lacuna=limites_f2[ident],
            modulos=list(dict.fromkeys([*anterior.get("modulos", []), *modulos_f2[ident]])),
            testes=list(dict.fromkeys([*anterior.get("testes", []), row["testFile"]])))


# Fase 3 (23/11/2026): F04.06 continua parcial, mas o oraculo RGB e a matriz
# de relogios/FPS/rampas/efeitos em aninhados passam a ter prova propria.
F3_DOC = "docs/ENTREGA-FASE3-F0406-ANINHADOS-2026-11-23.md"
F3_RECEIPT = "docs/reports/ENTREGA-FASE3-F0406-ANINHADOS-2026-11-23.json"
if (ROOT / F3_DOC).is_file() and (ROOT / F3_RECEIPT).is_file():
    import xml.etree.ElementTree as ET

    fase3 = json.loads((ROOT / F3_RECEIPT).read_bytes())
    if (fase3.get("status") != "f0406_advanced_oracle_reconciled_and_matrix_covered"
            or fase3.get("criterion") != "F04.06"
            or fase3.get("coverage", {}).get("tests") != 67
            or fase3.get("oracleEvidence", {}).get("tests") != 1):
        raise ValueError("O recibo da Fase 3 nao confirma F04.06.")
    for chave in ("oracleEvidence", "coverage"):
        bloco = fase3[chave]
        arquivo_teste = ROOT / bloco["testFile"]
        arquivo_junit = ROOT / bloco["junit"]
        if (not arquivo_teste.is_file() or not arquivo_junit.is_file()
                or hashlib.sha256(arquivo_teste.read_bytes()).hexdigest() != bloco["testFileSha256"]):
            raise ValueError(f"Evidencia da Fase 3 divergente: {chave}")
        raiz_xml = ET.parse(arquivo_junit).getroot()
        pacote = raiz_xml if raiz_xml.tag == "testsuite" else raiz_xml.find("testsuite")
        if (pacote is None or int(pacote.attrib.get("tests", 0)) != bloco["tests"]
                or any(int(pacote.attrib.get(campo, 0))
                       for campo in ("failures", "errors", "skipped"))):
            raise ValueError(f"JUnit da Fase 3 divergente: {chave}")
    linha_f3 = RECONCILIACAO.get("F04.06")
    if (linha_f3 is None or "Restante da matriz de relógios/FPS/VFR/rampas/efeitos temporais"
            not in linha_f3["lacuna"]):
        raise ValueError("Checkpoint de F04.06 mudou; revisar override da Fase 3.")
    linha_f3["evidencias"] = list(dict.fromkeys([*linha_f3["evidencias"], F3_DOC, F3_RECEIPT]))
    linha_f3["modulos"] = list(dict.fromkeys([*linha_f3["modulos"],
        "backend/editor_core/temporal_map.py", "backend/editor_core/composition_views.py"]))
    linha_f3["testes"] = list(dict.fromkeys([*linha_f3["testes"],
        "tests/test_fase3_aninhados_relogio_fps.py"]))
    linha_f3["lacuna"] = linha_f3["lacuna"].replace(
        "Restante da matriz de relógios/FPS/VFR/rampas/efeitos temporais, contextos e desempenho longo não certificado.",
        "Matriz de relógios/FPS/VFR/rampas/efeitos temporais em aninhados coberta em 23/11 por 67 casos e oráculo RGB "
        "reconciliado pelo baseline medido da fonte virtual (invariantes de quadro/duração/PCM rigorosas); "
        "contextos amplos e desempenho longo não certificados.")


# Lotes de UI/Workspace/P396 entregues em 22-23/11/2026 (empacotados no EXE
# 5423fcad...dd19 em F14.05, com correção posterior do piso de DPI nos fontes).
LOTES_NOV23 = {
    "contextMenus": ("artifacts/context_menus_20261122/development-checkpoint.json", "P410"),
    "f14Ui": ("artifacts/f14_usability_20261122/development-checkpoint.json", "F14.01"),
    "programOut": ("artifacts/program_output_f05_06_20261123/development-checkpoint.json", "F05.06"),
    "resumeBatch": ("artifacts/resume_20261123_p405_p407_p396_f0406/development-checkpoint.json", "P405"),
}
if all((ROOT / cp).is_file() for cp, _ in LOTES_NOV23.values()):
    RECONCILIACAO["P410"] = dict(
        estado="entregue",
        evidencias=["artifacts/context_menus_20261122/development-checkpoint.json", "tests/test_context_menus_qml.py"],
        lacuna="Menus QML offscreen de asset, clipe, cabeçalho de trilha e área vazia usando regras e histórico compartilhados do catálogo; sem aceite físico de mouse/tela Windows.",
        modulos=["desktop/controllers/timeline_controller.py", "desktop/qml/Main.qml",
                 "desktop/qml/MediaBin.qml", "desktop/qml/TimelineClip.qml",
                 "desktop/qml/TimelineTrack.qml", "desktop/qml/Timeline.qml"],
        testes=["tests/test_context_menus_qml.py"],
    )
    f14_ev = ["artifacts/f14_usability_20261122/development-checkpoint.json", "tests/test_f14_commands_accessibility_qml.py"]
    f14_mods = ["backend/config.py", "desktop/controllers/settings_controller.py",
                "desktop/controllers/command_controller.py", "desktop/qml/Theme.qml",
                "desktop/qml/PvsButton.qml", "desktop/qml/PvsChip.qml",
                "desktop/qml/CommandPalette.qml", "desktop/qml/ShortcutEditor.qml", "desktop/qml/Settings.qml"]
    RECONCILIACAO["F14.01"] = dict(
        estado="entregue", evidencias=f14_ev, modulos=f14_mods,
        lacuna="Ações do catálogo validadas em QML offscreen com motivo explícito de indisponibilidade; sem homologação física em monitor Windows.",
        testes=["tests/test_f14_commands_accessibility_qml.py", "tests/test_context_menus_qml.py"],
    )
    RECONCILIACAO["F14.03"] = dict(
        estado="entregue", evidencias=f14_ev, modulos=f14_mods,
        lacuna="Paleta tokenizada, menus e atalhos compartilham catálogo/condições; conflitos mostrados no ShortcutEditor offscreen, sem teclado físico Windows.",
        testes=["tests/test_f14_commands_accessibility_qml.py", "tests/test_commands_desktop.py"],
    )
    RECONCILIACAO["F14.04"] = dict(
        estado="entregue", evidencias=f14_ev, modulos=f14_mods,
        lacuna="Foco visível, navegação por teclado, escala persistente de texto e estado com texto/ícone validados offscreen; sem avaliação física de acessibilidade Windows.",
        testes=["tests/test_f14_commands_accessibility_qml.py"],
    )
    po_ev = ["artifacts/program_output_f05_06_20261123/development-checkpoint.json", "tests/test_f05_06_program_output_qml.py"]
    po_mods = ["desktop/controllers/player_controller.py", "desktop/controllers/program_output_controller.py",
               "desktop/qml/Player.qml", "desktop/qml/ProgramOutput.qml"]
    po_tests = ["tests/test_f05_06_program_output_qml.py", "tests/test_program_output.py"]
    RECONCILIACAO["F05.06"] = dict(
        estado="entregue", evidencias=po_ev, modulos=po_mods, testes=po_tests,
        lacuna="Contagem de frames perdidos, badge real de qualidade da prévia e saída limpa/tela cheia sem áudio duplicado validados em QML offscreen; sem segundo monitor físico nem áudio audível.",
    )
    RECONCILIACAO["P367"] = dict(
        estado="entregue", evidencias=po_ev, modulos=po_mods, testes=po_tests,
        lacuna="FrameDropCounter mede timestamps CFR reais e período de medição offscreen; não aprova hardware de display físico.",
    )
    RECONCILIACAO["P371"] = dict(
        estado="entregue", evidencias=po_ev, modulos=po_mods, testes=po_tests,
        lacuna="Troca de tela e recuperação para o monitor interno provadas em telas simuladas/offscreen; sem desconexão física HDMI/DisplayPort.",
    )
    RECONCILIACAO["P372"] = dict(
        estado="entregue", evidencias=po_ev, modulos=po_mods, testes=po_tests,
        lacuna="Saída limpa exibe somente o sink do Programa sem guias/UI nem segundo QMediaPlayer em QML offscreen; sem monitor físico.",
    )
    RECONCILIACAO["P373"] = dict(
        estado="entregue", evidencias=po_ev, modulos=po_mods, testes=po_tests,
        lacuna="Foco, Escape e atalhos de edição em tela cheia verificados em QML offscreen; sem teclado/janela física Windows.",
    )
    ws_ev = ["artifacts/resume_20261123_p405_p407_p396_f0406/development-checkpoint.json",
             "tests/test_p405_p407_workspace_dpi.py", "tests/test_workspace_docking.py"]
    ws_mods = ["desktop/controllers/workspace_controller.py", "desktop/qml/Main.qml"]
    RECONCILIACAO["P405"] = dict(
        estado="entregue", evidencias=ws_ev, modulos=ws_mods,
        lacuna="dockedSizes escala mínimos lógicos por DPI, ajusta painéis em width/height e foi corrigido nos fontes pós-F14.05 para impedir escala < 1 em offscreen; aceite físico DPI segue em F14.05.",
        testes=["tests/test_p405_p407_workspace_dpi.py", "tests/test_workspace_docking.py"],
    )
    RECONCILIACAO["P407"] = dict(
        estado="entregue", evidencias=ws_ev, modulos=ws_mods,
        lacuna="Geometria persistida por monitor/painel e recuperação seletiva ao remover tela (com fallback screen-{idx}); sem desconexão física de monitor.",
        testes=["tests/test_p405_p407_workspace_dpi.py", "tests/test_workspace_docking.py"],
    )
    RECONCILIACAO["P396"] = dict(
        estado="entregue",
        evidencias=["artifacts/resume_20261123_p405_p407_p396_f0406/development-checkpoint.json",
                    "tests/test_media_generation_adapter.py"],
        lacuna="Adaptador opt-in desligado por padrão no backend (sem UI ligada ainda); disponibilidade observada, cancelamento e import_into_project provados em projeto real com WAV PCM.",
        modulos=["backend/media_generation_adapter.py", "backend/providers.py", "packaging/pvs_raiz.spec"],
        testes=["tests/test_media_generation_adapter.py"],
    )


# Fase 4 (24/11/2026): P113, V08.03 e F15.04 estavam "entregue parcial" apenas
# por falta de prova automatizada. Entra apos todos os updates anteriores para
# nao ser sobrescrito pelas linhas congeladas de 02/11.
F4_DOC = "docs/ENTREGA-FASE4-PARCIAL-TECNICO-2026-11-24.md"
F4_RECEIPT = "docs/reports/ENTREGA-FASE4-PARCIAL-TECNICO-2026-11-24.json"
if (ROOT / F4_DOC).is_file() and (ROOT / F4_RECEIPT).is_file():
    import xml.etree.ElementTree as ET

    fase4 = json.loads((ROOT / F4_RECEIPT).read_bytes())
    linhas_f4 = fase4.get("contractReconciliation") or []
    validacao_f4 = fase4.get("validation") or {}
    if (fase4.get("status") != "technical_partials_closed_without_human_acceptance"
            or [row.get("criterion") for row in linhas_f4] != ["P113", "V08.03", "F15.04"]
            or any(row.get("previousState") != "entregue parcial"
                   or row.get("newState") != "entregue" for row in linhas_f4)
            or sum(row.get("cases", 0) for row in linhas_f4) != 48
            or validacao_f4.get("focusedTests") != 48
            or any(validacao_f4.get(chave) != 0 for chave in ("failures", "errors", "skipped"))):
        raise ValueError("O recibo da Fase 4 nao confirma os tres criterios.")
    limites_f4 = {
        "P113": ("Sobreposicao/silencio e comparacao com referencia medidos por intervalos puros, "
                 "com rotulos manuais aplicados antes da medicao; sem aceite perceptivo de quem "
                 "rotulou nem corpus externo de diarizacao."),
        "V08.03": ("Alinhamento A/V medido no relogio capturado e PCM real no FFmpeg, com tres "
                   "faixas e drift induzido detectado; sem audicao humana, motor neural ou GPU NVIDIA."),
        "F15.04": ("Migracao ampla de config.json e desktop_layout.json entre formatos historicos e "
                   "o atual, com idempotencia; backup/rollback ja comprovados, sem aceite fisico em "
                   "segundo computador."),
    }
    modulos_f4 = {
        "P113": ["backend/editor_core/diarization_metrics.py", "backend/editor_core/content_index.py"],
        "V08.03": ["backend/editor_core/voice_conversion.py"],
        "F15.04": ["backend/config.py", "desktop/controllers/workspace_controller.py",
                   "app/release_manager.py"],
    }
    for row in linhas_f4:
        ident = row["criterion"]
        caminho_teste = ROOT / row["testFile"]
        caminho_junit = ROOT / row["junit"]
        if (not caminho_teste.is_file() or not caminho_junit.is_file()
                or hashlib.sha256(caminho_teste.read_bytes()).hexdigest() != row["testFileSha256"]
                or hashlib.sha256(caminho_junit.read_bytes()).hexdigest() != row["junitSha256"]):
            raise ValueError(f"Evidencia da Fase 4 divergente: {ident}")
        raiz_xml = ET.parse(caminho_junit).getroot()
        pacote = raiz_xml if raiz_xml.tag == "testsuite" else raiz_xml.find("testsuite")
        if (pacote is None or int(pacote.attrib.get("tests", 0)) != row["cases"]
                or any(int(pacote.attrib.get(chave, 0))
                       for chave in ("failures", "errors", "skipped"))):
            raise ValueError(f"JUnit da Fase 4 divergente: {ident}")
        anterior = RECONCILIACAO.get(ident, {})
        RECONCILIACAO[ident] = dict(
            estado="entregue",
            evidencias=list(dict.fromkeys([*anterior.get("evidencias", []), F4_DOC, F4_RECEIPT])),
            lacuna=limites_f4[ident],
            modulos=list(dict.fromkeys([*anterior.get("modulos", []), *modulos_f4[ident]])),
            testes=list(dict.fromkeys([*anterior.get("testes", []), row["testFile"]])))


# Fase 5 (24/11/2026): fechamento tecnico de F04.06 (Achatar mapped publico,
# contextos amplos, timeline longa) e F07.02 (pipeline v3 HDR10 PQ/HLG 10 bits,
# Wide Gamut, compressao perceptual, alfa gerenciado e aninhamento).
F5_DOC = "docs/ENTREGA-FASE5-F0406-F0702-2026-11-24.md"
F5_RECEIPT = "docs/reports/ENTREGA-FASE5-F0406-F0702-2026-11-24.json"
if (ROOT / F5_DOC).is_file() and (ROOT / F5_RECEIPT).is_file():
    import xml.etree.ElementTree as ET

    fase5 = json.loads((ROOT / F5_RECEIPT).read_bytes())
    linhas_f5 = fase5.get("contractReconciliation") or []
    validacao_f5 = fase5.get("validation") or {}
    if (fase5.get("status") != "f0406_and_f0702_technically_delivered"
            or [row.get("criterion") for row in linhas_f5] != ["F04.06", "F07.02"]
            or any(row.get("previousState") != "entregue parcial"
                   or row.get("newState") != "entregue" for row in linhas_f5)
            or sum(row.get("cases", 0) for row in linhas_f5) != 39
            or validacao_f5.get("focusedTests") != 39
            or any(validacao_f5.get(chave) != 0 for chave in ("failures", "errors", "skipped"))):
        raise ValueError("O recibo da Fase 5 nao confirma F04.06 e F07.02.")
    limites_f5 = {
        "F04.06": (
            "Achatar mapped publico habilitado no core/controller com preservacao de freeze, efeitos, "
            "automacao, vinculos A/V, transicoes, composicoes aninhadas internas, multitrack/overlay e "
            "undo/redo/reabertura, alem de certificacao de timeline longa (120+ clipes/3 niveis com "
            "-filter_complex_script <= 5 s). Regressoes completas de sequencias/composicoes/render/Fase 3 "
            "(141 casos) e EXE validados; sem aceite fisico/auditivo humano nem editor completo por inferencia."
        ),
        "F07.02": (
            "Pipeline v3 entrega saida HDR10 PQ (smpte2084 + Mastering Display/MaxCLL SEI) e HLG "
            "(arib-std-b67) 10 bits HEVC, Wide Gamut Rec.2020 10-bit e Display P3 (smpte432/iec61966-2-1), "
            "compressao perceptual de gamut preservando neutros, preservacao de alfa gerenciado antes do "
            "zscale em video e overlay, composicoes aninhadas gerenciadas sem dupla conversao/grade, "
            "controles QML/Controller com Undo/Redo e compatibilidade estrita v2 intacta. Sem monitor "
            "HDR fisico calibrado, sem Dolby Vision proprietario (recusado explicitamente) e sem GPU NVENC em campo."
        ),
    }
    modulos_f5 = {
        "F04.06": [
            "backend/editor_core/sequences.py",
            "backend/editor_core/group_composition.py",
            "backend/editor_core/composition_views.py",
            "desktop/controllers/timeline_controller.py",
        ],
        "F07.02": [
            "backend/editor_core/color_pipeline.py",
            "backend/editor_core/color_graph.py",
            "backend/editor_core/grade_graph.py",
            "backend/editor_core/render_graph.py",
            "backend/editor_core/overlay_graph.py",
            "backend/editor_core/group_composition.py",
            "backend/editor_core/preview_cache.py",
            "backend/editor_core/render.py",
            "desktop/controllers/grade_controller.py",
            "desktop/qml/ColorManagementPanel.qml",
        ],
    }
    for row in linhas_f5:
        ident = row["criterion"]
        hashes_esperados = row.get("testFileHashes") or {}
        if not hashes_esperados or list(hashes_esperados) != row.get("testFiles"):
            raise ValueError(f"Mapa de arquivos de teste divergente na Fase 5: {ident}")
        for rel_teste, sha_esperado in hashes_esperados.items():
            caminho_teste = ROOT / rel_teste
            if (not caminho_teste.is_file()
                    or hashlib.sha256(caminho_teste.read_bytes()).hexdigest() != sha_esperado):
                raise ValueError(f"Evidencia da Fase 5 divergente: {ident} -> {rel_teste}")
        caminho_junit = ROOT / row["junit"]
        if (not caminho_junit.is_file()
                or hashlib.sha256(caminho_junit.read_bytes()).hexdigest() != row["junitSha256"]):
            raise ValueError(f"JUnit hash da Fase 5 divergente: {ident}")
        raiz_xml = ET.parse(caminho_junit).getroot()
        pacote = raiz_xml if raiz_xml.tag == "testsuite" else raiz_xml.find("testsuite")
        if (pacote is None or int(pacote.attrib.get("tests", 0)) != row["cases"]
                or any(int(pacote.attrib.get(chave, 0))
                       for chave in ("failures", "errors", "skipped"))):
            raise ValueError(f"JUnit da Fase 5 divergente: {ident}")
        anterior = RECONCILIACAO.get(ident, {})
        RECONCILIACAO[ident] = dict(
            estado="entregue",
            evidencias=list(dict.fromkeys([*anterior.get("evidencias", []), F5_DOC, F5_RECEIPT])),
            lacuna=limites_f5[ident],
            modulos=list(dict.fromkeys([*anterior.get("modulos", []), *modulos_f5[ident]])),
            testes=list(dict.fromkeys([*anterior.get("testes", []), *row["testFiles"]])))


# Fase 6 (02/12/2026): fechamento tecnico de F12.03, P127, P129, F05.01 e F13.06.
F6_DOC = "docs/ENTREGA-FASE6-BUSCA-PRECISAO-EXPORT-2026-12-02.md"
F6_RECEIPT = "docs/reports/ENTREGA-FASE6-BUSCA-PRECISAO-EXPORT-2026-12-02.json"
if (ROOT / F6_DOC).is_file() and (ROOT / F6_RECEIPT).is_file():
    import xml.etree.ElementTree as ET

    fase6 = json.loads((ROOT / F6_RECEIPT).read_bytes())
    linhas_f6 = fase6.get("contractReconciliation") or []
    validacao_f6 = fase6.get("validation") or {}
    if (fase6.get("status") != "fase6_technically_delivered"
            or [row.get("criterion") for row in linhas_f6] != ["F12.03", "P127", "P129", "F05.01", "F13.06"]
            or any(row.get("previousState") != "entregue parcial"
                   or row.get("newState") != "entregue" for row in linhas_f6)
            or validacao_f6.get("focusedTests") != 18
            or any(validacao_f6.get(chave) != 0 for chave in ("failures", "errors", "skipped"))):
        raise ValueError("O recibo da Fase 6 nao confirma os cinco criterios.")
    limites_f6 = {
        "F12.03": (
            "Estado de indexacao por midia/projeto (empty/ready/partial/stale/pending/unindexed/missing), "
            "origem explicita do resultado e metricas sobre corpus rotulado curado validados com QML offscreen "
            "(5 casos, 0 warnings); corpus amplo de campo permanece fora deste escopo."
        ),
        "P127": (
            "Consultas literais e semanticas retornam trechos com asset, janela temporal e origem explicita; "
            "hitAt1 >= 0.90, hitAtK = 1.0, mrr >= 0.95, asset/time accuracy = 1.0 e zero falsos positivos em "
            "corpus rotulado curado."
        ),
        "P129": (
            "Eventos de som expoem confidence, uncertainty, uncertaintyLevel, uncertaintyLabel e alternativas "
            "secundarias na API e em ContentSearchPanel.qml, com precision/recall/F1, Brier e ECE validados em "
            "corpus acustico rotulado (sem substituir avaliacao em gravacoes externas nao curadas)."
        ),
        "F05.01": (
            "Scrub/seek frame-accurate em 7 taxas (24000/1001, 24, 25, 30000/1001, 30, 50, 60), cortes, "
            "transicao fade, gap preto, speed 2x, cauda de legenda pos-video e base de tempo A/V unificada "
            "(PTS + RGB + FFT PCM) validados em 9 casos; sem apresentacao fisica em monitor/alto-falante."
        ),
        "F13.06": (
            "Exportacoes MP4, MKV, MOV (H.264 SDR) e MP4 HEVC 10-bit HDR10 PQ v3 validadas via FFprobe "
            "independente, decode integral RGB/PCM (FFT) e reproducao/seek em QMediaPlayer+QVideoSink avulso "
            "(4 casos); sem players externos graficos de terceiros nem monitor fisico."
        ),
    }
    modulos_f6 = {
        "F12.03": [
            "backend/editor_core/content_index.py",
            "backend/editor_core/content_search_eval.py",
            "desktop/controllers/content_search_controller.py",
            "desktop/qml/ContentSearchPanel.qml",
        ],
        "P127": [
            "backend/editor_core/content_index.py",
            "backend/editor_core/content_search_eval.py",
        ],
        "P129": [
            "backend/editor_core/content_index.py",
            "backend/editor_core/content_search_eval.py",
            "desktop/qml/ContentSearchPanel.qml",
        ],
        "F05.01": [
            "desktop/controllers/player_controller.py",
            "backend/editor_core/frame_ordinals.py",
            "backend/editor_core/preview_cache.py",
        ],
        "F13.06": [
            "backend/editor_core/render.py",
            "backend/editor_core/render_graph.py",
            "backend/editor_core/color_pipeline.py",
        ],
    }
    for row in linhas_f6:
        ident = row["criterion"]
        hashes_esperados = row.get("testFileHashes") or {}
        if not hashes_esperados or list(hashes_esperados) != row.get("testFiles"):
            raise ValueError(f"Mapa de arquivos de teste divergente na Fase 6: {ident}")
        for rel_teste, sha_esperado in hashes_esperados.items():
            caminho_teste = ROOT / rel_teste
            if (not caminho_teste.is_file()
                    or hashlib.sha256(caminho_teste.read_bytes()).hexdigest() != sha_esperado):
                raise ValueError(f"Evidencia da Fase 6 divergente: {ident} -> {rel_teste}")
        caminho_junit = ROOT / row["junit"]
        if (not caminho_junit.is_file()
                or hashlib.sha256(caminho_junit.read_bytes()).hexdigest() != row["junitSha256"]):
            raise ValueError(f"JUnit hash da Fase 6 divergente: {ident}")
        raiz_xml = ET.parse(caminho_junit).getroot()
        pacote = raiz_xml if raiz_xml.tag == "testsuite" else raiz_xml.find("testsuite")
        if (pacote is None or int(pacote.attrib.get("tests", 0)) != row["cases"]
                or any(int(pacote.attrib.get(chave, 0))
                       for chave in ("failures", "errors", "skipped"))):
            raise ValueError(f"JUnit da Fase 6 divergente: {ident}")
        anterior = RECONCILIACAO.get(ident, {})
        RECONCILIACAO[ident] = dict(
            estado="entregue",
            evidencias=list(dict.fromkeys([*anterior.get("evidencias", []), F6_DOC, F6_RECEIPT])),
            lacuna=limites_f6[ident],
            modulos=list(dict.fromkeys([*anterior.get("modulos", []), *modulos_f6[ident]])),
            testes=list(dict.fromkeys([*anterior.get("testes", []), *row["testFiles"]])))


# Prefixos que indicam um caminho do repositorio dentro de uma evidencia.
CAMINHOS = ("docs/", "artifacts/", "tests/", "backend/", "desktop/", "app/", "engines/",
            "copilot/", "tools/", "packaging/", "release/", "dados/")


def existe(caminho: str) -> bool:
    """Confere uma referencia de evidencia que parece caminho do repositorio."""
    texto = caminho.split("#")[0].strip()
    if not texto.startswith(CAMINHOS):
        return True
    alvo = ROOT / texto
    if alvo.exists():
        return True
    # A matriz historica guarda nomes de documento sem o prefixo docs/.
    if not texto.startswith("docs/"):
        return (ROOT / "docs" / texto).exists()
    return False


def criterio(curto: str) -> str:
    """Primeira frase do criterio historico, sem o bloco de evidencia."""
    texto = re.split(r"\s+Evid[êe]ncia:", curto)[0].strip()
    return texto if len(texto) <= 240 else texto[:237].rstrip() + "..."


def main() -> int:
    bruto = HISTORICO.read_bytes()
    matriz = json.loads(bruto.decode("utf-8"))
    linhas = []
    for linha in matriz["rows"]:
        ident = linha["id"]
        # Cada criterio comeca com as referencias vazias: nada e herdado da
        # linha anterior (foi o que contaminou nove criterios).
        estado = ""
        evidencias: list[str] = []
        lacuna = ""
        modulos = ""
        testes = ""
        if ident in RECONCILIACAO:
            item = RECONCILIACAO[ident]
            estado = item["estado"]
            evidencias = list(item["evidencias"])
            lacuna = item.get("lacuna", "")
            modulos = "; ".join(item.get("modulos") or [])
            testes = "; ".join(item.get("testes") or [])
        else:
            estado = HERANCA.get(linha.get("state", ""), "pendente")
            evidencias = [e for e in (linha.get("evidence") or []) if isinstance(e, str)][:2]
            if not evidencias:
                contrato = linha.get("source_contract") or ""
                evidencias = [f"docs/{contrato}"] if contrato else []
            if estado != "entregue":
                lacuna = str(linha.get("next_step") or "").strip()
                if lacuna.lower().startswith("reconcile linked reports"):
                    lacuna = ""
            modulos = str(linha.get("modules_to_inspect") or "").strip()
            testes = str(linha.get("tests_to_reconcile") or "").strip()
        linhas.append({
            "id": ident,
            "kind": linha.get("kind"),
            "flow": linha.get("flow"),
            "lot": linha.get("lot"),
            "criterio": criterio(linha.get("criterion", "")),
            "estado": estado,
            "evidencias": evidencias,
            "lacuna": lacuna,
            "modulos_para_conferir": modulos,
            "testes_para_conferir": testes,
            "estado_historico_10_10": linha.get("state"),
        })

    problemas: list[str] = []
    identificadores = [linha["id"] for linha in linhas]
    if len(set(identificadores)) != len(identificadores):
        repetidos = sorted({i for i in identificadores if identificadores.count(i) > 1})
        problemas.append(f"IDs repetidos: {repetidos}")
    for linha in linhas:
        for evidencia in linha["evidencias"]:
            if not existe(evidencia):
                problemas.append(f"{linha['id']}: evidencia inexistente -> {evidencia}")

    contagem = {}
    for linha in linhas:
        contagem[linha["estado"]] = contagem.get(linha["estado"], 0) + 1
    if sum(contagem.values()) != len(linhas):
        problemas.append("contagem por estado nao bate com o total de linhas")

    if problemas:
        print("FALHAS NA CONSOLIDACAO:", file=sys.stderr)
        for problema in problemas:
            print(f"  - {problema}", file=sys.stderr)
        return 1

    saida = ROOT / f"docs/CONCLUSAO-CONSOLIDADA-{DATA}.md"
    json_saida = ROOT / f"docs/reports/CONCLUSAO-CONSOLIDADA-{DATA}.json"

    def bloco(titulo: str, filtro) -> str:
        partes = [f"### {titulo}", ""]
        partes.append("| ID | Critério | Estado | Evidência | Lacuna restante |")
        partes.append("|---|---|---|---|---|")
        for linha in linhas:
            if not filtro(linha):
                continue
            evidencia = "<br>".join(f"`{e}`" for e in linha["evidencias"]) or "—"
            partes.append(f"| {linha['id']} | {linha['criterio']} | {linha['estado']} | {evidencia} | {linha['lacuna'] or '—'} |")
        partes.append("")
        return "\n".join(partes)

    doc = []
    doc.append(f"# Conclusão consolidada — PVS + PEMARA Voice (revisão {REVISAO})")
    doc.append("")
    doc.append("Lista única e vigente do contrato: **166 critérios** (72 de fluxo F01–F15, 52 IDs originais, 42 subcritérios de voz V01–V09). "
               "Cada critério tem **um estado só**, reconciliado com as entregas de 16–31/10/2026. Critério sem reconciliação não significa recurso ausente.")
    doc.append("")
    doc.append("Este documento substitui, como fonte de estado:")
    doc.append("")
    doc.append("- `docs/MATRIZ-ACEITE-PVS-VOICE-2026-10-05.md` — inventário histórico de 05/10;")
    doc.append("- `docs/reports/MATRIZ-ACEITE-PVS-VOICE-2026-10-10.json` — reconciliação de 10/10;")
    doc.append("- `docs/PLANO-CONCLUSAO-PVS-1.0.md` — plano com caixas de marcação;")
    doc.append("- as marcações «pendente» espalhadas nesses arquivos, que ainda descreviam funcionalidades entregues em 16/10.")
    doc.append("")
    doc.append("Os documentos citados continuam no repositório como **recibos históricos**. Nenhum recibo é apagado, e nenhuma prova antiga é reescrita.")
    doc.append("")
    doc.append("## 1. Base da reconciliação")
    doc.append("")
    doc.append(f"- Entrega de voz e editor de 16/10: `{DELIVERY}` (EXE SHA-256 `d8ec5a5522f4ccc696998528c16e150e203fc2e0ddd9b4737ecb53f5d5705c72`, "
               "preservado em `artifacts/release_20261020/root_before/`).")
    doc.append(f"- Registro técnico e negativos da entrega: `{TECNICO}`.")
    doc.append(f"- Continuação manual de 10/10 (5.000 caracteres, série de 20 jobs, aceite de escuta): `{MANUAL}`.")
    doc.append("- Correção de 20/10: o defeito das 500 cenas (a verificação de resultado e a busca de cenas parecidas usavam uma lista truncada). "
               f"Prova: `{INDEX_R6}` e `tests/test_content_index_limits.py`.")
    doc.append(f"- Release de 20/10, **release semântica anterior**: `{SEMANTICA}` "
               f"(EXE SHA-256 `87082023eb64894649a866d6002e7a3bd4316b46bc3c02d9b3b712d044713fd4`; "
               f"recibo `{SEMANTICA_RECEBIDO}`), com a busca semântica local. A release anterior do dia "
               f"(`{CORRECAO}`, EXE `32a8d8f6…`) continua válida no que entregou e está preservada em "
               "`artifacts/release_20261020-semantica/root_before/`; a entrega de 16/10 continua válida no que entregou — "
               "voz, perfis, conversão, gravação e busca —.")
    doc.append("- Executável anterior: `docs/ENTREGA-BUSCA-SEMANTICA-ASYNC-2026-10-20.md`, SHA-256 `686676000c1035579b6d1e21b3833abb6b575729390d6a605ff217d65d76cbdd`. Busca em segundo plano e recuperação após falha; recibo `docs/reports/ENTREGA-BUSCA-SEMANTICA-ASYNC-2026-10-20.json`.")
    doc.append("- Executável anterior: `docs/ENTREGA-TRIM-L1-2026-10-21.md`, SHA-256 `69fcb6f5f4999b4b023a2c44424969921e3bacc6c51b0ff7602f29210eb0ef8d`. L1 instalado; prévia/exportação do monitor e transporte dinâmico real comprovados. Ollama indisponível (HTTP 500); a inferência não está aprovada nesta release.")
    doc.append("- Trim avançado (21/10/2026): o **monitor de trim** (P328), o **trim dinâmico** (P329) e o **JKL trim** (P330) foram implementados e verificados — recibo "
               "`docs/L1-TRIM-AVANCADO-2026-10-21.md`. P315/F04.03 foram entregues tecnicamente no lote Sync Lock de 30/10, com escopo por membro, travas, colisões e histórico. P292/P293 foram entregues tecnicamente no lote de transporte de 30/10. P325 foi entregue em 26/10 com automação de volume e gesto QML real.")
    doc.append("- Executável anterior: `docs/ENTREGA-AUTO-REFRAME-L2-2026-10-22.md`, SHA-256 `e22a27c62906b48aa956fa89c9cdb79a53036c37ddbbd3b5d0563f42e97e9b47`; P340 verificado e instalado, sem homologação física.")
    l3 = json.loads((ROOT / "docs/reports/ENTREGA-LAYOUTS-L3-2026-10-23.json").read_text(encoding="utf-8"))
    doc.append(f"- Executável anterior: `docs/ENTREGA-LAYOUTS-L3-2026-10-23.md`, SHA-256 `{l3['exe_sha256']}`; P404/P406 técnicos entregues e F14.02 parcial, sem homologação física.")
    fechamento = json.loads((ROOT / FECHAMENTO_RECIBO).read_text(encoding="utf-8"))
    doc.append(f"- Executável anterior: `{FECHAMENTO}`, SHA-256 `{fechamento['exe_sha256']}`; curvas de volume, instalação/rollback e carregamento inicial da IA local. Inferência real executada em 26/10; falha antiga do Ollama pertence ao recibo histórico de 21/10. Qualidade geral da busca e voz não está aprovada por um caso.")
    if (ROOT / BIBLIOTECA_RECIBO).is_file():
        atual = json.loads((ROOT / BIBLIOTECA_RECIBO).read_bytes())
        doc.append(f"- Executável anterior: `{BIBLIOTECA}`, SHA-256 `{atual['exeSha256']}`; biblioteca com viewport útil de 80 px na janela 1000×720, oito casos focados únicos e jornada real de prévia/exportação. F02.03 entregue tecnicamente; monitores/DPI físicos e objetivo completo continuam abertos.")
    if (ROOT / TRANSPORTE_RECIBO).is_file():
        atual = json.loads((ROOT / TRANSPORTE_RECIBO).read_bytes())
        doc.append(f"- Transporte anterior: `{TRANSPORTE}`, SHA-256 `{atual['exeSha256']}`; relógio reverso conserva frações de quadro, vinte casos focados únicos e jornada real no EXE com 1/2/4×, frames, clipes/gap e mídia retida. P292/P293 entregues tecnicamente; F04.05 parcial e objetivo completo ativo.")
    if (ROOT / SYNC_SCOPE_RECIBO).is_file():
        atual_sync = json.loads((ROOT / SYNC_SCOPE_RECIBO).read_bytes())
        doc.append(f"- Sync Lock anterior: `{SYNC_SCOPE}`, SHA-256 `{atual_sync['exeSha256']}`; Sync Lock por membro, 68 focados únicos e jornada real no EXE com histórico/prévia/export 480p/150 quadros/5 s/FFT/decode. P315/F04.03 entregues tecnicamente; objetivo completo ativo.")
    if (ROOT / QUADROS_RECIBO).is_file():
        atual_quadros = json.loads((ROOT / QUADROS_RECIBO).read_bytes())
        doc.append(f"- Navegação por quadros anterior: `{QUADROS}`, SHA-256 `{atual_quadros['exeSha256']}`; navegação pausa o transporte e parte do quadro exibido, 53 focados únicos e jornada real com PTS no sink/teclado/paleta/prévia/export. F04.05 parcial; objetivo completo ativo.")
    if (ROOT / MENU_RECIBO).is_file():
        atual_menu = json.loads((ROOT / MENU_RECIBO).read_bytes())
        doc.append(f"- Menu anterior: `{MENU}`, SHA-256 `{atual_menu['exeSha256']}`; menu agrupado do catálogo comum, nove focados únicos, jornada de cliques/histórico/PTS/prévia/export no EXE. P291 técnico entregue; F04.05 parcial e objetivo completo ativo.")
    if (ROOT / FERRAMENTAS_RECIBO).is_file():
        atual_ferramentas = json.loads((ROOT / FERRAMENTAS_RECIBO).read_bytes())
        doc.append(f"- Ferramentas anteriores: `{FERRAMENTAS}`, SHA-256 `{atual_ferramentas['exeSha256']}`; nove ferramentas no catálogo comum, 16 focados únicos e jornada EXE de ferramentas/histórico/CSV/paleta/prévia/export. P409 técnico entregue; F04.05 parcial e objetivo completo ativo.")
    if (ROOT / FOCO_GANHO_RECIBO).is_file():
        atual_foco = json.loads((ROOT / FOCO_GANHO_RECIBO).read_bytes())
        doc.append(f"- Foco/ganho anterior: `{FOCO_GANHO}`, SHA-256 `{atual_foco['exeSha256']}`; prioridade de teclas nos controles, botões e ganho sem makeup oculto; 32 focados e jornada EXE com PTS/PCM/prévia/export. F04.05/F08.01 parciais; transporte avançado do Fonte e contrato completo abertos.")
    if (ROOT / FONTE_TRANSPORTE_RECIBO).is_file():
        atual_fonte = json.loads((ROOT / FONTE_TRANSPORTE_RECIBO).read_bytes())
        doc.append(f"- Fonte anterior: `{FONTE_TRANSPORTE}`, SHA-256 `{atual_fonte['exeSha256']}`; transporte independente do Fonte, 24 focados, jornada EXE com PTS/áudio escolhido/montagem/histórico/prévia/export. F03.01 técnico entregue; demais critérios e objetivo completo abertos.")
    if (ROOT / MULTICAM_MONITOR_RECIBO).is_file():
        atual_multicam = json.loads((ROOT / MULTICAM_MONITOR_RECIBO).read_bytes())
        doc.append(f"- Monitor Multicam anterior: `{MULTICAM_MONITOR}`, SHA-256 `{atual_multicam['exeSha256']}`; transporte Multicam, offsets/gaps, catálogo/menu/paleta, áudio e alternância de três monitores. 22 focados e jornada EXE passaram. F03.02/F04.05 técnicos entregues; F10.02/F10.03 e objetivo completo abertos.")
    if (ROOT / CORTES_MESTRE_RECIBO).is_file():
        atual_mestre = json.loads((ROOT / CORTES_MESTRE_RECIBO).read_bytes())
        doc.append(f"- Executável vigente: `{CORTES_MESTRE}`, SHA-256 `{atual_mestre['exeSha256']}`; criação/sincronização/offsets/mestre, cortes atômicos/cursor/travas e histórico. 29 focados e jornada EXE com roll/reabertura/90 quadros/FFT/ganho/decode passaram. F10.02 técnico entregue, F10.03 parcial; objetivo completo ativo.")
    if (ROOT / MULTICAM_LIVE_RECIBO).is_file():
        doc.append(f"- Executável vigente após o lote acima: `{MULTICAM_LIVE}`; tomada ao vivo por PTS, ajustes da fila, rascunho/reabertura e prévia/export com pixels/FFT/decode. F10.03 técnico entregue; objetivo completo permanece ativo, sem aprovação física/auditiva por inferência.")
    if (ROOT / PROJECT_OPEN_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{PROJECT_OPEN}`; abertura legada sem regravar, recusa de estrutura/versão inválida, recuperação explícita com original intacto e prévia/export com mídia real. F01.05 técnico entregue; não aprova migração de versões desconhecidas nem o editor completo.")
    if (ROOT / MEDIA_IMPORT_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{MEDIA_IMPORT}`; importação vinculada ao projeto, cancelamento na troca, metadados reais e estados de proxy por arquivo. F02.02 técnico entregue, F02.01 parcial por seletor/drop nativos não homologados; objetivo completo ativo.")
    if (ROOT / MEDIA_TASKS_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{MEDIA_TASKS}`; miniaturas/waveforms/proxies com progresso, cancelamento de processo próprio, retry e caches atômicos. F02.04 técnico entregue; F02.01 físico e F02.05 não são aprovados por inferência.")
    if (ROOT / MEDIA_RELINK_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{MEDIA_RELINK}`; religação de mídia movida/corrompida, clipes/efeitos/retiming/ganho/seleção, Fonte e prévia/export. Guardas de multicam e cancelamento de sondagem incluídas; F02.05 técnico entregue. Seletor Windows/F02.01 e editor completo continuam abertos.")
    if (ROOT / ASSET_PLACEMENT_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{ASSET_PLACEMENT}`; indicação de posição/duração usa a regra da inserção, imagens têm padrão editável persistido e vídeos conservam áudio vinculado. F03.03 técnico entregue; arrasto físico/F02.01 e editor completo continuam abertos.")
    if (ROOT / HISTORY_SELECTION_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{HISTORY_SELECTION}`; histórico conserva seleção ordenada/primário no projeto e sequência corretos, incluindo saltos, falha parcial, gestos, aninhamento e par A/V; imagem/duração restauradas no EXE. F04.04 técnico entregue; F04.01/F04.02/F04.06 e editor completo continuam abertos.")
    if (ROOT / SELECTION_EDIT_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{SELECTION_EDIT}`; seleção simples/múltipla/por área, grupos, movimento conjunto com trava/limite/revisão, snap, zoom/rolagem e cópias independentes. F04.01 técnico entregue; F04.02/F04.06 e editor completo continuam abertos.")
    if (ROOT / CUT_WORKFLOW_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{CUT_WORKFLOW}`; corte de toda a seleção elegível em uma operação, trim/ripple/roll/slip/slide/exclusões A/V, travas e vizinhos, undo/redo e sink/prévia/export conferidos. F04.02 técnico entregue; F04.06 e editor completo continuam abertos.")
    if (ROOT / TEMPORAL_CURVES_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{TEMPORAL_CURVES}`; roll/slide/extensão compartilham recorte de curvas, slip/handles usam fonte aninhada e rate stretch escala rampas/keyframes. Jornada EXE com transição, sink, comparação independente de imagem/PCM e undo/redo. F04.06 parcial; cópias achatadas/matriz aninhada restante e editor completo abertos.")
    if (ROOT / COMPOSITION_COPY_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{COMPOSITION_COPY}`; cópias/duplicação de composição com donos/relógios e atributos capturados independentes, grafos longos/cache e expressão balanceada de volume. Jornada própria EXE com duas curvas, transição, gap, sink e referência RGB/PCM. F04.06 parcial e objetivo completo ativo.")
    if (ROOT / ONBOARDING_SUPPORT_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{ONBOARDING_SUPPORT}`; perfil novo/Sem IA, três formatos persistidos, gerenciamento de projetos e confirmação, dependências reais/ausentes, edição sob provedor privado indisponível e diagnóstico sanitizado exportável. F01.01–F01.04/F11.01/F15.05 técnicos entregues. 24 focados em conjunto + um caso isolado nos mesmos bytes; conjunto QML negativo preservado e causa não atribuída. Jornada própria EXE passou; objetivo completo ativo.")
    if (ROOT / PREVIEW_QUALITY_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{PREVIEW_QUALITY}`; resoluções reais Total/½/¼/⅛, qualidade alta/rascunho, pausa sem mover playhead, invalidação/limites/limpeza de cache e exportação invariável. Sete focados e jornada no próprio EXE, sem tela/áudio/suíte ampla. Custo medido inclui composição na resolução do projeto; métricas do sink não aprovam apresentação física nem fallback de todos os codecs. F05.03/F05.05/P368/P369/P370 técnicos entregues; objetivo completo ativo.")
    if (ROOT / DECODER_SCOPE_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{DECODER_SCOPE}`; H264/HEVC10/MOV com decode real e MKV/FFV1 com fallback por software, seek/cores no sink. H264 também passou sem HW em processo privado. Diagnóstico global não atribui decisões entre players simultâneos nem aceita hardware sem mapa atual; fontes/gerações registradas. F05.04/P361 técnicos entregues. Sem prova de todos os perfis/HDR/monitores nem suíte ampla; objetivo completo ativo.")
    if (ROOT / EFFECTS_WORKFLOW_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{EFFECTS_WORKFLOW}`; F06.01 parcial: vídeo entregue com navegador/pilha, parâmetros em clipe/mestre/trilha, IDs independentes de presets e legado, ordem estrutural validada, avisos de importação e histórico do mestre por delta com conflito. Onze focados e jornada própria EXE com três estados/referências independentes, mais reabertura em processo novo. Pilha de áudio/presets de áudio ainda abertos com F08.01; não aprova catálogo inteiro, máscaras/HDR nem demais critérios. Objetivo completo ativo.")
    if (ROOT / AUDIO_STACK_RECIBO).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{AUDIO_STACK}`; F06.01 técnico entregue com pilhas/presets de vídeo e áudio, seletores completos no mestre/trilha e recusa de clip sem áudio. Dezesseis focados; jornadas próprias de áudio e vídeo com referências e reabertura. Limitadores corrigem ganho automático e delay em efeito, variante e preparação para legendas. F08.01 parcial; mixagem/medidores/escuta e demais critérios abertos. Objetivo completo ativo.")
    if (ROOT / VISUAL_COMPOSITION_RECEIPT).is_file():
        doc.append(f"- Executável vigente: `{VISUAL_COMPOSITION}`; F06.02 técnico entregue com composição estática entre faixas, 23 focados, sete estados no próprio EXE e reabertura. Planos decodificados BT709 conferem; Qt CPU toImage offscreen permanece negativo explícito em F05.02 parcial. Animação, HDR, voz e editor completo não aprovados.")
    if (ROOT / FRAME_ANIMATION_RECEIPT).is_file():
        doc.append(f"- Executável vigente: `{FRAME_ANIMATION}`; F06.03 técnico entregue com curvas visuais por PTS e áudio por amostra, cópia/split/retiming e reabertura.25 focados e quatro estados no próprio EXE. Qt CPU toImage/F05.02, física, voz e objetivo completo continuam abertos.")
    if (ROOT/GRADE_HISTORY_RECEIPT).is_file():
        doc.append(f"- Executável vigente: `{GRADE_HISTORY}`; F05.02 técnico SDR reconciliado por cena combinada em fontes/Qt idênticos,12 focados e gates EXE essenciais. Cor UI agora usa histórico compartilhado/delta. Copiloto de cor/F11.03, HDR/física/voz e objetivo completo continuam abertos.")
    if (ROOT/COPILOT_HISTORY_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{COPILOT_HISTORY}`;16 focados e cena/pacote próprios no escopo documentado. Histórico de grade/timeline, falha/cancelamento e revisão protegidos; F11.03/F11.04 parciais por demais rotas/ferramentas. Propostas QA injetadas, sem avaliação LLM. Voz/física e editor completo abertos.")
    if (ROOT/PROPOSAL_REVIEW_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{PROPOSAL_REVIEW}`;24 focados, recusa integral de proposta inválida, cartão com valores e duração0,1s/3quadros; caches19/26. F11.03/F11.04 parciais por matriz restante e sem avaliação LLM. Cena em fontes/Qt idênticos; próprio EXE checkpoint/reabertura. Voz/física e objetivo completo abertos.")
    if (ROOT/ASSISTANT_MEDIA_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{ASSISTANT_MEDIA}`;28 focados, matriz13 de modelo/controller e três estados de mídia480p com referência PCM/cores para trim/reordenação. Outra faixa, pares e curvas preservados; caches19/26. Cena em fontes/Qt idênticos; próprio EXE checkpoint/reopen final. F11.03/F11.04 amplos, voz/física e objetivo completo continuam abertos.")
    if (ROOT/ASSISTANT_CONCURRENCY_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{ASSISTANT_CONCURRENCY}`;10 focados e corrida concorrente real ordenam AI→edição independente com Undo/Redo. Três regressões de mídia480p, fontes/Qt idênticos, próprio EXE checkpoint/reopen. Contexto de pedidos em andamento e F11 amplos/voz/física/editor completo permanecem abertos.")
    if (ROOT/ASSISTANT_CONTEXT_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{ASSISTANT_CONTEXT}`;16 focados, troca de pedido/projeto e threadGUI guardadas, F11.04 técnico entregue. Cena em fontes/Qt idênticos, próprio EXE checkpoint/reopen. F11.03 registro/no-op, provedores/voz/física e objetivo completo abertos.")
    if (ROOT/ASSISTANT_COMMIT_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{ASSISTANT_COMMIT}`;18 focados, no-op sem histórico fictício e recuperação protegida de falha de registro. Restore recusado conserva dados/entradas e bloqueia replay/IA por projeto/sessão com aviso. Cena em fontes/Qt idênticos, próprio EXE checkpoint/reopen. F11.03 rotas autônomas/demais ferramentas, provedores/voz/física e objetivo completo abertos.")
    if (ROOT/ASSISTANT_ACTIONS_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{ASSISTANT_ACTIONS}`;28 focados e cena autônoma de trim/reordenação, fonte/Qt iguais e próprio EXE checkpoint/reopen. F11.03 técnico entregue nas13 ações revisáveis com histórico/Undo/Redo coerentes nos dois modos. Outros contratos de ferramentas/jobs/provedores, voz/física e objetivo completo continuam abertos.")
    if (ROOT/TRANSITION_CAPTION_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{TRANSITION_CAPTION}`;26 focados, três estados de preview/export e quatro formatos reimportados. F06.04/F09.01/F09.02 técnicos entregues; histórico de estilos/travas, fonte/hard lines/área segura e duração efetiva reconciliados; caches20/27. Cena em fontes/Qt iguais, próprio EXE checkpoint/reopen. HDR/tracking/voz/física e objetivo completo abertos.")
    if (ROOT/COLOR_WORKFLOW_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{COLOR_WORKFLOW}`;34 focados e quatro estados de corSDR/preview/export/RGB/PCM/planosYUV. F07.01/F07.04 técnicos entregues: controles avançados/EV/LUT/referência/cópia/reset/histórico, caches21/28. Cena em fontes/Qt iguais, próprio EXE checkpoint e dois projetos reabertos. HDR/scopes/tracking/voz/física e objetivo completo continuam abertos.")
    if (ROOT/VIDEO_SCOPES_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{VIDEO_SCOPES}`;24 focados e cena privada de scopes reais/PTS/YUV independente com dois estados e export480p. Fontes/runtime iguais ao pacote, próprio EXE checkpoint/reopen. F07.03 parcial: SDR nominal e HDR codificado, sem nits/transformação HDR/monitor. Gerenciamento HDR, tracking, voz e objetivo completo continuam abertos.")
    if (ROOT/HDR_PIPELINE_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{HDR_PIPELINE}`;23 focados, pipeline por fonte antes de efeitos/8bits, fontes PQ+SDR, referências neutras PQ/HLG/BT.1886 e antes/depois conservando conversão. Cena em fontes/runtime iguais, próprio EXE checkpoint/reopen. F07.02/F07.03 parciais; saída deste modo é SDR, HDR nativo/DV/gamut/alfa/aninhamento/monitor/voz e objetivo completo abertos.")
    if (ROOT/HDR_NITS_RECEIPT).is_file():
        doc.append(f"- Atualização instalada mais recente: `{HDR_NITS}`;22 focados, scopes HDR representados em nits, PQ absoluto/HLG referência1000nits, metadados e primárias confirmados separados da matriz. Três fontes/referências independentes, erro≤0,017nit, seis gráficos e limpezaHDR→SDR; cena em fontes/runtime iguais e próprio EXE checkpoint/reopen. F07.03/P218 técnicos entregues. Não aprova medição física, HDR nativo/F07.02, voz ou editor completo.")
    if (ROOT/EXPORT_SAFETY_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{EXPORT_SAFETY}`;10 focados, capacidade no destino antes da fila/ao iniciar, publicação atômica sem sobrescrever arquivo concorrente, falhas e cancelamento reais/limpeza próprios. Compilação/Ruff/bundle e EXE checkpoint/export480p/decode. F13.04 parcial por matriz completa de fila/demais rotas; não aprova editor completo nem voz.")
    if (ROOT/SELECTION_EXPORT_RECEIPT).is_file():
        doc.append(f"- Atualização instalada mais recente: `{SELECTION_EXPORT}`;nove focados, seleção no diálogo/fila normal com IDs capturados e opções, intervalos/imagem/áudio medidos, In/Out no relógio original. Compilação/Ruff/bundle e próprio EXE checkpoint480p/decode; controles em QML congelado. F13.01 parcial por matriz completa de opções/legendas/áudio/composição; editor completo/voz permanecem abertos.")
    if (ROOT/CAPTION_DELIVERY_RECEIPT).is_file():
        doc.append(f"- Executável vigente após os lotes acima: `{CAPTION_DELIVERY}`;15 focados, queimada/separada/nenhuma em mídia real com relógio composto/transições/seleção/In-Out/aninhada2×, publicação segura e avisos. Compilação/Ruff/bundle e próprio EXE checkpoint480p/decode; controles em QML congelado. F09.04 técnico entregue. Não aprova corpus inteiro/matriz aninhada completa, apresentação física, voz ou editor completo.")
    if (ROOT/SMART_EXPORT_RECEIPT).is_file():
        doc.append(f"- Atualização instalada mais recente: `{SMART_EXPORT}`;14 focados, reutilização final sem perdas validada contra render integral RGB/PCM/tags, corrupção, mudança de fonte além de tamanho/data, cancelamento/quota0/áudio curto. Compilação/Ruff/bundle e próprio EXE checkpoint480p/decode; controles em QML congelado. F13.05 técnico entregue no escopo compatível e explícito. Demais pedidos seguem integral; sem corpus/desempenho/física/voz/editor completo por inferência.")
    if (ROOT/EXPORT_WORKFLOW_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{EXPORT_WORKFLOW}`;20 focados, resumo readonly/áudio efetivo, CPU1080/4K/cortes/PCM, MP4/MKV/MOV, filaFIFO/cancelamento/I-O/retry e sondagemNVENC real assíncrona. Retry mostra pedido capturado e probe cria/registra sob lock da coleta. Compilação/Ruff/bundle e próprio EXE checkpoint480p/decode; controles em QML congelado. F13.01/F13.02/F13.04 técnicos entregues, F13.03 parcial: NVENC não carrega nvcuda.dll aqui, sem saídaNVENC atual aprovada nem drivers alterados. Editor completo/voz continuam abertos.")
    if (ROOT/PROCESS_RECOVERY_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{PROCESS_RECOVERY}`;14 focados, criação/registro atômicos em workers existentes, recusa de lançamento tardio e limpeza se registro falha. Compilação/Ruff/bundle e próprio EXE checkpoint480p/decode. F15.01/F15.02 continuam parciais; estado confirmado preservado após matar árvore privada do EXE durante export; morte dentro do save/gesto não confirmado/limpeza automática de descendentes e matriz inteira de salvamento não aprovados. Voz somente protocolo sintético privado, sem qualidade nova nem tela/áudio/suíte ampla.")
    if (ROOT/PERSISTENCE_RECEIPT).is_file():
        doc.append(f"- Reconciliação posterior no mesmo EXE: `{PERSISTENCE}`;F15.01/F15.02 técnicos entregues com autosave de alterações confirmadas, encerramento forçado durante export/reabertura exata e três casos privados ENOSPC/EACCES/JSON inválido, último estado/retry/histórico/mídia preservados. Pacote14focados idêntico reutilizado sem recompilar; sem morte dentro da escrita/falha elétrica/coleta automática de descendentes/corpus/física/voz/editor completo.")
    if (ROOT/PROVIDER_READINESS_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{PROVIDER_READINESS}`;F11.02 técnico entregue,17focados e HTTP privado dos quatro protocolos, verificação explícita JSON sem mídia/projeto, cache contextual e estados de catálogo/inventário/resposta. Resultado obsoleto/ABA/lista no mesmo índice recusados; pacote próprio/checkpoint480p/decode. Não inferência/qualidade real de provedores nem capacidades de mídia por suposição. Sem tela/áudio/suíte ampla e objetivo completo ativo.")
    if (ROOT/AI_JOBS_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{AI_JOBS}`;F11.05 técnico entregue,29focados, ativos/páginas/erro, repetição tipada de dez kinds/elo único/cercas e proposta revisável. Autônomo tem job/histórico/cancelamento/relato correto de commit e reversão; pedido selado e aviso de dados textuais, payload sem mídia original observado. Export real de retry e próprio EXE checkpoint480p/decode. Sem motores/qualidade neural/nuvem real novos, física, corpus ou editor completo.")
    if (ROOT/VOICE_PUBLICATION_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{VOICE_PUBLICATION}`;19focados e WAV/FFmpeg reais com provider sintético, cancelamento/publicação coerentes, revisão/limpeza/hash e normalização owned. Sondagem real isolada não carregou modelos e confirmou CUDA indisponível/nenhuma SAPI PT-BR; aba/preflight recusam prontidão falsa. F11.06 parcial, V02.03 histórico e P396 aberto; não voz neural/qualidade/causa de driver/editor completo aprovados. Próprio EXE checkpoint480p/decode, sem tela/mic/som/suíte ampla.")
    if (ROOT/MOTION_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{MOTION}`;9focados/621fontes/pacote próprio, LK/RANSAC/cache/cancelamento, No Motion/suavização/Auto Scale/teto/histórico. Componente QML do próprio EXE e3MP4s480p/60quadros/2s/660Hz/.25/decode, oráculo independente de imagem/cantos e reabertura. F06.05 parcial por rolling shutter/limites amplos; CFR30fps/sampler8bits após cor. Negativos de QObject derivado, JSON quebrado e pixels de encode conservados; sem física/voz nova/corpus/editor completo.")
    if (ROOT/ROLLING_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{ROLLING}`;7focados/624fontes/pacote próprios, readout0–33,333ms/quatrodireções e correção por linha/coluna a partir de poses medidos. Próprio EXE/QML/4MP4s480p/30quadros/1s/770Hz/.25/decode e reabertura demonstram leitura0-metade-completa e pan preservado. P233/P238 técnicos; P239/F06.05 parciais por corpus/modelo amplo. Sem alegar solução geral de wobble rápido/oclusão, tela/voz nova/corpus/editor completo.")
    if (ROOT/MESH_WARP_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{MESH_WARP}`;P231 técnico,9focados/629fontes/pacote próprio, malha3×3/triângulos/pontos X-Y/alfa/histórico/travas/draft/cópia-limpeza. Próprio EXE/QML9pontos/5MP4s480p/60quadros/2s/660Hz/.25/decode e reabertura, referência OpenCV e preview/export. Ramos de overlay alinhados para Warp; negativos R1/R2 preservados. Sem nós animados/spline/dobra3D/gesto físico/voz nova/corpus/editor completo aprovados.")
    if (ROOT/TIMELINE_HAND_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{TIMELINE_HAND}`;P326 técnico,7focados/631fontes/pacote próprio, pan central/Mão-H/limites/Escape/projeto novo sem mudar arquivo/histórico/seleção/playhead. Toolbar/menu/paleta/remapeamento/foco desta ação e drag antigo conferidos na janela EXE offscreen, além de checkpoint480p/decode. Sem mouse físico/Windows/DPI/touch, todosF14, voz ou editor completo aprovados; negativo de QA preservado.")
    if (ROOT/PIXEL_VIEWPORT_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{PIXEL_VIEWPORT}`;P237 técnico,8focados/634fontes/pacote próprio, pixels100/200 porDPR, pan/centro/limites/posição/SAR/rotação e toolbar com foco. Próprio EXE escalasQt1/1.5/2 e checkpoint480p/decode; não Windows/DPI/gesto/cor físicos, voz ou editor completo. Quadro é o da prévia/proxy atual, sem recuperar resolução original.")
    if (ROOT/MASK_TRACKING_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{MASK_TRACKING}`;P69 avançou para parcial: alvo real/correções/QML/relógio da fonte/preview/export/undo/redo/reabertura,10focados/639fontes/pacote e7MP4 reais. Reparo do decode recortado exige reanálise do legado>0 sem apagá-lo; caches23/30. Tracking backward no playhead/mattes intermediários optical flow continuam abertos. Não editor completo ou voz aprovados.")
    if (ROOT/MASK_ANCHOR_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{MASK_ANCHOR}`;P69 técnico fechado: referência playhead/both-directions por imagem, cache/retry, alfa no mesmo interpolador com textura,8focados/641fontes/pacote/10MP4+2FFV1/FFT/decode/histórico/reabertura. Referência independente de alfa por pixel; limites/negativos explícitos, sem todaF06.05/físico/voz/editor completo aprovados.")
    if (ROOT/REGIONAL_PREVIEW_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{REGIONAL_PREVIEW}`;P365 técnico entregue: prévia só In/Out, relógio global/local, transportes limitados, cache inteiro da janela/export íntegro,6focados/643fontes/próprio EXE/6MP4/xfade/FFT/decode. Prefixo pode ser processado e cache intermediário regional fica desabilitado; P357/P366/físico/voz/editor completo abertos.")
    if (ROOT/INTERPOLATION_CACHE_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{INTERPOLATION_CACHE}`;P357/P366 técnicos: hash de recursos/publicação transacional/cache de pixels interpolados e Smart contra render integral.8focados/646fontes/próprio EXE13MP4/referência espelhada/RGB/PCM/FFT/decode/checkpoint. Fonte com mesmo tamanho/data invalida; cache não é vetor independente nem monitoramento contínuo. Sem físico/corpus/voz/editor completo aprovados.")
    if (ROOT/SEQUENCE_COPY_RECEIPT).is_file():
        doc.append(f"- Executável atual após os lotes acima: `{SEQUENCE_COPY}`;F10.01 técnico entregue: duplicação QML/descritor completo/contexto de sequência/preservação de ajustes e propagação pública da filha até prévia/export/Programa,9focados/648fontes/próprio EXE7MP4/RGB/PCM/FFT/decode/checkpoint. F04.06/mapped cruzando zero/matriz restante/física/voz/editor completo abertos.")
    if (ROOT/SAFE_FLATTEN_RECEIPT).is_file():
        doc.append(f"- Executavel atual apos os lotes acima: `{SAFE_FLATTEN}`. Recusa nao destrutiva comprovada no proprio EXE; mapa de render interno aprovado em3casos, mas vistas/gestos mapped publicos ainda pendentes.6focados/649fontes; F04.06 e editor completo continuam abertos.")
    doc.append(f"- Matriz de origem desta lista: `docs/reports/MATRIZ-ACEITE-PVS-VOICE-2026-10-10.json` "
               f"(SHA-256 `{hashlib.sha256(bruto).hexdigest()}`).")
    doc.append("")
    doc.append("## 2. Estados")
    doc.append("")
    doc.append("| Estado | Significado |")
    doc.append("|---|---|")
    for nome, descricao in ESTADOS.items():
        doc.append(f"| {nome} | {descricao} |")
    doc.append("")
    doc.append("### Resumo")
    doc.append("")
    doc.append("| Estado | Critérios |")
    doc.append("|---|---|")
    for nome in ESTADOS:
        if contagem.get(nome):
            doc.append(f"| {nome} | {contagem[nome]} |")
    doc.append(f"| **total** | **{len(linhas)}** |")
    doc.append("")
    doc.append("## 3. Fluxos F01–F15")
    doc.append("")
    for numero in range(1, 16):
        fluxo = f"F{numero:02d}"
        if any(linha.get("flow") == fluxo for linha in linhas):
            doc.append(bloco(fluxo, lambda linha, f=fluxo: linha.get("flow") == f))
    doc.append("## 4. Pendências originais (52 IDs)")
    doc.append("")
    doc.append(bloco("IDs originais", lambda linha: linha.get("kind") == "original_pending_item"))
    doc.append("## 5. Voz (V01–V09)")
    doc.append("")
    doc.append(bloco("Subcritérios de voz", lambda linha: linha.get("kind") == "voice_subcriterion"))
    doc.append("## 6. Lacunas reais remanescentes")
    doc.append("")
    doc.append("Esta é a única fonte de trabalho em aberto. Duas partes: o que falta de forma específica e o que ainda "
               "não foi reconciliado, agrupado por fluxo.")
    doc.append("")
    doc.append("### 6.1. Faltas específicas")
    doc.append("")
    doc.append("| ID | Falta | Responsável |")
    doc.append("|---|---|---|")
    for linha in linhas:
        if linha["lacuna"] and linha["estado"] != "entregue":
            doc.append(f"| {linha['id']} | {linha['lacuna']} | {RESPONSAVEL.get(linha['id'], 'implementação')} |")
    doc.append("")
    doc.append("### 6.2. Critérios sem reconciliação própria")
    doc.append("")
    doc.append("Cada linha reúne os critérios que a entrega de 16/10 não tocou. Eles não são uma lista de defeitos: "
               "são critérios do contrato ainda sem aceite na revisão vigente. A coluna final aponta onde conferir.")
    doc.append("")
    doc.append("| IDs | Quantidade | Onde conferir |")
    doc.append("|---|---|---|")
    grupos = {}
    for linha in linhas:
        if linha["lacuna"] or linha["estado"] in ("entregue", "adiado"):
            continue
        chave = linha["flow"] or ("voz" if linha["kind"] == "voice_subcriterion" else "ids originais")
        grupos.setdefault(chave, []).append(linha)
    for chave in sorted(grupos):
        itens = grupos[chave]
        identificadores_grupo = ", ".join(item["id"] for item in itens)
        modulos = sorted({m for item in itens for m in item["modulos_para_conferir"].split(";") if m.strip()})
        testes = sorted({t for item in itens for t in item["testes_para_conferir"].split(";") if t.strip()})
        onde = f"módulos: {', '.join(modulos[:6])}<br>testes: {', '.join(testes[:6])}" if modulos or testes else "—"
        doc.append(f"| {identificadores_grupo} | {len(itens)} | {onde} |")
    doc.append("")
    doc.append("Itens em «entregue parcial» que faltam medição pontual estão na coluna «Lacuna restante» das tabelas acima.")
    doc.append("")
    doc.append("## 7. Regra de manutenção")
    doc.append("")
    doc.append("1. Este arquivo é a fonte de estado do contrato; a matriz de 10/10 e o plano de 01/10 são recibos.")
    doc.append("2. Um critério só sai de «pendente» com prova objetiva no repositório (recibo de execução ou teste que falhe sem a mudança).")
    doc.append("3. Aprovação humana de voz, microfone e interface Windows não é substituída por teste automático.")
    doc.append("4. O mapa de reconciliação vive em `tools/consolidar_conclusao.py`; rode `python tools/consolidar_conclusao.py` para regerar esta lista.")
    doc.append("5. O gerador recusa evidência que não existe no disco e recusa referência herdada da linha anterior; "
               "corrigir a lista é corrigir o gerador.")
    doc.append("6. L1 (trim), L2 (Auto Reframe) e L3 (painéis/layouts) foram entregues tecnicamente, com seus próprios limites e recibos. "
               "Não iniciar outro lote ou repetir suítes por pendências históricas; usar esta lista e o pedido humano seguinte. "
               "A busca semântica local não implicou integrar TypeSafe ao produto.")
    doc.append("")
    if OPERATIONAL_RELEASE:
        doc.insert(2, "Entrega operacional mais recente: [cortes em sobreposições/transições de02/11](ENTREGA-CORTES-SOBREPOSICOES-2026-11-02.md). Fontes independentes, mixer/legendas na raiz e undo/redo; F04.06 e editor completo permanecem parciais/abertos.\n")
    saida.write_text("\n".join(doc), encoding="utf-8")

    json_saida.write_text(json.dumps({
        "operational_release": OPERATIONAL_RELEASE,
        "recorded_utc": REVISAO,
        "source_matrix": str(HISTORICO),
        "source_matrix_sha256": hashlib.sha256(bruto).hexdigest(),
        "row_count": len(linhas),
        "states": contagem,
        "legend": ESTADOS,
        "rows": linhas,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{saida.relative_to(ROOT)}: {len(linhas)} criterios, {contagem}")
    print(f"{json_saida.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
