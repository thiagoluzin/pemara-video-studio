# Resultado da janela de 05/10/2026

Atualizado em 04:32:36 America/Sao_Paulo. Janela autorizada: 01:00–05:00. Raiz e EXE principal preservados; nenhuma candidata promovida. O editor completo continua pendente dos critérios do plano mestre.

- Reparo do histórico A/V: 3.057 aprovados, um ignorado; build, bundle e CLI próprios aprovados.
- Exclusão/divisão de vários alvos: 3.081 aprovados, um ignorado; build, bundle, CLI e mídia preservada próprios aprovados.
- Clipboard V1: correção de produto com foco/direcionados aprovados, **gate amplo reprovado**, sem pacote. Log Qt sem XML final preservado.
- Clipboard V2: **private_clipboard_gates_passed**; produto byte a byte igual a V1, quatro arquivos de teste corrigidos, 424 fontes congelados. O primeiro foco V2 falhou; R2 passou nos 93 casos em paralelo. Afetados lentos e integral são uma só execução completa, porque conftest afeta toda a suíte.

| Gate próprio V2 | Estado | Casos | Falhas | Erros | Ignorados |
|---|---|---:|---:|---:|---:|
| compile | passed | — | — | — | — |
| focused | passed | 93 | 0 | 0 | 0 |
| affected | passed | 3104 | 0 | 0 | 1 |
| integral | passed | 3104 | 0 | 0 | 1 |
| build | built | — | — | — | — |
| bundle | passed | — | — | — | — |
| cli | passed | — | — | — | — |

Candidata privada: `D:\Pemara_editor\dist_release_candidate_20261005_clipboard_atomic_v2\PemaraVideoStudio.exe`. SHA-256: `6262d93f59fb840ff697e244ed0e3ede0f0ab2251ca00dc49ff81b84910ea14b`.

O checkpoint do EXE valida importação, divisão, volume, reabertura e exportação 480p com FFprobe/decode em perfil privado. Os novos gestos de clipboard são exercitados em QML offscreen; isso não aprova a UI empacotada nem a homologação física. O corpus sintético curto não substitui o corpus longo/4K/HDR. A medição de memória do TV Box continua aceita pelo usuário como OK.

Próximo passo: Comandos vinculados avançados e política audível de tempo (U01/U02), mantendo UI empacotada/física pendente.

[Plano mestre](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md), [lote clipboard V2](LOTE-CLIPBOARD-ATOMICO-V2-2026-10-05.md), [checkpoint](reports/CHECKPOINT-EDITOR-NOITE-2026-10-05.json), [matriz de aceite](MATRIZ-ACEITE-PVS-VOICE-2026-10-05.md), [auditoria de processos próprios](reports/ENCERRAMENTO-EDITOR-NOITE-2026-10-05.json).

Não somar os números de suites sobrepostas para estimar avanço ou percentual restante. A retomada deve conferir o resultado e os hashes da revisão ativa, conservar falhas anteriores e seguir a janela diária.

## Continuação após o clipboard: Slip parcial

425 fontes congelados; 52 focados + 158 afetados lentos aprovados e quatro saídas sintéticas conferidas. Integral, ação desktop, cache/player e pacote próprios pendentes. A revisão ativa agora é a de Slip parcial; o último pacote com gates privados completos continua sendo o clipboard V2. Conferir o [lote parcial](LOTE-SLIP-NUCLEO-PARCIAL-2026-10-05.md) e o checkpoint atual antes de retomar.
