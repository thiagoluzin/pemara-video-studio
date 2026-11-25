# Slip — rota desktop e comando de histórico (05/10/2026)

Estado: **private_desktop_route_gates** — a rota desktop existe e tem provas próprias de foco, histórico, cache/player e mídia. **Integral, build, bundle, CLI e homologação física continuam pendentes**, portanto a funcionalidade não está aprovada como completa nem integrada.

Revisão privada: `D:\Pemara_editor\artifacts\composicao_herdada_20261001\source_slip_desktop_action_v1_20261005` (427 fontes + 1 binário de runtime).
Manifest: [SLIP-DESKTOP-ACTION-FONTES-ESTADO-2026-10-05.json](reports/SLIP-DESKTOP-ACTION-FONTES-ESTADO-2026-10-05.json) — sha256 agregado `3b75ede988ca02da0b61e4a7c783261388bf3902456077783790aa7512abef1f`.
Base: o reparo parcial do núcleo (`source_slip_core_repair_draft_20261005`, 425 fontes), copiado byte a byte antes de qualquer edição. O último pacote com gates privados completos continua sendo o clipboard V2 — **a aprovação não foi transferida**.

## O que faltava e foi feito

O [roteiro U01/U02](ROTEIRO-COMANDOS-VINCULADOS-U01-U02-2026-10-05.md) registrou a lacuna: `slip_clip` existia no núcleo, no endpoint HTTP e na ferramenta do copiloto, mas **não havia comando nomeado, slot, diálogo nem entrada na paleta**. Foi implementado:

| Arquivo | Mudança |
|---|---|
| `backend/editor_core/edit_commands.py` | `SlipClipCommand`: um comando nomeado que chama `slip_clip` com a revisão fornecida. Sem laço por membro — o núcleo já grava o par inteiro sob um `_save_project`, então a operação é UMA entrada de histórico. |
| `desktop/controllers/timeline_controller.py` | `slipRefusalReason()` (motivo de indisponibilidade para a paleta) e `slipSelected(delta, alvoEsperado)`. O alvo é **lógico**: um par A/V conta como um trecho. Recusa vários alvos, clipe/faixa travados, delta não finito, nulo ou fora de ±86400 s. |
| `desktop/qml/SlipDialog.qml` | Diálogo do delta, em **segundos da fonte** (aceita vírgula ou ponto, positivo ou negativo). |
| `desktop/qml/Main.qml` | `timeline.slip` na paleta e no `executeCommand`, diálogo na guarda `dialogoAberto` e no `commandReason`. |
| `backend/editor_core/shortcuts_store.py` | `timeline.slip` no catálogo **sem atalho padrão**, para não tomar uma combinação do usuário. |
| `tests/test_slip_desktop.py` | 17 casos na janela QML real (offscreen). |

Decisões de contrato, todas vindas da leitura registrada no roteiro:

- o delta **não passa por `_quantize`**: aquele arredondamento usa o relógio da timeline, e o Slip desloca a janela da *mídia*. Um gesto por quadro de fonte exigiria o contrato de FPS/PTS e VFR, que ainda não existe;
- o alvo é capturado quando o diálogo abre. Se a seleção, o projeto ou a sequência mudarem nesse meio-tempo, `slipSelected` recusa em vez de editar outro clipe;
- um par A/V tem de estar editável **inteiro**. Um teste de bloqueio reprovou a primeira versão de `slipRefusalReason`, que olhava só o primeiro membro: a paleta dizia "disponível" e o comando falhava depois, com a mensagem genérica do núcleo. A verificação passou a percorrer todos os membros da relação e as faixas concretas.

## Gates executados

| Gate | Estado | Evidência |
|---|---|---|
| Compilação + Ruff (4 arquivos alterados) | passed | `ruff exit 0`, `compileall exit 0` |
| Focados (QML offscreen) | passed | 17/17 em [SLIP-DESKTOP-FOCUSED-R2-2026-10-05.xml](reports/SLIP-DESKTOP-FOCUSED-R2-2026-10-05.xml) — a R1 teve 4 falhas (2 de teste, 1 de lacuna real de produto) preservadas |
| Afetados com lentos | passed | 52 módulos, 550,3 s, exit 0, sem falhas/erros |
| Mídia de cache/player | passed | [SLIP-DESKTOP-ACTION-MIDIA-ESTADO-2026-10-05.json](reports/SLIP-DESKTOP-ACTION-MIDIA-ESTADO-2026-10-05.json) |
| Integral própria | **não executada** | não cabe no estado atual do lote; ver limites |
| Build/bundle/CLI próprios | **não executados** | idem |
| UI empacotada e homologação física | **pendente** | a entrada nativa continua interrompida pelo Esc humano |

### R1 → R2: as quatro falhas e o que cada uma provou

1. `test_slip_locked_target_is_refused_by_the_palette[clip]` e `[track]` — **lacuna real de produto**, descrita acima.
2. `test_slip_by_dialog_moves_both_members_in_one_history_entry` — a expectativa de "playhead conservado em 0,6 s" estava errada para este editor: em modo `sequence`, depois de qualquer edição o player recarrega a sequência e o cursor **segue o relógio dele** (o mesmo vale para split/trim). O caso passou a exigir coerência cursor↔relógio, e a preservação do cursor ficou exigida nos caminhos de **recusa**, onde nada é editado.
3. `test_slip_refuses_a_stale_target_instead_of_editing_another_clip` — erro do próprio teste: os bytes de referência foram capturados antes de o teste acrescentar o segundo clipe.

## Prova de cache/player (o que a prova anterior não cobria)

A prova de mídia do lote anterior usava `_render_command` (render completo) e **não tocava no caminho de prévia composta**, que é o que o Programa reproduz. A prova nova usa `start_preview` com cache por trechos e aplica o Slip pelo **comando da janela** (`SlipClipCommand` via `EditCommandManager`).

A linha do tempo tem 8,2 s de propósito: `eligible()` só liga o cache de trechos a partir de 8 s, e uma primeira tentativa com 0,6 s **não exercitou o cache** — foi registrada como tentativa e refeita com o fixture correto.

| Estágio | Imagem | Áudio | Cache |
|---|---|---|---|
| antes (janela .3–8.5) | vermelho | 440 Hz | frio: 3 trechos renderizados |
| mesma revisão de novo | — | — | `wholeReused: true`, `rendered: 0` |
| depois do Slip +2 s (janela 2.3–10.5) | azul | 660 Hz | `reused: 0` — a composição antiga **não** foi servida |
| depois do undo | vermelho | 440 Hz | a chave da composição original casa de novo: `wholeReused: true` |
| export 480p final | vermelho | 440 Hz | — |

Cada estágio passou por pixels em três posições, PCM/FFT (pico esperado, harmônicos excluídos), FFprobe com contagem de quadros e decode integral sem erro. São 246 quadros / 8,2 s por arquivo. Isso prova o contrato de cache/player; **não** é corpus longo, 4K/HDR nem homologação física.

## Falta antes de considerar Slip completo

- Integral própria da revisão congelada e build/bundle/CLI correspondentes.
- UI empacotada e homologação física (dependem da autorização humana de entrada nativa já registrada).
- Os demais comandos temporais vinculados do roteiro — rate stretch, roll, slide, extend, join, nest/flatten e ações por transcrição — seguem sem contrato conjunto. Uma solução de Slip não aprova nenhum deles.
- Corpus longo/4K/HDR e o restante de F04 no fluxo inteiro.

[Checkpoint](reports/CHECKPOINT-SLIP-DESKTOP-2026-10-05.json), [plano mestre](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md), [matriz de aceite](MATRIZ-ACEITE-PVS-VOICE-2026-10-05.md), [roteiro U01/U02](ROTEIRO-COMANDOS-VINCULADOS-U01-U02-2026-10-05.md).
