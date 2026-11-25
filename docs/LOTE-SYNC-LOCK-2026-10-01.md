# Sync Lock e ripple por faixa — 01/10/2026

**Atualização posterior:** a inspeção da candidata encontrou e corrigiu falha de abertura sem console. Nova candidata windowed, mouse/trim/undo/redo e exportação física verificados; teclado após atualização de faixas continua pendente. [Relatório e evidências atuais](LOTE-ABERTURA-WINDOWED-2026-10-01.md). As candidatas abaixo são históricas.

Estado: implementação e validação automatizada em andamento. Item 315/F04/F05 continuam abertos para homologação física e ampliação dos cenários. O editor completo permanece em execução.

## Comportamento implementado

Cada faixa concreta possui `syncLock`, persistido no projeto. O botão ↔ no cabeçalho oferece estado de alternância, nome acessível e tooltip; mouse/teclado e desfazer foram exercitados na janela QML offscreen. Faixas antigas e novas começam com o controle desligado. A faixa diretamente editada participa independentemente de seu Sync Lock; outras acompanham somente quando habilitadas e destravadas. Mudo/solo/Sync Lock agora preservam a posição da faixa: `patch_track` anteriormente a enviava ao fim da lista.

Inserção e sobrescrita usam `trackId`, separando V1/V2 do mesmo tipo. Inserir abre espaço nas participantes, dividindo clipes que cruzam o ponto e preservando os recortes de origem. Sobrescrever não desloca acompanhantes. Fechar vazio usa a união dos spans da faixa concreta: sobreposições não viram um vazio falso.

Ripple delete de seleção múltipla remove todos os selecionados em uma revisão e um passo de histórico. Intervalos selecionados sobrepostos são unidos, evitando fechar duas vezes o mesmo tempo. O fechamento usa o espaço livre comum entre as participantes; conteúdo não selecionado não é apagado ou sobreposto. Uma faixa ocupada pode limitar o fechamento e deixar parte do vazio. Um vazio totalmente ocupado por acompanhante recusa a ação de fechar vazio com mensagem. Para remover conteúdo de um intervalo, a operação existente é Extrair trecho.

**Ripple trim** é um modo explícito na barra da timeline. Aparar uma borda altera a janela da mídia e a duração, mantém o início do clipe na timeline e desloca os seguintes nas participantes. A borda esquerda consome ou recupera handles da origem; a direita altera a saída. O trim comum continua disponível ao desligar o modo. Limites da mídia, duração mínima, colisões e clipes travados recusam sem salvar alterações parciais. Uma extensão divide acompanhantes que atravessam a emenda. Recortes levam em conta velocidade, rampa e reverso; o mapa remanescente da rampa acompanha a nova janela.

O áudio embutido continua no mesmo clipe e janela da imagem. Áudio externo é uma faixa independente e acompanha quando habilitado; Sync Lock não cria um novo vínculo de mídia. Faixas travadas ficam imóveis. Um clipe travado que precisaria ser movido/dividido recusa a operação inteira. A seleção é preservada em caso de falha.

Contratos antigos por tipo (`tracks` e gap sem `trackId`) continuam disponíveis. O desktop envia `useSyncLock=True`; clientes antigos podem optar explicitamente pelo novo comportamento. O modo não grava credenciais nem usa IA para decidir movimentações. A regra segue a distinção entre faixa editada e acompanhantes descrita na [documentação Adobe](https://helpx.adobe.com/premiere/desktop/edit-projects/change-clip-sequence/sync-lock-to-prevent-changes.html), com proteção determinística do conteúdo não selecionado.

## Validação

- 27 cenários novos do núcleo passaram: identidade de faixas, migração, persistência, locks, fechamento limitado por conteúdo, seleção múltipla, offsets, histórico, duas bordas, velocidade, rampas e reverso.
- Dois cenários da janela QML offscreen passaram: clique/teclado/desfazer no botão e modo ripple/comum com begin/move/commit/cancel do controlador. O teste do teclado encontrou e permitiu corrigir Espaço sendo interceptado pelo atalho global de reprodução.
- Um ensaio FFmpeg real passou em quatro estados: ripple, inserir, desfazer e ripple trim. Exportação e preview foram decodificados integralmente; todos os quadros tiveram as cores esperadas e janelas FFT confirmaram os tons esperados. FFprobe confirmou geometria e duração de áudio/vídeo. A comparação visual, inicialmente agregada por cena, foi reforçada para conferir cada quadro individualmente; esse ensaio adicional passou, sem alteração do código de produção. [Teste final](reports/SYNC-LOCK-MIDIA-FINAL-2026-10-01.xml), [dados e cópias das mídias](../artifacts/sync_lock_20261001/media_validation.json).
- A alteração de Sync Lock preserva as chaves dos trechos de cache; deslocar clipes altera as chaves. O teste revelou uma invalidação desnecessária e ela foi corrigida sem retirar campos desconhecidos da dependência conservadora.
- Testes afetados lentos: [primeiro gate final](reports/SYNC-LOCK-AFETADOS-LENTOS-FINAL-2026-10-01.log), 122,0 s. A correção posterior da dependência de cache passou no [gate separado](reports/SYNC-LOCK-CACHE-LENTOS-2026-10-01.log), 246,8 s.
- Compilação Python, Ruff e whitespace dos arquivos alterados passaram. Gate completo interrompido antes do resultado final: o log termina em 56%, sem relatório XML final e sem processo de testes ativo na conferência de 01/10. A aprovação integral permanece pendente.

## Pacote candidato

**Atenção à ordem das candidatas:** a primeira suíte completa encontrou que o botão de Sync Lock reduzia o fader para 20 px. O controle foi movido para a linha do nome, preservando a área do slider. O [gate de reparo](reports/SYNC-LOCK-REPARO-MESA-2026-10-01.log) passou em 50,4 s e o runner agora inclui `test_mesa_audio_qml` para estes cabeçalhos. A candidata abaixo é anterior ao reparo; não promover. A candidata final abaixo já foi produzida. A repetição do gate completo parou em 56% e permanece pendente; não foi encontrada execução ativa na conferência de 01/10.

`dist_release_candidate_20261001_sync_lock/PemaraVideoStudio.exe`, 205.259.233 bytes, SHA-256 `6EA6CA7AF445A2DEF7E6BD38001A9692311C8A8E65427D62ACBF05EA385C291F`. Build em 211,2 s, [log](reports/SYNC-LOCK-BUILD-2026-10-01.log). O executável principal foi preservado.

O arquivo foi aberto diretamente com os leitores de CArchive/PYZ, sem extrair/apagar diretórios. Comparação recursiva de bytecode/constantes/nomes confirmou os seis módulos Python alterados contra os fontes atuais; os textos dos dois QML alterados coincidem. Todos os dez módulos e 34 QML obrigatórios estão presentes. [Conferência](reports/SYNC-LOCK-BUNDLE-2026-10-01.json), [manifesto dos fontes e HEAD Git](reports/SYNC-LOCK-FONTES-2026-10-01.json). O manifesto identifica o working tree com alterações existentes; não é uma afirmação de commit limpo.

O primeiro checkpoint passou e seu arquivo final foi validado com FFprobe/decode; ele permanece como evidência histórica da candidata anterior ao reparo.

Candidata final: `dist_release_candidate_20261001_sync_lock_final/PemaraVideoStudio.exe`, 205.260.159 bytes, SHA-256 `91CF876E5C6142E749A9767BF3477DDBC5494103A5672DF63579941198432B27`. [Build](reports/SYNC-LOCK-BUILD-FINAL-2026-10-01.log) em 163,5 s, [conferência dos seis módulos e dois QML atuais](reports/SYNC-LOCK-BUNDLE-FINAL-2026-10-01.json) aprovada, com todos os módulos/QML obrigatórios presentes.

O [checkpoint final do executável](reports/SYNC-LOCK-CHECKPOINT-FINAL-2026-10-01.json), em um diretório isolado, confirmou importar, adicionar à timeline, split, volume, salvar/reabrir, exportar e reproduzir. [FFprobe e decode integral](reports/SYNC-LOCK-CHECKPOINT-MIDIA-FINAL-2026-10-01.json) confirmaram H.264 854×480/30 e AAC com áudio/vídeo de 2,000 s, sem erros de decode. Pacote/bytecode/checkpoint não substituem teste do comportamento na janela física.

Os harnesses antigos continuam imprimindo avisos de bindings nulos durante a desmontagem. Os dois cenários novos verificam ausência de warnings enquanto a janela e os controladores estão vivos; desmontagem não foi usada para esconder erros de execução.

## Jev como revisão das evidências

O agente aplicou a skill [TypeSafe](<C:/Users/PEMARA TECH/.agents/skills/typesafe-ai/SKILL.md>) e consultou a [API atual](https://docs.typesafe.ai/api) e [Noul](https://docs.typesafe.ai/primitives/noul). Uma chamada real a `jev-1.13.0` avaliou evidência sanitizada, com três perguntas independentes: seleção múltipla atômica no fixture 0,82; interação física observada 0,06; editor completo terminado 0,04. Uso: 680 tokens de entrada/60 de saída, 0,394 s. [Pedido sem credencial e resposta](reports/JEV-SYNC-LOCK-2026-10-01.json).

Esses valores são julgamentos probabilísticos adicionais, não contagem de testes ou percentual de acabamento. O gate determinístico mantém as homologações sem prova abertas. A chave autorizada foi decodificada em código, usada somente no processo da validação e removida do ambiente ao terminar. Não foi impressa, copiada ao repositório, configurada no editor ou persistida no Windows.

## Limites e continuidade

Rampa e reverso têm provas de modelo neste lote; a matriz de exportação com automação temporal, clipes aninhados, transições, efeitos e cortes atravessados ainda precisa ser ampliada. A expansão atual de sequências aninhadas merece uma frente própria: ela usa escala de duração, em vez de um recorte completo da fonte. Isso impede fechar a homologação ampla de trim apenas com os cenários deste lote. Monitor de trim e trim dinâmico/JKL (328–330) continuam pendentes.

A inspeção nativa falhou após atualizar a seleção e uma recuperação. Erro exato: `window id 7538972 no longer belongs to Microsoft.AutoGenerated.{9777D181-6528-F84B-33BB-ADBBA0B0E89C}; current owner is Microsoft.AutoGenerated.{9777D181-6528-F84B-33BB-ADBBA0B0E89C}`.

A [skill Computer Use](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.21956/skills/computer-use/SKILL.md>) exige seguir sua [orientação](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.21956/docs/guidance.md>): “Refresh the app/window selection and retry once; report the exact error if recovery fails.” A recuperação foi tentada e falhou; o controle nativo foi interrompido. Qt offscreen e FFmpeg continuam como provas automatizadas, sem substituir interação na janela física, sincronização audível ou monitores físicos.
