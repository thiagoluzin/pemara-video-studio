# Estado do decoder por hardware e fallback — 01/10/2026

## Implementação

O monitor do player escuta a categoria de diagnóstico `qt.multimedia.ffmpeg.hwaccel` e atualiza o estado somente quando o Qt seleciona um formato de hardware ou software para o decoder da mídia atual. A barra do monitor mostra `Decode: HW (D3D11VA)`, `Decode: software` ou `Decode: auto`. O último estado significa que não houve confirmação, não que aceleração esteja ausente. O tooltip separa o decoder da prévia da GPU e do NVENC de exportação.

O monitor ignora a mera existência de uma GPU, contexto de hardware ou encoder. Se uma versão/backend do Qt não expuser a decisão no log, a indicação permanece `auto`; isso não interfere na reprodução. A captura depende de uma categoria interna do plugin FFmpeg do Qt, portanto mudanças nessa categoria podem deixar o estado não confirmado até adaptação.

## Ensaio real em Windows

Com Qt 6.11.2 e o backend FFmpeg 7.1.5 instalado no projeto, um clipe sintético H.264 High 1280×720/30 foi decodificado por um `QMediaPlayer` real:

- Execução automática: o Qt encontrou o decoder H.264 e registrou o contexto `d3d11va`, seguido por `HW device is OK` e `Selected format 171 for hw 7`. O VideoSink recebeu 61 quadros; não ocorreu erro de reprodução.
- Fallback forçado: com `QT_FFMPEG_DECODING_HW_DEVICE_TYPES=,`, o Qt registrou `No hw acceleration found for codec id 27` e `Selected format with no conversion 0`. O VideoSink também recebeu 61 quadros e não ocorreu erro.

O fallback foi usado somente no ensaio separado; a configuração do aplicativo não foi forçada. O teste comprova a seleção do backend D3D11VA pelo Qt e a continuidade por software. Não identifica o adaptador físico, mede uso de VRAM, prova apresentação pela tela ou substitui ensaio em outros codecs, drivers e TV Box.

## Regressão e limites de validação

- Parser e estados hardware/software/unknown: testes unitários direcionados.
- Binding QML, acessibilidade e aviso de que exportação NVENC é independente: smoke QML.
- Reprodução FFmpeg/Qt nos quatro divisores agora verifica que o estado do decoder é confirmado no Windows.
- Fumaça afetada rápida: aprovada, 9 módulos em 64,5 s; Ruff aprovado.
- Gate lento dos módulos afetados: aprovado, 11 módulos em 315,0 s.
- A medição de prévia nos quatro divisores verificou estado hardware/software confirmado no Windows em cada reprodução.
- Inspeção visual da janela real continua pendente porque o helper de captura de janela apresentou erro de propriedade no lote anterior. O smoke QML não substitui essa inspeção.

## Referências técnicas

- [Configuração avançada oficial do Qt Multimedia](https://doc.qt.io/qt-6/advanced-ffmpeg-configuration.html) descreve a seleção automática, o fallback e as categorias/logs do plugin FFmpeg; as configurações de aceleração são API privada.
- [Código do Qt — qffmpeghwaccel.cpp](https://codebrowser.dev/qt6/qtmultimedia/src/plugins/multimedia/ffmpeg/qffmpeghwaccel.cpp.html) mostra a checagem do contexto e o log do formato selecionado pelo decoder.
- [QVideoFrame](https://doc.qt.io/qt-6/qvideoframe.html) expõe o tipo de handle do frame, mas isso sozinho não identifica o decoder usado.
