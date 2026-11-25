# Entrega da busca semântica — 20/10/2026

**Executável entregue e instalado:** `D:\Pemara_editor\PemaraVideoStudio.exe`.
SHA-256 `87082023eb64894649a866d6002e7a3bd4316b46bc3c02d9b3b712d044713fd4`, 205.115.765 bytes.
Recibo: [ENTREGA-BUSCA-SEMANTICA-2026-10-20.json](reports/ENTREGA-BUSCA-SEMANTICA-2026-10-20.json).

O executável anterior (20/10, correção das 500 cenas, SHA `32a8d8f6…`) foi copiado antes da
troca para `artifacts/release_20261020-semantica/root_before/`, junto das quatro configurações de
runtime; o manifesto `backup-before-install.json` traz os hashes anteriores.

## O que era

A busca por conteúdo era **lexical**: todos os termos da consulta precisavam aparecer no texto do
registro. "gravação de amanhã" não encontrava "Amanhã vamos gravar uma nova história", porque
`gravação` ≠ `gravar` e a conjunção exigia todos os termos.

## O que passou a existir

A consulta pode ser **entendida** pelo modelo local, que devolve termos equivalentes; os registros
que casam com esses termos entram como **complemento** da busca literal, nunca no lugar dela:

- `content_search(..., semantic=True)` mantém a parte literal intacta (mesmos termos, mesmo
  ajuste de palavra, mesmo tempo de abertura) e acrescenta os registros da paráfrase, marcados
  em `match: "semantica"`;
- a expansão usa o **modelo local** (Ollama em `127.0.0.1:11434`, o mesmo que descreve as cenas),
  sem nuvem e sem TypeSafe integrado no produto;
- o casamento aceita o **radical**: `gravação` casa com `gravar`; artigos e preposições da
  expansão são descartados;
- sem modelo no ar, a busca volta a ser literal e continua funcionando — nada quebra;
- o painel da Biblioteca ganhou a caixa **Semântica (paráfrases)**, desligada por padrão: quem
  quer o comportamento antigo não paga o custo do modelo; o resultado marcado mostra "· paráfrase".

## Como foi verificado

**No índice real** (ensaio com a inferência retida da entrega de 16/10, sem refazer ASR, análise
ou OCR; recibo em `artifacts/ensaios/`):

| Consulta | Literal | Semântica | Abertura |
|---|---|---|---|
| "nova história" | acha a fala, `match: literal` | — | 5,04 s (primeira palavra que casa) |
| "gravação de amanhã" | não acha (exige todos os termos) | acha a mesma fala por `amanha` + `gravacao` | 3,88 s (início da fala) |
| "fundo vermelho" | acha a descrição da cena | — | — |
| "placa vermelha com letras brancas" | não acha | acha a descrição por `vermelho`, `branco`, `letras` | — |
| "alguém conversando" | não acha | acha o rótulo de som por `conversa` | — |

A literal continua **primeiro** quando as duas encontram o mesmo registro, e o controlador do
painel abriu o trecho no tempo correto (5,04 s), como antes.

**No executável empacotado e instalado**: a jornada `--content-check` semeia 600 cenas, acha a
cena de 590 s (depois do limite de listagem), confirma a leitura do registro, lista 100 cenas
parecidas incluindo as que estão depois da 500ª, abre o resultado em 590,0 s e — com o modelo
local no ar — resolve a paráfrase "quem apresenta diante da câmera" para a descrição da cena
(`semanticFound: 1`, `semanticStart: 10.0`). O `--smoke` e o `--checkpoint` passaram, com export
H.264/AAC 854×480, 60 quadros, 2 s e decode integral limpo.

Bundle conferido: 163 módulos Python por igualdade de código com a árvore congelada, 44 QML/JS/
`qmldir` byte a byte, ponto de entrada igual, e `editor_core.content_index`,
`desktop.controllers.content_search_controller` e `app.main` presentes.

## Limites desta entrega

Não houve suíte integral, afetados amplos, corpus extenso, uso da tela ou do microfone. A
semântica depende do modelo local no ar; sem ele, a busca segue literal. Esta entrega cobre a
busca semântica e sua instalação — não é homologação do editor completo nem da interface Windows.
A lista de critérios continua em [CONCLUSAO-CONSOLIDADA-2026-10-20.md](CONCLUSAO-CONSOLIDADA-2026-10-20.md).

## Continuidade

As próximas frentes, por ordem: **trim avançado** (Trim Monitor/Dynamic Trim/JKL Trim),
**Auto Reframe** e **layouts completos** com painéis destacáveis. São frentes distintas, fechadas
uma a uma. A escolha do mecanismo de busca não implicou integrar TypeSafe ao produto, e o
critério do corpus (P127) segue aberto: a medição de qualidade precisa de um corpus rotulado.
