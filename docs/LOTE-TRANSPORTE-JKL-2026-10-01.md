# Lote de transporte J/K/L e shuttle — 01/10/2026

O item 292 agora encaminha J, K e L do mapa de atalhos configurável ao transporte da timeline. J percorre em reverso com o áudio silenciado, atravessa clipes e vazios e para no início; K pausa e restaura a taxa normal; L avança. Repetir J/L progride por 1×, 2× e 4×. Shift+J/Shift+L iniciam o shuttle em 2× e podem avançar a 4×. O monitor indica a direção, taxa e silêncio durante o reverso.

O avanço usa o relógio do player para preservar a sincronização audiovisual. Nos vazios, usa o relógio monotônico com a taxa escolhida. O reverso percorre frames quantizados pelo FPS da sequência; não há reprodução reversa de áudio. A taxa combinada com velocidade de clipe é limitada ao máximo suportado de 4×.

## Evidências

- `python tools/testes_afetados.py desktop/controllers/player_controller.py desktop/controllers/command_controller.py desktop/qml/Main.qml desktop/qml/Player.qml tests/test_player.py tests/test_commands_desktop.py` — passou; 8 módulos afetados.
- `python tools/testes_afetados.py --lentos desktop/controllers/player_controller.py desktop/controllers/command_controller.py desktop/qml/Main.qml desktop/qml/Player.qml tests/test_player.py tests/test_commands_desktop.py` — passou; 9 módulos, incluindo `test_preview_desktop`.
- `.venv\Scripts\ruff.exe check desktop/controllers/player_controller.py desktop/controllers/command_controller.py tests/test_player.py tests/test_commands_desktop.py` — passou.
- `tests/test_player.py` cobre progressão/limite de taxa, pausa, reverso cruzando clipe e vazio até zero, silêncio reverso e avanço acelerado no vazio. `tests/test_commands_desktop.py::test_jkl_e_shuttle_controlam_o_player_pela_janela` envia as teclas à janela QML e confere direção, pausa e indicador.

## Limites

Os testes automatizam o relógio e a janela QML; ainda não comprovam a resposta do teclado em uma sessão empacotada, nem o comportamento perceptivo com mídias longas e diferentes decodificadores. A matriz completa de F04/F05, incluindo split, trim, ripple, undo/redo, áudio e sincronização em projetos reais, continua pendente. O lote fornece evidência de implementação e integração, sem homologar sozinho os itens 292/293 ou o produto completo.
