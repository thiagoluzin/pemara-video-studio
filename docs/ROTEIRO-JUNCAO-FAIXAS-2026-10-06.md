# Próxima triagem R03: integridade da junção

Preparação original por leitura durante os gates do contexto Slip. **Atualização de 07/10:** as duas hipóteses de trava/faixa foram reproduzidas em baseline privado válido, inclusive por clique QML. O reparo V2 passou compilação/Ruff e 220 focados; gates restantes têm estado próprio no [lote de execução](LOTE-JUNCAO-FAIXAS-2026-10-07.md). As seções de preparação abaixo são históricas.

O método `TimelineMixin.join_clips` consulta `_recusa_travado` por clipe e compara `track`, mas a leitura não encontrou verificação de trava de faixa concreta nem igualdade de `trackId`. Outras edições usam `av_links._editable`/`_edit_track_ids` para essas travas. Hipóteses a reproduzir na próxima cópia privada: junção consumindo clipes de faixa travada; junção de dois trechos do mesmo asset e mesma categoria, mas em faixas concretas diferentes. Comparar bytes, revisão, IDs, histórico e redo antes/depois, com controles positivos destravados na mesma faixa.

1. Copiar a revisão final do Slip após fechar seus gates; guardar SHA das fontes e relatórios anteriores. Não partir da raiz ou do protótipo antigo.
2. Criar diagnóstico com mídia real gerada, dois recortes contíguos da fonte e da timeline, vídeo e áudio individuais. Testar trava no primeiro/segundo participante, faixa concreta, faixa alternativa, revisão obsoleta e sucesso sem trava. Acrescentar texto/legenda quando o contrato permitir junção.
3. Somente após reproduzir, corrigir a recusa no núcleo, reutilizando a política determinística de trilhas. Não alterar permissões, não deslocar silenciosamente clipes entre faixas e não desvincular A/V para obter sucesso.
4. Provar bytes e redo preservados em recusa/falha durável, um histórico no sucesso e restauração completa no undo/redo. Exercitar também a ação QML já existente quando possível.
5. Focados/compilação/fumaça, afetados lentos, congelamento, integral própria uma vez e pacote/bundle/CLI. Se a integral não couber na janela, guardar a revisão e seus gates sem aprovação de lote e continuar no próximo horário autorizado.

A junção de pares A/V é um recurso ainda aberto, com recusa segura registrada. Este reparo de trava/faixa não deve ser apresentado como implantação da junção vinculada. Também permanecem por conferir compatibilidade de propriedades/efeitos, ramps/reverse/automação, continuidade temporal, marcadores e grupos. Seguem depois as rotas roll/slide/extend/rate stretch e os demais contratos de R03.

## Mapeamento por leitura em 07/10

O próximo baseline deverá partir dos **432 fontes** de cancelamento da prévia, somente depois de fechar sua integral/pacote. A leitura da revisão congelada localizou a rota real: `Timeline.qml` aciona `joinSelected`; `Main.qml` encaminha `timeline.join`; `TimelineController.joinSelected` ordena a seleção pelo início e executa `JoinClipsCommand`; esse comando passa a revisão para `TimelineMixin.join_clips` por `ClipJoin`. A mesma revisão contém `_edit_track_ids` e `av_links._editable`, com política de trava concreta já compartilhada por outras edições. Não criar nova regra paralela de trava.

Os controles legados de junção/recusa estão em `tests/test_timeline_edicao.py` (seção 10); o controle de recusa ou integridade de dois pares está em `tests/test_linked_commands_contract.py`. Novos contratos devem acrescentar clipes individuais de vídeo/áudio, texto/legenda permitidos, faixa concreta diferente de mesma categoria, trava em cada participante e revisão obsoleta. Para história, preparar um redo real antes da recusa e comparar sua disponibilidade/ação, bytes persistidos, revisão e seleção. No sucesso, conferir uma ação de histórico e undo/redo com os mesmos IDs/propriedades. Exercitar o botão QML existente e, depois, exportar mídia real gerada antes/junção/undo/redo, com FFprobe/decode e áudio conferidos.

Esse mapeamento registrou somente leitura e preparação antes dos ensaios. A execução posterior está separada no [lote de 07/10](LOTE-JUNCAO-FAIXAS-2026-10-07.md), com baseline, reparo, resultados e limites. Não usar o texto histórico como estado atual de aceite.
