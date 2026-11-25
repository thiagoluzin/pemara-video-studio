# Entrega técnica — seleção, grupos e cópias

EXE instalado `1910a00a0185d2cfacefcdc6636eaf64114c15323f3d7f511283317f896e46c3`, 206007207 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-selecao`. Backup `D:\Pemara_editor\artifacts\release_selection-edit-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-SELECAO-GRUPOS-2026-10-31.json`.

## Resultado

O arrasto movia somente o clipe sob o mouse, mesmo com outros selecionados. Agora congela os membros da seleção, incluindo grupos e pares A/V, resolve uma translação comum no núcleo e mostra todas as posições na interface. O limite de zero considera o membro mais à esquerda, conservando os intervalos. Snap ignora os membros que estão se movendo. Um commit, uma revisão e uma entrada de histórico; cancelamento e clique sem deslocamento não escrevem. Origem/revisão e travas de todos os membros/faixas são conferidas; conflito recusa sem publicar. O movimento conserva a semântica de posicionamento livre existente, sem apagar/ripple implícito.

Agrupar e desagrupar agora integram o catálogo comum, menus, paleta e atalhos Ctrl+G/Ctrl+Shift+G. Selecionar um membro seleciona o grupo com os vínculos A/V; clicar outro membro selecionado promove o primário sem perder os pares. As cópias recebem groupId independente e preservam o remapeamento A/V. Colar/duplicar seleciona os novos clipes e o histórico conserva antes/depois. Mudança explícita de faixa usa a API de trilhas, com destino/tipo/travas validados.

A seleção por área desconta a altura da régua e considera a margem real dos clipes. Zoom e rolagem foram conferidos sem gravação no projeto. A validação introduzida no lote de inserção recusava a primeira legenda porque sua faixa implícita ainda não existia: o núcleo agora prepara essa faixa a partir do clipe pendente antes de validar, conservando a recusa de faixa explícita desconhecida.

## Provas mínimas

20 focados finais, zero falhas/erros/skips, 15.73 s, nos 531 fontes congelados. Cobrem movimento conjunto/limite/cancelamento/noop/revisão, grupos independentes, mudança de faixa e trava, cópias com undo/redo, ambos os membros de A/V real e ordinal 1, atalhos de grupo, posições QML, primário, margens/marquee/zoom/rolagem, snap legado, mouse move/trim e primeira faixa de legendas/clipboard atômico. Compilação/Ruff e bundle CodeType/QML/JS exatos.

A jornada do próprio EXE selecionou por área, alterou zoom/rolagem sem escrita, agrupou três clipes, exibiu todos os membros deslocados 1 s, gravou em uma entrada e desfez. Copiou/colou no fim, moveu a cópia para abrir uma lacuna, duplicou e desagrupou/desfez. Nove clipes e três groupIds independentes persistiram na reabertura. Prévia e exportação duráveis: 552 quadros/18.4 s/H.264/AAC, 360 vermelhos, 108 azuis e 84 pretos nos intervalos esperados; áudio 440 Hz/ganho unitário nas três cópias, FFprobe e decode completo. Originais/configurações/backup/base por SHA.

## Negativos e limites

`original-r1` reproduziu movimento só do anchor e cópia com groupId do original. As rodadas direcionadas preservam a regressão real de faixa implícita de legenda e erros de premissa do ensaio (ordenação dos clipes por faixa/tempo, overlay não é a mesma categoria de vídeo, retorno de add_track). `pointer-geometry-r1` mediu segundo clique antigo fora do viewport: nenhum sinal de press; revelar novamente entregou em y803 em vez de y823 e limpou a seleção. O teste agora revela antes do segundo clique, mantendo a asserção. Não atribuir esse negativo a falha de Ctrl. `source-r1` conservou tentativa do harness de buscar além da duração; o playhead limita ao fim. A jornada final cola no fim e move o grupo para criar a lacuna.

F04.01 técnico entregue. Esta prova não aprova as ferramentas de corte/trim/ripple de F04.02 nem a matriz de sequências aninhadas/animação/transição de F04.06. Sem tela/entradas nativas, microfone, áudio audível, integral, afetados amplos, corpus ou stress. Editor completo continua aberto.
