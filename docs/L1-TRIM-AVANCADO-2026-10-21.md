# L1 — Trim avançado: monitor, trim dinâmico e JKL trim (21/10/2026)

**Atualização de fechamento:** as duas provas técnicas pendentes passaram e o EXE foi instalado. Estado vigente e limites em [entrega L1](ENTREGA-TRIM-L1-2026-10-21.md). As seções abaixo preservam o registro anterior ao fechamento.

Lote **L1** do plano de execução, com as três unidades na ordem prevista:
**P328** (monitor de trim) → **P329** (trim dinâmico) → **P330** (JKL trim).

- Diagnóstico que deu origem: `docs/L0-TRIAGEM-TRIM-2026-10-21.md`.
- Bytes: revisão Git `76ecde6` + este lote (ainda **não** empacotado em EXE).
- Fonte de estado: `docs/CONCLUSAO-CONSOLIDADA-2026-10-20.md` (reconciliado
  por `python tools/consolidar_conclusao.py`).

## 1. O que foi entregue

### 1.1 Monitor de trim (P328)

Painel novo (**Monitor de trim**) que abre no trecho selecionado e mostra:

- as **duas bordas** (entrada e saída) arrastáveis;
- a **entrada adjacente** (a mídia que existe antes do In) e a **saída
  adjacente** (a mídia que existe depois do Out), com o tempo de cada uma;
- os **limites de mídia** (marcas vermelhas) — onde o arquivo acaba;
- a **prévia do arquivo** na borda em foco (entrada ou saída adjacente) e o
  quadro sob o cursor durante o arrasto;
- o botão **Ripple trim** (o mesmo toggle da timeline) e a leitura dos tempos.

Entrar e sair do modo devolve o programa: entrar pausa e guarda o playhead;
sair devolve o playhead, o estado de reprodução e o foco para a timeline.

### 1.2 Trim dinâmico (P329)

Botão **Trim dinâmico** no monitor: a borda escolhida **acompanha o
playhead** durante o transporte. O ajuste **não grava o projeto a cada
quadro** — a borda guarda o valor pendente (respeitando o limite da mídia)
e o corte é gravado **uma vez** quando o transporte para. Por isso a corrida
inteira cabe em **UMA entrada de histórico**, como um arrasto.

### 1.3 JKL trim (P330)

Botão **JKL trim** no monitor: dentro do modo, **J/K/L mexem na borda do
trecho** (J para trás, L para frente, K fecha o gesto) e **não** no
transporte. Fora do modo, J/K/L voltam a ser transporte — o teste prova que
o rótulo do transporte volta a reagir depois de sair do modo.

O passo é de **quadro** e acelera como o shuttle (1, 2 e 4 quadros) enquanto a
tecla é repetida no mesmo sentido; teclas seguidas cabem em **uma** entrada de
histórico (token de gesto), fechada por K.

## 2. Regra que o monitor NÃO reescreve

O painel **não edita**: ele mostra onde a mídia acaba e devolve o gesto para o
**mesmo comando da timeline** (`dragBegin` → `dragTo`/`trimMonitorDragTo` →
`dragCommit` → `commitTrim`). Por isso valem, sem código duplicado:

- trava de clipe e de faixa;
- par A/V (o núcleo reescreve os dois membros);
- Sync Lock no ripple trim;
- duração mínima (`MIN_CLIP_SECONDS`);
- limite de fonte (o corte é **limitado** no modo normal e **recusado** no
  ripple);
- uma entrada de histórico por gesto.

Os **limites** vêm do núcleo: `TimelineMixin.trim_limits()`
(`backend/editor_core/timeline.py`) devolve a janela atual, os handles em
tempo de saída e o instante (na timeline) em que cada borda bate na mídia.
O painel mostra esses números; não recalcula nada. Se o painel recalcasse,
haveria duas regras para a mesma coisa e uma delas envelheceria.

## 3. Módulos

| Arquivo | O que entrou |
|---|---|
| `backend/editor_core/timeline.py` | `trim_limits()` — leitura pura dos limites de um clipe |
| `desktop/controllers/timeline_controller.py` | modo do monitor, trim dinâmico e JKL trim (slots, propriedades e o estado) |
| `desktop/qml/TrimMonitor.qml` | o painel (novo) |
| `desktop/qml/Main.qml` | aba "Trim", abertura/fechamento com restauração de transporte e foco, comando na paleta, roteamento de J/K/L |
| `backend/editor_core/shortcuts_store.py` | ação `timeline.trim_monitor` (atalho `T`) |
| `tools/janela_smoke.py` | abertura da janela real (offscreen) com leitura do log de QML (novo) |

Dois detalhes que valeram decisão:

1. **O íman é medido em pixels.** A tolerância da timeline (em segundos)
   engolia qualquer movimento na banda do monitor, que é bem mais ampliada: a
   borda voltava para o clipe vizinho a cada movimento do mouse. O monitor
   publica a escala dele (`setTrimMonitorScale`) e o arrasto usa essa escala
   (`trimMonitorDragTo`).
2. **O trim dinâmico não escreve a cada quadro.** Gravar a cada tique do
   playhead seriam ~30 gravações de projeto por segundo. O valor fica
   *pendente* e vira um comando só no fim do transporte; a borda também só
   corre para frente, para o corte não oscilar.

## 4. Prova

| Teste | O que prova | Resultado |
|---|---|---|
| `tests/test_trim_limits.py` (5 casos) | os limites do núcleo: arquivo inteiro, handle depois de aparar, velocidade 2×, trecho de texto (sem mídia), clipe inexistente | 5/5 |
| `tests/test_trim_monitor.py` (15 casos) | o caminho real na janela QML (offscreen): recusas (sem seleção, sem mídia, clipe travado, faixa travada); abertura com as duas bordas e as marcas de limite; arrasto que apura de verdade com **uma** entrada de histórico e undo; corte **limitado/recusado** no limite da mídia; prévia da entrada/saída adjacente; par A/V apurado inteiro; trim dinâmico seguindo o playhead, parando no limite e gravando uma vez; J/K/L mexendo na borda só no modo e o transporte voltando; saída devolvendo transporte e foco | 15/15 |
| `tests/test_commands_desktop.py` | janela, paleta e atalhos (regressão) | 51/51 |
| `tests/test_timeline_edicao.py`, `test_sync_lock.py`, `test_timeline.py`, `test_trim_ops.py`, `test_av_linked_core.py`, `test_av_linked_qml.py`, `test_slip_desktop.py`, `test_temporal_edit_desktop.py` | regressão de trim, ripple, par A/V, slip e edição temporal | verdes |
| `tests/test_nested_render.py::test_normal_trim_gesture_ramp_reverse_and_freeze_real_media` | o caminho trim → prévia → exportação com mídia real, **nos bytes de hoje** | verde |
| `tools/janela_smoke.py` | a janela real abre e fecha sem nenhum aviso de QML (`avisos_de_qml=0`) | verde |
| `tests/test_grade_controller.py::test_qml_painel_compila` | `TrimMonitor.qml` compila | verde |

Falha **pré-existente** (não é deste lote): com a árvore limpa em `76ecde6`,
`tests/test_media_library_qml.py::test_minimum_window_keeps_library_list_and_organization_controls_accessible`
falha (a lista da biblioteca mede 68 px onde o teste exige 80 px na janela
mínima). Registrado aqui para não ser confundido com este lote.

## 5. Limites conhecidos (honestos)

1. **Não há prova física**: ninguém arrastou a borda com o mouse numa tela
   real. Os testes arrastam e digitam de verdade na cena QML offscreen, mas a
   percepção (nitidez da banda, leitura das marcas) é aceite humano (L9).
2. **A concordência entre prévia e exportação de um corte feito *no monitor***
   não foi ensaiada como tal. O corte do monitor passa pelo mesmo comando do
   corte da timeline, e esse caminho foi revalidado com mídia real nos bytes
   de hoje (a linha da tabela acima); a prova específica do monitor fica
   para o ensaio de candidato.
3. **O acoplamento do trim dinâmico com o transporte real** (composição de
   prévia em reprodução) não foi ensaiado: o teste exercita o mesmo sinal de
   playhead que o transporte produz, com a prévia real fora do caminho.
4. **Trechos sem mídia não entram no monitor** (texto, legenda): o critério
   fala de limites de mídia, e a recusa é explícita, com o motivo na tela.
5. **Rampa, reverso e congelamento** são suportados pelos limites do núcleo,
   mas a banda do monitor é linear em tempo de saída: a leitura é honesta
   (mostra o offset de saída), mas não é um waveform por quadro.
6. **Empacotamento**: este lote **não** foi empacotado em EXE. A próxima
   candidata (L1/L2/L3) leva o monitor junto, com backup e hash, conforme o
   plano.

## 6. Estado do contrato

- **P328** (monitor de trim), **P329** (trim dinâmico) e **P330** (JKL trim):
  de `pendente` para `entregue` — reconciliados pelo gerador, com a evidência
  acima e sem promoção por inferência.
- **P292/P293/P315**: diagnóstico fechado em `docs/L0-TRIAGEM-TRIM-2026-10-21.md`
  (prova ausente; **não** foram promovidos nesta entrega).
- **P325**: registrado como **fora do lote de trim** (é automação; pertence a
  L4).
