Entendi. Então muda o objetivo: não é mais “pegar cinco ideias boas do Premiere”. É transformar o PVS em um NLE profissional completo, cobrindo praticamente todo o conjunto funcional do Premiere atual e acrescentando as coisas que já planejamos — Copiloto local, HyperFrames, Scene Text e motores H3/LTX/Wan.

Vou tomar como referência funcional o Adobe Premiere desktop 26.5, de setembro de 2026. Nessa versão, a Adobe já reúne edição tradicional, multicâmera, edição por texto, Media Intelligence, máscaras com IA, gerenciamento avançado de cores, mais de 100 efeitos/transições, áudio profissional e geração de vídeo/SFX diretamente na timeline.

A ideia não deve ser copiar código, visual, nomes proprietários ou serviços Adobe. É atingir paridade de capacidade.

PVS PROFESSIONAL — PLANO COMPLETO
1. Arquitetura definitiva
                    PEMARA VIDEO STUDIO
                           Desktop
                              │
                       Qt 6 / QML
                              │
                    ┌─────────┴─────────┐
                    │                   │
                 USUÁRIO            COPILOTO
                    │                   │
                    └─────────┬─────────┘
                              │
                         TOOL ROUTER
                              │
                         EDITOR CORE
                              │
 ┌────────────┬────────────┬──┼─────────────┬──────────────┐
 │            │            │  │             │              │
 ▼            ▼            ▼  ▼             ▼              ▼
Media      Timeline      Player Audio       Color       Graphics
Engine      Engine       Engine Engine      Engine        Engine
 │            │            │      │            │             │
 └────────────┴────────────┴──────┴────────────┴─────────────┤
                                                            │
          ┌─────────────────────────────────────────────────┤
          │                    │             │               │
          ▼                    ▼             ▼               ▼
     HyperFrames          Scene Text       AI Video      Transcription
                                                    H3/LTX/Wan
          │                    │             │               │
          └────────────────────┴─────────────┴───────────────┘
                                   │
                              COMPOSITOR
                                   │
                           TIMELINE COMPILER
                                   │
                              RENDER GRAPH
                                   │
                            FFmpeg / NVENC
                                   │
                              FINAL VIDEO
2. Projeto, biblioteca e gerenciamento de mídia

O PVS precisa deixar de pensar somente em “arquivo importado” e ganhar gerenciamento de mídia de NLE.

Implementar
Recurso	PVS
Projetos	completo
Sequências	completo
Múltiplas sequências por projeto	sim
Bins/pastas	sim
Smart bins	sim
Labels	sim
Ratings	sim
Favoritos	sim
Metadata	sim
Custom metadata	sim
Offline media	sim
Relink	sim
Consolidate project	sim
Collect media	sim
Duplicate detection	sim
Missing-media manager	sim
Cache manager	sim
Thumbnail cache	sim
Waveform cache	sim
Proxy manager	sim
Interpret footage	sim
Frame rate override	sim
Pixel aspect	sim
Field order	sim
Timecode	sim
Reel/tape metadata	sim
3. Importação profissional

Além de:

MP4
MOV
MKV
WebM

expandir o Media Engine para famílias profissionais:

H.264
H.265 / HEVC
AV1
VP9

ProRes
ProRes RAW
DNxHD
DNxHR

XAVC
XAVC-I
XAVC-L
XOCN

MXF
MOV
MPEG-TS

image sequences
PNG
JPEG
TIFF
EXR
DPX

O Premiere 26.5 ampliou inclusive suporte a Sony FX5/XAVC/XOCN, áudio Hi-Res de 32-bit float e ProRes RAW, portanto vale desenhar o importer de forma extensível e não como uma lista fixa de MP4s.

4. Proxy profissional

Não apenas “gerar 720p”.

Criar um verdadeiro:

Proxy Manager

com:

Create Proxy
Attach Proxy
Reconnect Full Resolution
Detach Proxy
Toggle Proxy
Proxy Presets
Background Generation
Automatic Proxy

O usuário deve poder alternar:

[ ORIGINAL ] ↔ [ PROXY ]

sem alterar a edição.

5. Media Intelligence

Essa entra inteira.

O Premiere atual consegue pesquisar conteúdo usando linguagem natural, diálogos, sons e similaridade visual.

No PVS:

MEDIA INTELLIGENCE ENGINE
│
├── transcript index
├── visual embeddings
├── audio embeddings
├── OCR
├── object detection
├── face clustering
├── shot detection
└── metadata index

Pesquisas:

"placa branca sobre uma mesa"
"quando eu falo DDR5"
"barulho de porta"
"clipes parecidos com este"
6. Source Monitor

Criar Source Monitor verdadeiro.

Usuário abre um asset antes de mandar para timeline.

Controles:

In
Out
Insert
Overwrite
Audio only
Video only
Match Frame
Go To In
Go To Out
Clear In/Out

Visual:

SOURCE                    PROGRAM

┌──────────────┐          ┌──────────────┐
│              │          │              │
│ original     │          │ timeline     │
│              │          │              │
└──────────────┘          └──────────────┘
7. Program Monitor

Além do player atual:

safe margins
guides
rulers
overlays
comparison view
multi-camera view
transparency grid
frame rulers
zoom
fit
100%
200%
8. Timeline profissional

Essa é uma mudança enorme.

Precisamos chegar a:

Unlimited Video Tracks
Unlimited Audio Tracks

ou limites suficientemente altos.

Clipes precisam suportar:

linked audio/video
unlink
group
ungroup
sync lock
track lock
track targeting
source patching
mute
solo
visibility
9. Ferramentas clássicas de edição

Implementar conjunto completo:

Tool	Função
Selection	selecionar
Track Select Forward	selecionar adiante
Track Select Backward	selecionar atrás
Ripple Edit	trim alterando sequência
Rolling Edit	move ponto entre 2 clips
Rate Stretch	muda duração/velocidade
Razor	corte
Slip	muda conteúdo interno
Slide	desloca clip entre vizinhos
Pen	keyframes
Hand	navegação
Zoom	zoom timeline

O Premiere continua tratando ripple, roll, slip e slide como ferramentas fundamentais de edição precisa.

10. Operações profissionais
Insert
Overwrite
Lift
Extract

Ripple Delete
Close Gap

Add Edit
Add Edit to All Tracks

Replace Edit
Match Frame
Reverse Match Frame

Duplicate

Copy
Paste
Paste Attributes
Remove Attributes
11. Snapping avançado
clip edges
playhead
markers
keyframes
sequence markers
audio beats
transcript words
12. Nested sequences

Obrigatório.

Exemplo:

MASTER
│
├── Intro
├── Aula 1
├── Aula 2
├── Demonstração
└── Encerramento

Cada bloco continua editável internamente.

Copiloto também precisa conseguir:

sequence.create()
sequence.nest()
sequence.open()
sequence.flatten()
13. Subsequências

Usuário seleciona:

clips 10–30

e:

Create subsequence
14. Adjustment Layers

Completo.

Adjustment Layer
────────────────────────────

Video A | Video B | Video C

Pode aplicar:

color
blur
LUT
grain
transform
vignette
effects

a todos os clips abaixo.

15. Compound/linked effects

Criar:

Effect Stack

por:

Clip
Track
Adjustment Layer
Sequence
Master
16. Keyframes

Qualquer parâmetro animável.

Position
Scale
Rotation
Anchor
Opacity

Volume
Pan

Blur
Color
Effects

Mask
Text
Graphics
17. Graph Editor

Não apenas losangos.

Criar editor de curvas:

Value Graph
Speed Graph

com:

Linear
Hold
Bezier
Auto Bezier
Continuous Bezier
Ease In
Ease Out
18. Time remapping

Completo:

Speed
Duration
Reverse
Freeze Frame
Frame Hold

Speed Ramp

Exemplo:

100% ────╲
          ╲ 30%
           ╲────────╱
                    ╲ 300%
19. Optical Flow

Três modos:

Frame Sampling
Frame Blending
Optical Flow

E depois:

AI Frame Interpolation

como modo adicional.

20. Multicam

Completo.

Multicam Source Sequence

Sincronização por:

timecode
audio
marker
in point
out point

Monitor:

CAM1 CAM2 CAM3 CAM4
CAM5 CAM6 CAM7 CAM8

       PROGRAM

Corte ao vivo por teclado.

Premiere suporta reprodução de várias câmeras simultaneamente e troca ao vivo durante playback.

21. Scene Edit Detection

Um MP4 já pronto:

████████████████████

vira automaticamente:

███|████|██|███████

Opções:

Add Cuts
Create Subclips
Add Markers
22. Markers

Tipos:

Sequence Marker
Clip Marker
Chapter
Comment
Todo
AI Suggestion
Sync

Com:

name
description
color
duration
URL/metadata
23. Transcription Engine

Whisper local passa a alimentar:

Transcript Panel

Recursos:

speaker detection
word timing
search
replace
speaker rename
confidence
language
24. Text-Based Editing

Implementar a lógica inteira.

O Premiere permite construir e alterar cortes diretamente pela transcrição, removendo pausas, palavras de preenchimento e trechos simplesmente manipulando texto.

No PVS:

"isso não ficou bom"

seleciona frase.

Delete:

remove clip region
+
ripple
25. Paper Edit

Premiere 26.5 introduziu criação de sequência selecionando linhas da transcrição.

Implementar no PVS:

TRANSCRIPT
   ↓
SELECT LINES
   ↓
CREATE SEQUENCE
26. Filler word detection

Detectar:

é...
ahn...
hum...
tipo...
né...

Permitir:

Review
Remove one
Remove all
27. Silence removal

Configuração:

minimum silence
padding before
padding after
28. Captions

Sistema completo:

Auto captions
Manual captions
SRT
VTT
ASS
CEA-608
CEA-708
29. Tradução automática

Premiere oferece tradução automática de legendas para múltiplos idiomas.

PVS:

Português
↓
English
Spanish
French
German
Italian
Japanese
...

Preferencialmente:

LLM local

ou backend externo opcional.

30. Graphics Engine

Aqui HyperFrames entra forte.

Sistema gráfico:

Text
Shapes
Images
SVG
Icons
Gradients
Backgrounds
Strokes
Shadows
Masks
31. Align / Distribute
left
center
right
top
middle
bottom

distribute horizontal
distribute vertical
32. Responsive Graphics

Premiere adapta gráficos e títulos a mudanças de enquadramento/proporção.

PVS:

16:9
9:16
1:1
4:5

e layout responde automaticamente.

33. Motion Graphics Templates

No PVS:

HyperFrames Templates

equivalente funcional ao conceito de motion-graphics template.

Templates:

title
lower third
chart
table
callout
comparison
intro
outro
education
social
34. HyperFrames Custom Mode

Copiloto pode gerar:

HTML
CSS
SVG
Canvas
GSAP
Three.js

em sandbox.

35. Scene Text

Aqui o PVS vai além do Premiere.

Surface Text
Object Text
Tracked Card
Spatial Text
Callout
Screen replacement
36. Object Mask

Premiere 26.x introduziu máscara de objeto com IA, incluindo tracking e refinamento de bordas.

PVS:

hover/select object
↓
mask
↓
track

A máscara pode alimentar:

blur
color
background removal
Scene Text
VFX
HyperFrames
37. Máscaras manuais
Rectangle
Ellipse
Pen
Freehand

Com:

feather
expansion
opacity
invert
tracking
rounded corners
38. Mask tracking
forward
backward
frame-by-frame
39. Rotoscoping

Modo:

AI segmentation
+
manual refinement
40. Chroma Key

Implementação completa:

Green Screen
Blue Screen
Custom Key

Controles:

tolerance
spill suppression
edge
feather
matte view

O Premiere oferece substituição de fundo/keying integrado ao fluxo de efeitos.

41. Track Matte
Alpha Matte
Luma Matte
42. Blend Modes

Conjunto compatível com operações padrão:

Normal
Multiply
Screen
Overlay
Add
Subtract
Difference
Lighten
Darken
Color Dodge
Color Burn
Soft Light
Hard Light
43. Effects Engine

Criar plugin/registry.

Categorias:

Blur
Sharpen
Noise
Distort
Stylize
Generate
Transform
Keying
Color
Perspective
Time
VR
Utility

O Premiere atual anuncia mais de 100 efeitos e transições GPU-accelerated.

Não precisamos copiar implementações Adobe; precisamos de equivalente funcional.

44. Transitions

Categorias:

Dissolve
Wipe
Slide
Push
Zoom
Spin
Blur
Light Leak
Film
Glitch
3D
Morph

Com:

duration
direction
alignment
easing
custom parameters
45. Presets

Qualquer Effect Stack pode virar:

Preset

Inclusive compartilhável.

46. Color Engine

Não fazer meia solução.

Criar um verdadeiro:

PVS Color
47. Color Management

Suportar:

Rec.709
sRGB
DCI-P3
Display P3
Rec.2020
HLG
PQ/HDR10

Import:

LOG
RAW
wide gamut

Premiere possui gerenciamento de cor por mídia, sequência e display, incluindo normalização de RAW/LOG.

48. Tone Mapping
HDR → SDR
LOG → Rec709
Wide Gamut → SDR
49. Basic correction
Exposure
Contrast
Highlights
Shadows
Whites
Blacks
Temperature
Tint
Saturation
50. Curves
RGB Curve
Hue vs Hue
Hue vs Saturation
Hue vs Luma
Luma vs Saturation
Saturation vs Saturation
51. Color Wheels
Shadows
Midtones
Highlights

Com:

color
luma
balance
52. HSL secondary

Selecionar uma cor e modificar somente ela.

Hue
Saturation
Luminance
53. Vignette

Completa.

54. LUT
Input LUT
Creative LUT
Output LUT

Import/export .cube.

55. Color Match

Premiere possui Color Match auxiliado por IA entre takes.

PVS:

Reference clip
↓
Match Selected Clip
56. Scopes

Criar:

Waveform Luma
Waveform RGB
RGB Parade
Vectorscope YUV
Vectorscope HLS
Histogram
57. Comparison View
Reference frame
|
Current frame

Split horizontal/vertical.

58. Audio Tracks profissionais

Tipos:

Mono
Stereo
5.1
Adaptive

Depois:

7.1 / spatial

como extensão.

59. Audio Mixer

Criar:

Track Mixer
Clip Mixer

Cada channel strip:

gain
fader
pan
mute
solo
record
effects
sends
60. Audio Submix
Voice → Dialogue Bus
Music → Music Bus
SFX → Effects Bus
61. Audio effects

No mínimo:

Parametric EQ
Graphic EQ
Compressor
Multiband Compressor
Limiter
Noise Gate
Expander
De-esser
Reverb
Delay
Chorus
Flanger
Pitch Shift
High Pass
Low Pass
Notch
Normalize
Loudness

O Premiere oferece dezenas de efeitos profissionais de áudio e mixagem via channel strips/mixer.

62. Essential Audio

Classificação:

Dialogue
Music
SFX
Ambience

Pode ser automática com IA.

Premiere classifica esses tipos automaticamente e oferece controles específicos para cada categoria.

63. Enhance Speech

PVS:

AI Voice Enhancement

Local quando possível.

64. Noise removal

Separado de Enhance Speech.

65. Ducking

Exemplo:

voz começa
↓
música abaixa
↓
voz termina
↓
música retorna
66. Remix

Premiere pode alterar estruturalmente uma música para encaixá-la na duração necessária.

PVS:

Music Remix Engine
67. Beat Detection

Adicionar beats à timeline:

│
H3/LTX/Wan esquece isso estamos trabalhando num sistema isolado

bugou tudo e parou no item 67

Sim. Corrigindo o rumo:

H3/LTX/Wan estão fora.
Esse editor deve ser tratado como sistema isolado de edição desktop, sem depender do seu outro ecossistema generativo.
E como o plano anterior bugou no item 67, eu vou continuar a partir dali e fechar o restante sem misturar os dois projetos.

A partir daqui o escopo é: “pegar tudo que o Premiere tem de útil e transformar em especificação do PVS desktop”.

Continuação do plano — item 68 em diante
68. Máscaras avançadas

Implementar:

Rectangle Mask
Ellipse Mask
Pen Mask
Freeform Mask
Object Mask

Cada máscara deve suportar:

feather
expansion
opacity
invert
track forward
track backward
track both directions
edge refine
sharp edge
smooth edge

O Premiere atual tem máscaras de forma redesenhadas e mascaramento de objetos com IA e rastreamento.

69. Rastreamento de máscara

A máscara deve poder acompanhar:

posição
escala
rotação
perspectiva
objeto

Aplicável a:

blur
cor
exposição
texto
overlay
efeito
70. Object Mask

Ferramenta:

Selecionar objeto
↓
Detectar
↓
Criar máscara
↓
Track

Deve permitir:

pessoa
rosto
objeto
produto
carro
tela
móvel
71. Background replacement

Implementar:

chroma key
luma key
garbage matte
spill suppression
edge refinement
background replacement

O Premiere mantém suporte a substituição de fundo por chroma key.

72. Ultra Key equivalente

Controles:

Key Color
Pedestal
Tolerance
Shadow
Highlight
Transparency
Choke
Soften
Spill
Color Correction
73. Track Matte

Permitir que uma track seja usada como matte para outra.

Modos:

Alpha Matte
Alpha Inverted
Luma Matte
Luma Inverted
74. Blend Modes

Implementar os principais modos:

Normal
Dissolve

Darken
Multiply
Color Burn
Linear Burn

Lighten
Screen
Color Dodge
Linear Dodge

Overlay
Soft Light
Hard Light
Vivid Light
Linear Light

Difference
Exclusion

Hue
Saturation
Color
Luminosity
75. Opacity compositing

Cada clip:

opacity
blend mode
mask
keyframes
EFEITOS
76. Effects Browser

Criar painel:

Video Effects
Audio Effects
Transitions
Presets
Favorites
Custom

Busca instantânea.

77. Effect Stack

Cada clip deve possuir pilha ordenável:

Transform
↓
Crop
↓
Blur
↓
Lumetri
↓
Sharpen

O usuário pode:

reorder
enable/disable
copy
paste
save preset
78. Master Clip Effects

Permitir aplicar efeito no asset de origem para refletir em todas as instâncias.

79. Clip Effects

Aplicar somente a uma instância específica.

80. Track Effects

Aplicar efeito a uma track inteira.

81. Adjustment Layers

Criar clip especial:

Adjustment Layer

Tudo que estiver abaixo recebe os efeitos.

Obrigatório para:

color grade
LUT
blur
grain
vignette
global FX
82. Presets de efeito

Permitir salvar:

effect preset
animation preset
color preset
audio preset
83. Copy/Paste Attributes

Copiar somente atributos escolhidos:

Motion
Opacity
Time Remapping
Effects
Color
Audio
Volume
Transitions
84. Remove Attributes

Painel para remover efeitos em lote.

TRANSIÇÕES
85. Video Transitions

Implementar pelo menos:

Cross Dissolve
Dip to Black
Dip to White
Wipe
Push
Slide
Zoom
Iris
Page Peel
Morph
Shape Dissolve
3D Spin
Light Leak
Blur
Whip

A versão 26.3 do Premiere adicionou Shape Dissolve e a linha atual também inclui novas transições 3D.

86. Audio Transitions
Constant Gain
Constant Power
Exponential Fade
Custom Crossfade
87. Transition Inspector

Controles:

duration
alignment
start/end
direction
easing
border
softness
custom parameters
88. Default Transition

Atalho para aplicar transição padrão.

MOTION / TRANSFORM
89. Motion Controls

Todo clip precisa de:

Position X/Y
Scale X/Y
Uniform Scale
Rotation
Anchor Point
Opacity
Crop
90. Keyframes

Qualquer parâmetro animável deve aceitar keyframes.

Tipos:

Hold
Linear
Bezier
Auto Bezier
Continuous Bezier
Ease In
Ease Out
91. Keyframe Graph Editor

Criar:

Value Graph
Velocity Graph

Com alças Bezier.

92. Motion Path

Visualizar caminho do elemento no monitor.

93. Time Remapping

Permitir alterar velocidade dentro do mesmo clip.

Exemplo:

100%
↓
40%
↓
250%
↓
100%
94. Speed Ramp

Com handles de suavização.

95. Reverse

Reproduzir clip ao contrário.

96. Frame Hold

Congelar quadro.

97. Add Frame Hold Segment

Criar congelamento no meio do clip.

98. Optical Flow

Interpolação temporal para slow motion.

99. Frame Sampling

Modo simples.

100. Frame Blending

Modo intermediário.

TEXTO E GRÁFICOS
101. Text Tool

Adicionar texto direto sobre o viewer.

102. Typography

Controles:

font
style
size
tracking
kerning
leading
baseline
alignment
paragraph
103. Fill / Stroke / Shadow / Background

Texto deve suportar:

fill
multiple strokes
shadow
background box
rounded box
gradient
opacity
104. Shapes

Adicionar:

rectangle
ellipse
polygon
line
arrow
custom path
105. Align and Distribute
left
right
center
top
bottom
horizontal distribute
vertical distribute

O Premiere atual possui alinhamento responsivo de títulos e formas.

106. Responsive Design

Permitir fixar elementos em:

top
bottom
left
right
center
safe margins
107. Essential Graphics equivalente

Painel para:

Text
Shape
Image
Video
Group
108. Motion Graphics Templates

Criar sistema próprio de templates.

Não precisa usar o formato proprietário MOGRT.

Formato interno PVS.

109. Template Parameters

Um template pode expor:

text
font
color
image
duration
position
scale
data
110. HyperFrames

Neste editor isolado, HyperFrames entra somente como:

motion graphics engine

Não como IA generativa de vídeo.

Uso:

titles
cards
charts
infographics
tables
diagrams
animated UI
111. HyperFrames Templates

Templates reaproveitáveis e editáveis.

LEGENDAS E TRANSCRIÇÃO
112. Speech to Text

Transcrição local.

113. Speaker Detection

Separar:

Speaker 1
Speaker 2
Speaker 3
114. Text-Based Editing

Editar vídeo manipulando transcrição.

Adobe mantém isso como recurso central do Premiere.

115. Paper Edit

Criar sequência selecionando linhas da transcrição, recurso adicionado ao Premiere 26.5.

No PVS:

selecionar frases
↓
Create Sequence
116. Delete Text = Ripple Delete

Excluir uma frase da transcrição deve remover aquele trecho da timeline.

117. Filler Word Detection

Detectar automaticamente:

é...
hum...
ahn...
tipo...
né...

Configurável por idioma.

118. Pause Detection

Detectar pausas por duração.

119. Caption Generation

Gerar legendas automaticamente.

120. Single Word Captions

Modo:

uma palavra por vez

Presente no Premiere 26.3.

121. Caption Styling
font
size
position
safe area
background
stroke
animation
122. Caption Tracks

Legendas devem ser tracks próprias.

123. Import Captions

Suportar:

SRT
VTT
ASS
SSA
124. Export Captions

Mesmos formatos.

125. Burn-In

Exportar legendas queimadas.

126. Sidecar Captions

Exportar arquivo separado.

MEDIA INTELLIGENCE
127. Semantic Search

Pesquisar mídia digitando:

homem segurando notebook
cachorro correndo
placa de vídeo branca
aplausos
chuva

O Premiere atual possui Media Intelligence para busca visual, diálogo e áudio.

128. Dialogue Search

Pesquisar frase falada.

129. Sound Search

Exemplo:

porta batendo
motor
chuva
aplausos
130. Visual Search

Busca por conteúdo visual.

131. Similar Shot Search

Encontrar takes visualmente semelhantes.

132. OCR Search

Indexar texto visível nos vídeos.

133. Metadata Search

Pesquisar:

camera
codec
resolution
date
fps
duration
filename
tag
rating
134. Media Index

Criar índice local persistente por projeto/biblioteca.

ORGANIZAÇÃO DE MÍDIA
135. Bins

Pastas virtuais.

136. Smart Bins

Exemplo:

all 4K footage
all audio
clips > 10 min
favorites
unused clips
137. Labels

Cores e categorias.

138. Ratings
Favorite
Reject
1–5 stars
139. Metadata Panel

Editar metadata dos assets.

140. Offline Media

Detectar arquivos ausentes.

141. Relink Media

Reconectar arquivo.

O Premiere atual melhorou busca e reconexão de mídia offline inclusive entre drives/plataformas.

142. Automatic Relink

Busca automática por:

filename
size
duration
hash
metadata
143. Consolidate Project

Copiar apenas mídia usada.

144. Project Manager

Criar pacote completo do projeto.

SOURCE MONITOR
145. Source Monitor

Viewer separado antes de inserir na timeline.

146. Source In/Out
I = mark in
O = mark out
147. Insert

Inserir respeitando playhead.

148. Overwrite

Sobrescrever.

149. Lift

Remove sem fechar gap.

150. Extract

Remove e fecha gap.

151. Source Waveform

Mostrar waveform junto do vídeo, recurso atual do Premiere.

PROGRAM MONITOR
152. Program Monitor

Viewer da sequência final.

153. Comparison View

Comparar:

antes/depois
shot A/shot B
color match
154. Safe Margins

Mostrar:

action safe
title safe
custom safe guides
155. Guides

Réguas e guias.

156. Snap to Guides

Elementos gráficos encaixam nas guias.

MULTICAM
157. Multicam Source Sequence

Agrupar câmeras.

158. Sync by Audio

Sincronização automática por waveform.

159. Sync by Timecode
160. Sync by Marker
161. Camera View

Mostrar todas as câmeras.

162. Live Switching

Trocar câmera durante playback.

163. Keyboard Camera Switching
1
2
3
4...
164. Flatten Multicam

Converter cortes multicam em clips normais.

NESTED SEQUENCES
165. Nest

Transformar grupo de clips em sequência.

166. Open Nested Sequence

Duplo clique abre internamente.

167. Sequence as Clip

Qualquer sequência pode ser usada como clip dentro de outra.

168. Master Sequence

Permitir hierarquia.

SEQUENCE MANAGEMENT
169. Multiple Sequences

Projeto pode ter várias timelines.

170. Tabs

Abrir sequências em abas.

171. Duplicate Sequence
172. Sequence Settings
width
height
fps
audio sample rate
working color space
173. Sequence Index

Criar painel estilo planilha pesquisável, semelhante ao Sequence Index atual do Premiere.

Campos:

clip
track
start
end
duration
source
effects
markers
MARKERS
174. Sequence Markers
175. Clip Markers
176. Marker Types
Comment
Chapter
Todo
Sync
Cue
177. Marker Duration

Marker pode representar intervalo.

178. Marker Notes

Texto e tags.

179. Marker Search
AUDIO
180. Audio Clip Mixer

Controle por clip.

181. Audio Track Mixer

Controle por track.

182. Channel Strip

Cada track:

gain
pan
mute
solo
effects
sends
automation
183. Submix

Tracks podem enviar para submix.

184. Master Bus
185. Audio Gain
186. Normalize
peak
true peak
LUFS
187. Loudness Meter
188. Audio Meters
189. Global Mute

A versão atual do Premiere adicionou mute global da sequência.

190. Essential Sound equivalente

Categorias:

Dialogue
Music
SFX
Ambience

O Premiere faz categorização por IA e oferece ferramentas específicas por tipo.

191. Dialogue Tools
denoise
dehum
deess
EQ
compressor
clarity
loudness
192. Enhance Speech equivalente

Tratamento local de fala.

193. Music Tools
ducking
remix
loudness
fade
194. Remix

Alterar duração da música preservando estrutura, como no Premiere.

195. Beat Detection

Detectar beats e criar markers.

196. Auto Ducking

Música abaixa automaticamente durante fala.

197. SFX Tools
reverb
EQ
pan
loudness
198. Ambience Tools

Loop e preenchimento de ambiente.

199. Audio Effects

Biblioteca:

EQ
Parametric EQ
Compressor
Multiband Compressor
Limiter
Hard Limiter
Gate
Expander
DeEsser
DeNoise
DeHum
Reverb
Delay
Chorus
Flanger
Pitch Shift
Stereo Width
Balance
Highpass
Lowpass
Notch

A Adobe anuncia mais de 50 efeitos de áudio profissionais.

200. Voice Over Recording

Gravar direto na timeline.

201. Input Monitoring
202. Pre-roll / Post-roll
COLOR
203. Color Management

Suportar:

Rec.709
sRGB
Rec.2020
Rec.2100 PQ
HLG
ACES opcional
204. Input Color Space

Por asset.

205. Working Color Space

Por sequência.

206. Output Color Space

Por export.

207. Automatic Log Normalization

Normalizar LOG automaticamente quando identificável.

O Premiere atual destaca gerenciamento automático de RAW/LOG.

208. LUT Input
209. Creative LUT
210. Basic Correction
temperature
tint
exposure
contrast
highlights
shadows
whites
blacks
saturation
211. Curves
RGB curve
Hue vs Hue
Hue vs Sat
Hue vs Luma
Luma vs Sat
Sat vs Sat
212. Color Wheels
shadows
midtones
highlights
213. HSL Secondary

Seleção por:

Hue
Saturation
Luma
214. Vignette
215. Color Match

Correspondência automática entre shots, outro recurso atual do Premiere.

216. Reference Frame

Escolher frame de referência.

217. Scopes
Waveform
RGB Parade
Vectorscope
Histogram
YC Waveform
218. HDR Scopes
219. False Color

Útil para exposição.

VIDEO EFFECTS
220. Blur
Gaussian
Directional
Channel
Lens
Box
221. Sharpen
222. Unsharp Mask
223. Noise / Grain
224. Gradient
225. Lens Distortion
226. Chromatic Aberration
227. Transform
228. Crop
229. Corner Pin
230. Perspective
231. Warp
232. Stabilizer

Equivalent ao Warp Stabilizer.

Modos:

position
position+scale+rotation
perspective
subspace warp
233. Rolling Shutter Repair
234. Flicker Removal
235. Deinterlace
236. Timecode Overlay
237. Magnifier

A versão atual possui lente de aumento configurável.

STABILIZATION
238. Analyze Motion
239. Smooth Motion
240. No Motion
241. Auto Scale
242. Crop Less / Smooth More
SCENE DETECTION
243. Scene Edit Detection

Analisar vídeo finalizado.

244. Create Cuts
245. Create Markers
246. Create Subclips
PROXIES
247. Proxy Generation
248. Proxy Presets
540p
720p
1080p
ProRes Proxy
H264 Proxy
249. Attach Proxies
250. Toggle Proxies
251. Automatic Proxy

Baseado em:

resolution
codec
bitrate
performance
INGEST
252. Copy
253. Transcode
254. Create Proxy
255. Copy + Proxy
FORMAT SUPPORT
256. Common Video
MP4
MOV
MKV
AVI
MXF
WebM
MPEG
MTS/M2TS
257. Professional Codecs

Onde licenças e bibliotecas permitirem:

ProRes
DNxHD
DNxHR
XAVC
AVC-Intra
258. Image Sequences
PNG
JPEG
TIFF
EXR
259. Still Images
260. RAW/Camera Formats

Somente quando houver decoder local legalmente disponível.

Não prometer todos os codecs proprietários do Premiere.

EXPORT
261. Export Panel
262. Presets
YouTube
Instagram
TikTok
Archive
Master
Proxy
Custom
263. Format Selection
H264
H265
AV1
ProRes quando disponível
DNxHR
WebM
GIF
Audio only
Image sequence
264. Hardware Encoding
NVENC
QuickSync
AMF
CPU
265. Match Source

O Premiere 26.5 inclusive melhorou Match Source para áudio.

No PVS:

resolution
fps
audio
color

podem herdar da sequência.

266. Bitrate
CBR
VBR 1-pass
VBR 2-pass
CQ
CRF

conforme codec.

267. Audio Export
AAC
WAV
FLAC
MP3
Opus
268. Export Queue

Vários renders.

269. Background Export
270. Batch Export
271. Export Selected Clips
272. Export Sequence
273. Export Frame
PNG
JPEG
TIFF
PROJECT MANAGEMENT
274. Auto Save
275. Version History
276. Recovery
277. Project Lock

Evitar duas instâncias editarem simultaneamente.

278. Project Archive
279. Consolidate
280. Remove Unused Media
281. Collect Files
WORKSPACES
282. Editing Workspace
283. Color Workspace
284. Audio Workspace
285. Graphics Workspace
286. Captions Workspace
287. Custom Workspaces
288. Save Workspace
289. Reset Workspace
KEYBOARD
290. Keyboard Shortcut Editor

Todo comando importante deve ser mapeável.

291. Presets
PVS
Premiere-like
DaVinci-like
Avid-like
Custom

Sem copiar recursos proprietários, apenas oferecer mapeamentos familiares.

292. J/K/L Playback
293. Shuttle
J = reverse
K = pause
L = forward

Pressionar repetido aumenta velocidade.

HISTORY
294. History Panel

Lista de ações.

295. Jump to Previous State
296. Undo Groups
CLIP MANAGEMENT
297. Link/Unlink Audio Video
298. Group/Ungroup
299. Enable/Disable Clip
300. Replace Clip
301. Replace With Clip From Bin
302. Match Frame
303. Reveal in Project
304. Reveal in Explorer
305. Duplicate
306. Create Subclip
307. Merge Clips
TRACK MANAGEMENT
308. Add Track
309. Delete Track
310. Rename Track
311. Lock
312. Mute
313. Solo
314. Track Targeting
315. Sync Lock
PROFESSIONAL EDIT OPERATIONS
316. Selection Tool
317. Track Select Forward
318. Track Select Backward
319. Ripple Edit
320. Rolling Edit
321. Rate Stretch
322. Razor
323. Slip
324. Slide
325. Pen
326. Hand
327. Zoom
TRIMMING
328. Trim Monitor
329. Dynamic Trim
330. JKL Trim
331. Nudge by Frame
332. Nudge by Multiple Frames
333. Extend Edit to Playhead
334. Ripple Delete
SYNC
335. Synchronize Clips

Por:

timecode
audio
in point
out point
marker
FREEZE / INTERPRET
336. Interpret Footage

Modificar interpretação de:

fps
pixel aspect
alpha
color
field order
337. Assume Frame Rate

Exemplo:

60 fps → interpretar como 24 fps

para slow motion real.

IMAGE / FRAME SIZE
338. Set to Frame Size
339. Scale to Frame Size
340. Auto Reframe

Reenquadrar horizontal para:

16:9
9:16
1:1
4:5

acompanhando assunto.

PROFESSIONAL AUDIO SYNC
341. Merge External Audio

Sincronizar câmera + gravador externo.

CLIP COLOR
342. Label Colors
343. Clip Name
AUTOMATION
344. Audio Automation

Modos:

Off
Read
Write
Latch
Touch
345. Keyframe Automation
VIDEO ANALYSIS
346. Duplicate Frame Detection
347. Dropped Frame Detection
348. Black Frame Detection
349. Silence Detection
350. Flash Frame Detection
QUALITY CONTROL
351. QC Panel

Antes de exportar analisar:

offline media
black gaps
clipped audio
overexposure
wrong sequence size
missing fonts
missing proxies
invalid effects
352. Preflight Export

Bloquear ou avisar.

CACHE
353. Media Cache
354. Preview Cache
355. Waveform Cache
356. Thumbnail Cache
357. Optical Flow Cache
358. Tracking Cache
359. Clear Cache

Por projeto ou global.

PERFORMANCE
360. GPU Acceleration
361. Hardware Decode
362. Hardware Encode
363. Background Render
364. Render In/Out
365. Render Effects In/Out
366. Smart Rendering

Evitar recodificar quando possível.

MONITORING
367. Dropped Frame Indicator
368. Playback Resolution
Full
1/2
1/4
1/8
369. Paused Resolution

Pode ser diferente.

370. High Quality Playback
SCREEN / DISPLAY
371. Second Monitor Output

Player em monitor secundário.

372. Clean Feed

Saída somente vídeo.

373. Fullscreen Playback
COLLABORATION LOCAL

Como o sistema é isolado, não copiar Frame.io/Team Projects cloud.

Mas implementar:

374. Project Notes
375. Comments
376. Review Markers
377. Export Review Copy
PLUGINS
378. Plugin Architecture

Criar SDK interno.

Tipos:

video effect
audio effect
transition
importer
exporter
tool
panel
copilot tool
379. Plugin Manager
install
enable
disable
update
remove
380. Sandboxing

Quando possível.

SCRIPTING
381. Automation API

Mesmo sendo desktop isolado, disponibilizar API local opcional.

382. Macro System

Gravar ações repetitivas.

383. Batch Processing
COPILOTO LOCAL

Agora sim, como parte do editor isolado.

384. Natural Language Editing

Exemplo:

“remove os silêncios maiores que 2 segundos”
385. Context Awareness

Entender:

playhead
selection
track
sequence
transcript
project
386. Tool Calling

Nunca controlar mouse.

387. Proposal Mode
388. Auto Mode
389. Undoable AI Tasks
390. Explain Changes

Mostrar exatamente o que alterou.

391. Copilot Search

Exemplo:

“acha a parte onde ele fala de garantia”
392. Copilot Color

Exemplo:

“deixa esse shot parecido com o anterior”
393. Copilot Audio
“limpa minha voz e abaixa a música”
394. Copilot Graphics
“cria um gráfico dessa comparação”

Usar HyperFrames.

SEM GERAÇÃO EXTERNA
395. Regra do sistema isolado

Este projeto NÃO deve incluir como dependência:

H3
LTX
Wan
ComfyUI
outro estúdio local

Nenhuma referência arquitetural deve presumir esses sistemas.

396. Ferramentas generativas do Premiere

Quando houver recurso equivalente no Premiere baseado em geração externa/cloud, no PVS deve existir apenas uma interface abstrata opcional, desligada por padrão.

Exemplo:

GenerativeProvider

Sem acoplar nenhum modelo específico.

Isso vale para coisas como Generative Extend e geração de mídia direta na timeline, presentes no Premiere atual.

No PVS isolado:

feature available only if a provider is installed

Caso contrário:

Unavailable

O editor continua completo.

ASSISTENTE DE IA
397. AI Assistant

O Premiere beta de 2026 já tem um assistente voltado a organizar footage e gerenciar timelines por prompts.

No PVS ele deve ser local e operar pelas tools internas.

DATA SAFETY
398. Non-destructive Editing

Nada altera original.

399. Project Revisions
400. Crash Recovery
401. Atomic Save
402. Render Snapshot

Ao exportar, congelar revisão.

403. Background Project Save
DESKTOP UX
404. Dockable Panels
405. Resize Panels
406. Detach Panel
407. Multiple Screens
408. Save Layout
409. Command Palette

Pesquisar qualquer comando:

Ctrl+Shift+P
410. Context Menus
411. Tooltips
412. Status Bar

Mostrar:

fps
resolution
proxy state
render state
GPU
cache
DIAGNOSTICS
413. System Diagnostics
414. Codec Diagnostics
415. GPU Diagnostics
416. Audio Device Diagnostics
417. Plugin Diagnostics
418. Export Self-Test
FINAL ARCHITECTURE
419. Núcleo
PVS Desktop
│
├── Project Core
├── Timeline Core
├── Media Core
├── Playback Engine
├── Render Engine
├── Audio Engine
├── Color Engine
├── Graphics Engine
├── HyperFrames Engine
├── Caption Engine
├── Tracking/Mask Engine
├── Search/Index Engine
├── Plugin Host
├── Automation Layer
└── Local Copilot
420. Nenhuma dependência externa obrigatória

O editor deve abrir e funcionar como editor mesmo sem:

internet
cloud
outro sistema seu
servidor externo
modelo generativo de vídeo
Veredito do plano

O que eu faria agora é tratar o Premiere como checklist funcional, não como produto a copiar literalmente. A página atual da Adobe confirma que o Premiere cobre hoje edição profissional, busca semântica de mídia, text-based editing, multicam, centenas de efeitos/transições, gráficos, color management, áudio profissional, máscaras e rastreamento, além de algumas funções generativas e um assistente em beta.

E para o seu sistema isolado, eu deixaria explicitamente de fora qualquer acoplamento a H3/LTX/Wan. Se no futuro você quiser um provider generativo, ele entra atrás de uma interface opcional — nunca como requisito do editor.

Agora o plano está fechado até 420 itens, continuando do ponto onde o anterior quebrou.