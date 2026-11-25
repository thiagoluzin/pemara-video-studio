# Entrega técnica — importação vinculada ao projeto e metadados

EXE instalado: `239cb0442738e568b31bd5c74a9f56cc83c8d87637453c171d3cd4cd2b3a6a66`, 205921406 bytes. Pacote completo: `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-importacao`. Backup anterior: `D:\Pemara_editor\artifacts\release_media-import-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-IMPORTACAO-METADADOS-2026-10-31.json`.

## Resultado

Reprodução original-r1 demonstrou o segundo arquivo de um lote entrando no projeto recém-aberto. O worker lia self._project_id novamente por arquivo e também na geração de prévias. Agora o pedido captura o projeto antes de emitir importStarted, e esse ID acompanha todo o lote. Trocar/fechar projeto solicita cancelamento; cópias já concluídas permanecem na origem e arquivos restantes não entram no destino. Copiar/sondar/prévias ficam no worker. Progresso e resultado voltam por signal privado enfileirado; somente a thread Qt atualiza o modelo, e apenas se o projeto corrente ainda é a origem. Continuidade e cancelamento normais preservam os sinais públicos.

Inventário de proxy é leitura de arquivo real dentro do projeto: active, disabled, missing ou none. Biblioteca mostra Proxy/Proxy desligado/Proxy ausente/Original; um caminho armazenado sem arquivo não aparece disponível. O player usa a mesma regra de resolução confinada e recua ao original. Refresh não regrava o projeto. Não se faz decode de cada proxy em cada refresh: validação de criação/anexo permanece no seu escopo.

Vídeo, áudio e imagem mostram metadados obtidos da mídia real. A seleção QML e o corpo do drop compartilham entradas explícitas para URLs; caminhos externos com espaços, acentos, #, % e + foram exercitados sem alterar originais.

## Provas mínimas e limites

Nove focados finais passaram nos bytes congelados, zero skips/falhas/erros, em 18.54 s. Incluem importação pausada após o primeiro commit e troca de projeto: só a origem recebeu um arquivo, destino byte a byte intacto, restante cancelado. Cobrem importação normal/cancelamento, adicionar vídeo/áudio/imagem à timeline sem reabrir, seleção/playhead/histórico preservados, metadados QML e proxy HD gerado/desligado/removido. Índice `artifacts/media_import_20261031/focused-acceptance.json` conserva todos os negativos e separa os erros de fixture do defeito real.

Jornada no próprio EXE importou três mídias externas pelos callbacks QML, conferiu dimensões/FPS/duração/rótulos e estados de proxy, verificou fallback ao original quando o proxy privado sumiu, cancelou na troca sem mudar o destino, adicionou o vídeo pelo botão real e exportou. Prévia/export retidas: 60 quadros/2 s/H.264/AAC, todos vermelhos, 440 Hz/ganho próximo de 1, FFprobe/decode limpos; originais conferidos por SHA. Compilação/Ruff e bundle exato dos 512 fontes passaram.

O seletor físico e a entrega do evento de arrasto pelo Windows NÃO foram homologados. A tentativa de atribuir selectedFiles diretamente pelo harness retornou False; o callback compartilhado e o corpo do drop foram despachados no motor QML, sem simular uma seleção nem uma aprovação nativa. F02.01 fica parcial por esse limite; F02.02 técnico entregue. F02.04/F02.05 e o editor completo continuam no plano.

Sem tela, entradas nativas, microfone, áudio audível, suíte ampla, corpus ou stress. Os ensaios de proxy iniciais tinham API/altura de fixture incorretas; o rótulo virtualizado exigiu filtro antes de observar o delegate. Esses negativos foram preservados, corrigidos no harness e não atribuídos ao produto. Objetivo completo permanece ativo.
