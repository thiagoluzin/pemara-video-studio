# Comandos e cache concorrente — 02/10/2026

Uma gravação de thumbnail/waveform podia entrar entre a leitura da revisão e a mutação de um comando. A mesma brecha existia entre a leitura e a restauração do histórico. O worker também gravava uma revisão nova ao reutilizar caminhos já prontos ou ao falhar sem mudar metadados.

O teste dirigido usa a suite real e um worker real de `ensure_asset_previews`, com uma thumbnail gerada pelo FFmpeg. O agendamento inicia o worker depois da leitura da revisão; não fabrica resultado de comando ou revisão. Antes do reparo: sete casos, seis falhas/um aprovado. Depois: sete aprovados. Inserir, desfazer, refazer e saltar no histórico conservam edição e cache. Repetir um cache pronto ou falhar sem mudança não altera o projeto. Revisão explícita antiga continua recusada e não cria entrada de histórico.

O gerente usa o RLock existente da suite para manter snapshot, leitura, comando e commit no mesmo trecho protegido; undo/redo/salto também usam essa proteção. O worker compara os caminhos com o estado relido após o FFmpeg e só salva quando houve mudança. Nenhuma tentativa automática de repetir comandos nem supressão de `REVISION_CONFLICT` foi adicionada.

## Revisões e gates

A cópia isolada `command_transaction_stage` contém 376 fontes congelados e cinco arquivos diferentes de seu pai. Passaram 343 afetados rápidos e 367 lentos, além dos sete direcionados reais. Uma chamada direta aos testes registrados ignorou sete casos por faltar `TESTES_COMPLETOS`; o resultado foi preservado e não conta como aprovação. A chamada posterior completa passou os sete.

Só os dois módulos de produção e a regressão/registro de testes foram aplicados à raiz, com backup em `artifacts/composicao_herdada_20261001/root_before_command_cache`. Na raiz são 374 fontes registrados, cinco arquivos alterados neste lote. Os fontes de cor e do reparo de revisão da prévia continuam isolados. O executável principal conserva o hash anterior.

Na raiz passaram 343 afetados rápidos e 367 lentos: zero falhas, erros ou ignorados. Ruff e compilação Python passaram. As execuções usam dois processos com `loadscope`; levaram 126,7 e 162,9 segundos. O integral atual é o handle **86184**, com `tools/testes_afetados.py --tudo` e dois processos via `PYTEST_ADDOPTS`; ainda não há resultado integral aprovado.

[Manifesto atual da raiz](reports/COMANDO-CACHE-RAIZ-ESTADO-2026-10-02.json), [manifesto isolado](reports/COMANDO-CACHE-ESTADO-2026-10-02.json), [rápidos atuais](reports/COMANDO-CACHE-RAIZ-RAPIDOS-2026-10-02.xml), [lentos atuais](reports/COMANDO-CACHE-RAIZ-LENTOS-2026-10-02.xml).

## Janela normal e mídia

As duas janelas foram abertas pela entrada normal `app/main.py --desktop`, em perfis privados. A instrumentação só observa o estado. Computer Use acionou os controles reais; não houve chamada de slots para fabricar gestos.

Na cópia isolada, o botão da Biblioteca inseriu um clipe de dois segundos. Ctrl+Z e o botão Refazer conservaram a mídia; uma segunda rodada com Ctrl+Z/Ctrl+Shift+Z restaurou o mesmo ID e a prévia. Ctrl+Y foi tentado e não alterou o projeto; o atalho configurado é Ctrl+Shift+Z. Revisões observadas: 3 vazia, 4 inserida, 5 desfeita, 6 refeita, 7 desfeita e 8 refeita.

Nos fontes da raiz foi reaberta uma cópia do projeto efetivamente editado. O clipe e os caches persistiram, com revisão 8 e histórico de nova sessão vazio. Nova inserção gerou revisão 9/dois clipes/quatro segundos; desfazer gerou 10/um clipe/dois segundos; refazer gerou 11/os mesmos dois IDs/quatro segundos. Thumbnail e waveform conservaram os caminhos e arquivos. A prévia voltou a pronta e PTS 0 após cada operação. As janelas privadas foram encerradas com código zero, sem sinais de erro de controllers ou avisos QML observados.

O arquivo final da prévia r11 foi sondado: H.264, 320×240, 20 FPS, quatro segundos e AAC. Decode A/V completo passou; PCM contém o sinal em ambos os trechos. Capturas e hashes estão no [relatório nativo da raiz](reports/COMANDO-CACHE-RAIZ-NATIVO-2026-10-02.json). O diagnóstico Windows `0x8001010d` aparece nos dois logs e permanece aberto, mesmo com funcionamento e encerramento normal. Essa prova não homologa cor, interação global de timeline, projetos longos ou pacote.

## Resultados negativos preservados e próximos passos

A falha original de setup de alinhar, do integral anterior da raiz, não repetiu em 20 preparações sem atraso/injeção. A disputa dirigida demonstra um defeito real, mas não prova a causa daquela ocorrência anterior; o integral atual precisa terminar.

O lento V2 de cor terminou com 486 casos: 480 aprovados e seis falhas. O combinado cor/revisão terminou com 489: 483 aprovados e as mesmas seis falhas. São três alinhamentos de transição composta, aninhamento com seguidores/legendas, dois níveis com lacuna e o teste desktop de comparação da prévia. O caso desktop passa isoladamente e falha no lote; essa diferença continua a investigar.

Experimento de converter na fronteira RGBA final foi rejeitado: 14 casos, nove aprovados/cinco falhas. A preparação teve dois erros de script (nome de constante e LF/CRLF), preservados no manifesto; o teste executou a configuração real registrada de dois arquivos, cache 18 e identidade 10, em perfis frescos. Não é uma revisão aprovada para release. [Estado do experimento](reports/COR-SAIDA-V3-EXPERIMENTO-ESTADO-2026-10-02.json). Comparação independente de cinco conversores em FFV1 também foi registrada; não equivale a aprovação de composição/cache/interface: [diagnóstico](reports/COR-CONVERSAO-ARREDONDAMENTO-2026-10-02.json).

Continuam necessários: integral atual, correção das regressões de cor, integração posterior da retomada de prévia, diagnóstico Windows, pacote e os demais fluxos de `PLANO-CONCLUSAO-PVS-1.0.md`. Nenhum percentual de testes aprovados representa a conclusão do editor completo.
