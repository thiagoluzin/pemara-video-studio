# Scopes do Programa — 31/10/2026

Lote em validação, sem aprovação do editor completo. Baseline instalado ao iniciar: `3111c5844f126299f35e65a6a4f670779c57bb85ae6d9c20cc83ffd056b7bbf3`.

O painel de cor agora oferece waveform Y′, parade R′G′B′, vectorscope Cb/Cr e histograma de código a partir dos planos do quadro realmente aceito pelo Programa. Opt-in, no máximo 4 atualizações/s e uma grade de até 192×108 amostras nativas; não é análise de todos os pixels. Identifica PTS, formato, profundidade, matriz, transferência, faixa e amostras fora do preto/branco nominais. Não cria decoder nem altera áudio ou transporte; não usa `toImage`.

Formatos implementados: YUV420P/YUV422P/YV12/NV12/NV21, P010, YUV420P10 e P016. Matriz ou faixa desconhecida/planos não disponíveis recusam com mensagem, sem presumir Rec.709. PQ/HLG e transferência desconhecida mostram percentagem de sinal codificado, nunca nits nem IRE SDR. Parade usa conversão Y′CbCr não constante da matriz declarada, não mede a imagem física ou gamut do monitor. Formatos RGB/GPU sem planos legíveis ainda não são cobertos.

`artifacts/release_video-scopes-20261031-r1/source`: 594 arquivos/526 Python, cinco caminhos diferentes do pai. Compilação/Ruff e 24 focados congelados passaram (22 novos/dois de regressão), zero falhas/erros/skips. Casos incluem códigos de 8/10/16 bits, intervalos completos/limitados e extremos, PQ/HLG sem nits fictícios, pintura dos quatro gráficos QML offscreen, invalidação/seek e três decodes reais silenciosos com metadados BT.709/PQ/HLG. Estes últimos validam códigos e tags de padrões conhecidos; não validam tone mapping HDR ou luminância absoluta.

Cena R4 passou em 10,02 s internos (11,75 s observados): janela completa privada, dois estados neutro/exposição, 16.416 amostras/PTS 0,5 s, histograma/min/max contra decode independente, quatro seletores, Undo/Redo e duas prévias/um export com 60 quadros/2 s/480p/H.264/AAC/660 Hz/ganho 0,25, FFprobe/decode integral. Arquivos e raw YUV/JSON retidos. Fontes congeladas e oito binários Python/Qt/NumPy conferem com o runtime usado. Sem tela, entradas nativas, microfone ou som.

Negativos preservados: focados R1 tiveram um primeiro quadro adiado indevidamente pelo throttle (produto corrigido antes do congelamento) e uma expectativa QA `dict.toVariant()` errada. Cena R1 criou projeto padrão 1080p e comparou com grade 480p fixa; R2/R3 esperavam scopes ativos durante invalidação/reconstrução da prévia após histórico/exportação. R4 aguarda a prévia carregada e o quadro aceito antes de medir; nenhum produto mudou entre R1–R4. Não transformar negativos em aprovação retroativa.

Próximo: conferir pacote por CodeType/QML/runtime, checkpoint/reabertura do próprio EXE e instalar somente após os checks reais. F07.03 é parcial: ainda falta HDR radiométrico e gerenciamento/interpretação de entrada/trabalho/saída F07.02. Demais critérios e voz continuam ativos. Sem integral/corpus/stress ou homologação física.


Conclusão técnica/instalação: `docs/ENTREGA-SCOPES-PROGRAMA-2026-10-31.md` e recibo. Baseline atualizado; F07.03 parcial, sem aprovar HDR/monitor/editor completo. Índices WIP anteriores são históricos.
