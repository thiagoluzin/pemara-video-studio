# R00 — reconciliação e triagem do R3

Continuação do [remapeamento PVS + Voice](REMAPEAMENTO-PVS-VOICE-2026-10-05.md). Esta etapa é leitura de logs/código e preparação do próximo lote. Não executa testes, altera produto, instala dependências ou promove candidata. A execução segue a janela e autorizações do [plano mestre](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md).

## Evidência que já pode ser associada

O cabeçalho do log R3 identifica diretamente:

- Rootdir: `artifacts/composicao_herdada_20261001/source_linked_commands_repair_v1_20261005`.
- Windows, Python 3.13.14, pytest 9.1.1, pluggy 1.6.0; plugins anyio 4.15.1 e xdist 3.8.0.
- 16 workers, 3.158 itens coletados, `pyproject.toml`, diretório `tests`.
- Execução concluída e reprovada: rodapé `29 failed, 3136 passed, 6 skipped`.

O XML preserva nomes/mensagens dos 17 casos-pai reprovados, incluindo 13 subfalhas de blend num único caso. Os números de itens, nós, subtestes e resumo são níveis diferentes, não uma contagem para percentual de produto.

A associação rootdir/revisão nominal está comprovada pelo log. Ainda faltam um estado próprio da execução R3 com exit code capturado, comando/ambiente exatos e manifest de entrada ligado ao instante da execução. O manifest atual íntegro não prova sozinho quais bytes foram usados anteriormente. Não reclassificar o gate como aprovado nem inventar esses campos ausentes.

## 1. SAPI: erro localizado em SelectVoice

Nos dois testes de geração Windows do backend, o CLIXML do erro registra falha de `SelectVoice`: nenhuma voz instalada ou disponível na configuração de segurança daquele contexto. Isso é mais específico que a mensagem geral `VOICE_GENERATION_FAILED`.

O código de descoberta enumera `GetInstalledVoices()` e retorna nomes; a disponibilidade efetiva de uma voz para seleção/síntese precisa ser conferida no mesmo processo/arquitetura/usuário. Não concluir que nenhuma voz está instalada globalmente, nem que toda falha decorre da escrita do WAV: a falha observada antecede essa etapa.

Próximo ensaio autorizado:

1. Registrar executável PowerShell/arquitetura e vozes habilitadas, com nome/cultura no contexto do teste.
2. Escolher uma voz **PT-BR** disponível e executar seleção/síntese em arquivo privado, com timeout e processo próprio.
3. Comparar com a descoberta/seleção do backend e seu ambiente. Erro deve produzir diagnóstico específico, não asset vazio ou fallback não brasileiro.
4. Só então executar os dois testes backend e a jornada QML. Ausência real de capacidade deve ficar explícita; ignorar um teste não aprova síntese ou clonagem.

A jornada QML apenas registra que a operação não concluiu na espera. Sua causa ainda precisa ser correlacionada com job/etapa/processo; não atribuí-la automaticamente ao mesmo erro nem aumentar a espera como correção.

## 2. HyperFrames: perfil do navegador

`engines/hyperframes/sandbox.py::_quadro` inicia o navegador headless com screenshot e timeout de 120 s, sem argumento `--user-data-dir`. O R3 registra acesso negado no Crashpad do perfil pessoal e `Missing headless user data directory`.

Proposta para a cópia de reparo: perfil exclusivo e gravável no diretório privado de trabalho, caminho resolvido, subprocesso próprio e limpeza somente após seu encerramento. Preservar o perfil pessoal do navegador. Confirmar Chrome e Edge quando disponíveis, pixels reais e render de múltiplos quadros; não aceitar somente existência/tamanho de PNG. Revalidar o sandbox e as restrições de rede/scripts. A proposta ainda não foi implementada/testada.

## 3. Blend: destinos compartilhados

`tests/test_blend_modes.py` monta saídas `pvs_blend_<modo>_<vazio>.mp4` diretamente na variável TEMP. No R3, a abertura desses arquivos falha com `Permission denied`.

Há nomes reutilizados entre casos e possíveis execuções; a evidência não distingue arquivo bloqueado, permissão, atributo ou outra colisão. Usar diretório privado por teste/processo, preservar FFprobe/pixels e os 13 modos no contrato. Comparar no contexto R3 e baseline, verificar encerramento dos filhos próprios e saída gravável. Não alterar ACL global nem excluir modos do registro para obter verde.

## 4. Histórico de arrastos

Os dois testes reprovados observam entrada extra ou fragmentação do histórico. O controller usa `coalesce_key` por alvo/parâmetro; o contrato deve considerar gesto, revisão e identidade do alvo, não somente proximidade temporal.

Investigar numa execução isolada e depois sob o paralelismo autorizado: sequência de pressionar/mover/soltar, tempos, chaves de coalescência, entradas e callbacks após persistência. Comparar baseline e candidata antes de classificar regressão. Preservar as asserções de histórico; não aumentar o limite de grupos para absorver a falha.

## 5. Guarda de execução e limites

Foi lido, sem executá-lo, `artifacts/composicao_herdada_20261001/rodar_integral_com_guarda_20261005.ps1`. Ele define timeout por inatividade/tempo total e encerra a árvore do seu processo. Usa pytest com `-n auto --dist loadscope`; isso é compatível com os 16 workers observados, mas não comprova que foi o launcher exato do R3.

Antes de reutilização, preparar helper da janela vigente: calcular prazo até 05:00 com margem, isolar/registrar ambiente e PYTEST_ADDOPTS, capturar exit code/manifest inicial, processo próprio, relatório final e falhas. Falta uma guarda explícita de horário no helper lido. Log parado não comprova deadlock sozinho; registrar diagnóstico do teste/processos antes de encerrar. Limite do launcher não elimina a necessidade de timeouts nos subprocessos dos testes.

## Próximo lote concreto

R00: associação nominal e triagem avançaram, mas associação temporal dos hashes/exit code continua pendente. Na janela autorizada, criar cópia de diagnóstico preservando fontes atuais e baselines, executar os grupos focados acima com ambientes privados, classificar as diferenças e corrigir somente o que foi demonstrado. Depois: afetados lentos → congelamento → integral → pacote/bundle/CLI, sem disputar GPU com voz neural.

Não repetir L00 nem instalar OmniVoice enquanto os gates do editor estão em tratamento. PT-BR, hardware de 16 GB e todos os critérios de conclusão conjunta permanecem.
