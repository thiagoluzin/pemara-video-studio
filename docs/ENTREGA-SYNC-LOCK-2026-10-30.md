# Sync Lock por membro — 30/10/2026

EXE instalado SHA-256 `1b57aa93397b5a4274a3d76110acbaedc05120e0bbcfa0ea178320747bb4ef78`, 205748279 bytes.
[Recibo](reports/ENTREGA-SYNC-LOCK-2026-10-30.json).
Base completa: `entrega/PemaraVideoStudio-2026-10-30-synclock`.
Backup: `artifacts/release_sync-scope-20261030-r1/root_before`.

Uma edição em vídeo encontrava um par A/V posterior e ativava a faixa inteira do parceiro. Com isso, também deslocava áudio independente com Sync Lock desabilitado; uma trava desse áudio podia recusar a edição válida. No trim não vinculado, havia ainda deslocamento apenas do vídeo posterior e recusa pela validação A/V. Ambos os negativos foram reproduzidos e preservados.

O núcleo agora calcula os IDs dos clipes diretamente atingidos e seus parceiros. Exclusão, fechamento de vazio, ripple trim, inserção e sobrescrita usam esse conjunto, sem habilitar a faixa inteira do parceiro. Inserções e cortes de seguidores preservam identidades A/V nas duas metades. Uma colisão nova com conteúdo independente recusa sem gravar; no fechamento de vazio, a distância comum é limitada pelo conteúdo estacionário. Travas dos membros e de suas faixas continuam obrigatórias.

68 casos únicos focados aprovados, sem skips/falhas/erros: escopo, travas, colisões, vazio seguro, histórico, Source A/V e uma jornada QML de botão/teclado. A janela real do EXE em perfil offscreen executou ripple delete pelo controlador, undo e redo em uma transação; o par passou de 2 para 1 s e o áudio independente travado permaneceu em 4 s. Prévia e exportação retidas: 150 quadros/5 s, 30 vermelhos/120 pretos, H.264/AAC, tom 660 Hz em 1–2 s e 4–5 s, silêncio nas lacunas; FFprobe e decode completos. Exportação 854×480. Sem escuta.

Compilação/Ruff, congelamento de 478 fontes, bundle CodeType/QML e jornada do EXE passaram. Bytes instalados iguais aos ensaiados, backup verificado e quatro configurações de runtime preservadas. Sem suíte ampla/corpus, tela, microfone ou áudio audível. R1 da jornada tinha expectativa incorreta de upscale de projeto 320×240; R2 usa mídia/projeto 854×480, sem mudar a política do produto.

P315 e F04.03 entregues tecnicamente neste escopo. Aceite físico/auditivo, outras rotas e os demais critérios do editor não são aprovados por inferência. O objetivo completo permanece ativo.
