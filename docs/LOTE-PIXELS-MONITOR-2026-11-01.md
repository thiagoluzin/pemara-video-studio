# Pixels do monitor — 01/11/2026

Contrato P237: ampliação usa pixels da imagem apresentada e respeita zoom, posição e DPI. O lote Mão anterior foi progresso instalado com provas próprias. Objetivo completo segue ativo; testes mínimos/trabalho manual fora da agenda autorizados, sem tela/entradas nativas/microfone/som.

Implementação PixelViewport: tamanho implícito do VideoOutput(geometria SAR/rotação) dividido pelo devicePixelRatio e multiplicado1/2. Ajustar preserva proporção; coordenadas excluem barras e consideram pan. Centro observado conserva posição entre zoom/redimensionamento, com clamps quando a imagem cabe. Valores descrevem apresentação, não raw/RGB; proxy/prévia reduzida permanecem reduzidos. Toolbar rolável revela o foco por teclado e libera palco, sem alterar renderer/projeto/áudio/decoder/sink.

Negativos: focused-r1 teve dois erros de preparo, método width indisponível no wrapper QObject e rotação aplicada a cópia do mesmo buffer já entregue; corrigidos acesso property/frame novo. focused-dpr150-r1 reproduziu deslocamento de15pixels no centro ao resize, corrigido usando dimensões estáveis anteriores. Fonte pixel-viewport-r1.qml conservada. Source-journey-r1 exigiu altura>100 quando a viewport era68; R2 passou normal mas a fixture rotate metadata não gravou matriz, FFprobe confirmou. display_rotation gerou rotação real; R3 passou com altura68. Toolbar limitada corrigiu palco para112 na jornada1360×880/R4, sem aprovar responsividade toda. Preservar cada negativo separadamente e a conversão QtCPU histórica, sem atribuir causa geral.

634fontes/562Python congelados em artifacts/release_pixel-viewport-20261101-r1. Oito focados(6novos/2regressões), build/bundle, próprio EXE nas escalas Qt1/1.5/2 com vídeos paisagem/rotação/SAR e checkpoint480p são provas requeridas. Conferir recibos antes de instalar/declarar entrega. Não integral/corpus/stress. Não Windows/DPI/gesto/cor físicos nem voz/editor completo aprovados.

Referência primária: https://doc.qt.io/qt-6/qml-qtmultimedia-videooutput.html. TypeSafe apenas orientação externa; geometria determinística, sem serviço/chave no editor.
