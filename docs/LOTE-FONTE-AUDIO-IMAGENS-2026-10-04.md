# Fonte: áudio, imagens e combinação com exportação por tamanho — 04/10/2026

O Fonte ganhou seletor das faixas originais e leva o ordinal escolhido à inserção/sobrescrita em uma operação de histórico. Chamadas antigas de cinco argumentos continuam válidas; áudio e duração de imagem são opcionais. A imagem começa com quatro segundos e permite 0,1–3.600 segundos, aceitando ponto/vírgula; entrada vazia conserva o valor. Controles por ponteiro/teclado foram exercitados em QML offscreen, incluindo janela 1000×720.

O proxy registra o catálogo sondado no worker, sem FFprobe em bindings da UI. Só usa o proxy para áudio se o descritor daquele ordinal (idioma/título/canais) coincide com a origem. Faixa ausente, divergente ou catálogo desconhecido usa a fonte original, preservando posição e In/Out. Uma faixa compatível ainda pode usar um proxy parcial. Fonte sem áudio desativa a faixa do decoder mesmo se o proxy possui som. Escolha é lembrada por origem/catálogo dentro do projeto; religação com faixas diferentes solicita revisão. Durante reload, marcação/inserção aguardam o decoder.

## Provas de comportamento

QAudioBufferOutput do decoder real confirmou os tons de inglês/440 Hz e português/660 Hz, depois de escolha pelo controle Qt. Prévia e exportação 480p do recorte 0,3–1,5 s mantiveram 660 Hz após undo/redo. FFprobe e decode integral conferiram o arquivo. Imagem azul de 2,5 s exportou 25 quadros/10 FPS/480p com cor em todos os quadros; duração, destino de faixa, histórico, reabertura e limites foram validados.

Os baselines e falhas intermediárias foram preservados. A primeira execução com dois cenários faltando seletor terminou com uma access violation no segundo setup Qt; o replay com -x produziu o XML da ausência do seletor. O lote intermediário de 408 fontes passou os 13 casos novos, mas falhou no teste antigo que mudava somente activeAudioTrack por API, deixando a seleção do Fonte divergente. Na revisão posterior o teste usa o seletor real, conserva a prova EOF/decoder e também exige audioStream=1 no clipe. Não se transfere aprovação da revisão que falhou.

## Trabalho recente da raiz preservado

O inventário de três vias encontrou 21 arquivos da candidata com raiz inalterada, seis alterações recentes exclusivas da raiz, um arquivo novo e um conflito em common.py. Os sete arquivos recentes foram copiados integralmente para outra montagem privada; o único delta da raiz em common.py contra o ancestral de 03/10 era targetSizeMb, combinado com o novo audioStream de ClipInsert. A raiz e o EXE principal não foram alterados. [Inventário](reports/FONTE-MONTAGEM-RAIZ-CONCILIACAO-2026-10-04.json), [montagem](reports/EDITOR-COMBINADO-MONTAGEM-ESTADO-2026-10-04.json).

Os 68 focados da combinação passaram sem falhas/erros/ignorados, incluindo exportação por tamanho com CPU, TV Box, região e NVENC disponível: até 700.000 bytes com duração/áudio e decode preservados. A integral é executada uma vez no lote final combinado, após os afetados com lentos. Fonte, pacote e testes de revisões anteriores permanecem intactos.

## Exportação pela interface e correção de largura

Uma prova adicional contra a montagem congelada de 410 fontes encontrou o botão Exportar parcialmente cortado: a linha media 524 px numa área de 448 px. O clique real não disparava a exportação. Screenshot e geometria estão preservados em reports/EDITOR-COMBINADO-UI-TAMANHO-DIAGNOSTICO-2026-10-04.png e reports/EDITOR-COMBINADO-UI-TAMANHO-GEOMETRIA-2026-10-04.json. A revisão privada seguinte usa Flow no rodapé e permite que controles/linhas ocupem a largura disponível; também remove mínimos implícitos de rótulos longos. As falhas intermediárias V2–V4 foram preservadas.

Os dois casos focados V5 passaram em 1360×880 e 1000×720: escolha de português no Fonte, In/Out 0,3–1,5 s, inserção e clique real no diálogo com TV Box e limite 0,2 MB. FFprobe confirmou H.264 Baseline/yuv420p/854×480, 12 quadros/1,2 s e AAC estéreo/48 kHz; análise do áudio confirmou 660 Hz e decode integral não encontrou erro. Todos os controles horizontais conferidos couberam na área visível. A regressão afetada da montagem anterior atingiu 1.800 s e foi interrompida sem XML final: não está aprovada. A revisão final tem gates próprios, que incluem os arquivos recentes de exportação da raiz; a integral do lote é feita somente nesta revisão.

## Pacote e diagnósticos

A candidata de 411 fontes compilou com saída zero em 461,8 s e tem 205.435.089 bytes (SHA-256 559ba8c743663284f9292b45486b5660550ef504b4e24c90b1e101dbd05df095). A comparação recursiva dos CodeType confirmou 147 módulos Python, todos os 38 QML/JS e a entrada contra os fontes congelados. Cinco fontes não importados no PYZ ficam inventariados no relatório; não recebem aprovação de runtime. PyInstaller avisou sobre o plugin Qt.labs.assetdownloader ausente e o hidden import tzdata não encontrado. Esses dois avisos não impediram o build nem o protocolo CLI conferido; outros fluxos continuam sujeitos à homologação.

O EXE executou smoke e checkpoint em dois perfis privados fora do checkout, sem PYTHONPATH/PYTHONHOME do desenvolvimento. Importação, split, volume, reabertura, exportação e seek passaram; FFprobe/decode confirmou 854×480/H.264/yuv420p/30 FPS/60 quadros/2 s/AAC mono/48 kHz. Os ensaios de seleção portuguesa e limite MB usaram o QML congelado em Python, enquanto o protocolo CLI do EXE usa a exportação herdada: provas distintas. [Bundle](reports/EDITOR-FOOTER-CANDIDATA-BUNDLE-2026-10-04.json), [CLI](reports/EDITOR-FOOTER-CANDIDATA-CLI-2026-10-04.json).

Os 592 afetados finais passaram em 1.898,2 s, sem falhas/erros/ignorados; há quatro avisos de dependência e três subtestes aprovados. O diagnóstico de 180 s registrou stacks durante casos demorados de composição/render, que depois terminaram aprovados. O caso mais longo levou 354,8 s; não é inferência de bom desempenho em mídia 4K. A integral está descrita pelo estado terminal próprio abaixo, sem transferir o resultado dos afetados.

## Integral final e revisão semântica do agente

A revisão de 411 fontes terminou a integral em 2.216,5 s: 2.924 aprovados, um ignorado, zero falhas/erros, quatro avisos e 92 subtestes. O único ignorado foi tests.test_captions::test_traducao_en_pt_via_llm_local, motivo “Ollama sem qwen”. Os 2.925 IDs de casos pais são únicos no XML; os subtestes não são somados novamente. Esse gate pertence à candidata empacotada de 411 fontes.

Jev foi usado uma vez pelo agente para conferir oito afirmações contra os relatórios, sem integração/credencial no editor. A revisão apoiou o gate integral e contradisse aprovação física, aprovação da regressão interrompida de 410 fontes, editor completo, novos controles UI validados pelo CLI do EXE, Home/End no pacote de 411 fontes e vínculo A/V completo. Para o fluxo QML/480p, respondeu supports com confiança 0,49: parecer incerto e auxiliar. A conferência manual do agente usou as asserções de eventos/decoder/FFprobe/FFT já aprovadas e verificou os dois arquivos preservados (23.537 bytes, mesmo SHA-256); não repetiu o gate nem ampliou sua abrangência. Jev recebeu registros, não observou a janela nem decodificou os vídeos. [Parecer](reports/EDITOR-FOOTER-JEV-2026-10-04.json), [arquivos da UI](reports/EDITOR-FOOTER-UI-ARQUIVOS-2026-10-04.json).

O parecer foi registrado às 03:48 locais e antecede os rascunhos posteriores de componente de áudio, transação A/V e mudança de faixa. Não revisa nem aprova esses códigos posteriores; suas provas são os respectivos testes/gates abaixo.

## Rascunhos posteriores independentes

A cópia de 412 fontes acrescenta Home/End contextuais ao Fonte, preserva idioma/marcas/timeline/projeto e reinicia reprodução depois de End. Decoder Qt confirmou português/660 Hz; remapeamento do atalho e contexto Programa foram exercitados. Passou 145 direcionados e 255 afetados com lentos. Ainda não tem integral ou pacote próprios; essas alterações não estão no EXE de 411 fontes.

A cópia seguinte define explicitamente mediaComponent=audio para usar o som original de um vídeo em voice/music/sfx, conservando assetId, ordinal e In/Out, sem extração/cópia do arquivo. Os 13 focados conferiram histórico, split/trim/reabertura, recusa de vídeo silencioso/imagem/revisão antiga/destino inválido e exportação real H.264/AAC/480p com português/660 Hz. O teste usa uma imagem preta separada porque exportação de vídeo exige faixa visual; confirmou que o vermelho da origem não entra pelo clipe de áudio. Não implementa o par nem seleção/edição conjunta e não há controle novo no Fonte. Gates próprios abaixo; integral/pacote pendentes. [Plano do par A/V](PLANO-FONTE-AV-VINCULADO-2026-10-04.md).

Uma cópia posterior de 415 fontes acrescenta SourceAVAssembly e assemble_source_av: cria membros visual/áudio na mesma gravação, com origem/recorte/ordinal e avLinkId comum. Desativa o áudio embutido do membro visual. Insert desloca a união dos destinos/acompanhantes Sync Lock uma única vez; overwrite planeja remanescentes de ambas as faixas. SourceAVAssemblyCommand captura uma ação de histórico. Os 25 focados passaram: revisão/histórico/undo/redo/reabertura, colisões/aparas nas duas faixas, limites de clipes, destinos/ordinais/revisões inválidos, bloqueios, origem silenciosa/imagem e falha controlada de escrita antes do replace sem alterar bytes/histórico. Exportações reais insert/overwrite e velocidade 2 produziram os quadros vermelhos originais e português/660 Hz, uma saída AAC e RMS sem soma duplicada, com FFprobe/decode limpos.

Essa transação não está exposta por slot/QML e não completa a edição vinculada: seleção, arrasto, split/trim/ripple/delete/unlink e identidade de novos pares após cortes permanecem pendentes. Não usar os comandos legados como se já editassem parceiros. Os metadados do rascunho ainda precisam do contrato/migração/normalização integral do vínculo. Direcionados e afetados têm estados próprios abaixo; integral/pacote da candidata de 411 fontes não aprovam a de 415. [Arquivos preservados dos três exports](reports/FONTE-AV-TRANSACAO-ARQUIVOS-2026-10-04.json).

A cópia posterior de 416 fontes corrige um defeito confirmado em move_clip_to_track: a API permitia Voz→Música pela categoria áudio, mas só mudava trackId; _ensure_tracks revertia o destino porque track continuava voice. Agora conserva a categoria e atualiza o papel concreto para corresponder à faixa. Os 22 focados (sete novos, 15 existentes) passaram: seis direções entre Voz/Música/Efeitos conservaram identidade/ordinal/In-Out/posição/reabertura. Export real 480p/12 quadros/1,2 s manteve português/660 Hz no canal esquerdo, com direito silencioso, após mover para Música e usar pan=-1 no mixer do destino; FFprobe/decode limpos. Isso prova a API e o render; não adiciona seleção/movimento conjunto do par nem comprova um novo gesto físico. Gates próprios abaixo; integral/pacote pendentes. [Arquivo preservado](reports/FONTE-AUDIO-MOVER-ARQUIVO-2026-10-04.json).

## Estado dos gates

- FONTE-MONTAGEM-DIRECTED: **passed**: 88 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-MONTAGEM-DIRECTED-ESTADO-2026-10-04.json).
- FONTE-MONTAGEM-AFFECTED: **passed**: 830 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-MONTAGEM-AFFECTED-ESTADO-2026-10-04.json).
- EDITOR-COMBINADO-FOCADO-V1: **passed**: 68 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/EDITOR-COMBINADO-FOCADO-V1-ESTADO-2026-10-04.json).
- EDITOR-COMBINADO-DIRECTED: **passed**: 174 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/EDITOR-COMBINADO-DIRECTED-ESTADO-2026-10-04.json).
- EDITOR-COMBINADO-AFFECTED: **interrupted_deadline**. [Estado](reports/EDITOR-COMBINADO-AFFECTED-ESTADO-2026-10-04.json).
- EDITOR-FOOTER-FOCADO-V5: **passed**: 2 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/EDITOR-FOOTER-FOCADO-V5-ESTADO-2026-10-04.json).
- EDITOR-FOOTER-DIRECTED: **passed**: 176 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/EDITOR-FOOTER-DIRECTED-ESTADO-2026-10-04.json).
- EDITOR-FOOTER-AFFECTED: **passed**: 592 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/EDITOR-FOOTER-AFFECTED-ESTADO-2026-10-04.json).
- EDITOR-FOOTER-INTEGRAL: **passed**: 2925 casos, 0 falhas, 0 erros, 1 ignorados. [Estado](reports/EDITOR-FOOTER-INTEGRAL-ESTADO-2026-10-04.json).
- EDITOR-FOOTER-BUILD: **built**. [Estado](reports/EDITOR-FOOTER-BUILD-ESTADO-2026-10-04.json).
- FONTE-LIMITES-DIRECTED: **passed**: 145 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-LIMITES-DIRECTED-ESTADO-2026-10-04.json).
- FONTE-LIMITES-AFFECTED: **passed**: 255 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-LIMITES-AFFECTED-ESTADO-2026-10-04.json).
- FONTE-COMPONENTE-FOCADO-V7: **passed**: 13 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-COMPONENTE-FOCADO-V7-ESTADO-2026-10-04.json).
- FONTE-COMPONENTE-DIRECTED: **passed**: 243 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-COMPONENTE-DIRECTED-ESTADO-2026-10-04.json).
- FONTE-COMPONENTE-AFFECTED: **passed**: 735 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-COMPONENTE-AFFECTED-ESTADO-2026-10-04.json).
- FONTE-AV-TRANSACAO-FOCADO-V3: **passed**: 25 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-AV-TRANSACAO-FOCADO-V3-ESTADO-2026-10-04.json).
- FONTE-AV-TRANSACAO-DIRECTED: **passed**: 268 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-AV-TRANSACAO-DIRECTED-ESTADO-2026-10-04.json).
- FONTE-AV-TRANSACAO-AFFECTED: **passed**: 825 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-AV-TRANSACAO-AFFECTED-ESTADO-2026-10-04.json).
- FONTE-AUDIO-MOVER-FOCADO-V1: **passed**: 22 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-AUDIO-MOVER-FOCADO-V1-ESTADO-2026-10-04.json).
- FONTE-AUDIO-MOVER-DIRECTED: **passed**: 176 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-AUDIO-MOVER-DIRECTED-ESTADO-2026-10-04.json).
- FONTE-AUDIO-MOVER-AFFECTED: **passed**: 206 casos, 0 falhas, 0 erros, 0 ignorados. [Estado](reports/FONTE-AUDIO-MOVER-AFFECTED-ESTADO-2026-10-04.json).
- EDITOR-FOOTER-CLI: **passed**. [Estado](reports/EDITOR-FOOTER-CANDIDATA-CLI-2026-10-04.json).
- EDITOR-FOOTER-JEV: **reviewed**. [Estado](reports/EDITOR-FOOTER-JEV-2026-10-04.json).

## Limites e próxima etapa

Encerramento dentro da janela autorizada registrado em [auditoria de processos](reports/EDITOR-ENCERRAMENTO-2026-10-04.json): zero jobs privados desta noite remanescentes, hashes dos cinco estados congelados/runtime/candidata e 383 arquivos da raiz conferidos. O primeiro relatório do auditor contou seu próprio launcher virtualenv; ambos os PIDs já haviam encerrado na consulta posterior. V1 foi preservado e a auditoria final exclui explicitamente o próprio auditor. Nenhum serviço/processo pré-existente do usuário foi encerrado. Não há conversão/build/suíte deste lote deixado em segundo plano; os rascunhos posteriores continuam aguardando integral/pacote combinados e edição vinculada completa.

Ruff/compilação passaram nos arquivos alterados. Os testes QML exigem ausência de avisos do motor; o harness herdado ainda imprime aviso de QQuickStyle ao configurar estilo novamente no mesmo processo e diretório de fontes Qt ausente. Esses diagnósticos não são uma aprovação da janela física. A candidata não é promovida nem o editor declarado completo.

Áudio vinculado em faixas separadas, transporte exato do Fonte e Multicam continuam abertos no F03. A validação física aguarda autorização humana após Esc. A skill [computer-use](C:/Users/PEMARA%20TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.31416/skills/computer-use/SKILL.md) exige: “stop issuing app input” quando o usuário interrompe Computer Use. Nenhuma entrada nativa foi retomada e nenhuma credencial Jev foi copiada ou integrada ao editor. O smoke/checkpoint do EXE, quando aprovado abaixo, prova os fluxos CLI; a interface nova foi exercitada no QML da revisão congelada, não por controle físico do pacote. [Checkpoint atual](reports/CHECKPOINT-EDITOR-2026-10-04.json).
