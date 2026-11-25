# Comandos temporais vinculados — diagnóstico e correção V1 (05/10/2026)

Estado: **private_repair_gates_parciais** — o defeito provado foi corrigido e tem provas próprias. **Integral, build, bundle, CLI, rota desktop e homologação física continuam pendentes.**

Esta etapa continua o [roteiro U01/U02](ROTEIRO-COMANDOS-VINCULADOS-U01-U02-2026-10-05.md) depois da [rota desktop do Slip](LOTE-SLIP-DESKTOP-2026-10-05.md). A leitura de código levantou o risco; o módulo de contrato **reproduziu antes de classificar**.

| Papel | Revisão |
|---|---|
| Diagnóstico (linha de base negativa) | `artifacts\composicao_herdada_20261001\source_linked_commands_baseline_20261005` — [manifest](reports/LINKED-COMMANDS-BASELINE-FONTES-ESTADO-2026-10-05.json) |
| Correção V1 | `artifacts\composicao_herdada_20261001\source_linked_commands_repair_v1_20261005` — [manifest](reports/LINKED-COMMANDS-REPAIR-V1-FONTES-ESTADO-2026-10-05.json) |

Ambas partem byte a byte da revisão do Slip desktop (428 fontes + 1 binário de runtime). A comparação dos dois manifestos aponta **um único arquivo diferente**: `backend/editor_core/trim_ops.py`. O módulo de contrato já existia na cópia de diagnóstico e foi preservado sem alteração.

## Linha de base reproduzida

`tests/test_linked_commands_contract.py` — 17 casos com mídia bilíngue real (440/660 Hz): quatro comandos × quatro cenários (`unlocked`, `locked_clip`, `locked_track`, `linked`) mais a junção de dois pares.

Resultado: **9 aprovados, 8 falhas, 0 erros**. [XML preservado](reports/LINKED-COMMANDS-BASELINE-2026-10-05.xml).

| Cenário | roll | slide | extend | rate_stretch |
|---|---|---|---|---|
| `unlocked` (controle) | aprovado | aprovado | aprovado | aprovado |
| `locked_clip` | **falha** | **falha** | **falha** | **falha** |
| `locked_track` | **falha** | **falha** | **falha** | **falha** |
| `linked` (par A/V) | `INVALID_AV_LINK` | `INVALID_AV_LINK` | `INVALID_AV_LINK` | `INVALID_AV_LINK` |

Duas conclusões objetivas:

1. **Defeito de integridade de dados (8/8).** `roll_clip`, `slide_clip`, `extend_clip` e `rate_stretch` **não consultavam trava nenhuma**: com clipe travado ou faixa concreta travada, os bytes mudaram, a revisão avançou e nenhum erro foi devolvido. `_recusa_travado` e `_editable` existiam e eram usados por `slip_clip` (reparado) e por `join_clips`, mas não por estes quatro.
2. **Recusa tardia e enganosa.** Em par A/V, os quatro comandos mutavam **um** membro; a gravação seguinte reprovava a relação pública e devolvia `INVALID_AV_LINK` — código que fala do vínculo, não da operação pedida. A recusa era segura (bytes e revisão preservados), mas o comando era inutilizável em par e a mensagem mandava o usuário desvincular o que estava correto.
3. **Junção de dois pares** também recusa com `INVALID_AV_LINK`, sem alterar bytes. É recurso não implementado — **não** é defeito de dados, e ficou registrado como pendência em vez de reescrito agora.

## Correção (um arquivo)

`backend/editor_core/trim_ops.py`:

- `_alvo_editavel(suite, project, clip_id)` — resolve a relação A/V (`relation`) e aplica `_editable`, que recusa clipe travado (`CLIP_LOCKED`) e faixa concreta travada (`TRACK_LOCKED`). Mesma política que `slip_clip` já usava.
- `roll_clip` — o alvo inteiro acompanha a janela; o vizinho **e o par do vizinho** andam juntos.
- `slide_clip` — os vizinhos passaram a ser resolvidos **por faixa concreta de cada membro**, e o par de cada vizinho acompanha. Antes, só a faixa do clipe escolhido era varrida, o que deixaria o áudio do par para trás.
- `extend_clip` — validação e mutação extraídas para `_estender_membro`, aplicadas a cada membro do alvo.
- `rate_stretch` — `speed` é campo **compartilhado** da relação; passou a ser aplicado a todos os membros, então a duração de saída dos dois muda junto.

## Gates executados

| Gate | Estado | Evidência |
|---|---|---|
| Compilação + Ruff | passed | `trim_ops.py`, exit 0 |
| Contrato (mesmos 17 casos) | passed | 17/17 em [LINKED-COMMANDS-REPAIR-V1-2026-10-05.xml](reports/LINKED-COMMANDS-REPAIR-V1-2026-10-05.xml) |
| Regressão focada | passed | 291 casos: `test_trim_ops`, `test_timeline_edicao`, `test_slip_contract`, `test_av_linked_core`, `test_sync_lock` |
| Afetados com lentos | passed | 9 módulos, 143,6 s, exit 0 |
| Integral | **bloqueada** | duas tentativas (95% e 97%) travadas por lacuna pré-existente de infraestrutura: 100 subprocessos de teste sem timeout |
| Build / bundle / CLI | **não executados** | dependem de uma integral que termine |
| Rota desktop / UI empacotada / física | **pendente** | nenhuma ação QML destes quatro comandos foi criada |

Comportamento depois da correção, na mesma matriz:

| Cenário | roll | slide | extend | rate_stretch |
|---|---|---|---|---|
| `unlocked` | aprovado | aprovado | aprovado | aprovado |
| `locked_clip` | `CLIP_LOCKED`, bytes e revisão intactos | idem | idem | idem |
| `locked_track` | `TRACK_LOCKED`, bytes e revisão intactos | idem | idem | idem |
| `linked` | aprovado, relação válida | aprovado | aprovado | aprovado |

## Integral: travamento medido e correção de infraestrutura

A primeira integral desta revisão **não terminou**: ela parou em 95% e ficou 25 minutos sem avançar. O diagnóstico foi objetivo, não suposto:

- o processo `ffmpeg` ativo estava com **0,23 s de CPU em 25 minutos** (parado, não calculando), executando um `xfade` de 32×32 com 1 s — trabalho de milissegundos;
- o worker do pytest que o aguardava consumiu **0,02 s de CPU em 10 s**: estava bloqueado à espera.

Causa: `tests/test_transitions_registry.py::test_squeezev_derruba_o_processo_e_squeezeh_nao` chama `subprocess.run(..., capture_output=True)` **sem timeout**, apostando que o FFmpeg *derruba* com o filtro `squeezev`. Neste build ele **trava** — e a suíte inteira fica presa atrás de um processo que nunca sai. Reproduzido em isolamento depois: o mesmo teste passa em ~9 s, ou seja, o travamento é **intermitente** (o filtro é sabidamente quebrado no build: ora derruba, ora pendura).

A execução travada foi encerrada (processo e filho), sem deixar trabalho pendurado. A correção é **de infraestrutura de teste**, não de produto: `TIMEOUT_FFMPEG = 30` naquele módulo e `subprocess.TimeoutExpired` tratado como "não terminou no prazo", que continua sendo motivo para manter o filtro fora do registro. O teste segue medindo o mesmo fato, agora com espera limitada em vez de infinita.

Isto **não** foi causado pela correção dos comandos temporais — o escopo alterado é `trim_ops.py`, sem relação com `xfade`. O defeito é anterior e valia para qualquer integral do projeto neste ambiente. Ele também vale para a automação diária.

A segunda tentativa (R2) usou exatamente os argumentos do `tools/testes_afetados.py --tudo` (`-q -n auto --dist loadscope`, `TESTES_COMPLETOS=1`) e **também não terminou**: chegou a 97% e bloqueou em outro ponto. Desta vez o diagnóstico exclui o `squeezev` (o prazo resolveu aquele ponto) e mostra bloqueio, não lentidão: **nenhum `ffmpeg` ativo e delta de CPU 0,00 s** nos processos do pytest em 15 s de observação. A árvore foi encerrada inteira. O JUnit só é escrito no fim, então nem os nomes das falhas nem o XML foram produzidos nas duas tentativas.

**Conclusão objetiva: a integral está bloqueada por uma lacuna pré-existente da infraestrutura de teste, não pelo código deste lote.** O inventário mediu **100 chamadas de subprocesso em 37 arquivos de teste sem `timeout=`** (`artifacts\composicao_herdada_20261001\inventariar_subprocessos_sem_timeout_20261005.py`). Enquanto qualquer uma delas encontrar um processo que trava, a suíte inteira pendura — sem XML, sem falha legível, e o mesmo vale para a automação diária. O plano já exige "todo processo com timeout e identificação para encerrar a própria árvore"; a suíte não cumpre essa parte.

Antes de travar, as duas execuções marcaram falhas (10 na R1, 16 na R2). Elas **não podem ser atribuídas a este lote sem uma execução que termine**: o único arquivo de produto alterado é `trim_ops.py` (roll, slide, extend, rate_stretch), sem relação com `xfade`/transições, e a distribuição das marcas difere entre as duas tentativas. Ficam registradas como pendência de classificação, não como aprovadas nem como regressão deste lote.

Opções para destravar (a decisão é do usuário): instalar `pytest-timeout` e passar `--timeout` por teste; usar o `faulthandler` embutido com `faulthandler_exit_on_timeout`; limitar a árvore no próprio `tools/testes_afetados.py`; ou corrigir as 100 chamadas uma a uma.

Detritos: as execuções interrompidas deixaram diretórios de teste (`pvs-router-*`, `pvs-mediabin-*`, `pvs-mestre-*`, `pvs-trilha-*`, `tmp*`) na raiz da revisão. Foram removidos com verificação de caminho e o manifest foi recongelado (428 fontes + 1 runtime, 0 divergências). O manifest agregado passou de `397ee041…` para `cc65455fec1668098a8ee1d9cec94da52123ed34dcc9305678971440fc496428`.

## Falta antes de considerar estes comandos completos

- **Junção de dois pares**: definir a união e as novas relações válidas, sem retirar áudio nem afrouxar a validação pública. Hoje recusa preservando bytes.
- **Ripple de `rate_stretch`**: encurtar/alongar a saída sem deslocar os clipes seguintes é o comportamento histórico; mudar isso é contrato novo, não reparo, e não foi feito.
- **Rota desktop** (comando nomeado, slot, diálogo/gesto e paleta) destes quatro comandos, com QML offscreen.
- **nest/flatten, ações por transcrição e semântica de agrupamento** do roteiro: não investigados nesta etapa.
- Integral própria, build/bundle/CLI e homologação física.

[Checkpoint](reports/CHECKPOINT-COMANDOS-TEMPORAIS-2026-10-05.json), [plano mestre](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md), [roteiro U01/U02](ROTEIRO-COMANDOS-VINCULADOS-U01-U02-2026-10-05.md), [lote do Slip](LOTE-SLIP-DESKTOP-2026-10-05.md).
