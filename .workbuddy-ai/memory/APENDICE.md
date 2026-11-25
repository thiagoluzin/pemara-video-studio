# APÊNDICE — D:\Pemara_editor

Detalhe técnico que saiu do `MEMORY.md` por limite de tamanho (o corte come o fim do arquivo).
**Ler sob demanda**, quando o assunto aparecer. Nada aqui é descartável; é só menos urgente.

## QML desktop — armadilhas (medidas)
- Ao fechar a janela o Qt libera as propriedades de contexto **antes** de destruir os itens → ~76
  `TypeError: ... of null` em 8 ms, todos falsos: `AvisosQml` (`desktop/window.py`) corta em
  `aboutToQuit`.
- **A `QQuickWindow` NÃO herda a paleta de `QGuiApplication`**: `ComboBox`/`SpinBox`/`TextField`
  saem CLAROS e `Label` sem `color` sai PRETO. **Declarar `palette.*` no `ApplicationWindow`.**
- `QQuickStyle.setStyle("Fusion")` **no import do módulo de teste**, não em fixture: o style trava
  no primeiro engine que carrega Controls. Com o style nativo do Windows, `background`/`contentItem`
  customizado é **ignorado em silêncio**.
- `pragma Singleton` sozinho **não basta**: precisa de `desktop/qml/qmldir`. **Prefixo `on` é
  reservado** (`onAccent`/`onDanger` viram handler de sinal). Binding avalia com o item invisível →
  painel que recebe controller precisa de guarda (`ctrl ? ctrl.y : ({})`).
- **`Column` posiciona os filhos pela altura DELES**: delegate de `Repeater` sem `width`/`height`
  mede 0x0 e todas as trilhas caem em `y=0`. `StandardKey.Undo` → `sequences: [...]`.
- **`ToolTip.visible: hovered` solto dá ReferenceError** → qualificar pelo id (`botao.hovered`).
  **`MouseArea` do Qt 6 não tem `hovered`**: é `containsMouse` (com `hoverEnabled`).
- **Delegate de `ListView` é REAPROVEITADO; de `Repeater` é RECRIADO** — explica comportamentos
  opostos do mesmo `drag.target`.
- Tema: `desktop/theme.py` (QPalette) e `desktop/qml/Theme.qml` são **espelhados — mudar os dois**;
  a paleta precisa dos roles **Light/Midlight/Mid/Dark/Shadow**; `Accent` é Qt 6.6+ (`getattr`).
  **Nenhum QML escreve cor literal** (exceto `Theme.qml`).

## Dados e domínio
- `frozen` ⇒ `%APPDATA%\PemaraVideoStudio\`; em dev `dados/editor_suite/`. Projeto real pode estar em
  `dados/editor_suite/projects` — **perguntar antes de limpar**.
- **O `config.json` vem de `app/paths.py::config_path()`**, não de `BASE_DIR`: num onefile `BASE_DIR`
  cai em `_MEIxxxx`, apagada ao sair — o usuário perdia a IA configurada a cada execução.
- `asset` (biblioteca) != `clip` (timeline); upload NÃO cria clipe; toda mutação exige
  `expectedRevision` (409 `REVISION_CONFLICT`).
- `addAssetToTrack(assetId, "", -1)` = duplo-clique: trilha pelo tipo, `-1` = playhead. Trilhas:
  `video`/`voice`/`music`/`sfx`/`text`/`overlay`. `duration` do clipe = fonte; na timeline vale
  `duration/speed`.
- **`_safe_id` exige 8–80 chars `[A-Za-z0-9_-]`** — id curto de teste dá `INVALID_ID: Arquivo
  invalido.` (custou 39 falhas numa suíte inteira).
- IA local: portas **8080** (id = caminho `.gguf`) e **11434**; `models` = **id CRU**,
  `modelLabels` = nome legível — **salvar `models`, exibir `modelLabels`**.

## Ambiente / git / sandbox
- `backend/` é o núcleo; `server.py` virou API opcional. `legacy/web_frontend` é **PROIBIDO** no
  desktop (mas é a referência visual — inclusive do DnD). O player é o QtMultimedia.
- Commit sem identidade global:
  `git -c user.name="Pemara" -c user.email="editor@pemara.local" -c core.safecrlf=false commit ...`;
  `*.spec` é gitignored → `git add -f`.
- `cmd //c "x.bat"` pelo Git Bash **não executa**; `cmd /c` pelo PowerShell é **bloqueado**.
  `rm` de arquivo **>150 MB** falha → renomear. `.tmp_web/` é gitignored.
- **`-n 12` tem falhas ambientais esporádicas, e DIFERENTES a cada rodada** → **conferir o teste
  isolado antes de investigar**; se passa sozinho, é ambiente.
- **Acrescentar bloco em arquivo existente: usar a ferramenta de edição, NÃO `cat >>` no shell**
  (o heredoc entrou duas vezes; só o `ruff` pegou). Truncar por número de linha erra fácil — cortar
  pelo marcador de comentário: `next(i for i, l in enumerate(...) if ...)`.
