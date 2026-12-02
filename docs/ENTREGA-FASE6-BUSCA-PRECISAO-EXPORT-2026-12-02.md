# Entrega técnica da Fase 6 (`F12.03`, `P127`, `P129`, `F05.01`, `F13.06` + correções) — 02/12/2026

Concluídos e validados cinco critérios técnicos remanescentes de `entregue parcial` para `entregue`, com correções reais em presets de grade e QML:

## 1. Correções de código e testes
- **`backend/editor_core/grade_graph.py` (`GRADE_PRESETS`):** adicionado `"exposure": 0.0` nos 8 presets (`neutro`, `cinema`, `vibrante`, `quente`, `frio`, `preto_e_branco`, `desbotado`, `sonho`), fechando a cobertura de `GRADE_FIELD_KEYS` e corrigindo 9 falhas preexistentes em `tests/test_grade_graph.py`.
- **`tests/test_overlay_graph.py`:** alinhada a asserção de `test_slide_animation_moves_y_and_fades` ao formato exato emitido por `overlay_graph.py` (`((t-1))/0.450000`).
- **`desktop/qml/ContentSearchPanel.qml`:** corrigido `ToolTip.visible: semantic.hovered` (eliminando `hovered` solto).

## 2. `F12.03`, `P127` e `P129` — Busca por conteúdo, origem, incerteza e corpus rotulado
- **`backend/editor_core/content_index.py`:** adicionados `RESULT_ORIGINS`, `uncertainty_metadata`, `enrich_content_row` e `content_index_status(pid)` (estado agregado e por mídia: `empty`, `ready`, `partial`, `stale`, `pending`, `unindexed`, `missing`, com detecção de alteração de bytes via `fingerprint`). Resultados de `content_row`, `content_search` (literal/semântica) e `similar_content` expõem `originKind`, `origin`, `uncertainty`, `uncertaintyLevel`, `uncertaintyLabel` e `alternatives` quando aplicáveis, sem inventar confiança para modalidades sem score.
- **`backend/editor_core/content_search_eval.py`:** módulo puro de avaliação quantitativa (`match_expected_item`, `evaluate_retrieval_corpus`, `evaluate_sound_events`) medindo `hitAt1`, `hitAtK`, `precisionAtK`, `recallAtK`, `mrr`, `assetAccuracy`, `timeAccuracy`, `originExposedRate`, `falsePositiveRate`, `precision`, `recall`, `f1`, `uncertaintyExposedRate`, `lowConfidenceFlaggedRate`, `brierScore` e `expectedCalibrationError`.
- **`desktop/controllers/content_search_controller.py` + `desktop/qml/ContentSearchPanel.qml`:** propriedades `indexStatus` / `indexSummary`, slot `refreshStatus()`, rótulo `contentIndexStatus` e exibição explícita de origem, nível de incerteza e alternativas no delegate de resultados (`contentResultOrigin_*` e `contentResultAlternatives_*`), mantendo compatibilidade com stubs mínimos em testes existentes.
- **Prova (`artifacts/provas_f12_corpus/f12_corpus.xml` — 5 passed, 0/0/0):** `tests/test_f12_content_search_corpus.py` (ciclo de vida `stale`, enriquecimento, corpus multimodal de 16+ registros/12 consultas, corpus acústico de 9 consultas com calibração e fiação QML offscreen com 0 warnings).

## 3. `F05.01` — Corpus de scrub/seek e base de tempo A/V unificada
- **Prova (`artifacts/provas_f05_01/f05_01.xml` — 9 passed, 0/0/0):** `tests/test_f05_01_scrub_seek_corpus.py` exercita `PlayerController` + `FrameOrdinalIndex` em 7 taxas (`24000/1001`, `24`, `25`, `30000/1001`, `30`, `50`, `60`), timeline complexa (corte, transição `fade`, gap preto, `speed=2.0`, legenda pós-vídeo) com referência BT.601 para `toImage()` offscreen + referência BT.709 por região, e sincronia Playhead + Vídeo + Áudio (440/880/1320 Hz via FFT PCM no mesmo timestamp).

## 4. `F13.06` — Exportação validada em player independente, FFprobe e decode de referência
- **Prova (`artifacts/provas_f13_06/f13_06.xml` — 4 passed, 0/0/0):** `tests/test_f13_06_export_independent_corpus.py` exporta timeline real com transição e legenda em 4 alvos (`mp4`, `mkv`, `mov` H.264 SDR e `mp4` HEVC 10-bit HDR10 PQ `version=3`), conferindo FFprobe independente, decode integral RGB/PCM (FFT) e reprodução/seek em `QMediaPlayer` + `QVideoSink` independente do `PlayerController`.

## 5. Regressão, consolidação e build EXE
- **Qualidade estática e regressão:** `ruff` e `py_compile` limpos; **114 passed** (0/0/0) em `test_slots_declarados.py`, `test_grade_graph.py`, `test_overlay_graph.py`, `test_content_search_semantic.py`, `test_content_index_limits.py`, `test_preview_seek_native.py`, `test_f14_commands_accessibility_qml.py` e `test_desktop_bootstrap.py::test_tooltip_nao_usa_hovered_solto`.
- **Limites honestos mantidos:** corpus rotulado curado/determinístico em ambiente controlado (não substitui corpus externo amplo de campo nem audição/tela física ou players externos de terceiros fora do Qt).
