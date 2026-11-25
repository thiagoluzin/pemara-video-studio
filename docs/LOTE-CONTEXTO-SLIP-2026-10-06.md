# Slip: recusa de diálogo obsoleto — 06/10/2026

Lote privado posterior ao reparo de release de 430 fontes. A raiz, o EXE principal, a candidata anterior e seus relatórios permanecem preservados. Este documento registra avanço parcial; não aprova a versão integrada nem a janela física.

## Defeitos reproduzidos

Na cópia `source_slip_context_baseline_v3_20261006`, os casos executados individualmente reproduziram duas aplicações indevidas: diálogo aberto no projeto A foi aplicado no projeto B com o mesmo ID de clipe; diálogo aberto antes de uma alteração externa foi aplicado na revisão nova. Nos dois diagnósticos, os precondicionamentos passaram e `apply()` devolveu `True`, quando deveria recusar preservando os bytes e o histórico.

O ensaio de teclado real passou: vírgula, números, seta e Enter funcionaram, sem acionar edição ou mover o playhead. Nenhuma mudança de foco foi feita para corrigir uma hipótese não reproduzida.

Os primeiros baselines conjuntos também produziram access violation nativa de Qt durante a criação da cena seguinte. Suas árvores próprias foram encerradas e os relatórios negativos conservados. Os três casos isolados terminaram normalmente. A origem dessa instabilidade do ensaio não está completamente classificada; aprovação de testes posteriores não apaga esses registros nem comprova estabilidade da janela Windows. Os primeiros casos de projeto/seqüência usaram o representante do par A/V de forma incorreta; a prova de identidade foi corrigida usando um clipe individual com ID preservado.

## Correção

Em `source_slip_context_repair_v1_20261006`, o diálogo captura uma sessão opaca com projeto, sequência, revisão e alvo. Cancelamento, fechamento, troca de projeto e aplicação bem-sucedida encerram a sessão. Aplicação obsoleta recusa antes de escrever; o comando também confere a revisão observada, protegendo a corrida entre validação e execução. A checagem de revisão do núcleo permanece ativa.

A chamada direta anterior de `slipSelected(delta, alvo)` continua disponível; a rota QML usa a sessão de três argumentos e exige um token não vazio. Um ensaio adicional reproduziu falha no reparo intermediário: reabrir com modelo obsoleto deixava o diálogo anterior sem token, permitindo a chamada legada. Corrigido antes do congelamento: a recusa fecha o diálogo e `canApply` exige a sessão. O deslocamento continua em segundos da fonte, sem quantização pelo relógio da timeline. Não foram alterados roll/slide/extend/rate stretch ou junção de pares neste lote.

## Gates e falha da integral

- Compilação Python/Ruff R5: aprovada.
- Focados R5: **59 aprovados**, nenhuma falha, erro ou skip. Incluem projeto com ID repetido, alteração externa, mudança de sequência com retorno, corrida antes do commit, cancelamento/reabertura/replay, número inválido corrigido, falha de gravação durável com redo preservado e nova tentativa, abertura recusada sem fallback para a API legada, teclado real, contratos antigos de Slip, QML e slots.
- Afetados com lentos R1: **849 aprovados**, na revisão intermediária anterior à última guarda do diálogo. R2: **850 aprovados**, sem falhas, erros ou skips, em 709,84 s, na revisão final; R1 não aprova os bytes novos.
- Congelamento: **431 fontes**, quatro diferenças em relação ao reparo de release; manifest `SLIP-CONTEXT-V1-FONTES-ESTADO-2026-10-06.json`.
- Integral própria R1: **reprovada**, 3.171 aprovados, uma falha, nove skips e 92 subtestes aprovados, em 2.104,69 s. A falha foi `test_quality_cache_invalidation_cancel_and_project_switch`: após cancelar, o estado ficou `error` em vez de `canceled`. Estes mesmos bytes não estão aprovados para pacote. Build/bundle/CLI e prova de mídia Slip: pendentes.
- Diagnóstico separado nos mesmos bytes: o caso isolado passou; a repetição do módulo inteiro também passou em oito casos. Isso não transforma a integral reprovada em aprovação nem identifica a origem da falha. A guarda de cancelamento/eventos tardios será exercitada e reparada em outra cópia privada.

Relatórios prefixados `SLIP-CONTEXT-V1` em `docs/reports`. Os gates R1/R2 negativos e o baseline V1/V2/V3 permanecem disponíveis. O checkpoint final deve identificar os hashes exatos usados, os skips da integral e os limites do pacote.

Continuação em outra cópia: o [reparo de cancelamento](LOTE-CANCELAMENTO-PREVIA-2026-10-06.md) congelou 432 fontes, com 31 focados, 440 afetados lentos e prova de arquivos Slip/undo/redo aprovados. A prova R1 negativa comparava com revisão anterior à exportação; R2 preservou a exigência de incremento unitário e passou. Integral e pacote próprios continuam pendentes na revisão de 432 fontes. A integral reprovada de 431 continua reprovada; não apagá-la nem transferir o passe do release de 430.

Próxima ação: integral combinada dos 432 fontes em janela suficiente, depois pacote. Depois dos gates, R03 começa pelas recusas e integridade da junção e pelas rotas temporais restantes. SAPI/neural, corpus completo, homologação física e integração na raiz continuam separados.
