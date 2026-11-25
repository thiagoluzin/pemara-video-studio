# Composicao herdada ao Achatar — em validacao

**Revisao posterior:** v12 encerrou gate lento com 1219 testes, zero falhas/erros/ignorados. O reparo da origem foi aplicado em v13, com provas e limites em [LOTE-ORIGEM-COMPOSICAO-2026-10-01.md](LOTE-ORIGEM-COMPOSICAO-2026-10-01.md). O texto abaixo registra o estagio anterior, incluindo sua reproducao; nao transferir gates para novos fontes.

Estado: fontes/cache v12, sem candidata nova e sem promocao do EXE. O recurso completo e o editor permanecem abertos. Este lote sucede a emenda composta v11, cujo gate lento terminou com 704 testes, zero falhas/erros/ignorados; essa prova pertence aos fontes anteriores, registrados em `reports/EMENDA-COMPOSTA-EM-VALIDACAO-2026-10-01.json`.

## Mudanca instalada

Achatar uma filha inteira sem recorte/retiming conserva uma composicao explicita. `compositionGroups` guarda os atributos do pai e settings/faixas/mix da filha; nao guarda um snapshot dos clipes. Os clipes originais editaveis carregam `compositionGroupIds`. O grafo cria uma filha virtual a partir dos membros atuais e aplica o efeito/ganho do antigo pai depois de compor suas faixas, sob um unico encoder final. Split, efeitos, trim e delete continuam alterando essas fontes.

O Inspector mostra Composicao herdada, volume, mute e pilha de efeitos com parametros, ordem, ativacao e remocao. Foram corrigidos tres defeitos encontrados durante a validacao: undo nao restaurava os atributos herdados; aninhar um membro descartava sua ligacao com a composicao; largura/foco dos controles impedia clique em efeitos e uso do teclado no volume. A restauracao inclui os metadados da sequencia ativa; aninhar conserva a parte comum da cadeia de composicoes. Selecoes de composicoes incompatíveis sao recusadas atomicamente no estado atual.

O cache v12 inclui os metadados herdados e conserva textos/legendas dentro do grupo, antes dos efeitos do pai. Nao aplica busca de entrada ou reutilizacao espacial isolada aos membros quando nao ha prova de independencia. O transporte passou a usar o relogio compartilhado: um corte seco em 1,5 s seguido de um clipe de 0,1 s termina em 1,6 s, sem recuperar a cauda encoberta do clipe anterior.

## Evidencias delimitadas

| Ensaio | Resultado e limite |
|---|---|
| `COMPOSICAO-HERDADA-MIDIA-FINAL-2026-10-01.xml` | Dois testes passaram: dez estados de efeitos/ganho, split, edicao, undo/redo, trim/delete contra fronteira FFV1/PCM independente; duas faixas/settings/audio e efeitos do pai com Achatar. Todos os quadros, PCM, preview e export comparados. Anterior ao reparo final da duracao do transporte. |
| `COMPOSICAO-HERDADA-LEGENDA-CACHE-2026-10-01.xml` | Um teste passou: legenda antes de blur/brightness herdados; edicao posterior comparada com referencia aninhada, 240 quadros e cache real de tres trechos. Anterior ao reparo final do transporte. |
| `COMPOSICAO-HERDADA-QML-VALIDADO-2026-10-01.xml` | Um teste passou na janela QML offscreen: mouse, efeitos/mute, volume por teclado e historico. Nao substitui homologacao fisica; captura offscreen mostrou problema de fontes tipograficas do ambiente. |
| `COMPOSICAO-HERDADA-DURACAO-2026-10-01.xml` | Modelo/grafo e controller passaram; transporte usa 1,6 s no corte com entrada curta. |
| `COMPOSICAO-HERDADA-DURACAO-MIDIA-REPLAY-2026-10-01.xml` | Um teste passou: 32 quadros/1,6 s em preview/export, pixels e PCM contra concat independente. Primeiro ensaio falhou no helper da referencia que tentava importar 2 s de uma midia de 1,6 s; nao foi defeito do editor. |

Relatorios de tentativas anteriores permanecem preservados. A primeira repeticao da matriz de dez estados encontrou uma referencia incorreta para delete: um vazio desativa o fade. A referencia foi corrigida para corte seco e silencio no vazio; as tolerancias de imagem/audio nao foram afrouxadas.

Os gates finais rapidos/lentos dos fontes atuais constam em `reports/COMPOSICAO-HERDADA-EM-VALIDACAO-2026-10-01.json`, com hashes e estado dos processos. Compilar/Ruff passaram. `git diff --check` geral encontrou uma linha vazia extra preexistente em `tests/test_jev.py`; nao limpar trabalho alheio para encerrar este lote. Logs de alguns testes da janela inteira emitiram acessos QML a controllers nulos; a causa e o alcance precisam ser investigados antes de afirmar ausencia de erros na interface.

Jev foi usado somente pelo agente: `reports/JEV-COMPOSICAO-HERDADA-2026-10-01.json`. O julgamento da arquitetura foi incerto (0,56), com escopo temporal ainda aberto (0,96) e prontidao baixa (0,02). Nenhuma chave/API foi incorporada ao editor; esses numeros nao sao porcentagens de conclusao nem substituem as provas reais.

## Contratos que continuam abertos

**Reproducao adicional, anterior ao proximo reparo:** excluir o primeiro membro reinicia a automacao de volume do pai. Imagem identica e 70 quadros; erro PCM RMS 0,027002, razao de nivel 0,508802 em preview/export contra filha aninhada viva. A matriz anterior nao cobria essa exclusao. [Prova](reports/COMPOSICAO-HERDADA-ORIGEM-REPRODUCAO-2026-10-01.json) e [plano do reparo e do contrato temporal completo](PLANO-TEMPO-COMPOSICAO-HERDADA-2026-10-01.md). Corrigir origem persistente e gestos/migracao correspondentes antes de considerar a composicao herdada validada.

1. Achatar janela recortada, reverse, speed/ramp/freeze depois de compor a filha, com fase correta do fade, clipes originais editaveis e handles. Esses caminhos ainda usam a projecao legada; nao concluir por grupos inteiros.
2. Edicao explicita de settings/faixas/grade/timecode/submix/automacao herdados; preservar e expor o contrato completo, incluindo multiplos grupos/ancestrais.
3. Validar mover/religar/copiar/colar, selecao parcial, exclusao dos primeiros membros, faixas novas e ganho ao aninhar novamente. O grupo usa membros vivos, mas isso por si so nao prova todos esses fluxos.
4. Reconciliar duracao/tempo e audio nas combinacoes amplas de varias faixas, vazios, captions, FPS fracionario, oito niveis, retiming e transicoes personalizadas.
5. Gate integral, candidata nova, conferencia de bundle/checkpoint e janela fisica quando o contrato do recurso estiver implementado; cancelamento/erros/migracao, HDR/alpha e corpus longo/4K. Todos os demais criterios do plano de editor completo continuam no escopo.
