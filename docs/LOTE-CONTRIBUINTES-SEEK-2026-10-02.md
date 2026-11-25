# Contribuintes de transicao e busca pausada — 02/10/2026

Estado atual: 16 arquivos integrados na raiz com backup/hashes; 372 fontes conferidos. Executavel principal preservado. Os checkpoints de copias isoladas abaixo registram as revisoes anteriores.

## Integracao e validacao posterior

Na raiz atual passaram 1.130 casos individuais afetados rapidos, 248 nativos (incluindo 2.244 quadros de transicoes e 55 buscas em cinco taxas de FPS) e uma prova Main.qml/VideoOutput de transicao e End. Zero falhas/erros/ignorados nessas execucoes finais. Ruff e compilacao passaram. O gate completo do lote foi iniciado depois dessas provas; nao herda a aprovacao integral da raiz anterior. [Revisao integrada](reports/CONTRIBUINTES-SEEK-FIM-RAIZ-ESTADO-2026-10-02.json).

A busca agora recebe o relogio racional e a contagem do MP4 efetivamente renderizado via FFprobe no worker. A remocao do arredondamento intermediario em `to_output_time` impede escolher o quadro anterior na fronteira fracionaria; caches atuais: segmentos 15 e previa pronta 8. Antes da integracao, 100 nativos/direcionados, uma prova QML, 490 rapidos e 236 lentos passaram nessa copia posterior. FPS de busca: 20, 25, 30000/1001, 60 e 120; nao se generaliza para todos os codecs/fontes/HDR. [Provas de busca](reports/PREVIA-SEEK-ESTADO-2026-10-02.json).

A janela real revelou outro defeito: End parava no tempo cronologico 1,6 s, que era convertido para 1,2 s da previa. O controlador agora inclui o fim dos clipes visiveis em sua duracao cronologica, preservando a duracao composta do projeto/exportacao. No cenario de dois clipes com sobreposicao, End chega a 2 s na timeline e ao PTS real final de 1,55 s. A nova fixture inicialmente usava uma fonte de 10 s como se tivesse 1 s e um passo fixo de FPS; a preparacao foi corrigida numa copia posterior, mantendo as assercoes de duracao/PTS. Seus 410 afetados lentos passaram. [Antes/depois QML](reports/TIMELINE-FIM-ESTADO-2026-10-02.json), [fixture e gate posterior](reports/TIMELINE-FIM-V2-ESTADO-2026-10-02.json), [janela isolada](reports/TIMELINE-FIM-JANELA-2026-10-02.json).

Na janela nativa da raiz atual foram conferidos busca pela regua e Right/Left nos PTS 0,6/0,65/0,7 s, pixels da curva e End em 1,55 s; nao houve erros/avisos QML no encerramento. As capturas JPEG e traces estao em `artifacts/composicao_herdada_20261001/root_seek_end_physical`. A primeira captura WGC mostrou o wizard inicial ate maximizar/redimensionar; o desenho inicial ainda precisa ser investigado, sem atribuir aprovacao a ele. Trata-se da janela dos fontes atuais, nao do EXE empacotado.

A primeira execucao nativa da raiz ignorou 152 casos por faltar `TESTES_COMPLETOS=1`; ela nao conta como prova nativa. A repeticao habilitada passou todos os 248. A primeira captura QML falhou com alpha zero no renderer padrao; o replay explicito offscreen/RHI/D3D11/basic passou, sem remover as assercoes de pixels. Esses resultados anteriores foram preservados no relatorio.

Jev revisou a sustentacao das alegacoes delimitadas no agente (0,86 busca, 0,78 End, 0,02 editor completo). As probabilidades nao aprovam testes nem medem acabamento. Nenhuma credencial/API foi integrada ao editor. [Revisao posterior](reports/JEV-SEEK-FIM-2026-10-02.json).

O integral da raiz anterior terminou com 2.568 casos individuais aprovados e um ignorado, zero falhas/erros, em 3.178,7 s. Os 368 fontes foram conferidos por SHA-256. O resultado pertence a essa revisao, anterior aos dois defeitos abaixo; nao autoriza promover os reparos ainda isolados. [Auditoria](reports/CASCADE-RAIZ-INTEGRAL-AUDITORIA-2026-10-02.json), [fontes](reports/CASCADE-RAIZ-ESTADO-2026-10-02.json).

## Defeitos reproduzidos e reparos

1. Quatro curvas customizadas de dissolve comecavam mostrando B quando deveriam preservar A. FFmpeg entrega P decrescente; o registro usava P crescente, alem de nao agrupar a expressao da curva na multiplicacao. A copia converte P e agrupa a expressao compartilhada, e hold conserva A ate o corte final. Cache de segmentos 15 e previa pronta 7 invalidam resultados anteriores. A prova anterior falhou em quatro dos seis casos; os seis passaram depois, com todos os pixels, endpoints, monotonia e golden de um quarto da transicao.
2. Ao buscar 0,600 s pausado, Qt entregava 0,550 s. A tolerancia de um quadro encerrava preroll e confirmava a busca indevidamente. A copia posterior pede o primeiro ms dentro do quadro CFR e verifica seu PTS com tolerancia de mux, inferior ao intervalo entre quadros; o playhead conserva o tempo solicitado. Matriz ampliada de buscas fracionarias/repetidas/inversas/fim em validacao.

As primeiras provas externas de QML usaram implicitamente a configuracao pytest da raiz, misturando o backend anterior com o player isolado. Elas nao homologam a revisao de transicoes. O replay atual usa configuracao explicita da copia e verifica caminhos dos quatro modulos carregados. Passou em 0,600/0,700/0,900 s: PTS do decoder exatos e pixels de VideoOutput comparados com decoder e curva analitica. Renderer offscreen/RHI/d3d11/basic; nenhuma homologacao de tela fisica. Capturas de VideoOutput sao artefatos delimitados, nao validacao visual de toda a janela.

## Identidade de quadros

`frame_contributors.py` conserva ambos os contribuintes originais, ordinais/PTS/pesos e caminho quando um dissolve e congelado no pai. Indices vem de EOF e relogios efetivamente observados; clones usam contagem real, sem estimar a cauda por duracao media. Peso uniforme descreve dissolve antes da quantizacao inteira dos pixels. Operadores espaciais e nao lineares exigem outra representacao e sao rejeitados explicitamente por esse operador.

A matriz passou 147 casos (36 composicoes/freeze, seis fases e 105 casos do registro) com 2.244 quadros verificados. FPS 20 e 30000/1001, tres alinhamentos, seis curvas, folha reversa e caudas clonadas. Grafo final inline, pixels completos comparados com fontes originais; erro maximo 1,01 na quantizacao. Afetados rapidos: 534 aprovados, zero falhas/erros/ignorados. Afetados lentos da copia de 371 fontes terminaram: 798 casos passaram, zero falhas/erros/ignorados. [Revisao/provas](reports/CONTRIBUINTES-ESTADO-2026-10-02.json).

Jev foi usado pelo agente para revisao semantica das evidencias e limites. As probabilidades nao sao aprovacao nem percentual de produto; nenhuma credencial/API foi integrada ao editor neste lote. [Revisao](reports/JEV-CONTRIBUINTES-2026-10-02.json).

## Trabalho ainda necessario

Encerrar integral da raiz atual, preparar candidata/bundle/checkpoint e validar janela do pacote. Completar operadores espaciais/nao lineares, overlays e interpolacao; resolver global conectado a modelo/controllers/gestos; controles e edicoes herdadas, todas as rotas de preview/audio/cache/export; corpus grande nativo/4K/HDR e orcamento de indice. Investigar o desenho inicial observado na captura fisica. O contrato amplo do editor e das etapas 3–6 do plano temporal continua aberto.
