# Saídas do Programa — 01/10/2026

## Comportamento entregue

A prévia composta da timeline pode abrir em tela cheia com F11 ou em saída limpa com Shift+F11. O seletor de telas no monitor Programa escolhe o destino da saída limpa; tela cheia usa a tela da janela principal. A saída mostra apenas a imagem composta, preservando proporção sobre fundo preto. O áudio continua na saída principal existente.

Os dois monitores recebem os mesmos `QVideoFrame` decodificados. Não há um segundo `QMediaPlayer` nem `QAudioOutput`, reinício da mídia ou relógio independente. A abertura pausada recebe o último quadro válido; invalidar a composição limpa o quadro antigo. Trocar projeto ou modo de mídia fecha a saída.

Escape, F11/Shift+F11 configurados e duplo clique fecham a saída; fechar a janela retorna ao editor. O foco anterior é restaurado. Atalhos de transporte usam o mesmo mapa configurável e dispatcher do editor. A janela limpa consome teclas de edição sem alterar seleção ou histórico. O sinal de tela removida fecha a saída e informa como continuar no monitor interno. A referência ao sink é liberada também se a janela QML o destruir antes do controller.

## Escopo e dependências

`desktop/controllers/program_output_controller.py` administra telas, sink e quadro retido; `player_controller.py` distribui quadros aceitos após preroll, invalida e fecha a saída nas trocas. `ProgramOutput.qml` administra janela, geometria lógica, foco e atalhos; `Player.qml` oferece os controles. `Main.qml` liga os comandos ao dispatcher e desabilita atalhos do editor quando a saída tem foco. `shortcuts_store.py` registra as novas ações.

A escolha de tela usa as telas fornecidas pelo Qt e geometria explícita. [Window.screen](https://doc.qt.io/qt-6/qml-qtquick-window.html) não move sozinho a janela entre telas do mesmo desktop virtual. A distribuição usa [QVideoSink.setVideoFrame](https://doc.qt.io/qt-6/qvideosink.html), mantendo o sink principal ligado ao decoder.

## Validação objetiva

- Fixture real FFmpeg/Qt com base, overlay, texto/legenda, grade e duas fontes de áudio: pixels e PTS pausados iguais; listas de PTS iguais em reprodução com pelo menos três quadros. Decoder e saída de áudio mantiveram a identidade; fechar/reabrir preservou posição e mídia.
- Janela QML completa offscreen: F11 abre FullScreen na tela selecionada pelo Qt; Delete preserva seleção/histórico; remapear próximo quadro para Ctrl+Alt+Right desativa Right e avança exatamente um frame; Escape restaura foco; fechamento nativo oculta a saída sem fechar o editor. Sem warnings QML no cenário.
- Callback de remoção de tela: retorno ao monitor interno sem alterar decoder/tempo, com aviso. Trata-se de injeção do callback, não de desconexão física.
- Destruição real do QObject C++ do sink: substituir/destruir sinks, limpar, apresentar, fechar e reabrir não acessam objetos liberados; callback do sink antigo não invalida o atual.
- Loop rápido final: 13 módulos aprovados em 47,8 s. Ruff dos fontes/testes afetados e `git diff --check` dos arquivos modificados deste lote passaram.
- Primeiro gate lento: 15 módulos aprovados em 248,6 s. Reexecução final com teste de destruição/atalhos: 15 módulos aprovados em 260,4 s; [log](reports/SAIDA-PROGRAMA-LENTOS-2026-10-01.log).
- Executável candidato empacotado e [bundle conferido](reports/SAIDA-PROGRAMA-BUNDLE-2026-10-01.log): módulos dos controllers, 34 QML obrigatórios e os componentes/comandos novos presentes. Build em 192,2 s; os avisos de assetdownloader/tzdata do PyInstaller não impediram o pacote.
- [Checkpoint da candidata](reports/SAIDA-PROGRAMA-CHECKPOINT-2026-10-01.json): saída 0, criação/importação, split, volume, persistência de dois clipes, exportação e reprodução aprovados. [FFprobe e decode integral](reports/SAIDA-PROGRAMA-FFPROBE-2026-10-01.json): H.264 854×480/30, AAC 48 kHz, duração de vídeo/áudio de 2,000 s, decode sem erro.
- Primeira suíte completa: terminou com 11 falhas em 887,0 s; [log](reports/SAIDA-PROGRAMA-SUITE-COMPLETA-2026-10-01.log). Identificou tooltip sem qualificação no botão 480p, binding de custo que lia preview nulo e acesso do logger a monitor Qt C++ destruído. O último causou nove falhas de mídia encadeadas. Os três defeitos foram corrigidos; validações finais estão em andamento.

Candidata: `dist_release_candidate_20261001_output/PemaraVideoStudio.exe`, SHA-256 `EBA8CBEA459CD2A83EC254A2DFB224735C4633D604094CC601A0C1332D984357`. O executável principal anterior foi preservado. Checkpoint/bundle não homologam visualmente a saída em uma sessão desktop empacotada.

A candidata acima foi produzida antes dos reparos encontrados na suíte completa e não deve ser promovida.

Candidata final: `dist_release_candidate_20261001_output_final/PemaraVideoStudio.exe`, SHA-256 `E281414FBBCE31C8AE8E7399926A219EFEC6F8D26F62A2E9CC4AE8EDC879C8A0`. Build em 185,2 s, [bundle](reports/SAIDA-PROGRAMA-BUNDLE-FINAL-2026-10-01.log), [checkpoint](reports/SAIDA-PROGRAMA-CHECKPOINT-FINAL-2026-10-01.json) e [FFprobe/decode integral](reports/SAIDA-PROGRAMA-FFPROBE-FINAL-2026-10-01.json) aprovados. O export do checkpoint permaneceu H.264 854×480/30 e AAC 48 kHz, com 2,000 s em ambos os streams.

A [comparação com os fontes finais](reports/SAIDA-PROGRAMA-BUNDLE-FONTES-FINAL-2026-10-01.json) confirmou bytecode, constantes e nomes dos três controllers iguais aos compilados dos arquivos atuais, além do conteúdo integral dos quatro QML modificados. Isso confirma que os reparos entraram na candidata, além da presença dos nomes no arquivo.

## Reparos após o gate completo

O botão de seleção 480p passou a qualificar `ToolTip.visible` pelo seu id. O texto de custo retorna vazio quando não há controller de preview, mesmo que a label esteja invisível. O logger do decoder remove monitores no sinal `destroyed`, verifica `shiboken6.isValid` antes de agendar callbacks e trata a corrida de destruição durante o agendamento. Os novos testes destroem o objeto C++ de verdade, verificam que um registro antigo é descartado e que os monitores vivos continuam recebendo o diagnóstico.

O mapa de testes afetados foi ampliado para cobrir diagnóstico, biblioteca, bootstrap e arrasto em alterações desses módulos. O reteste rápido passou com 12 módulos em 48,0 s. A primeira execução rápida de reparo apresentou um aviso de metaobjeto do copiloto em um cenário de exportação; a repetição, o gate lento e a suíte completa final passaram sem essa falha.

O gate lento de reparo passou com 14 módulos em 298,8 s. A reprodução em processo único após os testes de destruição foi exercitada: a primeira montagem usou `QCoreApplication` e terminou em falha/crash ao incluir vídeo/saída de tela; o harness do diagnóstico passou a iniciar `QGuiApplication` offscreen para ser compatível com os próximos testes no mesmo worker. O reteste serial de diagnóstico e prévia real passou: 13 testes em 75,32 s. O aplicativo já usa `QGuiApplication`; essa mudança é no harness, não em um fallback da aplicação.

**Gate completo final aprovado:** 2.301 testes passaram, um foi ignorado e nenhum falhou/gerou erro. Tempo do runner 860,6 s (JUnit 856,59 s). O teste ignorado requer tradução com LLM local disponível. [Log final](reports/SAIDA-PROGRAMA-SUITE-FINAL-2026-10-01.log) e [JUnit](reports/SAIDA-PROGRAMA-SUITE-FINAL-2026-10-01.xml). A repetição completa foi feita após corrigir os defeitos encontrados no primeiro gate, não a cada edição.

Alguns harnesses antigos imprimem warnings de bindings nulos ao liberar contexto e janela no fim do teste. A falha de carregamento de `compositionCacheHit` foi reproduzida antes da desmontagem e corrigida; os warnings de teardown dos demais painéis foram registrados como limite separado, sem silenciar a coleta de avisos dos testes.

A verificação global de whitespace também encontrou uma linha extra ao fim de `tests/test_jev.py`, fora das alterações deste lote; o arquivo não foi modificado para limpar trabalho anterior. Os avisos de depreciação Starlette/httpx e o aviso de configuração repetida do QQuickStyle são do ambiente/test harness; não houve exceção QML final no fluxo novo.

## Jev como revisão adicional das evidências

Uma chamada real à [API TypeSafe](https://docs.typesafe.ai/api), modelo `jev-1.13.0`, avaliou três perguntas independentes [Noul](https://docs.typesafe.ai/primitives/noul) sobre um resumo sanitizado das observações e limites. Resultado: evidência de quadros compartilhados no fixture 0,92; reprodução observada em segundo monitor físico 0,04; desconexão física observada 0,04. Uso: 766 tokens de entrada e 62 de saída; chamada 0,348 s.

Os valores são probabilidades de respostas afirmativas do modelo, não métricas de acabamento, testes executados ou autorização para fechar critérios. A política determinística mantém os critérios físicos abertos. Pedido sem credenciais e resposta estão em [JEV-SAIDA-PROGRAMA-2026-10-01.json](reports/JEV-SAIDA-PROGRAMA-2026-10-01.json).

A credencial foi lida/decodificada em código a partir do arquivo autorizado, usada somente no ambiente do processo de validação e removida ao final. Não foi impressa, persistida no Windows, copiada ao projeto ou configurada no editor.

## Limitações ainda abertas

O recurso exige uma prévia composta do Programa. Fonte avulsa, imagens, timeline somente de texto e outros caminhos legados de preview não estão homologados para a nova saída. A comparação de sinks confirma entrega dos mesmos quadros, não apresentação física nem latência visual em monitores diferentes. Não foi medida defasagem A/V física, DPI misto ou uma desconexão real durante reprodução.

A captura nativa falhou duas vezes com o helper Computer Use, inclusive após renovar a seleção de janela. Erro exato: `window id 7538972 no longer belongs to Microsoft.AutoGenerated.{9777D181-6528-F84B-33BB-ADBBA0B0E89C}; current owner is Microsoft.AutoGenerated.{9777D181-6528-F84B-33BB-ADBBA0B0E89C}`.

A [orientação da skill Computer Use](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.21956/docs/guidance.md>) determina: “Refresh the app/window selection and retry once; report the exact error if recovery fails.” A tentativa foi repetida uma vez e o controle nativo foi interrompido neste turno. Testes Qt offscreen continuam como evidência parcial; não substituem inspeção física. Portanto 371–373, F05 e o editor completo não foram declarados concluídos.

Skill aplicada: [Computer Use — SKILL.md](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.21956/skills/computer-use/SKILL.md>), que exige a leitura da orientação acima antes de operar Windows.

## Continuidade de M2

A próxima frente funcional é o item 315 (Sync Lock) e, depois, 328–330 (monitor/trim dinâmico/JKL Trim). A leitura confirmou que `rippleDeleteGapAt` resolve a faixa concreta para um tipo antes de enviar o comando e que `timeline.ripple_delete_gap` procura intervalos por tipo. Para oferecer Sync Lock por faixa concreta, o próximo lote precisa definir identidade `trackId` e compatibilidade dos contratos antigos, estado persistente por faixa, combinação com vínculos A/V e regras de lock/cancelamento. Não basta acrescentar um botão.

Os módulos a revisar são `common.py`, `tracks.py`, `timeline.py`, `edit_commands.py`, `timeline_controller.py`, `TimelineTrack.qml` e o dispatcher. A validação deve incluir pelo menos duas faixas do mesmo tipo, áudio externo, clipe atravessando a borda, faixas/clipes travados, undo/redo atômico, preview e export comparados. Nenhuma dessas operações foi alterada neste lote; essa frente permanece aberta no plano.
