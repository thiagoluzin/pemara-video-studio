# Achatar — preservacao temporal em implementacao

**Lote posterior:** fontes/cache v12 conservam uma composicao herdada explicita nos grupos inteiros, alimentada pelos membros atuais. [Estado atual, provas e pendencias](LOTE-COMPOSICAO-HERDADA-2026-10-01.md). O texto abaixo registra o estagio v10; seus gates nao validam automaticamente os fontes posteriores.

Estado: avancos instalados nos fontes, recurso completo aberto. Nenhuma promocao de EXE. O objetivo continua sendo entregar o editor completo conforme o plano, com clipes originais editaveis.

## Comportamento instalado

Achatar uma filha inteira com transicao agora conserva as fontes originais e representa as posicoes no relogio composto. A transicao nao comprime novamente os eventos seguintes. Alinhamentos fim/centro/inicio descontam respectivamente a duracao inteira/metade/zero; a cadeia de audio acompanha esse alinhamento.

Dividir um clipe devolvido por Achatar conserva a identidade da fonte logica da transicao. Fragmentos contiguos sao compostos em um grafo temporario antes do xfade externo, mesmo quando o outro lado da transicao intercala suas posicoes na timeline. Nao ha video intermediario codificado nem substituicao por asset gerado. Mover um fragmento, criar vazio, trocar de faixa ou adicionar nova transicao interrompe a continuidade. Efeitos/ganhos dos fragmentos ficam dentro; faixa e master continuam fora, uma vez. A identidade privada `renderSpanId` persiste nos clipes; cache passou para versao 10 e evita busca de entrada de arquivo sobre essa fonte virtual.

## Evidencias e limites

- Fixture original: grupo e Achatar atuais com 3,5 s/70 quadros. Replay da projecao bruta anterior reproduz 3 s/60 quadros. JSON original preservado, FFprobe/decode integrais. [Relatorio proprio do reparo](reports/FLATTEN-TEMPO-ORIGINAL-REPARADO-2026-10-01.json).
- Tres alinhamentos: grupos inteiros, Achatar, undo e redo comparados com a timeline direta; export/preview, todos os quadros e PCM. Tres casos passaram em 147,759 s. [XML](reports/FLATTEN-TEMPO-MIDIA-2026-10-01.xml).
- Cortes dos dois lados antes/dentro/depois da transicao: antes do reparo, tres de quatro casos falharam; depois, quatro passaram. Ampliacao com split/undo/redo, reabertura dos dados e mesmas fontes passou nos quatro casos, 122,971 s. [Antes](reports/FLATTEN-SPLIT-ANTES-2026-10-01.xml), [historico](reports/FLATTEN-SPLIT-HISTORICO-2026-10-01.xml).
- Efeitos, ganhos de clipe/faixa/master e cache real: 8,5 s/24 FPS/204 quadros, export/preview e PCM preservados; nova previa reaproveita bytes identicos. Um caso, 40,046 s. Os efeitos foram aplicados aos clipes/faixa depois de Achatar; **nao comprova preservar o efeito do antigo pai**. [XML](reports/FLATTEN-SPAN-CACHE-FINAL-2026-10-01.xml), arquivos/medidas em `artifacts/flatten_20261001/span_cache`.
- Modelo/grafo: 24 casos passaram; continuidade por faixa, vazio, nova transicao, fonte editavel e ausencia de mutacao da entrada. [XML](reports/FLATTEN-SPAN-MODELO-2026-10-01.xml).
- Gate rapido: 966 testes aprovados, zero falhas/erros/ignorados, XML 118,741 s, runner 123,3 s. A fumaca QML/slots tambem passou no runner; o XML compartilhado conserva o ultimo subprocesso. [Log](reports/FLATTEN-SPAN-AFETADOS-2026-10-01.log).
- Slots publicos do controller: Achatar, tesoura no playhead, selecao e undo/redo passaram offscreen, sem sinal de erro. **Nao prova gesto QML ou janela fisica.** [Relatorio](reports/FLATTEN-CONTROLLER-2026-10-01.json).
- Ruff e compilacao Python passaram. Gate afetado lento **42346 terminou com codigo 0**: 1143 testes aprovados, zero falhas/erros/ignorados, XML 719,587 s, runner 720,2 s. [Log](reports/FLATTEN-SPAN-AFETADOS-LENTOS-2026-10-01.log). Fontes de producao permaneceram identicos durante o gate, conferidos contra o [manifesto](reports/FLATTEN-EM-IMPLEMENTACAO-2026-10-01.json).
- O gate lento registrou uma excecao de thread em `test_offline_cpu_captions_add_timed_text_clips_atomically`: o teste apagou sua pasta temporaria antes do finally do worker ler/finalizar o job, causando PermissionError/CORRUPT_STATE. A espera do teste agora aguarda tambem o worker daquele job. Replay **70605 terminou com codigo 0**, modulo inteiro de 26 testes, com `PytestUnhandledThreadExceptionWarning` tratado como erro. [Replay](reports/FLATTEN-TEARDOWN-REPLAY-2026-10-01.xml). O log anterior conserva a excecao como evidencia; nao houve alteracao de producao para esconder falhas de leitura.

Os logs da suite contêm avisos QML de teardown com controller nulo e avisos de dependencias ja observados em harnesses anteriores. Nao declarar todos os logs limpos ou homologacao fisica por este gate.

O primeiro replay do reparo sobrescreveu os videos e o relatorio nos caminhos do diagnostico antigo. Os metadados da falha foram recuperados do estado congelado clock, com nota explicita de proveniencia; os antigos caminhos de video nao devem ser usados como prova dos 60 quadros. O replay atual da projecao antiga possui caminhos/hashes proprios no relatorio novo, sem alterar os fontes de producao para simular uma versao antiga.

Jev foi consultado apenas pelo agente, conforme a skill TypeSafe e documentacao atual. Revisou alegacoes e pendencias, sem chave no aplicativo ou ambiente global. [Resposta e estado exatos](reports/JEV-FLATTEN-2026-10-01.json). As probabilidades nao sao percentual de conclusao nem gate de release.

## Contratos ainda quebrados, reproduzidos com midia

[Diagnostico completo](reports/FLATTEN-CONTRATOS-PENDENTES-2026-10-01.json), arquivos em `artifacts/flatten_20261001/contracts`:

| Operacao | Antes | Depois de Achatar | Consequencia |
|---|---|---|---|
| Crop 1,7..3,0 dentro de fade | 1,3 s/26 quadros | 1,6 s/32 | Fase da transicao e janela nao preservadas |
| Reverso do grupo | 3,5 s/70 | 4 s/80 | Composicao precisa ser invertida como resultado |
| Brightness no pai | 3,5 s/70 | 3,5 s/70, erro medio 46,704 | Efeito do grupo desaparece |
| Remover transicao apos Achatar | Modelo termina em 3,5 s | Export 4 s/80 | Corte nao respeita posicao visivel |

Tambem seguem abertos settings/tracks/mix/automacao do grupo, rampas/freeze de Achatar, multiplas faixas, alpha/HDR, cancelamento, fontes longas, profundidade de grupos com fragmentos e edicoes posteriores mais amplas. Os grafos temporarios nao devem consumir o limite de aninhamento visivel do usuario: verificar essa interacao antes de fechar a representacao.

## Proxima implementacao

1. Gates deste estagio encerrados e hashes conferidos. Os handles 42346/70605 sao terminais; nao aguardar nem reiniciar. As fontes estao liberadas para o proximo reparo; novas alteracoes exigem suas proprias provas, sem transferir automaticamente estes gates.
2. Reconciliar remover/alterar transicao com o corte visivel, fontes, followers, travas e historico; testar os dois lados ja fragmentados.
3. Preservar explicitamente a fronteira de composicao ao devolver clipes editaveis: janela e fase de fade, retiming/reverso/freeze, efeitos do pai depois das camadas e mix/settings. Nao distribuir efeitos nao comutativos pelos filhos nem substituir toda a operacao por um arquivo baked.
4. Demonstrar alteracao de um clipe devolvido, corte/trim/mover/remover, persistencia e undo/redo contra referencias independentes, incluindo grupo com varias faixas/settings distintos. Se houver estado residual compartilhado, ele precisa ser visivel/editavel na UI e ter dependencias completas no cache.
5. Depois de completar o contrato, gate integral do lote, candidata nova/bundle/checkpoint/FFprobe e janela fisica. A candidata clock anterior nao contem estes fontes.

F04/F05/F06/F10 e o editor completo continuam abertos; nenhuma contagem de itens antigos foi convertida em percentual de acabamento.
