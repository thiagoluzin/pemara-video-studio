# Seleção na fila normal de exportação —01/11/2026

Baseline2e63df5a2be95d5a1009cf5a9e45fdca9e4378c175a84852f74cb20e0a7a7347 preservado. Turno anterior foi progresso: segurança de publicação instalada. Objetivo completo ativo.

Lacuna concreta: diálogo não oferecia seleção; API export_selected_clips existente é síncrona e tem contrato separado. Agora selectedClipIds do RenderCreate captura seleção antes de enfileirar e passa pela fila/worker normal, opções/resolução/FPS/compressão/legendas, progresso/cancelamento e publicação sem substituir. Seleção vazia/IDs ausentes ou conflitoIn/Out recusam antes do job; nenhuma queda silenciosa para sequência inteira. UI explica incluir áudio/legendas selecionados. Seleção capturada fica estável se usuário troca seleção durante job.

Snapshot privado filtra clipes e mantém relógios de fonte/composição/automação e posições originais; recorta grafo final entre primeiro/último selecionados, preservando intervalos. Dados originais não movidos. Proveniência scope/selectedClipIds na exportação; estimativa de orçamento usa duração da seleção. Modo reseta ao trocar projeto. Não alterar API síncrona histórica neste lote.

Provas de desenvolvimento: cinco casosR1 passaram. R2 ampliado teve oito aprovados/uma falha do harness QML: toggle() troca checked programaticamente sem emitir ação toggled. R3 usou click() de Qt (sem entrada nativa) e passou caso QML nos mesmos bytes de produto. Preservar negativo; não atribuir a render/UI sem prova. Próximo nove congelados (sete novos/dois regressões), compilação/Ruff/bundle e checkpoint próprioEXE.

Seleção real com dois clipes separados por2s gera120quadros/4s, vermelho/preto/vermelho e áudio660Hz/silêncio; In/Out3,2–3,8s gera18quadros/0,6s mantendo relógio. UI QML real escolhe seleção/envia IDs à mesma fila; janela não usa tela. Não aprova matriz completa aninhada/transições/HDR nem todas opções de legenda/áudio por esta amostra; F13.01 permanece parcial. Sem tela/entradas/microfone/som/integral/afetados amplos/corpus/stress.
