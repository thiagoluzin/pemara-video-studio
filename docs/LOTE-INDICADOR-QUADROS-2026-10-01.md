# Indicador de quadros omitidos — 01/10/2026

## Estado

Implementação e regressão automatizada concluídas para o item 367 do marco M2. O plano de conclusão permanece aberto: ainda falta medir a reprodução na máquina e no monitor de homologação e comprovar o comportamento sob carga real.

## Comportamento

Durante a reprodução da prévia composta CFR, o `PlayerController` compara os timestamps dos quadros entregues ao `QVideoSink` com o FPS da composição. Lacunas entre timestamps aumentam os contadores de quadros recebidos, esperados e omitidos. A indicação “Omitidos” aparece no monitor Programa e o botão “Zerar” reinicia a contagem.

Pausar ou buscar reposiciona a linha de base, sem apagar o total. Atualizar ou invalidar a composição limpa a medição, para não misturar versões da timeline. Fontes de taxa variável e prévia de arquivo não exibem essa métrica.

## Validação

- `python tools/testes_afetados.py desktop/controllers/player_controller.py desktop/qml/Player.qml tests/test_player.py tests/test_commands_desktop.py` — passou; seis módulos afetados, incluindo compilação QML e verificação de slots.
- `python tools/testes_afetados.py --lentos desktop/controllers/player_controller.py desktop/qml/Player.qml tests/test_player.py tests/test_commands_desktop.py` — passou; sete módulos, incluindo a regressão de preview com FFmpeg.
- `ruff check desktop/controllers/player_controller.py tests/test_player.py tests/test_commands_desktop.py` — passou.
- O teste da janela QML entregou timestamps 0, 40 e 120 ms a 25 fps, mostrou “Omitidos: 1” e conferiu que o botão zera o valor sem gerar avisos QML.

As execuções reportaram apenas avisos de depreciação preexistentes de `starlette`/`httpx`.

## Limite

A contagem detecta intervalos ausentes entre timestamps recebidos pelo sink do Qt. Ela não lê contadores de apresentação da GPU ou do monitor. O teste funcional automatizado usa quadros com timestamps controlados; uma captura de reprodução sustentada em Windows continua necessária para fechar a homologação de desempenho.
