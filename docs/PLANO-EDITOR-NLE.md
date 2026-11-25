# Plano — transformar o editor em um NLE de verdade

Objetivo: o cliente montar um vídeo sem depender de IA e sem precisar de ajuda.
Hoje ele consegue exportar, mas não consegue **editar**.

Nada neste plano usa IA. É trabalho determinístico sobre o que já existe.

---

## 0. Status (13/09/2026)

**Todas as ondas 0 a 3 estão implementadas e testadas.** 134 testes passando,
além de uma verificação em navegador real (Edge) que cria projeto, envia
mídia, divide, desfaz, aplica transição, gera o preview composto em ~1,5 s,
toca com espaço, apara por arraste e abre o inspetor no duplo clique — sem
erro de console.

| Onda | Situação |
|---|---|
| 0 — pré-requisitos | feita (0.1 a 0.7) |
| 1 — parece um editor | feita (1.1 a 1.6) |
| 2 — ver o que faz | feita (2.1 a 2.3) |
| 3 — acabamento | feita (3.1 a 3.3) |
| git | repositório criado |
| testes | `tests/test_render_graph.py`, `tests/test_nle.py` |

Desvios em relação ao plano, todos registrados no código:

- **0.7 já estava resolvida** no `render.py` (o áudio do clipe de vídeo entra
  por `[i:a]`); foi mantida e coberta por teste porque não havia nenhum.
- **Undo saiu do `mutate` e foi para o gancho de troca de projeto.** Assim
  toda alteração entra no histórico, inclusive as que o núcleo faz por conta
  própria (adicionar da biblioteca, salvar clipe, legendas, voz).
- **`xfade` precisa de `settb` no fim de cada passo.** O segundo `xfade` de uma
  cadeia morria com "timebase do not match"; a saída do próprio `xfade` volta
  para 1/1000000 enquanto os clipes saem do `fps` em 1/fps.
- **Desfazer/restaurar não devolve a biblioteca de arquivos.** Só clips,
  nome e configurações: restaurar o índice de assets criaria arquivos órfãos.
- **O duplo clique não usa o evento `dblclick`.** O primeiro clique seleciona o
  clipe, o núcleo redesenha a timeline e o botão original sai do DOM antes do
  segundo clique — o navegador não chega a disparar `dblclick`. Contamos os
  cliques pelo `clipId` (dois em menos de 450 ms abrem o inspetor).
- **O inspetor ganhou teto de altura e rolagem interna.** Sem isso, selecionar
  um clipe inflava a coluna da direita de 610 para 1283 px, a linha 1 do grid
  crescia e a timeline descia ~395 px: o clipe fugia debaixo do cursor e o
  duplo clique nunca completava.

**Fora do plano (necessário para fechar a entrega):** `DELETE
/api/editor/projects/{id}` + botão "Excluir" na barra de projetos. O editor
não tinha como apagar projeto: cada verificação minha deixava um projeto
órfão em `dados/`. A exclusão cancela jobs em andamento antes de apagar a
pasta (senão o FFmpeg escreve dentro de um diretório que some) e pede
confirmação digitada — não há desfazer.

**Fora do plano (copiloto executando as ondas 2 e 3):** o copiloto só
conhecia 6 ações antigas (renomear, aparar, mover, volume, excluir, texto)
e devolvia a pergunta ao usuário quando o pedido era de legenda/descrição.
Ações adicionadas: `split_clip`, `set_speed`, `add_transition`,
`clear_transition`, `set_effect`, `clear_effects`, `reorder_clip`. O
contexto do projeto passou a incluir a transcrição do ASR (clipes de
texto com `generatedBy: "offline_cpu_asr"`) e o `SYSTEM_PROMPT` agora
proíbe pedir roteiro ao usuário. Em pedido de legenda/descrição sem
transcrição, o copiloto dispara o ASR sozinho, espera o resultado, e
devolve `autoCaptions` na resposta — o frontend avisa. Verificado no
Edge: o reply deixa de ser pergunta e as ações aplicam de verdade (blur
0,30 + velocidade 1,50x em 1 clique).

---

## 1. Onde estamos

O núcleo foi dividido em `backend/editor_core/` (10 módulos por assunto).
O maior arquivo tem 984 linhas. Os 67 testes passam.

O que já funciona sem IA: importar mídia, aparar por `sourceStart`/`sourceEnd`,
mover e ordenar clipes, 5 trilhas, volume/mudo, texto, exportar em 6 contêineres.

O que **não** existe: dividir clipe, transições, efeitos, desfazer, zoom da
timeline, arrastar e soltar, legendas manuais, atalhos, e playback da timeline
composta. Hoje o player toca um clipe por vez.

### Dois defeitos que apareceram na auditoria e entram como pré-requisito

**1. O áudio do clipe de vídeo é jogado fora.**
`editor_core/render.py:96` monta `concat=n=N:v=1:a=0` — vídeo só. O áudio do
render vem exclusivamente das trilhas `voice`, `music` e `sfx`. Quem importa um
vídeo com som não ouve nada, e vai achar que o editor está quebrado.

**2. A trilha de vídeo é sem sobreposição.**
`_reflow_video` recalcula `timelineStart` em cascata: o clipe N começa onde o
N−1 termina. Isso é bom para o modelo de dados, mas significa que transição não
pode ser "clipes sobrepostos" — precisa ser resolvida na hora do render.

---

## 2. Pré-requisitos (fazer antes de qualquer coisa)

Estes não são funcionalidades, são o que impede o cliente de achar que travou.
Ordem por impacto real de suporte.

| # | O quê | Onde | Tamanho |
|---|-------|------|---------|
| 0.1 | Tirar a sondagem do provedor do caminho do boot. Hoje `/capabilities` chama `list_models` com timeout de 15 s e o editor abre travado. Responder na hora com o que está em cache e sondar em segundo plano. | `editor_core/assistant.py`, `ai_bridge.py` | P |
| 0.2 | Soltar o lock global durante upload. Copiar e sondar fora do `with self.lock`; só a gravação do projeto entra. Hoje um arquivo de 2 GB congela a interface inteira. | `editor_core/assets.py` | P |
| 0.3 | Cancelar legenda de verdade. O Whisper roda dentro do processo, então `cancel_job` não mata nada. Checar cancelamento a cada segmento transcrito e abortar. | `editor_core/captions.py` | M |
| 0.4 | Impedir job preso em "running". Envolver o corpo do worker em `try/finally` que sempre grava estado terminal, mesmo se a própria gravação do job falhar. | `editor_core/jobs.py` | P |
| 0.5 | Matar processos filhos ao fechar. Sem isso o FFmpeg fica órfão segurando a GPU e o arquivo de saída. | `editor_suite.py`, `server.py` | P |
| 0.6 | Unificar o progresso. O export via `/api/tools` lê `percent`/`stage` e o núcleo escreve `progress`/`message` — a barra fica em 0% para sempre. | `media_tools.py` | P |
| 0.7 | Devolver o áudio do clipe de vídeo (ver defeito 1 acima). | `editor_core/render.py` | M |

Critério de aceite: importar um arquivo de 2 GB com som, cancelar uma legenda no
meio, fechar o app durante um render, e nada travar, mentir ou ficar pendurado.

---

## 3. Onda 1 — o que faz parecer um editor

Meta: montar um vídeo de 60 s **sem digitar em nenhum campo numérico**.

### 1.1 Dividir clipe

- Endpoint novo: `POST /api/editor/projects/{id}/clips/{clipId}/split`
  com `{expectedRevision, atSeconds}`.
- Lógica: achar o clipe de vídeo cujo intervalo contém `atSeconds`;
  `offset = atSeconds − clip.timelineStart`.
  - A: `sourceEnd = sourceStart + offset`, `duration = offset`
  - B: novo `clipId`, `sourceStart` = o `sourceEnd` original, `order = A.order + 1`
  - Depois `_reflow_video`, incrementa `revision`.
- Recusar se qualquer lado ficar abaixo de 0,1 s (`INVALID_DURATION`).
- Vale também para trilhas de áudio e texto, onde o corte é por `timelineStart`.
- Onde: `editor_core/timeline.py`.
- Tamanho: M.

### 1.2 Desfazer e refazer

Decisão: pilha de snapshots **no cliente**, restaurada por um endpoint dedicado.

- Cliente guarda o JSON do projeto antes de cada mutação (limite 50). São poucos KB.
- Endpoint novo: `PUT /api/editor/projects/{id}/restore` com
  `{expectedRevision, project}`. O servidor **revalida cada clipe** com
  `_normalize_clip` antes de gravar — desfazer não pode ser um atalho que burla
  validação, senão vira porta de entrada para projeto corrompido.
- Grava como revisão nova. Não volta a revisão antiga.
- Por que não ação inversa: mais código, mais bug, e o mesmo resultado.
- Tamanho: M.

### 1.3 Atalhos de teclado

| Tecla | Ação |
|---|---|
| `Espaço` | tocar/pausar |
| `S` ou `Ctrl+K` | dividir no cursor |
| `Delete` / `Backspace` | remover clipe selecionado |
| `Ctrl+Z` / `Ctrl+Shift+Z` | desfazer / refazer |
| `←` `→` | 1 frame; com `Shift`, 1 segundo |
| `Home` / `End` | início / fim |
| `+` `-` | zoom da timeline |
| `Ctrl+D` | duplicar clipe |

Não disparar atalho quando o foco estiver em `input`/`textarea`.
Onde: `frontend/assets/editor-suite.js`.
Tamanho: P.

### 1.4 Zoom da timeline

Hoje pixels/segundo é derivado da duração (`editor-suite.js:582-590`), o que
impede trabalhar em clipes curtos. Virar estado (`state.pxPerSecond`) com slider,
`Ctrl`+scroll e rolagem horizontal de verdade.
Tamanho: P.

### 1.5 Arrastar e soltar

- Arrastar da biblioteca para uma trilha → cria clipe.
- Reordenar na trilha de vídeo → endpoint atômico
  `POST /api/editor/projects/{id}/clips/reorder` com a lista de `clipId` na ordem.
  Uma revisão só, em vez de N `patch_clip`.
- Mover entre trilhas de áudio por arrasto.
- Tamanho: G.

### 1.6 Estado vazio e feedback

A timeline em branco não diz nada. Adicionar "arraste um vídeo aqui", spinner nas
operações longas e tradução das mensagens técnicas de erro.
Tamanho: P.

**Aceite da onda 1:** montar um vídeo de 60 s com 4 clipes, cortar dois deles,
reordenar, desfazer uma vez e exportar — tudo sem tocar em campo numérico.

---

## 4. Onda 2 — ver o que está fazendo

Esta é a onda que decide se o produto é levado a sério.

### 2.1 Playback da timeline composta

Duas abordagens possíveis. A escolha aqui define o resto.

**A — preview renderizado (escolhida).**
Renderizar um MP4 em 480p/24fps com `profile="preview"` (já existe:
`crf 23`, `veryfast`) e tocar num `<video>`. Cachear por número de revisão em
`dados/editor_suite/{projeto}/preview/`. Invalidar a cada mudança da timeline com
debounce de ~800 ms.
- Reusa `_render_command` inteiro. **Mostra exatamente o que vai sair**, texto
  queimado e transições incluídos. Zero divergência entre preview e render.
- Custo: 1 a 3 s por mudança numa timeline curta com NVENC.
- Endpoint novo: `POST /api/editor/projects/{id}/preview` (job) +
  `GET .../preview` devolvendo o caminho do último preview válido.

**B — N elementos `<video>` sincronizados.** Sem render e com seek instantâneo,
mas sincronia de áudio é frágil, codec não suportado quebra, e texto e transições
teriam que ser reimplementados em CSS — ou seja, o preview passa a mentir em
relação ao render. Não vale agora.

Fica como otimização futura: usar A como padrão e só migrar para B se o tempo de
preview incomodar em timelines longas.
Tamanho: G.

### 2.2 Transições

Modelo de dados: manter a trilha sem sobreposição. A transição é atributo do
clipe de entrada:

```json
{ "clipId": "...", "transitionIn": { "type": "fade", "duration": 0.6 } }
```

No render, trocar o `concat` por `xfade` encadeado:

```
[v0][v1]xfade=transition=fade:duration=0.6:offset=<dur(v0) − 0.6>[x1]
[x1][v2]xfade=...:offset=<dur(v0)+dur(v1) − 0.6 − 0.6>[x2]
```

O `offset` é a soma das durações anteriores menos a soma das transições anteriores.

Dois cuidados que quebram tudo se esquecidos:
- **`_timeline_duration` precisa descontar as transições.** Ela alimenta a barra
  de progresso e o `adelay` dos áudios; se ficar errada, o áudio sai fora de
  sincronia no fim do vídeo.
- **Áudio:** usar `acrossfade` no par correspondente, senão o corte seco fica
  audível.

Tipos suportados pelo `xfade`: `fade`, `wipeleft`, `wiperight`, `wipeup`,
`wipedown`, `slideleft`, `circleopen`, `dissolve`, `pixelize`.
Tamanho: G.

### 2.3 Separar o construtor de filtergraph

`_render_command` tem 182 linhas e mistura montagem de grafo, escala, texto e
áudio. Antes de mexer em transições, extrair:

```
editor_core/render_graph.py
    build_video_graph(clips, width, height, fps) -> (filtros, rótulo_saída, duração)
    build_audio_graph(clips, ...) -> (filtros, rótulo_saída)
```

Funções puras, testáveis sem FFmpeg — dá para provar que o grafo está certo
comparando a string gerada, sem renderizar nada. Isso é o que torna transição e
efeito seguro de implementar.
Tamanho: M (mas é o que destrava o resto da onda 2 e a onda 3).

**Aceite da onda 2:** montar 3 clipes com fade entre eles e assistir ao resultado
sem exportar.

---

## 5. Onda 3 — acabamento

### 3.1 Efeitos e filtros por clipe

```json
{ "effects": [ { "type": "brightness", "value": 0.1 },
               { "type": "saturation", "value": 1.2 } ] }
```

Mapa para FFmpeg: `brightness`/`contrast`/`saturation` → `eq`;
`blur` → `gblur`; `temperature` → `colorbalance`; `vignette` → `vignette`.
Aplicar por clipe, dentro do grafo de vídeo, antes do `xfade`.
Painel lateral com sliders e atualização do preview por debounce.
Tamanho: G.

### 3.2 Velocidade

`clip.speed` → `setpts=PTS/speed` no vídeo e `atempo` no áudio (encadear
`atempo` para fatores fora de 0,5–2,0). Muito pedido, barato depois que o grafo
estiver separado.
Tamanho: P.

### 3.3 Legendas manuais

A trilha `text` e o renderizador (`text_overlay.py`, com `STYLE_PRESETS` e
`ANIMATIONS`) já existem. Falta só a interface: hoje **só o copiloto cria texto**.
Adicionar botão "adicionar texto", duplo clique para editar conteúdo e estilo, e
arrasto das bordas para mudar a duração.
Tamanho: M.

**Aceite da onda 3:** aplicar um filtro, mudar a velocidade de um trecho e
escrever uma legenda à mão.

---

## 6. Decisões que não devem ser revertidas sem pensar

1. **Trilha de vídeo continua sem sobreposição.** Transição é resolvida no render,
   não no modelo. Sobrepor clipes exigiria refazer `_reflow_video`, a duração, os
   áudios e o handoff do CapCut.
2. **Desfazer é snapshot revalidado, não ação inversa.** Menos código, menos bug.
3. **Preview é render, não simulação.** Um preview que mente é pior que preview
   lento.
4. **Nada disso chama IA.** Se em algum momento parecer que precisa, o desenho
   está errado.

---

## 7. O que não fazer

- Não tentar cobrir o Movavi inteiro. O cliente precisa montar e exportar; efeito
  avançado é diferencial, não requisito.
- Não usar IA para "adivinhar" corte, transição ou efeito. É lento, imprevisível e
  o cliente não consegue repetir o resultado.
- Não mexer no modelo de revisão otimista. Ele é o que impede dois cliques
  simultâneos corromperem o projeto.

---

## 8. Ordem de execução

```
Onda 0 (pré-requisitos)  ─┬─► Onda 1 (dividir, desfazer, atalhos, zoom, arrastar)
                          │
                          └─► 2.3 grafo separado ─┬─► 2.1 preview composto
                                                  └─► 2.2 transições
                                                            │
                                                            └─► Onda 3
```

`2.3` é o gargalo: sem o grafo separado, transição e efeito viram edição dentro
de um método de 182 linhas, e cada novo filtro aumenta o risco.

Sugestão de sequência: **0.1 a 0.6** (uma tarde de trabalho, tira o que mais gera
chamado), depois **1.1 + 1.2 + 1.3** (o que muda a sensação do produto), depois
**2.3 → 2.1**, e só então transições e onda 3.

---

## 9. Como validar cada passo

- Todo item novo entra com teste em `tests/`. O grafo de render é testável por
  comparação de string, sem FFmpeg.
- Rodar antes de publicar:
  ```
  PYTHONPATH=backend .venv/Scripts/python.exe tests/test_render_graph.py
  PYTHONPATH=backend .venv/Scripts/python.exe tests/test_nle.py
  PYTHONPATH=backend .venv/Scripts/python.exe tests/test_editor_suite.py
  PYTHONPATH=backend .venv/Scripts/python.exe tests/test_provisioning.py
  ```
- Suíte inteira (114 testes, ~26 s):
  ```
  PYTHONPATH=backend .venv/Scripts/python.exe -m unittest discover -s tests
  ```
- **Repositório git criado em 13/09/2026.** Antes de qualquer alteração foi
  feito o commit de base (`Baseline: editor antes do plano NLE`).

## 10. Como verificar no navegador

1. `INICIAR.bat` → abrir um projeto (ou criar).
2. Arrastar dois vídeos da biblioteca para a trilha de vídeo.
3. Clicar na régua para posicionar o cursor, `S` para dividir.
4. `Ctrl+Z` desfaz, `Ctrl+Shift+Z` refaz.
5. Selecionar o segundo clipe → escolher "Fade" e duração no inspetor.
6. Aba "Timeline" no player → o preview é renderizado sozinho (mostra o corte
   real, com transição, texto e efeitos).
7. `Espaço` toca, `←`/`→` movem um frame (`Shift` = um segundo), `+`/`-` zoom.
8. Exportar em Ferramentas → Exportar; a barra de progresso agora anda.
9. Arrastar a borda de um clipe pela alça laranja para aparar entrada/saída.
10. Duplo clique num clipe abre o inspetor com o nome já selecionado (em clipe
    de texto, o foco vai direto para o texto).
