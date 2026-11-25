# Seleção múltipla atômica — 05/10/2026

Estado: **private_multiselection_gates_passed**. Revisão privada `source_multi_atomic_v1_20261005`, 421 fontes congelados. Raiz e EXE principal preservados; nenhuma promoção ou declaração de editor completo.

## Problema reproduzido

Na cópia sem alteração de produto, quatro cenários reais em QML offscreen falharam: excluir/dividir vários pares, com o áudio do segundo bloqueado por clipe ou faixa. O comando retornava false depois de alterar o primeiro par; bytes/revisão, histórico (+1) e seleção já tinham mudado. [Diagnóstico e resultados preservados](reports/MULTISELECAO-BASELINE-ESTADO-2026-10-05.json).

## Correção e contrato

O núcleo resolve os alvos lógicos no modelo inicial, valida revisão e executa as mutações em um projeto carregado sob o mesmo lock. Somente depois de todos os alvos válidos grava uma vez. Dividir pares mantém identidades distintas das caudas e os mesmos intervalos em vídeo/áudio; membros repetidos são deduplicados. Os comandos de excluir seleção/dividir tudo usam uma entrada de histórico. As rotas individuais reaproveitam a mesma lógica; clipes legados também respeitam bloqueio da faixa.

Falha de parceiro, limite de mídia/capacidade, alvo inexistente, revisão obsoleta, relação danificada ou substituição do arquivo não deixa edição parcial. No cenário de disco exercitado, bytes e pilha de redo permanecem íntegros. Nenhum segundo histórico nem gravação direta da UI foi introduzido.

## Evidências da revisão

| Gate | Estado | Casos |
|---|---|---|
| compile | passed | — |
| focused | passed | 37 |
| directed | passed | 127 |
| affected | passed | 912 |
| integral | passed | 3082 |
| build | built | — |
| bundle | passed | — |
| cli | passed | — |

[Checkpoint e relatórios exatos](reports/CHECKPOINT-MULTISELECAO-NOITE-2026-10-05.json). Compilação: 381 Python; Ruff dos cinco arquivos diferentes do baseline diagnóstico, mais verificação do QML test recém-adicionado. O direcionado preliminar não coletou testes por um caminho inexistente; seu relatório continua preservado. R2 usa o arquivo de transação/cache existente, sem modificar fontes para corrigir o runner.

QTest exerceu as recusas e os atalhos Delete/Ctrl+K, com dois pares, uma revisão/entrada, undo/redo e seleção preservada ao falhar. A mídia real após split/undo/redo tem imagem vermelha e os dois tons de 440/660 Hz uma vez, incluindo ambos os ordinais da fonte. FFprobe e decode conferiram prévia 360p/exportação 480p, 12 quadros e 1,2 s. Esse corpus curto não prova projeto longo/4K, áudio de rampas ou todos os comandos avançados.

Os dois arquivos sintéticos exercitados pela integral foram [preservados com hashes e FFprobe](reports/MULTISELECAO-V1-MIDIA-PRESERVADA-2026-10-05.json), antes da rotação dos temporários do pytest. Não são episódios convertidos nem uma nova homologação física do TV Box.

## Limites e sequência

Os gates do [reparo anterior](reports/AV-REPARO-HISTORICO-V2-NOITE-INTEGRAL-R2-ESTADO-2026-10-05.json), com 3.057 aprovados e um ignorado, pertencem a seus 419 arquivos. Não são transferidos para os 421 desta revisão. A candidata anterior permanece disponível e preservada.

QML offscreen complementa a homologação física. A UI empacotada dos novos gestos e a janela Windows não estão aprovadas. Após Esc humano, a skill [computer-use](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.31416/skills/computer-use/SKILL.md>) determina “stop issuing app input”; não foram retomadas entradas nativas.

Próximo passo: Reproduzir os caminhos legados de copiar/colar/duplicar e ampliar os comandos temporais vinculados (U01/U02); manter os gates da UI empacotada/física. Manter a [fila mestre editor + voz](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md), a [matriz-base](MATRIZ-ACEITE-PVS-VOICE-2026-10-05.md) e a janela 01:00–05:00 America/Sao_Paulo. Nenhuma instalação neural foi feita; a voz segue seu lugar na fila.
