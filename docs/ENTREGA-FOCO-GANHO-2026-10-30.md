# Foco dos controles e ganho do master — 30/10/2026

EXE instalado SHA-256 `be739d9ad76d972c211dbe26bf924514bf2e6ffe2fd83414124e89c475d20726`, 205785140 bytes.
[Recibo](reports/ENTREGA-FOCO-GANHO-2026-10-30.json).
Base completa: `entrega/PemaraVideoStudio-2026-10-30-foco-ganho`.
Backup: `artifacts/release_control-focus-20261030-r1/root_before`.

## Defeitos e correções

Com foco no volume, setas/Home/End acionavam comandos da timeline; Espaço no botão Menu começava playback. Os quatro negativos foram reproduzidos. PvsSlider concentra a precedência de navegação: setas/Shift+setas vão ao parâmetro; Home/End não escapam ao playhead nem mudam o valor (comportamento do Slider Qt). Combinações Ctrl/Alt/Meta não são capturadas. Dezessete sliders em sete componentes usam esse controle, inclusive EditGestureSlider, preservando seu ciclo de gesto. PvsButton reserva ativação por Espaço e usa click nativo para Return/Enter; os demais atalhos continuam disponíveis.

A prova end-to-end encontrou também ganho 1,10448 com fader 1,05. Os três limitadores finais usavam o auto-level padrão do FFmpeg: ele multiplicava sinais baixos por 1/0,95 e elevava o teto de saída. Agora level=0 mantém a proteção 0,95 sem makeup gain, conservando latency=1. Não foi removido o limitador nem alterada a implementação de efeitos de limiter escolhidos pelo usuário. Seis negativos de ganho/pico reproduzidos; seis positivos de unidade/teto e cinco de posição de impulsos passaram.

## Evidência

32 casos únicos focados aprovados, sem skips/falhas/erros: parâmetros, botões, janela destacada, undo/redo, volta dos atalhos ao sair do controle, arrasto sem recriação, compilação QML, roll/slide/extend/rate stretch/slip reais com par A/V e histórico, JKL trim e saída do modo, J/K/L/shuttle, proteção de texto/modal e texto em painel destacado. Sem suíte ampla, afetados amplos, stress ou corpus.

Na jornada do EXE: seta ajusta o fader a 1,05 sem mover timeline/player; Home/End conservam cursor; undo/redo reflete no controle; Espaço/Return/Enter abrem Menu sem playback; slider destacado mantém prioridade; após voltar ao documento, o atalho apresenta PTS do quadro 16. Prévia/export retidas: 60 quadros/2 s/H.264/AAC, export 854×480, FFprobe e decode. Ganhos medidos: {'preview': 1.0498734499608664, 'export': 1.0498734499608664}, relativos à fonte AAC, sem escuta. O aplicativo de QA fica offscreen e força somente suas saídas QAudioOutput a zero.

Compilação/Ruff, 488 fontes congeladas, bundle CodeType/QML e mesmo EXE ensaiado/instalado/distribuído. Backup verificado; quatro configurações e perfis preservados. Negativos de observador também conservados: expectativa de endpoint no Qt Slider, alinhamento de relógios de teste e ativação de janela sintética. A ativação espera focusWindow exato dentro do processo offscreen; não muda foco nativo/global do computador.

## Limites restantes

F04.05 avança no Programa/timeline e nos controles; permanece parcial: o Fonte ainda recusa J/L, shuttle e passos por quadro pelo catálogo (aceita Space/K/Home/End). Essa limitação antiga não constitui aceite final do transporte avançado. Não aprova qualidade auditiva, corpus de efeitos, hardware/DPI ou editor completo. Continuação do objetivo permanece ativa.
