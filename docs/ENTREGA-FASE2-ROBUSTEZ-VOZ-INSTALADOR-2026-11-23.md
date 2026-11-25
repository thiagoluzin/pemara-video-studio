# Fase 2 — robustez de voz e instalador por falha induzida (23/11/2026)

Fecha as quatro lacunas que estavam como **entregue parcial** apenas por falta de prova de falha. Não houve reconstrução de EXE nem instalação: o executável da raiz continua `5423fcad0c1a97ddb4e964939eeb7b4e04f00138531a883b2ce2844f592ddd19`.

Recibo de máquina: `docs/reports/ENTREGA-FASE2-ROBUSTEZ-VOZ-INSTALADOR-2026-11-23.json`.

## O que foi provado

| Critério | Falha induzida | Recuperação observada | Teste |
|---|---|---|---|
| V02.04 | `wait(timeout=1)` num filho real que dorme 30 s; RAM livre forçada a 1 GiB no `CpuMemoryGuard`, que mata o filho real; exceção no meio do `_voice_conversion_worker` | `VOICE_CONVERSION_TIMEOUT` e `VOICE_CPU_MEMORY`, filho morto, processo desregistrado, mesmo job aceita novo processo; job `failed`, slot `_voice_gpu_job_id` limpo e `runtime_root/<job>` removido | `tests/test_fase2_worker_voz_falhas.py` (3) |
| V04.05 | `ENOSPC` no `copyfileobj` do WAV com arquivo parcial real (com e sem timeline); troca de sequência por `create_sequence`/`open_sequence` durante a síntese | Nenhum asset/clip publicado, projeto intacto na escrita, arquivo parcial removido; `VOICE_PUBLICATION_STALE` e a troca do usuário preservada | `tests/test_fase2_publicacao_voz_falhas.py` (3) |
| V04.06 | FFmpeg de normalização substituído por filho que encerra com código 9; motor ausente no meio da conversão offline | `VOICE_POSTPROCESS_FAILED` sem sujar o projeto, erro recebido pelo controlador, repetição tipada do job capturado conclui, asset sondado, WAV exportado; Falha na conversão não publica | `tests/test_fase2_jornada_voz_recuperacao.py` (2) |
| V07.01 | `disk_usage.free` abaixo do necessário; `ENOSPC` ao copiar para `.part` no staging e ao criar `.pvs-new` na ativação | Pré-check recusa sem tocar nos arquivos; `.part` de 64 bytes retomado; ativação interrompida sofre rollback automático; nova tentativa instala em todos os casos, projetos/vozes preservados | `tests/test_fase2_instalador_espaco.py` (3) |

## Validação

- 11 casos focados, **0 falhas, 0 erros, 0 skips** (JUnit individual em `artifacts/junit_fase2_*.xml`).
- `ruff check` nos quatro arquivos novos: `All checks passed!`.
- Suítes vizinhas rodadas em conjunto: 53 casos, 4 falhas **preexistentes** em `tests/test_voice_cpu.py` e `tests/test_conversion_cpu.py` (`runtime['cpuFallback'] is None` no config atual). Confirmadas isoladamente sem os testes novos; não foram alteradas nesta fase.
- `tests/test_voice_conversion_delivery.py` segue ignorado quando os artefatos históricos não estão presentes.

## Limites declarados

- OOM é induzido no guard de RAM do modo CPU e timeout num subprocesso real; isto **não** substitui OOM de VRAM em CUDA (V02.03 permanece com evidência histórica).
- Síntese usa PCM privado: nenhuma prova aqui aprova qualidade de voz, timbre ou audição humana.
- Falta de espaço é injetada por `disk_usage`/`copyfile` no instalador Python; a instalação física em outro computador permanece fora desta fase.
- Nenhuma alteração de produção: apenas testes, este recibo e a reconciliação em `tools/consolidar_conclusao.py`.
