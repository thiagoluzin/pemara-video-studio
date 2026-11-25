# Matriz de aceite — PVS + PEMARA Voice

> **Recibo histórico.** A fonte de estado vigente do contrato é a
> [lista única de conclusão](CONCLUSAO-CONSOLIDADA-2026-10-20.md) (20/10/2026), reconciliada com a entrega de
> 16/10/2026. As marcações «pending_reconciliation» desta tabela descrevem o inventário de 05/10 e **não** o
> estado atual: funcionalidades entregues em 16/10 (perfis de voz, conversão fala→fala, gravação de narração e
> busca por conteúdo) já foram reconciliadas na lista consolidada. Este arquivo é preservado como prova; não
> edite os estados aqui.

Inventário criado em 05/10/2026. Não representa nova homologação nem percentual de esforço restante.

**Reconciliação instalada de 10/10:** [matriz posterior com os mesmos 166 critérios](reports/MATRIZ-ACEITE-PVS-VOICE-2026-10-10.json). V02.01–V02.03 e V07.03 têm evidência instalada conferida; os demais fluxos recebem apenas a prova parcial efetivamente demonstrada. V7 está integrado com backup e janela real validada nos fluxos de cauda de legenda/narração. A tabela abaixo permanece o inventário histórico de 05/10; o estado vigente é o JSON posterior. Critérios de qualidade auditiva, conversão de fala e homologação ampla continuam abertos.

**Reconciliação posterior:** o [remapeamento de 05/10](REMAPEAMENTO-PVS-VOICE-2026-10-05.md) encontrou XML/log R3 concluído e reprovado. A informação anterior de integral bloqueada sem nomes é histórica: há falhas identificadas em HyperFrames, voz Windows/jornada, histórico de arrastos e blend/render. Estados de aceite não foram promovidos. Associar execução aos hashes antes dos próximos gates; retomada R00/R01 em U01/U02, sem reiniciar o reparo privado aprovado em L00.

72 critérios F01–F15; 52 IDs originais; 42 subcritérios de voz, incluindo V09 como ampliação posterior.

O [JSON rastreável](reports/MATRIZ-ACEITE-PVS-VOICE-2026-10-05.json) conserva cada critério, estado, lote, módulos/testes a conferir, prova e revisão. Campos não conferidos ficam explicitamente pendentes.

Os IDs originais sobrepõem critérios de fluxo; não somar os dois denominadores. As caixas históricas marcadas no contrato conservam sua evidência, mas ainda exigem reconciliação com a candidata de integração. Nenhum item recebeu aprovação nova pela criação deste inventário.

A [fila mestre](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md) permanece U00/L00 → dependências do editor → voz. V01–V08 integram a conclusão conjunta; V09 é registrado sem antecipar sua execução.

**Reconciliação noturna:** o JSON inclui provas parciais por revisão para seleção múltipla e, quando seus gates estiverem aprovados, clipboard. As linhas continuam pendentes de aceite do fluxo inteiro e da integração/UI correspondente. A seção `partial_revision_evidence` delimita o alcance de cada prova; a candidata anterior não aprova a seguinte.

**Slip (05/10, tarde):** a rota desktop do Slip entrou como prova parcial em F04.01, F04.02 e F04.04, na revisão `source_slip_desktop_action_v1_20261005` (427 fontes). Focados (17), afetados com lentos (52 módulos) e prova de mídia/cache/player passaram; **integral, build, bundle e CLI não foram executados**, e a UI empacotada/física continua pendente. Limites explícitos: vários alvos lógicos recusam, não há gesto por quadro de fonte. Ver [lote](LOTE-SLIP-DESKTOP-2026-10-05.md).

**Comandos temporais vinculados (05/10, tarde):** `roll`, `slide`, `extend` e `rate_stretch` entraram como prova parcial em F04.02 e F04.04, na revisão `source_linked_commands_repair_v1_20261005`. O diagnóstico reproduziu **8 falhas de 17 casos**: os quatro comandos gravavam em clipe/faixa travados sem erro, e em par A/V recusavam com `INVALID_AV_LINK` depois de mutar um único membro. A correção (um arquivo, `trim_ops.py`) passou no contrato 17/17, em 291 casos de regressão focada e nos afetados com lentos (9 módulos). **A integral está bloqueada** por lacuna pré-existente da infraestrutura de teste (100 chamadas de subprocesso sem `timeout=` em 37 arquivos): duas tentativas travaram, em 95% e 97%, sem produzir XML, e as falhas marcadas (10 e 16) ainda não têm nomes classificados. Build/bundle/CLI não executados. Limites: junção de dois pares, ripple de `rate_stretch` e rota desktop destes comandos seguem abertos. Ver [lote](LOTE-COMANDOS-TEMPORAIS-VINCULADOS-2026-10-05.md).

| ID | Lote | Estado do inventário | Critério |
|---|---|---|---|
| F01.01 | L03 | historical_evidence_recorded | Iniciar em perfil novo, escolher Sem IA e criar projeto sem exigir conta, modelo ou conexão. Evidência: duas sessões do EXE, três formatos e hashes persistidos. |
| F01.02 | L03 | historical_evidence_recorded | Criar 16:9, 9:16 e proporção personalizada; definir resolução e FPS; reabrir com os mesmos valores. Evidência: duas sessões do EXE, três formatos e hashes persistidos. |
| F01.03 | L03 | historical_evidence_recorded | Listar recentes, renomear, duplicar, abrir e excluir somente após confirmação explícita; cancelar não altera dados. Evidência: fontes/EXE, QML offscreen afirmativo de exclusão, cancelamentos, exportação/reabertura e integral. Limites nativos descritos no lote. |
| F01.04 | L03 | historical_evidence_recorded | Detectar FFmpeg/FFprobe ausentes com instrução acionável; a interface permanece utilizável para abrir/configurar projetos. Evidência: fontes e candidata, ferramentas ausentes/presentes, abertura/criação e preservação. |
| F01.05 | L03 | pending_reconciliation | Abrir projetos de versões anteriores; falha de migração preserva o original e explica o problema. |
| F02.01 | L03 | pending_reconciliation | Importar pelo seletor e por arrastar/soltar; aceitar caminhos com espaços, acentos e pastas externas. |
| F02.02 | L03 | pending_reconciliation | Importar vídeo, áudio e imagem; mostrar tipo, duração, resolução, FPS e estado de proxy com valores reais. |
| F02.03 | L03 | pending_reconciliation | Organizar bins, buscar, ordenar, marcar favoritos e remover mídia; asset em uso exige resolução das dependências. |
| F02.04 | L03 | pending_reconciliation | Gerar thumbnails, waveform e proxies em segundo plano com progresso, cancelamento e recuperação de falha. |
| F02.05 | L03 | pending_reconciliation | Religar arquivo movido sem perder cortes, efeitos ou sincronização; arquivo corrompido não derruba a janela. |
| F03.01 | L00/L02 | pending_reconciliation | Abrir mídia no Fonte, definir In/Out e inserir ou sobrescrever no playhead com a faixa alvo explícita. |
| F03.02 | L00/L02 | pending_reconciliation | Alternar Fonte, Programa e Multicam preservando seleção, posição e áudio do monitor ativo. |
| F03.03 | L00/L02 | pending_reconciliation | Inserir vídeo com áudio vinculado e imagem com duração padrão editável; mostrar onde cairá antes de soltar. |
| F04.01 | L00/L01/L02 | partial_revision_evidence | Seleção simples, múltipla e por área; mover, snap, zoom, rolagem, copiar, colar, duplicar e agrupar previsíveis. |
| F04.02 | L00/L01/L02 | partial_revision_evidence | Split, trim de entrada/saída, ripple, roll, slip, slide, exclusão normal e ripple respeitam vínculos e trilhas bloqueadas. Prova parcial de Slip: rota desktop própria, um trecho ou par A/V, recusa integral em bloqueio. |
| F04.03 | L00/L01/L02 | pending_reconciliation | Sync Lock distingue trilhas que acompanham uma alteração; nenhum áudio desloca silenciosamente do vídeo vinculado. |
| F04.04 | L00/L01/L02 | partial_revision_evidence | Undo/redo restaura modelo, seleção relevante, duração e imagem; uma operação lógica ocupa uma entrada de histórico. Prova parcial de Slip: uma entrada por operação, undo/redo dos dois membros. |
| F04.05 | L00/L01/L02 | pending_reconciliation | J/K/L, shuttle, passos por frame e ferramentas funcionam pelo teclado, menu e paleta; digitar em texto não edita clipes. |
| F04.06 | L00/L01/L02 | pending_reconciliation | Exercitar todas essas ações em sequências aninhadas e cortes com keyframes, transições e áudio automatizado. |
| F05.01 | L04 | pending_reconciliation | Scrub e seek chegam ao frame esperado; playhead, imagem e áudio usam a mesma base de tempo. |
| F05.02 | L04 | partial_revision_evidence | Preview apresenta efeitos, transições, texto, máscaras, cor e mixagem compatíveis com o export. Efeitos caros podem usar cache identificado, com invalidação correta. |
| F05.03 | L04 | historical_evidence_recorded | Resolução Total/1/2/1/4/1/8 altera efetivamente o processamento; resolução pausada tem configuração própria. Evidência: qualidades na janela e export HD, test_playback_resolution_measures_composition_and_decoder_without_changing_export e test_playback_and_paused_resolution_are_independent_and_keep_playhead no gate atual de 110 casos; módulos de resolução inalterados na candidata atual. |
| F05.04 | L04 | pending_reconciliation | Decode por hardware detecta suporte real e faz fallback explicado; NVENC de exportação não serve como prova de decode. |
| F05.05 | L04 | pending_reconciliation | Cache invalida ao mudar fonte, trim, efeitos, grade ou sequência; uso, limite e limpeza são visíveis. |
| F05.06 | L04 | pending_reconciliation | Mostrar frames perdidos e qualidade real; tela cheia, clean feed e segundo monitor não criam áudio duplicado. |
| F06.01 | L06 | pending_reconciliation | Buscar, aplicar, ordenar, desativar e remover efeitos; presets persistem parâmetros e aceitam import/export com erros claros. |
| F06.02 | L06 | pending_reconciliation | Transformação, crop, blend, chroma key, máscaras e track matte combinam corretamente entre trilhas. |
| F06.03 | L06 | pending_reconciliation | Keyframes e curvas refletem os mesmos valores no preview e no export; copiar/colar e retimar preservam a animação. |
| F06.04 | L06 | pending_reconciliation | Transições respeitam duração, handles e sobreposição; mostrar por que uma transição não pode ser aplicada. |
| F06.05 | L06 | pending_reconciliation | Tracking, estabilização, rolling shutter e Auto Reframe produzem análise real, cancelável e reaproveitável. |
| F07.01 | L06 | pending_reconciliation | Exposição, balanço de branco, contraste, curvas, LUT e comparação antes/depois funcionam no monitor e no arquivo final. |
| F07.02 | L06 | pending_reconciliation | Interpretar e mostrar espaço de cor de entrada, trabalho e saída; tratar material SDR/HDR sem conversão silenciosa incorreta. |
| F07.03 | L06 | pending_reconciliation | Scopes usam amostras reais e unidades corretas; em HDR, validar metadados, níveis e transformações com padrões conhecidos. |
| F07.04 | L06 | pending_reconciliation | Copiar correção, usar referência e restaurar padrão preservando keyframes e histórico. |
| F08.01 | L05 | pending_reconciliation | Ganho, fades, pan, mute/solo, efeitos, buses e medidores refletem o áudio ouvido e exportado. |
| F08.02 | L05 | pending_reconciliation | Gravar voice-over com escolha de dispositivo, nível de entrada, monitoramento opcional e pré/pós-rolagem. |
| F08.03 | L05 | pending_reconciliation | Compensar latência medida; nova tomada entra na faixa e tempo corretos, com undo e arquivo recuperável. |
| F08.04 | L05 | pending_reconciliation | Troca/remoção de dispositivo, arquivo mono/estéreo, 44,1/48 kHz e cancelamento não travam a sessão. |
| F09.01 | L05 | pending_reconciliation | Criar texto manual e legendas sem IA; editar texto, estilo, posição, duração e margens seguras. |
| F09.02 | L05 | pending_reconciliation | Importar/exportar SRT/VTT/ASS/SSA com acentos, múltiplas linhas e tempos fracionários preservados. |
| F09.03 | L05 | pending_reconciliation | Transcrever com provedor disponível, corrigir palavras e tempos, desfazer aplicação e retomar edição durante o job. |
| F09.04 | L05 | pending_reconciliation | Exportar legenda queimada, sidecar ou nenhuma; comprovar o resultado no vídeo e no arquivo de legenda. |
| F09.05 | L05 | pending_reconciliation | Converter sequência horizontal em vertical com revisão de enquadramento, keyframes e posição das legendas. |
| F10.01 | L07 | pending_reconciliation | Criar, duplicar, alternar, aninhar e abrir sequências; alterações na sequência filha atualizam preview e export. |
| F10.02 | L07 | pending_reconciliation | Sincronizar câmeras por áudio/timecode/marcador conforme suporte; revisar offsets e escolher áudio mestre. |
| F10.03 | L07 | pending_reconciliation | Trocar ângulos ao reproduzir, ajustar cortes depois, salvar/reabrir e exportar sem perda de sincronia. |
| F11.01 | L08 | pending_reconciliation | Modo Sem IA não dispara tarefas de modelo; indisponibilidade do provedor não bloqueia edição manual. |
| F11.02 | L08 | pending_reconciliation | Escolher provedor/modelo, verificar capacidades e mostrar estado de conexão; evitar prometer ação que o modelo não suporta. |
| F11.03 | L08 | pending_reconciliation | Copiloto propõe alterações com escopo e resultado revisáveis; aplicar e desfazer como operação coerente de histórico. |
| F11.04 | L08 | pending_reconciliation | Detectar projeto alterado desde a proposta; recalcular ou pedir revisão antes de aplicar comandos obsoletos. |
| F11.05 | L08 | pending_reconciliation | Jobs mostram fila, progresso, cancelamento, erro e repetição; envio de mídia ao provedor online precisa ser claro ao usuário. |
| F11.06 | L08 | pending_reconciliation | Nas capacidades habilitadas, gerar voz/mídia e importar o resultado como asset real; registrar origem e configurações; falha não cria clipe vazio. Sem provedor compatível, mostrar a capacidade indisponível. |
| F12.01 | L08 | pending_reconciliation | Indexar de forma incremental por asset/revisão; pausar, cancelar, reconstruir e excluir índice órfão. |
| F12.02 | L08 | pending_reconciliation | Buscar fala, descrição, som, imagem, texto na cena e tomada semelhante; resultado abre o trecho correspondente no Fonte. |
| F12.03 | L08 | pending_reconciliation | Mostrar estado de indexação e origem do resultado; medir qualidade em corpus com respostas conhecidas. |
| F12.04 | L08 | pending_reconciliation | Identificar falantes como grupos revisáveis, permitir corrigir associação e manter correções após reindexar quando compatível. |
| F13.01 | L09 | pending_reconciliation | Exportar sequência inteira, seleção e In/Out; proporção, FPS, resolução, áudio e legendas são explícitos antes de iniciar. |
| F13.02 | L09 | pending_reconciliation | Validar H.264/AAC em 1080p e 4K; testar outros codecs anunciados apenas onde o encoder estiver disponível. |
| F13.03 | L09 | pending_reconciliation | CPU e NVENC mantêm duração, cortes e sincronização; falha de encoder informa causa e permite tentar alternativa. |
| F13.04 | L09 | pending_reconciliation | Fila, cancelamento, pasta sem permissão, espaço insuficiente e nome existente têm comportamento definido e seguro. |
| F13.05 | L09 | pending_reconciliation | Smart Rendering só reutiliza trechos compatíveis e válidos; comprovar comparação contra render integral. |
| F13.06 | L09 | pending_reconciliation | Abrir o resultado em player independente, medir com FFprobe e comparar quadros/áudio de referência com a timeline. |
| F14.01 | L03 | pending_reconciliation | Todas as ações anunciadas têm caminho funcional; ações indisponíveis explicam condição necessária. |
| F14.02 | L03 | pending_reconciliation | Painéis redimensionam, encaixam, destacam e voltam; layout salva e restaura após reinício e mudança de monitores. |
| F14.03 | L03 | pending_reconciliation | Paleta, menus e atalhos usam as mesmas ações e condições; conflitos são mostrados no editor de atalhos. |
| F14.04 | L03 | pending_reconciliation | Foco visível, navegação por teclado, escala de texto e mensagens legíveis; cor nunca é a única indicação de estado. |
| F14.05 | L03 | pending_reconciliation | Validar 1366×768, 1920×1080 e 2560×1440, incluindo escala Windows de 100%, 125%, 150% e 200% com adaptações adequadas. |
| F15.01 | L09 | pending_reconciliation | Autosave, recuperação após encerramento forçado, histórico e backups preservam alterações e mídia referenciada. |
| F15.02 | L09 | partial_revision_evidence | Disco cheio, falha de gravação e projeto inválido deixam o último estado íntegro acessível. |
| F15.03 | L09 | pending_reconciliation | Pacote abre em perfil limpo sem Python de desenvolvimento; dependências obrigatórias são detectadas/instaladas pelo fluxo documentado. |
| F15.04 | L09 | pending_reconciliation | Atualização mantém projetos e preferências; versão anterior e instrução de recuperação disponíveis. |
| F15.05 | L09 | pending_reconciliation | Logs identificam falha e operação sem expor credenciais; diagnóstico exportável ajuda a reproduzir problemas. |
| P5 | L08 | pending_reconciliation | Indexar e buscar material com resultados que abrem o trecho; reunir capacidades 113/127–134 |
| P69 | L06/L07 | pending_reconciliation | A máscara acompanha alvo real, permite correção e mantém trajetória no export; reconciliar sobreposição com item 38 |
| P113 | L08 | pending_reconciliation | Agrupar falas por voz, permitir corrigir falantes e avaliar sobreposição/silêncio |
| P127 | L08 | pending_reconciliation | Consultas do corpus retornam trechos relevantes com tempo e asset |
| P128 | L08 | pending_reconciliation | Palavra/frase encontra o intervalo transcrito e abre na posição correspondente |
| P129 | L08 | pending_reconciliation | Encontrar eventos de som em corpus rotulado e expor incerteza |
| P130 | L08 | pending_reconciliation | Buscar descrição de cena com índice visual real e miniatura do trecho |
| P131 | L08 | pending_reconciliation | Usar tomada de referência e ordenar resultados por similaridade medida |
| P132 | L08 | pending_reconciliation | Texto reconhecido na imagem aponta para frames; consulta vazia/sem resultado tem estado próprio |
| P134 | L08 | pending_reconciliation | Índice incremental, versionado e cancelável; detectar alteração/remoção da fonte |
| P200 | L05 | pending_reconciliation | Captura real do dispositivo cria tomada no ponto correto com undo |
| P201 | L05 | pending_reconciliation | Escutar entrada selecionada com nível e estado claros; troca de dispositivo tratada |
| P202 | L05 | pending_reconciliation | Contagem e limites configuráveis; áudio gravado e inserido respeitam o intervalo |
| P218 | L06/L07 | pending_reconciliation | Scopes calculados a partir dos frames e interpretados no espaço de cor configurado |
| P231 | L06/L07 | pending_reconciliation | Deformação controlável por parâmetros/pontos; preview e export coincidem |
| P233 | L06/L07 | pending_reconciliation | Correção aplicada à imagem; comparar padrão com distorção conhecida e permitir ajuste |
| P237 | L06/L07 | pending_reconciliation | Ampliação inspeciona pixels da imagem e respeita zoom, posição e DPI |
| P238 | L06/L07 | pending_reconciliation | Análise produz dados reutilizáveis com progresso, cancelamento e invalidação |
| P239 | L06/L07 | pending_reconciliation | Reduz movimento oscilatório no corpus sem descontinuidade entre frames |
| P240 | L06/L07 | pending_reconciliation | Estabiliza em enquadramento fixo com limites/crop visíveis |
| P241 | L06/L07 | pending_reconciliation | Ajusta escala para evitar bordas vazias, respeitando teto configurado |
| P242 | L06/L07 | pending_reconciliation | Ajuste muda o equilíbrio recorte/estabilidade de forma mensurável |
| P291 | L03 | pending_reconciliation | Salvar/aplicar/restaurar mapa efetivo e resolver conflitos |
| P292 | L01/L02/L04 | pending_reconciliation | Reverso, pausa e avanço funcionam em limites, clipes e gaps; documentar áudio reverso |
| P293 | L01/L02/L04 | pending_reconciliation | Velocidades progressivas com indicação e retorno previsível à reprodução normal |
| P315 | L01/L02/L04 | pending_reconciliation | Ripple acompanha somente trilhas habilitadas e mantém vínculos A/V |
| P325 | L01/L02/L04 | pending_reconciliation | Criar/mover/remover pontos de automação com snap e uma operação de undo por gesto |
| P326 | L03 | pending_reconciliation | Arrastar a viewport sem mover clipes nem mudar seleção inadvertidamente |
| P328 | L01/L02/L04 | pending_reconciliation | Exibir saída/entrada adjacentes e aplicar trim mostrando limites de mídia |
| P329 | L01/L02/L04 | pending_reconciliation | Ajustar ponto durante o transporte, com limite e histórico consistentes |
| P330 | L01/L02/L04 | pending_reconciliation | J/K/L altera trim somente no modo apropriado; sair restaura transporte normal |
| P340 | L06/L07 | pending_reconciliation | Gerar enquadramento revisável por keyframes em 16:9 e 9:16 |
| P357 | L01/L02/L04 | pending_reconciliation | Reusar interpolação válida e invalidar ao mudar fonte/velocidade/parâmetros |
| P358 | L06/L07 | pending_reconciliation | Reusar análise da mesma fonte e invalidar alterações relevantes |
| P361 | L01/L02/L04 | pending_reconciliation | Provar decoder utilizado e fallback; testar codec suportado e não suportado |
| P365 | L01/L02/L04 | pending_reconciliation | Cache limitado à região pedida e usado na prévia sem perder precisão de tempo |
| P366 | L09 | pending_reconciliation | Reutilizar trechos elegíveis e obter duração, A/V e imagens compatíveis com render completo |
| P367 | L01/L02/L04 | pending_reconciliation | Contar frames realmente não apresentados; reset e período de medição definidos |
| P368 | L01/L02/L04 | pending_reconciliation | Medir frames/custo reais em Total/1/2/1/4/1/8, sem alterar export |
| P369 | L01/L02/L04 | pending_reconciliation | Ao pausar, atualizar quadro na qualidade escolhida sem deslocar playhead |
| P370 | L01/L02/L04 | pending_reconciliation | Opção modifica pipeline identificado e informa impacto; validar resultado real |
| P371 | L01/L02/L04 | pending_reconciliation | Selecionar tela e acompanhar sequência; desconexão recupera monitor interno |
| P372 | L01/L02/L04 | pending_reconciliation | Saída somente da imagem/áudio escolhidos, sem guias ou UI, sincronizada |
| P373 | L01/L02/L04 | pending_reconciliation | Entrar/sair e restaurar foco; Escape funciona e atalhos de edição respeitam contexto |
| P396 | L08 | pending_reconciliation | Adaptador opcional desligado por padrão; geração/extensão de mídia conforme capacidade do provedor. Testar disponibilidade, cancelamento e importação; comprovar resultado real para cada capacidade habilitada |
| P404 | L03 | pending_reconciliation | Reencaixar painéis e restaurar layout sem perder estado do projeto |
| P405 | L03 | pending_reconciliation | Divisores, limites mínimos e proporções persistentes em DPI diferentes |
| P406 | L03 | pending_reconciliation | Janela destacada permanece ligada ao estado único e retorna ao fechar |
| P407 | L03 | pending_reconciliation | Geometria por tela; ao remover monitor, recuperar painéis visíveis |
| P408 | L03 | pending_reconciliation | Salvar visibilidade, dimensões e posição; migrar configuração antiga de booleanos |
| P409 | L03 | pending_reconciliation | Buscar e executar ações reais com atalho e condição de disponibilidade |
| P410 | L03 | pending_reconciliation | Menu adequado a asset, clipe, trilha e área vazia; mesmas regras dos demais comandos |
| V01.01 | L00 | pending_reconciliation | Snapshot de fontes e alterações locais, com hashes |
| V01.02 | L00 | pending_reconciliation | Inventário da aba Voz, contratos e dependências existentes |
| V01.03 | L00 | pending_reconciliation | Baseline sem motor neural e separação das candidatas A/V |
| V02.01 | L05-VT-a | pending_reconciliation | Runtime isolado com versões fixadas, sem alterar .venv do editor |
| V02.02 | L05-VT-a | pending_reconciliation | Checkpoint BRPT e codec completos, hashes e preflight |
| V02.03 | L05-VT-a | pending_reconciliation | Geração real CUDA na RTX 5060 Ti 16 GB, sample rate correto |
| V02.04 | L05-VT-a | pending_reconciliation | Execução offline e recuperação de falta de pesos/runtime, OOM e timeout |
| V03.01 | L05-VT-a | pending_reconciliation | Consentimento e referência brasileira válida; recusa de silêncio/stream inválido |
| V03.02 | L05-VT-a | pending_reconciliation | Trecho limpo e transcrição exata revisáveis |
| V03.03 | L05-VT-a | pending_reconciliation | Schema, migração e cache do preparo por hash/revisão |
| V03.04 | L05-VT-a | pending_reconciliation | Perfil reutilizado após reinício; remoção preserva assets |
| V03.05 | L05-VT-a | pending_reconciliation | Prévia reconhecível com o perfil escolhido e aceite auditivo |
| V04.01 | L05-VT-b | pending_reconciliation | Locale estrito PT-BR, engine e modelo homologados; sem fallback de voz |
| V04.02 | L05-VT-b | pending_reconciliation | Adaptador produz áudio neural real, chunks e texto completo |
| V04.03 | L05-VT-b | pending_reconciliation | Fila e um workload GPU por vez; progresso e timeout |
| V04.04 | L05-VT-b | pending_reconciliation | Cancelamento em cada etapa, reinício/fechamento sem publicação tardia |
| V04.05 | L05-VT-b | pending_reconciliation | Publicação atômica com proveniência; disco cheio e revisão/projeto conflitantes |
| V04.06 | L05-VT-b | pending_reconciliation | Jornada real offline e recuperação após falha |
| V05.01 | L05-VT-b | pending_reconciliation | QML/slots, perfil selecionável e disponibilidade real |
| V05.02 | L05-VT-b | pending_reconciliation | Prévia/final, ouvir, regenerar e erros recuperáveis |
| V05.03 | L05-VT-b | pending_reconciliation | Adicionar asset pela ação homologada; undo/redo, faixas bloqueadas |
| V05.04 | L05-VT-b | pending_reconciliation | Troca de projeto e cancelamento preservam estado e responsividade |
| V06.01 | L05-VT-c | pending_reconciliation | Corpus versionado de 40 textos e referências brasileiras autorizadas |
| V06.02 | L05-VT-c | pending_reconciliation | Audição cega: timbre, naturalidade, sotaque, inteligibilidade e continuidade |
| V06.03 | L05-VT-c | pending_reconciliation | WER/CER, duração/níveis e falhas; tentativas limitadas calibradas no corpus |
| V06.04 | L05-VT-c | pending_reconciliation | 20 gerações repetidas e 5000 caracteres segmentados |
| V06.05 | L05-VT-c | pending_reconciliation | Cold start, RTF, RAM/VRAM e liberação após cancelamento/fechamento |
| V06.06 | L05-VT-c | pending_reconciliation | GPU ocupada e worker novo versus chunks no mesmo worker |
| V06.07 | L05-VT-c | pending_reconciliation | Aceite auditivo do usuário para os perfis escolhidos |
| V07.01 | L09 | pending_reconciliation | Instalador reiniciável, espaço, staging, hashes e manifest/licenças |
| V07.02 | L09 | pending_reconciliation | Download interrompido e rollback preservam versão anterior/perfis |
| V07.03 | L09 | pending_reconciliation | EXE e runtime/modelos compatíveis da revisão integrada |
| V07.04 | L09 | pending_reconciliation | Perfil limpo, caminho diferente/espaços/acentos, sem .venv de desenvolvimento |
| V07.05 | L09 | pending_reconciliation | Jornada offline com ouvir/timeline/undo/export WAV e vídeo reais |
| V07.06 | L09 | pending_reconciliation | FFprobe, PCM/timestamps, logs e pacote conferidos |
| V08.01 | L08-VC | pending_reconciliation | Motor de conversão homologado em fala real; TTS não substitui VC |
| V08.02 | L08-VC | pending_reconciliation | Separação de voz, ambiente, música e efeitos |
| V08.03 | L08-VC | pending_reconciliation | Preservar conteúdo, pausas, atuação e alinhamento A/V demonstrados |
| V08.04 | L08-VC | pending_reconciliation | Aplicação atômica com vínculos, revisão, undo/redo e fonte original preservada |
| V08.05 | L08-VC | pending_reconciliation | Aceite auditivo e sincronização em vídeos reais; múltiplas faixas e mapas temporais |
| V09.01 | ampliacao_posterior | deferred_extension | Microfone com capacidade demonstrada |
| V09.02 | ampliacao_posterior | deferred_extension | Múltiplos falantes, lotes e controles expressivos com evidência própria |
