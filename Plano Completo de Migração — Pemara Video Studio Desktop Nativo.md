# PEMARA VIDEO STUDIO
## Plano completo de migração do editor atual para desktop local nativo

---

# 1. OBJETIVO DA MUDANÇA

O projeto atual já possui boa parte do núcleo necessário para um editor de vídeo local com IA.

O problema principal é que a experiência atual está montada como:

```text
NAVEGADOR
    ↓
HTML / CSS / JavaScript
    ↓
HTTP LOCAL
    ↓
FastAPI
    ↓
EDITOR CORE
    ↓
FFmpeg / IA / Jobs
```

O objetivo da migração é transformar isso em:

```text
PEMARA VIDEO STUDIO.EXE
        ↓
INTERFACE DESKTOP NATIVA
        ↓
EDITOR CORE
        ↓
MOTORES
        ↓
RENDER
```

Sem depender de abrir Chrome, Edge ou outro navegador para usar o editor.

---

# 2. TECNOLOGIA DA NOVA INTERFACE

A nova interface deverá utilizar:

```text
PySide6
+
Qt 6
+
QML / Qt Quick
```

Não reescrever imediatamente todo o editor em C++.

Motivo:

O backend existente já está fortemente desenvolvido em Python.

Reescrever agora em C++ significaria descartar:

- timeline;
- projetos;
- jobs;
- FFmpeg;
- render;
- providers;
- IA;
- Whisper;
- sistema de configuração;
- provisionamento;
- detecção de hardware;
- áudio;
- voz;
- exportação;
- ações do Copiloto.

O `EditorSuite` atual já está modularizado em storage, assets, timeline, jobs, captions, render, voz, assistant e capabilities.

Portanto:

```text
PYTHON = CORE
QT/QML = INTERFACE
```

---

# 3. PRODUTO FINAL

O aplicativo final deverá iniciar como:

```text
PemaraVideoStudio.exe
```

Não:

```text
python server.py
```

e não:

```text
http://127.0.0.1:8033
```

O servidor atual explicitamente inicia FastAPI em localhost e pode abrir o navegador automaticamente.

Isso deixará de ser o modo principal de utilização.

---

# 4. NOME DO PROJETO

Padronizar o nome oficial para:

# Pemara Video Studio

Sigla:

```text
PVS
```

Evitar utilizar internamente novos nomes como:

```text
CapCut Local
CapCut Clone
CapCut LLM
```

O módulo de handoff atual já deixa claro que não controla nem automatiza o CapCut oficial.

Esse código poderá permanecer apenas em compatibilidade/legado.

---

# 5. O QUE SERÁ PRESERVADO

Não reconstruir todo o projeto.

Preservar os componentes atuais que já funcionam.

---

# 6. PRESERVAR — EDITOR CORE

Preservar:

```text
editor_suite.py
editor_core/
```

Hoje o EditorSuite já integra:

```text
Storage
Assets
Timeline
Jobs
Captions
Render
Voice
Assistant
Capabilities
```



Isso continuará sendo o núcleo lógico do programa.

---

# 7. PRESERVAR — MEDIA TOOLS

Preservar:

```text
media_tools.py
```

Ele já possui:

- FFmpeg;
- progresso real;
- cancelamento;
- controle de jobs;
- conversão;
- extração de áudio;
- junção de vídeo;
- junção de áudio;
- cortes;
- exportação.

O código atual já acompanha progresso via `-progress pipe:1`, controla processo e permite cancelamento.

Também já existe uma função que renderiza a timeline e entrega o resultado da exportação.

Não reimplementar isso neste momento.

---

# 8. PRESERVAR — AI BRIDGE

Preservar:

```text
ai_bridge.py
```

Hoje o Copiloto já recebe:

```text
contexto do projeto
+
instrução do usuário
+
schema de ações
```

e transforma a resposta do modelo em ações validadas.

Isso deverá evoluir para o verdadeiro Copiloto do editor.

---

# 9. PRESERVAR — PROVIDERS

Preservar:

```text
providers.py
```

Já existe contrato para:

```text
Ollama
LM Studio
llama.cpp
Hermes
KoboldCpp
OpenAI-compatible
e vários provedores cloud
```

Os provedores locais já estão separados por endpoints próprios e compatibilidade OpenAI.

A interface desktop apenas chamará essa camada.

---

# 10. PRESERVAR — PROVISIONING

Preservar:

```text
provisioning.py
```

Esse módulo já executa:

```text
detectar hardware
↓
medir VRAM
↓
calcular orçamento
↓
escolher modelo
↓
instalar
↓
testar velocidade real
↓
gravar configuração
```

O sistema inclusive reserva VRAM para Windows, preview e exportação NVENC.

Além disso, já existe uma função para descarregar o LLM da VRAM antes do render.

Esse comportamento é extremamente importante e deve permanecer.

---

# 11. PRESERVAR — DIAGNÓSTICO

Preservar:

```text
diagnostics.py
```

Já existe detecção de:

```text
FFmpeg
FFprobe
NVENC
AMF
QuickSync
H264
H265
AAC
VP9
Whisper
GPU
VRAM
fontes
disco
```



Isso alimentará diretamente a tela:

```text
Configurações
→ Sistema
→ Diagnóstico
```

---

# 12. PRESERVAR — CONFIGURAÇÃO

Preservar:

```text
config.py
```

A configuração já é salva localmente em arquivo e suporta preferências de IA e mídia.

A nova interface apenas deverá editar esses valores diretamente.

---

# 13. PRESERVAR — TEXT OVERLAY

Preservar:

```text
text_overlay.py
```

Mas mudar seu papel.

Hoje esse módulo usa `drawtext` do FFmpeg para inserir títulos, chamadas e citações diretamente no vídeo.

Ele passará a ser:

```text
Fast Text Renderer
```

Usado para:

- textos simples;
- watermark;
- debug;
- timestamp;
- exportação rápida;
- fallback.

Ele NÃO será o motor principal do Scene Text.

---

# 14. PRESERVAR — VOICE PROVIDERS

Preservar:

```text
voice_providers.py
```

Ele já está desacoplado da interface e pode ser importado por qualquer editor local.

Isso é ideal para o desktop.

---

# 15. O QUE SERÁ REMOVIDO DO CAMINHO PRINCIPAL

Não é necessário apagar imediatamente.

Mas deve deixar de ser a arquitetura principal.

Remover do fluxo normal:

```text
Frontend HTML
FastAPI como interface principal
Browser
localhost como tela
```

---

# 16. SERVER.PY MUDA DE FUNÇÃO

Hoje:

```text
server.py
```

é o aplicativo.

Depois da mudança:

```text
server.py
```

vira apenas:

```text
API OPCIONAL
MCP
AUTOMAÇÃO EXTERNA
DEBUG
INTEGRAÇÕES
```

Nunca será obrigatório para editar vídeo.

---

# 17. FRONTEND WEB SERÁ APOSENTADO

Aposentar gradualmente:

```text
frontend/
    editor.html
    setup.html
    CSS
    Javascript
```

O servidor hoje monta esses arquivos e entrega `editor.html` ou `setup.html`.

Isso será substituído por:

```text
desktop/qml/
```

---

# 18. NOVA ESTRUTURA DO PROJETO

Estrutura recomendada:

```text
pemara-video-studio/

├── app/
│   ├── main.py
│   ├── bootstrap.py
│   └── application.py
│
├── desktop/
│
│   ├── controllers/
│   │   ├── project_controller.py
│   │   ├── media_controller.py
│   │   ├── timeline_controller.py
│   │   ├── player_controller.py
│   │   ├── inspector_controller.py
│   │   ├── copilot_controller.py
│   │   ├── jobs_controller.py
│   │   ├── hyperframes_controller.py
│   │   ├── scene_text_controller.py
│   │   ├── audio_controller.py
│   │   └── export_controller.py
│
│   ├── models/
│   │   ├── project_model.py
│   │   ├── media_model.py
│   │   ├── timeline_model.py
│   │   ├── track_model.py
│   │   ├── clip_model.py
│   │   ├── jobs_model.py
│   │   └── copilot_model.py
│
│   └── qml/
│       ├── Main.qml
│       ├── Welcome.qml
│       ├── MediaBin.qml
│       ├── Player.qml
│       ├── Timeline.qml
│       ├── TimelineTrack.qml
│       ├── TimelineClip.qml
│       ├── Inspector.qml
│       ├── CopilotPanel.qml
│       ├── JobPanel.qml
│       ├── ExportDialog.qml
│       ├── Settings.qml
│       └── SetupWizard.qml
│
├── editor_core/
│
│   ├── common.py
│   ├── storage.py
│   ├── assets.py
│   ├── timeline.py
│   ├── jobs.py
│   ├── job_service.py
│   ├── captions.py
│   ├── render.py
│   ├── voice.py
│   ├── assistant.py
│   ├── assistant_tasks.py
│   └── capabilities.py
│
├── engines/
│
│   ├── video/
│   │   ├── ffmpeg.py
│   │   ├── ffprobe.py
│   │   ├── proxy.py
│   │   ├── preview.py
│   │   ├── waveform.py
│   │   └── thumbnails.py
│   │
│   ├── player/
│   │   ├── mpv_bridge.py
│   │   └── frame_clock.py
│   │
│   ├── hyperframes/
│   │   ├── bridge.py
│   │   ├── runtime.py
│   │   ├── preview.py
│   │   ├── renderer.py
│   │   ├── sandbox.py
│   │   ├── validator.py
│   │   ├── templates/
│   │   ├── assets/
│   │   └── generated/
│   │
│   ├── scene_text/
│   │   ├── tracker.py
│   │   ├── planar_tracker.py
│   │   ├── object_tracker.py
│   │   ├── camera_tracker.py
│   │   ├── depth.py
│   │   ├── segmentation.py
│   │   ├── occlusion.py
│   │   ├── lighting.py
│   │   ├── typography.py
│   │   └── compositor.py
│   │
│   ├── audio/
│   │   ├── mixer.py
│   │   ├── denoise.py
│   │   ├── normalize.py
│   │   ├── ducking.py
│   │   ├── silence.py
│   │   └── waveform.py
│   │
│   └── ai/
│       ├── bridge.py
│       ├── providers.py
│       ├── router.py
│       ├── video_generation.py
│       └── image_generation.py
│
├── copilot/
│   ├── context.py
│   ├── planner.py
│   ├── tools.py
│   ├── router.py
│   ├── executor.py
│   ├── observer.py
│   ├── recovery.py
│   └── memory.py
│
├── render/
│   ├── timeline_compiler.py
│   ├── render_plan.py
│   ├── render_graph.py
│   ├── compositor.py
│   └── exporter.py
│
├── api/
│   └── server.py
│
├── legacy/
│   ├── capcut_handoff.py
│   └── web_frontend/
│
├── config/
├── data/
├── logs/
├── tests/
└── packaging/
```

---

# 19. NOVA INTERFACE PRINCIPAL

Visual geral:

```text
┌───────────────────────────────────────────────────────────────┐
│ Pemara Video Studio                                          │
├──────────────┬───────────────────────────────┬────────────────┤
│              │                               │                │
│    MÍDIA     │           PLAYER              │   INSPECTOR    │
│              │                               │                │
│ Vídeos       │                               │ Propriedades   │
│ Fotos        │                               │ Texto          │
│ Áudio        │                               │ Cor            │
│ IA           │                               │ Áudio          │
│ HyperFrames  │                               │ Tracking       │
│ Assets       │                               │ IA             │
│              │                               │                │
├──────────────┴───────────────────────────────┴────────────────┤
│                                                               │
│                         TIMELINE                              │
│                                                               │
│ V4  ───── HyperFrames / gráficos ─────────────────────────    │
│ V3  ───── Scene Text ─────────────────────────────────────    │
│ V2  ───── B-roll / overlays ──────────────────────────────    │
│ V1  ───── vídeo principal ────────────────────────────────    │
│ A2  ───── voz / SFX ──────────────────────────────────────    │
│ A1  ───── áudio original ────────────────────────────────     │
│                                                               │
├──────────────────────────────────────────────┬────────────────┤
│ Status / Jobs                                │ COPILOTO       │
└──────────────────────────────────────────────┴────────────────┘
```

---

# 20. JANELA NATIVA

Qt deverá fornecer:

```text
menu nativo
janela redimensionável
drag and drop
atalhos
file dialogs
progress dialogs
clipboard
notificações
multi-monitor
fullscreen
DPI scaling
```

Não simular janela desktop dentro de HTML.

---

# 21. TIMELINE NATIVA

A timeline deverá ser implementada em:

```text
QML / Qt Quick
```

Não DOM.

Não Canvas HTML.

Não browser.

A timeline deverá suportar:

```text
tracks
clips
drag/drop
trim
split
move
snap
zoom
playhead
waveform
thumbnails
selection
multi-select
ripple
lock
mute
solo
undo
redo
```

---

# 22. MODELO DA TIMELINE

Tracks:

```text
video
audio
voice
music
sfx
text
scene_text
hyperframes
```

Cada clip deve possuir:

```text
clipId
assetId
trackId
timelineStart
duration
sourceStart
sourceEnd
speed
volume
opacity
transform
effects
metadata
```

---

# 23. PREVIEW PRECISA SER REFEITO

Hoje o preview principal é criado como job de render e depois servido como MP4.

Isso pode permanecer como:

```text
Accurate Preview
```

Mas não deve ser o player principal.

---

# 24. NOVO PLAYER

Implementar:

```text
libmpv
+
Qt
```

Responsável por:

```text
play
pause
seek
scrub
loop
frame forward
frame backward
volume
audio track
preview proxy
```

Fluxo:

```text
QML PLAYER
   ↓
MPV BRIDGE
   ↓
LIBMPV
   ↓
QT VIDEO SURFACE
```

---

# 25. DOIS TIPOS DE PREVIEW

## Preview imediato

```text
proxy
+
player
+
efeitos aproximados
```

Usado enquanto edita.

## Preview preciso

```text
render trecho
```

Usado quando o usuário pede:

```text
"mostrar exatamente como ficará"
```

---

# 26. PROXY SYSTEM

Ao importar:

```text
video_original_4k.mp4
```

gerar opcionalmente:

```text
proxy_720p.mp4
```

Durante edição:

```text
proxy
```

Durante export:

```text
original
```

---

# 27. CACHE DE THUMBNAILS

Criar:

```text
cache/thumbnails/
```

Nunca recalcular thumbnails continuamente.

---

# 28. CACHE DE WAVEFORM

Criar:

```text
cache/waveforms/
```

Formato preferencial:

```text
dados binários / JSON compacto
```

Não recalcular waveform sempre que abrir projeto.

---

# 29. PROJECT ENGINE

O projeto deve ser a fonte absoluta da timeline.

Formato:

```text
project.pvs
```

Internamente pode continuar JSON inicialmente.

Exemplo:

```json
{
  "projectId": "...",
  "name": "Aula GPU",
  "revision": 18,
  "settings": {},
  "assets": [],
  "tracks": [],
  "clips": [],
  "hyperframes": [],
  "sceneText": [],
  "jobs": []
}
```

---

# 30. NUNCA EDITAR O ORIGINAL

O editor será não destrutivo.

Original:

```text
media/video1.mp4
```

continua intacto.

As alterações existem apenas no projeto.

---

# 31. UNDO / REDO

A infraestrutura de restore já existe no core.

Existe endpoint atual para restaurar snapshots e desfazer/refazer.

Na versão desktop:

```text
CTRL + Z
CTRL + SHIFT + Z
```

devem chamar diretamente o core.

---

# 32. ACTION STACK

Formalizar:

```text
Command
```

Cada modificação deve ser uma ação.

Exemplo:

```text
SplitClipCommand
MoveClipCommand
DeleteClipCommand
ChangeVolumeCommand
AddTextCommand
CreateHyperFrameCommand
TrackSceneTextCommand
```

---

# 33. COPILOTO

O Copiloto será parte estrutural do editor.

Não apenas chat.

Fluxo:

```text
USUÁRIO
   ↓
COPILOTO
   ↓
CONTEXT MANAGER
   ↓
PLANNER
   ↓
TOOL ROUTER
   ↓
TOOLS
   ↓
EDITOR CORE
```

---

# 34. CONTEXTO DO COPILOTO

Sempre enviar:

```text
projeto atual
revisão
playhead
clip selecionado
track selecionada
assets disponíveis
transcrição
jobs ativos
estado do preview
```

Exemplo:

```text
Project: Aula GPU
Playhead: 00:04:31.244
Selected clip: video_23
Selected track: V1
Transcript available: yes
```

---

# 35. FERRAMENTAS ATUAIS DO COPILOTO

Hoje já existem ações como:

```text
rename_project
trim_clip
move_clip
set_volume
delete_clip
add_text
split_clip
set_speed
add_transition
set_effect
clear_effects
reorder_clip
```



Essas ações permanecem.

---

# 36. NOVA ORGANIZAÇÃO DAS TOOLS

Migrar gradualmente para namespaces.

```text
project.*
timeline.*
media.*
audio.*
caption.*
hyperframes.*
scene_text.*
ai.*
render.*
```

---

# 37. TOOLS DE PROJECT

```text
project.create
project.open
project.save
project.rename
project.close
project.autosave
```

---

# 38. TOOLS DE TIMELINE

```text
timeline.add_clip
timeline.remove_clip
timeline.split_clip
timeline.trim_clip
timeline.move_clip
timeline.reorder_clip
timeline.set_speed
timeline.set_volume
timeline.add_transition
timeline.remove_transition
timeline.add_effect
timeline.remove_effect
```

---

# 39. TOOLS DE MEDIA

```text
media.import
media.inspect
media.create_proxy
media.extract_audio
media.convert
media.trim
media.join
```

---

# 40. TOOLS DE AUDIO

```text
audio.normalize
audio.denoise
audio.compress
audio.equalize
audio.duck
audio.detect_silence
audio.remove_silence
audio.extract_voice
```

---

# 41. TOOLS DE TRANSCRIÇÃO

```text
caption.transcribe
caption.create
caption.edit
caption.find_phrase
caption.create_chapters
```

---

# 42. TOOLS HYPERFRAMES

```text
hyperframes.create_title
hyperframes.create_card
hyperframes.create_chart
hyperframes.create_table
hyperframes.create_comparison
hyperframes.create_diagram
hyperframes.create_callout
hyperframes.create_intro
hyperframes.create_outro
hyperframes.create_custom

hyperframes.preview
hyperframes.update
hyperframes.render
```

---

# 43. TOOLS SCENE TEXT

```text
scene_text.create
scene_text.track_object
scene_text.track_surface
scene_text.track_camera
scene_text.set_occlusion
scene_text.set_perspective
scene_text.set_lighting
scene_text.set_depth
scene_text.create_callout
```

---

# 44. TOOLS IA GENERATIVA

```text
ai.generate_video
ai.extend_video
ai.image_to_video
ai.remove_background
ai.upscale
ai.interpolate
ai.restore
```

---

# 45. TOOLS DE RENDER

```text
render.preview_region
render.export
render.cancel
render.open_output
render.reveal_output
```

---

# 46. COPILOTO NÃO USA MOUSE

Regra arquitetural:

O agente não deve:

```text
clicar em botões
mover mouse
procurar coordenada
```

Ele chama funções internas.

Exemplo:

Errado:

```text
"clique no botão de cortar"
```

Correto:

```text
timeline.split_clip()
```

---

# 47. NÍVEIS DE AUTONOMIA

Criar:

```text
ASSISTIDO
AUTOMÁTICO
AUTÔNOMO
```

---

# 48. ASSISTIDO

Copiloto propõe.

Exemplo:

```text
Encontrei 14 pausas longas.
Isso removerá 01:48.

[APLICAR]
[REVISAR]
```

---

# 49. AUTOMÁTICO

Pode executar ações:

```text
reversíveis
não destrutivas
```

automaticamente.

---

# 50. AUTÔNOMO

Pedido:

```text
"edite minha aula inteira"
```

Copiloto cria:

```text
Task
```

composta por várias ações.

---

# 51. TASK GROUP

Quando o Copiloto executar 20 operações:

```text
AI TASK #51
```

essas operações devem formar um grupo.

Um único:

```text
CTRL+Z
```

desfaz a tarefa inteira.

---

# 52. HYPERFRAMES

Remotion deixa de fazer parte do núcleo.

Usar:

```text
HyperFrames
```

como motor padrão de motion graphics programático.

---

# 53. INTERFACE CONTINUA NATIVA

HyperFrames pode utilizar internamente tecnologias web.

Mas isso não significa voltar ao browser.

Arquitetura:

```text
PVS DESKTOP
    ↓
HYPERFRAMES BRIDGE
    ↓
HEADLESS RUNTIME
    ↓
RENDER
```

Nenhuma janela do Chromium aparece para o usuário.

---

# 54. HYPERFRAMES ENGINE

Estrutura:

```text
engines/hyperframes/

├── bridge.py
├── runtime.py
├── validator.py
├── sandbox.py
├── preview.py
├── renderer.py

├── templates/
│   ├── titles/
│   ├── cards/
│   ├── charts/
│   ├── comparisons/
│   ├── diagrams/
│   ├── education/
│   └── callouts/

├── generated/
└── assets/
```

---

# 55. HYPERFRAMES COMO ASSET EDITÁVEL

Não salvar somente:

```text
card_render.mp4
```

Salvar:

```json
{
  "type": "hyperframes",
  "template": "technical_card",
  "parameters": {
    "title": "RTX 5090",
    "vram": "32 GB"
  }
}
```

Assim pode ser reeditado.

---

# 56. TEMPLATE MODE

Modo padrão.

```text
template
+
dados
```

Exemplo:

```text
technical_card
```

---

# 57. CREATIVE MODE

Somente quando template não resolver.

O Copiloto gera composição customizada.

Ela precisa passar por:

```text
sandbox
validation
preview
```

antes de entrar na timeline.

---

# 58. SCENE TEXT ENGINE

Separado de HyperFrames.

HyperFrames:

```text
motion graphics
```

Scene Text:

```text
elementos integrados ao espaço da filmagem
```

---

# 59. TIPOS DE SCENE TEXT

```text
Surface Text
Object Label
Spatial Text
Callout
Tracked Card
Screen Replacement
```

---

# 60. EXEMPLO

Videoaula mostrando uma GPU.

Usuário:

```text
"coloca VRAM apontando para os chips"
```

Sistema:

```text
detecta objeto
↓
tracking
↓
callout
↓
perspectiva
↓
oclusão
↓
motion blur
↓
composição
```

---

# 61. PIPELINE DO SCENE TEXT

```text
VIDEO
 ↓
TRACKING
 ↓
SEGMENTATION
 ↓
DEPTH
 ↓
PERSPECTIVE
 ↓
LIGHT MATCH
 ↓
OCCLUSION
 ↓
TEXT/GRAPHIC
 ↓
COMPOSITOR
```

---

# 62. HYPERFRAMES + SCENE TEXT

Exemplo:

```text
HyperFrames
    ↓
gráfico animado
    ↓
Scene Text
    ↓
gráfico preso em monitor dentro da cena
```

---

# 63. TEXTO DETERMINÍSTICO

Regra:

```text
NUNCA usar modelo generativo para escrever texto importante.
```

Texto técnico deve ser renderizado por:

```text
Qt
FFmpeg
HyperFrames
SVG
Canvas
```

IA pode decidir:

```text
posição
estilo
momento
integração
```

mas não inventar letras.

---

# 64. AUDIO ENGINE

Evoluir o atual para:

```text
denoise
normalize
compressor
limiter
EQ
de-esser
ducking
silence detection
voice isolation
music separation
```

---

# 65. WHISPER

O atual sistema de provisionamento já instala Faster Whisper e modelos quando necessário.

Manter isso.

---

# 66. TRANSCRIÇÃO COMO BASE DO COPILOTO

O Copiloto deverá conseguir:

```text
"vai para onde eu falo de VRAM"
```

Ele pesquisa na transcrição.

---

# 67. JOB MANAGER

Toda tarefa pesada:

```text
render
proxy
transcrição
HyperFrames
tracking
IA
audio processing
```

vira job.

Estados:

```text
queued
running
completed
failed
canceled
```

---

# 68. JOB PANEL

Interface:

```text
TAREFAS

✓ Proxy vídeo 1
████████░░ 81% Transcrição
██████░░░░ 62% Render HyperFrame
○ Upscale aguardando
```

---

# 69. NÃO TRAVAR INTERFACE

Nunca executar tarefa pesada diretamente na thread do Qt.

Usar:

```text
worker threads
processes
job queue
signals
```

---

# 70. CONFIGURAÇÕES

Tela:

```text
Configurações

Geral
Vídeo
Áudio
IA
Modelos
Armazenamento
Hardware
HyperFrames
Avançado
```

---

# 71. CONFIGURAÇÕES DE VÍDEO

```text
Encoder padrão
NVENC

Preview
720p

Export
1080p

FPS
30
```

---

# 72. CONFIGURAÇÕES DE IA

```text
Modo
Local

Servidor
Ollama

Modelo
Qwen ...

Autonomia do Copiloto
Assistido
```

---

# 73. CONFIGURAÇÕES DE ARMAZENAMENTO

Separar:

```text
Projects
Models
Cache
Exports
Temp
```

Exemplo:

```text
D:\PVS\Projects
D:\PVS\Models
E:\PVS\Cache
D:\PVS\Exports
```

---

# 74. MODEL MANAGER

Criar no futuro:

```text
Modelos

H3             instalado
LTX            instalado
Wan            instalado
Whisper        instalado
LLM            instalado
Depth          instalado
Segmentation   instalado
```

Mostrar:

```text
tamanho
localização
VRAM
status
```

---

# 75. RENDER ENGINE

O render nunca deve depender da tela.

Fluxo:

```text
PROJECT
 ↓
TIMELINE COMPILER
 ↓
RENDER PLAN
 ↓
RENDER GRAPH
 ↓
COMPOSITOR
 ↓
FFMPEG
 ↓
NVENC
 ↓
MP4
```

---

# 76. TIMELINE COMPILER

Adicionar formalmente.

Ele transforma:

```text
timeline visual
```

em:

```text
RenderPlan
```

---

# 77. RENDER PLAN

Exemplo:

```json
{
  "duration": 620.4,
  "videoTracks": [],
  "audioTracks": [],
  "hyperframes": [],
  "sceneText": [],
  "effects": []
}
```

---

# 78. NUNCA CHAMAR FFMPEG DIRETO DA UI

Regra absoluta:

```text
QML
```

não monta filtergraph.

QML chama:

```text
RenderEngine
```

---

# 79. EXPORTAÇÃO

Interface:

```text
EXPORTAR

Formato:
MP4

Resolução:
1920 x 1080

FPS:
30

Qualidade:
Alta

Encoder:
NVIDIA NVENC

Destino:
D:\Videos\aula-final.mp4

[EXPORTAR]
```

---

# 80. EXPORTAÇÃO PRECISA MOSTRAR PROGRESSO REAL

Seu FFmpeg atual já suporta progresso.

Reutilizar.

---

# 81. DIAGNÓSTICO DE EXPORTAÇÃO

Criar opção:

```text
Configurações
→ Diagnóstico
→ Testar exportação
```

Gera automaticamente:

```text
vídeo
texto
áudio
transição
```

e tenta exportar.

---

# 82. RESULTADO

```text
FFmpeg        OK
FFprobe       OK
NVENC         OK
AAC           OK
Timeline      OK
Arquivo       OK
```

---

# 83. AUTOSAVE

Adicionar desktop timer:

```text
30 segundos
```

Salvar somente se houver alteração.

---

# 84. RECOVERY

Se fechar de forma incorreta:

```text
Encontramos uma versão recuperável.

[RECUPERAR]
[IGNORAR]
```

---

# 85. CRASH HANDLING

Criar:

```text
logs/pvs.log
logs/render.log
logs/copilot.log
```

Nenhum erro deve simplesmente fechar o aplicativo.

---

# 86. MODO DESENVOLVEDOR

Esconder informações técnicas de usuários normais.

Configuração:

```text
Modo Desenvolvedor
```

Quando ativo mostra:

```text
FFmpeg command
logs
model response
RenderPlan
tool calls
jobs
```

---

# 87. PRIMEIRO MARCO DA MIGRAÇÃO

Antes de adicionar funções novas:

criar uma janela Qt funcionando.

Ela deve:

```text
abrir
listar projetos
criar projeto
abrir projeto
importar mídia
salvar
```

---

# 88. FASE 1 — BOOTSTRAP DESKTOP

Criar:

```text
app/main.py
desktop/
```

Instalar:

```text
PySide6
```

Primeira tela:

```text
Pemara Video Studio
```

Sem FastAPI.

---

# 89. FASE 2 — LIGAR O CORE

Instanciar diretamente:

```text
PemaraEditorSuite
```

dentro da aplicação.

Não HTTP.

---

# 90. FASE 3 — PROJECT PANEL

Implementar:

```text
novo projeto
abrir projeto
renomear
excluir
```

---

# 91. FASE 4 — MEDIA BIN

Implementar:

```text
importar vídeo
importar áudio
importar foto
drag/drop
```

---

# 92. FASE 5 — PLAYER

Integrar:

```text
libmpv
```

Primeiro reproduzir mídia simples.

Depois timeline.

---

# 93. FASE 6 — TIMELINE QML

Criar:

```text
track
clip
playhead
zoom
select
drag
```

---

# 94. FASE 7 — EDIÇÃO BÁSICA

Implementar:

```text
split
trim
move
delete
volume
speed
```

usando o core existente.

---

# 95. FASE 8 — UNDO / REDO

Conectar:

```text
Ctrl+Z
Ctrl+Shift+Z
```

---

# 96. FASE 9 — EXPORT

Usar render existente.

Objetivo:

```text
timeline desktop
→ exporta MP4
```

Esse é o primeiro grande checkpoint.

---

# 97. PRIMEIRO CHECKPOINT OBRIGATÓRIO

Não continuar enquanto isto não funcionar perfeitamente:

```text
IMPORTAR
↓
COLOCAR NA TIMELINE
↓
CORTAR
↓
MOVER
↓
SALVAR
↓
FECHAR
↓
ABRIR
↓
EXPORTAR
```

---

# 98. FASE 10 — JOBS NATIVOS

Criar painel de jobs Qt.

---

# 99. FASE 11 — COPILOTO

Conectar `ai_bridge.py` diretamente ao painel do Copiloto.

---

# 100. FASE 12 — WHISPER

Transcrição integrada.

---

# 101. FASE 13 — AUDIO ENGINE

Melhorias de áudio.

---

# 102. FASE 14 — HYPERFRAMES

Adicionar primeiro:

```text
title
technical card
chart
comparison
callout
```

---

# 103. FASE 15 — HYPERFRAMES CREATIVE MODE

Permitir código gerado pelo agente em sandbox.

---

# 104. FASE 16 — SCENE TEXT

Começar por:

```text
planar tracking
object tracking
callout
```

Depois:

```text
depth
occlusion
lighting
```

---

# 105. FASE 17 — AI BRIDGE DE VÍDEO

Integrar motores:

```text
H3
LTX
Wan
ComfyUI
```

sem misturar esses motores ao editor core.

---

# 106. FASE 18 — COPILOTO AUTÔNOMO

Exemplo:

```text
"edite esta aula"
```

Copiloto:

```text
transcreve
analisa
corta
melhora áudio
cria gráficos
cria Scene Text
gera preview
```

---

# 107. FASTAPI NO FINAL

Depois de toda a interface desktop estar pronta:

FastAPI permanece como:

```text
PVS Automation API
```

Pode ser usado pelo:

```text
MCP
Codex
outros agentes
scripts
```

---

# 108. MCP

Criar futuramente servidor MCP sobre as MESMAS tools internas.

Não criar lógica paralela.

Fluxo:

```text
Codex
 ↓
MCP
 ↓
PVS Tool Router
 ↓
Editor Core
```

---

# 109. LOCAL COPILOT E MCP USAM AS MESMAS FERRAMENTAS

Importante:

```text
UI
Copilot
MCP
```

todos controlam o mesmo:

```text
Editor Core
```

Não três implementações diferentes.

---

# 110. ARQUITETURA DEFINITIVA

```text
                      PEMARA VIDEO STUDIO
                              │
                              ▼
                       Qt / QML Desktop
                              │
                    ┌─────────┴─────────┐
                    │                   │
                    ▼                   ▼
                User UI          Local Copilot
                    │                   │
                    └─────────┬─────────┘
                              │
                              ▼
                         TOOL ROUTER
                              │
                              ▼
                         EDITOR CORE
                              │
      ┌─────────────┬─────────┼─────────┬──────────────┐
      │             │         │         │              │
      ▼             ▼         ▼         ▼              ▼

 Timeline        Player    HyperFrames Audio       Scene Text
 Engine          Engine      Engine    Engine        Engine

      │             │         │         │              │
      └─────────────┴─────────┼─────────┴──────────────┘
                              │
                              ▼
                           AI Bridge
                              │
              ┌───────────────┼─────────────────┐
              │               │                 │
              ▼               ▼                 ▼
             H3              LTX               WAN
                              │
                              ▼
                         ComfyUI/PME
                              │
                              ▼
                       Timeline Compiler
                              │
                              ▼
                         Render Graph
                              │
                              ▼
                           FFmpeg
                              │
                              ▼
                            NVENC
                              │
                              ▼
                         FINAL VIDEO
```

---

# 111. O QUE O AGENTE DEVE FAZER AGORA

A primeira ordem para o agente deverá ser:

> Suspender o desenvolvimento do frontend web como interface principal. Preservar todo o backend/editor_core atual. Criar uma aplicação desktop em PySide6 + Qt Quick/QML. A aplicação deve instanciar `PemaraEditorSuite` diretamente, sem HTTP. Migrar primeiro projetos, assets e timeline para a interface nativa. Manter `server.py` somente como API opcional e futura interface MCP.

---

# 112. SEGUNDA ORDEM

> Criar `desktop/controllers` como camada entre QML e EditorSuite. QML nunca deve importar módulos do backend diretamente. Controllers Qt expõem slots, properties e signals para a interface.

---

# 113. TERCEIRA ORDEM

> Criar uma timeline QML acelerada por GPU. Ela deve consumir um TimelineModel Qt derivado do estado do projeto atual. Implementar seleção, playhead, drag, move, trim e split sem duplicar regras do core.

---

# 114. QUARTA ORDEM

> Substituir o preview baseado apenas em MP4 renderizado por um player nativo integrado com libmpv. Manter o render-preview existente apenas como modo de prévia precisa.

---

# 115. QUINTA ORDEM

> Garantir que a timeline criada na interface desktop consiga ser exportada pelo pipeline existente. Nenhuma nova função avançada deve ser implementada antes de importar, editar, salvar, reabrir e exportar funcionar ponta a ponta.

---

# 116. SEXTA ORDEM

> Migrar o painel do Copiloto para Qt. Reaproveitar `ai_bridge.py` e `providers.py`. O Copiloto não deve controlar a interface graficamente; deve emitir ações estruturadas para o Editor Core.

---

# 117. SÉTIMA ORDEM

> Integrar HyperFrames como engine headless de motion graphics. Não utilizar HyperFrames como interface do editor. Ele deve apenas produzir composições e frames que o compositor utiliza.

---

# 118. OITAVA ORDEM

> Criar Scene Text Engine separado do HyperFrames, inicialmente com tracking planar e tracking de objetos, depois profundidade, segmentação e oclusão.

---

# 119. NONA ORDEM

> Integrar os motores generativos através de um AI Bridge. H3, LTX, Wan e ComfyUI nunca devem ser chamados diretamente pelo QML.

---

# 120. REGRA DE DEPENDÊNCIA

Correto:

```text
QML
 ↓
Controller
 ↓
Tool/Core
 ↓
Engine
```

Errado:

```text
QML
 ↓
FFmpeg
```

Errado:

```text
QML
 ↓
ComfyUI
```

Errado:

```text
Copilot
 ↓
mouse click
```

---

# 121. REGRA DE INTERFACE

Nenhuma nova função central deve depender de navegador.

Permitido internamente:

```text
headless Chromium
```

somente se uma engine como HyperFrames precisar.

Não permitido como interface principal:

```text
browser window
localhost page
HTML editor
```

---

# 122. REGRA DE RESPONSABILIDADE

```text
Qt/QML
= interface

Editor Core
= estado e edição

Copilot
= planejamento

HyperFrames
= motion graphics

Scene Text
= integração espacial

AI Bridge
= motores generativos

FFmpeg
= processamento/render

libmpv
= playback
```

---

# 123. RESULTADO ESPERADO

Abrir:

```text
Pemara Video Studio.exe
```

Importar:

```text
Aula.mp4
```

Arrastar para timeline.

Editar manualmente.

Ou escrever:

```text
"Corte essa pausa."
```

Copiloto edita.

Depois:

```text
"Quando eu falar da placa, coloca VRAM apontando para os chips."
```

Scene Text entra.

Depois:

```text
"Quando eu comparar as placas, cria um gráfico."
```

HyperFrames entra.

Depois:

```text
"Melhora minha voz nesse trecho."
```

Audio Engine entra.

Depois:

```text
"Exporta em 1080p."
```

Render Engine executa.

Resultado:

```text
Aula_Final.mp4
```

Sem abrir navegador em nenhum momento.

---

# 124. PRIMEIRA META REAL DO NOVO DESENVOLVIMENTO

A primeira versão desktop deve fazer somente:

```text
✓ abrir como .exe
✓ criar projeto
✓ importar vídeo
✓ mostrar vídeo
✓ colocar vídeo na timeline
✓ reproduzir
✓ cortar
✓ mover
✓ deletar
✓ controlar áudio
✓ salvar projeto
✓ fechar projeto
✓ abrir projeto novamente
✓ exportar MP4
```

Quando isso estiver 100% estável:

```text
Copiloto
→ Whisper
→ HyperFrames
→ Scene Text
→ IA generativa
```

---

# DECISÃO FINAL

O projeto deixa de ser:

```text
Frontend web local
+
FastAPI
+
Backend
```

e passa a ser:

```text
APLICAÇÃO DESKTOP NATIVA
+
EDITOR CORE LOCAL
+
COPILOTO LOCAL
+
HYPERFRAMES
+
SCENE TEXT
+
AI ENGINES
+
FFMPEG
```

O backend atual não será descartado.

Ele será transformado no **núcleo interno do aplicativo desktop**.

A prioridade agora é construir a camada desktop nativa sobre o que já funciona e parar de investir no navegador como interface principal.