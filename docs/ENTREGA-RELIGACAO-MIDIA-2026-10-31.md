# Entrega técnica — religação de mídia e referências multicam

EXE instalado `9383da4df3f867bdb9e0d8c88b205af941ccc971322d061c6de93fc7deb9b065`, 205960226 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-religacao`. Backup anterior `D:\Pemara_editor\artifacts\release_media-relink-20261031-r2\root_before`. Recibo `docs/reports/ENTREGA-RELIGACAO-MIDIA-2026-10-31.json`.

## Resultado

A religação já usava nova cópia/geração e publicação com revisão, preservando mídia anterior. A auditoria reproduziu uma ausência na validação: fontes multicam salvas, sem cortes aplicados, admitiam um arquivo menor que seus Out points. Agora as referências de câmera, recortes, ordinal de audição e áudio mestre também são conferidas. Faixa ausente/intervalo curto recusa antes de salvar; silêncio explícito continua válido. Clipes de todas as sequências e as demais recusas continuam no mesmo núcleo.

O token de cancelamento agora alcança a sondagem do arquivo, pelo runner próprio cancelável. O cancelamento de processo é traduzido para MEDIA_RELINK_CANCELED, sem toast de falha indevida. A religação dá prioridade ao cache em andamento, cancela/aguarda o processamento antes de obter a revisão e publica progresso/resultado por conexões Qt enfileiradas. Shutdown aguarda o worker e limpa o estado apenas após encerrado. Nenhum processo do usuário é encerrado.

Os testes de clique identificaram ações do cartão fora da área recortada e largura intrínseca maior que a biblioteca. Cartões agora usam cabeçalho, ações que quebram linha e altura calculada; a lista tem barra e traz o controle focado para dentro do viewport. O tipo da mídia aparece explicitamente com os metadados. A conclusão de cache também voltou a emitir previewCachesRestored no projeto correto, para atualizar a revisão da timeline sem perder o contexto do Fonte.

## Provas mínimas

14 focados finais passaram, zero skips/falhas/erros, 33.25 s, nos mesmos bytes do lote r2. Abrangem multicam sem clipes/áudio mestre/silêncio, cancelamento encaminhado à sondagem e processo real recolhido, cliques positivos e arquivo corrompido, controles inteiros dentro do viewport após foco e favorito clicado, clipes de sequência inativa, conflito de revisão, falha de gravação, troca de projeto/cache anterior e revisão após geração de proxy. Índice `artifacts/media_relink_20261031/focused-acceptance.json`.

A jornada do próprio EXE usou os callbacks QML com QUrl real, substituiu vermelho/10 fps por azul/20 fps e confirmou Fonte pausado em 1 s no decoder. Preservou assetId, cortes 1–3 s, velocidade 1.25, volume .4, efeito brightness .1, seleção e cursor .5. Recusou arquivo corrompido sem escrever, detectou cópia privada movida como offline, religou pelo novo caminho e reabriu com os mesmos clipes. Originais/cópias foram conferidos por SHA.

Prévia e exportação retidas: 48 quadros/1.6 s/H.264/AAC, centro azul com efeito ativo, 880 Hz/ganho .4, FFprobe/decode completos. Limites de início/fim A/V diferem no máximo 60 ms no arquivo analisado. Não é corpus de eventos nem aceite auditivo. Amostrar o quadro inteiro no ensaio source-r1 incluiu as barras pretas: [21,21,216] versus centro [26,29,251]. O negativo e o diagnóstico foram preservados; a medida final usa ROI central para não misturar barras, mantendo a exigência do efeito e da cor.

A preparação r1 é anterior à correção de layout/revisão; r2/final-r9 e a jornada própria aprovam esta filha. final-r5/click-diagnostic-r6 conservaram o clipping, layout-r7 conservou a revisão desatualizada, original-r1 conservou a aceitação incorreta de intervalo multicam. Não sintetizar aprovação para essas rodadas.

F02.05 técnico entregue. O seletor Windows físico, arrasto do SO, DPI/hotplug e audição humana não foram aprovados. Sem tela/entrada nativa/microfone/som audível, integral, afetados amplos, corpus ou stress. Objetivo completo segue ativo.
