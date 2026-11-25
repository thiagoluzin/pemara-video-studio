# Importação em projeto aberto — 02/10/2026

A janela do pacote V6 mostrou o defeito: após criar um projeto e importar um vídeo, a Biblioteca apresentava o arquivo, mas o botão `+` e o duplo clique não inseriam o clipe. Reabrir o mesmo projeto fazia o botão funcionar. A timeline mantinha o snapshot de assets anterior à importação, e seu erro não chegava à mensagem da janela principal.

`Main.qml` passa a atualizar a timeline quando a importação termina com arquivos importados e a mostrar `TimelineController.errorOccurred`. A atualização usa o controller existente e suas regras de seleção, playhead, histórico e prévia. Não altera o decoder, o grafo de render ou o encoder.

Quatro testes de regressão falharam antes da correção: vídeo, imagem e áudio ausentes no snapshot da timeline já aberta, e erro de edição invisível. Os testes atuais carregam o QML real antes de importar, executam importação assíncrona e clicam no botão da Biblioteca. Uma segunda importação confere seleção, posição do cursor através de clique na régua e desfazer/refazer. O runner inclui esse módulo no mapa de Main.qml e no conjunto lento.

Os 442 casos afetados passaram em 126,6 segundos, sem falhas, erros ou casos ignorados. Ruff, compilação Python e verificação de whitespace dos arquivos alterados passaram. A integral anterior V6 encerrou 2.644 casos únicos: 2.643 aprovados e um ignorado por Ollama sem Qwen, zero falhas/erros, 2.149,6 segundos. Essa integral pertence aos 377 fontes anteriores; o delta atual tem 378 fontes e aprovação direcionada, não uma segunda execução integral.

O novo candidato compilou em 167 segundos. A comparação do conteúdo confirmou 139 módulos Python, 34 arquivos QML/JS e o ponto de entrada iguais aos fontes congelados. Cinco módulos não importados foram inventariados; não representam funcionalidades aprovadas no produto. Smoke e checkpoint executaram diretamente o EXE fora do checkout e sem caminhos do Python de desenvolvimento. O ambiente ainda usa o FFmpeg disponível neste computador.

A validação física partiu de perfil vazio, sem projeto ou clipe semeado. Pela janela do EXE foram realizados criação HD, importação pelo diálogo de arquivos, inserção imediata sem reabrir, posição na régua em um segundo, divisão, Ctrl+Z, Ctrl+Shift+Z, reprodução até dois segundos e exportação pelo preset TV Box. Após encerrar e abrir outra sessão, o projeto mostrou os dois clipes e reutilizou a prévia. As duas sessões encerraram com código zero; a janela antiga do usuário foi preservada.

O MP4 gerado pela interface contém H.264, 854×480, 30 fps e AAC estéreo a 48 kHz, com duração de dois segundos. FFprobe e decodificação completa de vídeo/áudio passaram. Seis pontos da paleta apresentaram erro máximo de quatro níveis RGB; o áudio apresentou frequência dominante de 440 Hz. O MP4 do checkpoint CLI também passou FFprobe e decode.

Um aviso Qt de tentativa de acesso ao clipboard foi registrado durante entrada do caminho. Não apareceram erros de aplicação, tracebacks ou avisos QML nos logs deste perfil. Não houve observador de exceções nativas neste pacote: a ausência de COM no log não encerra o diagnóstico anterior de acessibilidade. Nenhuma chave ou API Jev foi adicionada ao editor.

O candidato fica separado em `dist_release_candidate_20261002_import_timeline`. O EXE principal permanece com seu hash anterior, sem promoção. A aprovação física refere-se somente ao fluxo descrito. HDR, toda a matriz de prévia/saída de programa, DPI/layout, recuperação e contrato amplo de editor completo continuam no plano.

[Estado e hashes](reports/IMPORT-TIMELINE-RAIZ-ESTADO-2026-10-02.json), [pacote](reports/IMPORT-TIMELINE-CANDIDATA-2026-10-02.json), [provas da janela](reports/IMPORT-TIMELINE-CANDIDATA-NATIVO-2026-10-02.json), [MP4 pela interface](reports/IMPORT-TIMELINE-CANDIDATA-MP4-UI-2026-10-02.json).
