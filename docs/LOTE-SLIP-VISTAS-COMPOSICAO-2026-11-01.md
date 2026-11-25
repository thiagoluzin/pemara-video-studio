# Slip por vista da composição — 01/11/2026

WIP em fontes, sem pacote/EXE/instalação. Índice artifacts/view_slip_20261101/development-checkpoint.json. EXE a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab preservado. Objetivo completo ativo.

## Implementação

Inspetor oferece Slip da fonte em cada vista. O diálogo informa que altera o membro INTEIRO e suas outras vistas, preservando posição/duração; delta em segundos da mídia, sem conversão pelo relógio do pai. Contexto captura projeto/sequência/revisão/seleção e token da vista. Comando re-resolve vista/membro e cadeados herdados sob lock antes de delegar ao Slip atômico/A-V existente. Pai freeze/hold não exige inventar inversa temporal para alterar a fonte do membro. Split por vista agora também respeita o cadeado herdado do pai/faixa; membro/parceiro continuam guardados pelo núcleo. NaN/infinito/zero/>86400 recusados no comando.

Durante QA, export gravava registro/revisão e deixava timeline desatualizada: R1 caiu na busca de vista; R2 registrou COMPOSITION_VIEW_STALE com timeline8/projeto9. Inspeção confirmou que ExportController não atualizava a timeline ao concluir. Agora o poll concluído atualiza apenas o projeto dono exibido antes de notificar exportFinished. Duas unidades com resposta de job simulada verificam dono/outro projeto e ordem da notificação; não são provas de export real. Jornada final usa jobs reais aceitos pelo ExportController, aguarda done e exige timeline.revision igual ao disco, sem refresh manual do harness.

## Verificação mínima

24focados finais/compilação/Ruff passaram sem falhas/erros/skips: alvo clicado com pais normal/reverse/rampa/freeze e membro freeze em janela interna, uma revisão/histórico, membros independentes preservados, undo/redo, seleção/cancelamento/stale, cadeado herdado em Slip e Split, deltas inválidos e sincronização da revisão após export.665fontes; sete existentes e teste novo.

QML real/offscreen/perfil privado/volume0: botão da vista→diálogo decimal→Aplicar. Dois casos privados mapped (Achatar público permanece bloqueado), pai reverso com delta.25s e pai congelado com delta.5s. Quatro exports antes/ajuste/undo/redo por caso,480p/H264/AAC/90quadros3s, oitoMP4 +duasreferênciasFFV1/PCM NUT duráveis, FFprobe/decode limpos. Erros RGB médios máximos por quadro.01561281/.00478305; RMS PCM.0000742877/0 contra referências manuais independentes. Pai congelado passou de preto para branco nos90quadros, confirmando edição do contribuinte mesmo sem inversa do pai. Undo/redo RGB/PCM/modelo exatos, grupo/posição/duração preservados, warningsQML=[]. Sem tela, entradas nativas, microfone ou áudio audível.

R3 referência FFV1/PCM em Matroska falhou decode/null por DTS repetido na faixa1. Referência final explicita relógio PCM antes dos recortes/concat e usa NUT com timebase de amostras; as duas mudanças não foram isoladas como causa única. Erro e arquivo anteriores preservados; não atribuir a codec do produto, cujos MP4 passaram. R4 passou com refresh manual após export direto; foi superada para o gate de integração pela jornada final via ExportController e novo reparo de atualização. Nenhum negativo foi apagado ou transformado em aprovação.

## Negativo concreto que continua aberto

Ensaio apenas de dados: membro freeze sustentado2s em mídia declarada10s, pedido de fonte8.5s normaliza validamente para sourceStart8.5/sourceEnd10.5/duração2, mas Slip atual grava8.0 por limitar a duração sustentada como se consumisse mídia. Negative frozen-boundary-negative/result.json conservado. A rota nova reutiliza esse núcleo; NÃO aprovar todos os limites de membro congelado. Próximo corrigir essa política e conferir os limites físicos/último quadro por PTS observado, sem inferir VFR por FPS médio.

Depois completar trim/roll/slide/extend/rate/move/seleção/clipboard mapped no relógio correto e próprio pacote/migração. A edição atual é do membro inteiro; editar só uma subvista exige corte/isolamento explícito, não apagamento de conteúdo oculto. Cache27/33 mantido. Não há aprovação de todo aninhamento/codec/interpolação/HDR, tela/voz/editor completo. Sem integral/afetados amplos/corpus/stress. Originais/WIP/EXEs/negativos preservados.
