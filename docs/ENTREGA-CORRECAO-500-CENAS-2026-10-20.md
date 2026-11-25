# Entrega da correção das 500 cenas — 20/10/2026

> **Recebido intermediário.** O executável vigente instalado é o da release de
> 20/10 com a [busca semântica](ENTREGA-BUSCA-SEMANTICA-2026-10-20.md) (SHA-256
> `87082023eb64894649a866d6002e7a3bd4316b46bc3c02d9b3b712d044713fd4`). O EXE desta entrega
> (`32a8d8f6…`) está preservado em `artifacts/release_20261020-semantica/root_before/`.
> A correção das 500 cenas continua válida e presente no executável vigente.

**Executável entregue e instalado:** `D:\Pemara_editor\PemaraVideoStudio.exe`.
SHA-256 `32a8d8f6b5555520df00e884ed972f8f84ae6bada8d25b1f6a6ff7ee6ac36085`, 205.109.390 bytes.
Recibo: [ENTREGA-CORRECAO-500-CENAS-2026-10-20.json](reports/ENTREGA-CORRECAO-500-CENAS-2026-10-20.json).

O executável anterior (16/10, SHA `d8ec5a5522f4ccc696998528c16e150e203fc2e0ddd9b4737ecb53f5d5705c72`)
foi copiado antes da troca para `artifacts/release_20261020/root_before/`, junto com as quatro
configurações de runtime; o manifesto `backup-before-install.json` traz os hashes anteriores.

## O defeito corrigido

A busca por conteúdo verificava o resultado e montava as "cenas parecidas" sobre a **lista de
resultados truncada em 500 linhas**. Com mais de 500 cenas indexadas, um resultado válido ficava
fora da lista e era recusado como "a mídia mudou ou foi removida"; as cenas parecidas comparavam
a cena errada e ignoravam as demais.

Correção em `backend/editor_core/content_index.py` e `desktop/controllers/content_search_controller.py`:

- `content_row()` lê o registro exato no índice válido do asset (mídia conferida por identidade),
  em vez de procurar a linha numa lista truncada;
- `similar_content()` trabalha sobre o índice inteiro do projeto;
- a listagem continua limitada (5.000 linhas) e ganhou o botão **Mais**, que amplia o limite
  de 500 em 500, e o estado próprio de consulta vazia e de consulta sem resultado;
- a abertura continua abrindo o trecho como a busca o devolveu (palavra ajustada dentro da fala).

Prova: `tests/test_content_index_limits.py` (falha ao reintroduzir o código antigo) e a jornada
`--content-check` do próprio executável, registrada abaixo.

## O que foi empacotado e como foi conferido

| Fase | Resultado |
|---|---|
| Congelamento | 455 fontes e configurações congeladas; 403 arquivos Python compilados; Ruff sem aviso. Manifesto `artifacts/release_20261020/frozen.json` |
| Build | PyInstaller `--onefile` a partir da árvore congelada; candidata 205.109.390 bytes em 168 s |
| Bundle | 163 módulos Python conferidos por igualdade de código (`CodeType`) com a árvore, 44 QML/JS/`qmldir` byte a byte e ponto de entrada igual; `editor_core.content_index`, `desktop.controllers.content_search_controller` e `app.main` presentes |
| Jornada | `--smoke`, `--checkpoint` e `--content-check` no próprio executável, em perfil privado e sem tela |
| Instalação | Executável e quatro configurações trocados na raiz; hashes conferidos depois da troca |

Sete módulos continuam fora do pacote, os mesmos de 16/10: são workers e scripts executados
fora do processo (`content_index_worker.py`, `voice_conversion_worker.py`, `omnivoice_cli.py`,
`server.py`, `composition_views.py`, `frame_contributors.py`, `frame_path_sampling.py`). Os motores
e modelos neurais permanecem em `dados/runtime`.

## Jornada da correção, dentro do executável instalado

O executável instalado foi exercitado com `--content-check` em perfil privado, sem tela e sem
microfone:

- 600 cenas indexadas, uma por segundo;
- a busca por `zebra590` encontra a cena de 590 s — depois do limite de listagem;
- o registro continua legível no índice válido (`readable: true`), o que antes era recusado;
- as cenas parecidas trazem 100 resultados, incluindo cenas depois da 500ª
  (`similarBeyondLimit: true`);
- o controlador do painel abre o resultado no tempo correto (`openedStart: 590.0`).

O `--checkpoint` exportou H.264/AAC 854×480, 60 quadros, 2 s, com decode integral limpo, e o
`--smoke` criou, renomeou e excluiu projeto. A jornada repete o mesmo caminho de código com a
correção reintroduzida e falha com "o resultado valido foi recusado pela verificacao" — a prova
detecta o defeito, não apenas o código novo.

## Limites desta entrega

Não houve suíte integral, afetados amplos, corpus extenso nem uso da tela ou do microfone. Esta
entrega cobre a correção das 500 cenas e sua instalação; **não** é homologação do editor completo,
da interface Windows nem da qualidade de voz. A lista de critérios continua em
[CONCLUSAO-CONSOLIDADA-2026-10-20.md](CONCLUSAO-CONSOLIDADA-2026-10-20.md).

## Continuidade

O próximo lote de implementação é a **busca semântica**: o mecanismo atual é lexical e não
encontra paráfrases. A escolha do mecanismo não implica integrar TypeSafe ao produto. Depois,
as frentes são Trim Monitor/Dynamic Trim/JKL Trim, Auto Reframe e os painéis destacáveis com
layouts completos — cada uma fechada por conta própria.
