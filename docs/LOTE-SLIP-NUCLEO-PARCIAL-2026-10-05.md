# Slip — correção parcial do núcleo em 05/10/2026

Estado: **frozen_partial_core_repair**, 425 fontes. O [último pacote com gates privados completos](LOTE-CLIPBOARD-ATOMICO-V2-2026-10-05.md) continua sendo o clipboard V2. Este reparo não foi integrado nem empacotado e não está aprovado como funcionalidade completa.

O baseline imutável tem 11 casos: cinco passaram, seis falharam, zero erros. Slip alterava clipes legados bloqueados e recusava os pares A/V com INVALID_AV_LINK, sem suporte ao deslocamento conjunto. As recusas de parceiro bloqueado também chegavam ao erro de relação após a tentativa de alterar a janela; seus bytes persistidos foram conservados. [Baseline e observações](reports/SLIP-BASELINE-ESTADO-2026-10-05.json).

A correção muda apenas `backend/editor_core/trim_ops.py`: resolve a relação válida, verifica bloqueios de todos os membros e das faixas concretas, calcula o clamp existente e altera as janelas de fonte de ambos sob o mesmo lock, com uma gravação. Tempo/duração de saída, identidades, velocidade, reverse, stream de áudio, ganho e propriedades locais são conservados. Relação malformada e revisão obsoleta são recusadas sem escrita. A validação pública estrita permanece.

Compilação de 385 Python e Ruff dos dois arquivos alterados passaram; 52 focados e 158 afetados com lentos passaram, zero falhas/erros. Os testes incluem limite de fonte, membros alternados, faixas não padrão, reverse/velocidade, falha real de os.replace e preservação de redo existente. Isso não implementa a entrada de histórico própria de Slip nem sua ação desktop.

[Prova de mídia independente](reports/SLIP-REPARO-MIDIA-ESTADO-2026-10-05.json): quatro arquivos preservados, antes/depois em perfil de preview 360p e exportação 480p. A fonte sintética muda imagem/tom no meio: após delta de 1 s da fonte, ambos os membros passam de .3–.9 para 1.3–1.9; vermelho/440 Hz passa a azul/660 Hz. O ordinal 1 e ganho .25 são mantidos, o tom do ordinal 0 (220 Hz) não aparece duplicado, e os arquivos conservam 18 quadros/0,6 s. Pixels em três posições, PCM/FFT, RMS, FFprobe e decode integral passaram. A prova executa o render real do núcleo em perfil privado, fora da árvore congelada e com seu script/hashes registrados; não testa cache nem player de Slip. Não é corpus longo nem homologação física.

## Falta antes de considerar Slip completo

- Comando de histórico próprio, undo/redo completo e ação/slot/entrada desktop com semântica clara de seleção e delta da fonte.
- Prova de cache/player para evitar reapresentar a janela antiga; QML offscreen dos novos gestos, com seleção/playhead/foco, erro e troca de projeto/seq.
- Gate integral próprio e build/bundle/CLI da revisão final; UI empacotada e homologação física continuam separados.

Não foi iniciada uma integral de ~35 minutos com menos tempo disponível na janela. Não transferir a aprovação da candidata clipboard V2 para estas 425 fontes. Completar os itens do núcleo/interface no próximo lote antes de congelar a revisão final, evitando uma integral intermediária e outra duplicada apenas por acrescentar a rota desktop.

[Checkpoint exato](reports/CHECKPOINT-SLIP-NOITE-2026-10-05.json), [roteiro U01/U02](ROTEIRO-COMANDOS-VINCULADOS-U01-U02-2026-10-05.md), [plano mestre](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md). Próximo passo: Completar comando de histórico e rota/ação desktop de Slip com QML offscreen; provar cache/player, depois congelar a revisão final e executar afetados lentos + uma integral/pacote próprios dentro da janela.
