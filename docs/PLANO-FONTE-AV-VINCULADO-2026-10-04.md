# Próximo lote do Fonte: vídeo e áudio em faixas separadas

**Checkpoint diurno de 04/10 — A/V vinculado, V2:** 419 fontes congelados; montagem separada/Só áudio, seleção e edição conjunta/histórico exercitados, Source compacto corrigido após regressão V1 preservada. directed=passed; affected=passed; integral=passed; build=built; cli=passed. Correção posterior do undo de vínculos danificados em outra cópia, fora do pacote V2: directed=passed; affected=passed; integral=not_run; build=not_run. Raiz/EXE preservados, sem promoção nem editor completo. [Estado e limites atuais](LOTE-FONTE-AV-VINCULADO-DIA-2026-10-04.md). Checkpoints abaixo são históricos.

A candidata de 411 fontes leva o áudio escolhido do Fonte ao clipe de vídeo e à prévia/exportação. O áudio ainda é embutido nesse clipe. A cópia posterior de 412 fontes acrescenta Home/End contextuais e reinício após End; seus estados de teste são independentes, sem pacote/integral herdados. Este documento define a próxima implementação do F03, não certifica um recurso existente.

## Contrato a entregar

O usuário escolhe uma faixa de vídeo e uma faixa de áudio compatível. Inserir/Sobrescrever cria os dois membros com a mesma origem, idioma/ordinal, In/Out, início na timeline e mapa temporal, em uma única ação de histórico. A prévia/exportação toca esse áudio uma vez. A relação entre os membros fica explícita, persiste ao reabrir e permite desvincular sem apagar nem silenciar o áudio separado.

Vídeo sem áudio e imagem continuam produzindo somente o membro visual. Áudio puro continua usando uma faixa de áudio. Chamadas antigas de cinco, seis e sete argumentos do Fonte conservam o comportamento atual. O modo de faixas separadas deve ser explícito, sem mudar silenciosamente projetos antigos ou destinos salvos.

## Dependências conferidas no código

- `backend/editor_core/common.py`: `ClipInsert`/`ClipOverwrite` e schemas; `ClipCreate.audioLinked` atualmente controla o som embutido do vídeo. Esse booleano não representa uma relação entre dois clipes.
- `backend/editor_core/timeline.py`: `insert_clip` e `overwrite_clip` hoje montam um clipe, validam/aparam/deslocam a faixa e salvam o projeto. A inserção usa `_edit_track_ids`/Sync Lock; o overwrite opera no destino concreto. O par deve ser planejado e validado antes de qualquer gravação, com deslocamentos/aparas calculados uma vez.
- `backend/editor_core/edit_commands.py`: `InsertClipCommand`/`OverwriteClipCommand` e histórico. O par e os vizinhos afetados precisam entrar na mesma ação, preservando alterações não pertencentes à ação e recusando conflitos de undo/redo.
- `desktop/controllers/timeline_controller.py`: slots de faixa/range, seleção, split/trim/delete/ripple e snapshot. `selectClip` atualmente chama `select_only`; compartilhar apenas `groupId` não prova seleção/edição conjunta.
- `backend/editor_core/trim_ops.py`: `group_clips` guarda `groupId` e `ungroup_clips` remove esse campo. Agrupamento genérico não é contrato suficiente para cortes que geram dois novos pares, trim, ripple, bloqueios e unlink de A/V.
- `backend/editor_core/timeline.py`, `render.py`, `render_graph.py`, preview/cache, áudio e mapas temporais: impedir áudio duplicado, conservar ordinal e identidade de cache; manter pares corretos em retiming, split e composição aninhada.
- `desktop/qml/SourceMonitor.qml`, `Main.qml`, `Timeline*.qml`, `Inspector.qml`: destino de áudio, guarda de faixa/projeto/revisão, indicação do vínculo, seleção contextual e ação de desvincular. Não reutilizar o controle antigo de áudio embutido com outro significado sem distinguir os dois modos.

## Ordem de implementação

Pré-requisito descoberto e implementado somente no rascunho posterior: a normalização antiga exigia asset.kind=audio nas faixas voice/music/sfx. O contrato opcional mediaComponent=audio permite referenciar o áudio de um vídeo com som, mantendo arquivo, identidade e ordinal originais; contratos legados conservam a recusa. Não representa vínculo entre dois clipes. Os 13 focados passaram, incluindo exportação real, histórico, cortes e recusas; direcionados/afetados possuem estados independentes no checkpoint. Integral, pacote e exposição desse modo na UI continuam pendentes.

1. Definir uma relação persistente de A/V distinta do booleano legado e dos grupos de composição; incluir migração compatível, normalização e consulta dos membros. A relação deve distinguir cada par resultante de um split.
2. Implementar o planejamento atômico do insert/overwrite nas duas faixas. Validar ambos os destinos, mídia/áudio, limites de clipes, bloqueios, revisão e colisões antes de salvar. Não encadear duas operações públicas que podem gravar metade do par.
3. Conectar uma ação de histórico e os contratos opcionais dos slots, sem alterar os overloads existentes. Testar falha de disco, conflito de revisão e desfazer/refazer após alterações independentes.
4. Implementar o comportamento conjunto de seleção, arrasto, split, trim, ripple e delete; definir a política de parceiro bloqueado e unlink explícito. Não declarar o vínculo pronto enquanto essas operações puderem causar deriva.
5. Conectar os controles reais do Fonte e a indicação na timeline; verificar janelas normal/mínima, popup/foco, troca de projeto, mídia ausente, proxy/religação e faixa removida.
6. Validar prévia/exportação, afetados com lentos, uma integral do lote combinado, build/bundle e protocolo do EXE. Homologação física permanece interrompida após Esc e depende da resposta humana prevista no checkpoint.

## Plano concreto da transação seguinte

`insert_clip` e `overwrite_clip` hoje carregam/revisam o projeto sob lock e salvam ao final. A implementação do par deve operar sobre uma cópia desse projeto: normalizar membro visual e membro audio/mediaComponent, validar os dois destinos e planejar as aparas antes de chamar `_save_project` uma única vez. O membro visual deixa de fornecer som embutido nesse modo; o membro separado leva o ordinal original. O booleano legado não deve ser usado como identificação do parceiro.

Para insert, `_edit_track_ids` recebe a união dos dois destinos antes de adicionar acompanhantes Sync Lock. Cada faixa concreta é partida/deslocada uma única vez; encadear dois inserts deslocaria acompanhantes repetidamente e incrementaria revisão/histórico mais de uma vez. Conferir `MAX_CLIPS` após computar todas as caudas e os dois membros. Para overwrite, calcular a união dos remanescentes das duas faixas e verificar bloqueios de todos os vizinhos atingidos antes da gravação.

`EditCommandManager.execute` já captura uma ação e faz commit depois do comando: o comando novo deve chamar a transação inteira, sem duas ações filhas com salvamento público. `_save_project` usa `_atomic_json` e grava versões depois; simular a falha antes do replace e exigir bytes/revisão/histórico inalterados. Essa prova de atomicidade ainda não foi executada para pares.

`split_clip` duplica hoje um único clipe, gera ID para sua cauda e mantém metadados por clone. Para um par, ambas as janelas precisam ser cortadas no mesmo instante, com uma relação para as duas cabeças e outra para as duas caudas; copiar a mesma identificação aos quatro membros causaria ambiguidade. Aparar/mover/deletar também precisa resolver os parceiros antes da validação de bloqueios. A seleção QML deverá mostrar os membros resolvidos pelo controller, pois `select_only` atual não os inclui automaticamente.

## Provas mínimas

Usar mídia real com quadros identificáveis e dois idiomas/tons distintos. Comparar o par com uma referência independente após insert/overwrite, split, trim, movimento/ripple, delete, undo/redo, reabertura e unlink. FFprobe deve confirmar uma única saída de áudio, duração/FPS/resolução; quadros e FFT devem confirmar o mesmo recorte e idioma, sem duplicação nem deriva maior que um quadro. Incluir origem VFR/29,97 FPS e temporais reverso/rampa/freeze antes de encerrar o contrato amplo.

Casos de recusa precisam provar que o arquivo do projeto e os arquivos de mídia anteriores permanecem íntegros: destino inválido/bloqueado, ordinal ausente, revisão antiga, projeto trocado, mídia removida, falta de espaço/erro de gravação e colisão com membro bloqueado. Regressões devem cobrir projetos legados com áudio embutido e os comandos atuais de agrupamento/Sync Lock.

A cópia privada de 415 fontes implementa somente a transação inicial: SourceAVAssembly/assemble_source_av cria membros visual/áudio em uma gravação, uma ação de histórico e um deslocamento da união Sync Lock. Os 25 focados passaram, incluindo colisões/aparas em ambas as faixas, bloqueios, origem sem áudio, limite de clipes e falha antes do replace. FFprobe, pixels, FFT e RMS conferiram os exports insert/overwrite e velocidade 2, sem áudio duplicado. Gates próprios estão no checkpoint; integral/pacote pendentes. Nenhum slot/QML oferece esse modo ainda.

O recurso amplo de A/V vinculado não está pronto. avLinkId/avLinkRole são metadados iniciais do rascunho, ainda sem normalização/migração abrangente nem seleção, movimento, split/trim/ripple/delete/unlink conjuntos. A próxima revisão deve tratar esses pontos antes de expor o par. Não usar a chave Jev no editor; uma revisão semântica do agente é auxiliar e não substitui decoder, arquivo final, histórico ou interface.

## Cuidados confirmados para a revisão seguinte

O refresh de timeline_controller hoje não envia avLinkId/avLinkRole/mediaComponent ao modelo QML. TimelineClip rotula A/V LINKED/UNLINKED exclusivamente por audioLinked: o membro visual do par, corretamente sem som embutido, apareceria com o rótulo antigo de desvinculado. Propagar o contrato novo e distinguir os estados na interface antes de expor a montagem separada. A ação antiga setAudioLinked continua tendo significado de áudio embutido e não deve remover um parceiro.

Os métodos legados de split e as caudas geradas por insert/overwrite clonam os metadados do clipe. Isso conservaria a mesma avLinkId em três/quatro membros. A implementação vinculada precisa planejar ambas as metades e atribuir relações distintas, com validação do parceiro e bloqueios antes do save. Também precisa resolver pares nos dois destinos quando uma montagem posterior corta um par existente; os testes iniciais de colisão usam vizinhos legados, não aprovam esse caso.

Definir validação idempotente por sequência: relação com exatamente um membro visual e um áudio, mesma origem/ordinal/janela/mapa temporal/início, destinos compatíveis e IDs únicos. Para vínculo órfão/inconsistente vindo de restauração/importação, preservar mídia e clipes, recusar a edição conjunta ou oferecer desvinculação explícita; nunca adivinhar um terceiro parceiro nem remover conteúdo. Persistência e undo/redo devem conservar uma relação válida sem normalização que altere silenciosamente a ação.

Uma cópia posterior de 416 fontes corrigiu a API move_clip_to_track entre tipos de áudio: atualizar só trackId fazia _ensure_tracks retornar a faixa anterior. Atualiza também o papel track para o tipo do destino. Seis direções Voz/Música/Efeitos e export 480p com português no pan esquerdo do mixer Música passaram nos sete casos novos, junto dos 15 antigos de trilhas. Isso não implementa movimento dos dois membros; controles/gestos da UI e regressões de edição vinculada permanecem no contrato seguinte.
