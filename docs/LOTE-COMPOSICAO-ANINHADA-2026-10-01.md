# Composicao aninhada — integracao em validacao

Estado: em implementacao/validacao. O editor completo, F04/F05/F06/F10 e o recurso inteiro de aninhamento permanecem abertos. A candidata deste lote nao deve substituir o executavel principal enquanto houver os contratos pendentes abaixo.

## Comportamento implementado

`group_composition.py` fecha o grafo da filha sob seus settings/faixas, reescreve entradas/rotulos e fornece video/audio compostos ao grafo do pai. Janela de fonte, retiming, efeitos e ganho do pai atuam depois dessa fronteira. Cada render usa um processo FFmpeg e um encoder final; nenhum MP4 intermediario da filha e criado. Ramos de audio sem consumidor sao drenados; referencias repetidas recebem namespaces independentes. Filhas sem video base usam fonte real `color` do FFmpeg para texto/audio; nao ha arquivo ficticio persistido na biblioteca.

Worker de preview/export, export de selecao, sequencia, review e quadro usam `_render_command` compartilhado. Export de uma sequencia define corretamente seu contexto ativo. A projecao inline continua para operacoes de edicao/achatar, mas foi removida das rotas de render.

Cache v7 inclui filhas recursivas, seus clips/settings/tracks/grade/mix e metadados/stat das midias usadas. Nome/revisao da filha e filhas nao referenciadas nao alteram a identidade. Saves e restore recusam ciclos/referencias invalidas antes da gravacao; o ensaio de ciclo indireto conservou bytes do projeto e historico. Dependencias e compilador usam teto de oito niveis; o ensaio puro de dependencias aceitou oito e recusou nove.

Audio ligado e organizado em blocos continuos com acrossfade, posicionados no tempo de saida; vazios iniciais/intermediarios mantem silencio. Master global e aplicado uma vez na raiz. Mascara/chroma dos clipes de video passaram a ser encaminhados ao grafo existente; a matriz inteira desses efeitos sobre grupos ainda falta.

## Falhas encontradas e reparos

- A primeira ampliacao revelou rampa nativa usando PTS em ticks como segundos: grafico/modelo 1,75 s, video 1,5 s. Conversao PTS*TB e retorno /TB corrigiram a unidade; AVTB antes do retiming corrigiu a perda de um quadro em fontes compostas CFR. Replay confirmou todos os 35 quadros na ordem conhecida. As duas falhas anteriores ficaram preservadas. [Replay](reports/NESTED-GRUPO-RAMPA-REPLAY-2026-10-01.json), [FFmpeg setpts](https://ffmpeg.org/ffmpeg-filters.html#setpts_002c-asetpts).
- O ensaio independente de master mostrou ganho RMS 1,05296 por duplicar o limitador na filha. O fechamento final do master foi retirado dos grafos internos; depois, razao RMS 1,0 em preview e export contra a referencia direta. [Falha](reports/NESTED-GRUPO-MASTER-REPRODUCAO-2026-10-01.xml), [reparo](../artifacts/group_20261001/media/master_once.json).
- Dois erros de fixture na ampliacao: video fornecido a faixa de audio; cache solicitado em FPS/duracao nao elegiveis. Foram corrigidos usando WAV e 8 s/25 FPS, conservando a exigencia de cache real. Gate lento posterior encontrou apenas o verificador lendo a previa antiga removida pela limpeza de duplicatas. O hash agora e guardado antes da nova requisicao; repeticao passou em 19,591 s com `wholeReused` e SHA identico. [Repeticao](reports/NESTED-GRUPO-CACHE-REPETICAO-2026-10-01.xml).

## Evidencias e limites

990 testes afetados rapidos finais passaram, zero falhas/erros/ignorados, 133,8 s no runner. Gate afetado lento executou 1155 testes: 1154 passaram e um falhou no verificador de limpeza de duplicatas descrito acima. A repeticao integral dos afetados lentos passou: 1155 testes, zero falhas/erros/ignorados, 394,7 s no runner. [Gate final](reports/NESTED-GRUPO-AFETADOS-LENTOS-FINAL-2026-10-01.xml). Hashes dos fontes/fixtures conferidos apos o gate; o primeiro gate nao foi aprovado.

Midia real exercitou efeito do pai, freeze de 2 s/40 quadros, velocidade composta 0,04x (50 s/1000 quadros) e 20x (0,1 s/dois quadros), vazios/preto/silencio, acrossfade, duas faixas e mix sob resolucao/FPS distintos, texto e audio sem video base, dois niveis com filha repetida e cache. Todas as verificacoes desses cenarios passaram no primeiro gate lento, exceto a leitura do arquivo antigo no teste de cache; o mesmo cenario de cache passou depois da correcao do verificador. As comparacoes de fronteira usaram FFV1/PCM como referencia independente, nao como etapa do produto. [Midias/dados](../artifacts/group_20261001/media/), [gate lento anterior](reports/NESTED-GRUPO-AFETADOS-LENTOS-2026-10-01.xml).

Os testes existentes de crop/reverso/rampa/split/undo/redo/achatar simples e trim mantiveram a verificacao de todos os quadros/FFT/FFprobe apos o reparo. Os arquivos de regressao estao em `artifacts/group_20261001/regression` e `trim_regression`. Exportacoes publicas de quadro/selecao/sequencia produziram arquivos; os dois videos passaram duracao/decode. Isso ainda nao prova os pixels de cada rota, review copy ou gestos na janela fisica.

Jev foi usado somente pelo agente para revisar alcance/pendencias: progresso limitado 0,90; necessidade de resolver o relogio 0,82; recurso inteiro pronto 0,10; editor completo 0,05. Probabilidades nao sao porcentagens de conclusao nem gates. Nenhuma chave foi inserida no editor. [Registro](reports/JEV-GRUPO-2026-10-01.json).

## Pacote de verificacao

`dist_release_candidate_20261001_group/PemaraVideoStudio.exe`, 205281943 bytes, build 168,998 s, SHA-256 `788492947494947915C5D8F75FDB892ADB992A8BA507FE9BC4B0A8E6BD44C203`. Conferidos 16 modulos e 34 QML contra fontes; nada obrigatorio ausente. Checkpoint do EXE executado offscreen importou/editou/salvou/reabriu/exportou/reproduziu. H.264/AAC 854x480/30 por 2 s passou FFprobe/decode integral; SHA `78B7F58788A646B3F44B9A2DA150B405D7E98B33161719602B836E0993B2BD72`. Logs do checkpoint nao tiveram os padroes WARNING/ERROR/Traceback/TypeError/ReferenceError pesquisados. Nao equivale a homologacao fisica nem export de grupo pelo EXE.

[Bundle](reports/NESTED-GRUPO-BUNDLE-2026-10-01.json), [checkpoint](reports/NESTED-GRUPO-CHECKPOINT-2026-10-01.json), [midia do checkpoint](reports/NESTED-GRUPO-CHECKPOINT-MIDIA-2026-10-01.json). EXE principal preservado, SHA `AB71F5BAB50889EAAF11F20D91741036E3E7EFFF2B32B14B33D6961FCB9285AF`.

## Proxima implementacao obrigatoria

O ensaio com transicao de 0,5 s dentro da filha reproduziu grafo 4 s contra video 3,5 s/70 quadros. A janela de fonte do pai usa tempo da timeline da filha, enquanto a composicao da filha encurta por xfade. Resolver esse eixo de tempo de forma consistente entre modelo, duracao, sourceStart/End, split/trim/reverso/rampa, persistencia/undo, preview, cache e export. Nao preencher a diferenca com quadros/preto para satisfazer apenas a contagem. [Reproducao](reports/NESTED-GRUPO-TRANSICAO-REPRODUCAO-2026-10-01.json).

Ainda faltam preservacao dos grupos complexos ao achatar, transparencia/HDR, mix/efeitos/automacao amplos, cancelamento/falha/limpeza concorrente, corpus longo e janela fisica. A suite integral deste novo lote sera necessaria apos os reparos; o gate integral anterior (2452 aprovados/um ignorado) pertence ao trim anterior. O plano completo permanece em vigor: [contrato de grupos](PLANO-COMPOSICAO-ANINHADA-2026-10-01.md), [editor completo](PLANO-CONCLUSAO-PVS-1.0.md).
