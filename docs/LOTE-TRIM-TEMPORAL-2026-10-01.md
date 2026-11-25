# Trim no tempo de saida — 01/10/2026

Estado: em validacao. Editor completo permanece em desenvolvimento. Nao promover executavel nem encerrar F04/F05 ou itens 328–330 por este lote.

## Alteracoes

O gesto de trim normal envia a borda e o tempo de saida para `trim_clip_edge`, em vez de calcular fonte = tempo x velocidade no controller. O nucleo integra rampas, inverte a janela no reverso, preserva curvas e silencio de rampa, respeita travas de faixa/clipe e grava uma unica revisao. Outros clipes conservam suas posicoes.

Extensoes param nos handles disponiveis, inclusive quando atravessam um degrau de velocidade que antes estava fora do clipe. Sequencias aninhadas usam a timeline da filha como fonte. Congelamento conserva seu quadro de ancora ao cortar e admite espera maior que a duracao do arquivo; a ancora continua sendo validada.

O ensaio de midia revelou que o grafo de faixa unica eliminava o vazio ANTES do primeiro clipe. A primeira exportacao tinha 1,5 s em vez dos 2,5 s esperados. O grafo agora insere o preto inicial depois da composicao dos clipes, conservando efeito/mascara/congelamento restritos ao conteudo. [Prova anterior](reports/TRIM-MIDIA-REPRODUCAO-2026-10-01.xml).

Ripple trim tambem conserva a marca interna de silencio quando o recorte deixa apenas um degrau da rampa. Alterar explicitamente a velocidade continua limpando essa politica anterior.

## Evidencias

- 21 novos cenarios no controller: fontes/curvas, reverso, extensoes, congelamento, aninhamento, reabertura, travas e historico. Comparacao de curvas em 41 amostras por propriedade/caso; transformacoes sao exercitadas na faixa de overlay, onde o modelo as suporta.
- Quatro ensaios QML offscreen com arrasto real das alcas esquerda/direita de pai aninhado, rampa e reverso. Modelo/historico/restauracao passaram, sem avisos durante a janela de verificacao. Nao equivalem a mouse/teclado na janela fisica.
- 34 arquivos reais (17 estados x preview/export), 320x240/20: trim das duas bordas, ordem normal/reversa, video direto/aninhado, undo/redo e extensao do congelamento. Todos os quadros passaram contra a ordem conhecida de cores e preto; FFprobe confirmou dimensoes/FPS/duracao; audio ausente ou silencioso, sem reativacao apos recortar a rampa. Congelamento de fonte de 4 s estendido a 5 s manteve o quadro verde em todos os 100 quadros. [JUnit](reports/TRIM-MIDIA-2026-10-01.xml), [dados](../artifacts/trim_20261001/media/media_validation.json).
- Gate afetado rapido apos o reparo do grafo: 835 testes, zero falhas/erros/ignorados, 115,3 s no runner. [JUnit](reports/TRIM-AFETADOS-FINAL-2026-10-01.xml). O acoplamento de `test_trim_ops`/automacao de audio foi ampliado depois desse gate e sera coberto no lento.
- Ruff e compilacao Python dos modulos alterados passaram. Harnesses antigos do gate rapido ainda emitem avisos de controllers nulos ao fechar; o teste novo QML verifica sua sessao sem avisos. Nao declarar logs fisicos limpos por essas provas.
- Revisao adicional Jev 1.13.0: suporte aos reparos limitados 0,87; necessidade do limite de composicao da filha 0,87; conclusao de todos os trims 0,12; editor completo 0,15. Esses julgamentos nao representam percentual de acabamento nem substituem gates. [Registro](reports/JEV-TRIM-2026-10-01.json). Credencial somente no processo do agente, nenhuma chave no aplicativo.

## Falta para fechar este lote

O primeiro gate afetado lento executou 1010 testes e encontrou uma falha de avisos QML no teste de atalhos; as acoes de excluir/undo/redo passaram. O teste isolado passou, mas a repeticao do modulo inteiro reproduziu o mesmo problema de metadados do copiloto em outro teste. A causa ainda nao foi provada integralmente; o callback `_poll` conectado ao timer foi declarado `@Slot()`, evitando a extensao dinamica de seu metaobjeto. A [orientacao do Qt](https://doc.qt.io/qtforpython-6/tutorials/basictutorial/signals_and_slots.html#the-slot-class) recomenda essa declaracao, especialmente com QML. Depois do reparo, modulo QML + copiloto + declaracoes de slots passaram: 58 testes em 68,16 s. [Resultado](reports/TRIM-QML-SLOT-2026-10-01.xml). Gate afetado lento repetido em andamento: `TRIM-AFETADOS-LENTOS-FINAL-2026-10-01`; nao declarar o primeiro gate aprovado.

Gate afetado lento final passou: 1023 testes, zero falhas/erros/ignorados, 411,1 s no runner. [Resultado final](reports/TRIM-AFETADOS-LENTOS-FINAL-2026-10-01.xml). A repeticao passou depois do reparo do slot; a prova nao determina sozinha a causa de todos os avisos antigos de teardown.

Gate completo deste lote passou: 2452 aprovados, um ignorado, zero falhas/erros; 1255,4 s no runner. [JUnit](reports/TRIM-SUITE-FINAL-2026-10-01.xml). Hashes dos fontes congelados conferidos antes da integracao do lote seguinte. O gate temporal anterior (2422 aprovados e um ignorado) antecede estas alteracoes e nao vale como gate final do trim.

Primeira candidata de trim compilou em 237,49 s, mas antecede o reparo do slot. Candidata final `dist_release_candidate_20261001_trim_final/PemaraVideoStudio.exe` compilou em 248,24 s: SHA-256 `95FE87D3C44E1489CCABCC85955FC81B289B993AF654881C99C22B07B5A622B8`. Conferidos 15 modulos (incluindo copiloto) e 34 QML; nada obrigatorio ausente. Checkpoint importou/editou/salvou/reabriu/exportou/reproduziu; H.264/AAC 854x480/30 por 2 s passou FFprobe e decode integral. [Bundle](reports/TRIM-BUNDLE-2026-10-01.json), [checkpoint](reports/TRIM-CHECKPOINT-2026-10-01.json), [midia](reports/TRIM-CHECKPOINT-MIDIA-2026-10-01.json).

Trim/export/historico ainda precisam da janela fisica quando nao houver uso concorrente do computador. Candidatas `dist_release_candidate_20261001_nested` e `dist_release_candidate_20261001_trim` sao anteriores aos fontes finais deste lote. EXE principal preservado (hash AB71F5BAB50889EAAF11F20D91741036E3E7EFFF2B32B14B33D6961FCB9285AF).

Monitor de trim, dynamic trim e JKL trim 328–330 continuam abertos. Trim por janela de fonte no Inspector, combinacoes extensas com transicoes/mix/automacao e corpus longo ainda precisam de homologacao. Composicao aninhada do grupo continua pendente, conforme [reproducoes](reports/NESTED-GRUPO-REPRODUCAO-2026-10-01.json).
