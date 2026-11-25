# Entrega técnica — abertura, projetos, Sem IA e diagnóstico

EXE instalado `b162b9c67873bbbd60386c030a8b83f32271ea08d5c9e63d092efb5d6eba4470`, 206078737 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-abertura`. Backup `D:\Pemara_editor\artifacts\release_onboarding-support-20261031-r4\root_before`. Recibo `docs/reports/ENTREGA-ABERTURA-DIAGNOSTICO-2026-10-31.json`.

## Alterações

Escolher Sem IA cancela a sondagem local pendente do assistente; fechar o assistente também cancela o timer. O núcleo retorna lista vazia nesse modo, sem agendar sondagem ou anunciar modelos antigos em cache. Pedidos assistidos/autônomos, start_assistant e assist recusam AI_DISABLED antes de criar job/thread ou interpretar o pedido. Campo/botão do copiloto ficam desabilitados e a mensagem explica a escolha, sem alegar incapacidade do hardware nem exigir nuvem.

Logs passam pelo formatador que remove credenciais após montar argumentos e traceback. Chaves configuradas e alteradas são registradas apenas em memória, incluindo formas URL-encoded; campos sensíveis, autorização, userinfo de URL e formatos usuais de chaves são removidos. Leitura inválida da configuração não desativa os logs. Falhas de comandos da timeline registram operação, projeto, código e traceback.

Configurações → Exportar diagnóstico salva um ZIP com logs sanitizados e resumo técnico do projeto/ferramentas. Logs antigos são tratados novamente. Configuração, ambiente, projetos e mídia não entram. O export usa staging na pasta escolhida, flush e publicação sem sobrescrever arquivo existente; falha remove só seu staging. Diagnóstico continua disponível se o projeto ativo estiver inválido. Limite de logs de 32 MiB; redirects/symlinks de logs são recusados/omitidos.

## Evidência mínima

25 casos focados únicos têm aprovação em seus escopos: 24 passaram no conjunto final-r4 e o único caso reprovado (formato personalizado/FPS fracionário) passou sozinho em fractional-format-isolated-r1, nos mesmos bytes. O conjunto final-r4 **não está aprovado**: reportou avisos de QML envolvendo métodos de CaptionController. Causa específica não atribuída; não declarar corrigida. Sem alterações entre o negativo, o caso isolado e a candidata. Compilação/Ruff e bundle CodeType/QML/JS exatos dos 544 arquivos congelados passaram.

A jornada própria do EXE começou em perfil novo sem configuração. Escolheu e salvou Sem IA, sem conta/modelo/rede Python; verificou campos de copiloto desabilitados, recusas assistida/autônoma/API e ausência de jobs/alteração de projeto. Criou 1920×1080/30, 1080×1920/25 e 1440×1440/29,97 pelo formulário; outro controller releu os mesmos ajustes do disco. O perfil é privado; os runtimes/configurações principais permaneceram iguais por SHA.

FFmpeg/FFprobe reais responderam com versão válida. Caminhos ausentes foram impostos apenas à suite privada; banner e diálogo mostraram indisponibilidade/instruções, enquanto abrir projeto e Configurações continuou funcionando. Depois foram restaurados e verificados. Fonte real foi inserida sem IA, duplicada pelo botão (com revisão fresca), com mídia independente; cópia renomeada apareceu em recentes. Nome vazio/incorreto não confirmou exclusão, cancelar preservou JSON e mídia; nome exato removeu somente a cópia privada, mantendo fonte e original. Cancelamento do diálogo de duplicação também passou em caso focado.

O provedor local de QA foi configurado deliberadamente em 127.0.0.1:1 e suas conexões bloqueadas só no processo. A camada retornou OFFLINE; edição manual de volume e undo continuaram. Sondagens do modo local foram aguardadas antes de voltar a Sem IA; nenhum job de IA foi criado. Isso não diagnostica o Ollama da máquina nem avalia inferência.

O handler real do seletor de diagnóstico recebeu URL local com acento; ZIP foi conferido, preservando operação/projeto/traceback/jobId e removendo sentinelas de API, bearer, segredo opaco e log legado. Repetir o mesmo nome foi recusado sem alterar o ZIP. O seletor nativo não foi aberto fisicamente. Programa no sink efetivo vermelho em PTS 1.000 s. Prévia/export retidas: 60 quadros vermelhos/2 s/H.264/AAC, export 854×480, FFT 440 Hz, ganho unitário dentro de 4%, FFprobe e decode completo.

Negativos preservados: original-r1 vazava credenciais; original-r2 sondava após escolher Sem IA; no-ai-dispatch-original-r1 atingia dispatch indevido nos modos assistido/autônomo. focused-r1 expôs fsync em descritor somente-leitura no Windows, corrigido para r+b. source-r1/r2/r3/r5/r6 conservam erros de premissa do harness (dependência requests inexistente, desvio do botão com revisão fresca, nome de propriedade, fallback de catálogo e contagem parcial de sondagens locais). r1 de preparo falhou Ruff; r2 não foi compilado; r3 tem build real, mas ficou sem instalação após o negativo de dispatch e não aprova os bytes novos. r4 é a candidata entregue. final-r4 conserva seu negativo QML.

F01.01–F01.04, F11.01 e F15.05 entregues tecnicamente no alcance descrito. Sem tela, entradas nativas, microfone ou som audível, integral, afetados amplos, corpus ou stress. Sem aprovação física/auditiva; demais critérios e editor completo continuam abertos.
