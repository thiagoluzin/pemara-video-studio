# Slip e relógio de amostragem — 01/11/2026

WIP nas fontes, sem novo EXE/pacote/instalação. Índice artifacts/slip_sampling_20261101/development-checkpoint.json. Executável a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab e quatro configurações runtime intactos. O objetivo completo permanece ativo.

## Correção

Negativo anterior real conservado em sampling_temporal_20261101/legacy-r1: Slip após split mantinha envelope de outra fonte e export falhava FRAME_SAMPLING_WINDOW_INVALID. Agora desloca as coordenadas de fonte do mapa original junto da janela atual, preservando grade/offset/taxa/rampas e duração. O prefixo/sufixo oculto pode cruzar os handles físicos; não é descartado nem reduzido a uma origem nova. O renderer recebe o limite real de arquivo/filha, recorta a interseção física e mantém o atraso virtual anterior ao primeiro quadro real, inclusive no reverso e antes de integrar a rampa. fps:start_time=0 sustenta só o prefixo oculto; a janela visível continua limitada pela operação Slip. Não se cria mídia física fora dos handles nem se habilita Achatar mapped.

O contrato público de Slip continua usando coordenadas de fonte em seis casas, compatível com normalização/reabertura/histórico existentes. A taxa temporal precisa17dígitos do lote A/V foi mantida. R4 encontrou que os floats crus introduzidos durante o reparo eram arredondados no redo; canonização antes de deslocar o envelope resolveu essa divergência, sem reduzir exigência de igualdade. Fontes/limites dinâmicos de composições usam a mesma autoridade de duração já existente.

## Verificação mínima

25focados finais passaram, sem falhas/erros/skips, incluindo quatro slips com prefixo virtual/recorte fracionário/reverse/rampa escondida, borda implícita, regressões de rate stretch/precisão A/V, pares vinculados e recusa de revisão obsoleta. Ruff/compilação dos quatro alterados e novo teste passaram. R1 fixture ID curto, R2 comando temporal genérico sem modo Slip e R3 revisão pré-undo eram falhas do harness, preservadas. R4 teve duas divergências reais de redo durante desenvolvimento, preservadas. Uma invocação final usou opção pytest inexistente antes da coleta; corrigida para -o junit_family=legacy, sem mudar produto. Não houve integral/afetados amplos/stress/corpus.

Mídia própria final: quatro casos normal(-.4), fracionário(-.413579), reverse(+.4) e rampa2×→1×(-.4), fonte FFV1/PCM3s. Antes/Slip/undo/redo MP4480p/H.264/AAC, referências FFV1/PCM autoradas manualmente e dois renders sem perdas do grafo real por caso.28arquivos duráveis, todos FFprobe/decode limpos;78quadros nos três casos constantes e72na rampa. Erros RGB médios máximos por quadro contra referência: .456612/.456612/.471558/.490117; RMS PCM .000152594/.000156945/.000434786/0. Rampa variável permanece muda pela política existente; não aceita áudio de rampa variável. Undo/redo RGB/PCM e modelo exatos, vizinho sem perdas exato nos25quadros da cabeça. Nenhuma reprodução audível.

R1 de mídia exigiu que a cabeça de dois encodes MP4 diferentes fosse pixel-idêntica e falhou. O negativo foi preservado. R2 e final mantêm o limite2 contra referência e comprovam igualdade EXATA da cabeça no grafo real com FFV1; MP4s apresentam diferenças médias .2651/.2651/.3198/.3044 RGB na cabeça. Isso separa resultado sem perdas de saída com perdas; não atribui causa específica de encoder nem declara MP4s intactos pixel a pixel. R2 precedeu apenas o tratamento da borda de fonte implícita; mídia final corresponde aos bytes finais completos.

## Restante

Extensão ainda descarta SamplingWindow além da janela atual, mesmo quando o mapa original possui handles/rampas ocultos; restaurar isso é o próximo passo. Integrar gestos/vistas/root-clock/clipboard/Fonte/ordinais e restante mapped antes de ativar Achatar público. Migração/jornada/pacote próprios WIP ainda pendentes; cache27/33 mantido. Não há aprovação física, escuta, corpus, voz, editor completo nem reconstrução de antigos projetos privados inválidos. Não reaproveitar provas por mera semelhança de revisão.
