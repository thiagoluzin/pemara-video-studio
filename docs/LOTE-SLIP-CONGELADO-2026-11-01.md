# Slip de membro congelado — 01/11/2026

WIP em fontes, não empacotado/instalado. Índice em artifacts/frozen_slip_20261101/development-checkpoint.json. EXE a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab preservado. Objetivo completo ativo.

O negativo anterior era real: hold de2s em mídia10s limitava incorretamente Slip a8s, embora8.5s fosse válido. Para membro congelado de arquivo de vídeo, o núcleo agora observa PTS físicos por consulta limitada, sem inferir pelo FPS médio. Mantém a posição pedida quando existe quadro seguinte; no EOF limita ao último PTS observado, arredondado para baixo a microssegundo. A duração sustentada, identidade, posição e histórico continuam próprios do clipe. Falha de consulta recusa antes de salvar.

O renderer congelado também deixava de encontrar um quadro em VFR se o próximo PTS estivesse além da antiga janela de1/FPS. Agora escolhe o primeiro quadro a partir da origem e limita por contagem de um quadro antes de sustentá-lo. Não preenche a lacuna com um quadro inventado nem muda a duração do hold.

Verificação mínima:22focados únicos sem falhas/erros/skips, incluindo comando da vista mapped sobre membro congelado em arquivo real, uma revisão/histórico, undo/redo e recusa sem escrita na falha. Ruff/compilação passaram. Mídia real do núcleo: sete exports480p/H264/yuv420p/AAC de60quadros/2s, duas referências FFV1/NUT por ordinal observado e fonte esparsaFFV1/PCM mantidos por SHA. Fonte com quadros em0/1/9/9.833s: pedido8.5s conserva8.5 e sustenta ordinal2; pedido além do fim limita9.833 e sustenta ordinal3. Erro médio RGB máximo por quadro1.186319/1.175579; undo/redo/modelo exatos, FFprobe/decode integral limpos. Áudio segue a política silenciosa existente do congelamento, não prova voz.

Negativos focadosR1/R2 conservados: a fixture NUT emitia read_timestamp failed ao buscar; a sonda corretamente recusava. Fixture Matroska passou, sem suprimir o erro da sonda. Isso não aprova busca NUT nem atribui causa específica ao codec. O negativo original de hold foi preservado separadamente.

Limites abertos: consulta síncrona limitada a15s no lock de edição, sem prova de responsividade em mídia longa; fonte de sequência aninhada ainda usa limite legado, não recebe aprovação de EOF por este reparo. Outros gestos mapped/seleção/clipboard/relógio do pai, pacote/migração próprios e voz/editor completo continuam abertos. Não habilitado Achatar mapped público. Cache27/33 mantido. Sem tela/entradas/microfone/som/integral/afetados amplos/corpus/stress.
