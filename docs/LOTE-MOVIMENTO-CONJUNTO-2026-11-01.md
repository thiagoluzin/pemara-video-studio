# Movimento conjunto entre relógios — 01/11/2026

Estado: WIP de 686 fontes validado, não empacotado/instalado. EXE instalado `ef51b739a00a7d6d3f480e24128327f06d198621bc1b7814ef5c7cd231dc797d` intacto. Índice e snapshot em `artifacts/projected_move_20261101/development-checkpoint.json` e `source_checkpoint`. Objetivo completo ativo.

## Mudança

O negativo `negative-baseline/result.json` reproduziu a recusa do movimento misto nos fontes congelados exatos do EXE instalado. Agora uma seleção pode combinar membros visíveis de composições e clipes comuns. Cada membro lógico tem uma âncora na sua fonte; todos recebem o mesmo deslocamento no relógio principal. O membro clicado conserva o ponto agarrado; outros membros usam o centro do maior fragmento visível. Pares A/V e grupos de seleção são expandidos, deduplicados e verificados antes de mover.

O solver aplica correções simultâneas em uma cópia do projeto, evitando que a ordem de seleção decida o resultado. Revisão, sequência, identidade e travas dos membros/pais são verificadas. Movimento inválido não publica parte da seleção. Um gesto é um commit e um histórico. A prévia não salva: desenha os fragmentos projetados de todos os alvos como retângulos sobre o desenho original. Cruzar nó de velocidade ou recorte pode mudar a duração visível; não presume translação rígida de todas as bordas.

## Precisão reparada e negativos

R1 focado encontrou refazer diferente: `_normalize_clip` arredondava `timelineStart` para seis decimais. A normalização agora conserva o float válido, sem mudar a validação nem o piso zero. Três falhas R1 foram preservadas, não escondidas com comparação aproximada do modelo.

O ensaio de dois donos, reverso e normal a .1×, expôs outros arredondamentos: gesto ROOT, criação do contexto da composição e emendas da cadeia. `slow-diagnosis-r1/trace.json` conserva a oscilação 27.53333/27.53334 que impedia convergência. Gesto projetado conserva a fração real de quadro; contexto e emendas mantêm precisão até a serialização. Os limites de 1e-7 s e undo/redo exato permaneceram. Focados R3/R4 e slow R1 negativos retidos. Cache agora identidade31/segmentos37 para não reutilizar relógios compostos anteriores; caches antigos mantidos.

## Provas mínimas

30 focados atuais e 11 regressões escolhidas passaram, zero skips/falhas/erros; compilação dos alterados e Ruff passaram. Incluem movimento com âncora no membro ou clipe comum, prévia dos alvos, cancelamento, revisão, trava, prefixo negativo, gestos anteriores, seleção/corte, transição independente, movimento comum e restauração de versão. O teste de dois donos move fonte reversa e fonte .1× por um quadro ROOT: a âncora de cada fonte acompanha o mesmo delta em 1e-7 s, com modelo/histórico/undo/redo exatos. É prova de modelo para esse caso, não mídia de toda combinação.

QML R1 atual enviou eventos QtGui/Core somente à janela offscreen. Par azul/880 Hz dentro de pai reverso .5–3.5 s, ganho .25/brilho .1, e música comum/770 Hz. Arrasto no membro áudio +.2 s move o par canônico 2→1.8 e música0→.2. Arrasto seguinte na música +.2 move o par1.8→1.6 e música.2→.4. Os retângulos de prévia dos três membros e suas dimensões foram conferidos antes de soltar, com arquivo do projeto intacto durante o gesto. Pais intactos, uma revisão/histórico por gesto. Sete MP4 480p/120–132 quadros/4–4.4 s/30 fps/H.264/AAC e duas referências FFV1/PCM, decode/FFprobe limpos. RGB máximo .0220694 (<2) e RMS PCM .000221042 (<.002); undo/redo RGB, PCM e modelo exatos, zero erros/avisos QML. Origens e fontes de produto atuais por SHA.

Cache R1 próprio, nove segundos/270 quadros/240p com sobreposição/fade: frio três segmentos renderizados, quente três de três e áudio/arquivo inteiro reutilizados. Dois MP4 duráveis byte idênticos e decode limpo; originais intactos. Total 11 mídias positivas retidas. Nenhuma suíte ampla/integral, stress, corpus, tela, entrada nativa, microfone ou som audível.

## Limites e continuidade

Membro oculto, pai congelado/hold sem inversa, prefixo canônico negativo e posicionamento sem solução estável recusam atomicamente. O dono inteiro continua com a operação própria. Waveform projetado, domínio completo de faixas/donos aninhados, clipboard/colocação e matriz temporal restante ainda abertos. Não há medição de desempenho em projetos longos; prévia resolve em memória. Eventos Qt não homologam mouse físico/Windows/DPI/escuta. Voz e editor completo não aprovados. Achatamento mapped público continua bloqueado. Próximo completar hierarquia/faixas, colocação e prefixo; empacotar o lote funcional com verificação essencial, preservando este checkpoint.
