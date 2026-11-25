# Origem negativa de amostragem — 01/11/2026

WIP em fontes, sem pacote/EXE/instalação. Índice artifacts/signed_sampling_20261101/development-checkpoint.json. Executável a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab intacto. Objetivo completo ativo.

## Correção concreta

Ao desacelerar um fragmento0.8–1.8s para2s e estender sua entrada1.4s, a fonte física.6–2.3s permanecia válida, mas o relógio de amostragem passava a-.6s. O validador recusava isso com FRAME_SAMPLING_WINDOW_INVALID. Negativo preservado em legacy.json. Um ordinal global negativo não é um intervalo de fonte inválido.

SamplingWindow aceita origem finita negativa e conserva primeiro/último ordinal global com sinal. O renderer inicia fps no primeiro ordinal necessário, alinhado à mesma grade, e converte para índices locais não negativos somente ao recortar os quadros. Não soma um atraso arbitrário, não clampa o ordinal a zero e não muda a janela da fonte. Origens positivas conservam caminho anterior. Apenas o renderer usa frame_bounds no produto, conferido por busca nos fontes.

## Verificação mínima

14focados finais sem falhas/erros/skips: origens negativas24/30/30000÷1001fps, origem/índices/grafo/fonte/histórico, rampas recuperadas/recusas e regressões de partição positiva/recorte repetido/precisão A/V. Ruff/compilação dos dois alterados e teste novo passaram. Mídia própria30fps pelo núcleo: quatroMP4 antes/extensão/undo/redo480p/H264/AAC, dois grafos reais FFV1/PCM e referência FFV1/PCM manual, sete arquivos duráveis.105quadros/3.5s, janela global[-18,84), origem-.6s. RGB médio máximo por quadro.38073771 contra referência (limite2), RMS PCM.000123336 (limite.01); corpo já editado após1.5s EXATAMENTE igual sem perdas. Undo/redo modelo/RGB/PCM exatos. FFprobe/decode completos limpos; original e fontes por SHA. Sem áudio audível.24/fps fracionário têm prova aritmética/grafo/histórico, não render de mídia próprio.

## Pendências

Este passo resolve origem negativa dentro do mapa original. Expandir o mapa para além das bordas originais ainda descarta SamplingWindow e precisa preservar âncora PTS/grade da fonte, inclusive bordas não alinhadas a quadro/reverso/VFR. Não reescrever a história para declarar esse caso resolvido. Demais gestos mapped/root-clock/clipboard/Fonte/ordinais e próprio pacote/migração seguem pendentes. Achatar mapped público desabilitado, cache27/33 mantido. Sem aprovação física/escuta/voz/corpus/editor completo e sem suíte ampla/integral/stress.
