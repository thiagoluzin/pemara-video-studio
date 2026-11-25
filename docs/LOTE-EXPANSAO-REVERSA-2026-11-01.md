# Expansão reversa com relógio preservado — 01/11/2026

WIP em fontes, sem pacote/EXE/instalação. Índice artifacts/reverse_expansion_20261101/development-checkpoint.json. EXE a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab preservado. Objetivo completo ativo.

## Correção

O negativo anterior reverse-r1 mudou33quadros antigos ao estender a entrada. Agora o trecho original conserva seu próprio trim/reverse/PTS e os handles adicionais são preparados em ramos separados antes do retiming comum. interleave ordena esses quadros no relógio original, inclusive timestamps negativos; não concatena reajustando a origem nem reconstrói uma cadência por FPS médio. A primeira borda física vem do probe limitado já existente. Preprocessamento de movimento/enquadramento fica antes da divisão; efeitos comuns/curvas continuam no caminho compartilhado. Isso implementa a preservação do corpo, mas não aprova todas essas combinações por inferência.

Interleave não carrega a duração de EOF do decoder original. A primeira tentativa perdeu o último quadro (reverse-r2,66/67). eof_action=pass e quota finita recuperaram a entrada. A verificação inicial de corpo nas saídas tail-final/vfr-final passou com79quadros, mas não provava os80requeridos; esses relatórios foram preservados como parciais superados, não como aprovação de duração completa. O renderer agora sustenta o último quadro observado pelo restante da quota CFR explícita após fps e antes de trim. A referência independente confirmou também esses quadros finais; não é preenchimento aceito só por contar quadros.

## Provas mínimas próprias

19focados finais/compilação/Ruff passaram sem falhas/erros/skips: grafo reverso/três ramos/PTS obrigatório/quota, matemática de expansão, origens assinadas e regressões de Slip. Ruff inicialmente apontou zip sem strict, corrigido antes dos bytes finais.661fontes; quatro existentes modificadas, um módulo e um teste novos.

Fonte sintética testsrc2,30fps/1.3×, expansão fracionária.413579s: entradaCFR67quadros, saídaCFR80quadros e ambas as bordasVFR80quadros. Fonte VFR com96PTS observados (descarta um em cada5quadros), sem substituir por FPS médio. Sete renders reais FFV1 duráveis (dois por caso e redo adicional noVFR), FFprobe/decode limpos e corpo anterior EXATAMENTE igual em todos. Duas operaçõesVFR, undo/undo/redo/redo restauram clipes exatos, e novo render após redo tem RGB exato.

Referência independente tabulou PTS reais, ordinal de conteúdo invertido e grade30fps em Python, sem usar reverse_sampling ou os filtros do produto. Uma referência FFV1 de todos os quadros de cada fonte foi escalada separadamente para854×480; cada quadro de cada saída, incluindo handles novos e fim sustentado, foi comparado com o ordinal previsto. ErroRGB médio0, nenhum quadro diferente, nas três jornadas. Dez arquivos positivos mantidos (sete renders +três referências de fonte), além de todos os negativos/superados. Fontes de produto e mídias originais por SHA. Não houve MP4/AAC/escuta nesta prova: é vídeo sem perdas pelo núcleo, não aprovação do pacote.

## Continuação e limites

Conferir A/V não silenciado e prévia/rotas QML atuais, depois completar ações/gestos mapped/root-clock/clipboard/Fonte/ordinais e próprio pacote/migração. Não habilitar Achatar mapped público por esta prova. Outros timebases/VFRs/rotação/codecs/interpolação/movimento/entrada virtual composta não estão aprovados por estes casos. Reverse ainda exige memória do decoder/ramos; não há prova longa de desempenho/cancelamento. Cache27/33 mantido. Sem tela/entradas/microfone/som/integral/afetados amplos/corpus/stress. Voz, avaliações físicas e editor completo seguem abertos.
