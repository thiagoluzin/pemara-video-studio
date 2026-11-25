# Comandos vinculados — próxima investigação U01/U02

Leitura realizada em 05/10 na revisão privada `source_multi_atomic_v1_20261005`. Este roteiro descreve riscos e casos de aceite; não declara novos defeitos sem reprodução. Antes de editar, usar o checkpoint noturno para localizar a revisão ativa, que pode ser posterior. A fila continua no [plano mestre editor/voz](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md).

## Rotas e provas necessárias

| Operação | Implementação observada | Próxima prova |
|---|---|---|
| Slip | `TrimOpsMixin.slip_clip` muda o intervalo de um clipe; não há ramo explícito para seu par | Dois parceiros devem receber o mesmo intervalo válido, preservando posição/duração. Testar limites da fonte, clipe/faixa bloqueados e falha de disco |
| Rate stretch | `TrimOpsMixin.rate_stretch` ajusta um clipe | Contrato conjunto de duração/velocidade e áudio; mapear rampas, freeze/reverse e keyframes antes de ampliar |
| Roll | `TrimOpsMixin.roll_clip` escolhe vizinho na mesma faixa concreta | Dois pares adjacentes em vídeo/áudio, corte comum, limites de ambas as fontes, recusa inteira em qualquer parceiro bloqueado |
| Slide | `TrimOpsMixin.slide_clip` modifica o clipe e vizinhos da faixa | Resolver parceiros e vizinhos das duas faixas; conferir duração, gaps, colisões e limites. Mutação em memória não pode virar gravação parcial |
| Extend | `TrimOpsMixin.extend_clip` amplia uma borda individual | Conferir equivalência com trim vinculado, In/Out e disponibilidade da fonte, inclusive faixas não padrão |
| Join | `TimelineMixin.join_clips` verifica compatibilidade de clipes de uma trilha; seleção A/V contém ambas | Definir união de dois pares compatíveis com novas relações válidas. Não retirar áudio nem afrouxar validação para aceitar a seleção |
| Nest/flatten | Controllers usam comandos próprios; composição possui relógio e árvore específicos | Reconciliação com os testes existentes de composição; vínculos internos, audioStream, faixas, história e saída real |
| Ações por transcrição | `deleteTranscriptRange`, `paperEditAssemble` e `removeTranscriptRanges` têm loops no controller | Separar semântica de lote da remoção tolerante a trechos já ausentes; provar atomicidade e histórico antes de alterar contratos |
| Agrupamento | Snapshots de clipboard mantêm `groupId`; remapeamento explícito existente é de relações A/V | Confirmar se grupos/composições copiados devem ganhar identidade própria e se mover a cópia afeta indevidamente os originais |

`nudge_clips` já tem expansão de parceiros e validação de editabilidade quando a seleção contém vínculo. Não reimplementar esse caminho apenas porque outros comandos ainda carecem de suporte. Os gates de exclusão/divisão atômicas e o lote de clipboard têm escopo próprio.

**Alcance de Slip conferido durante o gate do clipboard:** `slip_clip` possui operação no núcleo e endpoint HTTP da suite. Não foi localizada rota correspondente no controller da timeline, no controller de comandos nem no QML desktop desta revisão. Portanto, um teste do núcleo não homologa Slip manual no editor. Inventariar e definir essa ação/atalho na etapa de interface; a montagem por API e a ação desktop precisam de provas próprias. Não substituir a operação por placeholder para preencher a matriz.

## Sequência de trabalho

1. Conferir Git status, hashes e estado dos gates; criar cópia privada da última revisão, preservando as anteriores.
2. Reproduzir primeiro slip/rate stretch em um par com mídia bilíngue real. Registrar retorno, bytes/revisão, relações, seleção, playhead e pilhas. Não confundir recusa estrita de uma relação incoerente com suporte funcional ao comando.
3. Definir política de parceiros, sourceStart/sourceEnd, velocidade/rampa/freeze/reverse, limitação/clamp e identidades antes da implementação. Reusar os contratos existentes de relógio temporal; evitar um segundo motor de retime.
4. Trabalhar com um projeto carregado sob lock e uma gravação/entrada por ação lógica. Falha de validação ou persistência mantém bytes, seleção e undo/redo. Conservar a validação pública estrita de relações.
5. Testar legado + vinculado, pares em faixas distintas, parceiro bloqueado, limite da fonte, revisão obsoleta e sequência/projeto trocados. Para roll/slide, incluir vizinhos com propriedades diferentes e transições/keyframes.
6. Conferir pixels e sinais independentes em preview/export com FFprobe, decode e PCM/FFT. Equivalência dos mapas de tempo não aprova som audível de rampa/reverse/freeze. Registrar política sonora efetivamente aplicada.
7. Focados durante edição, afetados com lentos antes de fechar o item e uma integral por lote congelado; conferir pacote próprio e CLI. A UI empacotada dos novos gestos e a homologação física permanecem gates separados.

Não iniciar outra instalação neural, carga pesada de GPU ou suíte concorrente durante o gate do editor. Às 05:00, checkpoint e parada dos processos próprios; operações longas precisam caber no tempo restante com margem.

## Primeiro item da próxima revisão: contrato e diagnóstico de Slip

Esta preparação é leitura, sem novos testes executados nem alteração de produto. No núcleo atual, `delta` é aplicado ao intervalo da **fonte**, com clamp em zero e na duração do asset. Preservar esse significado na API; definir a conversão de eventual deslocamento visual na interface usando o mapa temporal existente. A leitura também não encontrou verificação explícita de bloqueio no caminho legado de Slip: reproduzir antes de classificar como defeito.

| Caso a executar | Condição e observação obrigatória |
|---|---|
| SLP01 | Clipe legado destravado, delta positivo/negativo: preservar timelineStart, duração de saída, velocidade, faixa, volume e audioStream; registrar a janela final |
| SLP02 | Clipe legado bloqueado e sua faixa concreta bloqueada, separadamente: observar se retorna erro ou altera bytes/revisão. Não aprovar mutação proibida |
| SLP03 | Selecionar só vídeo e só áudio de um par, separadamente: contrato proposto desloca as duas janelas em conjunto e preserva relação/seleção/playhead |
| SLP04 | Parceiro bloqueado por clipe/faixa: recusa integral, bytes e undo/redo iguais ao estado anterior |
| SLP05 | Deltas além do início/fim da fonte: clamp conjunto com a mesma janela e sem inventar mídia; conferir velocidade diferente de 1 |
| SLP06 | Par malformado, parceiro ausente, projeto/expectedRevision obsoleto: erro determinístico, nenhuma escrita; não afrouxar validação pública |
| SLP07 | Falha real de os.replace ao salvar: bytes e redo anteriores preservados; tentar novamente após remover a falha |
| SLP08 | Uma ação no histórico, undo e redo: recuperar os dois membros e seus campos. Se a rota desktop não existe, registrar essa lacuna e implementar o comando/slot/ação próprios |
| SLP09 | Mídia sintética com regiões visuais distinguíveis e áudio bilíngue: slip deve mostrar a região deslocada, tocar só o ordinal escolhido e manter duração em preview/export; pixels, FFprobe, decode e PCM/FFT |
| SLP10 | Keyframes/transições e sequência aninhada: reconciliar semântica com relógio de fonte/saída antes de aceitar. Casos que ainda não sejam suportados devem ter recusa clara, sem perder propriedades |

Criar a cópia de diagnóstico a partir do **último manifest aprovado** indicado pelo checkpoint. Guardar os resultados negativos com seus hashes. Somente depois criar a revisão de correção, com helper noturno para a data vigente; não reutilizar guardas vencidas de 05/10. Uma solução de Slip não aprova rate stretch, roll, slide ou a homologação física da interface.

## Atualização após o diagnóstico e pontos da rota desktop

O diagnóstico foi executado em 05/10: 11 casos, seis falhas, zero erros. A [correção parcial do núcleo](LOTE-SLIP-NUCLEO-PARCIAL-2026-10-05.md) está congelada com 425 fontes: 52 focados e 158 afetados lentos aprovados; mídia variável em quatro arquivos de preview/export aprovada. Não repetir esse baseline. A próxima cópia deve partir desse manifest parcial, mantendo a candidata clipboard V2 como último pacote com gates privados completos.

Leitura dos arquivos efetivos para a continuação, sem implementação desktop neste lote:

1. `backend/editor_core/edit_commands.py`: o protocolo é `EditCommand.run(suite, project_id, revision)` e `EditCommandManager`; criar um comando próprio que chame a operação de Slip com a revisão fornecida. Não executar um loop de comandos para os dois membros. Provar uma entrada de histórico e restauração dos dois membros após undo/redo, inclusive depois de um erro de disco.
2. `desktop/controllers/timeline_controller.py`: seleção é `self._selection.primary` / `self._selection.as_list()`, exposta por `selectedClipId`, `selectedClipIds` e `selectionCount`; `_execute` aplica o comando, emite erro e chama `refresh`. Um par selecionado tem dois IDs físicos e representa um alvo lógico. A primeira ação desktop pode aceitar um clipe legado ou um único par, com recusa clara para vários alvos lógicos; não editar silenciosamente só o primário de uma seleção maior. Um suporte posterior a vários pares exige transação de lote própria.
3. O delta da API é em segundos da fonte. Um controle numérico deve identificá-lo assim e validar número finito. Não passar cegamente por `_quantize`, que usa o relógio da timeline. Um gesto por quadro de fonte precisa do contrato de FPS/PTS e VFR antes de ganhar atalho.
4. `backend/editor_core/shortcuts_store.py`: `DEFAULT_SHORTCUTS` é o catálogo; `CommandController.SUPPORTED` deriva dele. `desktop/qml/Main.qml` usa `commandReason(action)` e `executeCommand(action)`, e o `Instantiator` cria os atalhos. A ação nova precisa chegar a esses pontos e à paleta. Não foi encontrado um esquema genérico de parâmetros nesses controllers; um diálogo de delta precisa ser implementado/testado de fato. Não inventar uma disponibilidade apenas no catálogo. Começar sem atalho padrão evita tomar uma combinação do usuário.
5. O `Shortcut` existente verifica `dialogoAberto`, `campoDeTextoAtivo`, conflitos e foco de saída do Programa. Incluir o eventual diálogo novo na proteção de foco; cancelar, digitar texto, fechar o diálogo, mudar projeto/seq ou perder o alvo não pode editar um clipe antigo.
6. Testar a ação por QML offscreen, não apenas chamando o slot Python. Depois da execução, provar seleção/playhead conservados, histórico coerente, notificação/refresh e nova composição do Programa. Conferir que o cache/player entrega azul/660 Hz após Slip, e volta a vermelho/440 Hz após undo, em vez de reutilizar quadro ou áudio antigos. A prova de render atual ainda não cobre esse caminho.

Fechar essas mudanças e seus afetados antes da próxima integral. A integral de 425 fontes isoladamente não deve ser usada como desculpa para repetir uma integral logo após acrescentar a ação/slot; executar o gate completo da revisão final do lote e seu pacote. Homologação empacotada/física permanece pendente pelas regras de entrada nativa já registradas.
