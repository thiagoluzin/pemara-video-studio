# Lote: comandos, atalhos e painéis

Data: 23/09/2026. Implementação no working tree, sem commit automático.

## Entregue no código

- Paleta pesquisável em português, com busca sem acentos, navegação por setas e execução por Enter. Acesso pelo botão **Comandos** ou **Ctrl+Shift+P**.
- Editor pelo botão **Atalhos**: personalização aplicada imediatamente, persistência no armazenamento existente, restauração individual e geral, recusa de combinações inválidas ou em conflito.
- Teclas e paleta compartilham o catálogo e o despacho na janela. Comandos indisponíveis explicam a necessidade de projeto, seleção ou histórico.
- Atalhos de edição, incluindo desfazer/refazer, respeitam o foco de texto e os diálogos. Conflitos legados desativam a combinação ambígua, mantendo o comando acessível pela paleta.
- Divisores horizontais entre biblioteca, monitor e ferramentas; divisor vertical da timeline. Proporções persistidas em `editor_suite/desktop_layout.json`, fora dos projetos. O comando **Restaurar tamanho dos painéis** recupera o padrão.
- A checagem rápida inclui o módulo de compilação QML e mapeia os novos componentes para seus testes.

Arquivos principais: `desktop/controllers/command_controller.py`, `workspace_controller.py`, `desktop/qml/CommandPalette.qml`, `ShortcutEditor.qml`, `Main.qml` e `TopBar.qml`. O ProjectController mantém a propriedade dos novos controllers.

## Validação

Dez testes novos em `tests/test_commands_desktop.py` carregam a janela completa com todos os controllers reais. Exercitam eventos Qt de teclado e mouse, remapeamento Delete → F8, undo/redo, edição de texto protegida, busca/execução pela paleta, conflitos, disponibilidade, arraste dos dois divisores e limites de tamanho. Cada cenário de interface verifica os avisos emitidos pelo motor QML.

`tests/test_shortcuts.py` ganhou cobertura para combinação inválida sem perda da personalização e normalização de arquivos antigos. Os 17 testes desses dois módulos passaram. A compilação de Main.qml e a checagem Ruff passaram; afetados passaram em 18,4 s e afetados com `--lentos` em 17,1 s antes dos últimos casos adicionais.

Gate completo passou em 584,8 s, código 0. Na retomada de 24/09 às 02h, a candidata final passou a conferência do bundle (1758 módulos e todos os QML) e o checkpoint: importar, split, volume, reabrir, exportar e reproduzir. FFprobe confirmou H.264/AAC, 854×480, áudio 48 kHz e 2 s.

O EXE principal foi atualizado com a candidata final; a versão anterior está preservada em `PemaraVideoStudio_20260923_pre_comandos.exe`. Hash SHA256 do EXE novo começa por `A94608193DDF40BD0857168087979E7A`; o backup é idêntico ao EXE anterior (`104FED7412186D50BF7333ADFFD49A9B...`).

### Inspeção nativa

O plugin de controle do Windows conseguiu capturar e operar o EXE empacotado. A falha inicial estava na identificação da janela do processo Python, não na indisponibilidade do desktop.

No perfil de teste isolado foi possível concluir a configuração Sem IA, abrir a paleta com Ctrl+Shift+P, digitar a busca e abrir o editor de atalhos com Enter. A inspeção detectou dois defeitos que os testes iniciais não cobriam: restauração de proporções antes do cálculo de tamanho e contraste insuficiente na linha selecionada. Ambos foram corrigidos; foi acrescentada uma asserção para a proporção inicial da biblioteca. Os afetados com lentos passaram novamente em 23,1 s.

Na candidata final foram confirmados os tamanhos iniciais e o contraste corrigido; arraste físico dos dois divisores persistiu em `desktop_layout.json`; alteração de Reproduzir/Pausar para F8 persistiu e acionou reprodução. Dois defeitos preexistentes foram registrados para a continuação: barra de estado não recebe o projeto aberto pelo Main.qml; fim de arquivo no player pode cair no timeout de carga e mostrar aviso incorreto. Controles internos de painéis muito estreitos também precisam de revisão responsiva.

## Divergência de preview comprovada — ainda aberta

Foi criada uma sequência de dois segundos com:

- vídeo base 320×180 com tom de 440 Hz;
- overlay vermelho 160×90, reduzido para 25% da largura no canto superior esquerdo;
- música com tom de 880 Hz;
- legenda e correção global de brilho +0,2.

O decoder do PlayerController apresentou a fonte do overlay ocupando o monitor. No centro da imagem, fora da região onde o overlay deveria aparecer, o RGB foi **255, 0, 0**. O mesmo ponto no arquivo exportado foi **90, 105, 121**, correspondente à base corrigida. A captura é do decoder antes da legenda desenhada no QML; essa distinção não afeta o ponto medido.

FFprobe confirmou export H.264/AAC, 854×480, 48 kHz e 2,000 s. A análise do áudio exportado encontrou os dois tons, próximos de 440 e 880 Hz. A reprodução de áudio misturado pelo preview não foi comprovada: a leitura do código mostra somente um QMediaPlayer ativo, escolhido por `Sequence.playable_at()`.

Artefatos locais reproduzíveis:

- `build/validacao_comandos_20260923/probe_preview.py`
- `build/validacao_comandos_20260923/preview-parity/result.json`
- `build/validacao_comandos_20260923/preview-parity/preview-decoder.png`
- `build/validacao_comandos_20260923/preview-parity/export-frame.png`
- MP4 exportado na pasta `preview-parity/out/`.

Isso confirma prioridade para unificar a composição/mixagem do preview com o render e invalidar cache por revisão. A troca de resolução Total/1/2/1/4/1/8 também continua sem ligação ao processamento.

## Limites do lote

Este lote não fecha o clone completo. Layouts nomeados, janelas destacáveis, múltiplos monitores, J/K/L reverso e shuttle continuam no plano. O catálogo desktop não anuncia esses quatro comandos de transporte ainda sem execução. Persistir as proporções dos painéis não equivale a integrar todos os presets do núcleo de workspaces.
