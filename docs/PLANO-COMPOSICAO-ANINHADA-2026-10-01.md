# Composicao de sequencias aninhadas — proxima implementacao

Estado: renderer hierarquico integrado nos fontes, em implementacao/validacao; ainda sem candidata nova homologada. Parte de F04/F05/F06/F10 no plano de conclusao, sem diminuir o escopo do editor.

Prototipo isolado executado em `artifacts/trim_20261001/prototype_group_render.py`: filha composta em FFV1/PCM float, depois tratada como fonte do pai. Na fixture SDR de 2 s, efeito do pai e congelamento tiveram diferenca media zero contra encodes independentes; freeze manteve 40 quadros/2 s; velocidade 0,2 na filha e 0,2 no pai produziu 50 s, com FFprobe e decode integral. [Resultado](reports/NESTED-GRUPO-PROTOTIPO-2026-10-01.json). Confirma a viabilidade desse limite de composicao nesses casos; nao instala o recurso no aplicativo, nem demonstra HDR/alpha/multifaixas/mix/automacao/cache/cancelamento/desempenho. A alternativa de intermediario exige contabilizar disco e resolver esses contratos antes de integra-la.

## Decisao e integracao atual

O grafo recursivo foi escolhido: cada filha fecha video/mix sob seus settings, seus inputs/rotulos recebem namespace e alimentam o pai dentro de uma unica execucao de FFmpeg. Somente o encoder final escreve video. O prototipo FFV1 permanece como referencia independente de fronteira, nao como custo de disco do renderer instalado. Prova isolada sem monkeypatch de efeitos: [grafo](reports/NESTED-GRAFO-INTEGRACAO-2026-10-01.json); a integracao instalada ganhou ensaios nos workers reais e rotas publicas.

A matriz inicial de quatro testes passou (79,616 s): efeito/freeze/extremo 0,04x, preto/silencio inicial direto/aninhado, duas faixas/settings/mix contra fronteira FFV1/PCM, quadro/seleção/sequencia. Ampliacao encontrou falha preexistente no filtro de rampa agora exposto pelo grupo: modelo/grafo 1,75 s, arquivo 1,5 s. O primeiro reparo deixou 34 em vez de 35 quadros; AVTB antes do retiming reparou a quantizacao. [Replay](reports/NESTED-GRUPO-RAMPA-REPLAY-2026-10-01.json). Fontes usam segundos em PTS*TB e voltam a ticks com /TB, conforme [FFmpeg setpts](https://ffmpeg.org/ffmpeg-filters.html#setpts_002c-asetpts).

Audio ligado com vazios agora e organizado em blocos continuos: acrossfade dentro do bloco, atraso global entre blocos. Master global fecha a raiz uma vez; o ensaio encontrou razao RMS 1,05296 com limitador duplicado e permanece registrado antes do reparo. Cache v7 inclui conteudo/settings/tracks/assets usados por filhas, preservando identidade apos undo; mudancas de revisao/nome ou filhas nao referenciadas nao entram. Ciclos indiretos sao recusados antes de salvar, sem tocar projeto/historico. Matriz final, gates lentos/integral, build e interface fisica ainda pendentes.

## Contrato

Compor a timeline inteira da filha com suas faixas, resolucao/FPS, cor, overlays/textos, transicoes e mixagem. Somente depois aplicar a janela, velocidade/rampa/reverso/congelamento, efeitos/mascara/chroma e automacao do pai. O resultado ocupa a faixa do pai, com suas regras de composicao/mixagem.

A expansao inline atual serve para projecao temporal e achatar casos compativeis, mas nao preserva esse limite. Distribuir o efeito do pai pelos filhos nao equivale a aplicar o efeito depois de mistura/overlays/transicoes. As provas atuais mostram efeito perdido (erro medio 57,63 por pixel), freeze de 2 s saindo com 1 s e velocidades 0,2 x 0,2 saindo com 20 s em vez de 50 s. [Reproducao real](reports/NESTED-GRUPO-REPRODUCAO-2026-10-01.json).

## Modulos e ordem de trabalho

1. `sequences.py`: separar validacao de referencias/ciclos/profundidade, projecao editavel para achatar e representacao hierarquica para render. Conservar dados completos de cada filha, inclusive vazios e settings. O estado ativo no topo permanece autoritativo.
2. `render.py`/`render_graph.py`: criar limite de composicao por grupo no pipeline compartilhado. Escolher grafo recursivo com namespace de entradas/rotulos, ou intermediario sem perdas de video/audio; documentar custo medido. Nao recodificar a filha em H.264/AAC como etapa interna. Provar isolamento de efeitos, tracks/blend/mix/settings e congelamento do quadro composto.
3. Cobrir todos os pontos de entrada: worker de preview/export, selecao, sequencia, review copy e quadro unico. Se houver intermediarios, prepara-los fora do lock global; progresso, cancelamento e falhas precisam funcionar durante cada filha, com publicacao atomica e validacao FFprobe.
4. `preview_cache.py`/`cache_policy.py`: dependencias recursivas incluem edicoes/midia/settings da filha; ID ou caminho temporario nao serve como identidade do conteudo. Conservar reuse apos undo/redo; proteger renders ativos da limpeza e contabilizar intermediarios no orcamento global. Descrever escopo real dos limites de disco.
5. `timeline.py`/`storage.py`/historico: janela da filha e duracao de saida coerentes; rejeitar ciclo antes da gravacao; undo/redo e salvar/reabrir preservam estrutura completa. Achatar precisa conservar efeitos/mix do grupo ou representar explicitamente esse resultado, sem descartar atributos em silencio.
6. `timeline_controller.py`/QML/player: duracao, selecao, playhead, match frame e imagem coerentes com o mesmo contrato; mudanca na filha atualiza a previa do pai sem gerar loop de revisao.

## Provas para aceite

Comparar quadros e audio contra uma referencia independente: filha com duas faixas sobrepostas e blend, efeito do pai que nao comuta com composicao; filha em resolucao/FPS distintos; grade, texto/mascara e mix proprios. Testar pai com freeze/reverso/rampa, velocidade composta 0,04 e acima de 16, crop e vazio final, transicoes e automacao de ganho.

Repetir antes/depois de split, trim, achatar, undo/redo, edicao da filha e reabertura. Verificar todas as rotas de export, FFprobe, decode, quadro unico, previsualizacao e invalidacao/reutilizacao do cache. Exercitar cancelamento no meio da filha, erro de midia, ciclos e limpeza concorrente. Compilar, testar pacote e janela fisica, verificar logs, depois ampliar corpus para projetos longos. Nao concluir o recurso pela referencia pequena ou pela compilacao.
