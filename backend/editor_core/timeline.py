"""Clipes e trilhas: inserir, ajustar, dividir, reordenar, restaurar."""

from __future__ import annotations

from .common import *  # noqa: F401,F403
from .audio_automation import normalize_volume_points as _normalize_volume_points
from .keyframes import normalize_keyframes as _normalize_keyframes
from .keyframes import slice_keyframes as _slice_keyframes
from .temporal_map import ClipTimeMap
from .overlay_graph import (
    OVERLAY_DEFAULTS as _OVERLAY_DEFAULTS,
    OVERLAY_FIELD_KEYS as _OVERLAY_FIELD_KEYS,
    normalize_overlay_fields as _normalize_overlay_fields,
)
from .mask_graph import (
    normalize_chroma_key as _normalize_chroma_key,
    normalize_mask as _normalize_mask,
)
from .render_graph import (
    MIN_CLIP_SECONDS,
    clip_output_duration as _clip_output_duration,
    normalize_audio_effects as _normalize_audio_effects,
    normalize_effects as _normalize_effects,
    normalize_speed as _normalize_speed,
    normalize_speed_ramp as _normalize_speed_ramp,
    normalize_transition as _normalize_transition,
    speed_ramp_segments as _speed_ramp_segments,
)

__all__ = ["TimelineMixin"]

MIN_SPLIT_SECONDS = 0.1
MAX_CLIPS = 2000
MAX_MARKERS = 500


def _recusa_travado(clip: Dict[str, Any]) -> None:
    """Barra edicao em clipe travado, com codigo que a UI traduz.

    A trava e por clipe (cadeado no Inspector), nao por trilha: o resto da
    timeline continua editavel. Destravar e a unica escrita permitida num
    clipe travado (ver `patch_clip`).
    """
    if bool(clip.get("locked", False)):
        raise EditorSuiteError(
            "CLIP_LOCKED",
            "Clipe travado: destrave no Inspector para editar.",
        )
# Tolerancia de juncao. Menor que 1 frame a 60 fps (0,0167 s) -- juntar
# trechos que nao sao vizinhos de frame reconstruiria um video que o usuario
# nunca teve.
JOIN_TOLERANCE = 0.016


class TimelineMixin:
    def _normalize_asset_span(
        self,
        asset: Dict[str, Any],
        clip: Dict[str, Any],
    ) -> tuple[float, float, float]:
        """Recorte (sourceStart, sourceEnd, duration) de um clipe de imagem/video.

        Extraido porque a trilha de sobreposicao usa exatamente a mesma regra
        da trilha de video -- duas copias divergiriam com o tempo.
        """
        source_start = max(0.0, _float(clip.get("sourceStart"), 0.0))
        asset_duration = _float(asset.get("duration"), 0.0)
        if asset["kind"] == "image":
            duration = _float(clip.get("duration"), 4.0)
            return source_start, duration, duration
        requested_end = clip.get("sourceEnd")
        source_end = (
            _float(requested_end, asset_duration)
            if requested_end is not None
            else asset_duration
        )
        if source_end <= source_start:
            source_end = source_start + _float(clip.get("duration"), 0.0)
        if clip.get("freeze"):
            # sourceStart e o quadro segurado; sourceEnd codifica a duracao
            # da espera, que pode ser maior que os handles do arquivo.
            if asset_duration > 0 and source_start >= asset_duration:
                raise EditorSuiteError("TRIM_OUT_OF_RANGE", "O quadro congelado esta fora do arquivo.")
            return source_start, source_end, source_end - source_start
        if asset_duration > 0 and source_end > asset_duration + 0.05:
            raise EditorSuiteError(
                "TRIM_OUT_OF_RANGE",
                "O corte ultrapassa a duracao do arquivo.",
            )
        return source_start, source_end, source_end - source_start

    def _normalize_clip(
        self,
        project: Dict[str, Any],
        payload: Dict[str, Any],
        existing: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        clip = _clone(existing) if existing else {}
        if existing and any(key in payload and payload[key] is not None and payload[key] != existing.get(key)
                            for key in ('sourceStart', 'sourceEnd', 'duration', 'speed', 'speedRamp',
                                        'reverse', 'freeze', 'sequenceId', 'assetId', 'mediaComponent')):
            clip.pop('frameSamplingWindow', None)
            clip.pop('overlayRenderWindow',None)
        if existing and clip.get('overlayRenderWindow') and payload.get('keyframes') is not None and payload['keyframes']!=existing.get('keyframes'):
            from .overlay_window import edit_keyframes
            clip['overlayRenderWindow']=edit_keyframes(existing,payload['keyframes'])
        clip.update({key: value for key, value in payload.items() if value is not None})
        if existing and any(payload.get(k) is not None for k in ("speed", "speedRamp", "freeze")):
            clip.pop("retimeAudioMuted", None)
        track = str(clip.get("track") or "")
        if track not in TRACKS:
            raise EditorSuiteError("INVALID_TRACK", "Trilha invalida.")
        component = clip.get("mediaComponent")
        if component is not None and (component != "audio" or track not in ("voice", "music", "sfx")):
            raise EditorSuiteError("INVALID_MEDIA_COMPONENT", "O componente de áudio precisa de uma faixa de áudio.", 422)
        sequence_id = str(clip.get("sequenceId") or "")
        if sequence_id:
            # Item 12: clipe ANINHADO -- referencia uma sequencia filha. Nao
            # valida asset: o "conteudo" e a composicao completa da filha.
            if track != "video" and not (track in ("voice","music","sfx") and component == "audio"):
                raise EditorSuiteError(
                    "INVALID_TRACK", "Escolha vídeo ou o componente de áudio da sequência."
                )
            if sequence_id == str(project.get("activeSequenceId") or ""):
                raise EditorSuiteError(
                    "SEQUENCE_CYCLE", "Uma sequencia nao pode conter a si mesma."
                )
            filha = next(
                (
                    seq
                    for seq in project.get("sequences", [])
                    if str(seq.get("sequenceId")) == sequence_id
                ),
                None,
            )
            if filha is None:
                raise EditorSuiteError(
                    "SEQUENCE_NOT_FOUND", "Sequencia aninhada nao encontrada.", 404
                )
            from .group_composition import COMPOSED_SOURCE_CLOCK, sequence_source_clock
            child_duration = (sequence_source_clock(filha).duration
                              if clip.get("sequenceSourceClock") == COMPOSED_SOURCE_CLOCK
                              else _sequence_duration(filha))
            source_start = max(0.0, _float(clip.get("sourceStart"), 0.0))
            source_end = _float(clip.get("sourceEnd"), child_duration)
            if clip.get("sourceEnd") is None and clip.get("duration") is not None:
                source_end = source_start + _float(clip.get("duration"), 0.0)
            if (not clip.get("freeze") and source_end > child_duration + 0.05) or source_start >= child_duration:
                raise EditorSuiteError(
                    "TRIM_OUT_OF_RANGE", "O corte ultrapassa a duracao da sequencia."
                )
            if clip.get("sequenceSourceClock") == COMPOSED_SOURCE_CLOCK and not clip.get("freeze"):
                source_end = min(source_end, child_duration)
            duracao = source_end - source_start
            if duracao <= (0 if filha.get('programLaneContext') else 0.04):
                raise EditorSuiteError(
                    "INVALID_DURATION", "A sequencia aninhada esta vazia."
                )
            clip["assetId"] = None
            clip["duration"] = round(duracao, 6)
            clip["sourceStart"] = round(source_start, 6)
            clip["sourceEnd"] = round(source_end, 6)
        elif track in ("text", "caption"):
            text = str(clip.get("text") or "").strip()
            if not text:
                # Mover um clipe de midia para a trilha de texto nao "falta
                # texto": e tipo errado. Sem esta distincao o usuario recebia
                # "Informe o texto do cartao" ao arrastar um audio para la.
                if clip.get("assetId"):
                    raise EditorSuiteError(
                        "INVALID_ASSET_KIND",
                        "Um arquivo de midia nao vira cartao de texto.",
                    )
                raise EditorSuiteError("TEXT_REQUIRED", "Informe o texto do cartao.")
            clip["text"] = text[:2000]
            clip["assetId"] = None
            # Item 121: estilo de legenda. Normaliza e nunca levanta; um estilo
            # invalido cai no default (legenda ilegivel nao pode quebrar).
            if isinstance(clip.get("captionStyle"), dict):
                from editor_core.caption_style import normalize_caption_style

                clip["captionStyle"] = normalize_caption_style(clip["captionStyle"])
            else:
                clip.pop("captionStyle", None)
            duration = _float(clip.get("duration"), 3.0)
            if duration <= 0 or (track != "caption" and duration <= 0.04):
                raise EditorSuiteError("INVALID_DURATION", "Duracao invalida.")
            clip["duration"] = duration if track == "caption" else round(duration, 6)
            clip["sourceStart"] = 0.0
            clip["sourceEnd"] = duration
        elif track == "overlay":
            # Onda 6: logo, marca d'agua, sticker, desenho -- imagem (PNG com
            # transparencia) ou video sobreposto ao quadro.
            asset = self._asset(project, str(clip.get("assetId") or ""))
            if asset["kind"] not in {"video", "image"}:
                raise EditorSuiteError(
                    "INVALID_ASSET_KIND",
                    "Use uma imagem (PNG/JPG) ou um video na trilha de sobreposicao.",
                )
            source_start, source_end, duration = self._normalize_asset_span(asset, clip)
            if duration <= 0.04:
                raise EditorSuiteError(
                    "INVALID_DURATION", "A sobreposicao precisa ter duracao positiva."
                )
            clip["sourceStart"] = round(source_start, 6)
            clip["sourceEnd"] = round(source_end, 6)
            clip["duration"] = round(duration, 6)
        else:
            asset = self._asset(project, str(clip.get("assetId") or ""))
            expected_kind = "video" if track == "video" else "audio"
            if track == "video" and asset["kind"] not in {"video", "image"}:
                raise EditorSuiteError("INVALID_ASSET_KIND", "Use imagem ou video nesta trilha.")
            audio_component = (component == "audio" and asset["kind"] == "video" and asset.get("hasAudio"))
            if track != "video" and asset["kind"] != expected_kind and not audio_component:
                raise EditorSuiteError("INVALID_ASSET_KIND", "Use um arquivo de audio nesta trilha.")
            source_start, source_end, duration = self._normalize_asset_span(asset, clip)
            if duration <= (0 if clip.get("frameSamplingWindow") else 0.04):
                raise EditorSuiteError("INVALID_DURATION", "O clipe precisa ter duracao positiva.")
            clip["sourceStart"] = round(source_start, 6)
            clip["sourceEnd"] = round(source_end, 6)
            clip["duration"] = round(duration, 6)
        # Root-clock moves can map one frame to a fractional microsecond in
        # source time. Preserve the persisted float through undo/redo; gesture
        # quantization belongs to the root clock, not this normalizer.
        clip["timelineStart"] = max(0.0, _float(clip.get("timelineStart"), 0.0))
        clip["volume"] = round(max(0.0, min(4.0, _float(clip.get("volume"), 1.0))), 4)
        clip["muted"] = bool(clip.get("muted", False))
        # Secao 22: A/V vinculado e um ESTADO explicito, nao um detalhe do
        # render. O audio de um video esta dentro do proprio arquivo, entao
        # "desvincular" significa descartar esse audio -- e o estado precisa
        # existir no dado para o painel poder mostrar LINKED/UNLINKED.
        clip["audioLinked"] = bool(clip.get("audioLinked", True))
        audio_stream = clip.get("audioStream")
        if audio_stream is not None:
            audio_asset = self._asset(project, str(clip.get("assetId") or ""))
            available = audio_asset.get("audioStreams")
            valid = (type(audio_stream) is int and audio_stream >= 0
                     and audio_asset.get("hasAudio")
                     and (audio_stream < len(available) if isinstance(available, list)
                          else audio_stream == 0))
            if not valid:
                raise EditorSuiteError("INVALID_AUDIO_STREAM", "A faixa de áudio escolhida não existe nesta mídia.", 422)
        # Trava de clipe: clipe novo nasce destravado; restore/undo preserva o
        # valor do snapshot (ele passa por aqui como `existing`/payload).
        clip["locked"] = bool(clip.get("locked", False))
        clip["label"] = str(clip.get("label") or "").strip()[:160]
        # Onda 3: velocidade e efeitos por clipe. Onda 2: transicao de entrada.
        clip["speed"] = _normalize_speed(clip.get("speed"))
        # Item 18: time remapping (so faz sentido no video; nas outras
        # trilhas fica gravado mas e ignorado pelo grafo).
        clip["reverse"] = bool(clip.get("reverse", False))
        clip["freeze"] = bool(clip.get("freeze", False))
        # Itens 338/339: modo de encaixe no quadro.
        clip["fillFrame"] = bool(clip.get("fillFrame", False))
        if clip.get('clearWarp'):
            clip.pop('warp',None)
        if clip.get('warp'):
            from .mesh_warp import normalize as normalize_warp
            if track not in ('video','overlay'):raise ValueError('Warp exige vídeo ou sobreposição.')
            clip['warp']=normalize_warp(clip['warp'])
        else:clip.pop('warp',None)
        if clip.get('maskTracking'):
            from .mask_tracking import normalize as normalize_tracking
            if track!='video' or clip.get('sequenceId'):raise ValueError('Máscara rastreada exige vídeo de arquivo.')
            clip['maskTracking']=normalize_tracking(clip['maskTracking'])
        if clip.get("motionStabilization"):
            from .motion_analysis import normalize as normalize_motion
            clip["motionStabilization"] = normalize_motion(clip["motionStabilization"])
        if clip.get("autoReframe"):
            from .auto_reframe import normalize as normalize_reframe
            clip["autoReframe"] = normalize_reframe(clip["autoReframe"])
        # Item 298: grupo de clipes (movem juntos). Vazio nao ocupa espaco.
        grupo = str(clip.get("groupId") or "").strip()[:80]
        if grupo:
            clip["groupId"] = grupo
        else:
            clip.pop("groupId", None)
        # Item 19: interpolacao de quadros (camera lenta). Valor invalido cai
        # no padrao; nunca derruba a exportacao.
        interpolacao = str(clip.get("timeInterpolation") or "sampling").strip().lower()
        if interpolacao not in ("sampling", "blending", "optical_flow", "ai"):
            interpolacao = "sampling"
        clip["timeInterpolation"] = interpolacao
        # Item 18: speed ramp (>=2 degraus). Menos que isso e velocidade fixa.
        rampa = _normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
        if len(rampa) >= 2:
            clip["speedRamp"] = rampa
        else:
            clip.pop("speedRamp", None)
        clip["effects"] = _normalize_effects(clip.get("effects"))
        # Item 61: a cadeia de audio do clipe. Mesmo contrato do `effects`:
        # o normalizador nunca levanta, e um efeito invalido nao impede o
        # render -- ele simplesmente nao entra.
        clip["audioEffects"] = _normalize_audio_effects(clip.get("audioEffects"))
        # Itens 36-41: mascara e chroma key vivem no clipe. Passam pelo
        # normalizador do `mask_graph`, que NUNCA levanta -- uma mascara
        # torta nao pode impedir o render.
        if isinstance(clip.get("mask"), dict):
            clip["mask"] = _normalize_mask(clip["mask"],
                int(project.get('settings',{}).get('width') or 1920),
                int(project.get('settings',{}).get('height') or 1080))
        else:
            clip.pop("mask", None)
        if isinstance(clip.get("chromaKey"), dict):
            clip["chromaKey"] = _normalize_chroma_key(clip["chromaKey"])
        else:
            clip.pop("chromaKey", None)
        from .visual_transform import normalize_transform
        if clip.get('clearVisualTransform'):
            clip.pop('visualTransform',None)
        if isinstance(clip.get('visualTransform'),dict):
            clip['visualTransform']=normalize_transform(clip['visualTransform'])
        else:clip.pop('visualTransform',None)
        # Os sinalizadores `clear*` sao INSTRUCAO de PATCH, nao dado do
        # clipe: sem esta limpeza eles vazam para o project.json e ficam la
        # para sempre.
        # Item 121: estilo de legenda so existe na trilha de texto; mover o
        # clipe para outra trilha nao pode deixar o estilo para tras.
        if track not in ("text", "caption"):
            clip.pop("captionStyle", None)
        for sinalizador in ("clearEffects", "clearTransition", "clearMask",
                            "clearChromaKey", "clearAudioEffects", "clearVisualTransform", "clearWarp"):
            clip.pop(sinalizador, None)
        clip["transitionIn"] = _normalize_transition(clip.get("transitionIn"))
        if clip.get("transitionClock") != "composed":
            clip.pop("transitionClock", None)
        # Item 344: a automacao de VOLUME vale em qualquer trilha (o video
        # também tem áudio embutido); curvas visuais valem em vídeo e overlay.
        kf_bruto = clip.get("keyframes") if isinstance(clip.get("keyframes"), dict) else {}
        volume_pts = _normalize_volume_points(kf_bruto)
        if track == "overlay":
            clip.update(_normalize_overlay_fields(clip))
            normalizados = _normalize_keyframes(kf_bruto)
            if volume_pts:
                normalizados["volume"] = volume_pts
            clip["keyframes"] = normalizados
        else:
            # Mudar de trilha nao pode deixar lixo de sobreposicao no clipe.
            for key in _OVERLAY_FIELD_KEYS:
                clip.pop(key, None)
            normalizados = _normalize_keyframes(kf_bruto) if track == "video" else {}
            if volume_pts:
                normalizados["volume"] = volume_pts
            if normalizados:
                clip["keyframes"] = normalizados
            else:
                clip.pop("keyframes", None)
        # Faixa concreta: explicita ou a faixa padrao do tipo. Quem valida o
        # tipo contra a faixa e `move_clip_to_track`; aqui so garantimos o dado.
        clip["trackId"] = str(clip.get("trackId") or track)
        return clip

    def _clip_output_duration(self, clip: Dict[str, Any]) -> float:
        """Duracao do clipe na timeline, ja descontando a velocidade."""
        return _clip_output_duration(clip)

    def _video_clips(self, project: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Clipes da trilha principal, em ordem de EXIBICAO.

        A POSICAO manda (`timelineStart`); `order` so desempata clipes que
        comecam no mesmo instante e existe para o render ter ordem
        determinista. Antes era o contrario -- `order` mandava e o
        `timelineStart` era reescrito a cada gravacao --, e era isso que
        tornava impossivel ter um vazio entre dois clipes da V1 e, portanto,
        tornava o ima inutil na trilha principal.
        """
        return sorted(
            (clip for clip in project.get("clips", []) if clip.get("track") == "video"),
            key=lambda clip: (
                _float(clip.get("timelineStart"), 0.0),
                int(clip.get("order") or 0),
                str(clip.get("clipId") or ""),
            ),
        )

    def _reflow_video(self, project: Dict[str, Any]) -> None:
        """Re-deriva `order` da posicao e ordena a lista de clipes.

        O nome ficou (storage e assistant chamam aqui) mas a semantica mudou:
        **nao reescreve mais `timelineStart`**. Reescrever era o que fazia um
        clipe solto em 2 s nascer em 0 s -- desenho, nao edicao.
        """
        domains = {}
        for clip in self._video_clips(project):
            domain = (tuple(clip.get('compositionGroupIds') or []), str(clip.get('trackId') or 'video'))
            order = domains.get(domain, 0)
            clip['order'] = order
            domains[domain] = order+1
        # Ordem de exibicao: respeita a posicao da FAIXA (trackId) quando ha
        # varias faixas de um tipo; senao cai na ordem por tipo (antiga).
        index_of = self._track_index_map(project)
        kind_order = {
            "video": 0, "voice": 1, "music": 2, "sfx": 3,
            "text": 4, "caption": 4, "overlay": 5,
        }
        project["clips"] = sorted(
            project.get("clips", []),
            key=lambda clip: (
                index_of.get(
                    str(clip.get("trackId") or ""),
                    kind_order.get(str(clip.get("track") or ""), 99),
                ),
                _float(clip.get("timelineStart"), 0.0),
                int(clip.get("order") or 0),
                str(clip.get("clipId") or ""),
            ),
        )

    def _resequence_video(self, project: Dict[str, Any]) -> None:
        """Encosta os clipes da trilha principal, um depois do outro.

        So quem pede REORDENAR passa por aqui (o endpoint `reorder_clips` e a
        acao `reorder_clip` do assistente): ali a intencao e trocar a ordem, e
        ordem so existe encostada. Mover um clipe para um instante qualquer
        NAO passa por aqui -- passa por `patch_clip` com `timelineStart`.
        """
        from .group_composition import remember_composition_shifts
        remember_composition_shifts(project)
        video = sorted(
            (clip for clip in project.get("clips", []) if clip.get("track") == "video"),
            key=lambda clip: (
                int(clip.get("order") or 0),
                _float(clip.get("timelineStart"), 0.0),
                str(clip.get("clipId") or ""),
            ),
        )
        cursor = 0.0
        for order, clip in enumerate(video):
            clip["order"] = order
            clip["timelineStart"] = round(cursor, 6)
            cursor += self._clip_output_duration(clip)
        # Os TEMPOS mudaram, entao a lista tem de ser reordenada para refletir
        # a nova sequencia. Sem isto `project["clips"]` fica na ordem antiga e
        # quem le o projeto antes do proximo save ve a ordem errada (foi assim
        # que o `reorder_clip` do assistente pareceu nao fazer nada).
        self._reflow_video(project)

    def _timeline_duration(self, project: Dict[str, Any]) -> float:
        """Duracao composta usada pelo transporte e pelo grafo de grupos.

        O maior fim bruto pode incluir uma cauda ja retirada por um corte.
        O relogio compartilhado considera emendas, fragmentos continuos,
        faixas e os membros atuais de composicoes herdadas.
        """
        from .group_composition import sequence_source_clock
        return sequence_source_clock(project).duration

    def _prepare_added_clip(self, project: Dict[str, Any], spec: ClipCreate) -> Dict[str, Any]:
        """One placement rule for the drag indication and the actual commit; no writes."""
        payload = spec.model_dump(exclude={"expectedRevision"})
        payload.update(clipId=uuid.uuid4().hex,
                       order=sum(c.get("track") == spec.track for c in project.get("clips", [])),
                       createdAt=_now_iso())
        if spec.sequenceId:
            from .group_composition import COMPOSED_SOURCE_CLOCK
            payload["sequenceSourceClock"] = COMPOSED_SOURCE_CLOCK
        if spec.duration is None:
            asset = next((a for a in project.get("assets", []) if a.get("assetId") == spec.assetId), {})
            if asset.get("kind") == "image":
                payload["duration"] = project.get("settings", {}).get("stillImageDuration", 4.0)
        clip = self._normalize_clip(project, payload)
        if spec.track == 'caption' and not spec.trackId:
            # The legacy implicit caption lane is created from the pending clip,
            # before destination validation. Explicit unknown lanes still refuse.
            pending = dict(project, clips=[*project.get('clips', []), clip])
            project['tracks'] = self._ensure_tracks(pending)
        tid = str(clip.get("trackId") or clip["track"])
        self._edit_track_ids(project, {tid}, False)
        destination = next(t for t in self._ensure_tracks(project) if t["trackId"] == tid)
        if destination["kind"] != clip["track"]:
            raise EditorSuiteError("TRACK_TYPE_MISMATCH", "Tipo da faixa incompatível com a mídia.")
        if clip["track"] == "video":
            clip["timelineStart"] = self._free_video_start(project, clip)
        if spec.transitionIn is not None:
            from .transition_edit import validate_transition_edit
            validate_transition_edit({**project,'clips':[*project.get('clips',[]),clip]},
                clip['clipId'],spec.transitionIn.model_dump(exclude_none=True))
        return clip

    def preview_added_clip(self, project_id: str, spec: ClipCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clip = self._prepare_added_clip(project, spec)
            has_audio = any(a.get('assetId') == spec.assetId and a.get('hasAudio')
                            for a in project.get('assets', []))
            return {"revision": project["revision"], "trackId": clip["trackId"],
                    "timelineStart": clip["timelineStart"], "duration": self._clip_output_duration(clip),
                    "audioLinked": bool(clip.get("audioLinked", False) and has_audio)}

    def add_clip(self, project_id: str, spec: ClipCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clip = self._prepare_added_clip(project, spec)
            project.setdefault("clips", []).append(clip)
            return self._decorate_project(self._save_project(project))

    def replace_clip_audio_variant(
        self, project_id: str, clip_id: str, asset_id: str, expected_revision: int
    ) -> Dict[str, Any]:
        """Swap a processed audio source with one commit, retaining the edited clip."""
        clip_id = _safe_id(clip_id, "Clipe")
        asset_id = _safe_id(asset_id, "Mídia")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            index = next((i for i, c in enumerate(project['clips']) if c['clipId'] == clip_id), -1)
            if index < 0:
                raise EditorSuiteError('CLIP_NOT_FOUND', 'Clipe não encontrado.', 404)
            old = project['clips'][index]
            _recusa_travado(old)
            self._edit_member_tracks(project,[old])
            if 'avLinkId' in old or old['track'] not in ('voice', 'music', 'sfx'):
                raise EditorSuiteError('AUDIO_VARIANT_NEEDS_SEPARATE_CLIP',
                    'Separe e desvincule o áudio antes de substituir sua fonte por uma variante.')
            asset = self._asset(project, asset_id)
            if (asset.get('kind') != 'audio' or asset.get('source') != 'audio-process'
                    or asset.get('sourceAssetId') != old.get('assetId')):
                raise EditorSuiteError('INVALID_AUDIO_VARIANT',
                    'Escolha uma variante processada da fonte atual deste clipe.')
            original = self._asset(project, str(old['assetId']))
            from .audio_streams import audio_variant_matches_source
            if not audio_variant_matches_source(asset, original):
                raise EditorSuiteError('AUDIO_VARIANT_SOURCE_MISMATCH',
                    'A fonte foi religada. Processe novamente o áudio atual antes de aplicar a variante.', 422)
            selected = old.get('audioStream') if old.get('audioStream') is not None else 0
            provenance = asset.get('sourceAudioStream')
            if provenance is None and len(original.get('audioStreams') or []) <= 1:
                provenance = 0  # Legacy single-stream processing has no ambiguity.
            if provenance != selected:
                raise EditorSuiteError('AUDIO_VARIANT_STREAM_MISMATCH',
                    'Processe novamente a faixa de áudio escolhida antes de substituir a fonte.')
            changes = {'assetId': asset_id}
            # Processing creates a single-stream WAV, regardless of original ordinal.
            if old.get('audioStream') is not None:
                changes['audioStream'] = 0
            updated = self._normalize_clip(project, changes, old)
            project['clips'][index] = updated
            return self._decorate_project(self._save_project(project))

    def patch_clip(self, project_id: str, clip_id: str, patch: ClipPatch) -> Dict[str, Any]:
        clip_id = _safe_id(clip_id, "Clipe")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, patch.expectedRevision)
            self._patch_clip_in_project(project,clip_id,patch)
            return self._decorate_project(self._save_project(project))

    def _patch_clip_in_project(self,project,clip_id,patch):
        """Use the same patch rules inside a caller-owned atomic edit."""
        fields=patch.model_dump(exclude_none=True);fields.pop('expectedRevision',None)
        # Unlocking this clip stays possible; all content/property edits obey
        # its actual source lane and every locked ancestor.
        if set(fields)-{'locked'}:
            target=next((c for c in project['clips'] if c['clipId']==clip_id),None)
            if target:self._edit_member_tracks(project,[target])
        if patch.track is not None or patch.trackId is not None:
            target=next((c for c in project['clips'] if c['clipId']==clip_id),None)
            if target:
                from .composition_tracks import source_context
                context=source_context(project,list(reversed(target.get('compositionGroupIds') or [])),check_parents=True)
                kind=patch.track or target['track']
                tid=patch.trackId or (kind if kind!=target['track'] else target.get('trackId') or kind)
                lane=next((t for t in self._ensure_tracks(context) if t['trackId']==tid),None)
                if lane is None or lane['kind']!=kind:
                    raise EditorSuiteError('TRACK_KIND_MISMATCH','A faixa de destino não aceita este clipe.')
                self._edit_track_ids(context,{tid},False)
                patch=patch.model_copy(update={'trackId':tid})
        if patch.transitionIn is not None:
            from .transition_edit import validate_transition_edit
            validate_transition_edit(project,clip_id,patch.transitionIn.model_dump(exclude_none=True))
        if any(c.get('clipId') == clip_id and 'avLinkId' in c for c in project['clips']):
            from .av_links import edit_pair
            return edit_pair(self, project, clip_id, 'patch', patch, persist=False)
        index = next(
            (i for i, item in enumerate(project.get("clips", [])) if item.get("clipId") == clip_id),
            -1,
        )
        if index < 0:
            raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
        payload = patch.model_dump(exclude_none=True)
        payload.pop("expectedRevision", None)
        existing = project["clips"][index]
        # Trava: num clipe travado so a propria trava pode mudar (para
        # destravar). Qualquer outro campo — mover, aparar, volume,
        # velocidade, efeito, transicao, ordem, texto, keyframes — e
        # recusado antes de normalizar, para nao gravar revisao a toa.
        if bool(existing.get("locked", False)) and set(payload) - {"locked"}:
            _recusa_travado(existing)
        updated_clip = self._normalize_clip(project, payload, existing)
        if patch.clearEffects:
            updated_clip["effects"] = []
        # Item 61: `clearAudioEffects` existe pelo mesmo motivo dos
        # outros: Pydantic exclui None do dump, entao sem um sinalizador
        # nao ha como distinguir "nao mexe" de "esvazia a cadeia".
        if patch.clearAudioEffects:
            updated_clip["audioEffects"] = []
        if patch.clearTransition:
            updated_clip["transitionIn"] = None
        # Itens 36-41: sem estes sinalizadores o PATCH com None nao
        # distinguiria "nao mexe" de "tira a mascara".
        if patch.clearMask:
            updated_clip["mask"] = None
        if patch.clearChromaKey:
            updated_clip["chromaKey"] = None
        if patch.clearVisualTransform:
            updated_clip['visualTransform']=None
        project["clips"][index] = updated_clip
        if "order" in payload:
            same_track = sorted(
                (
                    item
                    for item in project["clips"]
                    if item.get("track") == updated_clip.get("track")
                    and item.get("clipId") != clip_id
                ),
                key=lambda item: (int(item.get("order") or 0), str(item.get("clipId") or "")),
            )
            destination = max(0, min(len(same_track), int(payload["order"])))
            same_track.insert(destination, updated_clip)
            for order, item in enumerate(same_track):
                item["order"] = order
        return project

    # -- 83/84: copiar, colar e remover atributos ------------------------
    def copy_clip_attributes(self, project_id: str, clip_id: str) -> Dict[str, Any]:
        """Atributos copiaveis de um clipe (item 83)."""
        clip_id = _safe_id(clip_id, "Clipe")
        with self.lock:
            project = self._load_project(project_id)
            clip = next(
                (
                    item
                    for item in project.get("clips", [])
                    if item.get("clipId") == clip_id
                ),
                None,
            )
            if clip is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            return {"clipId": clip_id, "groups": self._attribute_groups(clip)}

    @staticmethod
    def _attribute_groups(clip: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Separa os atributos de um clipe nos grupos copiaveis.

        Texto só existe em cartão de texto; transformação existe em vídeo e sobreposição: o
        grupo que nao existe nao e devolvido, entao colar nunca inventa
        atributo invalido num alvo de outro tipo.
        """
        track = str(clip.get("track") or "")
        groups: Dict[str, Dict[str, Any]] = {
            "effects": {
                "effects": clip.get("effects") or [],
                "transitionIn": clip.get("transitionIn"),
            },
            "audio": {
                "volume": clip.get("volume", 1.0),
                "muted": bool(clip.get("muted", False)),
                "audioLinked": bool(clip.get("audioLinked", True)),
                "audioEffects": clip.get("audioEffects") or [],
                "keyframes": {"volume": (clip.get("keyframes") or {}).get("volume", [])},
            },
            "speed": {"speed": clip.get("speed", 1.0)},
        }
        if track == "overlay":
            transform = {key: clip.get(key) for key in _OVERLAY_FIELD_KEYS}
            transform["keyframes"] = {k:v for k,v in (clip.get("keyframes") or {}).items() if k != "volume"}
            transform.update(warp=clip.get("warp"),clearWarp=not bool(clip.get("warp")))
            groups["transform"] = transform
        elif track == "video":
            groups["transform"] = {
                "warp": clip.get("warp"),
                "clearWarp": not bool(clip.get("warp")),
                "visualTransform": clip.get("visualTransform"),
                "clearVisualTransform": not bool(clip.get("visualTransform")),
                "keyframes": {k:v for k,v in (clip.get("keyframes") or {}).items() if k != "volume"},
            }
        if track in ("text", "caption"):
            groups["text"] = {"text": clip.get("text") or ""}
        return groups

    def paste_clip_attributes(
        self, project_id: str, spec: ClipPasteAttributes
    ) -> Dict[str, Any]:
        """Cola os atributos da origem em um ou mais clipes (item 83)."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            source = next(
                (
                    item
                    for item in project.get("clips", [])
                    if item.get("clipId") == spec.sourceClipId
                ),
                None,
            )
            if source is None:
                raise EditorSuiteError(
                    "CLIP_NOT_FOUND", "Clipe de origem nao encontrado.", 404
                )
            groups = self._attribute_groups(source)
            wanted = set(spec.groups) if spec.groups else set(groups)
            # Transicao e um campo so: colar "efeitos" de uma origem SEM
            # transicao tem de APAGAR a do destino, e nao deixar a antiga.
            clear_transition = "effects" in wanted and not source.get("transitionIn")
            changed = 0
            for target_id in spec.targetClipIds:
                index = next(
                    (
                        i
                        for i, item in enumerate(project.get("clips", []))
                        if item.get("clipId") == target_id
                    ),
                    -1,
                )
                if index < 0:
                    continue
                target = project["clips"][index]
                # Destino travado recusa a colagem inteira (tudo-ou-nada,
                # como o resto das operacoes em lote).
                _recusa_travado(target)
                track = str(target.get("track") or "")
                if 'transform' in wanted and track in ('video','overlay') and track==source.get('track'):
                    self._edit_member_tracks(project,[target])
                payload: Dict[str, Any] = {}
                for group in sorted(wanted):
                    values = groups.get(group)
                    if not values:
                        continue
                    if group == "text" and track not in ("text", "caption"):
                        continue
                    if group == "transform" and (track not in ("overlay", "video") or track != source.get("track")):
                        continue
                    values = dict(values)
                    if group in ("transform", "audio"):
                        curves = dict(payload.get("keyframes", target.get("keyframes") or {}))
                        if group == "transform":
                            curves = {k:v for k,v in curves.items() if k == "volume"}
                        else:
                            curves.pop("volume", None)
                        curves.update(values.get("keyframes") or {})
                        values["keyframes"] = curves
                    payload.update(values)
                if not payload:
                    continue
                # `transitionIn` e aplicado a mao: `_normalize_clip` ignora None.
                payload.pop("transitionIn", None)
                updated = self._normalize_clip(project, payload, target)
                if clear_transition:
                    updated["transitionIn"] = None
                project["clips"][index] = updated
                changed += 1
            if not changed:
                raise EditorSuiteError(
                    "NO_TARGET", "Nenhum clipe de destino recebeu os atributos.", 400
                )
            return self._decorate_project(self._save_project(project))

    def remove_attributes(
        self, project_id: str, clip_id: str, spec: ClipRemoveAttributes
    ) -> Dict[str, Any]:
        """Remove grupos de atributos de um clipe (item 84)."""
        clip_id = _safe_id(clip_id, "Clipe")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            index = next(
                (
                    i
                    for i, item in enumerate(project.get("clips", []))
                    if item.get("clipId") == clip_id
                ),
                -1,
            )
            if index < 0:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            clip = project["clips"][index]
            # Colar atributos E edicao: destino travado recusa.
            _recusa_travado(clip)
            if 'transform' in spec.groups and clip.get('track') in ('video','overlay'):
                self._edit_member_tracks(project,[clip])
            payload: Dict[str, Any] = {}
            clear_transition = False
            for group in spec.groups:
                if group == "effects":
                    payload["effects"] = []
                    clear_transition = True
                elif group == "transform":
                    payload["clearWarp"] = True
                    if clip.get("track") == "overlay":
                        payload.update(dict(_OVERLAY_DEFAULTS))
                    elif clip.get("track") == "video":
                        payload["clearVisualTransform"] = True
                    payload["keyframes"] = {k:v for k,v in (clip.get("keyframes") or {}).items() if k == "volume"}
                elif group == "audio":
                    payload.update(
                        {"volume": 1.0, "muted": False, "audioLinked": True}
                    )
                elif group == "speed":
                    payload["speed"] = 1.0
            if not payload:
                raise EditorSuiteError("NO_ATTRIBUTES", "Nada a remover.", 400)
            updated = self._normalize_clip(project, payload, clip)
            if clear_transition:
                updated["transitionIn"] = None
            project["clips"][index] = updated
            return self._decorate_project(self._save_project(project))

    def delete_clip(self, project_id: str, clip_id: str, expected_revision: int) -> Dict[str, Any]:
        """Edit one logical target with a single validated commit."""
        clip_id = _safe_id(clip_id, "Clipe")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            self._delete_clip_in_project(project, clip_id)
            return self._decorate_project(self._save_project(project))

    def _delete_clip_in_project(self, project: Dict[str, Any], clip_id: str) -> Dict[str, Any]:
        """Mutate only this loaded project; persistence belongs to the caller."""
        if any(c.get('clipId') == clip_id and 'avLinkId' in c for c in project['clips']):
            from .av_links import edit_pair
            return edit_pair(self, project, clip_id, 'delete', None, persist=False)
        alvo = next(
            (item for item in project.get("clips", []) if item.get("clipId") == clip_id),
            None,
        )
        if alvo is None:
            raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
        _recusa_travado(alvo)
        self._edit_member_tracks(project,[alvo])
        project["clips"] = [
            item for item in project.get("clips", []) if item.get("clipId") != clip_id
        ]
        return project

    # -- 1.1 dividir clipe ------------------------------------------------

    def split_clip(self, project_id: str, clip_id: str, spec: ClipSplit) -> Dict[str, Any]:
        """Edit one logical target with a single validated commit."""
        clip_id = _safe_id(clip_id, "Clipe")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._split_clip_in_project(project, clip_id, spec)
            return self._decorate_project(self._save_project(project))

    def _split_clip_in_project(self, project: Dict[str, Any], clip_id: str, spec: ClipSplit) -> Dict[str, Any]:
        """Mutate only this loaded project; persistence belongs to the caller."""
        if any(c.get('clipId') == clip_id and 'avLinkId' in c for c in project['clips']):
            from .av_links import edit_pair
            return edit_pair(self, project, clip_id, 'split', spec, persist=False)
        index = next(
            (
                i
                for i, item in enumerate(project.get("clips", []))
                if item.get("clipId") == clip_id
            ),
            -1,
        )
        if index < 0:
            raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
        if len(project.get("clips", [])) >= MAX_CLIPS:
            raise EditorSuiteError(
                "TOO_MANY_CLIPS",
                "Este projeto chegou ao limite de clipes.",
            )
        clip = project["clips"][index]
        _recusa_travado(clip)
        self._edit_member_tracks(project,[clip])
        at = _float(spec.atSeconds, 0.0)
        start = _float(clip.get("timelineStart"), 0.0)
        total = self._clip_output_duration(clip)
        offset = at - start
        if offset <= MIN_SPLIT_SECONDS or offset >= total - MIN_SPLIT_SECONDS:
            raise EditorSuiteError(
                "INVALID_SPLIT_POINT",
                "Escolha um ponto no meio do clipe; cada lado precisa ter "
                f"mais de {MIN_SPLIT_SECONDS:g} segundo.",
            )

        head = _clone(clip)
        tail = _clone(clip)
        track = str(clip.get("track") or "")
        if track == "video" and (clip.get("renderSpanId") or any(
                c.get("transitionClock") == "composed"
                and str(c.get("trackId") or c.get("track")) == str(clip.get("trackId") or track)
                for c in project.get("clips", []))):
            # Um split nao muda a fonte que participa de um xfade. O outro
            # lado pode estar entre estas metades na ordem cronologica.
            head["renderSpanId"] = tail["renderSpanId"] = clip.get("renderSpanId") or uuid.uuid4().hex

        if track in ("text", "caption"):
            head_duration = max(MIN_SPLIT_SECONDS, offset)
            tail_duration = max(MIN_SPLIT_SECONDS, total - offset)
            head["duration"] = round(head_duration, 6)
            head["sourceEnd"] = head["duration"]
            tail["timelineStart"] = round(start + head_duration, 6)
            tail["duration"] = round(tail_duration, 6)
            tail["sourceEnd"] = tail["duration"]
            tail["text"] = str(clip.get("text") or "")
        else:
            self._trim_source_window(head, 0.0, offset)
            self._trim_source_window(tail, offset, total)
            tail["timelineStart"] = round(start + offset, 6)

        if track in ("text", "caption"):
            head["keyframes"] = _slice_keyframes(clip.get("keyframes"), 0.0, offset)
            tail["keyframes"] = _slice_keyframes(clip.get("keyframes"), offset, total)

        tail["clipId"] = uuid.uuid4().hex
        tail["order"] = int(clip.get("order") or 0) + 1
        tail["createdAt"] = _now_iso()
        # A transicao e atributo do clipe que entra. A segunda metade
        # continua a primeira, entao nao herda transicao de entrada.
        tail["transitionIn"] = None
        for key in ("captionJobId", "captionSource", "generatedBy"):
            tail.pop(key, None)

        head = self._normalize_clip(project, head)
        tail = self._normalize_clip(project, tail)
        project["clips"][index] = head
        project["clips"].append(tail)
        return project

    def _logical_edit_targets(self, project: Dict[str, Any], clip_ids: List[str]) -> List[str]:
        """Resolve/deduplicate on the initial model, before changing any member."""
        if not clip_ids:
            raise EditorSuiteError('INVALID_CLIP_SELECTION', 'Selecione pelo menos um clipe.')
        from .av_links import relation
        by_id = {c['clipId']: c for c in project.get('clips', [])}
        seen, targets = set(), []
        for clip_id in dict.fromkeys(_safe_id(cid, 'Clipe') for cid in clip_ids):
            clip = by_id.get(clip_id)
            if clip is None:
                raise EditorSuiteError('CLIP_NOT_FOUND', 'Clipe nao encontrado.', 404)
            members = relation(project, clip_id) if 'avLinkId' in clip else [clip]
            ids = {member['clipId'] for member in members}
            if ids & seen:
                continue
            targets.append(clip_id)
            seen.update(ids)
        return targets

    def delete_clips(self, project_id: str, clip_ids: List[str], expected_revision: int) -> Dict[str, Any]:
        """Delete all selected logical targets or persist nothing."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            targets = self._logical_edit_targets(project, clip_ids)
            for clip_id in targets:
                self._delete_clip_in_project(project, clip_id)
            return self._decorate_project(self._save_project(project))

    def split_clips(self, project_id: str, clip_ids: List[str], spec: ClipSplit) -> Dict[str, Any]:
        """Split all logical targets on one loaded model and one commit."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            targets = self._logical_edit_targets(project, clip_ids)
            for clip_id in targets:
                self._split_clip_in_project(project, clip_id, spec)
            return self._decorate_project(self._save_project(project))

    # -- 1.5 reordenar em uma unica revisao -------------------------------

    def reorder_clips(self, project_id: str, spec: ClipReorder) -> Dict[str, Any]:
        """Reordena uma trilha inteira de uma vez.

        Antes cada arrasto gerava um `patch_clip`; com este endpoint um
        rearranjo gera uma unica revisao, entao desfazer volta de uma vez.
        """
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._reorder_clips_in_project(project,spec)
            return self._decorate_project(self._save_project(project))

    def _reorder_clips_in_project(self,project,spec):
        """Reorder without persistence; the caller commits once."""
        wanted=[str(item) for item in spec.clipIds]
        known={c['clipId']:c for c in project['clips'] if c['track']==spec.track}
        if any(cid not in known for cid in wanted):
            raise EditorSuiteError('CLIP_NOT_FOUND','Clipe não encontrado.',404)
        if len(set(wanted))!=len(wanted):
            raise EditorSuiteError('DUPLICATE_CLIP','A ordem possui clipes repetidos.')
        tids={str(known[cid].get('trackId') or spec.track) for cid in wanted}
        if len(tids)!=1:
            raise EditorSuiteError('MIXED_REORDER_TRACKS','Reordene uma faixa concreta por vez.',409)
        tid=next(iter(tids))
        lane=sorted((c for c in known.values() if str(c.get('trackId') or c['track'])==tid),
                    key=lambda c:(c['timelineStart'],c['order'],c['clipId']))
        ordered=[known[cid] for cid in wanted]+[c for c in lane if c['clipId'] not in set(wanted)]
        cursor=min(c['timelineStart'] for c in lane)
        placements=[]
        from .av_links import relation
        for c in ordered:
            if abs(c['timelineStart']-cursor)>1e-6:
                members=relation(project,c['clipId'])
                for member in members:_recusa_travado(member)
                self._edit_member_tracks(project,members)
                placements.append((c['clipId'],round(cursor,6)))
            cursor+=self._clip_output_duration(c)
        if placements:
            from .group_composition import remember_composition_shifts
            remember_composition_shifts(project)
            for cid,start in placements:
                self._patch_clip_in_project(project,cid,ClipPatch(expectedRevision=project['revision'],timelineStart=start))
        self._reflow_video(project)
        return project

    # -- 1.2 desfazer por snapshot revalidado -----------------------------

    def restore_project(self, project_id: str, spec: ProjectRestore) -> Dict[str, Any]:
        """Restaura um snapshot do cliente como uma revisao NOVA.

        Cada clipe passa por `_normalize_clip`: desfazer nao pode ser atalho
        para gravar projeto corrompido.

        As exportações e demais mídias atuais não voltam. A remoção da
        biblioteca restaura só sua identidade registrada; referências de
        clipes podem recuperar mídias do registro interno de removidas.
        """
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            incoming = spec.project
            if not isinstance(incoming, dict):
                raise EditorSuiteError("INVALID_PROJECT", "Snapshot invalido.")
            if str(incoming.get("projectId") or "") != project_id:
                raise EditorSuiteError("INVALID_PROJECT", "O snapshot e de outro projeto.")
            if 'captionDefaultHistoryChange' in incoming:
                from .caption_edit import restored_default
                project=restored_default(project,incoming['captionDefaultHistoryChange'])
            raw_clips = incoming.get("clips")
            if not isinstance(raw_clips, list) or len(raw_clips) > MAX_CLIPS:
                raise EditorSuiteError("INVALID_PROJECT", "Snapshot de clipes invalido.")

            from .asset_usage import restore_media_dependencies
            restore_media_dependencies(project, incoming)

            sequence_state = incoming.get("sequenceState")
            if isinstance(sequence_state, dict):
                sequences = _clone(sequence_state.get("sequences"))
                active_id = str(sequence_state.get("activeSequenceId") or "")
                if not isinstance(sequences, list) or not sequences or any(not isinstance(s, dict) for s in sequences):
                    raise EditorSuiteError("INVALID_PROJECT", "Snapshot de sequencias invalido.")
                ids = [str(s.get("sequenceId") or "") for s in sequences]
                if not all(ids) or len(set(ids)) != len(ids) or active_id not in ids:
                    raise EditorSuiteError("INVALID_PROJECT", "Identificadores de sequencias invalidos.")
                project["sequences"] = sequences
                project["activeSequenceId"] = active_id
                active = next(s for s in sequences if s["sequenceId"] == active_id)
                from .program_source_scope import activate
                activate(project,active)
                project["compositionGroups"] = _clone(active.get("compositionGroups") or [])
                for sequence in sequences:
                    children = sequence.get("clips")
                    if (not isinstance(children, list) or len(children) > MAX_CLIPS
                            or any(not isinstance(c, dict) for c in children)):
                        raise EditorSuiteError("INVALID_PROJECT", "Snapshot da filha invalido.")
                    context = {**project, "activeSequenceId": sequence["sequenceId"],
                               "tracks": sequence.get("tracks") or project.get("tracks")}
                    sequence["clips"] = [self._normalize_clip(context, _clone(c)) for c in children]

            clips: List[Dict[str, Any]] = []
            for raw in raw_clips:
                if not isinstance(raw, dict):
                    continue
                clip_id = str(raw.get("clipId") or "").strip()
                if not clip_id:
                    raise EditorSuiteError("INVALID_PROJECT", "Clipe sem identificador.")
                payload = _clone(raw)
                payload["clipId"] = _safe_id(clip_id, "Clipe")
                clips.append(self._normalize_clip(project, payload))

            project["clips"] = clips
            if sequence_state:
                from .group_composition import sequence_dependencies
                sequence_dependencies(project)
            # Marcadores e regiao voltam junto: entram no mesmo snapshot do
            # desfazer (ver `copilot/task_groups.py`), entao precisam ser
            # restauraveis aqui -- senao o CTRL+Z desfaria o clipe e deixaria
            # o marcador para tras.
            raw_markers = incoming.get("markers")
            if isinstance(raw_markers, list):
                project["markers"] = [
                    {
                        "markerId": _safe_id(str(item.get("markerId") or uuid.uuid4().hex), "Marcador"),
                        "time": round(max(0.0, _float(item.get("time"), 0.0)), 6),
                        "label": str(item.get("label") or "").strip()[:80],
                        "color": str(item.get("color") or "accent")[:20],
                    }
                    for item in raw_markers[:MAX_MARKERS]
                    if isinstance(item, dict)
                ]
            # Faixas voltam junto: mudo/solo/ganho/pan/renomear/reordenar sao
            # edicao do usuario e entram no mesmo snapshot do desfazer (ver
            # `copilot/task_groups.py`). Sem isto, o CTRL+Z devolvia os clipes
            # antigos e deixava a faixa como estava.
            raw_tracks = incoming.get("tracks")
            if isinstance(raw_tracks, list) and raw_tracks:
                tracks: List[Dict[str, Any]] = []
                for item in raw_tracks[:MAX_TRACKS]:
                    if not isinstance(item, dict):
                        continue
                    track_id = str(item.get("trackId") or "").strip()
                    if not track_id:
                        continue
                    # `existing` preserva campos que o snapshot nao conhece.
                    anterior = self._find_track(project, track_id)
                    try:
                        tracks.append(self._normalize_track(_clone(item), anterior))
                    except EditorSuiteError:
                        # Faixa invalida no snapshot nao pode impedir o
                        # desfazer dos clipes: cai fora, o resto volta.
                        continue
                if tracks:
                    project["tracks"] = tracks
            raw_region = incoming.get("region")
            if isinstance(raw_region, dict):
                project["region"] = {
                    key: round(max(0.0, _float(raw_region[key], 0.0)), 6)
                    for key in ("in", "out")
                    if raw_region.get(key) is not None
                }
            name = str(incoming.get("name") or "").strip()
            if name:
                project["name"] = _safe_project_name(name)
            settings = incoming.get("settings")
            if isinstance(settings, dict):
                if settings.get("stillImageDuration", 4.0) is None:
                    raise EditorSuiteError("INVALID_PROJECT", "Duração padrão de imagem inválida.")
                image_defaults = ProjectPatch(expectedRevision=spec.expectedRevision,
                    stillImageDuration=settings.get("stillImageDuration", 4.0))
                project["settings"]["stillImageDuration"] = image_defaults.stillImageDuration
                for field, low, high in (("width", 320, 7680), ("height", 240, 4320)):
                    value = _float(settings.get(field), 0.0)
                    if low <= value <= high:
                        project["settings"][field] = int(value)
                fps = _float(settings.get("fps"), 0.0)
                if 1.0 <= fps <= 120.0:
                    project["settings"]["fps"] = fps
            if 'grade' in incoming:
                from .grade_graph import normalize_grade
                if not isinstance(incoming['grade'],dict):
                    raise EditorSuiteError('INVALID_PROJECT','Correção de cor do snapshot inválida.',422)
                project['grade']=normalize_grade(incoming['grade'])
            return self._decorate_project(self._save_project(project))

    # -- FASE D: ripple, insert, overwrite, join --------------------------

    def _clip_index(self, project: Dict[str, Any], clip_id: str) -> int:
        return next(
            (
                i
                for i, item in enumerate(project.get("clips", []))
                if item.get("clipId") == clip_id
            ),
            -1,
        )

    def _require_clip(
        self, project: Dict[str, Any], clip_id: str
    ) -> tuple[int, Dict[str, Any]]:
        index = self._clip_index(project, clip_id)
        if index < 0:
            raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
        return index, project["clips"][index]

    def _clip_span(self, clip: Dict[str, Any]) -> tuple[float, float]:
        start = _float(clip.get("timelineStart"), 0.0)
        return start, start + self._clip_output_duration(clip)

    def _free_video_start(
        self, project: Dict[str, Any], clip: Dict[str, Any], *, ignore: tuple = ()
    ) -> float:
        """Primeiro instante em que o clipe cabe na trilha principal.

        So o `add_clip` usa isto. Existe porque soltar dois arquivos da
        biblioteca no mesmo ponto da V1 empilharia os dois clipes um em cima
        do outro -- e a V1 e uma trilha, nao uma pilha. O clipe anda para
        frente ate achar espaco; nada e apagado.

        Mover um clipe que JA esta na timeline nao passa por aqui: ali a
        posicao e a que o usuario escolheu (secao 7).
        """
        span = self._clip_output_duration(clip)
        clip_tid = str(clip.get("trackId") or clip.get("track") or "")
        others = sorted(
            self._clip_span(other)
            for other in project.get("clips", [])
            if str(other.get("track") or "") == "video"
            and str(other.get("trackId") or other.get("track") or "") == clip_tid
            and str(other.get("clipId") or "") not in ignore
        )
        start = max(0.0, _float(clip.get("timelineStart"), 0.0))
        moved = True
        while moved:
            moved = False
            for other_start, other_end in others:
                if start < other_end - 1e-6 and start + span > other_start + 1e-6:
                    start = other_end
                    moved = True
        return round(start, 6)

    def _shift_track(
        self,
        project: Dict[str, Any],
        track: str,
        from_time: float,
        delta: float,
        *,
        skip: tuple = (),
        track_ids: Optional[set[str]] = None,
        extra_clip_ids: Optional[set[str]] = None,
    ) -> None:
        """Anda com o que esta em/depois de `from_time` numa trilha.

        Ripple mexe em POSICAO, nunca em `sourceStart`/`sourceEnd`: o trecho
        do arquivo continua o mesmo, so o lugar dele na timeline muda. Foi o
        "nao mudar offsets internos incorretamente" da secao 15.
        """
        if abs(delta) < 1e-12:
            return
        from .group_composition import remember_composition_shifts
        remember_composition_shifts(project)
        for clip in project.get("clips", []):
            if track_ids is not None:
                if (str(clip.get("trackId") or clip.get("track") or "") not in track_ids
                        and clip.get("clipId") not in (extra_clip_ids or ())):
                    continue
            elif str(clip.get("track") or "") != track:
                continue
            if str(clip.get("clipId") or "") in skip:
                continue
            start = _float(clip.get("timelineStart"), 0.0)
            if start >= from_time - 1e-6:
                # Ripple/insert empurra: travado nao anda (e a operacao
                # inteira e recusada, para nao deixar a timeline pela metade).
                _recusa_travado(clip)
                clip["timelineStart"] = max(0.0, start + delta)

    def _edit_member_tracks(self,project,members):
        from .composition_tracks import check_member_tracks
        return check_member_tracks(self,project,members)

    def _edit_track_ids(
        self, project: Dict[str, Any], targets: set[str], use_sync_lock: bool
    ) -> set[str]:
        """Faixas concretas editadas + acompanhantes habilitadas e destravadas."""
        tracks = {str(t["trackId"]): t for t in self._ensure_tracks(project)}
        for tid in targets:
            if tid not in tracks:
                raise EditorSuiteError("TRACK_NOT_FOUND", "Faixa nao encontrada.", 404)
            if tracks[tid].get("locked", False):
                raise EditorSuiteError("TRACK_LOCKED", "A faixa de destino esta travada.")
        return targets | {
            tid for tid, t in tracks.items()
            if use_sync_lock and t.get("syncLock", False) and not t.get("locked", False)
        }

    def _ripple_clip_ids(self, project: Dict[str, Any], tids: set[str], boundary: float) -> set[str]:
        """Enabled/direct lanes plus related members, never their whole lane."""
        from .av_links import expand_ids
        base = [c['clipId'] for c in project.get('clips', [])
                if str(c.get('trackId') or c['track']) in tids and self._clip_span(c)[1] > boundary + 1e-6]
        return set(expand_ids(project, base))

    def _check_ripple_member_collisions(self, project, tids, moving_ids, boundary, delta, skip=()):
        """A forced partner must not run into an independent stationary clip."""
        for clip in project.get('clips', []):
            lane = str(clip.get('trackId') or clip['track'])
            start, end = self._clip_span(clip)
            if clip['clipId'] in skip or clip['clipId'] not in moving_ids or lane in tids or start < boundary - 1e-6:
                continue
            for other in project.get('clips', []):
                if other['clipId'] in moving_ids or other['clipId'] in skip or str(other.get('trackId') or other['track']) != lane:
                    continue
                os, oe = self._clip_span(other)
                before = start < oe - 1e-6 and end > os + 1e-6
                after = start + delta < oe - 1e-6 and end + delta > os + 1e-6
                if after and not before:
                    raise EditorSuiteError('RIPPLE_COLLISION', 'O membro vinculado colidiria com um clipe independente. Ative o Sync Lock da faixa ou ajuste o intervalo.')

    def _close_track_gap(
        self, project: Dict[str, Any], tids: set[str], start: float, end: float
    ) -> float:
        """Fecha somente o vazio comum; nunca corta conteudo nao selecionado.

        Uma faixa acompanhante ocupada limita o deslocamento de TODAS as
        participantes, preservando alinhamento e evitando sobreposicoes.
        """
        moving_ids = self._ripple_clip_ids(project, tids, end)
        followers = [c for c in project.get('clips', [])
                     if c['clipId'] in moving_ids and str(c.get('trackId') or c['track']) not in tids]
        available = end - start
        for clip in project.get("clips", []):
            if str(clip.get("trackId") or clip.get("track") or "") not in tids:
                continue
            cs, ce = self._clip_span(clip)
            if cs < end - 1e-6:
                available = min(available, max(0.0, end - ce))
        # Only the related member follows across a disabled lane. Independent
        # clips stay put, but their occupied time still limits a safe closure.
        for follower in followers:
            fs, _ = self._clip_span(follower)
            lane = str(follower.get('trackId') or follower['track'])
            for other in project.get('clips', []):
                if other['clipId'] in moving_ids or str(other.get('trackId') or other['track']) != lane:
                    continue
                other_start, other_end = self._clip_span(other)
                if other_start < fs - 1e-6:
                    available = min(available, max(0.0, fs - other_end))
        if available > 1e-6:
            self._edit_track_ids(project, {str(c.get('trackId') or c['track']) for c in followers}, False)
            self._shift_track(project, "", end, -available, track_ids=tids, extra_clip_ids=moving_ids)
        return available

    def _retime(
        self,
        clip: Dict[str, Any],
        *,
        timeline_start: Optional[float] = None,
        timeline_end: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Reencaixa o clipe em [start, end) mexendo SO na janela da fonte.

        O arquivo de midia nao e tocado -- edicao nao destrutiva (secao 9).
        """
        old_start, old_end = self._clip_span(clip)
        new_start = old_start if timeline_start is None else max(0.0, _float(timeline_start, old_start))
        new_end = old_end if timeline_end is None else _float(timeline_end, old_end)
        if new_end - new_start < MIN_CLIP_SECONDS:
            new_end = new_start + MIN_CLIP_SECONDS
        head_cut = max(0.0, new_start - old_start)
        tail_cut = max(0.0, old_end - new_end)
        if str(clip.get("track") or "") in ("text", "caption"):
            duration = max(MIN_CLIP_SECONDS, new_end - new_start)
            clip["timelineStart"] = round(new_start, 6)
            clip["duration"] = round(duration, 6)
            clip["sourceStart"] = 0.0
            clip["sourceEnd"] = round(duration, 6)
            return clip
        self._trim_source_window(clip, head_cut, old_end-old_start-tail_cut)
        clip["timelineStart"] = round(new_start, 6)
        return clip

    def _trim_source_window(self, clip: Dict[str, Any], head: float, tail: float) -> None:
        """Tempos de saida -> janela de fonte, incluindo rampa e reverso.

        `head`/`tail` sao offsets de saida em relacao ao clipe ORIGINAL; podem
        ser negativos/apos o fim para uma extensao com handles de midia.
        """
        from .video_sampling import slice_sampling_window, restored_sampling_timing
        from .overlay_window import trim as trim_overlay_window
        trim_overlay_window(clip,head,tail)
        restored = restored_sampling_timing(clip, head, tail)
        slice_sampling_window(clip, head, tail)
        if not clip.get("overlayRenderWindow"):
            clip["keyframes"] = _slice_keyframes(clip.get("keyframes"), head, tail)
        if restored is not None:
            if (len({p['speed'] for p in restored.get('speedRamp', [])}) >= 2
                    or len({p['speed'] for p in _normalize_speed_ramp(clip.get('speedRamp'), clip.get('speed'))}) >= 2):
                clip['retimeAudioMuted'] = True
            clip.update(restored)
            return
        ramp = _normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
        if len({p["speed"] for p in ramp}) >= 2:
            # Um split nao pode reativar o som quando sua metade perde o
            # ultimo ponto da rampa (o renderer silencia rampas variaveis).
            clip["retimeAudioMuted"] = True
        if len(ramp) < 2 or clip.get("freeze"):
            ramp = [{"t": 0.0, "speed": 1.0 if clip.get("freeze")
                     else _normalize_speed(clip.get("speed"))}]

        mapping = ClipTimeMap.from_clip(clip)
        ss = _float(clip.get("sourceStart"), 0)
        if clip.get("freeze"):
            clip["sourceStart"], clip["sourceEnd"] = ss, ss + tail-head
        elif clip.get("reverse"):
            clip["sourceStart"], clip["sourceEnd"] = mapping.source_at(tail, handles=True), mapping.source_at(head, handles=True)
        else:
            clip["sourceStart"], clip["sourceEnd"] = mapping.source_at(head, handles=True), mapping.source_at(tail, handles=True)
        active = next((p["speed"] for p in reversed(ramp) if p["t"] <= head), ramp[0]["speed"])
        shifted = [{"t": 0.0, "speed": active}]
        for point in ramp:
            if head < point['t'] < tail and point['speed'] != shifted[-1]['speed']:
                shifted.append({'t': round(point['t']-head,6), 'speed': point['speed']})
        if len(shifted) >= 2:
            clip["speedRamp"] = shifted
        else:
            clip["speedRamp"] = []
            clip["speed"] = active
        for key in ("sourceStart", "sourceEnd"):
            clip[key] = round(clip[key], 6)
        clip["duration"] = round(clip["sourceEnd"]-clip["sourceStart"], 6)

    def _clip_source_limit(self, project: Dict[str, Any], clip: Dict[str, Any]) -> float:
        """One duration authority for file and nested/composed sources."""
        if clip.get("sequenceId"):
            child = next((s for s in project.get("sequences", [])
                          if s.get("sequenceId") == clip["sequenceId"]), {})
            from .group_composition import COMPOSED_SOURCE_CLOCK, sequence_source_clock
            limit = (sequence_source_clock(child).duration
                     if clip.get("sequenceSourceClock") == COMPOSED_SOURCE_CLOCK
                     else _sequence_duration(child))
        else:
            limit = _float(self._asset(project, clip["assetId"]).get("duration"), 0.0)
        return limit

    def _trim_output_limits(self, project: Dict[str, Any], clip: Dict[str, Any]) -> tuple[float, float]:
        """Offsets de saida dos handles disponiveis, nas duas direcoes.

        A rampa e integrada ate a borda da fonte, inclusive se sua extensao
        atravessa um degrau que antes ficava depois do fim do clipe.
        """
        if clip.get("freeze"):
            return float("-inf"), float("inf")
        ss = _float(clip.get("sourceStart"), 0.0)
        se = _float(clip.get("sourceEnd"), ss + _float(clip.get("duration"), 0.0))
        limit = self._clip_source_limit(project, clip)
        if limit <= 0:
            limit = se
        from .video_sampling import sampling_window
        window = sampling_window(clip)
        if window is not None:
            base = ClipTimeMap.from_clip(window.timing)
            begin, end = (limit, 0.0) if base.reverse else (0.0, limit)
            return ((base.output_at(begin, handles=True)-window.start)/window.rate,
                    (base.output_at(end, handles=True)-window.start)/window.rate)
        ramp = _normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
        first = ramp[0]["speed"] if len(ramp) >= 2 else _normalize_speed(clip.get("speed"))
        before, available = ((limit-se, se) if clip.get("reverse") else (ss, limit-ss))
        if len(ramp) >= 2:
            tail, _ = _speed_ramp_segments(ramp, max(0.0, available))
        else:
            tail = max(0.0, available)/first
        return -max(0.0, before)/first, tail

    def trim_limits(self, project_id: str, clip_id: str) -> Dict[str, Any]:
        """Onde a midia acaba para este clipe (monitor de trim, P328).

        Leitura pura: nao grava projeto e nao cria revisao. Devolve a janela
        de fonte atual, os handles disponiveis em TEMPO DE SAIDA (a mesma
        unidade que `trim_clip_edge` e `ripple_trim` usam) e o instante, na
        timeline, em que cada borda bate no limite da midia.

        O painel do monitor de trim NAO recalcula limite nenhum: ele mostra
        estes numeros. Recalcular no QML daria dois lugares para a regra
        divergirem.
        """
        clip_id = _safe_id(clip_id, "Clipe")
        with self.lock:
            project = self._load_project(project_id)
            _, clip = self._require_clip(project, clip_id)
            start, end = self._clip_span(clip)
            duration = max(0.0, end - start)
            asset = self._asset(project, str(clip.get("assetId") or "")) if clip.get("assetId") else {}
            asset_duration = _float(asset.get("duration"), 0.0)
            timeless = clip.get("track") in ("text", "caption") or asset.get("kind") == "image"
            lo, hi = ((float("-inf"), float("inf")) if timeless
                      else self._trim_output_limits(project, clip))
            source_start = _float(clip.get("sourceStart"), 0.0)
            source_end = _float(clip.get("sourceEnd"),
                                source_start + _float(clip.get("duration"), 0.0))
            # Fonte das bordas: o instante do arquivo que aparece na entrada e
            # na saida do trecho (no reverso, a entrada e o FIM do arquivo).
            try:
                mapping = ClipTimeMap.from_clip(clip)
                source_at_in = mapping.source_at(0.0, handles=True)
                source_at_out = mapping.source_at(duration, handles=True)
            except Exception:  # noqa: BLE001 - janela invalida: devolve a bruta
                source_at_in, source_at_out = source_start, source_end
            if clip.get("sequenceId"):
                limit_kind = "sequence"
                limit_in_source = limit_out_source = -1.0
            elif timeless:
                limit_kind = "none"
                limit_in_source = limit_out_source = -1.0
            else:
                limit_kind = "asset"
                if clip.get("reverse"):
                    limit_in_source, limit_out_source = asset_duration, 0.0
                else:
                    limit_in_source, limit_out_source = 0.0, asset_duration
            ramp = _normalize_speed_ramp(clip.get("speedRamp"), clip.get("speed"))
            return {
                "clipId": clip_id,
                "assetId": str(clip.get("assetId") or ""),
                "assetDuration": asset_duration,
                "kind": str(asset.get("kind") or ""),
                "timelineStart": start,
                "timelineEnd": end,
                "outputDuration": duration,
                "sourceStart": source_start,
                "sourceEnd": source_end,
                "sourceDuration": max(0.0, source_end - source_start),
                "sourceAtIn": source_at_in,
                "sourceAtOut": source_at_out,
                # `lo`/`hi` sao o OFFSET DE SAIDA das bordas no limite da
                # midia: `lo` <= 0 e a borda de entrada recua ate la; `hi` >=
                # a duracao e a borda de saida avanca ate la. O que sobra de
                # arquivo e a diferenca entre o offset atual e o limite.
                "handleBefore": max(0.0, -lo) if lo != float("-inf") else 0.0,
                "handleAfter": max(0.0, hi - duration) if hi != float("inf") else 0.0,
                # Instantes (na timeline) em que cada borda bate na midia.
                "limitInTime": (start + lo) if lo != float("-inf") else start,
                "limitOutTime": (start + hi) if hi != float("inf") else end,
                "limitInSource": limit_in_source,
                "limitOutSource": limit_out_source,
                "limitKind": limit_kind,
                "timeless": bool(timeless),
                "reverse": bool(clip.get("reverse")),
                "freeze": bool(clip.get("freeze")),
                "hasRamp": len({p["speed"] for p in ramp}) >= 2,
                "speed": _normalize_speed(clip.get("speed")),
                "minDuration": MIN_CLIP_SECONDS,
            }

    def trim_clip_edge(self, project_id: str, clip_id: str, spec: ClipEdgeTrim) -> Dict[str, Any]:
        """Trim normal: janela de saida, curvas e fonte em uma revisao.

        Extensoes param nos handles da fonte; o restante da timeline conserva
        suas posicoes. Ripple e uma operacao distinta.
        """
        clip_id = _safe_id(clip_id, "Clipe")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            changed = self._trim_clip_edge_in_project(project,clip_id,spec)
            return self._decorate_project(self._save_project(project) if changed else project)

    def _trim_clip_edge_in_project(self, project, clip_id, spec):
        """Shared trim policy; caller holds the lock and commits exactly once."""
        if any(c.get('clipId') == clip_id and 'avLinkId' in c for c in project['clips']):
            from .av_links import edit_pair
            before=project['clips']
            edit_pair(self, project, clip_id, 'trim', spec, persist=False)
            return project['clips'] != before
        index, clip = self._require_clip(project, clip_id)
        _recusa_travado(clip)
        self._edit_member_tracks(project,[clip])
        start, end = self._clip_span(clip)
        requested = float(spec.atSeconds)
        head, tail = 0.0, end-start
        asset = next((a for a in project.get("assets", [])
                      if a.get("assetId") == clip.get("assetId")), {})
        timeless = clip["track"] in ("text", "caption") or asset.get("kind") == "image"
        lo, hi = (float("-inf"), float("inf")) if timeless else self._trim_output_limits(project, clip)
        if spec.edge == "start":
            head = max(lo, min(requested-start, tail-MIN_CLIP_SECONDS))
        else:
            tail = min(hi, max(requested-start, MIN_CLIP_SECONDS))
        if tail-head < MIN_CLIP_SECONDS-1e-6:
            raise EditorSuiteError("INVALID_DURATION", "O clipe ficaria curto demais.")
        if abs(head) < 1e-6 and abs(tail-(end-start)) < 1e-6:
            return False
        payload = _clone(clip)
        if timeless:
            payload["keyframes"] = _slice_keyframes(clip.get("keyframes"), head, tail)
            payload["sourceStart"] = 0.0
            payload["sourceEnd"] = payload["duration"] = round(tail-head, 6)
        else:
            self._trim_source_window(payload, head, tail)
        payload["timelineStart"] = round(start+head, 6)
        project["clips"][index] = self._normalize_clip(project, payload)
        return True

    def ripple_delete(self, project_id: str, clip_id: str, spec: ClipRipple) -> Dict[str, Any]:
        """Close intervals in each owning source, with a single project commit."""
        from .composition_ripple import run_operation
        clip_id=_safe_id(clip_id,'Clipe')
        with self.lock:
            project=self._load_project(project_id)
            self._check_revision(project,spec.expectedRevision)
            result,changed=run_operation(self,project,'delete',clip_id,spec)
            return self._decorate_project(self._save_project(result) if changed else project)

    def _ripple_delete_in_project(self, project, clip_id, spec):
        from .av_links import expand_ids
        linked = any(c.get('clipId') == clip_id and 'avLinkId' in c for c in project['clips'])
        if spec.useSyncLock or spec.clipIds or linked:
            ids = {_safe_id(cid, "Clipe") for cid in (spec.clipIds or [clip_id])}
            ids.add(clip_id)
            ids = set(expand_ids(project, ids))
            selected = [self._require_clip(project, cid)[1] for cid in ids]
            for item in selected:
                _recusa_travado(item)
            intervals = []
            for item in sorted(selected, key=lambda c: self._clip_span(c)[0]):
                start, end = self._clip_span(item)
                tid = str(item.get("trackId") or item.get("track"))
                self._edit_track_ids(project, {tid}, False)
                if intervals and start <= intervals[-1][1] + 1e-6:
                    prev_start, prev_end, prev_tids = intervals[-1]
                    intervals[-1] = (prev_start, max(prev_end, end), prev_tids | {tid})
                else:
                    intervals.append((start, end, {tid}))
            project["clips"] = [c for c in project["clips"] if c.get("clipId") not in ids]
            # Um unico save/historico. Intervalos sobrepostos fecham uma vez.
            for start, end, targets in reversed(intervals):
                if spec.tracks:
                    targets |= {str(t["trackId"]) for t in project["tracks"]
                                if t["kind"] in spec.tracks and not t.get("locked", False)}
                tids = self._edit_track_ids(project, targets, spec.useSyncLock)
                self._close_track_gap(project, tids, start, end)
            return project
        index, clip = self._require_clip(project, clip_id)
        # Ripple EXCLUI: clipe travado nao sai do lugar.
        _recusa_travado(clip)
        self._edit_member_tracks(project,[clip])
        track = str(clip.get("track") or "")
        _, end = self._clip_span(clip)
        span = self._clip_output_duration(clip)
        tracks = [name for name in (spec.tracks or [track]) if name in TRACKS] or [track]
        project["clips"].pop(index)
        for name in tracks:
            self._shift_track(project, name, end, -span)
        return project

    def ripple_delete_owner(self,project_id,owner_id,spec):
        from .composition_ripple import run_operation
        with self.lock:
            project=self._load_project(project_id);self._check_revision(project,spec.expectedRevision)
            result,changed=run_operation(self,project,'owner',owner_id,spec)
            return self._decorate_project(self._save_project(result) if changed else project)

    def ripple_trim(self, project_id: str, clip_id: str, spec: ClipRippleTrim) -> Dict[str, Any]:
        """Trim a source member and move its local synchronized followers."""
        from .composition_ripple import run_operation
        clip_id=_safe_id(clip_id,'Clipe')
        with self.lock:
            project=self._load_project(project_id)
            self._check_revision(project,spec.expectedRevision)
            result,changed=run_operation(self,project,'trim',clip_id,spec)
            return self._decorate_project(self._save_project(result) if changed else project)

    def _ripple_trim_in_project(self, project, clip_id, spec):
        if any(c.get('clipId') == clip_id and 'avLinkId' in c for c in project['clips']):
            from .av_links import edit_pair
            return edit_pair(self, project, clip_id, 'ripple_trim', spec, persist=False)
        index, clip = self._require_clip(project, clip_id)
        _recusa_travado(clip)
        tids = self._edit_track_ids(project, {str(clip.get("trackId") or clip.get("track"))},
                                   spec.useSyncLock)
        start, end = self._clip_span(clip)
        requested = float(spec.atSeconds)
        delta = requested - end if spec.edge == "end" else start - requested
        if abs(delta)<1e-12:return project
        payload = _clone(clip)
        from .video_sampling import ensure_sampling_window
        ensure_sampling_window(payload)
        asset = next((a for a in project.get("assets", [])
                      if a.get("assetId") == clip.get("assetId")), {})
        if clip["track"] in ("text", "caption") or asset.get("kind") == "image":
            payload["duration"] = end - start + delta
        else:
            head = 0.0 if spec.edge == "end" else requested-start
            tail = requested-start if spec.edge == "end" else end-start
            self._trim_source_window(payload, head, tail)
            source_start = _float(payload.get("sourceStart"), 0.0)
            source_end = _float(payload.get("sourceEnd"), 0.0)
            limit = _float(asset.get("duration"), 0.0)
            if source_start < -1e-6 or (not payload.get("freeze") and limit > 0 and source_end > limit + 1e-6):
                raise EditorSuiteError("TRIM_SOURCE_LIMIT", "O trim ultrapassa o limite da midia.")
            payload["duration"] = source_end - source_start
        if end - start + delta < MIN_CLIP_SECONDS:
            raise EditorSuiteError("INVALID_DURATION", "O clipe ficaria curto demais.")
        updated = self._normalize_clip(project, payload)
        updated['timelineStart']=clip['timelineStart']
        # A normalizacao pode aplicar limites; nunca deslocar por um delta
        # diferente da variacao real de duracao do clipe.
        delta = self._clip_output_duration(updated) - self._clip_output_duration(clip)
        from .av_links import tail_relation
        moving_ids = self._ripple_clip_ids(project, tids, end + min(delta, 0))
        self._edit_track_ids(project, {str(c.get('trackId') or c['track']) for c in project['clips']
                                     if c['clipId'] in moving_ids}, False)
        extras = []
        links = {}
        for other in project["clips"]:
            if other.get("clipId") == clip_id:
                continue
            if other['clipId'] not in moving_ids:
                continue
            cs, ce = self._clip_span(other)
            if delta < 0 and cs < end - 1e-6 and ce > end + delta + 1e-6:
                raise EditorSuiteError("RIPPLE_COLLISION", "Outra faixa ocupa o trecho a fechar. Desative seu Sync Lock ou extraia o intervalo.")
            if delta > 0 and cs < end - 1e-6 and ce > end + 1e-6:
                _recusa_travado(other)
                ensure_sampling_window(other)
                tail = _clone(other)
                tail["clipId"] = uuid.uuid4().hex
                tail["createdAt"] = _now_iso()
                tail["transitionIn"] = None
                tail_relation(tail, other, links)
                self._retime(other, timeline_end=end)
                extras.append(self._retime(tail, timeline_start=end))
        if len(project["clips"]) + len(extras) > MAX_CLIPS:
            raise EditorSuiteError("TOO_MANY_CLIPS", "Limite de clipes atingido.")
        project["clips"].extend(extras)
        project["clips"][index] = updated
        moving_ids.update(c['clipId'] for c in extras)
        self._check_ripple_member_collisions(project, tids, moving_ids, end, delta, skip=(clip_id,))
        self._shift_track(project, "", end, delta, skip=(clip_id,), track_ids=tids, extra_clip_ids=moving_ids)
        return project

    def ripple_delete_gap(self, project_id: str, spec: GapRipple) -> Dict[str, Any]:
        """Close a gap on the root or an explicitly addressed source track."""
        from .composition_ripple import run_operation
        with self.lock:
            project=self._load_project(project_id)
            self._check_revision(project,spec.expectedRevision)
            result,changed=run_operation(self,project,'gap',None,spec)
            return self._decorate_project(self._save_project(result) if changed else project)

    def _ripple_delete_gap_in_project(self, project, spec):
        track = str(spec.track)
        tids = None
        if spec.trackId or spec.useSyncLock:
            tid = str(spec.trackId or track)
            tids = self._edit_track_ids(project, {tid}, spec.useSyncLock)
            if self._find_track(project, tid)["kind"] != track:
                raise EditorSuiteError("INVALID_TRACK", "Tipo de faixa incompativel.")
        at = max(0.0, _float(spec.atSeconds, 0.0))
        spans = sorted(
            self._clip_span(clip)
            for clip in project.get("clips", [])
            if str(clip.get("track") or "") == track
            and (tids is None or str(clip.get("trackId") or track) == tid)
        )
        if not spans:
            raise EditorSuiteError("EMPTY_TRACK", "Esta trilha nao tem clipes.")
        # Uniao dos spans: um clipe curto sobre outro longo nao cria vazio.
        merged = []
        for start, end in spans:
            if merged and start <= merged[-1][1] + 1e-6:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        spans = merged
        gap_start, gap_end, found = 0.0, 0.0, False
        if at < spans[0][0] - 1e-6:
            gap_start, gap_end, found = 0.0, spans[0][0], True
        else:
            for left, right in zip(spans, spans[1:], strict=False):
                if left[1] - 1e-6 <= at < right[0] - 1e-6:
                    gap_start, gap_end, found = left[1], right[0], True
                    break
        length = gap_end - gap_start
        if not found or length <= MIN_CLIP_SECONDS:
            raise EditorSuiteError("NO_GAP", "Nao ha vazio nesta posicao.")
        if tids is None:
            self._shift_track(project, track, gap_end, -length)
        elif self._close_track_gap(project, tids, gap_start, gap_end) <= 1e-6:
            raise EditorSuiteError("GAP_OCCUPIED", "Uma faixa com Sync Lock ocupa este vazio.")
        return project

    def extract_range(self, project_id: str, spec: ClipExtractRange) -> Dict[str, Any]:
        """Apply one interval edit to root or an explicit source namespace."""
        from .composition_interval import edit
        with self.lock:
            project=self._load_project(project_id);self._check_revision(project,spec.expectedRevision)
            if not spec.compositionPath and not spec.trackIds and not spec.tracks:
                from .program_splice import extract_ruler
                result,changed=extract_ruler(self,project,spec.atSeconds,spec.atSeconds+spec.duration)
            else:
                result,changed=edit(self,project,'extract',spec)
            return self._decorate_project(self._save_project(result) if changed else project)

    def get_default_transition(self, project_id: str) -> Dict[str, Any]:
        """Item 88: transicao padrao do projeto (cross dissolve por padrao)."""
        from .transitions_registry import normalize_transition_v2

        project = self._load_project(project_id)
        bruto = (project.get("settings") or {}).get("defaultTransition")
        descritor = normalize_transition_v2(bruto) or normalize_transition_v2(
            {"type": "cross_dissolve", "duration": 0.6}
        )
        return {"transition": descritor}

    def set_default_transition(
        self, project_id: str, spec: DefaultTransition
    ) -> Dict[str, Any]:
        """Item 88: define a transicao que o atalho aplica."""
        from .transitions_registry import normalize_transition_v2

        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            descritor = normalize_transition_v2(
                {
                    "type": spec.type,
                    "duration": spec.duration,
                    "direction": spec.direction,
                    "alignment": spec.alignment,
                    "easing": spec.easing,
                }
            )
            if descritor is None:
                raise EditorSuiteError(
                    "INVALID_TRANSITION", "Transicao padrao invalida.", 422
                )
            project.setdefault("settings", {})["defaultTransition"] = descritor
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved), "transition": descritor}

    def unlink_source_av(self, project_id: str, clip_id: str, expected_revision: int) -> Dict[str, Any]:
        from .av_links import unlink
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            return unlink(self, project, clip_id)

    def _restore_av_unlink_history(self, project_id: str, expected_revision: int,
                                   change: Dict[str, Any]) -> Dict[str, Any]:
        # Only trusted in-session TaskHistory calls this; public ProjectRestore
        # retains strict relation validation and has no bypass flag.
        from .av_links import restore_unlink_history
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            return restore_unlink_history(self, project, change)

    def assemble_source_av(self, project_id: str, spec: SourceAVAssembly) -> Dict[str, Any]:
        """Atomic assembly into concrete video and audio lanes."""
        from .source_av import assemble_source_av
        return assemble_source_av(self, project_id, spec)

    def copy_source_clips_at(self, project_id, snapshots, at, expected_revision, compositions=None):
        from .av_links import copy_at
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            return copy_at(self, project, snapshots, at, compositions)

    def insert_clip(self, project_id: str, spec: ClipInsert) -> Dict[str, Any]:
        """Apply one interval edit to root or an explicit source namespace."""
        from .composition_interval import edit
        with self.lock:
            project=self._load_project(project_id);self._check_revision(project,spec.expectedRevision)
            result,changed=edit(self,project,'insert',spec)
            return self._decorate_project(self._save_project(result) if changed else project)

    def overwrite_clip(self, project_id: str, spec: ClipOverwrite) -> Dict[str, Any]:
        """Apply one interval edit to root or an explicit source namespace."""
        from .composition_interval import edit
        with self.lock:
            project=self._load_project(project_id);self._check_revision(project,spec.expectedRevision)
            result,changed=edit(self,project,'overwrite',spec)
            return self._decorate_project(self._save_project(result) if changed else project)

    def _merge_join_members(self, project: Dict[str, Any], clips: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Prepare one compatible lane without writing or consuming members."""
        track = str(clips[0].get("track") or "")
        track_id = str(clips[0].get("trackId") or track)
        if any(str(clip.get("track") or "") != track
               or str(clip.get("trackId") or clip.get("track") or "") != track_id
               for clip in clips):
            raise EditorSuiteError(
                "JOIN_TRACK_MISMATCH", "So da para juntar clipes da mesma trilha."
            )
        ignored = {"clipId", "timelineStart", "sourceStart", "sourceEnd", "duration",
                     "order", "avLinkId", "createdAt", "updatedAt"}
        if track in ("text", "caption"):
            ignored.add("text")
        else:
            # These settings have more specific, established refusal codes.
            ignored.update(("assetId", "speed"))
        if any(c.get("keyframes") or c.get("speedRamp") or c.get("reverse") or c.get("freeze") for c in clips):
            raise EditorSuiteError("JOIN_TEMPORAL_UNSUPPORTED",
                "A junção com animação ou remapeamento de tempo exige manter os cortes separados.")
        reference = {key: value for key, value in clips[0].items() if key not in ignored}
        if any({key: value for key, value in c.items() if key not in ignored} != reference for c in clips[1:]):
            raise EditorSuiteError("JOIN_PROPERTIES_MISMATCH",
                "Os trechos têm ajustes diferentes. Uniformize volume, efeitos e demais ajustes antes de juntar.")
        merged = _clone(clips[0])
        if track in ("text", "caption"):
            merged["text"] = " ".join(
                str(clip.get("text") or "").strip() for clip in clips
            ).strip()
            merged["duration"] = round(
                sum(_float(clip.get("duration"), 0.0) for clip in clips), 6
            )
            merged["sourceStart"] = 0.0
            merged["sourceEnd"] = merged["duration"]
        else:
            asset_id = str(clips[0].get("assetId") or "")
            if any(str(clip.get("assetId") or "") != asset_id for clip in clips):
                raise EditorSuiteError(
                    "JOIN_DIFFERENT_SOURCE",
                    "So da para juntar trechos do mesmo arquivo.",
                )
            speed = _normalize_speed(clips[0].get("speed"))
            if any(abs(_normalize_speed(clip.get("speed")) - speed) > 1e-9 for clip in clips):
                raise EditorSuiteError(
                    "JOIN_SPEED_MISMATCH",
                    "Os trechos estao em velocidades diferentes.",
                )
            for left, right in zip(clips, clips[1:], strict=False):
                _, left_end = self._clip_span(left)
                right_start = _float(right.get("timelineStart"), 0.0)
                if abs(left_end - right_start) > JOIN_TOLERANCE:
                    raise EditorSuiteError(
                        "JOIN_NOT_CONTIGUOUS",
                        "Os trechos precisam estar encostados na timeline.",
                    )
                if (
                    abs(
                        _float(right.get("sourceStart"), 0.0)
                        - _float(left.get("sourceEnd"), 0.0)
                    )
                    > JOIN_TOLERANCE
                ):
                    raise EditorSuiteError(
                        "JOIN_SOURCE_GAP",
                        "Os trechos nao sao continuos no arquivo de origem.",
                    )
            merged["sourceEnd"] = round(_float(clips[-1].get("sourceEnd"), 0.0), 6)
            merged["duration"] = round(
                max(MIN_CLIP_SECONDS, merged["sourceEnd"] - _float(merged.get("sourceStart"), 0.0)),
                6,
            )
        return self._normalize_clip(project, merged)

    def join_clips(self, project_id: str, spec: ClipJoin) -> Dict[str, Any]:
        """Join compatible clips or complete A/V pairs in one validated commit."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            ids = [str(item) for item in spec.clipIds]
            if len(ids) < 2:
                raise EditorSuiteError("JOIN_TOO_FEW", "Escolha ao menos dois trechos.")
            if len(set(ids)) != len(ids):
                raise EditorSuiteError("DUPLICATE_CLIP", "A seleção possui clipes repetidos.")
            selected = [self._require_clip(project, cid)[1] for cid in ids]
            from .av_links import _editable, relation
            if any("avLinkId" in c for c in selected):
                if any("avLinkId" not in c for c in selected):
                    raise EditorSuiteError("JOIN_AV_SELECTION_MISMATCH",
                        "Selecione somente pares A/V completos para esta junção.")
                groups = {}
                for clip in selected:
                    members = relation(project, clip["clipId"])
                    groups.setdefault(clip["avLinkId"], members)
                if len(groups) < 2:
                    raise EditorSuiteError("JOIN_TOO_FEW", "Selecione ao menos dois pares A/V.")
                ordered = sorted(groups.values(), key=lambda pair: _float(pair[0].get("timelineStart"), 0))
                clips = [c for pair in ordered for c in pair]
                _editable(self, project, clips)
                lanes = [[next(c for c in pair if c["avLinkRole"] == role) for pair in ordered]
                         for role in ("video", "audio")]
                merged = [self._merge_join_members(project, lane) for lane in lanes]
                # Each retained member belongs to the same first relation.
                assert merged[0]["avLinkId"] == merged[1]["avLinkId"]
            else:
                clips = sorted(selected, key=lambda c: _float(c.get("timelineStart"), 0))
                _editable(self, project, clips)
                merged = [self._merge_join_members(project, clips)]
            remove = {c["clipId"] for c in clips}
            project["clips"] = [c for c in project.get("clips", []) if c.get("clipId") not in remove] + merged
            return self._decorate_project(self._save_project(project))

    # -- FASE E: marcadores e regiao In/Out -------------------------------

    def export_markers_csv(self, project_id: str, output_path: str,
                           *, overwrite: bool = False) -> Dict[str, Any]:
        from .marker_report import export_marker_csv

        with self.lock:
            project = self._load_project(project_id)
            return export_marker_csv(project, output_path, protected_root=self.root,
                                     overwrite=overwrite)

    def add_marker(self, project_id: str, spec: MarkerCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            markers = project.setdefault("markers", [])
            if not isinstance(markers, list):
                markers = project["markers"] = []
            if len(markers) >= MAX_MARKERS:
                raise EditorSuiteError("TOO_MANY_MARKERS", "Limite de marcadores atingido.")
            kind = str(spec.kind or "sequence")
            clip_id = str(spec.clipId or "").strip()
            if clip_id:
                # Marcador de clipe: o clipe tem de existir, senao o marcador
                # aponta para nada e some na proxima edicao.
                if not any(
                    str(item.get("clipId") or "") == clip_id
                    for item in project.get("clips", [])
                ):
                    raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            else:
                # Sem clipId nao existe marcador de clipe: cai para sequencia.
                if kind == "clip":
                    kind = "sequence"
            marker: Dict[str, Any] = {
                "markerId": uuid.uuid4().hex,
                "time": round(max(0.0, _float(spec.time, 0.0)), 6),
                "label": str(spec.label or "").strip()[:80],
                "color": str(spec.color or "accent")[:20],
                "kind": kind if kind in MARKER_KINDS else "sequence",
                "description": str(spec.description or "").strip()[:2000],
            }
            if clip_id:
                marker["clipId"] = clip_id
            duration = _float(spec.duration, 0.0)
            if duration > 0:
                marker["duration"] = round(duration, 6)
            url = str(spec.url or "").strip()
            if url:
                marker["url"] = url[:2048]
            status = str(spec.status or ("pending" if kind == "review" else ""))
            if status in MARKER_STATUSES:
                marker["status"] = status
            markers.append(marker)
            markers.sort(key=lambda item: _float(item.get("time"), 0.0))
            return self._decorate_project(self._save_project(project))

    def patch_marker(
        self, project_id: str, marker_id: str, patch: MarkerPatch
    ) -> Dict[str, Any]:
        """Edita um marcador existente (item 22: nome, cor, descricao...)."""
        marker_id = _safe_id(marker_id, "Marcador")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, patch.expectedRevision)
            markers = project.get("markers") or []
            index = next(
                (
                    i
                    for i, item in enumerate(markers)
                    if str(item.get("markerId") or "") == marker_id
                ),
                -1,
            )
            if index < 0:
                raise EditorSuiteError("MARKER_NOT_FOUND", "Marcador nao encontrado.", 404)
            marker = dict(markers[index])
            payload = patch.model_dump(exclude_none=True)
            payload.pop("expectedRevision", None)
            clear_duration = bool(payload.pop("clearDuration", False))
            for key in ("time", "label", "color", "kind", "duration", "description", "url", "status"):
                if key not in payload:
                    continue
                value = payload[key]
                if key == "time":
                    marker["time"] = round(max(0.0, _float(value, 0.0)), 6)
                elif key == "kind":
                    marker["kind"] = str(value) if str(value) in MARKER_KINDS else "sequence"
                elif key == "duration":
                    if _float(value, 0.0) > 0:
                        marker["duration"] = round(_float(value, 0.0), 6)
                elif key == "label":
                    marker["label"] = str(value or "").strip()[:80]
                elif key == "color":
                    marker["color"] = str(value or "accent")[:20]
                elif key == "description":
                    marker["description"] = str(value or "").strip()[:2000]
                elif key == "url":
                    marker["url"] = str(value or "").strip()[:2048]
                elif key == "status":
                    texto = str(value or "").strip().lower()
                    if texto in MARKER_STATUSES:
                        marker["status"] = texto
            if clear_duration:
                marker.pop("duration", None)
            markers[index] = marker
            markers.sort(key=lambda item: _float(item.get("time"), 0.0))
            return self._decorate_project(self._save_project(project))

    def get_project_notes(self, project_id: str) -> Dict[str, Any]:
        """Item 374: anotacoes livres do projeto."""
        project = self._load_project(project_id)
        return {"notes": str(project.get("notes") or "")}

    def set_project_notes(self, project_id: str, spec: ProjectNotes) -> Dict[str, Any]:
        """Item 374: grava as anotacoes livres do projeto."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            project["notes"] = str(spec.notes or "")[:20000]
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved)}

    def remove_marker(
        self, project_id: str, marker_id: str, expected_revision: int
    ) -> Dict[str, Any]:
        marker_id = _safe_id(marker_id, "Marcador")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            markers = project.get("markers") or []
            remaining = [item for item in markers if item.get("markerId") != marker_id]
            if len(remaining) == len(markers):
                raise EditorSuiteError("MARKER_NOT_FOUND", "Marcador nao encontrado.", 404)
            project["markers"] = remaining
            return self._decorate_project(self._save_project(project))

    def set_region(self, project_id: str, spec: RegionPatch) -> Dict[str, Any]:
        """Regiao In/Out: dois pontos de encaixe e a area de preview."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            region = project.get("region") if isinstance(project.get("region"), dict) else {}
            for key, value in (("in", spec.regionIn), ("out", spec.regionOut)):
                if value is None:
                    region.pop(key, None)
                else:
                    region[key] = round(max(0.0, _float(value, 0.0)), 6)
            if (
                region.get("in") is not None
                and region.get("out") is not None
                and region["out"] < region["in"]
            ):
                region["in"], region["out"] = region["out"], region["in"]
            project["region"] = region
            return self._decorate_project(self._save_project(project))

