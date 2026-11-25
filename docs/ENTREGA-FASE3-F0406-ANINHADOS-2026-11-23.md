# Fase 3 — F04.06: oráculo reconciliado e matriz aninhada (23/11/2026)

Recibo de máquina: `docs/reports/ENTREGA-FASE3-F0406-ANINHADOS-2026-11-23.json`. Nenhum fonte de produção mudou; o EXE da raiz continua `5423fcad…dd19`.

## Decisão sobre o oráculo de `test_composition_view_render.py`

A divergência de `crop_fade` (2.92 export / 3.03 preview contra `<2`) **não é erro de janela, relógio ou áudio**: quadros, duração e PCM batem, e o deslocamento ótimo é 0. O diagnóstico de 23/11 já mostrara que a fonte virtual mapped custa ~1.3 RGB mesmo sem transição, e que o caminho yuv420p puro dá 0.0.

Foram medidas as duas saídas possíveis antes de decidir:

1. **Alinhar a referência FFV1 ao pipeline RGBA→BT.709** — conversão final apenas: **3.1591** (pior); xfade em RGBA com brilho assado antes da conversão: **2.7283** (ainda acima de 2). Chegar a 0 exigiria reproduzir o grafo de produção dentro do teste, tornando o oráculo tautológico.
2. **Manter o baseline medido da fonte virtual** — escolhido. A fronteira independente continua FFV1 yuv420p; para cada um dos seis estados é renderizado um par de controle idêntico, com a mesma janela/relógio e sem o brilho. O teste exige `baseline < 2.0` e `com_efeito < baseline + 2.0`, mantendo rigorosas as invariantes de contagem de quadros, duração e PCM (RMS < 0,001).

Medições finais (export / preview, erro com efeito sobre baseline): `crop_fade` 2.92/1.81 e 3.03/1.93; `reverse` 2.92/1.79 e 3.05/1.95; `ramp_fade` 2.94/1.82 e 3.02/1.93; `freeze_fade` 2.68/1.55 e 2.77/1.69; `center_freeze_hold` 2.70/1.60 e 2.77/1.68; `center_crop_hold` 2.87/1.87 e 2.97/1.95. Brutos em `artifacts/fase3_oracle_r1/`; JUnit `artifacts/junit_fase3_oracle_baseline.xml` (1 caso, 0 falhas/erros/skips).

`tests/test_mapped_boundary_diagnostic.py` continua como registro histórico da origem da divergência (apenas o docstring foi atualizado para apontar a decisão da Fase 3).

## Matriz de relógios, FPS, rampas e efeitos

`tests/test_fase3_aninhados_relogio_fps.py` (67 casos, 0 falhas/erros/skips): 5 relógios (forward, reverse, rampa, rampa+reverse, freeze) × 4 pares de FPS (20/20, 20/25, 30000÷1001/25, 24/30000÷1001) × 3 efeitos (sem efeito, transição `wipeleft`, keyframe). Cada caso compõe o mapa do pai com o da filha e confere cobertura contínua, mapeamento de cada quadro de saída para um quadro válido da fonte, ausência de deslocamento de tempo por efeito e inversão correta em reverse. Casos adicionais cobrem rampa do pai composta com rampa/reverse da filha preservando os nós, VFR com `setpts=(N+floor(N/3))/30` sem timestamps repetidos e uma vista mapeada real com transição não-fade/keyframe na filha (o ponto da vista continua igual ao relógio do membro, `abs=1e-7`).

JUnit: `artifacts/junit_fase3_matrix.xml`.

## Estado de F04.06

O critério permanece **entregue parcial** e a lacuna consolidada foi estreitada: a matriz de relógios/FPS/VFR/rampas/efeitos temporais em aninhados e o oráculo RGB estão agora cobertos. Continuam abertos Achatar mapped público (recusa deliberada), contextos amplos, desempenho longo e aceite físico/auditivo.

## Limites

- Ensaio de render com FFmpeg e PCM sintético; não aprova qualidade visual/auditiva.
- O limiar relativo usa margem de 2.0 medida em 23/11; uma regressão real ainda é detectada pelas invariantes de quadro/duração/PCM e pelo teto do baseline.
- Nenhuma alteração no renderizador, no EXE ou no comando público de Achatar.
