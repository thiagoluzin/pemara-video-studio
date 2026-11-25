# Fidelidade da prévia e validação mais cedo — 02/10/2026

O integral 86184 da raiz terminou com código 1: 2.633 casos únicos, 2.622 aprovados, dez falhas, zero erros e um ignorado. Levou 1.921,9 segundos com dois processos e `loadscope`. Os 343 rápidos/367 lentos anteriores continuam sendo evidência daquela revisão, não aprovação integral. [Resultado integral](reports/COMANDO-CACHE-RAIZ-INTEGRAL-2026-10-02.xml).

## Correção do contrato dos testes

As dez falhas foram em cinco ações de keyframes/automação, uma de snap e quatro de overlay. A captura do sinal `errorOccurred` identificou o mesmo erro nos três módulos: `'FakeSuite' object has no attribute 'lock'`. Esses doubles não acompanhavam o contrato do `RLock` da suite real, usado pelo reparo transacional. [Diagnóstico](reports/COMANDO-CACHE-DOUBLES-DIAGNOSTICO-2026-10-02.json).

Os três doubles receberam `RLock`; o mapa de dependências de `edit_commands.py` passou a incluir seus módulos para detectar essa incompatibilidade no loop rápido. As asserções foram conservadas. Os módulos de produção continuam com os mesmos hashes da prova nativa anterior. Há backup conferido dos quatro arquivos anteriores em `artifacts/composicao_herdada_20261001/root_before_double_protocol`.

A nova raiz passou os dez casos anteriores no rápido, mas o gate encerrou com uma falha diferente: 375 casos/374 aprovados, zero erros/ignorados, 161,6 segundos. A janela pequena de exportação cumpriu as asserções de tamanho e acesso ao botão, mas o teste recusou avisos QML de `CaptionDialog` e sinal `onPhraseFound`. Essa ocorrência não foi suprimida e não está explicada. O mesmo caso passou no integral anterior e no lento posterior. O lento 7251 encerrou com código zero: **399 casos únicos aprovados**, zero falhas/erros/ignorados, **163,0 segundos**. Ruff e compilação dos quatro arquivos passaram. [Rápidos da revisão](reports/COMANDO-CACHE-DOUBLES-RAPIDOS-2026-10-02.xml), [lentos da revisão](reports/COMANDO-CACHE-DOUBLES-LENTOS-2026-10-02.xml), [manifesto da revisão](reports/COMANDO-CACHE-DOUBLES-ESTADO-2026-10-02.json).

O tempo agregado dos 35 casos de `test_group_composition` no integral foi 1.510,97 s; `test_preview_cache` teve 327,64 s/42 casos e `test_nested_render`, 243,55 s/dois casos. Esses tempos podem se sobrepor entre os dois processos. O módulo de composição domina a duração e permanece numa unidade de `loadscope`; aumentar processos por si só não divide seus casos. A amostra dos processos não demonstrou deadlock.

Foi instalada uma ferramenta de diagnóstico apenas em `artifacts/.../profiler_tool`, sem alterar dependências do editor. A amostra dos processos exclusivos do integral registrou um worker ocioso e o outro em `test_child_without_base_video_has_real_canvas_and_content`, aguardando o job de prévia. Não foram coletadas variáveis locais. O integral terminou normalmente com código 1 antes da segunda amostra; não houve encerramento forçado nem diagnóstico confirmado de deadlock.

## Separar conversão de compressão

O diagnóstico preservou os grafos verdadeiros de prévia e os repetiu com FFV1 sem perdas. Na fonte direta, a diferença média RGB contra a fonte foi 2,1315 na prévia e 1,1931 no replay sem perdas. Em dois níveis com filho repetido e lacuna, as diferenças da prévia foram 2,0778/2,0917; o mesmo grafo sem perdas ficou em 1,1931 nos dois trechos. A lacuna foi decodificada e permaneceu preta. Isso separa parte do custo de conversão da perda adicional do encoder; não homologa a interface. [Diagnóstico](reports/COR-CACHE-FRONTEIRA-DIAGNOSTICO-V3-2026-10-02.json).

Os quatro primeiros casos de composição que falharam anteriormente não usam cache de trechos: são menores que oito segundos e têm 20 FPS. O último caso, de oito segundos a 25 FPS, usa o cache. Dois diagnósticos anteriores esperaram instrumentação de cache em projetos inelegíveis e falharam; os logs e perfis foram conservados. Não se atribui toda a diferença ao cache.

A cópia V4 usa CRF 20 nos dois caminhos de prévia, com cache 18/identidade 11. Encerramento 39067 com código 1: 14 direcionados, 13 aprovados, uma falha e zero erros/ignorados. Os três alinhamentos, os dois níveis/lacuna, as oito paletas e o caso desktop passaram. O aninhamento com transição, vídeo posterior e legenda ainda teve diferença média 2,1060, acima do limite original de 2. [Resultado V4](reports/COR-SAIDA-V4-DIRECIONADOS-2026-10-02.xml).

## Custo medido antes da escolha

Os grafos reais de referência e aninhado do caso restante foram repetidos duas vezes em cada qualidade, sem substituir os resultados dos jobs. São 110 quadros, 320×240, 20 FPS, 5,5 segundos, fade e legenda. Todos os arquivos passaram sondagem e decode. [Comandos, fontes, medições e arquivos](reports/PREVIA-FIDELIDADE-CUSTO-2026-10-02.json).

| CRF | Diferença RGB aninhado/referência | Tamanho médio dos dois arquivos | Tempo médio de codificação |
| --- | ---: | ---: | ---: |
| 23 | 2,4024 | 248.302 bytes | 0,445 s |
| 20 | 2,1060 | 289.314 bytes | 0,453 s |
| 19 | 2,0146 | 304.856 bytes | 0,568 s |
| 18 | 1,9468 | 321.941 bytes | 0,561 s |

O replay sem perdas ficou em 1,4113. O CRF 18 atendeu ao limite sem mudar as asserções; os arquivos foram cerca de 30% maiores que CRF 23. Esses tempos curtos têm somente duas repetições e concorrência com a suíte integral, portanto não justificam previsão de desempenho em 4K ou projetos longos.

A cópia V5 manteve CRF 18/preset veryfast nos dois caminhos de prévia, cache 19/identidade 12, sem alterar os parâmetros da exportação final. O lento 77455 terminou com código 1: **558 casos únicos, 557 aprovados, uma falha**, zero erros/ignorados, 1.798,7 segundos. Todos os 35 casos de composição passaram. A única falha restante foi a comparação de pixels no decoder Qt. [Resultado V5](reports/COR-SAIDA-V5-LENTOS-2026-10-02.xml).

## Converter Qt e teste nativo

Os mesmos MP4s, com os mesmos hashes, foram abertos nos dois contextos Qt. No offscreen, o pixel do overlay diferiu 20 níveis RGB; no Windows, dois níveis. Ambos reportavam BT.709 e faixa limitada. A leitura do código oficial Qt 6.11.2 identificou que o fallback CPU de `toImage()` usa coeficientes fixos quando não há RHI. O aplicativo usa o contexto gráfico Windows/D3D11. [Comparação medida](reports/QT-MATRIZ-CPU-DIAGNOSTICO-V2-2026-10-02.json), [fontes oficiais locais e hashes](../artifacts/composicao_herdada_20261001/qt_6_11_2_color_sources/sources.json).

V6 executa esse contrato inteiro num subprocesso Qt nativo. A equivalência AST confirma o mesmo corpo de teste: pontos RGB ≤10, diferença média do quadro <4, busca pausada/PTS, duas frequências de áudio e reprodução até o fim. Nenhuma asserção foi relaxada. Os outros sete casos do módulo continuam no processo habitual. O subprocesso conserva XML, log, MP4s e último quadro. O mapa explícito do módulo evita selecioná-lo por heurísticas amplas, conservando a fumaça obrigatória.

V6 isolada: 36 rápidos em 6,6 s e 44 lentos em 59,3 s, todos aprovados. Os módulos de produção têm os mesmos hashes V5. A cobertura combinada é **550 casos V5 inalterados + oito casos desktop atuais**, não uma nova rodada única de 558. Na janela normal, três das seis cenas preparadas foram abertas: HD sem metadados, camadas BT.709 e transição 601. As capturas físicas tiveram erro máximo de quatro níveis; não houve sinal de erro nem aviso QML observado. A transição chegou ao fim lógico de dois segundos, mas o sink final ficou inválido e a métrica de viewport permaneceu nula. O diagnóstico Windows 0x8001010d continua no log. [Estado delimitado](reports/COR-SAIDA-V6-NATIVO-ESTADO-2026-10-02.json).

## Fontes integrados e gate do lote

Nove arquivos foram aplicados na raiz, com backup em `artifacts/composicao_herdada_20261001/root_before_color_v6`. Os 377 hashes inteiros conferem com V6. Ruff, compilação e diff dos arquivos alterados passaram; o diff global também registrou uma linha vazia preexistente em `tests/test_jev.py:140`.

**Na raiz integrada: 245 rápidos aprovados em 11,7 s; 44 lentos de prévia aprovados em 54,5 s.** A janela normal foi aberta num perfil novo, com IA desligada, e confirmou HD e transição por gestos reais. Duas cenas, não seis; encerramento zero, nenhum sinal de erro ou aviso QML observado. O diagnóstico COM continua registrado. Cinco prévias das duas sessões nativas passaram FFprobe e decode A/V completo. A mídia da transição dura 1,9 s e o transporte chega a 2 s pela sobreposição; não é prova de PTS final válido. [Mídia](reports/COR-SAIDA-V6-MIDIA-NATIVA-2026-10-02.json), [estado atual da raiz](reports/COR-SAIDA-V6-RAIZ-ESTADO-2026-10-02.json).

Integral atual **11694 em execução**, nos 377 fontes congelados, dois processos/loadscope, com exceções de threads elevadas a erro. A suíte completa é executada uma vez no fechamento deste lote. Os 558 casos combinados anteriores e as provas da janela não substituem o resultado terminal desse integral. Não há promoção do EXE ou aprovação do editor completo. Permanecem abertos o diagnóstico COM, a ocorrência QML intermitente anterior, a validação ampla do plano e o pacote.

Investigação posterior localizou a chamada COM na acessibilidade nativa: o plugin `qwindows.dll` chama `UiaReturnRawElementProvider`, confirmado por pilha e leitura offline do thunk/IAT. Uma ocorrência de primeira chance; a sessão privada continuou respondendo e encerrou com código zero. Não houve supressão da exceção ou mudança de acessibilidade. A origem está localizada, mas o efeito em todos os clientes e no pacote permanece pendente. [Diagnóstico e fontes primárias](DIAGNOSTICO-COM-2026-10-02.md).
