# Transporte independente do Fonte — 30/10/2026

EXE instalado SHA-256 `bccfd9fbf734cb3f049c5c7aed65664ac7b955b5835d7e5e4621c0afa02efcbb`, 205810439 bytes.
[Recibo](reports/ENTREGA-FONTE-2026-10-30.json).
Base completa `entrega/PemaraVideoStudio-2026-10-30-fonte`.
Backup `artifacts/release_source-transport-20261030-r2/root_before`.

## Entrega

O catálogo antes recusava J/L, shuttle e quadros no Fonte. Agora esses comandos chegam ao controller independente do MediaPlayer do Fonte; Programa/timeline ocultos não se movem. J/L progride 1/2/4×, Shift+J/L inicia shuttle 2×, K pausa e restaura 1×. Reverso emudece apenas esse output e restaura o mute anterior, sem mudar o volume. Trocar de monitor pausa e conserva a imagem confirmada e In/Out; trocar fonte/cancelar invalida resultados atrasados. Fechamento encerra seu worker.

Setas/passos de um/dez quadros e busca pausada consultam PTS observados em janelas limitadas, confirmando o frame real no QVideoSink. O fps nominal não inventa quadros VFR. O início é inclusivo e Out na duração continua permitido. Busca posiciona o decoder dentro do frame para evitar mostrar o anterior na borda exata; o tempo lógico de marcação continua sendo o PTS. Marcar/montar aguarda confirmação. Repetir a mesma busca confirma o frame atual do sink, sem depender de novo sinal; uma confirmação anterior ao playback não dispensa nova busca. Áudio sem vídeo usa a grade do projeto sem acumular arredondamento inteiro de milissegundos.

O probe existente limita 8 s/janela, 4096 frames, 2 MB, 8192 pacotes, cache de quatro entradas e tempo; worker único e geração/cancelamento, sem índice proporcional ao tamanho do arquivo. Reverso é seek-based e sem som, melhor esforço: indicador é taxa pedida, não garantia de rendimento para qualquer codec/GOP. Qt trabalha em milissegundos; amostras indistinguíveis são recusadas com mensagem.

## Verificação mínima

24 focados passaram sem falhas/erros/skips em 95.44 s mais 6.38 s no caso de mídia. Cobrem Fonte vazio/ocupado, Space/K/EOF/Home/End, remapeamento e modal, J/K/L/shuttle, passos observados CFR/VFR (0/0,1/0,3/0,7 s), busca repetida/retorno após playback, grade de áudio, preservação do projeto e cursor oculto, In/Out por teclado/controle, destino explícito, Insert/Overwrite e undo/redo, troca/religação de proxy com áudio e recorte preservados. O observador agora espera tempo lógico e confirmação do sink, sem exigir que o seek inteiro do Qt seja exatamente a borda. QML fonte de áudio zerado antes de tocar qualquer mídia; a instância C++ não depende do monkeypatch Python.

A jornada do próprio EXE passou: J/L 1/2/4×, K, shuttle reverso, passos ±1/±10 com PTS no sink, troca de monitor, marcas 1,1–2,1 s, segundo áudio, Insert/undo/redo e prévia/export retidas. H.264/AAC, 30 quadros/1 s, export 854×480, FFT do áudio escolhido próxima de 660 Hz, FFprobe e decode completo limpos. Outputs Fonte/Programa volume zero, sem tela, microfone ou escuta.

Compilação/Ruff, 492 fontes congeladas, bundle CodeType/QML e bytes exatos do EXE ensaiado/instalado/distribuído. Backup verificado e quatro configurações preservadas. Negativos das rodadas anteriores mantidos no artefato, com causa específica no recibo; testes intermediários não aprovam novos bytes. Não houve integral, afetados amplos, stress ou corpus.

## Estado

F03.01 entregue tecnicamente pela montagem Fonte com destino explícito e histórico; F04.05 avança no transporte do Fonte, reutilizando o catálogo compartilhado já ensaiado para menu/paleta e proteções de foco. O contrato completo, multicam, demais fluxos e aceites físicos/auditivos continuam abertos. Nenhuma inferência de conclusão geral ou de qualidade de voz.
