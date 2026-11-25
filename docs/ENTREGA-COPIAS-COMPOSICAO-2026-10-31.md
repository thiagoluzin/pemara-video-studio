# Entrega técnica — cópias independentes de composição

EXE instalado `629506030a4fd54f54511252387b03118bca7d2598a5692086b923d313018697`, 206050093 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-composicoes`. Backup `D:\Pemara_editor\artifacts\release_composition-copy-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-COPIAS-COMPOSICAO-2026-10-31.json`.

## Correções

Colar/duplicar clipes achatados compartilhava compositionGroupIds com o original. Agora a área de transferência captura as definições externas por cópia profunda; o núcleo clona o dono externo, desloca sua origem pelo mesmo delta dos membros e remapeia os IDs. Definições internas permanecem em seu escopo capturado. Cópias parciais conservam a fase herdada; uma janela mapped que exigiria cortar sua origem ao cruzar zero é recusada sem inventar transformação. Alterar o pai original após copiar não muda os atributos capturados. Relações A/V, renderSpanId e groupId de seleção continuam com seus remapeamentos próprios. Uma revisão/histórico inclui clipes e definições, com undo/redo exato.

A prova real revelou duas falhas adicionais: a composição hierárquica e o cache só aceitavam -filter_complex inline, apesar de o builder já escrever grafos longos em -filter_complex_script; e a expressão linear de volume excedia a profundidade do parser FFmpeg. O compositor agora lê ambas as formas e grava o grafo combinado longo em arquivo. O cache escreve uma cópia modificada por hash, sem sobrescrever o script do export nem aumentar a linha de comando. A expressão de volume conserva as mesmas amostras/segmentos, organizados em árvore balanceada em vez de uma cadeia de até 599 condições.

## Provas mínimas

16 focados finais, zero falhas/erros/skips em 3.45 s: cópia completa/parcial com relógio herdado, atributos do momento da captura, duplicação, undo/redo das definições, grupo de seleção e A/V independentes, scripts longos no compositor/cache sem sobrescrever o original e regras/interpolação de volume. 539 arquivos congelados, compilação/Ruff e bundle CodeType/QML/JS exatos.

A jornada do próprio EXE criou uma filha com duas metades de uma fonte de quatro cores/440 Hz e fade/crossfade de 0,5 s. Aplicou automação de volume, achatou pela rota do controlador, copiou os membros, mudou os atributos do pai original e colou em 8 s. Três operações, cada uma com uma revisão/histórico e undo/redo exato de clipes e definições. Fonte e cópia têm donos e origens independentes, volume estático .75/.25 e curvas .6→.9/.2→.8. O projeto reabriu idêntico. A automação substitui o fader estático conforme a política Read já existente; a referência compara as curvas, sem multiplicá-las pelo fader.

Programa no sink efetivo azul em PTS 13.000 s. Prévia e exportação retidas: 465 quadros/15,5 s/H.264/AAC, export 854×480. Referência FFmpeg independente repete a filha de 7,5 s com intervalo preto/silencioso de 0,5 s; curva original 0,6+0,04t e capturada 0,2+0,08t. Todos os quadros conferidos (erro máximo RGB 5), oito janelas PCM com 440 Hz e RMS relativo dentro de 4%, FFprobe e decode completo. Originais, referência, mídias, configurações, backup e distribuição por SHA.

Negativos preservados em artifacts/composition_copy_20261031: original-r2 reproduz três falhas reais do baseline. original-r1 também tinha assinatura errada na fixture; focused-r2/r3 tentaram premissas de aninhamento não suportadas, conservadas como negativos de ensaio. source-r1/r2 falharam na leitura de script longo; source-r3 revelou o index inline do cache; source-r4 chegou ao FFmpeg e registrou o excesso de profundidade da expressão. source-r5 passou nos fontes; a jornada empacotada é prova própria. Nenhum negativo foi substituído por aprovação.

F04.06 permanece parcial: matriz restante de edições aninhadas, combinações de múltiplos níveis e transformação mapped ao cruzar zero não são aprovadas por este lote. Sem tela, entradas nativas, microfone, som audível, integral, afetados amplos, corpus ou stress. Editor completo continua aberto.
