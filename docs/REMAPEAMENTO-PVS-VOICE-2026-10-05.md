# Remapeamento PVS + PEMARA Voice — 05/10/2026

Diagnóstico após as mudanças do usuário, por leitura de código, comparação SHA-256 e resultados já existentes. **Não foram iniciados testes, builds, instalações ou geração.** O [JSON de evidências](reports/REMAPEAMENTO-PVS-VOICE-2026-10-05.json) guarda hashes, diferenças e casos reprovados. Este documento atualiza o ponto de retomada do [plano mestre](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md), preservando seus critérios e a ordem de integração da voz.

## 1. Bases que precisam ser distinguidas

- **Raiz:** HEAD `b1ce6f2`, muitas alterações locais; não contém automaticamente os reparos privados recentes.
- **Cópias privadas:** histórico A/V → seleção múltipla → clipboard → Slip → comandos temporais. Cada revisão tem alcance/manifest próprios.
- **EXE principal:** arquivo da raiz consultado com 205.390.400 bytes, última gravação registrada em 03/10. Continua separado das candidatas; não foi alterado neste mapeamento.

Correção em cópia privada não equivale a recurso integrado ou disponível no EXE principal. Reusar a implementação existente, sem refazê-la por falta de integração.

## 2. Avanços e limites atuais

| Revisão | Evidência registrada | Pendência |
| --- | --- | --- |
| Histórico A/V V2 | 3.057 aprovados + 1 ignorado; pacote/bundle/CLI próprios | Integração e UI empacotada/física |
| Seleção múltipla V1 | Exclusão/divisão atômicas; 3.081 aprovados + 1 ignorado; pacote e mídia | Outros comandos, agrupamentos, composição e UI |
| Clipboard V2 | Propriedades/faixas e uma entrada de histórico; integral/pacote/CLI próprios | Semântica de grupos/composição e UI empacotada/física |
| Slip desktop | Comando/controller/diálogo; 17 focados, 52 módulos afetados, prova cache/player/mídia | Integral/pacote próprios; vários alvos lógicos e gesto por quadro |
| Roll/slide/extend/rate stretch V1 | Núcleo com bloqueios e atualização de parceiros; 17 contratos, 291 regressões, 9 módulos afetados | Integral R3 reprovada; rotas desktop, join, ripple, nest/flatten e áudio de tempo |

Clipboard V2: o estado da integral informa **3.104 casos totais, um ignorado**, portanto 3.103 aprovados. O resultado noturno anterior registra essa contagem de forma diferente; não somar suítes sobrepostas nem usar isso como percentual de conclusão.

`slipSelected` e `SlipClipCommand` foram encontrados na revisão privada do Slip, não na raiz consultada. A rota já existe nessa cópia: precisa de integração, não de implementação repetida.

### Comparação objetiva de manifests

| Cópia | Fontes declaradas | Divergências privadas | Caminhos diferentes/ausentes na raiz |
| --- | ---: | ---: | ---: |
| Histórico A/V V2 | 419 | 0 | 58 |
| Seleção múltipla V1 | 421 | 0 | 60 |
| Clipboard V2 | 424 | 0 | 65 |
| Slip desktop | 427 | 0 | 69 |
| Comandos temporais V1 | 428 | 0 | 71 |

Os cinco manifests conferem com os arquivos declarados em suas cópias privadas no instante da leitura. Isso não certifica arquivos adicionais, ambiente de execução ou raiz. As diferenças incluem arquivos ausentes, não apenas linhas modificadas. O último reparo exige reconciliar 71 caminhos com a raiz, preservando também trabalho fora do manifest; não copiar cegamente a pasta inteira.

## 3. Mudança de prioridade: existe integral R3 concluída e reprovada

O checkpoint e a matriz ainda descreviam bloqueio sem XML, mas já existem [XML R3](reports/LINKED-COMMANDS-REPAIR-V1-INTEGRAL-R3-2026-10-05.xml) e [log final](reports/LINKED-COMMANDS-REPAIR-V1-INTEGRAL-R3-2026-10-05.log). O log registra conclusão por volta de 19:29 de 05/10 e **29 failed, 3.136 passed, 6 skipped**.

A contagem deve separar níveis: há 3.158 nós `testcase`, 17 nós com falha e seis ignorados; um nó de blend contém 13 falhas de subtestes. Portanto, 29 falhas não significam 29 funções diferentes. O contador agregado JUnit também difere; não derivar avanço dessas somas.

| Grupo | Casos-pai reprovados | Evidência | Trabalho necessário |
| --- | ---: | --- | --- |
| HyperFrames/sandbox | 8 | Chrome sem quadros, acesso negado em Crashpad e `Missing headless user data directory` | Perfil headless exclusivo/gravável, paths/permissões e contexto da execução; preservar perfil pessoal |
| SAPI/backend | 2 | Job `failed`, `VOICE_GENERATION_FAILED`, erro da voz Windows | Ler CLIXML, conferir PowerShell/SAPI e escrita de WAV no mesmo contexto |
| Jornada QML de voz | 1 | Operação não concluiu dentro da espera | Correlacionar job/processo/etapa com falhas SAPI; não aumentar timeout sem diagnóstico |
| Histórico de arrastos | 2 | Entrada extra de histórico; gesto de efeito fragmenta em 9 grupos | Conferir coalescência/timer/persistência, comparar baseline e revisão |
| Blend/render | 4 | `Permission denied` nas saídas fixas de `D:\Perfil_PEMARA\Temp`; um caso contém 13 modos | Saídas privadas por execução, permissões/locks/runtime; não excluir efeitos para passar |

Isso permite triagem; **não comprova causa raiz de todos os grupos nem que sejam anteriores ao reparo**. O escopo de `trim_ops.py` não exclui efeitos transitivos. Reproduzir casos no baseline exato e na candidata para classificar origem.

R1/R2 interrompidas continuam evidência histórica. A lacuna de timeout também permanece: `_rodar` nos runners raiz/privado consultados chama pytest por subprocesso sem timeout. R3 ter terminado não resolve essa vulnerabilidade. A contagem anterior de 100 chamadas em 37 arquivos não foi refeita neste diagnóstico.

Não foi encontrado relatório de estado próprio R3 junto ao XML/log. Antes de reaproveitar evidências, associar comando, ambiente, exit code e hashes à execução. Manifest atual íntegro não substitui essa associação. Não empacotar o reparo temporal como aprovado diante da integral reprovada.

## 4. Fronteiras de integração atualizadas

| Área | Arquivos/contratos a reconciliar |
| --- | --- |
| A/V e histórico | `av_links.py`, `source_av.py`, timeline/tracks, `edit_commands.py`, `trim_ops.py`, `common.py` |
| Desktop | `timeline_controller.py`, Main/Timeline/TimelineClip/SourceMonitor, shortcuts/slots |
| Assets/projeto | asset_usage/assets, organização/relink, storage/recovery e controllers de biblioteca/projeto |
| Preview/áudio | audio_streams/cache_policy/player e composição/cache/export usados pelas provas |
| Infraestrutura | bootstrap, runner, fixtures Qt, paths/temporários e subprocessos |
| Voz | VoiceCreate/voice.py, VoiceController/VoicePanel, SAPI/FFmpeg/ASR e publicação de assets |

Criar snapshot da raiz com o trabalho do usuário e cópia de integração. Comparar deltas privados e alterações da raiz; resolver conflitos por contrato, não pela data do arquivo. Conferir arquivos adicionais fora dos 428 declarados. O último pacote aprovado do clipboard não inclui automaticamente Slip/comandos temporais.

## 5. PEMARA Voice rechecado

`cloneReady=False` permanece fixo; o backend ainda exige Chatterbox para perfil. Aba/cadastro/SAPI existem, mas não foram encontrados `generateClone` nem adaptador OmniVoice na raiz. Na `.venv`, torch/torchaudio/transformers/OmniVoice/Chatterbox continuam ausentes; Faster Whisper presente. GPU novamente identificada: RTX 5060 Ti, 16.311 MiB. Mantidos alvo de **16 GB** e **somente PT-BR**.

A jornada SAPI falhou em R3. A aprovação antiga em outra execução não elimina a falha atual, que precisa de diagnóstico. SAPI continua sem reproduzir a voz do usuário e não substitui clonagem neural.

O [mapa técnico da voz](MAPA-IMPLANTACAO-CLONAGEM-VOZ-PTBR-2026-10-04.md) continua válido: runtime isolado, referência/transcrição, QA, GPU, jobs e empacotamento. Antes de L05-VT, estabilizar assets, escuta, cancelamento e histórico e tratar a jornada SAPI. Para conversão em L08, homologar vínculos/seqüências/tempo e política audível; os novos testes parciais de retime não encerram esse aceite.

## 6. Retomada conjunta

**Continuação R00:** [triagem detalhada do R3](DIAGNOSTICO-R00-R3-PVS.md) associa o rootdir e as versões/16 workers pelo cabeçalho do log, localiza a falha SAPI em `SelectVoice` e delimita perfil headless/destinos temporários/histórico. Somente leitura e documentação; nenhum gate adicional aprovado. Exit code capturado e associação temporal de hashes continuam pendentes.

1. **R00 — Evidência/ambiente:** reconciliar R3 nos checkpoints/matriz, associar execução aos hashes e preservar os grupos de falha. Cópia privada de diagnóstico, sem tocar a raiz/candidatas congeladas.
2. **R01 — Bloqueadores atuais:** timeout/diagnóstico de processos, perfil headless, temporários/permissões, SAPI/jornada e histórico de gestos. Testes focados e comparação com baseline. Não mudar permissões globais nem afrouxar asserções para obter verde.
3. **R02 — Fechar revisão U01/U02:** afetados lentos depois dos reparos, integral própria congelada e pacote/bundle/CLI compatíveis. Reusar provas válidas sem repetir baselines negativos conhecidos.
4. **R03 — Contratos restantes:** rotas roll/slide/extend/rate stretch, join de pares, política de ripple, nest/flatten/agrupamento e som de retime; bloqueios e undo/redo atômicos.
5. **R04 — Integração controlada e demais lotes:** preservar deltas da raiz, validar composição integrada e seguir UI/biblioteca/preview/áudio. Não presumir F04 completo.
6. **R05 — Voz na posição prevista:** V02–V06 em L05 após áudio base; V08 após sequências/jobs/A/V; distribuição V07 em L09.

L00 já tem gates privados do reparo e matriz-base; integração/UI permanecem abertas. **Não reiniciar a execução pela integral antiga do mesmo reparo aprovado.** Prioridade agora R00/R01 em U01/U02.

## 7. Critérios preservados

Continuam F01–F15 e os 52 IDs originais. A matriz contém 166 linhas: 72 critérios F, 52 IDs e 42 subcritérios V, com sobreposição; não representa percentual. V09 é ampliação posterior. Nenhum aceite foi promovido por este remapeamento.

Agenda e controle nativo seguem o plano mestre e suas autorizações vigentes; este pedido não presume novas exceções de horário. Sem testes/builds adicionais, sem promoção de EXE, sem alterações de produto e sem apagar trabalho do usuário.
