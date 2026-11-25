# Recuperação de rampas cortadas — 01/11/2026

WIP nas fontes, sem pacote/EXE/instalação. Índice: artifacts/extend_sampling_20261101/development-checkpoint.json. Executável a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab preservado. O objetivo completo permanece ativo.

## Falha e correção

Negativo concreto conservado: original16× até.25s, depois1×, recortado.5–1.5s. Estender a entrada.4s antes recuperava sourceStart3.85 em vez de1.6 e removia SamplingWindow. A operação extrapolava a taxa do fragmento, esquecendo a parte cortada. Agora extensões dentro do mapa original recuperam fonte/taxas/knots do mesmo relógio, conservando grade/rate/offset, inclusive reverso. O limite de handles usa a inversa do mapa original em vez da velocidade inicial restante. Segmentos novamente visíveis acima de16× são recusados antes de qualquer alteração, sem saturar a taxa. Automação visual continua a política de extensão da curva local (valor de borda), não recuperação de keyframes ocultos que não foram armazenados.

## Verificação mínima

14focados finais passaram sem falhas/erros/skips: recuperar entrada/saída nos dois sentidos, histórico/undo/redo exatos, recusa atômica de taxa32×, recorte posterior, regressões de Slip/rate stretch, extensão aninhada/handles. Compilação/Ruff dos dois alterados e novo teste passaram. Nenhum negativo novo nos focados/mídia; o negativo original permanece em legacy.json. Sem integral/afetados amplos/corpus/stress.

Mídia própria pelo núcleo: entrada normal2×→1× e saída reversa1×→2×, quatroMP4 antes/extensão/undo/redo por caso, dois grafos reais FFV1 antes/depois e uma referência FFV1 autorada por caso,14arquivos duráveis. Export480p/H.264/AAC,45quadros/1.5s e42quadros/1.4s, FFprobe/decode limpos. Erros RGB médios máximos por quadro.40219149/.44470872 contra referência (limite2 mantido). Parte já existente comparada EXATAMENTE sem perdas; undo/redo modelo/RGB exatos. PCM medido zero em todas as saídas pela política atual de silenciar rampa variável; não aprova áudio com rampa variável, escuta ou voz. Fonte sintética original conservada por SHA e fontes do produto idênticas antes/depois da jornada.

## Pendências preservadas

Extensão além dos limites do mapa originalmente salvo ainda pode descartar o envelope; expansão da origem/grade e origem de amostragem negativa não estão resolvidas. Não declarar todos os handles aprovados. Também faltam restantes gestos/vistas mapped/root-clock/clipboard/Fonte/ordinais e pacote/jornada/migração WIP próprios. Achatar mapped público permanece desabilitado. Cache27/33 mantido; nenhum gate histórico transferido a novos bytes. Sem tela, entradas nativas, microfone ou som. Voz, avaliações físicas e editor completo continuam abertos.
