# Integracao na raiz — 02/10/2026

**Gate atual:** os 705 afetados rapidos da raiz passaram, zero falhas/erros/ignorados; os mesmos 368 hashes foram conferidos. Integral de lote 90399 foi iniciado nessa revisao congelada. O integral inclui os lentos, a regressao ampla e captura persistida do VideoOutput. Nao reiniciar por timeout nem editar esses fontes enquanto estiver vivo. Pacote e janela fisica atuais continuam pendentes. Nenhum EXE atualizado. Referencias abaixo a regressao rapida em andamento sao historicas.

Os 22 arquivos do nucleo/ligacoes/testes foram integrados com backup e hashes. Os tres reparos Qt da raiz foram preservados. O teste de transicoes da raiz tem verificacoes mais fortes que a copia isolada; ele foi preservado integralmente, sem promover a versao mais fraca. Guardas tardias novas revalidam projeto/revisao no player antes de confirmar o PTS do decoder, mesmo sem refresh da timeline. A falha foi reproduzida (quadro antigo confirmado) e o replay apos reparo passou. 88 nativos/QML passaram na raiz, incluindo esse caso e o teste de transicoes mais forte, zero falhas/erros/ignorados. Regressao rapida da raiz em execucao; integral atual ainda pendente. [Estado atual da raiz](reports/CASCADE-RAIZ-ESTADO-2026-10-02.json). EXE preservado; nenhum pacote/UI fisica/global Match Frame/editor completo aprovado. Os resultados isolados abaixo pertencem a revisoes anteriores.

# Amostragem de quadros por nivel aninhado

Estado: implementacao isolada em `artifacts/composicao_herdada_20261001/cascade_stage`, com os tres reparos Qt atuais da raiz preservados. Nao integrada ao EXE nem ao Match Frame global.

## Comportamento

O caminho segue o ordinal selecionado em cada fronteira, da saida externa ate a fonte original. A amostragem ocorre em cada nivel; os instantes exatos usam Fraction, sem converter ordinais em segundos float para atravessar a fronteira. Identidade, contagem e time base precisam corresponder entre streams conectados. A memoria do trace cresce com a profundidade, nao com a quantidade de quadros.

`FilterClockIndex` conserva os PTS indexados e exige alinhamento com o time base observado do filtro. O time base do arquivo intermediario pode diferir daquele usado pelo trim dentro do grafo. O adaptador nao arredonda PTS para esconder perda de precisao.

`source_ordinal_for_observed_frame` consulta somente quadros realmente existentes na saida indexada. Isso inclui a cauda produzida pelo arredondamento do filtro FPS, que pode ultrapassar a duracao continua usada pelos gestos. A API de consulta por tempo continuo continua recusando instantes fora da duracao; nao se cria contagem de quadros a partir de FPS medio.

## Provas e gates

- Quatro cenarios nativos: dois/oito niveis; CFR/VFR; reverse, camera lenta, rampa, FPS 30000/1001 e congelamento. O grafo completo e executado inline, sem substituir os filhos por entradas muxadas.
- Os 688 quadros observados ao longo dos niveis tiveram todos os bytes YUV comparados com a decodificacao independente da fonte original; nenhum quadro final foi ignorado. FFprobe indexou cada saida ate EOF. Os time bases foram observados com showinfo.
- Caso especifico: congelar o pai em 3,4 s seleciona um quadro real da filha situado alem de sua duracao continua de 3,408 s. Consulta continua recusa esse ponto; consulta por ordinal observado corresponde aos pixels nativos.
- Matriz inicial: 16 casos sem falhas/erros/ignorados; 81 afetados rapidos passaram. Depois houve dois ajustes de lint sem alteracao funcional (strict=False e captura de variavel de lambda); o gate lento cobre os fontes atuais.
- Ruff e compilacao Python passaram. Gate afetado lento 67701 terminou com 166 casos individuais, zero falhas/erros/ignorados; os mesmos 368 hashes foram conferidos.
- Jev 1.13 usado somente pelo agente: caminho preserva fronteiras discretas 0,90; prova cobre contribuintes ponderados 0,05; prova cobre UI da release atual 0,04. Julgamento semantico nao substitui testes nem representa percentual de produto. Nenhuma chave/SDK no editor.

Evidencias: [manifesto](reports/CASCADE-ESTADO-2026-10-02.json), [Jev](reports/JEV-CASCADE-2026-10-02.json), [matriz inicial](reports/CASCADE-NATIVO-2026-10-02.xml). Corpus e identidades: `artifacts/composicao_herdada_20261001/cascade_native/`.

## Escopo ainda aberto

Este caminho representa um unico contribuinte amostrado. Transicoes, overlays e interpolacao exigem identidades/pesos de varios contribuintes. Ainda faltam o resolver global da timeline, ligacao aos gestos/controllers, guarda de revisao durante confirmacao tardia do decoder, orcamento/limpeza do indice, corpus grande/HDR, integracao na raiz, integral, pacote e janela fisica. O corpus e sintetico SDR 32x32; nao comprova memoria medida ou arquivos nativos de 60 GB.

O lote anterior da fonte assincrona encerrou 708 casos lentos sem falhas/erros/ignorados nos mesmos 366 fontes, alem dos 16 nativos/QML e 469 rapidos. Esses resultados nao sao transferidos automaticamente para os 368 fontes atuais.
