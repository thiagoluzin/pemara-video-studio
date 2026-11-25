# Fechamento técnico de P113, V08.03 e F15.04 — 24/11/2026

Três critérios que estavam `entregue parcial` apenas por falta de prova automatizada passam a
`entregue` **no escopo técnico**. A recibo JSON em `docs/reports/` carrega os hashes dos testes e
dos JUnit; o gerador `tools/consolidar_conclusao.py` valida os arquivos antes de promover.

Não houve microfone, GPU NVIDIA, modelo neural nem audição humana — o pedido explícito foi
avançar somente em código e teste automatizado.

## P113 — sobreposição de falantes e silêncio

- `backend/editor_core/diarization_metrics.py`: medição pura por intervalos (varredura para
  sobreposição, fusão de fala, silêncio entre intervalos, pares de falantes e comparação opcional
  com referência por precisão/recall/F1).
- `backend/editor_core/content_index.py::speaker_diarization_metrics`: aplica os rótulos manuais
  de `correct_content_speaker` antes de medir e usa a janela do asset.
- `tests/test_p113_diarizacao_metricas.py`: 11 casos, incluindo três falantes simultâneos,
  linhas inválidas, janela recortada (inclusive `start` negativo e rótulos só com espaços),
  duração de asset malformada ignorada e integração com o índice. **11/11**.

## V08.03 — alinhamento A/V na conversão de voz

- `backend/editor_core/voice_conversion.py`: `av_alignment_report()` compara as coordenadas de
  fonte, o instante real de início/fim de saída (`outputEnd = outputStart + duracao`), `volume: None`
  tratado como padrão `1.0`, detecção de vínculos A/V órfãos (`missing_video` / `missing_audio`)
  e os campos temporais (velocidade, rampa, transição, volume) de cada par vídeo/voz convertida;
  `voice_conversion_alignment()` expõe o relatório pelo suite. O par também identifica o `assetId` da voz.
- `tests/test_v08_03_alinhamento_av.py`: cenário com vídeo, música, efeito e voz convertida,
  três faixas de áudio e `programLaneContext.timeMap`. O filtro de áudio real roda no FFmpeg e
  mede início e fim do PCM (inclusive com retime `speed=2.0`); outros casos induzem drift e
  vínculo órfão para provar detecção. **7/7**.
- Correção de teste necessária: IDs sintéticos curtos (`video1`, `musica1`, `efeito1`) eram
  recusados por `_safe_id()` (`[A-Za-z0-9_-]{8,80}`).

## F15.04 — migração de preferências

- `backend/config.py`: `schema_version` legado como texto (`"1.0"`), float ou inválido é
  normalizado sem derrubar o boot; seções `ai`/`media`/`ui` com tipo errado caem no default;
  números legados serializados como texto são convertidos ao tipo atual e booleanos/NaN/inf não entram;
  campos textuais não-string são higienizados em `_normalize_config()` (chamado em `load_config()` e
  `update_config()`) evitando falha em `public_dict()`.
- `tests/test_f15_04_migracao_preferencias.py`: matriz de 30 casos cobrindo o `config.json` da
  baseline (sem `ui`/`think`), versões em texto, booleanos em campos numéricos, campos textuais inválidos
  sem quebrar `public_dict()`, `update_config()`, seções corrompidas, chaves de outras versões,
  variável de ambiente, e o `desktop_layout.json` do release 16/10 (só geometria) promovido ao
  formato atual com painéis/layouts/ui/flags, workspaces booleanos legados e idempotência. **30/30**.

## Validação

- 48 focados: 0 falhas, 0 erros, 0 skips (`11 P113 + 7 V08.03 + 30 F15.04`).
- 88 focados de regressão (`test_media_relink.py`, `test_sequences.py`, sobreposição, DPI e slots): 0 falhas.
- Correção de QML `ToolTip.visible`: `tests/test_desktop_bootstrap.py::test_tooltip_nao_usa_hovered_solto` aprovado (`1 passed`), `test_context_menus_qml.py` (`5 passed` isolado) e `test_f14_commands_accessibility_qml.py` (`3 passed`).
- `ruff check` e `py_compile` nos arquivos alterados: limpo (`All checks passed!`).

## Fora de escopo

`F04.06` (Flatten mapped público) e `F07.02` (HDR nativo/gamut amplo) não foram avançados: são
lotes pesados e o pedido não fixou critério de aceite para eles. Diarização e voz seguem sem
aceite perceptivo/auditivo humano — a promoção é estritamente técnica.
