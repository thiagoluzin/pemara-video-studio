# Resolução de reprodução e medição — 01/10/2026

## Objetivo

Medir a resolução realmente composta em Total, 1/2, 1/4 e 1/8, observar quadros entregues pelo decoder durante reprodução e verificar que alterar a qualidade da prévia não muda a resolução da exportação.

## Alterações

- A composição registra no sidecar o tempo de trabalho do worker, separado do tempo de fila e da sondagem da interface.
- O controller expõe a duração da composição e informa quando a prévia veio de cache.
- O player mede FPS e quadros entregues pelo VideoSink em uma janela de tempo real, preservando os contadores acumulados ao zerar a referência.
- O monitor mostra o tempo/cache da composição e FPS recebido pelo VideoSink, com tooltips que delimitam o que essas medidas representam.
- Os rótulos QML deixam explícito que FPS entregue ao VideoSink não confirma apresentação física pelo monitor.

## Validação objetiva

Um teste lento gerou um clipe sintético 640×360, exercitou os quatro níveis com composição FFmpeg e decoder Qt, e exportou a sequência. As dimensões medidas foram:

| Divisor | Quadro composto | Tempo de composição | FPS entregue ao VideoSink | Quadros entregues | Perdidos |
|---:|---:|---:|---:|---:|---:|
| Total (1) | 640×360 | 504 ms | 26,30 | 9 | 0 |
| 1/2 | 320×180 | 630 ms | 27,21 | 10 | 0 |
| 1/4 | 160×90 | 964 ms | 29,32 | 10 | 0 |
| 1/8 | 80×44 | 495 ms | 27,31 | 9 | 0 |

O FFprobe confirmou que o arquivo exportado permaneceu em 640×360, independente do divisor da prévia. A revisão do projeto também permaneceu inalterada pelas trocas de resolução antes da exportação.

Os tempos não são monotônicos: neste ensaio curto, 1/4 foi mais lento que Total. Portanto, a mudança prova que cada divisor produz a dimensão correta e registra métricas; ela não demonstra ganho de desempenho proporcional. Os números vêm de um clipe sintético curto nesta estação de trabalho, sem identificação do caminho de decode por hardware e sem medição de apresentação física. Não representam o desempenho no TV Box nem em mídia nativa 4K.

## Testes

- Teste direcionado lento de resolução/decoder/export: aprovado.
- `python tools/testes_afetados.py` para os módulos envolvidos: aprovado.
- `python tools/testes_afetados.py --lentos` para os módulos envolvidos: aprovado, 272,8 s, 18 módulos afetados.
- Ruff: aprovado.
- Inspeção visual da janela real: pendente. O helper de captura recusou a janela por divergência de propriedade do processo, inclusive após a repetição permitida; os testes automatizados QML são evidência parcial, não substituem essa inspeção.

## Estado no plano

Este lote acrescenta evidência para a resolução de reprodução no item 368 e para a medição de quadros do item 367. Os critérios F05 e o marco M2 continuam abertos até validar a janela real, decode por hardware/fallback, cache e a matriz mais ampla de reprodução e edição.
