# Copiar, colar e duplicar — 05/10/2026

Estado: **private_clipboard_gates_passed**. Revisão privada `source_clipboard_atomic_v2_20261005`, 424 fontes congelados. Raiz e EXE principal preservados, sem promoção.

## Revisão e correção

V1 permanece reprovada no gate afetado. V2 conserva exatamente o produto V1 e corrige o perfil por worker, a retenção da aplicação Qt, o encerramento da fixture de arrasto e o isolamento de variáveis nos testes de bootstrap. O primeiro foco V2 falhou por preview ausente na limpeza e remoção de variáveis no bootstrap; relatórios preservados. R2 corrige ambos antes do congelamento. Como conftest afeta todos os testes, afetados lentos e integral são a mesma execução completa, sem rodada duplicada.

## Defeito e correção

O baseline R2 preservado contém 9 casos, com 8 falhas e 0 erros. Foram exercitados os caminhos legados por QML offscreen: bloqueio de faixa, histórico/revisão de vários clipes, trim/velocidade/ganho/faixa concreta e atalhos. [Diagnóstico exato](reports/CLIPBOARD-BASELINE-R2-ESTADO-2026-10-05.json). A primeira execução acumulada sofreu access violation do Qt, sem XML final; [log/estado preservados](reports/CLIPBOARD-BASELINE-ESTADO-2026-10-05.json), sem contá-la como gate aprovado. R2 executa cada caso em processo novo, com bytes de produto e testes idênticos.

Colar e duplicar agora usam a transação de snapshots que já atendia os pares A/V, também para clipes legados. O controller não recria a mídia inteira nem executa um comando por clipe. A duplicação coloca o bloco selecionado após seu último término, preservando distâncias relativas; para um clipe, continua imediatamente após ele. Os snapshots vêm do projeto persistido, com as mesmas propriedades e faixas. Duplicar não modifica a área de transferência. O núcleo existente valida destinos, normaliza todas as cópias e salva uma vez; erro impede a gravação e a entrada de histórico.

## Evidências da revisão

| Gate | Estado | Casos |
|---|---|---|
| compile | passed | — |
| focused | passed | 93 |
| affected | passed | 3104 |
| integral | passed | 3104 |
| build | built | — |
| bundle | passed | — |
| cli | passed | — |

[Checkpoint e relatórios próprios](reports/CHECKPOINT-CLIPBOARD-V2-NOITE-2026-10-05.json). Os testes cobrem uma gravação/entrada, undo/redo, falha real de substituição do projeto com redo preservado, destinos inválidos, limite de capacidade e troca de projeto. QTest confere Ctrl+C/V e Ctrl+Z/Shift+Z em QML offscreen. Mídia real confere preview 360p e exportação 480p após duplicar/undo/redo: 12 quadros, 1,2 s, imagem vermelha, áudio português de 660 Hz com ganho 0,25 e ausência do tom inglês de 440 Hz. FFprobe e decode integral complementam pixels/PCM/FFT. Conferir o estado dos gates antes de tratar esses cenários como aprovados.

Quando a integral passar, preservar os dois arquivos sintéticos antes da rotação dos temporários; o [manifest de mídia](reports/CLIPBOARD-V2-MIDIA-PRESERVADA-2026-10-05.json) identifica hashes, casos e FFprobe. Esses arquivos não substituem o corpus longo/4K nem a homologação física.

## Limites e sequência

A revisão anterior de seleção múltipla conserva seus gates e candidata; eles não aprovam este novo controller. Os números de testes se sobrepõem e não medem o percentual restante do editor. Agrupamentos/composição, clipes aninhados e comandos temporais avançados ainda exigem seu aceite específico; este lote não homologa todos os modos de montagem nem o corpus longo/4K/HDR.

UI empacotada dos novos gestos e homologação física continuam pendentes. Após Esc humano, a skill [computer-use](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.31416/skills/computer-use/SKILL.md>) determina “stop issuing app input”; não foram retomadas entradas nativas. Seguir a [fila conjunta editor/voz](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md) e a janela 01:00–05:00 America/Sao_Paulo. Nenhum runtime neural ou integração Jev foi instalado neste lote.

Próximo passo: Comandos vinculados avançados e política audível de tempo (U01/U02), mantendo UI empacotada/física pendente.
