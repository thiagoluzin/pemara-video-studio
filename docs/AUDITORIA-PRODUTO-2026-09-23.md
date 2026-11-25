# Auditoria do Pemara Video Studio — 23/09/2026

Desdobramento desta auditoria: [plano de conclusão por fluxo](PLANO-CONCLUSAO-PVS-1.0.md)
e [direção visual das telas](DIRECAO-VISUAL-PVS-1.0.md).

## Direção do produto

O Pemara Video Studio é um editor de vídeo desktop nativo para Windows, com
edição determinística e IA opcional. A referência combina a facilidade de uso
do CapCut com ferramentas de um NLE como o Premiere. O objetivo prático deve ser
um editor próprio e confiável, não reproduzir cada recurso proprietário desses
produtos.

O usuário deve conseguir importar, organizar, editar, ouvir/ver a timeline e
exportar sem configurar IA ou depender de internet. O copiloto, ASR, narração e
outros recursos de IA entram como ferramentas adicionais.

## Arquitetura atual

```mermaid
flowchart TD
    QML[Qt Quick / QML] --> C[Controllers PySide6]
    C --> S[EditorSuite]
    S --> E[editor_core]
    E --> R[Render graph / FFmpeg]
    E --> M[Engines de mídia, áudio, cor e gráficos]
    C --> AI[Copilot e providers de IA opcionais]
    AI --> E
    S --> P[Projetos locais, jobs e histórico]
```

- **Aplicativo:** `app/main.py` inicia a janela nativa; `desktop/window.py`
  monta os controllers e carrega `desktop/qml/Main.qml`.
- **Interface:** `desktop/qml/` contém biblioteca, monitores Fonte/Programa/
  Multicam, timeline, inspetor, efeitos, cor, legendas, áudio, exportação,
  histórico, recovery e barra de estado.
- **Núcleo:** `backend/editor_suite.py` coordena projetos, mídia, timeline,
  jobs e exportação; `backend/editor_core/` separa edição, histórico, render,
  mídia, áudio, legendas, cor, máscaras, efeitos, transições e organização.
- **Engines:** `engines/` contém player, cache de thumbnails/waveform, áudio,
  templates gráficos e texto de cena. FFmpeg/FFprobe fazem ingest e render.
- **IA:** `copilot/`, `ai_bridge.py`, `providers.py` e os controllers permitem
  usar providers locais ou remotos. O modo sem IA continua sendo um caminho
  suportado.
- **Interface web antiga:** está aposentada em `legacy/`; o desktop não depende
  de servidor local ou navegador. `server.py --api` é uma integração opcional.

## O que já está implementado

O inventário do código e do plano registra suporte para projetos persistentes,
importação e organização de mídia, bins, sequências, múltiplas trilhas,
seleção, split/trim/ripple, mover e ordenar clipes, copiar/colar, undo/redo,
marcadores, keyframes, efeitos e transições, máscaras/chroma key, cor, áudio e
submix, multicâmera, legendas, narração, copiloto, histórico/recovery, batch
processing e exportação. O plano também registra render por região In/Out,
export de sequência/seleção e presets de formatos/codecs.

`python tools/relatorio_plano.py` classifica as 420 seções do arquivo
`plano premiere.md` em **313 fechadas com teste, 55 já existentes e 52 abertas
(88% declarados como prontos)**. Esse percentual é cobertura interna do
checklist, não paridade funcional com CapCut/Premiere: há itens repetidos e a
categoria “já existente” demonstra presença de código, não equivalência de
acabamento.

### Pendências registradas no plano

| Área | Itens abertos |
|---|---|
| Busca e inteligência de mídia | 5 Media Intelligence; 113 Speaker Detection; 127 Semantic Search; 128 Dialogue Search; 129 Sound Search; 130 Visual Search; 131 Similar Shot Search; 132 OCR Search; 134 Media Index |
| Gravação de voz | 200 Voice Over Recording; 201 Input Monitoring; 202 Pre-roll / Post-roll |
| Imagem, tracking e cor | 69 Rastreamento de máscara; 218 HDR Scopes; 231 Warp; 233 Rolling Shutter Repair; 237 Magnifier; 238 Analyze Motion; 239 Smooth Motion; 240 No Motion; 241 Auto Scale; 242 Crop Less / Smooth More |
| Navegação e edição da timeline | 291 Presets; 292 J/K/L Playback; 293 Shuttle; 315 Sync Lock; 325 Pen; 326 Hand; 328 Trim Monitor; 329 Dynamic Trim; 330 JKL Trim |
| Playback e desempenho | 357 Optical Flow Cache; 358 Tracking Cache; 361 Hardware Decode; 365 Render Effects In/Out; 366 Smart Rendering; 367 Dropped Frame Indicator; 368 Playback Resolution; 369 Paused Resolution; 370 High Quality Playback; 371 Second Monitor Output; 372 Clean Feed; 373 Fullscreen Playback |
| Composição e interface | 340 Auto Reframe; 396 Ferramentas generativas; 404 Dockable Panels; 405 Resize Panels; 406 Detach Panel; 407 Multiple Screens; 408 Save Layout; 409 Command Palette; 410 Context Menus |

### Ordem recomendada

1. **Fechar distribuição e confiança:** a build atual já passou por checkpoint
   de edição/exportação, conferência de QML e inicialização Qt offscreen. O
   acabamento ainda pede uma sessão visual Windows interativa; a versão
   anterior fica preservada como rollback.
2. **Acabamento diário:** command palette, menus de contexto, redimensionamento
   de painéis, atalhos de playback e ferramentas de navegação/trim.
3. **Playback e desempenho:** resolução de playback, decode por hardware,
   cache de efeitos/tracking, dropped-frame feedback e saída limpa/segundo
   monitor.
4. **Fluxos criativos:** gravação de voice-over, Auto Reframe, scopes HDR e
   refinamento de tracking/máscaras.
5. **IA avançada:** indexação e busca semântica/visual/por fala e ferramentas
   generativas. Esses recursos não devem bloquear a edição manual sem IA.

## Achados desta auditoria

1. **Exclusão irreversível sem confirmação na janela desktop.** O botão
   `Excluir` chamava `ProjectController.deleteProject()` imediatamente,
   apesar de a operação remover os arquivos do projeto e não ter undo. Corrigido
   com diálogo modal que exige o nome completo do projeto. O teste QML abre o
   diálogo, rejeita nome errado e só apaga um projeto temporário após a
   confirmação exata.
2. **Runner de testes quebrava no estado limpo.** `SMOKE` era uma lista usada
   com `&` contra um set, causando `TypeError`; corrigido para set. Além disso,
   `python tools/testes_afetados.py` usava o Python global sem pytest mesmo
   havendo `.venv` pronto; agora prefere o Python do ambiente do projeto e
   aceita `PVS_TEST_PYTHON` como override.
3. **Documentação em idades diferentes.** `docs/PLANO-EDITOR-NLE.md` descreve
   um baseline anterior à UI desktop e às ondas posteriores. Para cobertura do
   plano Premiere, usar `plano premiere.md` com `tools/relatorio_plano.py`;
   `docs/reports/MIGRATION_REPORT.md` e `docs/reports/TEST_REPORT.md` registram checkpoints de setembro,
   não a versão de código mais recente.
4. **Conflito de ICU na build portátil.** O primeiro pacote isolado incluía
   `icuuc.dll` e `icudt78.dll` vindos do Poppler presente no ambiente de
   desenvolvimento. Essas DLLs exportam símbolos ICU com sufixo `_78`, mas o
   Qt 6.11.2 do editor espera os símbolos sem sufixo; o Windows escolhia a DLL
   incompatível e `PySide6.QtGui` falhava ao carregar. O spec agora exclui
   somente essas duas DLLs quando vêm do Poppler (o editor não usa Poppler).
   O EXE reconstruído abriu a janela e passou o checkpoint completo.
5. **EXE principal desatualizado.** A versão da raiz era de 19/09/2026, embora
   o código mais recente seja de 22/09/2026. A build validada de 23/09/2026
   agora ocupa `PemaraVideoStudio.exe`; a anterior foi preservada como
   `PemaraVideoStudio_20260919.exe`. Os hashes confirmam que o EXE principal é
   idêntico à candidata validada e que o backup é idêntico ao executável
   anterior.

## Evidência de validação desta auditoria

- `python tools/testes_afetados.py --rapido`: suíte rápida completa passou em
  108,8 s antes das últimas mudanças.
- `python tools/testes_afetados.py`: smoke + módulos afetados passou após as
  correções; o QML de exclusão também foi exercitado com projeto temporário.
- `python -m ruff check app backend copilot desktop engines tests tools`:
  verificações passaram usando o Python do `.venv`.
- `python app/main.py --smoke`: criou, renomeou e apagou um projeto temporário;
  FFmpeg, FFprobe e o encoder NVENC foram detectados.
- `python app/main.py --checkpoint`: import → split → alteração de volume →
  salvar/reabrir → export; FFprobe confirmou H.264 + AAC (854×480, 2 s) e o
  player retornou `played: true`.
- `python tools/testes_afetados.py --tudo`: gate completo passou em 492,2 s
  após as alterações desta auditoria (código de saída 0).
- `PemaraVideoStudio.exe` na raiz passou `tools/verifica_exe.py --qml`: os
  módulos esperados e os 30 QML obrigatórios estão dentro do bundle, incluindo
  `ProjectDeleteDialog.qml`.
- O EXE da raiz passou `--checkpoint`: importação, split, volume, salvar/reabrir,
  export H.264/AAC e reprodução de preview (`played: true`). FFprobe confirmou
  854×480 por 2 s.
- A candidata permaneceu na janela Qt/QML por 15 s em execução offscreen. Isso
  confirma inicialização e loop do app, mas não valida clique/arraste físico.
- `ruff check app backend copilot desktop engines tests tools` e
  `git diff --check` passaram.

## Limite de validação visual

Os testes carregam a janela QML e exercitam controllers/controles em modo
offscreen. A candidata também abriu e manteve o loop Qt/QML ativo por 15 s.
Na auditoria inicial, somente o caminho offscreen foi validado. Na continuação
foi localizado o plugin de controle nativo do Windows; a captura da janela Python
falhou por incompatibilidade de identificação do proprietário da janela. O estado
atual da inspeção física e do pacote está no relatório do lote abaixo.

## Continuação: comandos e painéis

Ver [LOTE-COMANDOS-PAINEIS-2026-09-23.md](LOTE-COMANDOS-PAINEIS-2026-09-23.md)
para implementação, testes de teclado/mouse e divergência medida entre preview
e exportação.
