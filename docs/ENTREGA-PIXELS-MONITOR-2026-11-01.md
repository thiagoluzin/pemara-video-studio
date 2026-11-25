# Entrega — pixels do monitor — 01/11/2026

Instalado e conferido: PemaraVideoStudio.exe, SHA-256 `6626abff38be013cd0cee30b9429cae05e9e2a34256bc3446a985f0ecb2efb1c`, 206532766 bytes. Base completa: `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-11-01-pixels`. Backup: `D:\Pemara_editor\artifacts\release_pixel-viewport-20261101-r1\root_before`. Recibo: `docs/reports/ENTREGA-PIXELS-MONITOR-2026-11-01.json`.

O zoom antigo usava largura/altura do painel vezes1/2; 100% podia reduzir um vídeo grande e 200% dependia da janela. PixelViewport usa o tamanho implícito de apresentação do VideoOutput, que incorpora rotação/SAR, dividido pelo DPR. 100% ocupa um pixel de dispositivo por pixel apresentado; 200%, dois. Ajustar mantém proporção e barras. Rolagem tem limites, centralização e preservação do ponto observado ao alternar zoom/redimensionar. As coordenadas desconsideram barras e incluem deslocamento. São coordenadas da imagem apresentada, não amostras codificadas/RGB. Prévia reduzida/proxy continua reduzida; zoom não recupera pixels do original.

Barra de controles rolável limita o espaço ocupado e revela o controle focado por teclado. Na jornada1360×880, a viewport passou de612×68 na preparação R3 para612×112 na R4. Não é aprovação de toda a responsividade/DPI do aplicativo. O mesmo sink/player/áudio recebe o quadro; não há decoder adicional nem alteração de projeto/histórico/render.

Oito focados próprios(6novos/2regressões),634fontes/562Python, compilação/Ruff/bundle próprios passaram. Jornada do próprio executável em três processos privados com escalas Qt1/1.5/2: nove leituras de mídia real(960×540, rotação90°→540×960,80×44/SAR44:45→80×45). Geometria100/200%, centro/pan/limites/barras, PTS/quadro pausado/decoder/áudio e SHA do projeto/fontes conferidos. Checkpoint separado exportou480p/60quadros/2s/H.264/AAC e decode completo limpo.

Negativos preservados: focused-r1 teve dois erros de preparo(QQuickItem não importado no fixture e rotação aplicada a cópia do mesmo buffer já entregue ao sink). Depois, focused-dpr150-r1 reproduziu deslocamento15pixels do centro no resize; a captura passou a usar dimensões estáveis da viewport anterior. Source-journey-r1 exigia altura>100 antes de limitar toolbar(68pixels reais); R2 usou metadata rotate que este FFmpeg não gravou, confirmado por FFprobe. A fixture usa display_rotation. R3 passou no tamanho68; R4 passou com toolbar limitada/altura112. São falhas distintas; nenhuma transfere prova a fontes novas.

P237 técnico entregue; Windows/DPI físico, gesto real, qualidade de cor física e discrepância histórica da conversão QtCPU BT601/BT709 não aprovados. Nenhuma tela/entrada nativa/microfone/som/integral/corpus/stress; originais/configs/backups/EXEs e negativos preservados. Voz/editor completo continuam abertos.

Referência primária: [Qt VideoOutput](https://doc.qt.io/qt-6/qml-qtmultimedia-videooutput.html), sourceRect/contentRect/orientation. O estado atual permanece na lista consolidada.
