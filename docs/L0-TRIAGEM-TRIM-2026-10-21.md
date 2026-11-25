# L0 — Triagem direcionada ao trim e às dependências (21/10/2026)

Triagem de **um** lote (trim), reaproveitando o inventário existente. Não é
auditoria global: o plano manda explicitamente não gastar dias recriando
auditoria antes do primeiro recurso.

- Fonte de estado: `docs/CONCLUSAO-CONSOLIDADA-2026-10-20.md` (166 critérios).
- Bytes analisados: revisão Git `76ecde6` + working tree (busca semântica de
  20/10 ainda não commitada).
- Baseline instalado: SHA-256 `686676000c1035579b6d1e21b3833abb6b575729390d6a605ff217d65d76cbdd`.
- Método: leitura do código, dos testes e dos artefatos; **nenhuma alteração de
  produto** nesta etapa.

## 1. Diagnóstico por critério

| ID | Critério | Diagnóstico | Módulos | Dependência | Responsável |
|----|----------|-------------|---------|-------------|-------------|
| P292 | Reverso, pausa e avanço em limites, clipes e gaps; documentar áudio reverso | **Prova ausente + lacuna de documentação.** O transporte J/K/L existe (`desktop/controllers/player_controller.py:650`, `:700`–`:734`) e o reverso de *clipe* renderiza `areverse` (`backend/editor_core/render_graph.py:1176`). Falta (a) declaração do comportamento do **áudio exportado** com `reverse=True` — o lote de 01/10 gravou "áudio ausente ou silencioso" (`docs/LOTE-TRIM-TEMPORAL-2026-10-01.md:19`) e `docs/LOTE-TRANSPORTE-JKL-2026-10-01.md:5` diz "não há reprodução reversa de áudio" (são coisas diferentes: reverso de transporte vs. reverso de clipe); (b) ensaio em sessão empacotada. | `player_controller.py`, `render_graph.py`, `docs/` | artefato de mídia **com áudio** (o ensaio de 01/10 usou mídia silenciosa) | agente (documento + FFprobe) / humano (escuta) |
| P293 | Velocidades progressivas com indicação e retorno previsível | **Implementado, prova ausente.** Progressão 1×/2×/4× e indicação em `transportLabel` (`player_controller.py:650`–`:674`, `:310`); `pauseSequence` zera a taxa (`:716`). Falta: ensaio em janela empacotada (o lote de 01/10 já anotou isso: `docs/LOTE-TRANSPORTE-JKL-2026-10-01.md:16`). | `player_controller.py` | empacotamento da candidata | agente |
| P315 | Ripple acompanha somente trilhas habilitadas e mantém vínculos A/V | **Implementado e testado no core; falta prova de janela.** `ripple_trim` respeita `useSyncLock` e `_edit_track_ids` (`backend/editor_core/timeline.py:1329`, `:1345`), recusa colisão (`RIPPLE_COLLISION`, `:1381`) e divide o clipe que cruza a borda (`:1382`); par A/V em `backend/editor_core/av_links.py:210`. Testes: `tests/test_sync_lock.py:242`, `:269`, `:288`; `tests/test_av_linked_core.py:147`. | `timeline.py`, `av_links.py` | — | agente (prova de UI) |
| P325 | Criar/mover/remover pontos de automação com snap e uma operação de undo por gesto | **Fora do lote de trim.** O critério é de *automação*: existe modo e gravação de amostras (`timeline_controller.py:3879`–`:3907`), mas não há criação/movimentação/remoção de ponto com snap. Não depende de Trim Monitor, Dynamic Trim nem JKL Trim. **Divergência de lote a registrar:** P325 foi listado em L1, mas seu conteúdo pertence ao lote de edição/integridade (L4). | `editor_core/automation.py`, `timeline_controller.py`, QML de curvas | — | agente (L4) |
| P328 | Exibir saída/entrada adjacentes e aplicar trim mostrando limites de mídia | **Ausente.** Nenhum painel com as duas bordas, saída/entrada adjacentes ou marcação de limite de mídia. O único toggle é `rippleTrimEnabled` (`timeline_controller.py:2105`), que troca o comando do mesmo gesto. O slot `trimClip` (janela de fonte, `timeline_controller.py:1322`) existe e é testado, mas **nenhum QML o chama**. | novo painel + `timeline_controller.py` | reaproveitar `trim_clip_edge`/`ripple_trim` (`timeline.py:1233`, `:1329`), `_trim_output_limits` (`:1203`) e o histórico (`edit_commands.py:862`) | agente |
| P329 | Ajustar ponto durante o transporte, com limite e histórico consistentes | **Ausente.** `commitTrim` só existe no fim do gesto (`timeline_controller.py:1298`); não há ajuste incremental ligado ao transporte. | `timeline_controller.py`, `player_controller.py` | P328 (o monitor é onde o ajuste acontece) | agente |
| P330 | J/K/L altera trim somente no modo apropriado; sair restaura transporte normal | **Ausente.** J/K/L só mexe em transporte (`player_controller.py:650`); não existe modo de trim para J/K/L, e `_reset_jkl_state` (`:641`) só é chamado por pausa/stop. | `player_controller.py`, `timeline_controller.py` | P328/P329 | agente |

### Resultado da triagem

> **Atualizado em 21/10/2026:** L1 foi executado e as três unidades
> (P328, P329, P330) estão fechadas — recibo
> `docs/L1-TRIM-AVANCADO-2026-10-21.md`. O diagnóstico abaixo continua valendo
> como registro do que era ausente antes.

- **Código ausente:** P328, P329, P330 (3 itens) — um único recurso, o
  "modo de trim", dividido em três partes.
- **Prova ausente (código existe):** P293, P315 (2 itens) — e parte de P292.
- **Fora do lote (divergência a registrar):** P325 (1 item) — é automação, não
  trim; fica em L4.
- **Documentação a produzir:** P292 (áudio reverso) — 1 item.

**Estimativa de esforço (com base no inventário, não em medição de ciclo):**
P328 ≈ 1 unidade de trabalho (painel novo + modo no controller + 1 comando na
paleta); P329 ≈ 0,5 unidade (reaproveita o monitor); P330 ≈ 0,5 unidade
(estado de modo consultado pelo player). P293/P315 ≈ 1 ensaio de janela cada.
**Não há data de conclusão confiável** até a primeira unidade rodar de ponta a
exta em janela.

## 2. Dependências técnicas descobertas

1. `trim_clip_edge` (`timeline.py:1233`) **e** `ripple_trim` (`:1329`) já
   impõem: trava de clipe/faixa, duração mínima (`MIN_CLIP_SECONDS`,
   `render_graph.py:67`), limites de fonte (`_trim_output_limits`, `:1203`),
   par A/V (`av_links.edit_pair`) e uma entrada de histórico por comando
   (`edit_commands.py:862`–`:900`). **O monitor não deve reimplementar regra de
   edição** — só mapear pixel→tempo e chamar os comandos existentes.
2. `_trim_output_limits` devolve os handles em **tempo de saída**
   (`lo` negativo, `hi` positivo) e já integra rampa, reverso e congelamento.
   É a fonte da verdade para "onde está o limite da mídia" — o monitor deve
   *mostrar* esse número, não recalculá-lo.
3. O gesto de trim na timeline já é um só (`dragBegin`/`dragTo`/`dragCommit`,
   `timeline_controller.py:1179`–`:1239`) com gravação apenas no fim do
   arrasto. O monitor deve **reusar esse gesto** para ter uma entrada de
   histórico por gesto de graça.
4. `rippleTrimEnabled` (`:2105`) é binário e global; o monitor precisa de um
   **estado de modo** próprio (aberto/fechado, clipe alvo) para o
   "entrar/sair restaura transporte e foco" exigido pelo plano.
5. Risco de A/V: `av_links.edit_pair` reescreve os dois membros. Qualquer
   comando novo do monitor precisa passar pelo par, como os existentes.

## 3. Prova reaproveitável (mesmos bytes, sem reexecutar)

| Prova | Onde | O que cobre |
|-------|------|-------------|
| Trim temporal com mídia real | `artifacts/trim_20261001/media/` (34 arquivos, 320x240) + `docs/LOTE-TRIM-TEMPORAL-2026-10-01.md` | bordas, ordem normal/reversa, undo/redo, freeze, preview/export |
| Ripple/Sync Lock | `tests/test_sync_lock.py:242`–`:320` | faixas, colisão, divisão do clipe que cruza |
| Par A/V no trim | `tests/test_av_linked_core.py:43`, `:147`, `:199` | uma entrada de histórico, offsets preservados |
| Gesto de trim na janela | `tests/test_commands_desktop.py:629` (toggle Ripple trim + alças), `:678`, `:743` | arraste real, undo, bytes intactos |
| Mapa temporal | `tests/test_temporal_map.py` | rampa, reverso, freeze, handles |

**Limite desta prova:** é de 01/10 e de bytes anteriores ao estado atual; vale
como evidência histórica do *comportamento do núcleo*, não como prova do
recurso novo. O monitor precisa de prova nova.

## 4. O que NÃO foi feito (deliberadamente)

- Nenhuma auditoria global dos 166 critérios (o plano proíbe).
- Nenhuma suíte integral, stress, corpus ou reconversão automática.
- Nenhuma alteração de código nesta etapa.
- Nenhuma prova física/auditiva: microfone, tela, monitor e escuta continuam
  com o usuário.
- Critérios V09.01/V09.02 continuam adiados e fora da fila.

## 5. Trabalho autorizado a seguir (L1)

| Unidade | Escopo | Condição de aceite | Evidência a produzir | Estado |
|---------|--------|--------------------|---------------------|--------|
| L1a (P328) | Monitor de trim com as duas bordas, saída/entrada adjacentes, limite de mídia visível, ripple/normal, entrada/saída restaurando transporte e foco | corte válido e corte **recusado** no limite da mídia; A/V, faixa travada e Sync Lock respeitados; um undo por gesto; prévia e exportação curta concordam | teste de núcleo dos limites, teste desktop do modo (entrar/sair, recusa, histórico), QML compila, Slots declarados | **fechada** — `docs/L1-TRIM-AVANCADO-2026-10-21.md` |
| L1b (P329) | Ajuste do ponto durante o transporte | ajuste aplica no limite, histórico coerente, sair do modo devolve o transporte | teste do gesto dinâmico + ensaio de janela | **fechada** — mesma entrega |
| L1c (P330) | J/K/L só no modo de trim; sair restaura transporte normal | J/K/L não mexe em trim fora do modo; dentro do modo mexe; saída restaura | teste do player + ensaio de janela | **fechada** — mesma entrega |

Ordem mantida: **P328 → P329 → P330**. Cada unidade fechou com prova própria e
reconciliação do estado pelo gerador (`python tools/consolidar_conclusao.py`),
promovendo apenas o que a prova mostra.

### O que L1 deixou aberto (e para quem)

| Item | O que falta | Responsável |
|------|-------------|-------------|
| Concordância prévia ↔ exportação de um corte feito no monitor | ensaio de candidato com mídia real | agente (L8) |
| Acoplamento do trim dinâmico com o transporte real (composição de prévia) | ensaio de candidato | agente (L8) |
| Percepção (nitidez da banda, leitura das marcas) | aceite humano | usuário (L9) |
| P292 (áudio reverso documentado), P293 (velocidades progressivas), P315 (ripple/Sync Lock em janela) | prova de janela | agente (L4/L5) |
| P325 (pontos de automação com snap) | não é trim: automação | agente (L4) |

