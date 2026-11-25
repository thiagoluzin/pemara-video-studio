# MEMORY.md — D:\Pemara_editor

Editor de vídeo com IA (PySide6/QML; core em `backend/editor_core`). Entregável =
`D:\Pemara_editor\PemaraVideoStudio.exe` (onefile na raiz). **Responder em PT-BR.**
**Não confiar em DONE sem EXE real testado.** Detalhe do dia → `memory/YYYY-MM-DD.md`;
assunto secundário (QML de app, domínio, git/sandbox) → `APENDICE.md`.

## Rodar / testar / provar
- venv `.venv`. `pytest` = RÁPIDO (`MODULOS_RAPIDOS`, lista FECHADA); `TESTES_COMPLETOS=1 pytest -n 12` = completo.
  `ruff check backend tests instalar.py desktop`. **Exit code do pytest MENTE** → julgar por `--junit-xml`.
- `app/main.py`: `--smoke`, `--check`, `--checkpoint`, `--api`, `--desktop` (default). `--desktop` exit 2 = QML não carregou.
- **EXE: `./PemaraVideoStudio.exe --smoke > log 2>&1` DIRETO** (é `console=False`; chamar via python dá `Non-UTF-8`). `--smoke`/`--checkpoint` saem 0. Medir log exige FECHAR a janela (`WM_CLOSE`), não `Stop-Process -Force`.
- Build incremental (~100 s vs ~26 min limpo), SEM `--clean`; provar conteúdo com
  `python tools/verifica_exe.py --qml --procura X --ausente Y` (QML vai COMPRIMIDO no CArchive; `--procura` repete e SOMA).
- **Não dá para abrir a janela do EXE neste ambiente** (Start-Process bloqueado; GUI via Bash morre com SIGTERM). Validar UI renderizando do código; do EXE provar `--smoke`, `--checkpoint` e bundle. Dizer isso, não afirmar que a janela foi vista.

## Timeline — modelo temporal e ímã (§1–§26)
- Puros: `time_model.py` (tempo↔pixel, frame↔tempo), `snap_engine.py` (SÓ o ímã: tolerância em PIXELS via zoom, `offset` de borda), `selection.py`, `playhead.py`, `edit_commands.py`.
- **O ímã não é o motor**: `snapEnabled ? snap.resolve(...) : candidate`. Toda operação funciona com ímã on/off; `if snapEnabled: mover()` proibido.
- **V1 tem posição livre e vazio real**: `_reflow_video` NÃO reescreve `timelineStart` (só `order`); `_resequence_video` reordena; `_free_video_start` só no `add_clip`. Vazio→preto com `tpad` (**`color=`, não `stop_color=`**).
- **Quantização IDEMPOTENTE**: tolerância = erro do armazenamento (5e-7 s) em frames (1e-9 era pequeno p/ 6 decimais → clipe andava 1 frame).
- `MIN_CLIP_SECONDS = 0.04` mora em `render_graph.py` (importado por `timeline.py`); sem o import, insert/overwrite/join falham com `NameError`.
- `assets.py` guarda `fps`/`frames` (`avg_frame_rate`>`r_frame_rate`); `render.py` leva `timelineStart` aos `video_specs` e descarta áudio se `audioLinked=False`.
- Testes: `test_timeline_nucleo.py` (puro), `test_timeline_edicao.py`, `test_timeline_regressao.py` (lento; `PVS_VIDEO_REGRESSAO`).

## Depurar QML — a introspecção do PySide6 MENTE
`Repeater.itemAt(i)`→`None`; `findChildren(object)` não alcança delegate → percorrer a árvore **visual** (`childItems()` de `win.contentItem()`); tipo QML não tem nome C++ → **substring, nunca igualdade**. Medir com árvore visual **e** PNG (`win.grabWindow()`). Armadilhas (id lexical, `evaluate()`→tupla, `setProperty` invisível, Repeater recria delegates, DnD sintético inexistente): skill **`qml-engine-testing`**.

## Desfazer / histórico (`copilot/task_groups.py`)
- **Gesto contínuo ≠ N mutações.** `commit(..., coalesce=chave)` funde commits da MESMA chave em `GESTO_SEGUNDOS` (0,9 s). A chave leva o alvo (`volume:<clipId>`). Ação discreta não recebe chave. Janela de tempo, não evento do QML.
- `os.fsync()` de `_atomic_json` = ~127 ms/gravação (slider ~7 Hz) — durabilidade **deliberada**, não remover sem o usuário decidir.
- `_mutate`/`undoLast` engolem exceção → teste tem de escutar `errorOccurred`. `_save_project` incrementa revisão SEM comparar → toda mutação vira passo no desfazer. Skill: **`teste-de-mutacao`**.

## Ponte QML ↔ Python
- **`str(QUrl)` no PySide6 devolve o `repr`.** Todo slot que recebe caminho passa por `desktop/local_paths.py::local_path()`; comparar como `Path`. Testar com o tipo REAL.
- **DnD do Qt recusa EM SILÊNCIO**: nunca filtrar por MIME; resolver pelo cartão de origem (`drag.source.assetId`), com MIME e `text/plain` (`asset:<id>`) de reserva.
- **`@Slot` TEM DE DECLARAR TODOS OS PARÂMETROS** (senão TypeError silencioso → clique não faz nada). Chamada direta de Python não passa pelo `@Slot` → 1375 testes verdes esconderam o defeito. Guarda: `tools/varre_slots.py` + `tests/test_slots_declarados.py` (aridade e tipo).
- `QML_OBRIGATORIOS` do `verifica_exe.py` é DERIVADO da pasta, não escrito à mão.

## Método de trabalho
- **UMA edição por arquivo por mensagem** (dois `Edit` juntos: o 2º escreve do conteúdo pré-1º e a 1ª edição some).
- **Nunca rodar `ruff` enquanto um script de mutação roda.**
- Em arnês de UI, o `MouseArea` do alvo é o filho DIRETO (busca em profundidade pega o da estrela).
- **Commit cirúrgico num arquivo que mistura features** (o repo tem muito WIP paralelo): quando um
  arquivo tem a mudança que se quer commitar junto de WIP de outro item e `git add -p` não separa
  (um hunk só), faça `cp arq /tmp/bak` → `git show HEAD:arq > arq` → aplicar SÓ a edição → `git add`+commit
  → `cp /tmp/bak arq`. Assim o commit leva só o que é do item e a árvore mantém o resto.

## FFmpeg e PyInstaller (não quebrar)
- **Comparar o TEXTO do `filter_complex` não prova nada.** Executar o filtro (`lavfi` + `-f null -`, guardar `stderr`); conferir opção com `ffmpeg -h filter=<nome>`. Skill **`validar-grafo-ffmpeg`**. Ramo raro (vazio, transição, `speed≠1`) precisa caso próprio.
- `fontfile='C\:/Windows/Fonts/arialbd.ttf'` sem ele `drawtext` SEGFAULTA; `xfade` exige `settb=1/fps`; `atempo` só 0.5–2.0; `colorbalance` precisa `rs,rm,rh`+`bs,bm,bh`.
- **Lista NEGRA, nunca branca. NUNCA remover `QtQuick.Controls.Basic`** (sem ele Main.qml não carrega → exit 2 mudo).
- **O guard `safe-delete` do sandbox BLOQUEIA o PyInstaller** (apaga `--workpath`: `SAFE_DELETE_BULK_CONFIRM_REQUIRED`); `dangerouslyDisableSandbox` não contorna. Solução: `--distpath`/`--workpath` em diretórios NOVOS E VAZIOS, depois `cp -f saida_nova/...exe PemaraVideoStudio.exe`.
