# Seleção e corte no relógio visível — 01/11/2026

Estado: WIP verificado, 684 fontes; ainda não instalado neste checkpoint. EXE `ed674ae98f3e109fb5b0c7f9e7548b8d9a3fc57f3300998f406edb597760b5e9` preservado. Índice e snapshot em `artifacts/projected_selection_20261101/development-checkpoint.json` e `source_checkpoint`.

## Problema e mudança

O negativo R1 reproduziu duas falhas: S recusava dividir um membro cujo intervalo visível cruzava o playhead, pois comparava o tempo canônico; o retângulo selecionava membros pela posição interna, diferente do desenho. Agora marquee, seleção de faixa para frente/trás e todos os alvos de encaixe usam as caixas/intervalos de `displayTracks`, com expansão de pares A/V e grupos. Retângulo limpa seleção de dono para não executar Delete no dono antigo.

Dividir selecionados, dividir todos e dividir um membro mapped resolvem primeiro todos os pontos no modelo inicial, cada um por seu mapa temporal. Corte misto normal/mapped é aplicado em memória e salvo uma única vez; erro posterior não publica metade do trabalho. Vínculos A/V são deduplicados. Contexto de sequência/revisão, travas de pais e fontes são verificados. Hold sem inversa não inventa tempo. Um arrasto comum que inclua membros de composição é recusado enquanto movimento multisseleção entre relógios não estiver implementado.

## Provas mínimas

10 focados e quatro regressões comuns passaram, zero skips/falhas/erros; Ruff/compilação passaram. Incluem corte direto/selecionados/todos, seleção visível, snapping, mistura de relógios, erro no último alvo, revisão obsoleta, freeze, fora da janela e recusa de movimento misto. Mais 13 regressões estreitas do lote de gestos passaram nos bytes atuais antes do pacote.

QML R1 atual: funções reais begin/update/endMarquee da timeline selecionaram o par A/V azul pelo áudio e um áudio comum. O dispatcher `executeCommand("timeline.split_selected")`, também usado pelo atalho, dividiu os três membros físicos em um commit. Cursor ROOT 1 s corresponde a canônico 2.5 s no pai reverso e 1 s na música comum; o par azul ficou com cabeça .5 s e a música com cabeça 1 s. Pai/grupo conservados. Quatro MP4 480p/120 quadros/4 s/30 fps/H.264/AAC, FFprobe/decode completo, imagem e PCM antes/depois/undo/redo exatos. Seleção anterior restaurada pelo undo. Origens e fontes atuais verificadas por SHA; zero erros/avisos QML. Nenhum input nativo, tela, microfone ou som audível.

R2 focado usou fixture inválida: asset vídeo em faixa música sem componente de áudio; o corte recusou e o undo também recusou restaurá-la. Fixture R3 usa asset de áudio válido; nenhum produto mudou para fazê-la passar. Logs e negativo real R1 conservados.

## Limites

Não é movimento multisseleção mapped, waveform projetado, domínio completo de faixas/donos aninhados, colocação de clipboard ou prefixo negativo. Não aprova toda combinação de transição/knots/holds/multifaixas. O dispatcher QML foi exercitado sem tecla física. Achatamento mapped público permanece bloqueado. Voz/qualidade/dispositivo e demais critérios do editor continuam abertos; objetivo ativo. Cache 30/36 conservado, sem novo DSP. Sem suíte ampla, integral, corpus ou stress.
