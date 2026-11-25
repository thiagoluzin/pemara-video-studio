# Menu de comandos — 30/10/2026

EXE instalado SHA-256 `6fab0d74c11c3b5e897d0baeaaab22e76d4d78805e45866c0231b76baa082596`, 205767738 bytes.
[Recibo](reports/ENTREGA-MENU-2026-10-30.json).
Base completa: `entrega/PemaraVideoStudio-2026-10-30-menu`.
Backup da navegação por quadros: `artifacts/release_command-menu-20261030-r1/root_before`.

O cabeçalho agora oferece Menu com cinco categorias: Reprodução, Timeline, Histórico, Exportação e Interface. Os itens vêm do catálogo existente de comandos e chamam o mesmo executeCommand da paleta e dos atalhos, sem outra regra de edição. Rótulos refletem atalhos personalizados; commandReason determina disponibilidade e descrição acessível. Menu aberto entra na guarda modal para que Delete não alcance a timeline. Esc devolve o foco ao botão que abriu o menu.

Cinco casos focados novos aprovados: catálogo completo/contextos, split/undo/guarda modal, cliques reais offscreen e retorno do foco, atalhos personalizados/Fonte e navegação de menu por teclado. Mais quatro casos direcionados fecharam P291: salvar/aplicar, leitura por controlador novo, restaurar padrão, recusar conflito sem gravar, conflito legado desativa teclas ambíguas e remapeamento real com undo/redo. É prova de fonte/QML e bundle exato; não é uma segunda execução física ou processo novo do EXE para persistência. Reutilizados os positivos da janela mínima, texto, paleta e J/K/L dos mesmos bytes QML, sem repetir suíte ampla. Negativos de observadores foram preservados: expectativa de foco anterior ao clique, uso de Home em menu inicialmente sem seleção e uma tentativa diagnóstica com codificação inválida. Down/Right/Enter e Esc funcionaram sem mudar os bytes de produto aprovados no primeiro teste de mouse.

A jornada do EXE envia QMouseEvent aos controles reais offscreen: Menu→Timeline→split, Histórico→undo/redo/undo, Reprodução→próximo quadro. Delete com menu aberto não altera clipes; Esc retorna ao botão; seta direita depois do menu chega ao frame seguinte, com PTS no sink efetivo. Modelo/histórico restaurados. Prévia/export retidas H.264/AAC, 60 quadros/2 s, export 854×480, FFprobe e decode completos. Sem áudio audível.

Compilação/Ruff, 483 fontes congeladas, bundle CodeType/QML e jornada do EXE passaram. Instalação dos mesmos bytes com backup e configurações preservadas. Sem suíte ampla/corpus, uso da tela ou microfone. P291 entregue tecnicamente. F04.05 avança parcialmente: outros contextos e ferramentas do contrato não são aprovados por inferência. Aceite físico/auditivo e o editor completo continuam abertos.
