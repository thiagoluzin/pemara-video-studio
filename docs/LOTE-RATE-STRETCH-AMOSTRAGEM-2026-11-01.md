# Rate stretch e relógio de amostragem — WIP de01/11/2026

Executável instalado continua a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab. Nenhum novo pacote ou instalação.654arquivos atuais, delta de4fontes existentes+1teste novo sobre o lote de amostragem anterior, guardado em artifacts/sampling_temporal_20261101/source_checkpoint. Índice: artifacts/sampling_temporal_20261101/development-checkpoint.json. F04.06 e objetivo completo continuam abertos.

## Falha e reparo

Antes do reparo, slip e rate stretch após um split salvavam a janela antiga junto de novos tempos. Duas exportações reais falharam com FRAME_SAMPLING_WINDOW_INVALID. Negativos completos em legacy-r1. O reparo atual resolve rate stretch; slip permanece pendente, e fixtures negativas já salvas não foram migradas ou reescritas.

SamplingWindow agora tem multiplicador rate e offset de saída, mantendo o mapa original e a âncora visível. Escalar diretamente as velocidades do mapa inteiro saturaria os trechos rápidos escondidos no limite público16×; o multiplicador evita essa perda. O renderer aplica a escala com precisão de double antes de reamostrar e mantém o início da grade por fps:start_time=0 quando há offset, inclusive negativo na desaceleração. Cortes posteriores compõem janelas nas unidades originais e mantêm esse relógio. rate=1/offset=0 continuam defaults para janelas anteriores.

Rate stretch deixou de arredondar velocidades/knots/keyframes derivados a seis casas. Foi encontrada outra divergência: ClipTimeMap.output_duration mandava velocidade constante pelo normalizador de rampa, arredondando-a novamente. Agora a duração constante usa a taxa exata, rampas preservam floats e a expressão FFmpeg usa17dígitos para o tempo. A recusa de velocidades fora de0.1–16× e de congelamento continua. Alterações explícitas por speed patch ainda invalidam o envelope, como antes; isso não significa que todos os outros helpers já foram integrados.

## Verificação mínima

12focados finais passaram: fator.5/2/16, âncora, rampa16× fora da janela, precisão longa, corte após esticar, histórico/undo/redo, recusa atômica e invalidação por patch, mais quatro regressões da grade original. R1 conservou duas falhas: duração constante realmente arredondada e fixture com campos vazios não normalizados. A fixture passou pelo mesmo normalizador do fluxo real; a exigência de igualdade no undo não foi relaxada. Compilação/Ruff dos alterados passaram.

Diagnóstico só de dados com rampa longa: alvo1899.999s, duração obtida1899.999s, erro aritmético0, âncora100s conservada, taxas/knots fracionários mantidos. Não renderizou um arquivo longo e não aprova desempenho ou stress.

Mídia de vídeo30fps/480p sem áudio: alvo1.2s na metade acelerada (60quadros no conjunto), alvo2.4s na metade desacelerada (96quadros) e rampa rápida escondida com alvo.0625s visível (5quadros no conjunto, incluindo vazio inicial). Referências manuais FFmpeg/FFV1 independentes, erro RGB médio máximo por quadro.49630334/.44990730/.53050270, todos abaixo do limite2. Três antes/ajuste/undo/redo, com undo/redo RGB exatos e estado dos clipes restaurado.15arquivos duráveis,12MP4+3referênciasMKV, FFprobe/decode limpos. Os tempos dos conjuntos incluem cabeça/vazio, não são a duração isolada solicitada para a metade.

Outra prova, em cópia privada do projeto acelerado, cortou novamente no tempo1.4s: mais dois MP4 com RGB exatos, uma revisão/um histórico, undo/redo do modelo exatos. O projeto anterior permaneceu intacto por SHA. Não houve tela, entradas nativas, microfone, som, suíte ampla/integral/corpus/stress. Configurações e EXEs preservados.

## Próximo trabalho

Slip ainda guarda envelope de outra janela e falha; a correção precisa preservar duração/grade/vizinhos mesmo quando o prefixo original sair dos handles físicos. Não basta remover o envelope e declarar o fluxo concluído. Extensões que ultrapassem a janela atual ainda invalidam o envelope, mesmo havendo mapa original; restaurar rampas escondidas e respeitar limite de velocidade requer integração. Completar trim/roll/slide/extensão, gestos/vistas/root-clock, seleção/clipboard/fontes/ordinais e janelas múltiplas/zero antes de habilitar Achatar mapped.

Áudio não foi aceito neste lote: a mídia é vídeo-only. Inspeção de atempo_chain(1.4861116666666667) ainda emite atempo=1.486112, enquanto o vídeo usa precisão completa; conferir esse parâmetro e A/V não silenciado antes de aprovar precisão temporal de áudio. Voz, apresentação física, corpus/codec/HDR e editor completo continuam abertos. Cache27/33 permanece do lote WIP conjunto; pacote/jornada próprios e migração reais ainda faltam. Não repetir gates válidos do EXE instalado por hábito.
