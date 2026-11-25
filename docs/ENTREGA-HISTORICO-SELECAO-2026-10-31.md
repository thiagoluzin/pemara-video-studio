# Entrega técnica — histórico e seleção relevante

EXE instalado `41c5fd39f6cd6bd782db5f2764078e68189e7627814bdecb6eca1a18db5adb44`, 205987356 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-historico`. Backup `D:\Pemara_editor\artifacts\release_history-selection-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-HISTORICO-SELECAO-2026-10-31.json`.

## Resultado

A reprodução original confirmou exclusão/desfazer que recuperava clipes e perdia a seleção. O histórico compartilhado agora captura IDs selecionados em ordem, preservando o primário, junto da sequência. O leitor opcional da interface usa referência fraca e lê apenas estado Python; não retém o controller, não faz chamadas Qt nem escreve durante a captura. Metadata de seleção permanece na sessão do histórico, fora do projeto JSON e dos payloads de restauração.

Undo/redo aplica a seleção após a restauração validada do modelo e a atualização da timeline, somente no projeto/sequência correspondente e sobre IDs existentes. A restauração de seleção respeita vínculos A/V. Captura antes/depois acompanha comandos do gerenciador e snapshots compartilhados. Os resultados explícitos de seleção de split/split-all, aninhar e achatar são gravados no estado correto. Gestos coalescidos mantêm o primeiro estado anterior e o último posterior.

Saltos do painel usam a seleção do último passo efetivamente gravado. Se um passo posterior falhar, não fingem retorno ao início: o modelo e a seleção apresentam o estado parcial que foi confirmado, e o restante continua disponível. Ações exclusivamente de organização da Biblioteca mantêm a seleção atual e o contexto do Fonte, como antes. Nenhum processo ou mídia do usuário foi removido.

## Provas mínimas

21 focados (20 finais + um complemento do sink efetivo) passaram, sem falhas/erros/skips, 14.74 s, nos bytes congelados de 526 arquivos. Abrangem exclusão múltipla, ordem/primário, corte, salto, gesto, aninhamento, falha de gravação e retry, salto parcialmente recusado, troca/reabertura de projeto, ambos os membros de um par A/V real, falhas de escrita parcial/fsync/replace, atalhos, botões QML e histórico da Biblioteca. O complemento leu o frame do sink efetivo do Programa após Ctrl+Z/seek: vermelho em PTS 1 s, sem screenshot, com duração 4 s e seleção restaurada. Índice `artifacts/history_selection_20261031/focused-acceptance-v2.json`. Compilação/Ruff e bundle CodeType/QML/JS exatos passaram.

A jornada do próprio EXE excluiu três clipes selecionados em ordem deliberada, ocupando uma entrada; botões reais do painel desfizeram/refizeram e um salto restaurou modelo idêntico, seleção/primário e duração 5.2 s. A imagem restaurada foi conferida na prévia e no export retidos: 156 quadros/5.2 s/H.264/AAC, 120 vermelhos+36 azuis, áudio 440 Hz/ganho unitário em ambos os trechos de vídeo, FFprobe e decode completo. Originais, backup, configurações e pacote por SHA.

Negativo `original-r1` preservado: o teste da seleção múltipla falhou nas fontes anteriores porque a lista restaurada era vazia. `selection-r1` e `selection-r2` são verificações de desenvolvimento; final-r1 é o gate focado desta árvore.

F04.04 técnico entregue. A prova não constitui corpus de todas as ferramentas/transições/animações, aprovação física/auditiva ou persistência do undo entre processos. F04.01/F04.02/F04.06 e editor completo seguem abertos. Sem tela/entradas nativas/microfone/som audível, integral, afetados amplos, corpus ou stress.
