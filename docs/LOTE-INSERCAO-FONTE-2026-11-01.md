# Inserção de mídia na fonte de composição — 01/11/2026

Estado: fonte WIP validada, não empacotada/instalada. EXE instalado c2f44ed3... preservado. Índice `artifacts/source_drop_20261101/development-checkpoint.json`; cópia imutável de 690 fontes em `source_checkpoint`. Objetivo completo ativo.

## Implementação e negativos

O negativo R1 reproduziu três destinos internos válidos recusados como faixa inexistente. Agora `previewAssetDrop` e o callback compartilhado do drop QML usam caminho/ID local, token, revisão e sequência para esses destinos. A prévia calcula o início visível no relógio principal; o commit recalcula e confere o destino antes de salvar uma única vez. Não escreve durante a indicação. A ação também está disponível por `addClipFromAsset` quando recebe uma linha interna.

Todos os pais contribuem para o relógio e o sentido. Em reverso, o início visível é ancorado pela outra borda do trecho; a mídia continua inteira na fonte, sujeita ao recorte do pai. A inserção permite sobreposição no destino indicado, sem autoapendar para fora da janela. A posição canônica é resolvida contra o layout composto, e o modelo apresentado deve confirmar a entrada ROOT. Pares/travas/limite de clipes/tipo da mídia e destino são validados. Prefixo negativo, pai congelado, fora da janela e troca silenciosa do vizinho de uma transição recusam atomicamente. Para uma transição que seria reassociada, a mensagem orienta usar outra faixa interna livre.

Faixas personalizadas pertencem à fonte: `_ensure_tracks` não substitui seu ID por um ID principal. Vínculos A/V validam a faixa no próprio contexto; sequências inativas usam seus próprios descritores de composição. Nenhuma faixa principal de mesmo nome é criada para fazer a inserção funcionar. O teste de par A/V em duas faixas internas personalizadas também confirmou corte e histórico.

## Provas mínimas

16 focados finais e cinco regressões escolhidas passaram sem skips/falhas/erros; compilação dos alterados e Ruff passaram. Cobrem normal/reverso/rampa2×, nível externo/interno, faixa personalizada, primeiro asset em canvas vazio, áudio, par A/V personalizado e corte/undo/redo, trava de faixa/pai, revisão obsoleta, plano adulterado, fora da janela, prefixo negativo e preservação de vizinho de fade. Os helpers de indicação permanecem sem escrita; mídia selecionada após commit, um histórico e modelos antes/depois restaurados exatamente.

QML R3 final chamou `TimelineTrack.updateDrop/dropAsset`, o mesmo percurso usado por DropArea, numa engine offscreen. Indicação e retângulo efetivo conferidos em x75/largura60 para entradaROOT.5s/duração.4s. Uma mídia verde/990Hz inserida em faixaV2 interna de pai reverso ficou no canônico2.6; no nível externo, ficou em.5. Grupos e faixas principais intactos. O ganho e o relógio do áudio são distintos conforme o nível, confrontados com referências PCM autoradas. Um commit/revisão por drop e undo/redo RGB/PCM/modelo exatos.

Sete MP4 480p/90quadros/3s/30fps/H.264/AAC e duas referências FFV1/PCM retidos por SHA, FFprobe/decode completos limpos. RGB máximo.0291862 (<2), RMS PCM máximo.000234868 (<.002), zero erros/avisos QML. Origens e produto atuais por hash. A referência da entrada externa é autorada com quatro segmentos (15azuis/12verdes/18azuis/45vermelhos), evitando o quadro extra da referência temporal R1. Isso não aprova entrega de evento nativo de arrastar/soltar no Windows.

Focado R1 de desenvolvimento teve import de MAX_CLIPS no módulo errado; erro preservado e corrigido antes dos positivos. QML R1 aprovou a inserção interna, mas reprovou a referência externa: um quadro verde adicional e formato de cor de fundo inadequado ao caminho em camadas. A suspeita inicial de mudança não local de cor do produto foi refutada: `nonlocal-color-diagnosis.json` mostra amostras reais antes/depois iguais já em R1. Um experimento de formato RGBA foi arquivado, não incorporado; R2 passou com ele, e R3 passou após removê-lo. Renderer, versões e implementação de cache estão byte idênticos ao baseline, cache31/37. Não atribuir correção de cor ao produto nem usar R2 como prova dos bytes finais. Helpers, negativos e experimento conservados; limiares não alterados.

## Continuidade

Faltam modelo de prefixo assinado, clipboard/colocação no relógio correto, comandos de donos internos e ripple/sync-lock nas demais combinações. A inserção preserva os vizinhos de transições existentes, mas não implementa reassociação livre dessas transições. Mídia comprova duas posições em dois níveis/reverso1×; a rampa2× é prova de modelo. Não aprova todas as taxas/rampas, FPS/containers/alpha/HDR, desempenho longo ou matriz temporal inteira. Sem tela/entradas nativas/mic/som, suíte ampla/integral/corpus/stress. Achatar mapped público permanece bloqueado. Voz e editor completo continuam abertos. Próximo completar prefixo/clipboard e empacotar o lote essencial, sem repetir gates válidos sem motivo.
