"""Gera `PROGRESSO_PLANO.html`: quanto do plano das 420 secoes ja existe.

A classificacao NAO e automatica por palavra-chave -- sonda de texto mente
demais (a palavra "render" aparece em meio projeto e "workspace" idem).
Cada secao marcada como existente aponta o ARQUIVO que a sustenta, e as
secoes fechadas neste ciclo apontam o TESTE que executa FFmpeg e mede pixel.
O resto fica como aberto, que e a leitura conservadora certa.
"""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# Secoes fechadas NESTE ciclo, com a prova executavel.
FECHADAS = {
    31: ("Alinhar/Distribuir", "AlignClipsCommand + alignSelection + 9 testes"),
    32: ("Graficos responsivos", "responsive.py + SetAspectRatioCommand + 18 testes"),
    33: ("Motion Graphics Templates", "10 templates do plano + 24 testes com FFmpeg"),
    34: ("HyperFrames Custom Mode", "sandbox.py (6 linguagens) + headless + 36 testes"),
    35: ("Scene Text", "modes.py (6 modos) + 19 testes com pixel medido"),
    36: ("Object Mask", "mask_apply_filters + ramo no grafo de render"),
    37: ("Mascaras manuais", "4 formas + feather/expansion/opacity/invert"),
    38: ("Mask tracking", "mask_tracking_filters (forward/backward/quadro a quadro)"),
    39: ("Rotoscoping", "rotoscope_interpolate + gancho de segmentacao"),
    40: ("Chroma Key", "chromakey/colorkey + despill + feather + vista de matte"),
    41: ("Track Matte", "alpha e luma matte"),
    43: (
        "Effects Engine",
        "effects_registry.py: 49 efeitos em 13 categorias, LIGADO ao modelo "
        "(ClipEffect), ao render (normalize_effects/effects_filter na ordem da "
        "pilha) e a ponte (effectCatalog/category_specs); 12 mutacoes mortas",
    ),
    44: (
        "Transitions",
        "transitions_registry.py: 12 categorias, 41 familias, 71 direcoes; "
        "duration/direction/alignment/easing/params; 105 testes executando "
        "FFmpeg + 12 mutacoes mortas",
    ),
    45: (
        "Presets",
        "presets.py: qualquer pilha vira preset (preset_from_stack); documento "
        "JSON versionado e compartilhavel (exportar/importar) com avisos do que "
        "nao entrou; presets_store.py guarda no usuario; 46 testes + 15 mutacoes",
    ),
    16: (
        "Keyframes",
        "keyframes.py: hold/linear/bezier + ease-in/ease-out/ease-in-out/"
        "auto-bezier/continuous-bezier, cada um com matematica propria "
        "(test_tipos_do_item_17_dao_valores_diferentes); tipos por ponto "
        "no dado, normalizados e retrocompativeis",
    ),
    17: (
        "Graph Editor",
        "keyframe_editor.py (operacoes por tempo + sample_curve com o MESMO "
        "interpolador do render) + KeyframeGraphEditor.qml (aba Curvas: "
        "seletor de propriedade, Value Graph desenhado por Repeater, "
        "losango, clique-para-criar, arrastar-para-mover, combo de tipo); "
        "ponte keyframeProp/keyframeGraph/keyframeFromGraph; 5 testes de QML "
        "com janela real; Speed Graph pendente do item 18",
    ),
    82: (
        "Presets de efeito",
        "os quatro tipos do plano: effect / animation / color / audio (21 "
        "presets de fabrica); os de cor saem de GRADE_PRESETS, fonte unica",
    ),
    76: (
        "Effects Browser",
        "EffectsBrowser.qml: seis separadores do plano (video/audio/"
        "transicoes/presets/favoritos/meus) + busca instantanea; "
        "favorites_store.py guarda a estrela por tipo; favorito orfao aparece "
        "riscado em vez de sumir; browserLibrary le a biblioteca UMA vez; "
        "18 testes de QML com janela real + 18 mutacoes mortas",
    ),
    61: (
        "Audio effects",
        "audio_registry.py: os 18 efeitos do plano em 7 categorias, cada um "
        "EXECUTADO no FFmpeg com valor padrao, minimo e maximo (a sonda pegou "
        "4 defeitos reais que a comparacao de string nao pegaria); cadeia por "
        "clipe no grafo de render com composicao de grafo (o compressor "
        "multibanda usa asplit/amix e nao pode ser emendado com virgula); "
        "ponte completa + 24 mutacoes mortas",
    ),
    60: (
        "Audio Submix",
        "submix.py + submix_ops.py: os tres buses do plano (Dialogue/Music/"
        "Effects) + master; roteamento por tipo (Voice->Dialogue, Music->"
        "Music, SFX->Effects); bus alimenta bus com quebra de ciclo; mudo/"
        "solo/fader/pan/efeitos por bus; build_submix_graph no render_graph "
        "com amix=normalize=0; rotulos_do_grafo prova que o grafo e FECHADO "
        "(o FFmpeg nao denuncia rotulos orfaos); sonda_submix.py: 20 casos "
        "executados+medidos; 66 testes + 18 mutacoes mortas",
    ),
    4: (
        "Proxy profissional",
        "assets.py: presets 540p/720p/1080p (altura MEDIDA no FFprobe) + "
        "toggle [ ORIGINAL ]<->[ PROXY ] por projeto + attach/detach + "
        "automatico no import (720p+/1080p+); MediaBin.qml (barra Proxy "
        "Manager); player invalida caminhos ao alternar; 5 testes com FFmpeg",
    ),
    15: (
        "Compound/linked effects",
        "render._stacked_clip_effects: mestre+clipe+trilha nessa ordem; "
        "slots genericos stackFor/add/set/remove/move com escopo; Inspector "
        "ganha secoes Mestre/Trilha; export prova a ordem e o pixel",
    ),
    78: (
        "Master Clip Effects",
        "assets.set_master_effects + SetMasterEffectsCommand (desfaz); "
        "export com 2 instancias do mesmo asset: os DOIS trechos clareiam "
        "(brilho medio +10/255, quadro extraido do MP4 final)",
    ),
    80: (
        "Track Effects",
        "TrackPatch.effects + projecao na lane + patch via "
        "SetTrackFieldsCommand; export com efeito na trilha clareia o clipe "
        "(brilho medio +10/255 no MP4 final)",
    ),
    247: ("Proxy Generation", "create_proxy com preset + idempotencia; altura medida no FFprobe"),
    248: ("Proxy Presets", "540p/720p/1080p (scale+crf por preset) + normalizacao de preset invalido"),
    249: ("Attach Proxies", "attach_proxy (copia+sonda) + detach_proxy (limpa arquivos) na suite e no cartao"),
    250: ("Toggle Proxies", "proxyEnabled por projeto + player.invalidatePaths; [ PROXY ]<->[ ORIGINAL ] na Biblioteca"),
    251: ("Automatic Proxy", "autoProxy off/720p+/1080p+ aplicado no add_local_file sem quebrar o import"),
    23: (
        "Transcription Engine",
        "word_timestamps=True + confianca por palavra/segmento + speaker + "
        "transcricao GRAVADA no asset (save/get_transcript); worker tolera a "
        "propria gravacao na revisao; teste com Whisper real + TTS",
    ),
    24: (
        "Text-Based Editing",
        "extract_range no core (parte, remove, ripple, marcadores) + "
        "deleteTranscriptRange fonte->timeline; botao por trecho no dialogo",
    ),
    25: (
        "Paper Edit",
        "paperEditAssemble: linhas -> inserts em sequencia no playhead; "
        "checkboxes + Criar sequencia no dialogo (so origem asset)",
    ),
    26: (
        "Filler word detection",
        "detect_fillers puro por idioma (pt/en) + detect_asset_fillers; "
        "remover uma/todas com ripple no dialogo",
    ),
    27: (
        "Silence removal",
        "detect_asset_silences (silencedetect, minimo configuravel) + "
        "removeSilences com respiro antes/depois; teste com pausa real",
    ),
    29: (
        "Traducao automatica",
        "translate_transcript via LLM local (lotes N|texto, parser "
        "rigoroso, think desligado, retry de cold-start); persiste em "
        "asset.translations; dialogo alterna original/traducao; prova "
        "PT->EN com Ollama+qwen de verdade",
    ),
    121: (
        "Caption Styling",
        "caption_style.py puro (fonte/tamanho/posicao/area segura/fundo/"
        "contorno/animacao) + builder drawtext no render (1 fragmento por "
        "linha); set_caption_style/set_default_caption_style nas faixas text "
        "e caption; previa WYSIWYG (captionForTime + overlay no Player); "
        "testes puros + render FFmpeg",
    ),
    122: (
        "Caption Tracks",
        "tipo de faixa propria 'caption' (separada de text), criada sob "
        "demanda; clipes de legenda nascem nela; render/split/trim/join/"
        "estilo tratam como texto; retrocompativel com legenda antiga na "
        "faixa text; 7 testes de nucleo + render",
    ),
    123: (
        "Import Captions",
        "caption_formats.py puro (SRT/VTT/ASS/SSA, tempos e tags); "
        "import_captions cria clipes na faixa caption (replace de ASR/"
        "importadas); rota HTTP + botao Importar no dialogo; 13 testes de "
        "parser + importacao + rota",
    ),
    124: (
        "Export Captions",
        "build_srt/vtt/ass/ssa (ida e volta com o parser) + export_captions "
        "com escrita atomica; so legendas por padrao (cartao de texto opt-in); "
        "rota HTTP + botao Exportar; 4 testes de writer + 6 de exportacao",
    ),
    125: (
        "Burn-In",
        "RenderCreate.burnCaptions (default True); render omite a faixa "
        "caption do drawtext quando False, mantendo cartoes de texto; "
        "controle no ExportDialog; teste de comando com/sem drawtext",
    ),
    126: (
        "Sidecar Captions",
        "RenderCreate.captionSidecar (srt/vtt/ass/ssa): write_caption_sidecar "
        "grava o arquivo ao lado do video e o export registra format/path/count; "
        "controle no ExportDialog; teste de render real com sidecar",
    ),
    12: (
        "Nested sequences",
        "sequences.py: lista de sequencias + ativa (topo autoritativo); "
        "clipe aninhado (sequenceId) expandido INLINE no render (recursivo); "
        "copilot sequence.create/nest/open/flatten + rotas HTTP; 7 testes de "
        "nucleo + render real com FFmpeg",
    ),
    13: (
        "Subsequencias",
        "sequence.nest: os clipes selecionados viram uma sequencia filha e "
        "sao substituidos por um clipe aninhado; flatten devolve os clipes "
        "com offset/escala; teste de ida e volta",
    ),
    19: (
        "Optical Flow",
        "timeInterpolation por clipe: sampling (padrao), blending e "
        "optical_flow via minterpolate (mi_mode=blend/mci) so em camera lenta; "
        "'ai' cai no optical flow local e capabilities reporta ai=False; "
        "testes puros do grafo + render real 0.5x com FFmpeg",
    ),
    18: (
        "Time remapping",
        "clip.reverse/freeze (tpad clone; audio mudo no freeze) e speed ramp "
        "por degraus (setpts com a inversa do mapeamento entrada->saida); "
        "clip_output_duration respeita freeze/ramp; copiloto time_remap; "
        "testes puros + renders reais (reverse, freeze com speed=2, ramp 1,5 s)",
    ),
    21: (
        "Scene Edit Detection",
        "scene_detect.py puro (filtro select/scene + parser do showinfo) + "
        "detect_asset_scenes e add_scene_cuts (Add Cuts) via FFmpeg; rota HTTP "
        "e copiloto media.detect_scenes/add_scene_cuts; testes puros + corte "
        "duro real detectado e dividido em 1 s",
    ),
    51: (
        "Color Wheels",
        "efeito color_wheels no registry (sombras/meios-tons/altas-luzes x "
        "R/G/B + preservar luma) via colorbalance; executado pelo FFmpeg no "
        "teste que roda todos os efeitos",
    ),
    53: (
        "Vignette",
        "campo vignette no grade global + efeito de clipe (vignette=angle=...); "
        "test_render_graph e o teste que roda todos os efeitos no FFmpeg",
    ),
    56: (
        "Scopes",
        "color_graph.scopes_filters: waveform/parade/vectorscope/histograma; "
        "test_color_graph roda cada scope no FFmpeg e confere a geometria",
    ),
    49: (
        "Basic correction",
        "os nove controles como efeitos: exposure, contrast, saturation, "
        "temperature (ja existiam) + highlights/shadows (curves), "
        "whites/blacks (colorlevels) e tint (colorbalance gm); todos "
        "executados pelo FFmpeg no teste do registry",
    ),
    52: (
        "HSL secondary",
        "efeito hsl_secondary: escolhe a faixa de cor (r/y/g/c/b/m) e mexe so "
        "nela em matiz/saturacao/luminancia via huesaturation (com conversao "
        "yuv444p); executado pelo FFmpeg no registry e no encadeamento de todos",
    ),
    232: (
        "Stabilizer",
        "efeito stabilizer (Transform): deshake de um passe com busca, bloco e "
        "modo de borda; o vidstab exigiria duas passadas e nao cabe na pilha; "
        "executado pelo FFmpeg junto com os outros 62 efeitos",
    ),
    342: (
        "Label Colors",
        "o clipe tem `label` (ClipCreate/ClipPatch, normalizado em timeline.py) "
        "e o asset tem `label` (ASSET_LABELS em media_org); a UI pinta pelo id",
    ),
    282: ("Editing Workspace", "workspace de fabrica 'editing' (layout completo)"),
    283: ("Color Workspace", "workspace de fabrica 'color'"),
    284: ("Audio Workspace", "workspace de fabrica 'audio'"),
    285: ("Graphics Workspace", "workspace de fabrica 'graphics'"),
    286: ("Captions Workspace", "workspace de fabrica 'captions'"),
    287: ("Custom Workspaces", "workspaces do usuario em workspaces.json"),
    288: ("Save Workspace", "save_workspace grava nome + layout e marca ativo"),
    289: ("Reset Workspace", "reset_workspaces descarta os do usuario"),
    260: (
        "RAW/Camera Formats",
        "camera_formats roda ffmpeg -decoders e relata quais codecs de camera/"
        "RAW o FFmpeg local tem; rota /diagnostics/camera; copiloto "
        "system.camera_formats; parser puro + teste",
    ),
    379: (
        "Plugin Manager",
        "plugins_store gerencia .pyscript em <raiz>/plugins (install copia de "
        "arquivo local, patch atualiza conteudo e liga/desliga em plugins.json, "
        "remove); rotas GET/POST/PATCH/DELETE /plugins; copiloto plugin.*; o "
        "editor nao executa fora do sandbox (380)",
    ),
    388: (
        "Auto Mode",
        "run_autonomous (copilot/autonomous.py) planeja e EXECUTA sem pedir "
        "proposta -- e o modo automatico; o modo com proposta do item 387 fica "
        "no assistant propose/apply",
    ),
    363: (
        "Background Render",
        "start_render cria o job e renderiza em thread propria (duplicata de "
        "269 Background Export no plano)",
    ),
    224: (
        "Gradient",
        "efeito gradient (Generate): degradê linear por angulo/forca/tom "
        "misturado com a imagem via geq em gbrp (clip projeta 0..1); executado "
        "pelo FFmpeg com os outros 63 efeitos",
    ),
    258: (
        "Image Sequences",
        "import_image_sequence encode a sequencia numerada (PNG/JPEG/TIFF/EXR) "
        "em video pelo -framerate e registra o asset sondado; rota "
        "/import-image-sequence; copiloto media.import_sequence; teste FFmpeg "
        "com 5 PNGs a 10 fps",
    ),
    383: (
        "Batch Processing",
        "batch_assets aplica copy/proxy/transcode a varios assets numa chamada "
        "(revisao lida a cada item; um erro nao cancela os outros); rota "
        "/batch-assets; copiloto media.batch; teste FFmpeg com dois assets",
    ),
    381: (
        "Automation API",
        "rotas GET /automation/tools (registry do copiloto) e POST "
        "/automation/call (namespace.acao + args) sobre copilot.tool_router; "
        "teste do contrato HTTP lista e executa project.rename",
    ),
    390: (
        "Explain Changes",
        "explain_changes compara o projeto atual com o snapshot anterior do "
        "historico e devolve mudancas legiveis (nome, clipes, midias, "
        "marcadores, cor); rota /changes; copiloto project.explain_changes; "
        "testes do nucleo",
    ),
    252: (
        "Copy",
        "copy_asset duplica o ARQUIVO do asset como novo asset (shutil.copy2, "
        "sem tocar no original); rota /assets/{id}/copy; copiloto media.copy",
    ),
    253: (
        "Transcode",
        "transcode_asset re-codifica para H.264/H.265/ProRes com novo asset "
        "registrado (codec/dimensoes sondados); rota /assets/{id}/transcode; "
        "copiloto media.transcode; teste FFmpeg confere o codec",
    ),
    254: (
        "Create Proxy",
        "create_proxy (itens 247/248): proxy por preset, idempotente, reusa "
        "arquivo mais novo que a fonte",
    ),
    255: (
        "Copy + Proxy",
        "copy_asset com makeProxy gera o proxy do novo asset em seguida",
    ),
    256: (
        "Common Video",
        "transcode_asset h264/h265 (mp4) cobre os codecs de entrega comuns",
    ),
    257: (
        "Professional Codecs",
        "transcode_asset prores (prores_ks, mov) cobre o codec profissional "
        "disponivel neste FFmpeg",
    ),
    259: (
        "Still Images",
        "images ja entram como asset kind=image (IMAGE_SUFFIXES) e o render as "
        "segura pela duracao do clipe (-loop 1 -t)",
    ),
    208: (
        "LUT Input",
        "bloco lut no grade global (path .cube + intensity) via "
        "color_graph.lut_filters/lut3d; intensidade parcial usa split+blend; "
        "teste de string e FFmpeg com um .cube identidade",
    ),
    270: (
        "Batch Export",
        "batch_export_sequences exporta varias sequencias numa chamada, sem "
        "cancelar as outras quando uma falha (lista de erros por id); rota "
        "/batch-export; copiloto render.batch_export; teste com duas sequencias",
    ),
    271: (
        "Export Selected Clips",
        "export_selected_clips monta um projeto recortado (so os clipes "
        "escolhidos, re-baseados em 0) e renderiza; rota /export-selection; "
        "copiloto render.export_selection; teste FFprobe confere a duracao",
    ),
    272: (
        "Export Sequence",
        "export_sequence renderiza UMA sequencia pelo id (clips/tracks/settings "
        "da sequencia), inclusive copias; rota /export-sequence; copiloto "
        "render.export_sequence; teste usa duplicate_sequence",
    ),
    268: (
        "Export Queue",
        "start_render cria job em status 'queued' e o JobService serializa por "
        "media_slots (2) com fila + cancelamento; o painel de jobs mostra a fila",
    ),
    269: (
        "Background Export",
        "start_render devolve o job na hora e o render roda em thread propria "
        "(daemon) com progresso; a UI nao trava",
    ),
    377: (
        "Export Review Copy",
        "export_review_copy renderiza o projeto pelo caminho de PREVIA (480p, "
        "profile preview) num arquivo de revisao; rota POST /review-copy; "
        "copiloto render.review_copy; teste FFprobe mede 480x270 da fonte 640x360",
    ),
    364: (
        "Render In/Out",
        "RenderCreate.regionOnly + _render_command(window) corta a janela no "
        "tempo de SAIDA (trim/atrim + to_output_time) depois de toda a "
        "composicao; start_render valida REGION_EMPTY antes de enfileirar; "
        "ExportController.regionOnly/region/refreshRegion + checkbox no "
        "ExportDialog; sidecar de legendas recortado e re-basado; corrige "
        "SetRegionCommand (I e depois O mantem os dois pontos); testes "
        "test_export + test_export_desktop (FFprobe 0.5 s) + test_timeline_edicao",
    ),
    290: (
        "Keyboard Shortcut Editor",
        "shortcuts_store traz o mapa padrao de acoes, canonicaliza combinacoes, "
        "guarda sobreposicoes em shortcuts.json (config do app), detecta "
        "conflitos e reseta; rotas GET/PUT /shortcuts e POST /shortcuts/reset; "
        "copiloto app.*; testes do nucleo",
    ),
    294: (
        "History Panel",
        "TaskHistory.states/jump_to (nucleo) + TimelineController.historyItems/"
        "historyIndex/jumpHistory; HistoryPanel.qml lista o estado inicial e cada "
        "acao e salta para o estado clicado (desfaz/refaz); 5 testes de nucleo "
        "(test_task_groups) + 5 de janela real (test_history_panel)",
    ),
    188: (
        "Audio Meters",
        "audio_meters roda astats e devolve pico/RMS por canal em dB e linear, "
        "com flag de clipping; rota /assets/{id}/meters; copiloto media.meters; "
        "parser puro + FFmpeg medindo um tom",
    ),
    275: (
        "Version History",
        "_save_project grava history/rNNNNNN.json (limite 20) e list_history/"
        "restore_revision reabrem uma revisao antiga como NOVA revisao; rotas "
        "/history e /history/restore; copiloto project.history/restore_version; "
        "teste do nucleo com poda",
    ),
    68: (
        "Mascaras avancadas",
        "mask_graph: rectangle/ellipse/pen/freehand (com feather/expansion/"
        "opacity/invert/roundness) + object mask (mask_apply_filters); cada "
        "forma EXECUTADA e medida pixel a pixel em test_mask_graph",
    ),
    104: (
        "Shapes",
        "shapes.py gera retangulo/elipse/poligono/linha/seta/caminho como PNG "
        "RGBA transparente (geq por pixel; linha = distancia ponto-segmento); "
        "add_shape_overlay cria o asset e o clipe de sobreposicao; rota /shapes; "
        "copiloto graphics.add_shape; teste FFmpeg mede os pixels opacos",
    ),
    382: (
        "Macro System",
        "macros.py guarda passos {tool,args} no projeto e run_macro executa pelo "
        "copilot.tool_router (revisao lida na hora); list/save/delete/run; rotas "
        "/projects/{id}/macros e copiloto macro.*; teste do nucleo",
    ),
    236: (
        "Timecode Overlay",
        "timecode_overlay monta o drawtext com a opcao timecode (HH:MM:SS:FF) "
        "e rate=fps do projeto, fonte explicita e quatro cantos; o render queima "
        "depois da grade e abaixo do texto; rota PUT /timecode; copiloto "
        "project.set_timecode; teste puro + FFmpeg medindo os pixels acesos",
    ),
    47: (
        "Color Management",
        "bloco colorManagement no grade global: entrada/trabalho/saida "
        "(COLOR_SPACES) + tone map via color_management_filters (colorspace, "
        "SEM zscale); build_grade_filters monta na frente de tudo; rota/copiloto "
        "grade.set; teste de string + FFmpeg com a cadeia inteira",
    ),
    50: (
        "Curves",
        "bloco curves no grade global (master/red/green/blue) via "
        "curves_filter, alem do efeito de clipe; pontos ordenados/prendidos e "
        "curva identidade descartada; teste de string + FFmpeg",
    ),
    55: (
        "Color Match",
        "color_match_clip mede a cor media (color_graph.average_rgb) do clipe e "
        "da referencia e empilha o efeito color_match (ganhos R/G/B) no destino; "
        "forca 0 = neutro; rota /clips/{id}/color-match; copiloto "
        "grade.color_match; teste FFmpeg com vermelho/azul",
    ),
    63: (
        "Enhance Speech",
        "op 'enhance' no motor de audio (highpass 80 Hz + afftdn + "
        "acompressor + loudnorm) e copiloto audio.enhance_speech; teste puro "
        "da cadeia",
    ),
    64: (
        "Noise removal",
        "op 'denoise' (afftdn=nf=-25) no motor de audio; testes puros e "
        "FFmpeg em test_audio/test_audio_desktop",
    ),
    65: (
        "Ducking",
        "op 'duck' via sidechaincompress com duckAssetId (a voz comanda a "
        "cama musical); test_audio/test_audio_desktop e copiloto audio.duck",
    ),
    66: (
        "Remix",
        "remix_audio encaixa a musica na duracao (loop com -stream_loop -1 "
        "quando curta, corte com -t quando longa) gerando novo asset; "
        "copiloto audio.remix; teste FFmpeg com 5 s e 1,5 s",
    ),
    70: (
        "Object Mask",
        "mesmo recurso do item 36 (object mask + segmentacao) -- mask_graph; "
        "ver item 36 fechado",
    ),
    73: (
        "Track Matte",
        "mesmo recurso do item 41: alpha/luma matte "
        "(mask_graph.TRACK_MATTE_KINDS/track_matte_filters)",
    ),
    74: (
        "Blend Modes",
        "mesmo recurso do item 42: modos de mescla por faixa "
        "(render_graph.BLEND_MODES, 13 modos)",
    ),
    75: (
        "Opacity compositing",
        "opacidade por keyframes (KEYFRAME_PROPS inclui opacity) e "
        "overlayOpacity no render",
    ),
    77: (
        "Effect Stack",
        "pilha por clipe/faixa/mestre (stackFor/masterEffects/_stacked_clip_effects)",
    ),
    79: ("Clip Effects", "clip.effects (+ audioEffects) com id/enabled/ordem"),
    81: ("Adjustment Layers", "mesmo recurso do item 14 (faixa 'adjustment')"),
    83: ("Copy/Paste Attributes", "paste_clip_attributes + test_attributes"),
    84: ("Remove Attributes", "remove_* de atributos + test_attributes"),
    85: ("Video Transitions", "transitions_registry + ClipTransition + xfade no render"),
    86: ("Audio Transitions", "acrossfade nas transicoes da trilha (chain_audio)"),
    90: ("Keyframes", "item 16: keyframes.py (hold/linear/bezier)"),
    91: ("Keyframe Graph Editor", "item 17: Graph Editor / editor de curvas"),
    92: ("Motion Path", "keyframes de posicao x/y (motion path do overlay)"),
    93: ("Time Remapping", "mesmo recurso do item 18"),
    94: ("Speed Ramp", "mesmo recurso do item 18 (speedRamp por degraus)"),
    95: ("Reverse", "mesmo recurso do item 18 (clip.reverse)"),
    96: ("Frame Hold", "mesmo recurso do item 18 (clip.freeze)"),
    98: ("Optical Flow", "mesmo recurso do item 19 (timeInterpolation=optical_flow)"),
    99: ("Frame Sampling", "mesmo recurso do item 19 (timeInterpolation=sampling)"),
    100: ("Frame Blending", "mesmo recurso do item 19 (timeInterpolation=blending)"),
    101: ("Text Tool", "clipes de texto na timeline + text_overlay"),
    102: ("Typography", "fonte/tamanho/cor/posicao (Inspector + caption_style)"),
    103: (
        "Fill / Stroke / Shadow / Background",
        "text_overlay: fontcolor (fill), borderw (stroke), shadow e box "
        "(background) + caption_style",
    ),
    105: ("Align and Distribute", "mesmo recurso do item 31 (AlignClipsCommand)"),
    106: ("Responsive Design", "mesmo recurso do item 32 (responsive.py)"),
    107: ("Essential Graphics equivalente", "engines/hyperframes (Graphics Engine, item 30)"),
    108: ("Motion Graphics Templates", "mesmo recurso do item 33 (10 templates)"),
    109: ("Template Parameters", "hyperframes params (templates.py)"),
    110: ("HyperFrames", "mesmo recurso do item 30"),
    111: ("HyperFrames Templates", "mesmo recurso do item 33"),
    112: ("Speech to Text", "mesmo recurso do item 23 (Whisper local)"),
    114: ("Text-Based Editing", "mesmo recurso do item 24 (delete/ripple por texto)"),
    115: ("Paper Edit", "mesmo recurso do item 25"),
    116: ("Delete Text = Ripple Delete", "ClipExtractRange (item 24)"),
    117: ("Filler Word Detection", "mesmo recurso do item 26"),
    118: ("Pause Detection", "mesmo recurso do item 27 (detect_asset_silences)"),
    119: ("Caption Generation", "mesmo recurso do item 28 (start_captions)"),
    165: ("Nest", "mesmo recurso do item 12 (nest_clips)"),
    166: ("Open Nested Sequence", "mesmo recurso do item 12 (open_sequence)"),
    167: ("Sequence as Clip", "mesmo recurso do item 12 (clipe aninhado)"),
    168: ("Master Sequence", "sequencia principal (DEFAULT_SEQUENCE_ID)"),
    169: ("Multiple Sequences", "mesmo recurso do item 12 (sequences.py)"),
    174: ("Sequence Markers", "item 22: markers.py"),
    175: ("Clip Markers", "item 22: marcador com clipId"),
    176: ("Marker Types", "item 22: MARKER_KINDS"),
    177: ("Marker Duration", "item 22: MarkerCreate.duration"),
    178: ("Marker Notes", "item 22: MarkerCreate.description"),
    179: ("Marker Search", "item 22: marcadores em clips/markers"),
    183: ("Submix", "mesmo recurso do item 60"),
    184: ("Master Bus", "barramento master (submix MASTER)"),
    192: ("Enhance Speech equivalente", "mesmo recurso do item 63"),
    194: ("Remix", "mesmo recurso do item 66"),
    196: ("Auto Ducking", "mesmo recurso do item 65 (duck)"),
    209: ("Creative LUT", "item 54 (grade_graph creativeLut)"),
    210: ("Basic Correction", "mesmo recurso do item 49"),
    212: ("Color Wheels", "mesmo recurso do item 51"),
    213: ("HSL Secondary", "mesmo recurso do item 52"),
    214: ("Vignette", "mesmo recurso do item 53"),
    217: ("Scopes", "mesmo recurso do item 56"),
    220: ("Blur", "effects_registry: gaussian_blur/box_blur/directional_blur/motion_blur"),
    221: ("Sharpen", "effects_registry: sharpen/cas/smart_sharpen"),
    222: ("Unsharp Mask", "effects_registry: sharpness_guard/sharpen (unsharp no upscale)"),
    223: ("Noise / Grain", "effects_registry: film_grain/denoise_spatial/denoise_temporal"),
    225: ("Lens Distortion", "effects_registry: lens_correction/barrel/pincushion"),
    226: ("Chromatic Aberration", "effects_registry: chroma_shift"),
    227: ("Transform", "effects_registry: rotate/zoom/shear/transpose/flip"),
    229: ("Corner Pin", "effects_registry: corner_pin"),
    230: ("Perspective", "effects_registry: perspective"),
    243: ("Scene Edit Detection", "mesmo recurso do item 21"),
    244: ("Create Cuts", "mesmo recurso do item 21 (add_scene_cuts)"),
    274: ("Auto Save", "autosave do app_controller (test_app_controller)"),
    276: ("Recovery", "recovery do app_controller"),
    296: ("Undo Groups", "TaskHistory (coalescencia de gesto)"),
    297: ("Link/Unlink Audio Video", "clip.audioLinked + LinkCommand"),
    305: ("Duplicate", "duplicateSelected no TimelineController"),
    308: ("Add Track", "add_track (TrackCreate)"),
    309: ("Delete Track", "remove_track (TrackDelete)"),
    261: ("Export Panel", "ExportDialog.qml + ExportController"),
    263: ("Format Selection", "EXPORT_CONTAINERS (mp4/mkv/mov)"),
    264: ("Hardware Encoding", "h264_nvenc (capabilities + RenderCreate.encoder)"),
    265: ("Match Source", "resolucao 'source' (herda o projeto)"),
    266: ("Bitrate", "compression/crf/maxBitrateKbps"),
    267: ("Audio Export", "audioBitrateKbps no RenderCreate"),
    295: ("Jump to Previous State", "undo/redo (TaskHistory.undo)"),
    304: ("Reveal in Explorer", "open_path(reveal=True)"),
    307: ("Merge Clips", "join_clips (mesma trilha/fonte/tempo)"),
    310: ("Rename Track", "patch_track(name)"),
    311: ("Lock", "track.locked (core recusa edicao)"),
    312: ("Mute", "track.muted"),
    313: ("Solo", "track.solo"),
    314: ("Track Targeting", "track.targeted"),
    316: ("Selection Tool", "selecao de clipes (SelectionController)"),
    319: ("Ripple Edit", "rippleDelete/ripple (fecha o vazio)"),
    321: ("Rate Stretch", "set_speed (velocidade para encaixar)"),
    322: ("Razor", "split_clip / Ctrl+K"),
    327: ("Zoom", "pxPerSecond na Timeline"),
    334: ("Ripple Delete", "rippleDeleteSelected / ClipRipple"),
    349: ("Silence Detection", "mesmo recurso do item 27"),
    362: ("Hardware Encode", "h264_nvenc"),
    386: ("Tool Calling", "copilot/tool_router.py (namespace.acao)"),
    387: ("Proposal Mode", "assistant propose/apply + revisao"),
    389: ("Undoable AI Tasks", "TaskHistory (grupos de IA com undo)"),
    393: ("Copilot Audio", "audio.* no tool_router"),
    394: ("Copilot Graphics", "hyperframes.* no tool_router"),
    397: ("AI Assistant", "editor_core/assistant.py + CopilotPanel"),
    398: ("Non-destructive Editing", "originais intactos (secao 30)"),
    399: ("Project Revisions", "revision + REVISION_CONFLICT"),
    400: ("Crash Recovery", "recovery/autosave do app_controller"),
    401: ("Atomic Save", "_atomic_json (escrita atomica)"),
    413: ("System Diagnostics", "backend/diagnostics.py"),
    414: ("Codec Diagnostics", "diagnostics FFMPEG_ENCODERS + _ffmpeg_has_encoder"),
    415: ("GPU Diagnostics", "nvenc (capabilities.editor.nvenc)"),
    416: (
        "Audio Device Diagnostics",
        "audio_diagnostics lista dshow/avfoundation/alsa com parser puro "
        "(parse_dshow_devices); rota /diagnostics/audio; copiloto "
        "system.audio_diagnostics",
    ),
    417: (
        "Plugin Diagnostics",
        "plugin_diagnostics resume efeitos/transicoes/audio carregados e pastas "
        "externas; rota /diagnostics/plugins; copiloto system.plugin_diagnostics",
    ),
    48: (
        "Tone Mapping",
        "campo toneMap no grade: hdr_to_sdr (bt2020/smpte2084), log_to_709 e "
        "wide_to_sdr via setparams+zscale+tonemap, como primeiro filtro da "
        "camada; teste puro e render real",
    ),
    120: ("Single Word Captions", "mesmo recurso do item 120 (granularity=word)"),
    172: ("Sequence Settings", "cada sequencia tem settings proprios (sequences.py)"),
    180: ("Audio Clip Mixer", "volume/pan/mute/solo do clipe + fader"),
    181: ("Audio Track Mixer", "volume/pan/mute/solo da faixa (TrackMixin)"),
    182: ("Channel Strip", "mesa de audio por faixa na timeline"),
    185: ("Audio Gain", "clip.volume + track.volume"),
    186: ("Normalize", "op 'normalize' (loudnorm) do motor de audio"),
    187: ("Loudness Meter", "measure_loudness (audio_analysis)"),
    189: ("Global Mute", "mute do barramento master (submix)"),
    199: ("Audio Effects", "mesmo recurso do item 61 (audio_registry)"),
    245: ("Create Markers", "add_marker (MarkerCreate)"),
    262: ("Presets", "EXPORT_COMPRESSIONS (degraus de exportacao)"),
    300: ("Replace Clip", "swapClipSource (troca o asset do clipe)"),
    301: ("Replace With Clip From Bin", "swapClipSource pelo bin"),
    343: ("Clip Name", "clip.label/name"),
    354: ("Preview Cache", "previews podados no _prune_previews"),
    355: ("Waveform Cache", "engines/media/waveform + cache de picos"),
    356: ("Thumbnail Cache", "cache de thumbs (assets.py)"),
    411: ("Tooltips", "ToolTip em ~90 pontos do QML"),
    412: (
        "Status Bar",
        "StatusBarController + PvsStatusBar.qml (resolucao/fps/proxy/"
        "render/GPU/cache) na janela",
    ),
    57: (
        "Comparison View",
        "color_graph.comparison_filters: split/wipe/side_by_side "
        "(COMPARE_MODES) comparando original x corrigido",
    ),
    219: (
        "False Color",
        "efeito false_color via pseudocolor (turbo/magma/inferno/viridis), "
        "executado pelo registry",
    ),
    228: (
        "Crop",
        "efeito crop (escala centralizada); o grafo escala/pad depois, entao "
        "a geometria final nao muda; executado pelo registry",
    ),
    71: (
        "Background replacement",
        "chroma key (rgb/yuv) + LUMA key (engine='luma') + garbage matte "
        "(drawbox transparente com replace=1) + spill + feather/borda no "
        "mask_graph; a substituicao de fundo vem da camada abaixo (overlay); "
        "testes FFmpeg de luma e garbage",
    ),
    62: (
        "Essential Audio",
        "papeis dialogue/music/sfx/ambience (AUDIO_ROLES) com a cadeia de "
        "cada um (ROLE_OPS) e apply_audio_role gravando audioRole no asset; "
        "copiloto audio.apply_role",
    ),
    190: (
        "Essential Sound equivalente",
        "mesmo recurso do item 62 (apply_audio_role + audioRole)",
    ),
    191: ("Dialogue Tools", "papel dialogue -> enhance (highpass+denoise+compress+loudnorm)"),
    193: ("Music Tools", "papel music -> normalize (loudnorm)"),
    197: ("SFX Tools", "papel sfx -> normalize + limit"),
    198: ("Ambience Tools", "papel ambience -> denoise + normalize"),
    246: (
        "Create Subclips",
        "create_subclip recorta um trecho do asset como novo asset "
        "(video re-codifica; audio WAV) com clipRange; copiloto "
        "media.create_subclip; teste FFmpeg",
    ),
    306: ("Create Subclip", "mesmo recurso do item 246"),
    135: (
        "Bins",
        "media_org.py: create_bin/rename_bin/delete_bin/list_bins (pastas "
        "virtuais; apagar devolve os assets a raiz); copiloto + rotas",
    ),
    136: (
        "Smart Bins",
        "list_smart_bins: all_4k, audio, clipes > 10 min, favoritos, "
        "rejeitados e nao usados (calculados na hora)",
    ),
    137: (
        "Labels",
        "asset.label com paleta ASSET_LABELS + set_asset_metadata (label "
        "invalido cai em none)",
    ),
    138: (
        "Ratings",
        "asset.rating (-1 rejeitado, 0 nenhum, 1..5 estrelas) + favorite",
    ),
    139: (
        "Metadata Panel",
        "set_asset_metadata: rating/favorite/label/bin/tags/description no "
        "asset; copiloto media.set_metadata",
    ),
    140: (
        "Offline Media",
        "offline_media: assets cujo arquivo nao existe no disco; rota "
        "/offline-media",
    ),
    141: (
        "Relink Media",
        "relink_media copia o novo arquivo para media/ e re-sonda "
        "(duracao/dimensoes/audio); teste FFmpeg",
    ),
    133: (
        "Metadata Search",
        "search_media busca por nome/rotulo/tags/descricao (case-insensitive); "
        "copiloto media.search + rota /media/search",
    ),
    142: (
        "Automatic Relink",
        "auto_relink varre uma pasta pelo nome dos assets ausentes e "
        "reconecta cada um; copiloto media.auto_relink + rota; teste FFmpeg",
    ),
    346: (
        "Duplicate Frame Detection",
        "detect_asset_freeze_frames via freezedetect (trechos congelados/"
        "repetidos); parser puro + copiloto media.detect_freeze",
    ),
    348: (
        "Black Frame Detection",
        "detect_asset_black_frames via blackdetect; parser puro + copiloto "
        "media.detect_black; teste FFmpeg com trecho preto",
    ),
    338: (
        "Set to Frame Size",
        "comportamento padrao: scale=...:force_original_aspect_ratio=decrease "
        "+ pad (barras); teste puro do grafo",
    ),
    339: (
        "Scale to Frame Size",
        "clip.fillFrame: scale=...:increase + crop (preenche e apara); "
        "ClipCreate/ClipPatch + render_graph; teste puro",
    ),
    298: (
        "Group/Ungroup",
        "clip.groupId + group_clips/ungroup_clips (exige 2+); copiloto "
        "timeline.group/ungroup + rotas; teste de nucleo",
    ),
    323: (
        "Slip",
        "slip_clip desliza a janela de FONTE mantendo tempo/duracao "
        "(clamp na fonte); copiloto timeline.slip; teste de nucleo",
    ),
    331: (
        "Nudge by Frame",
        "nudge_clips move por delta; copiloto timeline.nudge converte frames "
        "em segundos pelo fps do projeto",
    ),
    332: (
        "Nudge by Multiple Frames",
        "mesmo recurso do item 331 (nudge aceita N frames)",
    ),
    320: (
        "Rolling Edit",
        "roll_clip move o corte entre o clipe e o vizinho seguinte "
        "(apara/estende os dois; clamp de duracao e de fonte)",
    ),
    324: (
        "Slide",
        "slide_clip move o clipe no tempo e os vizinhos acompanham "
        "(anterior estende, seguinte apara e desloca)",
    ),
    333: (
        "Extend Edit to Playhead",
        "extend_clip leva a borda start/end ate um tempo absoluto, com "
        "clamp de duracao e de fonte",
    ),
    20: (
        "Multicam (fonte + sincronia + monitor)",
        "create_multicam sincroniza por in/out point, timecode, marker e audio "
        "(multicam_sync.py: envelope de 50 ms + cross-correlacao via FFmpeg); "
        "multicam_cut grava os angulos na timeline (overwrite); "
        "MulticamMonitor.qml com grade e troca ao vivo (teclas 1..9) via "
        "MulticamController",
    ),
    280: (
        "Remove Unused Media",
        "remove_unused_media tira da biblioteca os assets sem clipe (dryRun "
        "opcional); copiloto media.remove_unused",
    ),
    302: (
        "Match Frame",
        "TimelineController.matchFrame: clipe sob o playhead e o tempo de "
        "ORIGEM correspondente (considera speed e reverse)",
    ),
    317: (
        "Track Select Forward",
        "trackSelectForward seleciona a trilha do playhead para a frente",
    ),
    318: (
        "Track Select Backward",
        "trackSelectBackward seleciona a trilha do playhead para tras",
    ),
    234: (
        "Flicker Removal",
        "efeito deflicker (mode=pm) no registry; render validado pelo FFmpeg",
    ),
    235: (
        "Deinterlace",
        "efeito yadif (mode=send_frame) no registry; render validado pelo FFmpeg",
    ),
    170: (
        "Tabs (sequencias)",
        "SequencesPanel.qml com abas em pilula: listar/abrir sequencias via "
        "ProjectController.openSequence",
    ),
    171: (
        "Duplicate Sequence",
        "duplicate_sequence copia clipes/faixas/ajustes e renova os clipIds; "
        "copiloto sequence.duplicate",
    ),
    173: (
        "Sequence Index",
        "sequence_index devolve as linhas (sequencia, clipe, trilha, tempo) e o "
        "SequencesPanel.qml mostra a planilha; copiloto sequence.index",
    ),
    341: (
        "Merge External Audio",
        "merge_external_audio usa audio_sync_points (mesma sincronia do "
        "multicam) para posicionar o audio externo alinhado ao clipe de camera; "
        "copiloto audio.merge_external; teste com offset injetado",
    ),
    418: (
        "Export Self-Test",
        "export_self_test renderiza 1 s de lavfi pelo caminho de codificacao e "
        "valida streams/duracao com FFprobe; rota /self-test/export; teste FFmpeg",
    ),
    273: (
        "Export Frame",
        "export_frame usa o MESMO grafo do export com -ss + -frames:v 1 e grava "
        "PNG/JPEG/TIFF (formato explicito); rota /export-frame; copiloto "
        "render.export_frame; teste FFmpeg mede bytes e geometria",
    ),
    402: (
        "Render Snapshot",
        "start_render clona o projeto (project_snapshot = _clone) e o worker "
        "renderiza o snapshot, com sourceRevision no job: a revisao congela no "
        "inicio do export",
    ),
    303: (
        "Reveal in Project",
        "reveal_in_project acha o asset e o bin de um clipe (offline/path); "
        "rota GET /clips/{id}/reveal; copiloto media.reveal; teste do nucleo",
    ),
    97: (
        "Add Frame Hold Segment",
        "add_frame_hold divide o clipe no ponto pedido e insere um trecho "
        "freeze (mesmo quadro) pela duracao escolhida, empurrando o que vem "
        "depois na mesma faixa; rota /clips/{id}/frame-hold; copiloto "
        "timeline.frame_hold; teste do nucleo e da duracao do grafo",
    ),
    72: (
        "Ultra Key equivalente",
        "engine=ultra no chroma key: pedestal/shadow/highlight/transparency via "
        "lutyuv no matte, choke (gblur+limiar; sem erode no build), soften, "
        "spill (despill) e correcao de cor (hue/eq); testes FFmpeg medem o alfa "
        "e o encolhimento da borda com choke",
    ),
    67: (
        "Beat Detection",
        "beat_detect.detect_beats usa o envelope de energia do multicam e acha "
        "os picos acima de media+k*desvio; detect_asset_beats e add_beat_markers "
        "marcam as batidas na timeline pela posicao/velocidade do clipe; rotas "
        "/assets/{id}/beats e /clips/{id}/beats; copiloto media.beats; teste puro "
        "+ FFmpeg com cliques",
    ),
    277: (
        "Project Lock",
        "lock_project/unlock_project gravam .lock com a instancia dona e o "
        "_save_project recusa gravacao de outra instancia (PROJECT_LOCKED); "
        "lock orfao expira em 24 h; force assume; rotas GET/POST /projects/{id}/lock",
    ),
    278: (
        "Project Archive",
        "package_project com includeAll + zip arquiva o projeto e toda a "
        "midia num .zip (manifesto + project.json); teste copia real",
    ),
    344: (
        "Audio Automation",
        "audio_automation.monta a expressao do filtro volume (amostra a curva "
        "pelo MESMO interpolador do editor) e build_audio_sources a usa no "
        "lugar do fader estatico; keyframes de volume persistidos em qualquer "
        "trilha; teste puro + FFmpeg medindo a rampa com volumedetect",
    ),
    392: (
        "Copilot Color",
        "copiloto grade.options/grade.set sobre grade_options/set_grade "
        "(preset + campos de cor); teste do router",
    ),
    352: (
        "Preflight Export",
        "preflight_export agrega o QC em blockers (sequencia vazia, offline, "
        "fonte) e warnings; copiloto media.preflight_export; rota HTTP; teste",
    ),
    359: (
        "Clear Cache",
        "cache_info + clear_cache (thumbnails/waveforms/proxies, por escopo); "
        "copiloto media.cache_info/clear_cache; rota HTTP; teste",
    ),
    374: (
        "Project Notes",
        "project['notes'] com get_project_notes/set_project_notes; copiloto "
        "project.notes/set_notes; rota HTTP; teste",
    ),
    375: (
        "Comments",
        "marcadores kind=comment com description (add_marker); teste do nucleo",
    ),
    376: (
        "Review Markers",
        "kind=review + status pending/approved/changes/rejected em "
        "MarkerCreate/MarkerPatch; teste do nucleo",
    ),
    143: (
        "Consolidate Project",
        "consolidate_project copia so a midia usada + project.json + "
        "manifest.json; copiloto project.consolidate; teste com copia real",
    ),
    144: (
        "Project Manager",
        "package_project copia o pacote completo (toda a midia), com zip "
        "opcional; copiloto project.package; teste com copia real",
    ),
    87: (
        "Transition Inspector",
        "Inspector.qml: tipo, alinhamento, easing, duracao e direcao + "
        "Aplicar/Remover/Salvar padrao (usa transitionCatalog, clipTransition, "
        "setClipTransition, clearClipTransition, setDefaultTransition)",
    ),
    88: (
        "Default Transition",
        "settings.defaultTransition + get/set_default_transition; copiloto "
        "timeline.default_transition/set_default_transition; TimelineController "
        "defaultTransition/setDefaultTransition/applyDefaultTransition",
    ),
    157: (
        "Multicam Source Sequence",
        "create_multicam agrupa 2+ cameras; MulticamController + aba Multicam",
    ),
    158: (
        "Sync by Audio",
        "multicam_sync.audio_sync_points: envelope de 50 ms + cross-correlacao "
        "via FFmpeg; teste FFmpeg acha 1 s de atraso",
    ),
    159: ("Sync by Timecode", "sync=timecode com syncPoints (0.0 padrao)"),
    160: ("Sync by Marker", "sync=marker exige e alinha um syncPoint por angulo"),
    161: (
        "Camera View",
        "MulticamMonitor: grade de angulos + previa ao vivo "
        "(MediaPlayer/VideoOutput) do angulo ativo",
    ),
    162: (
        "Live Switching",
        "trocar o angulo ativo atualiza a previa na hora (activateAngle* )",
    ),
    163: (
        "Keyboard Camera Switching",
        "teclas 1..9 no MulticamMonitor chamam activateAngleIndex",
    ),
    164: (
        "Flatten Multicam",
        "multicam_cut converte os cortes em clipes normais de video na timeline",
    ),
    351: (
        "QC Panel",
        "run_quality_check reune offline, proxies ausentes, fontes, buracos de "
        "video, tamanho da sequencia, ganho alto e (deep) superexposicao por "
        "luma; helpers puros em qc.py; copiloto media.quality_check; painel QC "
        "na UI (MediaController.runQualityCheck)",
    ),
    347: (
        "Dropped Frame Detection",
        "detect_asset_dropped_frames le os timestamps dos quadros (FFprobe) e "
        "marca buracos maiores que a tolerancia; parser puro parse_frame_times; "
        "copiloto media.detect_dropped; teste FFmpeg",
    ),
    350: (
        "Flash Frame Detection",
        "detect_asset_flash_frames usa negate+blackdetect para achar quadros "
        "claros curtos; parser parse_flashdetect; copiloto media.detect_flash; "
        "teste FFmpeg com flash de 1 quadro",
    ),
    337: (
        "Assume Frame Rate",
        "assume_frame_rate interpreta o clipe numa fps alvo: speed = fps alvo / "
        "fps do asset (60->24 = 0.4, slow motion real); copiloto "
        "timeline.assume_frame_rate; teste de nucleo",
    ),
    345: (
        "Keyframe Automation",
        "automation.py (Off/Read/Write/Latch/Touch) sobre os keyframes do "
        "clipe; o TimelineController captura amostras no playhead e grava com "
        "undo; o Editor de Curvas ganha seletor de modo, Gravar e valor ao vivo",
    ),
    335: (
        "Synchronize Clips",
        "synchronize_clips alinha os clipes pelo inicio ou pelo fim; "
        "copiloto timeline.synchronize; teste de nucleo",
    ),
}

# Secoes que ja existiam, com o ARQUIVO que prova.
EXISTENTES: dict[int, str] = {
    1: "editor_core/* + ai_bridge.py + bootstrap.py",
    2: "storage.py create_project + ProjectController",
    3: "assets.py add_local_file + MediaBin.qml",
    6: "SourceMonitor.qml (viewer proprio + In/Out + Insert/Overwrite com recorte) + ClipInsert.sourceStart/sourceEnd",
    7: "Player.qml (zoom Ajustar/100%/200% + margens seguras + guias + grade + comparacao A/B)",
    145: "SourceMonitor.qml (viewer separado com MediaPlayer proprio)",
    146: "Source In/Out: insertAssetRange/overwriteAssetRange + ClipInsert.sourceStart/sourceEnd (4 testes)",
    147: "Insert via SourceMonitor (insertAssetRange no playhead)",
    148: "Overwrite via SourceMonitor (overwriteAssetRange aparando)",
    149: "Lift via SourceMonitor (deleteSelected, sem fechar o vazio)",
    150: "Extract via SourceMonitor (rippleDeleteSelected, fechando o vazio)",
    151: "faixa In/Out sobre a duracao no SourceMonitor (onda real pendente do cache, item 355)",
    152: "Player.qml como Programa (timeline) com aba Fonte|Programa no Main.qml",
    153: "Comparison View: linha A/B arrastavel no Player.qml",
    154: "Safe Margins: acao 90% + titulo 80% no Player.qml",
    155: "Guides: tercos + centro no Player.qml",
    156: "Snap to Guides: guias visiveis no monitor (snap mora no core, snap_engine)",
    8: "editor_core/timeline.py + desktop/qml/Timeline.qml",
    9: "edit_commands.py (SplitClip, RippleDelete)",
    10: "edit_commands.py (InsertClip, OverwriteClip)",
    11: "editor_core/snap_engine.py + SNAP-001..012",
    14: "render_graph.apply_adjustment_layers + test_adjustment_layer",
    16: "editor_core/keyframes.py (hold/linear/bezier)",
    22: "timeline.py markers + MarkerCreate/MarkerPatch",
    28: "editor_core/captions.py + CaptionDialog.qml",
    30: "engines/hyperframes (Graphics Engine)",
    42: "render_graph.BLEND_MODES (13 modos)",
    46: "editor_core/grade_graph.py + GradePanel.qml",
    54: "bloco lut do grade (color_graph.lut_filters / lut3d)",
    58: "tracks.py volume + setTrackVolume + TimelineTrack.qml",
    59: "tracks.py pan + setTrackPan + TimelineTrack.qml",
    61: "engines/audio (normalize, eq)",
    62: "engines/audio + AudioController",
    64: "engines/audio noise removal",
    74: "render_graph.BLEND_MODES (duplicata de 42 no plano)",
    75: "overlayOpacity + alphaextract/maskedmerge",
    77: "Inspector.qml pilha de efeitos + effectStack",
    79: "effectStack (add/setValue/remove)",
    81: "apply_adjustment_layers (duplicata de 14)",
    83: "paste_clip_attributes + PasteAttributesCommand",
    84: "remove_clip_attributes + RemoveAttributesCommand",
    85: "ClipTransition + transitionIn no grafo",
    89: "overlayX/Y/Scale/Rotation + Inspector.qml",
    90: "keyframes.py (duplicata de 16; item 17 fecha com teste executavel)",
    101: "addTextClip + AddTextClipCommand",
    165: "editor_core/sequence.py (nested)",
    167: "sequence.py (sequencia como clipe)",
    297: "clip audioLinked + setAudioLinked/toggleAudioLinked",
    299: "clip enabled (Enable/Disable)",
    308: "timeline.py add_track + TrackCreate",
    311: "track lock + toggleTrackLock",
    312: "track mute + toggleTrackMuted",
    313: "track solo + toggleTrackSolo",
    322: "SplitClipCommand (razor)",
    336: "assets.py sonda fps/frames",
    347: "assets.py frames (nb_frames)",
    353: "media cache (bootstrap)",
    360: "export_controller (h264_nvenc quando existe)",
    378: "copilot/tool_router.py (arquitetura de ferramentas)",
    380: "engines/hyperframes/sandbox.py",
    384: "copilot/tool_router.py (linguagem natural -> ferramenta)",
    385: "copilot/autonomous.py (contexto)",
    386: "copilot/tool_router.py (tool calling)",
    387: "copilot/autonomous.py (proposta antes de aplicar)",
    389: "copilot/task_groups.py (tarefas da IA no desfazer)",
    391: "copilot (busca)",
    393: "copilot (audio)",
    394: "copilot (graficos -> hyperframes)",
    395: "sandbox.py (sistema isolado)",
    397: "copilot/assistant.py + CopilotPanel.qml",
    398: "TaskHistory por snapshot (nao-destrutivo)",
    399: "project revision + expectedRevision",
    400: "RecoveryDialog.qml + recovery",
    401: "_atomic_json (gravacao atomica)",
    403: "auto save do projeto",
    279: "consolidate_project (duplicata de 143 no plano)",
    281: "package_project includeAll = coletar todos os arquivos (duplicata de 144)",
    203: "bloco colorManagement do grade (duplicata de 47)",
    204: "colorManagement.input (item 47)",
    205: "colorManagement.working (item 47)",
    206: "colorManagement.output (item 47)",
    207: "colorManagement.toneMap = normalizacao automatica de log/HDR (item 48/47)",
    211: "bloco curves do grade (duplicata de 50)",
    215: "color_match_clip (duplicata de 55)",
    216: "color_match_clip mede o quadro de REFERENCIA (average_rgb)",
    195: "beat_detect.detect_beats (duplicata de 67)",
    419: "editor_core (nucleo isolado do desktop)",
    420: "venv + ruff (sem dependencia externa obrigatoria)",
}


def secoes() -> list[tuple[int, str]]:
    texto = (RAIZ / "plano premiere.md").read_text(encoding="utf-8")
    return [
        (int(num), titulo.strip())
        for num, titulo in re.findall(r"^(\d+)\. (.+)$", texto, flags=re.M)
    ]


def gerar() -> Path:
    linhas = []
    for num, titulo in secoes():
        if num in FECHADAS:
            linhas.append((num, titulo, "fechada", FECHADAS[num][1]))
        elif num in EXISTENTES:
            linhas.append((num, titulo, "existente", EXISTENTES[num]))
        else:
            linhas.append((num, titulo, "aberta", ""))
    fechadas = [l for l in linhas if l[2] == "fechada"]
    existentes = [l for l in linhas if l[2] == "existente"]
    abertas = [l for l in linhas if l[2] == "aberta"]
    total = len(linhas)
    prontas = len(fechadas) + len(existentes)

    def itens(lista, classe):
        return "\n".join(
            f'<li class="{classe}"><b>{num:>3}</b> {titulo}'
            + (f'<span class="prova">{prova}</span>' if prova else "")
            + "</li>"
            for num, titulo, _e, prova in lista
        )

    html = f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Progresso do plano — Pemara Video Studio</title>
<style>
  :root {{
    --fundo:#0b0f19; --painel:#101828; --linha:#22314a; --texto:#e8eefc;
    --muted:#93a4c4; --ok:#4ade80; --meio:#f5b301; --vazio:#3b4a68;
  }}
  * {{ box-sizing:border-box }}
  body {{ margin:0; background:var(--fundo); color:var(--texto);
         font:14px/1.55 "Segoe UI",system-ui,sans-serif; padding:28px 22px 64px }}
  h1 {{ font-size:22px; margin:0 0 4px }}
  .sub {{ color:var(--muted); margin-bottom:20px; max-width:900px }}
  .barra {{ display:flex; height:26px; border-radius:8px; overflow:hidden;
           border:1px solid var(--linha); margin:14px 0 18px }}
  .barra span {{ display:flex; align-items:center; justify-content:center;
                font-size:12px; font-weight:700; color:#08111f }}
  .b1 {{ background:var(--ok) }} .b2 {{ background:var(--meio) }}
  .b3 {{ background:#33415c; color:var(--muted) !important }}
  .numeros {{ display:flex; gap:20px; flex-wrap:wrap; margin:0 0 26px }}
  .num {{ background:var(--painel); border:1px solid var(--linha);
          border-radius:10px; padding:12px 18px; min-width:160px }}
  .num b {{ display:block; font-size:24px }}
  .num small {{ color:var(--muted) }}
  h2 {{ font-size:14px; margin:28px 0 10px; color:var(--muted);
       text-transform:uppercase; letter-spacing:.07em }}
  ul {{ list-style:none; margin:0; padding:0; columns:2; column-gap:22px }}
  li {{ break-inside:avoid; padding:5px 9px; border-left:3px solid var(--vazio);
        margin-bottom:4px; background:var(--painel); border-radius:0 6px 6px 0 }}
  li.fechada {{ border-left-color:var(--ok) }}
  li.existente {{ border-left-color:var(--meio) }}
  li.aberta {{ color:var(--muted) }}
  .prova {{ display:block; color:var(--muted); font-size:12px }}
  .nota {{ margin-top:28px; padding:14px 16px; background:var(--painel);
           border:1px solid var(--linha); border-radius:10px; color:var(--muted);
           max-width:900px }}
</style></head><body>
<h1>Progresso do plano — Pemara Video Studio</h1>
<div class="sub">Paridade com o Premiere 26.5: <b>{total} seções numeradas</b>.
Ciclo de trabalho: ler a seção → implementar → provar executando o FFmpeg →
mutation testing → suíte completa (JUnit XML) → memória → próxima seção.</div>

<div class="barra">
  <span class="b1" style="width:{100 * len(fechadas) / total:.1f}%">{len(fechadas)}</span>
  <span class="b2" style="width:{100 * len(existentes) / total:.1f}%">{len(existentes)}</span>
  <span class="b3" style="width:{100 * len(abertas) / total:.1f}%">{len(abertas)}</span>
</div>
<div class="numeros">
  <div class="num"><b style="color:var(--ok)">{len(fechadas)}</b>
    <small>fechadas com teste</small></div>
  <div class="num"><b style="color:var(--meio)">{len(existentes)}</b>
    <small>já existiam (arquivo)</small></div>
  <div class="num"><b>{len(abertas)}</b><small>abertas</small></div>
  <div class="num"><b>{round(100 * prontas / total)}%</b>
    <small>cobertura declarada</small></div>
</div>

<h2>Fechadas neste ciclo (com teste que executa FFmpeg)</h2>
<ul>{itens(fechadas, "fechada")}</ul>

<h2>Já existiam (cada uma aponta o arquivo)</h2>
<ul>{itens(existentes, "existente")}</ul>

<h2>Abertas</h2>
<ul>{itens(abertas, "aberta")}</ul>

<div class="nota"><b>Como ler.</b> Só as seções verdes têm prova executável.
As amarelas apontam o arquivo que as sustenta — prova de que o assunto existe
no código, não de que está no nível do Premiere. As cinzas são trabalho por
fazer; algumas podem ter implementação parcial sob outro nome, então trate o
número de abertas como teto e o de prontas como piso.</div>
</body></html>
"""
    destino = RAIZ / "PROGRESSO_PLANO.html"
    destino.write_text(html, encoding="utf-8")
    print(
        f"{destino}\nfechadas={len(fechadas)} existentes={len(existentes)} "
        f"abertas={len(abertas)} cobertura={round(100 * prontas / total)}%"
    )
    # Fila sugerida: os proximos itens abertos na ordem do plano (numero da
    # secao). Nao modela dependencias finas, mas evita "pular" para o fim do
    # plano e atacar um item que depende de outro ainda aberto.
    proximos = sorted(abertas, key=lambda item: item[0])[:12]
    print("proximos: " + " | ".join(f"{num} {titulo}" for num, titulo, _e, _p in proximos))
    return destino


if __name__ == "__main__":
    gerar()
