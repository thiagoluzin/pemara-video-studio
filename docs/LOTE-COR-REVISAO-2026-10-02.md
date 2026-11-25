# Cor de saída e disputa de revisão — 02/10/2026

**Resultado posterior:** V2 encerrou 486 casos com seis falhas; combinado cor/revisão encerrou 489 com as mesmas seis falhas. Não há gate lento aprovado de cor. Correção independente de comandos/cache integrada e validada na raiz; ver [lote atual](LOTE-COMANDOS-CACHE-2026-10-02.md). Handles 63181/67241 mencionados abaixo são históricos.

Revisões isoladas posteriores ao lote de cor. **A raiz e o executável não receberam estas alterações.** O alvo continua sendo todos os fluxos de `PLANO-CONCLUSAO-PVS-1.0.md`.

## Regressões da primeira revisão de cor

O lento 64772 encerrou com código 1: 486 casos individuais, 474 aprovados e 12 falhas, nenhum erro/ignorado. A conversão final também entrava nos grafos inline das filhas; esses grafos alimentam efeitos e transições do pai, antes de existir uma saída codificada. Os testes existentes de referência independente foram preservados. [Manifesto e IDs das falhas](reports/COR-SAIDA-ESTADO-2026-10-02.json).

`output_color_v2_stage` limita a conversão ao final efetivamente codificado (`composition_duration is None`). A geração de trechos passa a 17 e a identidade da prévia a 10. São 374 fontes congelados, três diferenças para a primeira revisão: render, cache e identidade da prévia. [Manifesto V2](reports/COR-SAIDA-V2-ESTADO-2026-10-02.json).

- Dez direcionados passaram: os dois casos de composição independente reproduzidos, mais oito cenários de matriz/paleta. XML `COR-SAIDA-V2-REGRESSOES-2026-10-02.xml`.
- 185 afetados rápidos passaram; uma comparação existente entre imagem/áudio/seek da prévia e exportação também passou, sem alterar suas tolerâncias.
- Oito cenários repetidos com preservação de arquivos passaram. Os seis SDR somam 12 arquivos, 108 quadros e 648 pontos de paleta; todos passaram referência RGB, duração A/V e decode completo. [Prova por quadro](reports/COR-SAIDA-V2-TODOS-QUADROS-2026-10-02.json). As duas saídas gerenciadas continuam sem referência independente da aparência pretendida.
- A tentativa de preservar o diretório temporário do primeiro gate falhou porque o pytest já o havia removido. Log retido em `COR-SAIDA-V2-TODOS-QUADROS-2026-10-02.log`; a prova válida veio da nova execução com `PVS_COLOR_EVIDENCE`, com log separado `COR-SAIDA-V2-TODOS-QUADROS-SDR-2026-10-02.log`.
- A entrada normal da aplicação apresentou azul HD `(0,0,252)`, anteriormente `(0,15,255)`. End de 1 s confirmou PTS 967634 µs com a cor corrigida.
- Seis projetos privados de paleta passaram no Windows/D3D11, incluindo entradas sem matriz, BT.601/BT.709, SD/HD, camadas e transição. Amostras do decoder e pixels das capturas reais foram comparados; diferença máxima das capturas: quatro níveis. [Prova física V2](reports/COR-SAIDA-V2-PALETA-NATIVA-2026-10-02.json). Projetos semeados não comprovam os gestos de criação. Estas provas são pausadas e SDR.

O lento V2 63181 permanece em execução; marcador parcial sem falhas não é resultado final. A janela V2 registrou cinco estados transitórios de conflito de revisão, embora os sinais de erro e avisos QML tenham permanecido vazios. O diagnóstico COM `0x8001010d` continua no log e não foi apagado.

## Disputa de revisão reproduzida e reparo posterior

A revisão de um projeto passou de 5 para 6 durante a abertura. A comparação dos snapshots mostrou somente `thumbPath`, `wavePath`, revisão e timestamp alterados pelo cache da biblioteca. A prévia conservava a revisão anterior durante seu debounce, e `start_preview` rejeitava a solicitação.

O teste `test_preview_revision_race.py` usa a suite e o despacho reais. Comita esses metadados antes do despacho ou entre a verificação e `start_preview`; ambos devem chegar à prévia pronta sem estado de erro. Uma falta de espaço independente deve continuar visível. Antes: duas falhas e um aprovado; depois do reparo: três aprovados. Os três também passaram a partir do arquivo registrado na revisão atual (`COR-REVISAO-DIRECIONADOS-2026-10-02.xml`).

`color_revision_stage` relê a identidade antes de despachar. Se um conflito ocorrer depois dessa leitura, só reagenda quando a identidade realmente mudou. Erros reais continuam no estado de erro. Não reduz o controle de revisão da suite nem aceita jobs de outra identidade.

São 375 fontes; para V2 mudaram somente preview controller, teste novo e registros de testes. Ruff e compilação passaram. Os 185 afetados rápidos passaram, sem falhas/erros/ignorados. O lento combinado 67241 está em execução nos fontes congelados. [Manifesto combinado](reports/COR-REVISAO-ESTADO-2026-10-02.json).

A entrada normal da revisão combinada repetiu os seis cenários com projetos privados novos. Todos chegaram à prévia pronta; alterações observadas de revisão foram retomadas sem estado de erro no trace de 100 ms. Esse intervalo não exclui estados mais curtos. Os seis grupos de amostras do decoder e das capturas reais passaram (máximo nas capturas: quatro níveis). Encerramento 86682 com código zero, sinais de erro/avisos QML vazios. O diagnóstico COM permanece no log; não declarar logs completamente limpos. [Prova física combinada](reports/COR-REVISAO-PALETA-NATIVA-2026-10-02.json). O observador apenas lê o estado; inputs ocorreram via Computer Use. Essas provas não cobrem playback contínuo, HDR, saídas gerenciadas ou gestos de criação dos projetos.

## Integral da raiz e Jev

O integral da raiz 78829 encerrou com código 1: 2.626 casos individuais, **2.624 aprovados, um erro de setup e um ignorado**. `test_align_qml.py::test_distribuir_espicha_o_clipe_do_meio` falhou na segunda inserção do fixture. O módulo inteiro repetido sem alterações passou cinco casos; isso não explica nem repara a causa original e não aprova a suíte integral. [Estado da raiz](reports/PROJETO-FORMATO-DOMINIO-RAIZ-ESTADO-2026-10-02.json).

TypeSafe/Jev foi usado somente pelo agente para revisar afirmações/evidências, conforme [skill local](<C:/Users/PEMARA TECH/.agents/skills/typesafe-ai/SKILL.md>) e [API oficial](https://docs.typesafe.ai/api). Nenhuma chave ou API foi adicionada ao editor. [Resultado consultivo](reports/COR-REVISAO-JEV-2026-10-02.json): afirmação composta de cor ficou incerta (0,45); reparo delimitado de revisão recebeu 0,70; afirmações de aprovação ampla e release, 0,01. Não há aprovação automática a partir dessas probabilidades; testes, arquivos, hashes e comportamento observado continuam sendo as evidências objetivas.

## Próximos critérios

Conferir os resultados terminais de 63181 e 67241; investigar qualquer falha sem diminuir tolerâncias; encerrar e registrar a janela combinada; investigar o erro integral da raiz com diagnóstico do sinal da timeline; integrar somente a revisão validada preservando os demais arquivos; executar validações da raiz/pacote. Gerenciamento de cor independente, HDR/corpus longo, projeção/gestos herdados amplos e os demais fluxos do plano continuam abertos.
