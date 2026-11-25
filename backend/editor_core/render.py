"""Render, preview e exportacao com FFmpeg, handoff CapCut."""

from __future__ import annotations

import logging
import math
import errno
import tempfile
import time
from typing import Tuple

from .common import *  # noqa: F401,F403
from .grade_graph import build_grade_filters, normalize_grade
from .color_graph import normalize_color_management
from .color_pipeline import (
    HDR_TRANSFERS,
    effective_pipeline,
    is_high_bit_depth,
    output_color_spec,
    read_color_info,
    resolve_profile,
    source_filters as input_source_filters,
)
from .track_mattes import layer_mattes
from .mask_graph import scale_mask
from .overlay_graph import (
    build_overlay_graph,
    overlay_spec_params,
)
from .render_graph import (
    apply_adjustment_layers,
    build_audio_sources,
    build_submix_graph,
    build_video_graph,
    build_video_track_layers,
    chain_audio,
    clip_chain_timing,
    delay_audio,
    effects_filter,
    gap_before,
    has_free_overlap,
    timeline_time_map,
    to_output_time,
    transition_durations,
    transition_chain_ranges,
)
from .submix import submix_do_track
from .preview_cache import PreviewCanceled, eligible as _cache_eligible, render_cached_preview
from .cache_policy import prune_preview_cache, render_work_lock
from .export_size import video_budget_kbps

__all__ = ["RenderMixin"]

_log = logging.getLogger(__name__)


def _output_color_filter(project):
    """Converter a matriz YCbCr e identificá-la no quadro codificado.

    Sem identificação, FFmpeg e o shader D3D11 do Qt podem interpretar os
    mesmos bytes de formas distintas. A conversão acompanha a saída escolhida
    no gerenciamento de cor; não presume primárias ou transferência da fonte.
    """
    grade = normalize_grade(project.get("grade"))
    if cp := effective_pipeline(grade):
        return output_color_spec(cp)['filter']
    management = normalize_color_management(grade.get("colorManagement"))
    space = management["output"] if grade["enabled"] and management["enabled"] else "bt709"
    matrix, tag = {
        "bt470m": ("fcc", "fcc"),
        "bt470bg": ("bt601", "bt470bg"),
        "bt601-6-525": ("bt601", "smpte170m"),
        "bt601-6-625": ("bt601", "bt470bg"),
        "bt709": ("bt709", "bt709"),
        "smpte170m": ("bt601", "smpte170m"),
        "smpte240m": ("smpte240m", "smpte240m"),
        "bt2020": ("bt2020", "bt2020nc"),
    }[space]
    return (f"scale=iw:ih:in_color_matrix=auto:out_color_matrix={matrix}:out_range=tv,"
            f"format=yuv420p,setparams=range=limited:colorspace={tag}")


def _track_audio_gain(
    project: Dict[str, Any], clip: Dict[str, Any]
) -> tuple[float, float, bool, bool]:
    """(volume, pan, muted, solo) da FAIXA de um clipe (itens 58/59).

    O ganho da faixa MULTIPLICA o do clipe: a faixa e o fader da mesa e o
    clipe e o ajuste fino. Procura pela `trackId` e cai no `kind` quando o
    clipe ainda nao foi normalizado (projeto antigo).
    """
    tracks = project.get("tracks") or []
    tid = str(clip.get("trackId") or clip.get("track") or "")
    track = next((t for t in tracks if str(t.get("trackId")) == tid), None)
    if track is None:
        kind = str(clip.get("track") or "")
        track = next((t for t in tracks if str(t.get("kind")) == kind), None)
    if not track:
        return 1.0, 0.0, False, False
    return (
        _float(track.get("volume"), 1.0),
        _float(track.get("pan"), 0.0),
        bool(track.get("muted")),
        bool(track.get("solo")),
    )


def _janela_regiao(project: Dict[str, Any]) -> tuple[float, float]:
    """Item 364: janela In/Out da timeline, em segundos cronologicos.

    A regiao vem de `project["region"]` ({"in", "out"}), a mesma que o
    playhead marca com I/O. Levanta REGION_EMPTY quando falta um dos pontos
    ou quando a janela e minima -- o chamador decide onde validar.
    """
    region = project.get("region") if isinstance(project.get("region"), dict) else {}
    inicio = _float(region.get("in"), -1.0)
    fim = _float(region.get("out"), -1.0)
    if inicio < 0.0 or fim < 0.0 or fim - inicio < 0.04:
        raise EditorSuiteError(
            "REGION_EMPTY",
            "Defina a regiao In/Out da timeline antes de exportar so ela.",
            422,
        )
    return inicio, fim


def _faixa_do_clipe(
    project: Dict[str, Any], clip: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """A FAIXA (track def) de um clipe, para `submix_do_track`.

    Mesma procura do `_track_audio_gain` (por `trackId`, caindo no `kind`
    em projeto antigo), mas devolve o dict da faixa em vez do ganho.
    `None` = o chamador usa o bus master (ver o `if faixa else "master"`).
    """
    tracks = project.get("tracks") or []
    tid = str(clip.get("trackId") or clip.get("track") or "")
    track = next((t for t in tracks if str(t.get("trackId")) == tid), None)
    if track is None:
        kind = str(clip.get("track") or "")
        track = next((t for t in tracks if str(t.get("kind")) == kind), None)
    return track


# Item 273: formatos de imagem da exportacao de quadro. O codec e explicito
# para nao depender do muxer adivinhar pela extensao.
_STILL_FORMATS: Dict[str, Dict[str, str]] = {
    "png": {"ext": "png", "codec": "png", "format": "image2"},
    "jpeg": {"ext": "jpg", "codec": "mjpeg", "format": "image2"},
    "tiff": {"ext": "tiff", "codec": "tiff", "format": "image2"},
}


def _still_format(raw: Any) -> Dict[str, str]:
    chave = str(raw or "png").strip().lower()
    if chave not in _STILL_FORMATS:
        raise EditorSuiteError(
            "INVALID_FRAME_FORMAT",
            "Formato de imagem desconhecido (use png, jpeg ou tiff).",
            422,
            chave,
        )
    return _STILL_FORMATS[chave]


class RenderMixin:
    @staticmethod
    def _stacked_clip_effects(
        project: Dict[str, Any], clip: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Pilha COMPOSTA do clipe (itens 15/78/80): mestre + clipe + trilha.

        Ordem de aplicacao: o MESTRE (asset) primeiro — nasce na fonte e vale
        para todas as instancias; o CLIPE no meio (ajuste fino da instancia);
        a TRILHA por ultimo (look global da faixa). A normalizacao final
        acontece no grafo (`normalize_effects`); aqui so empilha, sem levantar.
        """
        assets = project.get("assets") or []
        aid = str(clip.get("assetId") or "")
        asset = next((a for a in assets if str(a.get("assetId")) == aid), None)
        faixa = _faixa_do_clipe(project, clip)
        pilha: List[Dict[str, Any]] = []
        for fonte in (
            (asset or {}).get("masterEffects") or [],
            clip.get("effects") or [],
            [] if clip.get('sourceLaneEffectsTrackId') else (faixa or {}).get("effects") or [],
        ):
            if isinstance(fonte, (list, tuple)):
                pilha.extend(dict(e) for e in fonte if isinstance(e, dict))
        return pilha

    def _asset_local_path(self, project: Dict[str, Any], asset_id: str) -> Path:
        asset = self._asset(project, asset_id)
        project_dir = self._project_dir(project["projectId"])
        path = (project_dir / asset["relativePath"]).resolve(strict=True)
        if project_dir not in path.parents or not path.is_file():
            raise EditorSuiteError("ASSET_NOT_FOUND", "Arquivo do clipe nao foi encontrado.", 404)
        return path

    @staticmethod
    def _filter_path(path: Path) -> str:
        value = path.resolve().as_posix().replace("\\", "/")
        value = value.replace(":", r"\:").replace("'", r"\'")
        return value

    @staticmethod
    def _preview_size(width: int, height: int, longest: int = 480) -> tuple[int, int]:
        """2.1: preview em 480p mantendo a proporcao do projeto."""
        longest = max(160, int(longest))
        scale = longest / max(1, max(int(width), int(height)))

        def even(value: float) -> int:
            return max(2, int(round(value / 2.0) * 2))

        return even(int(width) * scale), even(int(height) * scale)

    def _append_project_text(self, project, spec, filters, current_video,
                             width, height, time_points, work_dir):
        """Mesma composição de texto para export e trechos previamente compostos."""
        # Item 125: a queima da LEGENDA (faixa caption) e opcional; cartoes de
        # texto do usuario saem sempre. A previa (spec=None) queima como o
        # export padrao, para nao mentir.
        queimar_legenda = True if spec is None else bool(spec.get("burnCaptions", True))
        from .caption_delivery import is_subtitle
        text_clips = [
            clip
            for clip in project.get("clips", [])
            if str(clip.get("text") or "").strip()
            and (
                (clip.get("track") == "text" and not is_subtitle(clip))
                or (is_subtitle(clip) and queimar_legenda)
            )
        ]
        # Import tardio: text_overlay depende de media_tools, que depende daqui.
        from text_overlay import default_font as _overlay_default_font
        from editor_core.caption_style import (
            _fit_text as _fit_caption_text,
            _resolve_font_file,
            build_caption_filters,
            normalize_caption_style,
        )

        # Sem fontfile o FFmpeg cai no Fontconfig e morre com
        # "Cannot load default config file" no Windows.
        fonte_arquivo = _overlay_default_font()
        escape_path = lambda p: self._filter_path(Path(p))  # noqa: E731
        # Estilo padrao do projeto (item 121); cada clipe pode sobrepor.
        estilo_padrao = normalize_caption_style(project.get("captionStyle"))

        for number, clip in enumerate(text_clips):
            # Item 121: estilo do clipe (ou padrao do projeto). O builder
            # normaliza e nunca levanta; estilo torto cai no default.
            style = normalize_caption_style(
                clip.get("captionStyle") or estilo_padrao
            )
            # Quebra o texto e ajusta a fonte ao quadro: sem isso uma legenda
            # longa transborda as laterais do video.
            texto_ajustado, _fonte_texto = _fit_caption_text(
                str(clip["text"]),
                {"fontsize": f"h*{style['fontSize']:.4f}", "line_spacing": 6},
                width,
                height,
                max_height_ratio=0.35,
            )
            linhas = [linha for linha in texto_ajustado.split("\n") if linha.strip()]
            if not linhas:
                continue
            # Com transicao a timeline encurta: o texto precisa seguir o
            # tempo de saida, senao a legenda aparece atrasada no fim.
            start = to_output_time(_float(clip.get("timelineStart"), 0.0), time_points)
            end = to_output_time(
                _float(clip.get("timelineStart"), 0.0) + _float(clip.get("duration"), 0.0),
                time_points,
            )
            if end <= start:
                continue
            # Uma diretiva drawtext por LINHA: neste build do FFmpeg o "\n" dentro
            # de textfile e desenhado como quadradinho de glifo ausente.
            text_paths: List[str] = []
            for indice, linha in enumerate(linhas):
                text_path = work_dir / f"text_{number:03d}_{indice:02d}.txt"
                # Bytes (nao modo texto) para nao introduzir CRLF no Windows.
                text_path.write_bytes(linha.encode("utf-8"))
                text_paths.append(str(text_path))
            fragmentos = build_caption_filters(
                str(clip["text"]),
                style,
                text_paths=text_paths,
                font_file=_resolve_font_file(style.get('font') or '') or fonte_arquivo,
                width=width,
                height=height,
                start=start,
                end=end,
                enable=True,
                max_height_ratio=0.35,
                escape_path=escape_path,
            )
            for indice, frag in enumerate(fragmentos):
                next_video = f"vtext{number}_{indice}"
                filters.append(
                    f"[{current_video}]{frag}[{next_video}]"
                )
                current_video = next_video

        return current_video

    def _cached_text_command(self, project, spec, listing, output, window, metadata,
                             work_dir, *, has_audio):
        """Aplica apenas texto a trechos sem texto já compostos em resolução total.

        Grade, efeitos, transições e timecode já estão nos pixels em cache.
        O relógio global é restabelecido antes das animações da legenda.
        A fonte nunca é um trecho que já recebeu texto: no máximo uma geração
        adicional de compressão de prévia, sem acúmulo ao editar novamente.
        """
        start, end = window
        filters = [f"[0:v]setpts=PTS-STARTPTS+{start:.9f}/TB[vclean]"]
        label = self._append_project_text(
            project, spec, filters, "vclean", metadata["width"], metadata["height"],
            metadata.get("timeMap") or [], work_dir)
        filters.append(f"[{label}]setpts=PTS-STARTPTS,{_output_color_filter(project)}[vlocal]")
        if has_audio:
            filters.append("[0:a]asetpts=PTS-STARTPTS[aclean]")
        cmd = [self.ffmpeg, "-hide_banner", "-y", "-f", "concat", "-safe", "0",
               "-i", str(listing), "-filter_complex", ";".join(filters), "-map", "[vlocal]"]
        if has_audio:
            cmd += ["-map", "[aclean]", "-c:a", "pcm_s16le"]
        else:
            cmd += ["-an"]
        # Manter os parâmetros de codificação dos trechos originais: mudar
        # CRF altera o PPS H.264, incompatível com a concatenação por cópia.
        quality = self._encoder_settings('preview', spec)
        cmd += ["-c:v", "libx264", "-preset", quality['preset'], "-crf", str(quality['crf']),
                "-pix_fmt", "yuv420p", "-t", f"{end - start:.9f}",
                "-progress", "pipe:1", "-nostats", "-f", "nut", str(output)]
        return cmd, end - start

    def _render_command(
        self, project, output, *, profile, encoder, work_dir, preview=False,
        spec=None, still=None, still_format="png", window=None, metadata=None,
        output_window=None, preview_input_seeks=None,
        canvas_duration=None,
    ):
        from .group_composition import render_groups
        return render_groups(self, project, output, self._render_flat_command, dict(
            profile=profile, encoder=encoder, work_dir=work_dir, preview=preview,
            spec=spec, still=still, still_format=still_format, window=window,
            metadata=metadata, output_window=output_window,
            preview_input_seeks=preview_input_seeks, canvas_duration=canvas_duration))

    def _render_flat_command(
        self,
        project: Dict[str, Any],
        output: Path,
        *,
        profile: str,
        encoder: str,
        work_dir: Path,
        preview: bool = False,
        spec: Optional[Dict[str, Any]] = None,
        still: Optional[float] = None,
        still_format: str = "png",
        window: Optional[Tuple[float, float]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        output_window: Optional[Tuple[float, float]] = None,
        preview_input_seeks: Optional[Dict[str, float]] = None,
        composition_inputs: Optional[Dict[str, List[str]]] = None,
        composition_duration: Optional[float] = None,
        canvas_duration: Optional[float] = None,
    ) -> tuple[List[str], float]:
        from .export_presets import delivery_spec
        spec = delivery_spec(spec, project["settings"])
        video_clips = self._video_clips(project)
        if not video_clips:
            raise EditorSuiteError("EMPTY_TIMELINE", "Adicione imagem ou video na timeline.")
        settings = project["settings"]
        try:color_pipeline=effective_pipeline(project.get('grade'))
        except ValueError as exc:raise EditorSuiteError('COLOR_MANAGEMENT',str(exc),422) from exc
        if not color_pipeline and (project.get('grade') or {}).get('toneMap')=='log_to_709':
            raise EditorSuiteError('COLOR_LOG_PROFILE','Log de câmera exige perfil ou LUT específico; a conversão genérica antiga não será aplicada.',422)
        source_colors={}
        def input_color(asset):
            aid=asset['assetId']
            if aid in source_colors:return source_colors[aid]['filters']
            if aid in (composition_inputs or {}):
                if color_pipeline and color_pipeline.get('version', 2) < 3:
                    raise EditorSuiteError('COLOR_NESTED_INPUT','A interpretação de cor de uma fonte composta precisa ser definida na sequência filha; esta combinação ainda não é suportada.',422)
                return []
            try:
                info=read_color_info(self,self._asset_local_path(project,aid))
                pixel=info.get('pix_fmt','')
                alpha=pixel.startswith(('rgba','bgra','argb','abgr','yuva','gbrap'))
                rgb=pixel.startswith(('rgb','bgr','gbr'))
                if color_pipeline:
                    profile=resolve_profile(info,color_pipeline,aid)
                    chain=input_source_filters(profile,color_pipeline,alpha=alpha)
                else:
                    if info.get('color_transfer') in HDR_TRANSFERS or info.get('dynamicHdr'):
                        raise ValueError('Fonte HDR detectada. Configure a interpretação e o tone mapping no painel de cor antes da prévia ou exportação.')
                    profile=None;chain=[]
            except (ValueError,OSError) as exc:raise EditorSuiteError('COLOR_MANAGEMENT',str(exc),422) from exc
            source_colors[aid]=dict(assetId=aid,metadata=info,interpretation=profile,filters=chain,alpha=alpha,rgb=rgb)
            return chain
        width, height, fps, upscale = self._export_geometry(settings, spec)
        container = _export_container((spec or {}).get("container"))
        preview_output_size = None
        if preview:
            divisor = (spec or {}).get("resolutionDivisor")
            if divisor in (1, 2, 4, 8):
                # Compor na geometria do projeto preserva texto, máscaras e
                # efeitos definidos em pixels. Reduzir antes muda o conteúdo
                # (por exemplo, o tamanho mínimo de 12 px das legendas).
                preview_output_size = (max(2, round(width / divisor / 2) * 2),
                                       max(2, round(height / divisor / 2) * 2))
            else:
                width, height = self._preview_size(width, height)
                fps = min(float(fps), 24.0)

        cmd: List[str] = [self.ffmpeg, "-hide_banner", "-y"]
        def add_input(asset_id, prefix=()):
            entry = (composition_inputs or {}).get(asset_id)
            if entry is not None:
                if prefix:
                    raise EditorSuiteError("GROUP_INPUT_OPTIONS", "Busca externa em sequencia composta nao suportada.")
                cmd.extend(entry)
            else:
                cmd.extend([*prefix, "-i", str(self._asset_local_path(project, asset_id))])

        video_specs: List[Dict[str, Any]] = []
        input_index = 0
        for clip in video_clips:
            asset = self._asset(project, clip["assetId"])
            # Só o cache de prévia fornece buscas previamente auditadas. O
            # trim de vídeo continua no grafo. Áudio usa outra entrada sem
            # busca: AAC real pode mudar amostras ao reiniciar o decoder.
            seek = (preview_input_seeks or {}).get(clip.get("clipId"), 0.0) if preview else 0.0
            if clip.get('frameSamplingWindow'):
                seek = 0.0  # A grade original precisa do prefixo anterior ao fragmento.
            source_start = _float(clip.get("sourceStart"), 0.0)
            from .video_sampling import sampling_window, observed_forward_anchor, observed_sampling_start
            sample_window = sampling_window(clip)
            sample_input_anchor = None
            sample_reverse_first = None
            if (sample_window is not None and sample_window.start < 0
                    and asset['kind']=='video' and not sample_window.timing.get('reverse') and not sample_window.timing.get('freeze')):
                sample_input_anchor = observed_forward_anchor(self.ffprobe,
                    self._asset_local_path(project, clip['assetId']), sample_window)
            if (sample_window is not None and sample_window.timing.get('reverse')
                    and asset['kind']=='video' and not sample_window.timing.get('freeze')
                    and (sample_window.start < 0 or sample_window.end > sample_window.total)):
                sample_reverse_first = observed_sampling_start(self.ffprobe,
                    self._asset_local_path(project, clip['assetId']), sample_window)
            from .mask_tracking import active as tracking_active
            trajectories=[]
            if clip.get('motionStabilization'):trajectories.append(clip['motionStabilization'])
            if tracking_active(clip.get('maskTracking')):
                from .mask_tracking import normalize as normalize_tracking
                trajectories.append(normalize_tracking(clip['maskTracking'])['trajectory'])
            if trajectories:
                from .motion_analysis import normalize, source_identity
                actual_identity=source_identity(self._asset_local_path(project,asset['assetId']))
                for trajectory in trajectories:
                    motion=normalize(trajectory)
                    if actual_identity!=motion['source']:
                        raise EditorSuiteError('MOTION_SOURCE_CHANGED','A mídia do movimento/máscara mudou; analise novamente.')
                    if source_start<motion['interval'][0]-1e-6 or float(clip['sourceEnd'])>motion['interval'][1]+1e-6:
                        raise EditorSuiteError('MOTION_RANGE_CHANGED','O recorte excede o intervalo analisado.')
                seek=0.0
            seek = max(0.0, min(float(seek), source_start))
            input_options = []
            if asset["kind"] == "image":
                seek = 0.0
                input_options = ["-loop", "1", "-t", f"{_float(clip['duration'], 0.0):.6f}"]
            elif seek:
                input_options = ["-ss", f"{seek:.6f}"]
            if clip.get("autoReframe"):
                from .auto_reframe import identity, same_source
                if not same_source(clip["autoReframe"].get("source"), identity(self._asset_local_path(project, asset["assetId"]))):
                    raise EditorSuiteError("REFRAME_SOURCE_CHANGED", "A mídia do enquadramento mudou; refaça a análise.")
            add_input(clip["assetId"], input_options)
            color_chain = input_color(asset)
            src_info = source_colors.get(clip["assetId"], {})
            video_specs.append(
                {
                    "input": input_index,
                    "kind": asset["kind"],
                    "inputColorFilters": color_chain,
                    "inputColorAlpha": bool(color_pipeline and color_pipeline.get('version', 2) >= 3 and src_info.get('alpha')),
                    "inputColorRgb": bool(src_info.get('rgb')),
                    # `timelineStart` e o que faz o vazio entre dois clipes da
                    # V1 existir tambem na exportacao. Sem ele o grafo caia no
                    # modo historico (clipes encostados) e o buraco que o
                    # usuario viu na timeline desaparecia no arquivo final.
                    "timelineStart": clip.get("timelineStart"),
                    "sourceStart": source_start - seek,
                    "duration": clip.get("duration"),
                    "frameSamplingWindow": clip.get('frameSamplingWindow'),
                    "composedSource": clip["assetId"] in (composition_inputs or {}),
                    "nativeProgramSource": bool(clip.get('_programNativePixels')),
                    "sourceLimit": self._clip_source_limit(project, clip),
                    "samplingInputAnchor": sample_input_anchor,
                    "samplingReverseFirstPts": sample_reverse_first,
                    "speed": clip.get("speed"),
                    # Item 18: time remapping.
                    "reverse": clip.get("reverse"),
                    "freeze": clip.get("freeze"),
                    # Item 19: interpolacao de quadros.
                    "timeInterpolation": clip.get("timeInterpolation"),
                    # Item 18: speed ramp.
                    "speedRamp": clip.get("speedRamp"),
                    # Itens 338/339: encaixe no quadro.
                    "fillFrame": clip.get("fillFrame"),
                    "motionStabilization": clip.get("motionStabilization"),
                    "autoReframe": clip.get("autoReframe"),
                    "reframeClockOffset": seek,
                    # Itens 15/78/80: pilha COMPOSTA — mestre (asset) +
                    # clipe + trilha, nessa ordem. O mestre vem da fonte
                    # (vale para todas as instancias); a trilha fecha
                    # (look global da faixa).
                    "effects": self._stacked_clip_effects(project, clip),
                    "maskTracking": clip.get("maskTracking"),
                    "mask": scale_mask(clip.get('mask'),int(settings['width']),int(settings['height']),width,height),
                    "chromaKey": clip.get("chromaKey"),
                    "warp": clip.get("warp"),
                    "visualTransform": clip.get('visualTransform'),
                    "keyframes": clip.get("keyframes"),
                    "transitionIn": clip.get("transitionIn"),
                    "transitionClock": clip.get("transitionClock"),
                }
            )
            input_index += 1
            if seek and asset.get("hasAudio"):
                add_input(clip["assetId"])
                video_specs[-1]["audioInput"] = input_index
                input_index += 1

        # Fase 1B: agrupa as faixas de video por trackId para empilhar.
        clip_spec_pairs = list(zip(video_clips, video_specs, strict=True))
        tracks_meta = project.get("tracks") or []
        video_track_defs = sorted(
            (t for t in tracks_meta if str(t.get("kind")) == "video"),
            key=lambda t: int(t.get("index", 0)),
        )
        if video_track_defs:
            video_track_groups: List[List[Dict[str, Any]]] = []
            for tdef in video_track_defs:
                tid = str(tdef.get("trackId"))
                grp = [(c, s) for c, s in clip_spec_pairs if str(c.get("trackId")) == tid]
                video_track_groups.append(grp)
        else:
            # Projeto sem tracks (legado): todas as faixas de video numa so.
            video_track_groups = [list(clip_spec_pairs)]
        bottom_specs = next(([s for _c,s in grp] for grp in video_track_groups if grp), video_specs)
        # Item 14: faixas de ajuste, na ordem de exibicao (index menor = mais
        # ao topo na UI, entao aplica da base para o topo = ordem inversa).
        adjustment_defs = sorted(
            (t for t in tracks_meta if str(t.get("kind")) == "adjustment"),
            key=lambda t: int(t.get("index", 0)),
            reverse=True,
        )

        # Onda 6: sobreposicoes (logo, marca d'agua, sticker, desenho). Cada
        # uma e um input proprio, empilhado depois do video base e ANTES do
        # texto -- o texto e a unica camada que deve ficar na frente de tudo.
        overlay_clips = sorted(
            (
                clip
                for clip in project.get("clips", [])
                if clip.get("track") == "overlay"
                and str(clip.get("assetId") or "").strip()
            ),
            key=lambda clip: (
                _float(clip.get("timelineStart"), 0.0),
                int(clip.get("order") or 0),
            ),
        )
        overlay_inputs: List[tuple[Dict[str, Any], int]] = []
        for clip in overlay_clips:
            asset = self._asset(project, clip["assetId"])
            input_options = []
            if asset["kind"] == "image":
                # -loop 1 + -t: uma imagem precisa de duracao propria, senao o
                # stream termina no primeiro frame e a sobreposicao nunca
                # aparece no `overlay` (que espera frames no tempo certo).
                input_options = (
                    [
                        "-loop",
                        "1",
                        "-t",
                        f"{max(0.05, _float(clip.get('duration'), 0.0),float((clip.get('overlayRenderWindow') or {}).get('displayEnd') or 0)):.6f}",
                    ]
                )
            add_input(clip["assetId"], input_options)
            overlay_inputs.append((clip, input_index))
            input_color(asset)
            input_index += 1

        # 2.3: o grafo de video e montado fora daqui, por funcoes puras.
        # Fase 1B: uma so faixa de video mantem o caminho de sempre (concat/
        # xfade, vazio preto); duas ou mais sao empilhadas como camadas RGBA.
        from .mesh_warp import active as active_warp
        working_pix_fmt = 'yuv420p10le' if is_high_bit_depth(color_pipeline) else None
        high_bd = working_pix_fmt == 'yuv420p10le'
        needs_alpha=any(s.get('inputColorAlpha') or active_warp(s.get('warp')) or tracking_active(s.get('maskTracking')) or s.get('mask') or s.get('chromaKey') or s.get('visualTransform') or any(p!='volume' and points for p,points in (s.get('keyframes') or {}).items()) or s.get('kind')=='image' for s in video_specs)
        from .program_source_scope import lane
        lane_policy=lane(project)
        lane_points=lane_policy['timeMap'] if lane_policy else None
        if lane_policy and lane_policy['layered']:
            from .render_graph import _build_single_track_layer
            filters=[]
            total=lane_policy['duration']
            current_video=_build_single_track_layer(video_specs,width,height,fps,upscale,'captured',lane_points,total,filters,working_pix_fmt=working_pix_fmt)
        elif len(video_track_groups) <= 1 and not needs_alpha:
            filters, current_video, total = build_video_graph(
                video_specs, width, height, fps, upscale=upscale, working_pix_fmt=working_pix_fmt,
            )
        else:
            track_specs = [[s for _c, s in grp] for grp in video_track_groups]
            # Itens 42/74: o modo de mescla e da FAIXA (a camada inteira e
            # composta de uma vez sobre o que esta embaixo).
            blend_modes = [
                str((tdef or {}).get("blendMode") or "normal")
                for tdef in video_track_defs
            ]
            filters, current_video, total = build_video_track_layers(
                track_specs,
                width,
                height,
                fps,
                timeline_time_map(bottom_specs),
                upscale=upscale,
                blend_modes=blend_modes,
                matte_specs=layer_mattes(video_track_defs),
                working_pix_fmt=working_pix_fmt,
            )
        if total <= 0.04 and not (total>0 and any(s.get('nativeProgramSource') for s in video_specs)):
            raise EditorSuiteError("EMPTY_TIMELINE", "A timeline nao possui duracao.")
        # Item 14: as adjustment layers agem DEPOIS da composicao, sobre tudo
        # que ficou abaixo delas.
        if adjustment_defs:
            current_video = apply_adjustment_layers(
                filters,
                current_video,
                [effects_filter(t.get("effects") or []) for t in adjustment_defs],
            )
        time_points = lane_points if lane_policy else timeline_time_map(bottom_specs)
        # O transporte inclui caudas de audio, texto e sobreposicao. O
        # mesmo relogio composto fecha o video com preto, antes dessas
        # camadas, sem descartar a narracao quando o ultimo video acaba.
        end = (composition_duration if composition_duration is not None
               else max(self._timeline_duration(project), float(canvas_duration or 0)))
        if end > total + 1e-6:
            tail_fmt = f",format={'yuva444p10le' if (len(video_track_groups) > 1 or needs_alpha) else 'yuv420p10le'}" if high_bd else ""
            filters.append(f"color=c=black:s={width}x{height}:r={fps}:d={end-total:.9f}{tail_fmt}[group_tail]")
            filters.append(f"[{current_video}][group_tail]concat=n=2:v=1:a=0[group_full]")
            current_video, total = "group_full", end
        if metadata is not None:
            out_spec = output_color_spec(color_pipeline) if color_pipeline else None
            metadata['colorPipeline']=dict(
                version=color_pipeline['version'] if color_pipeline else 1,
                working=color_pipeline['working'] if color_pipeline else 'legacy',
                output=color_pipeline['output'] if color_pipeline else 'legacy',
                outputTransfer=color_pipeline.get('outputTransfer', 'bt709') if color_pipeline else 'legacy',
                bitDepth=out_spec['bitDepth'] if out_spec else 8,
                inputs=list(source_colors.values()),
            )
            metadata.update(width=width, height=height, fps=fps, duration=total,
                            timeMap=time_points)

        # Item 364: Render In/Out. A regiao In/Out e do TEMPO CRONICOLOGICO da
        # timeline (o que o usuario marca com o playhead), mas o arquivo sai no
        # tempo de SAIDA -- com xfade a timeline encurta e cada clipe/texto ja
        # e reposicionado por `to_output_time`. Cortar direto no tempo crono-
        # logico tiraria o trecho errado (por isso o mapa aqui e o mesmo usado
        # por texto, overlay e delay de audio). A janela so e aplicada quando
        # o destino e um arquivo de verdade: quadro unico (`still`) nao tem
        # duracao para recortar.
        janela: Optional[tuple[float, float]] = None
        if (window is not None or output_window is not None) and still is None:
            if output_window is not None:
                ini, fim = output_window
            else:
                ini = to_output_time(max(0.0, _float(window[0], 0.0)), time_points)
                fim = to_output_time(max(0.0, _float(window[1], 0.0)), time_points)
            fim = min(fim, float(total))
            if fim - ini < (1e-6 if output_window is not None else 0.04):
                raise EditorSuiteError(
                    "REGION_EMPTY",
                    "A regiao In/Out nao cobre nenhum trecho da timeline.",
                    422,
                )
            janela = (ini, fim)
            if preview:
                # trim retains the first CFR frame at/after In. Publish its
                # actual global PTS, and cut audio on that same boundary.
                ini = math.ceil(ini * fps - 1e-7) / fps
                fim = math.ceil(fim * fps - 1e-7) / fps
                if fim <= ini:
                    raise EditorSuiteError("REGION_EMPTY", "A região não contém um quadro de prévia.", 422)
                janela = (ini, fim)
                if metadata is not None:
                    metadata.update(regionOnly=True, outputStart=ini, outputEnd=fim,
                                    timelineRegion=list(window) if window is not None else None)

        if overlay_inputs:
            from .overlay_window import spec as overlay_window_spec
            overlay_specs: List[Dict[str, Any]] = []
            for clip, index in overlay_inputs:
                start = to_output_time(_float(clip.get("timelineStart"), 0.0), time_points)
                end = to_output_time(
                    _float(clip.get("timelineStart"), 0.0)
                    + self._clip_output_duration(clip),
                    time_points,
                )
                if end - start <= 0.05:
                    continue
                src_color = source_colors.get(clip['assetId'], {})
                overlay_specs.append(
                    {
                        "input": index,
                        "inputColorFilters": src_color.get('filters', []),
                        "inputColorAlpha": bool(color_pipeline and color_pipeline.get('version', 2) >= 3 and src_color.get('alpha')),
                        "inputColorRgb": bool(src_color.get('rgb')),
                        "start": start,
                        "end": end,
                        "sourceWidth": self._asset(project,clip["assetId"]).get("width"),
                        "sourceHeight": self._asset(project,clip["assetId"]).get("height"),
                        "sourceSpec": {k:clip.get(k) for k in ("sourceStart", "duration", "speed", "reverse", "freeze", "speedRamp", "timeInterpolation", "warp")},
                        'retainedWindow':overlay_window_spec(clip,start,end),
                        **overlay_spec_params(clip),
                    }
                )
            overlay_filters, current_video = build_overlay_graph(
                overlay_specs, current_video, width, height, fps, high_bit_depth=high_bd
            )
            filters.extend(overlay_filters)

        # Onda 7: camada global de cor (brilho, contraste, temperatura,
        # desfoque...). Entra DEPOIS do video e das sobreposicoes e ANTES do
        # drawtext: o texto e a unica camada que nao pode ser alterada,
        # legenda desfocada nao se le.
        from .grade_controls import validate_lut_resource
        validate_lut_resource(project)
        creative_grade=normalize_grade(project.get('grade'))
        if color_pipeline:creative_grade.update(colorManagement=color_pipeline,toneMap='none')
        grade_filters, current_video = build_grade_filters(creative_grade, current_video)
        filters.extend(grade_filters)

        # Itens 58/59: mute e solo sao da FAIXA, nao so do clipe. Solo e
        # exclusivo: se qualquer faixa de audio estiver em solo, so elas soam.
        algum_solo_audio = any(
            bool(t.get("solo"))
            for t in (project.get("tracks") or [])
            if str(t.get("kind")) in {"voice", "music", "sfx"}
        )

        def _faixa_de_audio_soa(clip: Dict[str, Any]) -> bool:
            _vol, _pan, muted, solo = _track_audio_gain(project, clip)
            if muted:
                return False
            return not (algum_solo_audio and not solo)

        # Item 273: um quadro nao leva audio; o grafo de audio fica vazio e o
        # destino e o frame unico.
        audio_clips = (
            []
            if still is not None
            else sorted(
                (
                    clip
                    for clip in project.get("clips", [])
                    if clip.get("track") in {"voice", "music", "sfx"}
                    and not clip.get("muted")
                    and _faixa_de_audio_soa(clip)
                ),
                key=lambda clip: (
                    _float(clip.get("timelineStart"), 0.0),
                    int(clip.get("order") or 0),
                ),
            )
        )
        audio_inputs: List[tuple[Dict[str, Any], Dict[str, Any], int]] = []
        for clip in audio_clips:
            asset = self._asset(project, clip["assetId"])
            add_input(clip["assetId"])
            audio_inputs.append((clip, asset, input_index))
            input_index += 1
        from text_overlay import default_font as _overlay_default_font
        fonte_arquivo = _overlay_default_font()
        escape_path = lambda p: self._filter_path(Path(p))  # noqa: E731

        # Item 236: timecode queimado. Entra DEPOIS da grade e ANTES do texto
        # do usuario -- a legenda continua sendo a camada de cima.
        from editor_core.timecode_overlay import timecode_filter
        filtro_tc = timecode_filter(
            project.get("timecode"),
            width=width,
            height=height,
            fps=fps,
            font_file=fonte_arquivo,
            escape_path=escape_path,
        )
        if filtro_tc:
            filters.append(f"[{current_video}]{filtro_tc}[vtc]")
            current_video = "vtc"

        current_video = self._append_project_text(
            project, spec, filters, current_video, width, height, time_points, work_dir)

        # 0.7: o audio do proprio clipe de video volta para o render. Fase 1B:
        # toda faixa de video com som entra no mix (antes so a V1), respeitando
        # mute/solo da faixa. So as trilhas voice/music/sfx continuam a parte.
        #
        # Os buses do projeto (item 60), ja normalizados -- o master sempre
        # existe. LIDOS AQUI, antes do primeiro uso: numa versao anterior o nome
        # so era atribuido ~50 linhas abaixo e toda exportacao com clipe de
        # video caia com "cannot access local variable 'submixes'" (achado pelo
        # test_18 de regressao da timeline).
        submixes = project.get("submixes") or []
        own_audio_specs: List[Dict[str, Any]] = []
        for grp_index, grp in enumerate(video_track_groups if still is None else []):
            tdef = video_track_defs[grp_index] if video_track_defs else None
            track_muted = bool(tdef.get("muted")) if tdef else False
            track_solo = bool(tdef.get("solo")) if tdef else False
            if track_muted:
                continue
            # Solo: se alguma faixa de video estiver em solo, so ela entra.
            if video_track_defs and any(bool(t.get("solo")) for t in video_track_defs) and not track_solo:
                continue
            ganho_faixa = _float(tdef.get("volume"), 1.0) if tdef else 1.0
            pan_faixa = _float(tdef.get("pan"), 0.0) if tdef else 0.0
            # Item 60: para qual BUS o audio desta faixa de video vai.
            bus_faixa = submix_do_track(tdef, submixes) if tdef else "master"
            for clip, video_spec in grp:
                asset = self._asset(project, clip["assetId"])
                # `audioLinked=False` e o estado UNLINKED da secao 22.
                if (
                    not asset.get("hasAudio")
                    or clip.get("muted")
                    or not clip.get("audioLinked", True)
                ):
                    continue
                own_audio_specs.append(
                    {
                        "videoClipId": clip["clipId"],
                        "sourceEnd": clip.get("sourceEnd"),
                        "frameSamplingWindow": clip.get("frameSamplingWindow"),
                        "input": int(video_spec.get("audioInput", video_spec["input"])),
                        "sourceStart": clip.get("sourceStart"),
                        "audioStream": clip.get("audioStream"),
                        "duration": clip.get("duration"),
                        "speed": clip.get("speed"),
                        "speedRamp": clip.get("speedRamp"),
                        "retimeAudioMuted": clip.get("retimeAudioMuted"),
                        "freeze": clip.get("freeze"),
                        "reverse": clip.get("reverse"),
                        # Ganho da faixa multiplica o do clipe (itens 58/59).
                        "volume": _float(clip.get("volume"), 1.0),
                        "trackVolume": ganho_faixa,
                        "pan": pan_faixa,
                        # Item 344: automacao de volume do clipe.
                        "volumeKeyframes": (clip.get("keyframes") or {}).get("volume"),
                        # Item 61: a cadeia de audio do clipe vai para o grafo.
                        "audioEffects": clip.get("audioEffects"),
                        "bus": bus_faixa,
                        "delay": to_output_time(_float(clip.get("timelineStart"), 0.0), time_points),
                        "transitionIn": clip.get("transitionIn"),
                    }
                )

        # Item 60: cada rotulo de audio vem com o BUS da faixa que o gerou.
        audio_routes: List[Tuple[str, str]] = []
        # Os buses do projeto, ja normalizados (o master sempre existe) --
        # `submixes` foi lido antes do audio das faixas (ver acima).
        if own_audio_specs:
            free_video_overlap=bool(lane_policy and lane_policy['freeOverlap']) or any(has_free_overlap([s for _c,s in group]) for group in video_track_groups)
            source_filters, source_labels = build_audio_sources(own_audio_specs, prefix="av")
            filters.extend(source_filters)
            if free_video_overlap:
                # Every independently placed transition chain keeps its own acrossfade.
                by_clip={a['videoClipId']:label for a,label in zip(own_audio_specs,source_labels,strict=True)}
                audio_by_clip={a['videoClipId']:a for a in own_audio_specs}
                for group_index,group in enumerate(video_track_groups):
                    group_specs=[s for _c,s in group]
                    for chain_index,(begin,end) in enumerate(transition_chain_ranges(group_specs)):
                        chain=group[begin:end];audible=[c for c,_s in chain if c['clipId'] in by_clip]
                        if not audible:continue
                        name=f'avfree{group_index}_{chain_index}'
                        missing=[c for c,_s in chain if c['clipId'] not in by_clip]
                        if missing:
                            first=audible[0]['clipId']
                            ports=[name+'pass']+[name+'seed'+str(i) for i in range(len(missing))]
                            filters.append(f"[{by_clip[first]}]asplit={len(ports)}"+''.join(f'[{port}]' for port in ports))
                            by_clip[first]=ports[0]
                            for i,c in enumerate(missing):
                                label=name+'silence'+str(i)
                                filters.append(f'[{ports[i+1]}]volume=0,apad,atrim=duration={self._clip_output_duration(c):.6f},asetpts=PTS-STARTPTS[{label}]')
                                by_clip[c['clipId']]=label
                        specs=[s for _c,s in chain];joins,_=clip_chain_timing(specs)
                        chain_filters,chain_label=chain_audio([by_clip[c['clipId']] for c,_s in chain],
                            transition_durations(specs),out_label=name,left_ends=[None]+[finish for _,finish in joins[1:]])
                        filters.extend(chain_filters)
                        delay=to_output_time(_float(chain[0][0].get('timelineStart'),0),time_points)
                        if abs(delay)>1e-12:
                            delayed_filters,delayed=delay_audio([chain_label],[delay],prefix=name+'d')
                            filters.extend(delayed_filters);chain_label=delayed[0]
                        audio_routes.append((chain_label,str(audio_by_clip[audible[0]['clipId']].get('bus') or 'master')))
            else:
                if len(video_track_groups) <= 1 and not free_video_overlap and len(own_audio_specs) < len(video_clips):
                    # Mesmo sem som (mute/unlinked/asset sem audio), o clipe ocupa
                    # tempo e participa da emenda. Usar silencio no mesmo formato
                    # da fonte real evita mudar canais ou somar o audio anterior
                    # por cima de um corte que ja aconteceu na imagem.
                    by_clip = {s["videoClipId"]: label for s, label in zip(own_audio_specs, source_labels, strict=True)}
                    missing = [c for c in video_clips if c["clipId"] not in by_clip]
                    ports = ["avpass"]+[f"avsilenceseed{i}" for i in range(len(missing))]
                    filters.append(f"[{source_labels[0]}]asplit={len(ports)}"+"".join(f"[{port}]" for port in ports))
                    by_clip[own_audio_specs[0]["videoClipId"]] = ports[0]
                    for i, clip in enumerate(missing):
                        label = f"avsilence{i}"
                        filters.append(f"[{ports[i+1]}]volume=0,apad,atrim=duration={self._clip_output_duration(clip):.6f},asetpts=PTS-STARTPTS[{label}]")
                        by_clip[clip["clipId"]] = label
                    source_labels = [by_clip[c["clipId"]] for c in video_clips]
                # Se for uma so faixa de video e todos os clipes tiverem som,
                # encadeia (acrossfade) como antes. Com mais de uma faixa ou
                # vazos, posiciona cada clipe no tempo (delay) e mistura -- e o
                # que alinha faixas sobrepostas no tempo global.
                single_track_all_audio = (
                    len(video_track_groups) <= 1
                    and not (lane_policy and lane_policy['multiTrack'])
                    and not free_video_overlap
                    and len(source_labels) == len(video_clips)
                )
                if single_track_all_audio:
                    # A cadeia fechada em `achain` e o audio DA faixa: o bus e o
                    # dela, nao de um clipe especifico.
                    tdef_unico = video_track_defs[0] if video_track_defs else None
                    bus_cadeia = (
                        submix_do_track(tdef_unico, submixes)
                        if tdef_unico
                        else "master"
                    )
                    # Cada bloco continuo conserva acrossfade. Os vazios separam
                    # blocos que recebem atraso no relogio de saida do video.
                    gaps = gap_before(video_specs)
                    cuts = [0]+[i for i in range(1, len(gaps)) if gaps[i] > 1e-6]+[len(source_labels)]
                    transitions = transition_durations(video_specs)
                    for block, (begin, end) in enumerate(zip(cuts[:-1], cuts[1:], strict=True)):
                        name = "achain" if len(cuts) == 2 else f"achain{block}"
                        joins, _ = clip_chain_timing(video_specs[begin:end])
                        chain_filters, chain_label = chain_audio(
                            source_labels[begin:end], [0.0]+transitions[begin+1:end], out_label=name,
                            left_ends=[None]+[finish for _, finish in joins[1:]])
                        filters.extend(chain_filters)
                        delay = to_output_time(_float(video_clips[begin].get("timelineStart"), 0.0), time_points)
                        if abs(delay) > 1e-12:
                            delayed_filters, delayed = delay_audio([chain_label], [delay], prefix=name+"d")
                            filters.extend(delayed_filters)
                            chain_label = delayed[0]
                        audio_routes.append((chain_label, bus_cadeia))
                else:
                    delay_filters, delayed = delay_audio(
                        source_labels,
                        [spec["delay"] for spec in own_audio_specs],
                        prefix="avd",
                    )
                    filters.extend(delay_filters)
                    for rotulo, audio_spec in zip(delayed, own_audio_specs, strict=True):
                        audio_routes.append((rotulo, str(audio_spec.get("bus") or "master")))

        if audio_inputs:
            other_specs = []
            for clip, _asset, index in audio_inputs:
                ganho_faixa, pan_faixa, _muted, _solo = _track_audio_gain(project, clip)
                faixa = _faixa_do_clipe(project, clip)
                other_specs.append(
                    {
                        "sourceEnd": clip.get("sourceEnd"),
                        "frameSamplingWindow": clip.get("frameSamplingWindow"),
                        "input": index,
                        "sourceStart": clip.get("sourceStart"),
                        "audioStream": clip.get("audioStream"),
                        "duration": clip.get("duration"),
                        "speed": clip.get("speed"),
                        "speedRamp": clip.get("speedRamp"),
                        "retimeAudioMuted": clip.get("retimeAudioMuted"),
                        "freeze": clip.get("freeze"),
                        "reverse": clip.get("reverse"),
                        # Ganho da faixa MULTIPLICA o do clipe (mesa de audio).
                        "volume": _float(clip.get("volume"), 1.0),
                        "trackVolume": ganho_faixa,
                        "pan": pan_faixa,
                        # Item 344: automacao de volume do clipe.
                        "volumeKeyframes": (clip.get("keyframes") or {}).get("volume"),
                        # Item 60: o bus da faixa de AUDIO (voice/music/sfx).
                        "audioEffects": clip.get("audioEffects"),
                        "bus": submix_do_track(faixa, submixes) if faixa else "master",
                        "delay": to_output_time(
                            _float(clip.get("timelineStart"), 0.0), time_points
                        ),
                    }
                )
            source_filters, source_labels = build_audio_sources(other_specs, prefix="ax")
            filters.extend(source_filters)
            delay_filters, delayed = delay_audio(
                source_labels,
                [spec["delay"] for spec in other_specs],
                prefix="axd",
            )
            filters.extend(delay_filters)
            for rotulo, audio_spec in zip(delayed, other_specs, strict=True):
                audio_routes.append((rotulo, str(audio_spec.get("bus") or "master")))

        # Item 60: a mistura final passa pelos BUSES. Sem nenhum audio, o
        # `build_submix_graph` devolve vazio e o arquivo sai sem faixa de
        # audio (o `-an` abaixo decide isso). O rotulo de saida vem do
        # grafo de buses, nao de um nome fixo -- e o mesmo rotulo que o
        # `-map` referencia logo abaixo.
        from .program_source_scope import captured
        mix_filters, audio_out_label = build_submix_graph(audio_routes, submixes,
            apply_master_output=(composition_duration is None and not lane_policy) or captured(project))
        filters.extend(mix_filters)
        if lane_policy and audio_out_label:
            filters.append(f'[{audio_out_label}]aresample=48000,apad,atrim=end_sample={round(lane_policy["duration"]*48000)},asetpts=N/SR/TB[alaneclock]')
            audio_out_label='alaneclock'
        if audio_out_label and spec.get('includeAudio',True) is False:
            filters.append(f'[{audio_out_label}]anullsink')
            audio_out_label = ''

        # Item 364: o recorte da regiao entra AQUI, depois de toda a composicao
        # (grade, legenda, timecode, buses) e antes do `-map`. O grafo de saida
        # ja e a timeline em tempo de saida, entao um trim final corta o trecho
        # certo sem mexer em sourceStart/speed de clipe nenhum -- um clipe que
        # CRUZA a borda da regiao seria o unico lugar onde um corte por clipe
        # erraria (reverse/freeze/ramp mudam o mapeamento tempo-fonte).
        if janela is not None:
            ini, fim = janela
            filters.append(
                f"[{current_video}]trim=start={ini:.6f}:end={fim:.6f},"
                f"setpts=PTS-STARTPTS[vregiao]"
            )
            current_video = "vregiao"
            if audio_out_label:
                # `atrim` no mesmo relógio do video; `apad` fecha o silencio
                # ate o fim da janela quando o audio acaba antes dela.
                padding = "apad," if output_window is not None else ""
                filters.append(
                    f"[{audio_out_label}]{padding}atrim=start={ini:.6f}:end={fim:.6f},"
                    f"asetpts=PTS-STARTPTS,apad[aregiao]"
                )
                audio_out_label = "aregiao"
            total = fim - ini

        if preview_output_size is not None:
            output_width, output_height = preview_output_size
            if (output_width, output_height) != (width, height):
                sampler = 'lanczos' if spec.get('highQualityPlayback', True) else 'bilinear'
                filters.append(f"[{current_video}]scale={output_width}:{output_height}:flags={sampler}[vpreview]")
                current_video = "vpreview"
            if metadata is not None:
                metadata.update(width=output_width, height=output_height)
        # Grafos de filhas alimentam efeitos/transições do pai. Não converter
        # a matriz no meio dessa composição: isso muda os valores de luma
        # antes de aplicar os operadores e quebra a referência independente.
        if still is None and composition_duration is None:
            filters.append(f"[{current_video}]{_output_color_filter(project)}[vcoloroutput]")
            current_video = "vcoloroutput"
        if composition_duration is not None:
            # concat usa microssegundos: somar varios fragmentos pode deslocar
            # um PTS em 1 us e mudar a escolha do fps no retiming do pai.
            # A filha ja e CFR; conservar seus quadros em N/FPS, sem reamostrar.
            from .render_graph import fmt
            filters.append(f'[{current_video}]settb=expr=1/({fmt(fps)}),setpts=N[vcompositionclock]')
            current_video = 'vcompositionclock'
            if float(project.get('sourceCanvasDuration') or 0)>0:
                quota=max(1,math.ceil(composition_duration*fps-1e-7))
                filters.append(f'[{current_video}]trim=end_frame={quota}[vcompositionquota]')
                current_video='vcompositionquota'
        graph = ";".join(filters)
        if len(graph) > 8000:
            # Trajetórias longas não podem estourar a linha de comando do Windows.
            import hashlib as _graph_hashlib
            graph_path = work_dir / ("graph-" + _graph_hashlib.sha256(graph.encode()).hexdigest()[:16] + ".ffgraph")
            graph_path.parent.mkdir(parents=True, exist_ok=True)
            graph_path.write_text(graph, encoding="utf-8")
            cmd.extend(["-filter_complex_script", str(graph_path), "-map", f"[{current_video}]"])
        else:
            cmd.extend(["-filter_complex", graph, "-map", f"[{current_video}]"])
        if still is not None:
            # Item 273: um unico quadro. Sem audio, sem encoder de video.
            formato = _still_format(still_format)
            cmd.extend(
                [
                    "-ss", f"{max(0.0, float(still)):.6f}",
                    "-frames:v", "1",
                    "-c:v", formato["codec"],
                    "-f", formato["format"],
                    "-update", "1",
                    str(output),
                ]
            )
            return cmd, total
        ajustes = self._encoder_settings(profile, spec)
        crf = ajustes["crf"]
        preset = ajustes["preset"]
        nvenc_preset = ajustes["nvencPreset"]
        audio_kbps = ajustes["audioKbps"]
        max_kbps = ajustes["maxKbps"]
        if spec.get("targetSizeMb"):
            try:
                budget = video_budget_kbps(float(spec["targetSizeMb"]), total, audio_kbps if audio_out_label else 0)
            except ValueError as exc:
                raise EditorSuiteError("INVALID_EXPORT_SIZE", str(exc), 422) from exc
            max_kbps = min(max_kbps, budget) if max_kbps else budget
        if audio_out_label:
            cmd.extend(["-map", f"[{audio_out_label}]", "-c:a", "aac", "-b:a", f"{audio_kbps}k"])
            if spec.get('audioChannels'):cmd.extend(['-ac',str(spec['audioChannels'])])
            if spec.get("compatibilityPreset") == "tvbox480":
                cmd.extend(["-ac", "2", "-ar", "48000", "-profile:a", "aac_low"])
        else:
            cmd.append("-an")
        out_spec = output_color_spec(color_pipeline) if color_pipeline else None
        if out_spec and out_spec['bitDepth'] == 10:
            if spec.get("compatibilityPreset") == "tvbox480":
                raise EditorSuiteError("COLOR_MANAGEMENT", "O preset tvbox480 (H.264 8 bits) não suporta saída 10 bits/HDR.", 422)
            if encoder == "nvenc":
                cmd.extend(["-c:v", "hevc_nvenc", "-preset", nvenc_preset, "-cq", str(crf), "-profile:v", "main10"])
                pix_fmt = "p010le"
            else:
                cmd.extend(["-c:v", "libx265", "-preset", preset, "-crf", str(crf)])
                pix_fmt = "yuv420p10le"
            if max_kbps:
                cmd.extend(["-maxrate", f"{max_kbps}k", "-bufsize", f"{max_kbps * 2}k"])
            cmd.extend(["-pix_fmt", pix_fmt])
            if container["id"] in {"mp4", "mov"}:
                cmd.extend(["-tag:v", "hvc1"])
            cmd.extend(out_spec["colorFlags"])
            if encoder != "nvenc" and out_spec.get("x265Params"):
                cmd.extend(["-x265-params", out_spec["x265Params"]])
        else:
            if encoder == "nvenc":
                # `-cq` e o CRF do NVENC. O rate control fica o DEFAULT de
                # proposito: mexer nele (`-rc vbr -b:v 0`) muda o tamanho de todo
                # mundo e nao da para medir sem GPU nesta maquina.
                cmd.extend(["-c:v", "h264_nvenc", "-preset", nvenc_preset, "-cq", str(crf)])
            else:
                cmd.extend(["-c:v", "libx264", "-preset", preset, "-crf", str(crf)])
            if max_kbps:
                # Teto de tamanho: o CRF manda na qualidade, o maxrate impede que
                # uma cena dificil estoure o limite. O bufsize 2x da folga para o
                # encoder nao oscilar a taxa a cada quadro.
                cmd.extend(["-maxrate", f"{max_kbps}k", "-bufsize", f"{max_kbps * 2}k"])
            cmd.extend(["-pix_fmt", "yuv420p"])
            if spec.get("compatibilityPreset") == "tvbox480":
                cmd.extend(["-profile:v", "baseline", "-level:v", "3.1", "-bf", "0", "-refs", "2"])
        # faststart so existe no MP4/MOV; no MKV o muxer rejeita a flag.
        if container["id"] in {"mp4", "mov"}:
            cmd.extend(["-movflags", "+faststart"])
        cmd.extend(
            [
                "-t",
                f"{total:.6f}",
                "-progress",
                "pipe:1",
                "-nostats",
                "-f",
                str(container["format"]),
                str(output),
            ]
        )
        return cmd, total

    # -- onda 5: resolucao, FPS, container e destino da exportacao -------

    @staticmethod
    def _encoder_settings(profile: str, spec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """CRF, preset, audio e teto de bits de uma exportacao.

        Precedencia: valor EXPLICITO no spec > degrau de compressao >
        padrao do perfil. O perfil `preview` continua leve de proposito —
        ele existe para rascunho rapido, nao para arquivo final.
        """
        spec = spec or {}
        degrau = _export_compression(spec.get("compression"))
        if profile == "preview":
            crf = 18 if spec.get('highQualityPlayback', True) else 28
            preset = 'veryfast' if spec.get('highQualityPlayback', True) else 'ultrafast'
        else:
            crf = int(degrau["crf"])
            preset = str(degrau["preset"])
        if spec.get("crf") is not None:
            crf = max(0, min(51, int(spec["crf"])))
        if spec.get("preset"):
            preset = str(spec["preset"])[:12]
        audio_kbps = int(spec.get("audioBitrateKbps") or degrau["audioKbps"] or 192)
        if profile == "preview":
            # A prévia desktop preserva música estéreo; 128 kbps introduzia
            # divergência mensurável nos transientes do corpus FF8.
            audio_kbps = min(audio_kbps, 192 if spec.get("resolutionDivisor") else 128)
        max_kbps = int(spec.get("maxBitrateKbps") or 0)
        return {
            "crf": crf,
            "preset": preset,
            "nvencPreset": _nvenc_preset(preset),
            "audioKbps": audio_kbps,
            "maxKbps": max_kbps,
        }

    @staticmethod
    def _export_geometry(
        settings: Dict[str, Any],
        spec: Optional[Dict[str, Any]],
    ) -> tuple[int, int, float, bool]:
        """Resolve (width, height, fps, upscale) de um pedido de export.

        Precedencia: valores explicitos no spec > preset de resolucao >
        configuracao do projeto. Sem isso o usuario nao tem como pedir QHD
        ou 4K sem recriar o projeto inteiro.
        """
        spec = spec or {}
        base_w = _even(settings.get("width"), 1920, 320, 7680)
        base_h = _even(settings.get("height"), 1080, 240, 4320)
        base_fps = _float(settings.get("fps"), 30.0)
        width, height = base_w, base_h
        preset = _export_resolution(spec.get("resolution"))
        if preset and int(preset["width"]) > 0:
            width = _even(preset["width"], base_w, 320, 7680)
            height = _even(preset["height"], base_h, 240, 4320)
        if spec.get("width"):
            width = _even(spec.get("width"), width, 320, 7680)
        if spec.get("height"):
            height = _even(spec.get("height"), height, 240, 4320)
        fps = _float(spec.get("fps"), base_fps) if spec.get("fps") else base_fps
        fps = max(1.0, min(240.0, fps))
        return width, height, fps, bool(spec.get("upscale"))

    @staticmethod
    def _check_export_destination(export_dir: Path) -> None:
        try:
            with tempfile.TemporaryFile(dir=export_dir) as destination_probe:
                destination_probe.write(b"PVS")
                destination_probe.flush()
        except OSError as exc:
            raise EditorSuiteError(
                "OUTPUT_NOT_WRITABLE",
                f"Não foi possível gravar na pasta {export_dir}. Escolha outra pasta de destino ou deixe o destino vazio para usar a pasta do projeto.",
                422, str(exc),
            ) from exc

    def _export_dir(self, project_id: str, raw: Optional[str]) -> Path:
        """Destino do arquivo: pasta do projeto ou diretorio escolhido."""
        text = str(raw or "").strip()
        if not text:
            return self._project_dir(project_id) / "exports"
        candidate = Path(os.path.expanduser(text)).resolve()
        if candidate.is_dir():
            return candidate
        if candidate.parent.is_dir():
            # O usuario pode querer uma pasta nova; criar e mais util que
            # recusar, contanto que o pai exista.
            try:
                candidate.mkdir(parents=True, exist_ok=True)
                return candidate
            except OSError as exc:
                raise EditorSuiteError(
                    "INVALID_OUTPUT_DIR",
                    "Nao foi possivel criar a pasta de destino.",
                    422,
                    str(exc),
                ) from exc
        raise EditorSuiteError(
            "INVALID_OUTPUT_DIR",
            "A pasta de destino nao existe. Escolha uma pasta valida.",
            422,
        )

    @staticmethod
    def _export_filename(project: Dict[str, Any], container: Dict[str, Any], width: int, height: int) -> str:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = _safe_leaf(str(project.get("name") or "projeto"), "projeto")[:80]
        return f"{base}-{width}x{height}-{stamp}.{container['extension']}"

    @staticmethod
    def _unique_path(directory: Path, filename: str) -> Path:
        """Nunca sobrescreve uma exportacao anterior: sufixa -2, -3, ..."""
        candidate = directory / filename
        if not os.path.lexists(candidate):
            return candidate
        stem, dot, extension = filename.rpartition(".")
        if not dot:
            stem, extension = filename, ""
        for index in range(2, 1000):
            candidate = directory / f"{stem}-{index}{dot}{extension}"
            if not os.path.lexists(candidate):
                return candidate
        return directory / f"{stem}-{uuid.uuid4().hex[:8]}{dot}{extension}"

    @classmethod
    def _publish_export(cls, partial: Path, requested: Path) -> Path:
        """Publish a complete file atomically without replacing a competing export.

        Both paths are on the destination volume. Windows rename refuses an
        existing destination (including exFAT); POSIX link has the same no-clobber
        guarantee. Checking existence followed by replace would race other jobs.
        """
        for _ in range(1000):
            target = cls._unique_path(requested.parent, requested.name)
            try:
                if os.name == "nt":
                    os.rename(partial, target)
                else:
                    os.link(partial, target)
                    partial.unlink()
                return target
            except FileExistsError:
                continue
        raise EditorSuiteError("OUTPUT_NAME_CONFLICT", "Não foi possível reservar um nome de saída. Tente outra pasta.", 409)

    @staticmethod
    def _check_export_space(*directories: Path) -> None:
        # Work files and final media can be on different volumes. This is a
        # minimum reserve, not a promise of final CRF size or a disk reservation.
        for directory in dict.fromkeys(directories):
            if shutil.disk_usage(directory).free < 512 * 1024 * 1024:
                raise EditorSuiteError(
                    "LOW_DISK_SPACE",
                    f"Há menos de 512 MB livres em {directory}. Libere espaço ou escolha outro destino.",
                    507,
                )

    def export_options(self) -> Dict[str, Any]:
        """Listas que alimentam os <select> do painel de exportacao."""
        home = Path.home()
        videos = home / "Videos"
        return {
            "resolutions": _clone(EXPORT_RESOLUTIONS),
            "fps": [float(value) for value in EXPORT_FPS_CHOICES],
            "containers": _clone(EXPORT_CONTAINERS),
            "compressions": _clone(EXPORT_COMPRESSIONS),
            "home": str(home),
            "suggestedDir": str(videos if videos.is_dir() else home),
        }

    def browse_folders(self, raw: str = "") -> Dict[str, Any]:
        """Lista subdiretorios para o seletor de pasta de destino."""
        text = str(raw or "").strip()
        if not text:
            drives: List[Dict[str, str]] = []
            if os.name == "nt":
                import string

                for letter in string.ascii_uppercase:
                    root = Path(f"{letter}:/")
                    if root.exists():
                        drives.append({"name": f"{letter}:", "path": str(root)})
            home = Path.home()
            return {
                "path": "",
                "parent": "",
                "folders": drives
                or [{"name": home.name or "Casa", "path": str(home)}],
                "exists": True,
                "writable": False,
                "drives": True,
            }
        try:
            current = Path(os.path.expanduser(text)).resolve()
        except OSError as exc:
            raise EditorSuiteError("INVALID_PATH", "Caminho invalido.", 422, str(exc)) from exc
        if not current.is_dir():
            raise EditorSuiteError(
                "INVALID_PATH", "Essa pasta nao existe.", 422, str(current)
            )
        folders: List[Dict[str, str]] = []
        try:
            for child in sorted(current.iterdir(), key=lambda item: item.name.lower()):
                if not child.is_dir():
                    continue
                # Case-insensitive: no Windows o nome real e $RECYCLE.BIN.
                if child.name.startswith(".") or child.name.lower() in {
                    "$recycle.bin",
                    "system volume information",
                }:
                    continue
                folders.append({"name": child.name, "path": str(child)})
        except OSError:
            folders = []
        parent = current.parent if current.parent != current else None
        return {
            "path": str(current),
            "parent": str(parent) if parent else "",
            "folders": folders,
            "exists": True,
            "writable": os.access(str(current), os.W_OK),
            "drives": False,
        }

    def open_path(self, raw: str, reveal: bool = False) -> Dict[str, Any]:
        """Abre o destino no Explorer/Finder (o navegador nao consegue)."""
        text = str(raw or "").strip()
        if not text:
            raise EditorSuiteError("INVALID_PATH", "Informe um caminho.", 422)
        try:
            target = Path(os.path.expanduser(text)).resolve()
        except OSError as exc:
            raise EditorSuiteError("INVALID_PATH", "Caminho invalido.", 422, str(exc)) from exc
        if not target.exists():
            raise EditorSuiteError("INVALID_PATH", "Esse caminho nao existe.", 404)
        if os.name == "nt":
            if reveal:
                subprocess.Popen(
                    ["explorer", "/select,", str(target)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                os.startfile(str(target))  # noqa: S606
        else:
            opener = "xdg-open"
            subprocess.Popen(
                [opener, str(target if not reveal else target.parent)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return {"path": str(target), "reveal": bool(reveal)}

    def start_render(self, project_id: str, spec: RenderCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            from .export_presets import delivery_spec
            spec = RenderCreate(**delivery_spec(spec.model_dump(), project["settings"]))
            if spec.selectedClipIds is not None:
                if spec.regionOnly:
                    raise EditorSuiteError("EXPORT_SCOPE_CONFLICT", "Escolha seleção ou In/Out, não ambos.", 422)
                project = self._selection_render_snapshot(project, spec.selectedClipIds)
            if spec.regionOnly:
                # Item 364: valida ANTES de enfileirar. Uma regiao vazia tem de
                # virar erro na hora, nao um job que so falha depois de minutos.
                _janela_regiao(project)
            if spec.encoder == "nvenc":
                status=self.nvenc_status()
                if not status['available'] and status['state']!='checking':
                    raise EditorSuiteError('NVENC_UNAVAILABLE','NVENC indisponível. Use CPU.',422,status['reason'])
            # Valida o destino antes de enfileirar: erro de pasta tem de
            # aparecer na hora, nao no fim de um render de 10 minutos.
            destination = self._export_dir(project_id, spec.outputDir)
            destination.mkdir(parents=True, exist_ok=True)
            self._check_export_destination(destination)
            self._check_export_space(self.root, destination)
            if spec.resolution != "source" and not _export_resolution(spec.resolution):
                raise EditorSuiteError(
                    "INVALID_RESOLUTION",
                    "Resolucao de exportacao desconhecida.",
                    422,
                    spec.resolution,
                )
            if spec.compression not in EXPORT_COMPRESSION_IDS:
                raise EditorSuiteError(
                    "INVALID_COMPRESSION",
                    "Nivel de compressao desconhecido.",
                    422,
                    spec.compression,
                )
            job = self._create_job(project_id, "render", "Exportacao na fila.")
            job = self._update_job(
                job["jobId"],
                sourceRevision=int(project["revision"]),
            )
            job = self._capture_job_request(job,project,spec.model_dump(exclude_none=True))
            project_snapshot = _clone(project)
        thread = threading.Thread(
            target=self._render_worker,
            args=(job["jobId"], project_id, spec.model_dump(), project_snapshot),
            name=f"maestro-editor-render-{job['jobId'][:8]}",
            daemon=True,
        )
        thread.start()
        return job

    def _selection_render_snapshot(self, project: dict, clip_ids: list[str]) -> dict:
        ids = set(clip_ids)
        known = {c['clipId'] for c in project.get('clips') or []}
        if not ids or ids - known:
            raise EditorSuiteError("EXPORT_SELECTION_STALE", "A seleção mudou ou contém clipes ausentes. Selecione novamente.", 409)
        snapshot = _clone(project)
        snapshot['clips'] = [c for c in snapshot.get('clips') or [] if c['clipId'] in ids]
        if not any(c.get('track') == 'video' for c in snapshot['clips']):
            raise EditorSuiteError("EMPTY_TIMELINE", "A seleção precisa conter vídeo ou imagem.", 422)
        # Preserve all source/composition/automation clocks. Trimming the final
        # graph rebases output to zero without moving any original model data.
        start = min(float(c.get('timelineStart') or 0) for c in snapshot['clips'])
        end = max(float(c.get('timelineStart') or 0) + self._clip_output_duration(c) for c in snapshot['clips'])
        snapshot['region'] = {'in': start, 'out': end}
        return snapshot

    def selection_export_info(self, project_id: str, clip_ids: list[str]) -> dict:
        with self.lock:
            snapshot = self._selection_render_snapshot(self._load_project(project_id), clip_ids)
            from .group_composition import sequence_source_clock
            clock = sequence_source_clock(snapshot)
            start = to_output_time(snapshot['region']['in'], clock.time_map)
            end = min(clock.duration, to_output_time(snapshot['region']['out'], clock.time_map))
            return dict(duration=max(0.0,end-start), clipCount=len(snapshot['clips']))

    def describe_render(self,project_id: str,spec: RenderCreate) -> dict:
        """Effective settings and clock, without jobs, FFmpeg or filesystem writes."""
        with self.lock:
            project=self._load_project(project_id);self._check_revision(project,spec.expectedRevision)
            from .export_presets import delivery_spec
            from .group_composition import sequence_source_clock
            effective=delivery_spec(spec.model_dump(),project['settings'])
            if spec.selectedClipIds is not None:
                if spec.regionOnly:raise EditorSuiteError('EXPORT_SCOPE_CONFLICT','Escolha seleção ou In/Out, não ambos.',422)
                project=self._selection_render_snapshot(project,spec.selectedClipIds)
            from .group_composition import prepare_flatten_groups
            if not self._video_clips(prepare_flatten_groups(project)):
                raise EditorSuiteError('EMPTY_TIMELINE','Adicione imagem ou vídeo na timeline.',422)
            if effective['resolution']!='source' and not _export_resolution(effective['resolution']):
                raise EditorSuiteError('INVALID_RESOLUTION','Resolução de exportação desconhecida.',422)
            clock=sequence_source_clock(project);duration=clock.duration
            scope='seleção' if spec.selectedClipIds is not None else 'In/Out' if spec.regionOnly else 'sequência inteira'
            if spec.regionOnly or spec.selectedClipIds is not None:
                start,end=_janela_regiao(project)
                start=to_output_time(start,clock.time_map);end=min(clock.duration,to_output_time(end,clock.time_map))
                if end-start<.04:raise EditorSuiteError('REGION_EMPTY','O trecho não cobre a timeline.',422)
                duration=end-start
            width,height,fps,_=self._export_geometry(project['settings'],effective)
            compression=self._encoder_settings(effective['profile'],effective)
            channels=2 if spec.compatibilityPreset=='tvbox480' else spec.audioChannels
            assets={a['assetId']:a for a in project.get('assets') or []}
            labels=[str(c.get('label') or assets.get(c.get('assetId'),{}).get('name') or c.get('text') or 'Clipe')[:80]
                    for c in project.get('clips') or []] if spec.selectedClipIds is not None else []
            return dict(ok=True,width=width,height=height,fps=fps,duration=duration,
                aspect=f'{width//math.gcd(width,height)}:{height//math.gcd(width,height)}',scope=scope,
                container=effective['container'],videoCodec='H.264',encoder=effective['encoder'],
                audio=dict(included=spec.includeAudio,codec='AAC',sampleRate=48000,channels=channels,bitrateKbps=compression['audioKbps']),
                captions=dict(burned=spec.burnCaptions,sidecar=spec.captionSidecar),smartRendering=spec.smartRendering,selectionLabels=labels)

    def export_selected_clips(
        self, project_id: str, spec: SelectionExport
    ) -> Dict[str, Any]:
        """Item 271: renderiza so os clipes selecionados, re-baseados em 0."""
        with self.lock:
            project = self._load_project(project_id)
            if spec.expectedRevision is not None:
                self._check_revision(project, spec.expectedRevision)
            escolhidos = {str(cid) for cid in spec.clipIds if str(cid)}
            selecionados = [
                _clone(clip)
                for clip in project.get("clips", [])
                if str(clip.get("clipId") or "") in escolhidos
            ]
            if not selecionados:
                raise EditorSuiteError(
                    "CLIP_NOT_FOUND", "Nenhum clipe selecionado foi encontrado.", 404
                )
            if not any(str(c.get("track") or "") == "video" for c in selecionados):
                raise EditorSuiteError(
                    "EMPTY_TIMELINE", "A selecao nao tem clipe de video.", 422
                )
            base = min(_float(c.get("timelineStart"), 0.0) for c in selecionados)
            for clip in selecionados:
                clip["timelineStart"] = max(
                    0.0, _float(clip.get("timelineStart"), 0.0) - base
                )
            recorte = _clone(project)
            recorte["clips"] = selecionados
            recorte["markers"] = []
            export_dir = self._export_dir(project_id, spec.outputDir)
            export_dir.mkdir(parents=True, exist_ok=True)
            base_nome = _safe_leaf(str(project.get("name") or "projeto"), "projeto")[:80]
            stamp = time.strftime("%Y%m%d-%H%M%S")
            container = _export_container(spec.container)
            output = self._unique_path(
                export_dir, f"{base_nome}-selecao-{stamp}.{container['extension']}"
            )
            work_dir = (
                self._project_dir(project_id) / "work" / f"sel-{uuid.uuid4().hex[:8]}"
            )
            work_dir.mkdir(parents=True, exist_ok=True)
            command, total = self._render_command(
                recorte,
                output,
                profile="quality",
                encoder="cpu",
                work_dir=work_dir,
                spec={"container": spec.container},
            )
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if completed.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            raise EditorSuiteError(
                "SELECTION_EXPORT_FAILED",
                "Nao foi possivel exportar a selecao.",
                500,
                (completed.stderr or completed.stdout or "")[-400:],
            )
        return {
            "ok": True,
            "path": str(output),
            "bytes": int(output.stat().st_size),
            "duration": round(float(total), 3),
            "clips": len(selecionados),
        }

    def batch_export_sequences(
        self, project_id: str, spec: BatchExport
    ) -> Dict[str, Any]:
        """Item 270: exporta varias sequencias numa chamada.

        Uma sequencia que falha NAO cancela as outras: o resultado traz os
        arquivos gerados e a lista de erros por id.
        """
        resultados: List[Dict[str, Any]] = []
        erros: List[Dict[str, Any]] = []
        for sequence_id in spec.sequenceIds:
            try:
                info = self.export_sequence(
                    project_id,
                    SequenceExport(
                        expectedRevision=spec.expectedRevision,
                        sequenceId=str(sequence_id),
                        outputDir=spec.outputDir,
                        container=spec.container,
                    ),
                )
                resultados.append(info)
            except EditorSuiteError as exc:
                erros.append({"sequenceId": str(sequence_id), "code": exc.code})
        return {
            "ok": True,
            "exports": resultados,
            "errors": erros,
            "count": len(resultados),
        }

    def export_sequence(
        self, project_id: str, spec: SequenceExport
    ) -> Dict[str, Any]:
        """Item 272: renderiza UMA sequencia do projeto (por `sequenceId`)."""
        with self.lock:
            project = self._load_project(project_id)
            if spec.expectedRevision is not None:
                self._check_revision(project, spec.expectedRevision)
            sequencia = next(
                (
                    s
                    for s in (project.get("sequences") or [])
                    if str(s.get("sequenceId") or "") == str(spec.sequenceId)
                ),
                None,
            )
            if sequencia is None:
                raise EditorSuiteError(
                    "SEQUENCE_NOT_FOUND", "Sequencia nao encontrada.", 404
                )
            recorte = _clone(project)
            recorte["clips"] = _clone(sequencia.get("clips") or [])
            recorte["tracks"] = _clone(
                sequencia.get("tracks") or project.get("tracks") or []
            )
            recorte["settings"] = _clone(
                sequencia.get("settings") or project.get("settings") or {}
            )
            recorte["markers"] = []
            recorte["activeSequenceId"] = str(spec.sequenceId)
            export_dir = self._export_dir(project_id, spec.outputDir)
            export_dir.mkdir(parents=True, exist_ok=True)
            base_nome = _safe_leaf(str(project.get("name") or "projeto"), "projeto")[:80]
            stamp = time.strftime("%Y%m%d-%H%M%S")
            container = _export_container(spec.container)
            output = self._unique_path(
                export_dir, f"{base_nome}-sequencia-{stamp}.{container['extension']}"
            )
            work_dir = (
                self._project_dir(project_id) / "work" / f"seq-{uuid.uuid4().hex[:8]}"
            )
            work_dir.mkdir(parents=True, exist_ok=True)
            command, total = self._render_command(
                recorte,
                output,
                profile="quality",
                encoder="cpu",
                work_dir=work_dir,
                spec={"container": spec.container},
            )
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if completed.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            raise EditorSuiteError(
                "SEQUENCE_EXPORT_FAILED",
                "Nao foi possivel exportar a sequencia.",
                500,
                (completed.stderr or completed.stdout or "")[-400:],
            )
        return {
            "ok": True,
            "path": str(output),
            "bytes": int(output.stat().st_size),
            "duration": round(float(total), 3),
            "sequenceId": str(spec.sequenceId),
        }

    def export_review_copy(
        self, project_id: str, spec: ReviewCopy
    ) -> Dict[str, Any]:
        """Item 377: gera uma copia leve (480p) do projeto para revisao."""
        with self.lock:
            project = self._load_project(project_id)
            if spec.expectedRevision is not None:
                self._check_revision(project, spec.expectedRevision)
            export_dir = self._export_dir(project_id, spec.outputDir)
            export_dir.mkdir(parents=True, exist_ok=True)
            base = _safe_leaf(str(project.get("name") or "projeto"), "projeto")[:80]
            stamp = time.strftime("%Y%m%d-%H%M%S")
            output = self._unique_path(export_dir, f"{base}-review-{stamp}.mp4")
            work_dir = (
                self._project_dir(project_id) / "work" / f"review-{uuid.uuid4().hex[:8]}"
            )
            work_dir.mkdir(parents=True, exist_ok=True)
            command, total = self._render_command(
                project,
                output,
                profile="preview",
                encoder="cpu",
                work_dir=work_dir,
                preview=True,
                spec=None,
            )
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if completed.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            raise EditorSuiteError(
                "REVIEW_COPY_FAILED",
                "Nao foi possivel gerar a copia de revisao.",
                500,
                (completed.stderr or completed.stdout or "")[-400:],
            )
        return {
            "ok": True,
            "path": str(output),
            "bytes": int(output.stat().st_size),
            "duration": round(float(total), 3),
        }

    def export_frame(self, project_id: str, spec: FrameCreate) -> Dict[str, Any]:
        """Item 273: exporta UM quadro da timeline como PNG/JPEG/TIFF.

        Reusa o MESMO grafo do export (cor, efeitos, texto, sobreposicoes), so
        que parando em um tempo com `-ss` + `-frames:v 1`. O arquivo vai para a
        pasta de exportacao do projeto, com nome unico.
        """
        work_lock = None
        work_dir = None
        try:
            with self.lock:
                project = self._load_project(project_id)
                if spec.expectedRevision is not None:
                    self._check_revision(project, spec.expectedRevision)
                formato = _still_format(spec.format)
                export_dir = self._export_dir(project_id, spec.outputDir)
                export_dir.mkdir(parents=True, exist_ok=True)
                base = _safe_leaf(str(project.get("name") or "projeto"), "projeto")[:80]
                stamp = time.strftime("%Y%m%d-%H%M%S")
                output = self._unique_path(
                    export_dir, f"{base}-frame-{stamp}.{formato['ext']}"
                )
                work_dir = self._project_dir(project_id) / "work" / f"frame-{uuid.uuid4().hex[:8]}"
                work_lock = render_work_lock(self, project_id, work_dir.name)
                work_lock.acquire()
                work_dir.mkdir(parents=True, exist_ok=True)
                command, total = self._render_command(
                    project,
                    output,
                    profile="quality",
                    encoder="cpu",
                    work_dir=work_dir,
                    spec=None,
                    still=float(spec.time),
                    still_format=spec.format,
                )
                if float(spec.time) >= float(total):
                    raise EditorSuiteError(
                        "INVALID_FRAME_TIME",
                        "O tempo pedido esta fora da duracao da timeline.",
                        422,
                        {"time": float(spec.time), "duration": round(float(total), 6)},
                    )
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if completed.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
                raise EditorSuiteError(
                    "FRAME_EXPORT_FAILED",
                    "Nao foi possivel exportar o quadro.",
                    500,
                    (completed.stderr or completed.stdout or "")[-400:],
                )
            return {
                "ok": True,
                "path": str(output),
                "format": spec.format,
                "time": float(spec.time),
                "bytes": int(output.stat().st_size),
            }
        finally:
            if work_dir is not None:
                shutil.rmtree(work_dir, ignore_errors=True)
            if work_lock is not None:
                work_lock.release()

    def _render_worker(self, job_id, project_id, spec, project_snapshot, *, preview=False):
        if not self.job_service.enter_media(job_id):
            return
        try:
            self._render_worker_impl(job_id, project_id, spec, project_snapshot, preview=preview)
        finally:
            self.job_service.media_slots.release()

    def _render_worker_impl(
        self,
        job_id: str,
        project_id: str,
        spec: Dict[str, Any],
        project_snapshot: Dict[str, Any],
        *,
        preview: bool = False,
    ) -> None:
        render_started_at = time.perf_counter()
        process: Optional[subprocess.Popen[str]] = None
        work_dir = self._project_dir(project_id) / "work" / job_id
        work_lock = render_work_lock(self, project_id, job_id)
        work_lock.acquire()
        try:
            if not preview and spec.get('encoder')=='nvenc':
                status=self.nvenc_status(wait=True)
                if not status['available']:
                    raise EditorSuiteError('NVENC_UNAVAILABLE','NVENC indisponível. Você pode repetir com CPU.',422,status['reason'])
            work_dir.mkdir(parents=True, exist_ok=True)
            self._update_job(
                job_id,
                status="running",
                progress=2,
                message="Preparando pre-visualizacao." if preview else "Preparando timeline.",
            )
            project = _clone(project_snapshot)
            # O renderer preserva o limite de composicao de cada filha.
            export_id = uuid.uuid4().hex
            if preview:
                # 2.1: o preview NAO toca no projeto -- se incrementasse a
                # revisao, invalidaria a si mesmo e a interface entraria em
                # loop de re-render.
                export_dir = self._project_dir(project_id) / "preview"
                export_dir.mkdir(parents=True, exist_ok=True)
                revision = int(project.get("revision") or 1)
                variant = (f"-d{spec['resolutionDivisor']}-{spec.get('sourceKey') or 'legacy'}"
                           if spec.get("resolutionDivisor") else "")
                if not spec.get('highQualityPlayback', True):
                    variant = '-draft'+variant
                if spec.get('regionOnly'):
                    import hashlib
                    region_key = hashlib.sha256(json.dumps(_janela_regiao(project)).encode()).hexdigest()[:12]
                    variant = '-window'+region_key+variant
                final_path = export_dir / f"preview-r{revision}{variant}.mp4"
                partial_path = export_dir / f".preview-r{revision}-{job_id}.partial.mp4"
            else:
                container = _export_container(spec.get("container"))
                geometry = self._export_geometry(project.get("settings") or {}, spec)
                export_dir = self._export_dir(project_id, spec.get("outputDir"))
                export_dir.mkdir(parents=True, exist_ok=True)
                self._check_export_destination(export_dir)
                self._check_export_space(self.root, export_dir)
                final_path = self._unique_path(
                    export_dir, self._export_filename(project, container, geometry[0], geometry[1])
                )
                partial_path = export_dir / f".{export_id}.partial.{container['extension']}"
            # Export and explicitly regional previews share the same graph. A
            # janela CRONOLOGICA serve o recorte do video (o `_render_command`
            # converte para tempo de saida) e o sidecar de legendas (que vive
            # no tempo cronoLOGICO da timeline).
            janela_regiao = (
                None
                if not (spec.get("regionOnly") or (not preview and spec.get("selectedClipIds")))
                else _janela_regiao(project)
            )
            preview_metadata: Dict[str, Any] = {}
            command, duration = self._render_command(
                project,
                partial_path,
                profile="preview" if preview else str(spec.get("profile") or "quality"),
                encoder=str(spec.get("encoder") or "cpu"),
                work_dir=work_dir,
                preview=preview,
                spec=spec,
                window=janela_regiao,
                metadata=preview_metadata if preview or spec.get('smartRendering') else None,
            )
            if preview:
                preview_metadata.update(highQualityPlayback=spec.get('highQualityPlayback', True),
                    encoding=self._encoder_settings('preview', spec),
                    previewPipeline=dict(composition='project-resolution',
                        downscale='lanczos' if spec.get('highQualityPlayback', True) else 'bilinear'))
                self._update_job(job_id, progress=5, message="Renderizando pre-visualizacao.")
            else:
                self._update_job(job_id, progress=5, message="Renderizando no FFmpeg.")
            try:
                import provisioning

                provisioning.release_vram_for_render()
            except Exception:  # noqa: BLE001
                pass
            output_tail: List[str] = []
            smart_details = None
            interpolation_state, interpolation_reused, interpolation_verified = None, False, False
            if preview:
                from .interpolation_cache import prepare as prepare_interpolation
                interpolation_state, interpolation_reused = prepare_interpolation(
                    self, project, spec, job_id, work_dir, partial_path, preview_metadata)
            if not preview and spec.get('smartRendering'):
                from .smart_export import render_smart_export
                self._update_job(job_id,message='Verificando fontes e trechos para Smart Rendering…')
                smart_details=render_smart_export(self,project,spec,job_id,work_dir,partial_path,preview_metadata,command)
                if smart_details.get('used'):
                    try:
                        maintenance=prune_preview_cache(self,protected_paths=(partial_path,),protected_project_id=project_id)
                        smart_details['globalCache']={k:maintenance[k] for k in ('totalBytes','totalBudgetMiB','overBudgetBytes')}
                    except Exception:
                        _log.exception('Falha ao aplicar o limite global após Smart Rendering')
                        smart_details['cacheMaintenanceFailed']=True
            if interpolation_reused or (smart_details and smart_details.get('used')):
                return_code = 0
            elif preview and _cache_eligible(preview_metadata, spec):
                interpolation_verified = bool(render_cached_preview(self, project, spec, job_id, work_dir,
                                      partial_path, preview_metadata, command))
                return_code = 0
            else:
                process = self.start_process(job_id, subprocess.Popen,
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                last_progress = 5
                assert process.stdout is not None
                for raw_line in process.stdout:
                    line = raw_line.strip()
                    if line:
                        output_tail.append(line)
                        output_tail = output_tail[-120:]
                    if "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    if key not in {"out_time_us", "out_time_ms"}:
                        continue
                    seconds = _float(value, 0.0) / 1_000_000.0
                    progress = max(5, min(97, int((seconds / max(duration, 0.001)) * 92) + 5))
                    if progress > last_progress:
                        last_progress = progress
                        self._update_job(
                            job_id,
                            progress=progress,
                            message=f"Renderizando {progress}%.",
                        )
                    current = self.get_job(job_id)
                    if current.get("status") == "canceling" and process.poll() is None:
                        process.terminate()
                return_code = process.wait()
            current = self.get_job(job_id)
            if current.get("status") == "canceling":
                partial_path.unlink(missing_ok=True)
                self._update_job(
                    job_id,
                    status="canceled",
                    progress=100,
                    message=(
                        "Pre-visualizacao cancelada."
                        if preview
                        else "Exportacao cancelada; projeto preservado."
                    ),
                )
                return
            if return_code != 0 or not partial_path.is_file() or partial_path.stat().st_size == 0:
                if "no space left on device" in "\n".join(output_tail).lower():
                    raise EditorSuiteError(
                        "LOW_DISK_SPACE", "O disco ficou sem espaço durante a exportação. Libere espaço e tente novamente.",
                        507, "\n".join(output_tail)[-4000:],
                    )
                raise EditorSuiteError(
                    "NVENC_RENDER_FAILED" if spec.get('encoder')=='nvenc' else "RENDER_FAILED",
                    "A exportação com NVENC não foi concluída. Você pode repetir com CPU." if spec.get('encoder')=='nvenc' else "O FFmpeg não conseguiu exportar a timeline.",
                    500,
                    "\n".join(output_tail)[-4000:],
                )
            if preview:
                from .preview_cache import probe_preview_clock
                preview_metadata["frameClock"] = probe_preview_clock(self, partial_path)
                from .interpolation_cache import finish as finish_interpolation
                finish_interpolation(self, project, job_id, partial_path, preview_metadata,
                                     interpolation_state, verified=interpolation_verified)
            elif spec.get("targetSizeMb") and partial_path.stat().st_size > float(spec["targetSizeMb"]) * 1_000_000:
                raise EditorSuiteError(
                    "EXPORT_SIZE_EXCEEDED",
                    "O encoder excedeu o tamanho solicitado. Reduza a resolução ou escolha uma compressão maior e tente novamente.",
                    422,
                )
            with self.lock:
                if self.job_service.is_canceled(job_id) or (preview and self._preview_jobs.get(project_id) != job_id):
                    partial_path.unlink(missing_ok=True)
                    self._update_job(job_id, status="canceled", progress=100, message="Previa substituida por uma versao mais recente.")
                    return
                if preview:
                    os.replace(partial_path, final_path)
                else:
                    final_path = self._publish_export(partial_path, final_path)
                if preview:
                    preview_metadata.update(revision=revision, filename=final_path.name,
                                            resolutionDivisor=spec.get("resolutionDivisor"),
                                            sourceKey=spec.get("sourceKey", ""), duration=duration)
                    preview_metadata["renderDurationMs"] = max(
                        0, int(round((time.perf_counter() - render_started_at) * 1000)))
                    _atomic_json(final_path.with_suffix(".json"), preview_metadata)
            if preview:
                self._prune_previews(project_id)
                try:
                    cache_maintenance = prune_preview_cache(
                        self, protected_paths=(final_path,), protected_project_id=project_id
                    )
                    preview_metadata["globalCache"] = {
                        "bytes": cache_maintenance["totalBytes"],
                        "budgetBytes": cache_maintenance["totalBudgetMiB"] * 1024**2,
                        "removedBytes": cache_maintenance["removedBytes"],
                        "overBudgetBytes": cache_maintenance["overBudgetBytes"],
                    }
                except Exception:  # A falha na poda nao invalida a pre-visualizacao pronta.
                    _log.exception("Falha ao aplicar o limite global do cache de prévia")
                self._update_job(
                    job_id,
                    status="completed",
                    progress=100,
                    message="Pre-visualizacao pronta.",
                    result={"preview": {**preview_metadata, "size": final_path.stat().st_size,
                            "url": f"/api/editor/projects/{urllib.parse.quote(project_id)}/preview/content",
                            "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}},
                )
                return
            # Item 126: sidecar de legendas ao lado do video. Acessorio:
            # qualquer falha aqui NAO pode derrubar a exportacao do video.
            sidecar = None
            sidecar_warning = None
            formato_sidecar = spec.get("captionSidecar")
            if formato_sidecar:
                try:
                    sidecar = self.write_caption_sidecar(
                        project, final_path, formato_sidecar, window=janela_regiao
                    )
                    if sidecar is None:
                        sidecar_warning = "Não há legendas no trecho exportado para salvar em arquivo separado."
                except Exception as exc:  # O vídeo pronto continua disponível.
                    sidecar_warning = f"Vídeo pronto, mas a legenda separada não foi salva: {exc}"
            digest = _sha256_file(final_path)
            probe = self._probe(final_path)
            project_dir = self._project_dir(project_id)
            inside = project_dir in final_path.parents or final_path.parent == project_dir
            export = {
                "exportId": export_id,
                "filename": final_path.name,
                # Fora da pasta do projeto (destino escolhido) o caminho
                # relativo nao existe: guardamos o absoluto.
                "relativePath": (
                    final_path.relative_to(project_dir).as_posix() if inside else ""
                ),
                "absolutePath": str(final_path),
                "container": container["id"],
                "width": int(geometry[0]),
                "height": int(geometry[1]),
                "fps": float(geometry[2]),
                "upscale": bool(geometry[3]),
                "size": final_path.stat().st_size,
                "sha256": digest,
                "duration": probe["duration"],
                "createdAt": _now_iso(),
                "profile": spec.get("profile"),
                "encoder": spec.get("encoder"),
                "captionSidecar": sidecar,
                "captionSidecarWarning": sidecar_warning,
                "scope": "selection" if spec.get("selectedClipIds") else "inout" if spec.get("regionOnly") else "sequence",
                "selectedClipIds": list(spec.get("selectedClipIds") or []),
                "smartRendering": smart_details,
                "audioPolicy": {"included":spec.get('includeAudio',True),"channels":2 if spec.get('compatibilityPreset')=='tvbox480' else spec.get('audioChannels'),"sampleRate":48000},
            }
            with self.lock:
                latest = self._load_project(project_id)
                latest.setdefault("exports", []).insert(0, export)
                saved = self._save_project(latest)
            decorated = self._decorate_project(saved)
            result_export = next(
                item for item in decorated["exports"] if item["exportId"] == export_id
            )
            self._update_job(
                job_id,
                status="completed",
                progress=100,
                message=sidecar_warning or ((smart_details.get('reason')+' Vídeo pronto.') if smart_details and not smart_details.get('used') else "Video pronto para assistir ou baixar."),
                result={"export": result_export},
            )
        except PreviewCanceled:
            self._update_job(job_id, status="canceled", progress=100, message="Prévia cancelada." if preview else "Exportação cancelada; projeto preservado.")
        except EditorSuiteError as exc:
            self._update_job(
                job_id,
                status="failed",
                progress=100,
                message=str(exc),
                error={"code": exc.code, "message": str(exc), "details": exc.details},
            )
        except OSError as exc:
            code = "LOW_DISK_SPACE" if exc.errno == errno.ENOSPC else "OUTPUT_IO_ERROR"
            message = ("O disco ficou sem espaço durante a exportação. Libere espaço e tente novamente."
                       if code == "LOW_DISK_SPACE" else
                       "Não foi possível gravar a exportação. Confira o destino e tente novamente.")
            self._update_job(job_id, status="failed", progress=100, message=message,
                             error={"code": code, "message": message, "details": str(exc)})
        except Exception as exc:
            self._update_job(
                job_id,
                status="failed",
                progress=100,
                message="Falha inesperada na exportacao.",
                error={"code": "RENDER_FAILED", "message": str(exc)},
            )
        finally:
            self.unregister_process(job_id)
            if process and process.stdout:
                try:
                    process.stdout.close()
                except (OSError, ValueError):
                    pass
            if process is not None and process.poll() is None:
                try:
                    process.kill()
                    process.wait(timeout=3)
                except (OSError, ValueError):
                    pass
                except subprocess.TimeoutExpired:
                    pass
            if "partial_path" in locals():
                try:
                    partial_path.unlink(missing_ok=True)
                except OSError:
                    pass
            shutil.rmtree(work_dir, ignore_errors=True)
            try:
                self._finalize_job(job_id)
            finally:
                work_lock.release()

    # -- 2.1 preview composto ---------------------------------------------
    #
    # Preview e RENDER, nao simulacao: reusa `_render_command` inteiro, entao
    # texto queimado, transicoes, efeitos e velocidade aparecem exatamente
    # como vao sair no export. Um preview que mente e pior que preview lento.

    def _preview_dir(self, project_id: str) -> Path:
        return self._project_dir(project_id) / "preview"

    def _prune_previews(self, project_id: str, keep: int = 2) -> None:
        """Mantém as últimas composições distintas, incluindo undo/redo."""
        directory = self._preview_dir(project_id)
        if not directory.is_dir():
            return
        files = sorted(
            (item for item in directory.glob("preview-r*.mp4") if item.is_file()),
            # Hard links de composições reutilizadas compartilham mtime.
            # O sidecar registra a publicação independente de cada revisão.
            key=lambda item: (item.with_suffix(".json") if item.with_suffix(".json").is_file()
                              else item).stat().st_mtime_ns,
            reverse=True,
        )
        retained = set()
        stale_files = []
        for item in files:
            identity = item.name
            try:
                data = _read_json(item.with_suffix(".json"))
                key = (data.get("compositionCache") or {}).get("key")
                if isinstance(key, str) and key:
                    identity = key
            except (EditorSuiteError, AttributeError, TypeError):
                pass
            if identity not in retained and len(retained) < keep:
                retained.add(identity)
            else:
                stale_files.append(item)
        for stale in stale_files:
            try:
                stale.unlink(missing_ok=True)
                stale.with_suffix(".json").unlink(missing_ok=True)
            except OSError:
                # Windows pode manter um cache aberto no decoder.
                continue

    def preview_state(self, project_id: str, *, source_key: str | None = None,
                      resolution_divisor: int | None = None) -> Optional[Dict[str, Any]]:
        """Metadados do ultimo preview valido, ou None se ainda nao ha um."""
        directory = self._preview_dir(project_id)
        if not directory.is_dir():
            return None
        candidates = [
            item for item in directory.glob("preview-r*.mp4") if item.is_file()
        ]
        if source_key is not None and resolution_divisor is not None:
            suffix = f"-d{resolution_divisor}-{source_key or 'legacy'}"
            candidates = [item for item in candidates if item.stem.endswith(suffix)]
        if not candidates:
            return None
        # A revisão é publicada no sidecar; hard links compartilham os
        # timestamps do vídeo e não podem indicar a edição mais recente.
        def published_at(item):
            sidecar = item.with_suffix(".json")
            return (sidecar if sidecar.is_file() else item).stat().st_mtime
        latest = max(candidates, key=published_at)
        try:
            revision = int(str(latest.stem).split("-r")[-1].split("-")[0])
        except (IndexError, ValueError):
            revision = 0
        metadata = {}
        try:
            metadata = _read_json(latest.with_suffix(".json"))
            if not isinstance(metadata, dict):
                metadata = {}
        except EditorSuiteError:
            pass
        return {
            **metadata,
            "revision": revision,
            "filename": latest.name,
            "size": latest.stat().st_size,
            "updatedAt": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(published_at(latest))
            ),
            "url": (
                f"/api/editor/projects/{urllib.parse.quote(project_id)}/preview/content"
            ),
        }

    def preview_file(self, project_id: str) -> Path:
        state = self.preview_state(project_id)
        if not state:
            raise EditorSuiteError(
                "PREVIEW_NOT_READY", "Ainda nao ha pre-visualizacao gerada.", 404
            )
        path = (self._preview_dir(project_id) / str(state["filename"])).resolve()
        if self._preview_dir(project_id) not in path.parents or not path.is_file():
            raise EditorSuiteError("PREVIEW_NOT_READY", "Pre-visualizacao indisponivel.", 404)
        return path

    def start_preview(self, project_id: str, spec: PreviewCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            if spec.regionOnly:
                _janela_regiao(project)
            # Um preview por projeto: se o usuario continua editando, o
            # anterior ja esta obsoleto e so consumiria CPU/GPU.
            previous = str(self._preview_jobs.get(project_id) or "")
            if previous:
                try:
                    previous_job = self.get_job(previous)
                    if (previous_job.get("sourceRevision") == project["revision"]
                            and previous_job.get("resolutionDivisor") == spec.resolutionDivisor
                            and previous_job.get("highQualityPlayback", True) == spec.highQualityPlayback
                            and previous_job.get("regionOnly", False) == spec.regionOnly
                            and previous_job.get("sourceKey", "") == spec.sourceKey
                            and previous_job.get("segmentCache", False) == spec.segmentCache
                            and previous_job.get("rebuildCache", False) == spec.rebuildCache
                            and previous_job["status"] in {"queued", "running"}):
                        return previous_job
                    self.cancel_job(previous)
                except EditorSuiteError:
                    pass
            job = self._create_job(project_id, "preview", "Pre-visualizacao na fila.")
            job = self._update_job(
                job["jobId"],
                sourceRevision=int(project["revision"]),
                resolutionDivisor=spec.resolutionDivisor,
                highQualityPlayback=spec.highQualityPlayback,
                regionOnly=spec.regionOnly,
                sourceKey=spec.sourceKey,
                segmentCache=spec.segmentCache,
                rebuildCache=spec.rebuildCache,
            )
            self._preview_jobs[project_id] = job["jobId"]
            job = self._capture_job_request(job,project,spec.model_dump(exclude_none=True))
            project_snapshot = _clone(project)
        thread = threading.Thread(
            target=self._render_worker,
            args=(job["jobId"], project_id, spec.model_dump(), project_snapshot),
            kwargs={"preview": True},
            name=f"pemara-editor-preview-{job['jobId'][:8]}",
            daemon=True,
        )
        thread.start()
        return job

    def export_path(self, project_id: str, export_id: str) -> tuple[Path, Dict[str, Any]]:
        export_id = _safe_id(export_id, "Exportacao")
        with self.lock:
            project = self._load_project(project_id)
            export = next(
                (item for item in project.get("exports", []) if item.get("exportId") == export_id),
                None,
            )
            if not export:
                raise EditorSuiteError("EXPORT_NOT_FOUND", "Exportacao nao encontrada.", 404)
            project_dir = self._project_dir(project_id)
            absolute = str(export.get("absolutePath") or "").strip()
            if absolute:
                # Exportacao salva fora do projeto: o absoluto e a unica
                # referencia disponivel.
                path = Path(absolute).resolve()
                if not path.is_file():
                    raise EditorSuiteError("EXPORT_NOT_FOUND", "Arquivo exportado nao encontrado.", 404)
                return path, _clone(export)
            path = (project_dir / export["relativePath"]).resolve(strict=True)
            if project_dir not in path.parents or not path.is_file():
                raise EditorSuiteError("EXPORT_NOT_FOUND", "Arquivo exportado nao encontrado.", 404)
            return path, _clone(export)

    def capcut_local_handoff_path(
        self,
        project_id: str,
        mode: str,
    ) -> tuple[Path, Dict[str, Any]]:
        """Materializa um pacote deterministico para o editor CapCut Local/LLM."""

        normalized_mode = str(mode or "quick").strip().lower()
        if normalized_mode not in {"quick", "editable"}:
            raise EditorSuiteError(
                "INVALID_HANDOFF_MODE",
                "Use o modo quick ou editable.",
                422,
            )
        with self.lock:
            project = _clone(self._load_project(project_id))
            project_dir = self._project_dir(project_id)
            handoff_dir = (project_dir / "handoffs").resolve()
            if handoff_dir.parent != project_dir:
                raise EditorSuiteError(
                    "INVALID_HANDOFF_PATH",
                    "Destino do pacote local invalido.",
                    500,
                )
            handoff_dir.mkdir(parents=True, exist_ok=True)
            revision = max(1, int(project.get("revision") or 1))
            filename = (
                f"capcut-local-{project_id[:12]}-r{revision}-{normalized_mode}.zip"
            )
            target = handoff_dir / filename
            if target.is_file():
                return target, {
                    "mode": normalized_mode,
                    "filename": filename,
                    "cached": True,
                    "revision": revision,
                    "size": target.stat().st_size,
                    "sha256": _sha256_file(target),
                }
            try:
                result = create_capcut_local_handoff(
                    project,
                    project_dir,
                    target,
                    mode=normalized_mode,
                )
            except CapCutHandoffError as exc:
                status = 413 if exc.code in {
                    "FILE_TOO_LARGE",
                    "PACKAGE_TOO_LARGE",
                    "TOO_MANY_FILES",
                } else 422
                raise EditorSuiteError(
                    f"CAPCUT_HANDOFF_{exc.code}",
                    str(exc),
                    status,
                    exc.details,
                ) from exc
            return result.path, {
                "mode": result.mode,
                "filename": filename,
                "cached": False,
                "revision": revision,
                "size": result.package_size,
                "sha256": result.package_sha256,
                "fileCount": result.file_count,
                "sourceBytes": result.source_bytes,
            }

    def _ffmpeg_has_encoder(self, name: str) -> bool:
        try:
            proc = subprocess.run(
                [self.ffmpeg, "-hide_banner", "-encoders"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            return proc.returncode == 0 and name in proc.stdout
        except (OSError, subprocess.SubprocessError):
            return False

    def _ffmpeg_has_filter(self, name: str) -> bool:
        try:
            proc = subprocess.run(
                [self.ffmpeg, "-hide_banner", "-filters"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            return proc.returncode == 0 and re.search(rf"\b{re.escape(name)}\b", proc.stdout) is not None
        except (OSError, subprocess.SubprocessError):
            return False
