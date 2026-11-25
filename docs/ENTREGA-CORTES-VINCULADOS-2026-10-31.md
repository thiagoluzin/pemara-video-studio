# Entrega técnica — cortes e ajustes vinculados

EXE instalado `ae0de4a1a5bb91e50b7dc81d058e6c9822a848aa69792f81d33f2e13965a8c65`, 206021121 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-cortes`. Backup `D:\Pemara_editor\artifacts\release_cut-workflow-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-CORTES-VINCULADOS-2026-10-31.json`.

## Correção

O comando S/Dividir seleção cortava somente o primário. A reprodução também mostrou sucesso parcial quando o segundo alvo selecionado estava bloqueado por clipe ou faixa. Agora a interface reúne todos os alvos selecionados que cruzam o playhead, elimina duplicação de alvos A/V e chama o comando de lote atômico existente. Um alvo inválido/travado recusa a operação inteira, sem gravar ou criar histórico. A seleção é limpa após sucesso e restaurada pelo undo. O rótulo do catálogo passou ao plural, mantendo a tecla S.

Alvos selecionados que não cruzam o ponto permanecem intactos; um primário fora do ponto não esconde os demais selecionados. Corte exatamente na borda, seleção sem interseção e trechos menores que o mínimo continuam recusados sem escrita. Não houve alteração do mínimo de duração nem da regra de handles.

## Provas mínimas

25 focados finais, zero falhas/erros/skips, 15.06 s, nos 535 arquivos congelados. Abrangem corte de duas faixas, atomicidade/revisão/histórico/seleção, bloqueio secundário por clipe/faixa, primário fora do ponto, bordas e duração mínima, atalho S, travas do parceiro em seis operações, travas do áudio do vizinho de roll/slide, e diálogos QML de roll/slide/slip. Compilação/Ruff e bundle CodeType/QML/JS exatos.

A jornada do próprio EXE gerou fonte com quatro cores e dois áudios, escolheu o português a:1 e ganho .25, e montou três pares A/V. Executou nove ajustes: split, trim de saída, trim de entrada, ripple trim, roll, slip, slide, exclusão normal e ripple delete. Cada ajuste teve uma revisão/entrada, validação de relação e undo/redo com modelo exato; alguns foram desfeitos para o cenário seguinte. O estado final reabriu idêntico.

Programa no sink efetivo: quadro azul em PTS 2.6 s. Prévia e exportação retidas: 120 quadros/4 s/H.264/AAC, 45 vermelhos + 21 verdes + 39 azuis + 15 amarelos nos intervalos exatos; tons do português 660/880/1100/1320 Hz e ganho .25 nos quatro trechos, FFprobe e decode completo. O inglês 440 Hz não substituiu o ordinal escolhido. Originais/configurações/backup/base por SHA. Passos e modelos completos em `operationSteps` do recibo/jornada.

`original-r1` preserva três falhas reais: apenas três clipes em vez de quatro após cortar duas faixas, e corte parcial aceito com o alvo secundário bloqueado por clipe ou faixa. Não foi transformado em aprovação. Verificações de desenvolvimento focused-r1/focused-r2/neighbors-r1 e jornada dos fontes foram mantidas; final-r1 é o gate congelado.

F04.02 técnico entregue. Não aprova por inferência a combinação com sequências aninhadas, keyframes, transições ou automação de F04.06. Sem tela/entrada nativa/microfone/áudio audível, integral, afetados amplos, corpus ou stress. Editor completo continua aberto.
