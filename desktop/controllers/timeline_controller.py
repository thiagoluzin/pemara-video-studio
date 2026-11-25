"""TimelineController — a ponte QML <-> nucleo da timeline.

Arquitetura (secao 1 do plano de correcao) e onde cada peca mora:

    TimelineEngine        backend/editor_core/timeline.py      estado real
    EditCommandManager    backend/editor_core/edit_commands.py operacoes
    SnapEngine            backend/editor_core/snap_engine.py   so sugere tempo
    SelectionModel        backend/editor_core/selection.py     selecao
    Playhead              backend/editor_core/playhead.py      cursor temporal
    UndoRedoManager       copilot/task_groups.py               historico
    Renderer/TimelineView desktop/qml/Timeline*.qml            so desenho

Este arquivo e **so a ponte**: converte pixel <-> tempo, guarda estado de
interface e emite sinais. Nenhuma regra de edicao mora aqui.

A regra que a correcao existe para garantir: **o ima nao e o motor.** Toda
operacao funciona com o ima ligado e desligado. O `SnapEngine` recebe uma
posicao desejada e devolve onde ela cai; quem executa continua sendo a
operacao. Nunca existe `if snap: mover()`.

O tempo e a unica grandeza real (secao 2): pixel e projecao, e a projecao
inteira mora no `TimeMapper`. Nenhum `* pxPerSecond` solto aqui.
"""

from __future__ import annotations

import sys
import math
import threading
import uuid
import copy
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Property, QObject, Signal, Slot

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from copilot.task_groups import get_history  # noqa: E402
from desktop.local_paths import local_path  # noqa: E402
from desktop.controllers.source_frame_controller import SourceFrameController  # noqa: E402

from editor_core.common import (  # noqa: E402
    DEFAULT_TRACK_ORDER,
    MAX_EFFECTS,
    OVERLAY_ANIMATIONS,
    _media_category,
    EditorSuiteError,
)
from editor_core.effect_stack import editable_effects, validate_effect_order  # noqa: E402
from editor_core.audio_mix_edit import AudioMixCommand  # noqa: E402
from editor_core.overlay_graph import OVERLAY_DEFAULTS, OVERLAY_RANGES  # noqa: E402
from editor_core.group_composition import prepare_flatten_groups,composition_context  # noqa: E402
from editor_core.composition_views import (  # noqa: E402
    composition_view_model, composition_view_point, resolve_composition_view,
)
from editor_core.effects_registry import (  # noqa: E402  (item 43)
    EFFECTS as REGISTRO_EFEITOS,
    category_specs as effect_category_specs,
    effect_specs,
    normalize_effect_values,
)
from editor_core.audio_registry import (  # noqa: E402  (item 61)
    AUDIO_EFFECTS as REGISTRO_AUDIO,
    MAX_AUDIO_EFFECTS,
    audio_category_specs,
    audio_effect_specs,
    normalize_audio_values,
)
from editor_core.presets import (  # noqa: E402  (itens 45/82)
    apply_preset,
    preset_from_stack,
    preset_from_audio_stack,
)
from editor_core.render_graph import (  # noqa: E402
    EFFECT_RANGES,
    clip_output_duration,
    normalize_blend_mode,
)
from editor_core.responsive import (  # noqa: E402  (item 32)
    ASPECT_PRESET_IDS,
    ASPECT_PRESETS,
    aspect_of,
    normalize_aspect,
)
from editor_core.transitions_registry import (  # noqa: E402  (item 44)
    ALIGNMENTS as TRANSITION_ALIGNMENTS,
    EASINGS as TRANSITION_EASINGS,
    LEGADOS as TRANSITION_LEGADOS,
    get_transition,
    list_by_category as transition_categories,
    normalize_transition_v2,
    transition_specs,
)
from editor_core.edit_commands import (  # noqa: E402
    AddClipCommand,
    AddCompositionAssetCommand,
    SetStillImageDurationCommand,
    AddMarkerCommand,
    AddTextClipCommand,
    DeleteClipCommand,
    DeleteClipsCommand,
    EditCommandManager,
    UnlinkSourceAVCommand,
    SourceAVAssemblyCommand,
    CopySourceClipsCommand,
    ExtractRangeCommand,
    DeleteTranscriptRangeCommand,
    InsertClipCommand,
    JoinClipsCommand,
    NudgeClipsCommand,
    MoveClipCommand,
    MoveSelectionCommand,
    MoveProjectedSelectionCommand,
    GroupSelectionCommand,
    OverwriteClipCommand,
    PatchMarkerCommand,
    PasteAttributesCommand,
    AlignClipsCommand,
    RemoveAttributesCommand,
    RemoveMarkerCommand,
    RippleDeleteCommand,
    RippleTrimCommand,
    RippleDeleteGapCommand,
    SetClipFieldsCommand,
    SetAspectRatioCommand,
    SetMasterEffectsCommand,
    SetRegionCommand,
    SetTrackFieldsCommand,
    SetCompositionTrackFieldsCommand,
    SlipClipCommand,
    TemporalEditCommand,
    SplitClipCommand,
    SplitCompositionViewCommand, SlipCompositionViewCommand, TrimCompositionViewCommand, RateCompositionViewCommand, RollCompositionViewCommand, SlideCompositionViewCommand, MoveCompositionViewCommand,
    DeleteCompositionOwnerCommand, PasteCompositionOwnerCommand, TemporalCompositionOwnerCommand,
    SplitClipsCommand,
    SplitProjectedSelectionCommand,
    NestClipsCommand,
    FlattenSequenceCommand,
    SetCompositionGroupFieldsCommand,
    TrimClipCommand,
    EdgeTrimCommand,
)
from editor_core.playhead import Playhead  # noqa: E402
from editor_core.temporal_map import ClipTimeMap  # noqa: E402  (monitor de trim, P328)
from editor_core.keyframes import (  # noqa: E402  (itens 16/89/90 na UI)
    EDITOR_TYPES as KEYFRAME_EDITOR_TYPES,
    normalize_keyframes,
    value_at as keyframe_value_at,
)
from editor_core.keyframe_editor import (  # noqa: E402  (item 17)
    PROP_FIELDS as KEYFRAME_FIELDS,
    PROP_LABELS as KEYFRAME_LABELS,
    PROP_ORDER as KEYFRAME_PROPS,
    add_keyframe,
    graph_data as keyframe_graph_data,
    graph_point_to_keyframe as keyframe_graph_point,
    index_at as keyframe_index_at,
    keyframe_range,
    move_keyframe,
    points_of as keyframe_points,
    remove_keyframe,
    same_keyframes,
    set_keyframe_type,
    static_value as keyframe_static_value,
    toggle_keyframe,
)
from editor_core.automation import (  # noqa: E402  (itens 344/345)
    AUTOMATION_MODES,
    apply_automation,
    automation_records,
    normalize_automation_mode,
)
from editor_core.selection import SelectionModel  # noqa: E402
from editor_core.snap_engine import (  # noqa: E402
    DEFAULT_THRESHOLD_PX,
    SnapEngine,
    SnapResult,
    SnapTarget,
    collect_targets,
)
from editor_core.time_model import (  # noqa: E402
    DEFAULT_FPS,
    MIN_PX_PER_SECOND,
    TimeMapper,
    normalize_fps,
    quantize_time,
)

# Ordem de exibicao padrao da timeline (topo -> base): video no topo, audio
# embaixo -- como um NLE de verdade. Igual a DEFAULT_TRACK_ORDER do nucleo.
TRACK_ORDER = DEFAULT_TRACK_ORDER
TRILHA_POR_TIPO = {"video": "video", "image": "video", "audio": "voice"}
TRACK_LABELS = {
    "video": "V1 · Vídeo",
    "voice": "A1 · Voz",
    "music": "A2 · Música",
    "sfx": "A3 · Efeitos",
    "text": "T1 · Texto",
    "caption": "C1 · Legendas",
    "overlay": "V2 · Sobreposição",
}
# Duracao minima de um clipe depois de aparar. Abaixo disso o clipe some da
# tela e o usuario nao consegue pegar de volta para desfazer.
MIN_CLIP_SECONDS = 0.05
# Teto do zoom do slider da Timeline.qml.
MAX_PX_PER_SECOND = 240.0

# Item 31: o usuario pensa em left/right/top/bottom; o comando guarda
# start/end, que vale para os dois eixos.
_ALINHAR_SINONIMOS = {
    "left": "start",
    "right": "end",
    "top": "start",
    "bottom": "end",
    "middle": "center",
    "distribute-horizontal": "distribute",
    "distribute-vertical": "distribute",
}


def _kind_from_track(track_id: str) -> str:
    """Tipo de midia de uma faixa: parte antes de ':' (V1 -> video, V2 -> video)."""
    return str(track_id or "").split(":", 1)[0]


def _num(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float(default)
    if result != result:  # NaN
        return float(default)
    return result


class TimelineController(QObject):
    """Ponte QML <-> EditorSuite para a timeline."""

    projectChanged = Signal()
    sequenceContextChanging = Signal()
    compositionViewSeekRequested = Signal(float)
    timelineChanged = Signal()
    historyRestored = Signal()
    historyRefreshStarted = Signal(bool)
    selectionChanged = Signal()
    clipboardChanged = Signal()
    dragPreviewChanged = Signal()
    playheadChanged = Signal()
    snapChanged = Signal()
    handToolChanged = Signal()
    trimModeChanged = Signal()
    snapIndicatorChanged = Signal()
    debugChanged = Signal()
    errorOccurred = Signal(str)
    # Item 17: um sinal so para o painel do Editor de Curvas -- a propriedade
    # escolhida, o catalogo e a curva mudam juntos.
    keyframesChanged = Signal()
    # Itens 344/345: modo de automacao e captura em andamento mudam juntos.
    automationChanged = Signal()
    # Mensagem de cortesia (nao e erro): "3 clipes copiados".
    infoOccurred = Signal(str)
    # Item 294: o painel de Historico rele a lista de acoes e a posicao atual
    # sempre que a pilha de desfazer/refazer muda.
    historyChanged = Signal()
    audioStreamsLoadingChanged = Signal()
    _audioStreamsLoaded = Signal(str, str)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._active_sequence_id = ""
        self._source_frames = SourceFrameController(suite, self)
        self._source_frames.errorOccurred.connect(self.errorOccurred)
        self._audio_streams_loading = False
        self._audioStreamsLoaded.connect(self._finish_audio_streams)
        self._tracks: List[dict] = []
        self._composition_groups: Dict[str, dict] = {}
        self._composition_owners: List[dict] = []
        self._display_tracks: List[dict] = []
        self._selected_composition_id = ''
        self._assets: Dict[str, dict] = {}
        self._spans: List[tuple] = []
        self._markers: List[dict] = []
        self._region: Dict[str, float] = {}
        self._revision = 0
        self._pose_project = {}
        self._duration = 0.0
        self._settings: Dict[str, Any] = {}
        self._fps = DEFAULT_FPS

        self._selection = SelectionModel()
        get_history(suite).bind_selection_reader(self._capture_history_selection)
        self._playhead = Playhead(0.0, fps=DEFAULT_FPS)
        self._snap = SnapEngine(DEFAULT_THRESHOLD_PX)
        self._mapper = TimeMapper(60.0)
        self._commands = EditCommandManager(suite, get_history(suite))

        self._frame_accuracy = True
        # Ima ligado por padrao, com a tolerancia em PIXELS (secao 5).
        self._snap_enabled = True
        self._ripple_trim_enabled = False
        self._hand_tool = False
        from desktop.controllers.auto_reframe_controller import AutoReframeController
        self._auto_reframe = AutoReframeController(self)
        from desktop.controllers.motion_controller import MotionController
        self._motion = MotionController(self)
        from desktop.controllers.mask_tracking_controller import MaskTrackingController
        self._mask_tracking = MaskTrackingController(self)
        from desktop.controllers.warp_controller import WarpController
        self._warp = WarpController(self)
        self._snap_indicator: Dict[str, Any] = {"visible": False, "time": 0.0, "kind": ""}
        self._drag: Dict[str, Any] = {}
        self._clipboard: List[dict] = []
        self._clipboard_compositions: List[dict] = []
        self._owner_clipboard = None
        self._parameter_gesture: dict = {}
        self._slip_context: dict = {}
        from desktop.controllers.slip_admission_controller import SlipAdmissionController
        self._slip_admission = SlipAdmissionController(self)
        self._temporal_context: dict = {}
        # Monitor de trim (P328): modo aberto/fechado, clipe alvo e a escala
        # da banda (o ima do monitor e medido nos pixels DELE).
        self._trim_monitor: Dict[str, Any] = {"active": False, "clipId": ""}
        self._trim_monitor_scale: float = 0.0
        # Trim dinamico (P329): ligado, borda que segue o playhead e o valor
        # pendente (ainda nao gravado).
        self._dynamic_trim: Dict[str, Any] = {"active": False, "edge": "end", "pending": None}
        # Borda em foco no monitor (trim dinamico e JKL trim compartilham).
        self._trim_edge: str = "end"
        # JKL trim (P330): ligado, token do gesto e o nivel do shuttle.
        self._jkl_trim: Dict[str, Any] = {"active": False, "token": "", "rate": 0, "direction": 0}
        self._debug: Dict[str, Any] = {}
        # Itens 344/345: automacao (Off/Read/Write/Latch/Touch) do painel.
        self._automation_mode = "off"
        self._automation_recording = False
        self._automation_samples: List[dict] = []
        # Item 294: cache do painel de Historico (lista de acoes + posicao).
        self._history_items: List[dict] = []
        self._history_index = 0

    # ------------------------------------------------------------------
    # projeto
    # ------------------------------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value == self._project_id:
            if value:
                active = str(self._suite.get_project(value).get('activeSequenceId') or '')
                if active != self._active_sequence_id or not self._revision:
                    self.refresh()
            return
        self._project_id = value
        self._selected_composition_id = ''
        self._active_sequence_id = ""
        self.setHandTool(False)
        self._selection.clear()
        self._playhead.set(0.0)
        self._drag = {}
        self.dragPreviewChanged.emit()
        self._clipboard = []
        self._clipboard_compositions = []
        self._owner_clipboard = None
        self.clipboardChanged.emit()
        self._parameter_gesture = {}
        self._slip_context = {}
        self._trim_monitor = {"active": False, "clipId": ""}
        self._set_snap_indicator(False, 0.0, "")
        self.projectChanged.emit()
        self.playheadChanged.emit()
        self.selectionChanged.emit()
        self.refresh()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Property(QObject, constant=True)
    def sourceFrames(self):
        return self._source_frames

    def bindSourcePlayer(self, player):
        self.sequenceContextChanging.connect(player.pauseSequence)
        player.bindSourceFrameValidator(self._source_frames.isCurrentResult)
        self._source_frames.ready.connect(player.cueSourceFrame)
        self._source_frames.invalidated.connect(player.cancelSourceFrameCue)

    @Property(QObject, constant=True)
    def autoReframe(self):return self._auto_reframe

    @Property(QObject, constant=True)
    def motion(self):return self._motion

    @Property(QObject, constant=True)
    def maskTracking(self):return self._mask_tracking

    @Property(QObject, constant=True)
    def warp(self):return self._warp

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        if project_id != self._project_id:
            self._auto_reframe.cancel();self._motion.cancel();self._mask_tracking.cancel()
        self._set_project_id(project_id)
        self._auto_reframe.validateContext()

    # ------------------------------------------------------------------
    # leitura
    # ------------------------------------------------------------------
    def _snapshot(self) -> None:
        self._mix_buses = []
        if not self._project_id:
            self._active_sequence_id = ""
            self._pose_project = {}
            self._source_frames.setContext("", 0)
            self._tracks, self._assets, self._spans = [], {}, []
            self._markers, self._region = [], {}
            self._settings = {}
            self._composition_groups = {}
            self._composition_owners = [];self._selected_composition_id = ''
            self._display_tracks=[]
            self._revision, self._duration = 0, 0.0
            self._playhead.set_duration(0.0)
            self._selection.clear()
            return
        with self._suite.lock:
            project = self._suite.get_project(self._project_id)
            raw_presentation = self._suite._load_project(self._project_id) if project.get('compositionGroups') else None
            self._pose_project = raw_presentation or project
        active = str(project.get('activeSequenceId') or '')
        if active != self._active_sequence_id:
            if self._active_sequence_id:
                if self._has_pending_sequence_edits():
                    raise ValueError('Há ajustes pendentes na sequência anterior. Reabra-a para concluir ou cancelar os ajustes.')
                self.sequenceContextChanging.emit()
                self._selected_composition_id = ''
                self._selection.clear()
                self._playhead.set(0.0)
                self.setHandTool(False)
                self._drag = {}
                self._parameter_gesture = {}
                self._slip_context = {}
                self._temporal_context = {}
                self._trim_monitor = {'active':False,'clipId':''}
                self._dynamic_trim = {'active':False,'edge':'end','pending':None}
                self._jkl_trim = {'active':False,'token':'','rate':0,'direction':0}
                self._automation_recording = False
                self._automation_samples = []
                self._auto_reframe.cancel();self._motion.cancel();self._mask_tracking.cancel()
                self._set_snap_indicator(False,0.0,'')
                self.dragPreviewChanged.emit();self.trimModeChanged.emit();self.automationChanged.emit()
            self._active_sequence_id = active
        self._mix_buses = [{**b,'effects':editable_effects(b.get('effects') or [],'bus:'+b['id'])}
                           for b in project.get('submixes') or []]
        self._composition_groups = {g["groupId"]: g for g in project.get("compositionGroups") or []}
        self._revision = int(project.get("revision") or 0)
        self._source_frames.setContext(self._project_id, self._revision)
        # Item 32: a proporcao vem daqui (width/height do projeto).
        self._settings = project.get("settings") or {}
        self._fps = normalize_fps(self._settings.get("fps"), DEFAULT_FPS)
        self._playhead.set_fps(self._fps)

        self._assets = {
            str(asset.get("assetId")): asset
            for asset in project.get("assets") or []
            if isinstance(asset, dict) and asset.get("assetId")
        }
        self._markers = [
            dict(marker) for marker in (project.get("markers") or []) if isinstance(marker, dict)
        ]
        region = project.get("region") if isinstance(project.get("region"), dict) else {}
        self._region = {
            key: _num(region[key]) for key in ("in", "out") if region.get(key) is not None
        }

        # Faixas dinamicas: vem de `project["tracks"]` quando ha (item 8);
        # senao cai no modelo sintetico de seis faixas, retrocompativel.
        tracks_def = project.get("tracks") or []
        if not isinstance(tracks_def, list) or not tracks_def:
            tracks_def = [
                {"trackId": t, "kind": t, "name": TRACK_LABELS.get(t, t), "index": i}
                for i, t in enumerate(TRACK_ORDER)
            ]
        by_track: Dict[str, List[dict]] = {str(t.get("trackId")): [] for t in tracks_def}
        spans: List[tuple] = []
        for clip in project.get("clips", []):
            kind = str(clip.get("track") or "")
            tid = str(clip.get("trackId") or kind)
            lane = by_track.get(tid)
            if lane is None:  # clipe com faixa desconhecida -> faixa padrao do tipo
                tid = kind
                lane = by_track.get(tid)
            if lane is None:
                continue
            asset_id = str(clip.get("assetId") or "")
            speed = _num(clip.get("speed"), 1.0) or 1.0
            duration = _num(clip.get("duration"), 0.0)
            start = _num(clip.get("timelineStart"), 0.0)
            output = clip_output_duration(clip)
            asset = self._assets.get(asset_id, {})
            lane.append(
                {
                    "clipId": clip.get("clipId", ""),
                    "track": kind,
                    "trackId": tid,
                    "assetId": asset_id,
                    "sequenceId": str(clip.get("sequenceId") or ""),
                    "compositionGroupIds": list(clip.get("compositionGroupIds") or []),
                    "groupId": str(clip.get("groupId") or ''),
                    "kind": str(asset.get("kind") or ("text" if kind in ("text", "caption") else "")),
                    "order": int(clip.get("order") or 0),
                    "timelineStart": start,
                    "timelineEnd": start + output,
                    "duration": duration,
                    "outputDuration": output,
                    "sourceStart": _num(clip.get("sourceStart"), 0.0),
                    "sourceEnd": _num(clip.get("sourceEnd"), 0.0),
                    "volume": _num(clip.get("volume"), 1.0),
                    "muted": bool(clip.get("muted", False)),
                    # Trava de clipe: a UI mostra o cadeado e bloqueia o
                    # arrasto; a recusa de verdade mora no core.
                    "locked": bool(clip.get("locked", False)),
                    "audioLinked": bool(clip.get("audioLinked", True)),
                    "avLinkId": clip.get("avLinkId", ""),
                    "hasAVRelation": "avLinkId" in clip,
                    "avLinkRole": clip.get("avLinkRole", ""),
                    "mediaComponent": clip.get("mediaComponent", ""),
                    "hasAudio": bool(asset.get("hasAudio")),
                    "audioStream": clip.get("audioStream", 0),
                    "audioStreams": list(asset.get("audioStreams") or []),
                    "mask": dict(clip.get('mask') or {}),
                    "chromaKey": dict(clip.get('chromaKey') or {}),
                    "warp": dict(clip.get("warp") or {}),
                    "visualTransform": dict(clip.get('visualTransform') or {}),
                    "speed": speed,
                    "speedRamp": list(clip.get("speedRamp") or []),
                    "reverse": bool(clip.get("reverse")),
                    "freeze": bool(clip.get("freeze")),
                    "text": str(clip.get("text") or ""),
                    # Item 44: sem isto o catalogo de transicoes existiria no
                    # nucleo e a interface nunca saberia o que esta aplicado.
                    "transitionIn": dict(clip.get("transitionIn") or {}),
                    "label": str(
                        clip.get("label") or clip.get("text") or clip.get("name") or ""
                    ).strip()
                    or str(asset.get("name") or ""),
                    "overlayX": _num(clip.get("overlayX", OVERLAY_DEFAULTS["overlayX"])),
                    "overlayY": _num(clip.get("overlayY", OVERLAY_DEFAULTS["overlayY"])),
                    "overlayScale": _num(clip.get("overlayScale", OVERLAY_DEFAULTS["overlayScale"])),
                    "overlayOpacity": _num(
                        clip.get("overlayOpacity", OVERLAY_DEFAULTS["overlayOpacity"])
                    ),
                    "overlayRotation": _num(
                        clip.get("overlayRotation", OVERLAY_DEFAULTS["overlayRotation"])
                    ),
                    "overlayAnimation": str(
                        clip.get("overlayAnimation", OVERLAY_DEFAULTS["overlayAnimation"])
                    ),
                    # Itens 16/89/90 + 17: os keyframes de transform tambem sao
                    # estado do clipe. Sem esta linha a projecao descartava o
                    # dado, o Editor de Curvas abria vazio e o render usava o
                    # que estava gravado -- "o painel diz que nao tem nada e o
                    # video anima" (mesma licao de `effects` logo abaixo).
                    "keyframes": normalize_keyframes(clip.get("keyframes")),
                    # Itens 77/79: a pilha de efeitos tambem e estado do clipe
                    # -- sem isso o painel lia uma pilha vazia e o usuario
                    # achava que o efeito "nao pegou".
                    "effects": [
                        dict(e)
                        for e in (clip.get("effects") or [])
                        if isinstance(e, dict)
                    ],
                    # Item 61: mesma licao do `effects` logo acima -- o
                    # nucleo guardava a cadeia e a projecao da ponte a
                    # descartava, entao `audioEffectStack` devolvia lista
                    # vazia e o painel dizia que o efeito nao pegou.
                    "audioEffects": [
                        dict(e)
                        for e in (clip.get("audioEffects") or [])
                        if isinstance(e, dict)
                    ],
                }
            )
            spans.append((str(clip.get("clipId") or ""), tid, start, start + output))

        ordered = sorted(tracks_def, key=lambda item: int(item.get("index", 0)))
        self._tracks = []
        for t in ordered:
            tid = str(t.get("trackId"))
            lane = by_track.get(tid, [])
            lane.sort(key=lambda item: (item["timelineStart"], item["order"]))
            self._tracks.append(
                {
                    "trackId": tid,
                    "kind": str(t.get("kind") or _kind_from_track(tid)),
                    "name": str(t.get("name") or tid),
                    "locked": bool(t.get("locked", False)),
                    "muted": bool(t.get("muted", False)),
                    "hidden": bool(t.get("hidden", False)),
                    "solo": bool(t.get("solo", False)),
                    "targeted": bool(t.get("targeted", True)),
                    "syncLock": bool(t.get("syncLock", False)),
                    # Mesa de audio (itens 58/59): 1.0 = unidade, 0.0 = centro.
                    "volume": _num(t.get("volume"), 1.0),
                    "pan": _num(t.get("pan"), 0.0),
                    "submixId": str(t.get("submixId") or ''),
                    "trackMatte": dict(t.get('trackMatte') or {}),
                    # Itens 42/74: como a faixa se mescla com o que esta embaixo.
                    "blendMode": str(t.get("blendMode") or "normal"),
                    # Itens 15/80: a pilha da faixa tambem e estado da faixa
                    # -- sem esta linha o painel lia pilha vazia e a trilha
                    # parecia nao aceitar efeito (mesma licao de `effects`
                    # do clipe acima).
                    "effects": [
                        dict(e)
                        for e in (t.get("effects") or [])
                        if isinstance(e, dict)
                    ],
                    "clips": lane,
                }
            )
        self._spans = spans
        # O transporte usa o relogio cronologico dos clipes efetivos. Membros
        # herdados podem conservar handles/caudas fora da janela do pai;
        # reutilizar a preparacao do renderer evita reabrir esse conteudo.
        effective_clips = prepare_flatten_groups(project).get("clips") or []
        effective={str(c['clipId']):c for c in effective_clips}
        by_tid={str(t['trackId']):t for t in tracks_def}
        self._composition_owners=[]
        for gid,group in self._composition_groups.items():
            parent=effective.get('flatten_'+gid)
            if parent is None:continue
            members=[c for c in project.get('clips') or [] if (c.get('compositionGroupIds') or [None])[-1]==gid]
            locked=bool(parent.get('locked') or by_tid.get(str(parent.get('trackId') or parent.get('track') or 'video'),{}).get('locked'))
            try:self._suite._edit_member_tracks(raw_presentation or project,members)
            except EditorSuiteError:locked=True
            start=_num(parent.get('timelineStart'));duration=clip_output_duration(parent)
            info={k:copy.deepcopy(v) for k,v in parent.items() if k not in ('clipId','sequenceId','assetId')}
            info.update(groupId=gid,name=group.get('name') or parent.get('label') or 'Composição',
                timelineStart=start,timelineEnd=start+duration,outputDuration=duration,
                sourceCanvasDuration=group.get('sourceCanvasDuration',0),memberCount=len(members),locked=locked)
            info.update(compositionPath=[gid],sourceGroupId=gid,clockDomain='root',sourceTimelineStart=start,
                        sourceTimelineEnd=start+duration,destinationTracks=copy.deepcopy(tracks_def))
            from editor_core.composition_views import composition_view_model
            clock_view=composition_view_model(raw_presentation or project,gid)
            info.update(timelineStart=clock_view['timelineStart'],timelineEnd=clock_view['timelineEnd'],
                        programStart=clock_view['programStart'],programEnd=clock_view['programEnd'])
            self._composition_owners.append(info)
        from editor_core.composition_tracks import iter_source_contexts
        from editor_core.composition_owner_scope import OwnerScope,owner_ref,scoped_views
        for path,names,_child in iter_source_contexts(raw_presentation or project):
            if len(path)==1:continue
            ref=owner_ref(path);scope=OwnerScope(raw_presentation or project,ref)
            group=next(g for g in scope.project['compositionGroups'] if g['groupId']==path[-1])
            members=[c for c in scope.project['clips'] if (c.get('compositionGroupIds') or [None])[-1]==path[-1]]
            _source,parent=composition_context(group,members)
            locked=bool(parent.get('locked'))
            try:
                OwnerScope(raw_presentation or project,ref,check_parents=True)
                self._suite._edit_track_ids(scope.project,{str(parent.get('trackId') or 'video')},False)
                self._suite._edit_member_tracks(scope.project,members)
            except EditorSuiteError:locked=True
            model=scoped_views(raw_presentation or project,ref);rows=model['views']
            start=_num(parent.get('timelineStart'));duration=clip_output_duration(parent)
            info={k:copy.deepcopy(v) for k,v in parent.items() if k not in ('clipId','sequenceId','assetId')}
            info.update(groupId=ref,sourceGroupId=path[-1],compositionPath=list(path),name=' › '.join(names),
                clockDomain='source',sourceTimelineStart=start,sourceTimelineEnd=start+duration,
                timelineStart=min((v['timelineStart'] for v in rows),default=model['timelineStart']),
                timelineEnd=max((v['timelineEnd'] for v in rows),default=model['timelineStart']),
                visibleInProgram=bool(rows),outputDuration=duration,memberCount=len(members),locked=locked,
                sourceCanvasDuration=group.get('sourceCanvasDuration',0),destinationTracks=copy.deepcopy(scope.project['tracks']))
            self._composition_owners.append(info)
        self._composition_owners.sort(key=lambda g:(g['timelineStart'],g['groupId']))
        from editor_core.composition_views import composition_display_tracks
        self._display_tracks=composition_display_tracks(raw_presentation,self._tracks) if raw_presentation else copy.deepcopy(self._tracks)
        if self._selected_composition_id not in {g['groupId'] for g in self._composition_owners}:
            self._selected_composition_id=''
        self._duration = max(_num(project.get("duration"), 0.0),
                             max((_num(c.get("timelineStart"), 0.0) + clip_output_duration(c)
                                  for c in effective_clips), default=0.0))
        from editor_core.root_clock import timeline_time
        from editor_core.group_composition import sequence_source_clock
        clock=sequence_source_clock(raw_presentation or project)
        self._duration=max(self._duration,timeline_time(clock.duration,clock.time_map))
        self._playhead.set_duration(self._duration)
        self._selection.prune(clip_id for clip_id, _track, _start, _end in spans)

    def _get_tracks(self) -> List[dict]:
        return self._tracks

    def _get_duration(self) -> float:
        return self._duration

    def _get_revision(self) -> int:
        return self._revision

    def _get_fps(self) -> float:
        return self._fps

    def _get_markers(self) -> List[dict]:
        return self._markers

    def _get_region(self) -> dict:
        return dict(self._region)

    tracks = Property("QVariantList", _get_tracks, notify=timelineChanged)
    @Property('QVariantList',notify=timelineChanged)
    def displayTracks(self):return self._display_tracks
    duration = Property(float, _get_duration, notify=timelineChanged)
    revision = Property(int, _get_revision, notify=timelineChanged)
    fps = Property(float, _get_fps, notify=timelineChanged)
    markers = Property("QVariantList", _get_markers, notify=timelineChanged)
    region = Property("QVariantMap", _get_region, notify=timelineChanged)

    @Slot()
    def refresh(self) -> None:
        try:
            self._snapshot()
        except Exception as exc:  # noqa: BLE001 - a UI precisa continuar viva
            self.errorOccurred.emit(str(exc)[:300])
            self._tracks, self._revision, self._duration = [], 0, 0.0
            self._composition_owners=[];self._selected_composition_id=''
            self._display_tracks=[]
        self.timelineChanged.emit()
        self.selectionChanged.emit()
        self.playheadChanged.emit()
        # Item 17: a curva do Editor de Curvas le o clipe projetado -- sem este
        # sinal o painel ficaria com a curva antiga depois de editar.
        self.keyframesChanged.emit()
        # Item 294: a pilha de desfazer mudou junto com a timeline.
        self._refresh_history()
        self._emit_debug()

    # ------------------------------------------------------------------
    # playhead (secao 11)
    # ------------------------------------------------------------------
    def _get_playhead(self) -> float:
        # O Qt avalia a Property durante a construcao e no teardown, antes de
        # `__init__` terminar: sem o guard o getter estoura e o Qt imprime um
        # traceback ruidoso (sem derrubar nada) no meio do log dos testes.
        playhead = getattr(self, "_playhead", None)
        return playhead.time if playhead is not None else 0.0

    playhead = Property(float, _get_playhead, notify=playheadChanged)

    @Slot(float)
    def setPlayhead(self, seconds: float) -> None:
        """Move livre. O ima nao participa: o cursor e do usuario."""
        if self._playhead.set(seconds):
            self.playheadChanged.emit()
            self._emit_debug()

    @Slot(float)
    def setPlayheadSnapped(self, seconds: float) -> None:
        """Move com o ima: usado ao arrastar o cursor pela regua."""
        result = self._resolve(seconds, skip=())
        self._set_snap_indicator(result.snapped, result.time, result.kind)
        if self._playhead.set(result.time):
            self.playheadChanged.emit()
        self._emit_debug()

    @Slot(int)
    def stepPlayhead(self, frames: int) -> None:
        if self._playhead.step(frames):
            self.playheadChanged.emit()
            self._emit_debug()

    @Slot(float)
    def setPlayheadToFrame(self, seconds: float) -> None:
        """Playhead em cima da fronteira de frame (secao 12)."""
        if self._playhead.set(seconds, quantize=True):
            self.playheadChanged.emit()
            self._emit_debug()

    def _get_frame_accuracy(self) -> bool:
        return self._frame_accuracy

    def _set_frame_accuracy(self, value: bool) -> None:
        self._frame_accuracy = bool(value)

    frameAccuracy = Property(
        bool, _get_frame_accuracy, _set_frame_accuracy, notify=snapChanged
    )

    @Slot(bool)
    def setFrameAccuracy(self, value: bool) -> None:
        self._set_frame_accuracy(value)

    def _quantize(self, seconds: float) -> float:
        """Alinha a operacao a fronteira de frame (secao 12)."""
        if not self._frame_accuracy:
            return round(max(0.0, _num(seconds)), 6)
        return round(quantize_time(max(0.0, _num(seconds)), self._fps), 6)

    # ------------------------------------------------------------------
    # selecao (secao 13) — estado do editor, nao CSS
    # ------------------------------------------------------------------
    def _get_selected_clip_id(self) -> str:
        return self._selection.primary

    def _get_selected_clip_ids(self) -> List[str]:
        return self._selection.as_list()

    def _get_selection_count(self) -> int:
        return self._selection.count

    def _get_has_clipboard(self) -> bool:
        return bool(self._clipboard or self._owner_clipboard)

    selectedClipId = Property(str, _get_selected_clip_id, notify=selectionChanged)
    selectedClipIds = Property("QVariantList", _get_selected_clip_ids, notify=selectionChanged)
    selectionCount = Property(int, _get_selection_count, notify=selectionChanged)
    hasClipboard = Property(bool, _get_has_clipboard, notify=clipboardChanged)

    def _emit_selection(self) -> None:
        self._selection.set(self._av_selection_ids(self._selection.as_list()))
        if not self._selection.is_empty:self._selected_composition_id=''
        self.selectionChanged.emit()
        self.keyframesChanged.emit()
        self._emit_debug()

    def _av_selection_ids(self, ids: List[str]) -> List[str]:
        if not ids or not self._project_id:
            return ids
        by_id = {c['clipId']:c for c in self._clips_do_projeto()}
        if not any(by_id.get(cid, {}).get('hasAVRelation') or by_id.get(cid, {}).get('groupId') for cid in ids):
            return ids
        from editor_core.selection_edit import expand_selection
        try:
            expanded = expand_selection(self._suite.get_project(self._project_id), ids)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return ids  # Corrupt members remain selectable for explicit unlink.
        return [cid for cid in expanded if cid not in ids] + ids

    def _logical_clip_ids(self, ids: List[str]) -> List[str]:
        seen, result = set(), []
        for cid in ids:
            clip = self._find_clip(cid) or {}
            link = clip.get('avLinkId')
            identity = link if isinstance(link, str) and link else cid
            if identity not in seen:
                seen.add(identity)
                result.append(cid)
        return result

    @Slot(str)
    def selectClip(self, clip_id: str) -> None:
        """Clique simples: substitui a selecao."""
        had_owner=bool(self._selected_composition_id);self._selected_composition_id=''
        if self._selection.set(self._av_selection_ids([clip_id]) if clip_id else []) or had_owner:
            self._emit_selection()

    @Slot(str)
    def toggleClipSelection(self, clip_id: str) -> None:
        """CTRL+clique: adiciona ou tira."""
        if not clip_id:
            return
        group = self._av_selection_ids([clip_id])
        current = self._selection.as_list()
        wanted = [cid for cid in current if cid not in group] if clip_id in current else current + group
        if self._selection.set(wanted):
            self._emit_selection()

    @Slot(str)
    def addToSelection(self, clip_id: str) -> None:
        if clip_id and self._selection.set(self._av_selection_ids(self._selection.as_list() + [clip_id])):
            self._emit_selection()

    @Slot()
    def clearSelection(self) -> None:
        """Clique no vazio / ESC."""
        had_owner=bool(self._selected_composition_id);self._selected_composition_id=''
        if self._selection.clear() or had_owner:
            self._emit_selection()

    @Slot(str)
    def makePrimary(self, clip_id: str) -> None:
        ids = self._selection.as_list()
        if clip_id in ids:
            self._selection.set([cid for cid in ids if cid != clip_id] + [clip_id])
            self._emit_selection()

    @Slot(str, result=bool)
    def selectTrackClips(self, track_id: str) -> bool:
        track = next((t for t in self._display_tracks if t.get("trackId") == track_id), None)
        if track is None:
            self.errorOccurred.emit("Faixa não encontrada.")
            return False
        ids = list(
            dict.fromkeys(
                str(c.get("clipId") or "")
                for c in (track.get("clips") or [])
                if c.get("clipId")
            )
        )
        if not ids:
            return False
        self._selected_composition_id = ""
        self._selection.set(ids)
        self._emit_selection()
        return True

    @Slot(result=str)
    def selectionLockedReason(self) -> str:
        if self._selected_composition_id:
            owner = next(
                (g for g in self._composition_owners if g.get("groupId") == self._selected_composition_id),
                None,
            )
            if owner and owner.get("locked"):
                return "A composição selecionada está travada."
            return ""
        owners_by_id = {g.get("groupId"): g for g in self._composition_owners}
        owners_by_source = {
            g.get("sourceGroupId"): g
            for g in self._composition_owners
            if g.get("sourceGroupId")
        }
        tracks_by_id = {t.get("trackId"): t for t in self._tracks}
        display_clips: dict[str, list[tuple[dict, dict]]] = {}
        for lane in self._display_tracks:
            for item in lane.get("clips") or []:
                display_clips.setdefault(str(item.get("clipId") or ""), []).append((lane, item))
        for cid in self._selection.as_list():
            clip = self._find_clip(cid)
            if clip is not None:
                if clip.get("locked"):
                    return "Destrave o clipe selecionado antes de editar."
                gids = list(clip.get("compositionGroupIds") or [])
                if not gids:
                    tid = str(clip.get("trackId") or clip.get("track") or "")
                    if tracks_by_id.get(tid, {}).get("locked"):
                        return "Destrave a faixa selecionada antes de editar."
                for gid in gids:
                    owner = owners_by_id.get(gid) or owners_by_source.get(gid)
                    if owner and owner.get("locked"):
                        return "Destrave a composição selecionada antes de editar."
            for lane, item in display_clips.get(cid, ()):
                if lane.get("inheritedLocked"):
                    return "Destrave a composição selecionada antes de editar."
                if lane.get("locked"):
                    return "Destrave a faixa selecionada antes de editar."
                if item.get("locked"):
                    return "Destrave o clipe selecionado antes de editar."
        return ""

    @Slot(str, result=str)
    def unlinkAVUnavailableReason(self, clip_id: str) -> str:
        clip = self._find_clip(clip_id)
        if clip is None:
            return "Selecione um clipe na timeline."
        link = clip.get("avLinkId")
        if not link:
            return "O clipe não faz parte de um vínculo A/V."
        tracks_by_id = {t.get("trackId"): t for t in self._tracks}
        display_by_clip: dict[str, list[tuple[dict, dict]]] = {}
        for lane in self._display_tracks:
            for item in lane.get("clips") or []:
                display_by_clip.setdefault(str(item.get("clipId") or ""), []).append((lane, item))
        for candidate in self._clips_do_projeto():
            if candidate.get("avLinkId") != link:
                continue
            if candidate.get("locked"):
                return "Destrave o par A/V e suas faixas antes de desvincular."
            if not candidate.get("compositionGroupIds"):
                tid = str(candidate.get("trackId") or candidate.get("track") or "")
                if tracks_by_id.get(tid, {}).get("locked"):
                    return "Destrave o par A/V e suas faixas antes de desvincular."
            for lane, item in display_by_clip.get(str(candidate.get("clipId") or ""), ()):
                if lane.get("inheritedLocked") or lane.get("locked") or item.get("locked"):
                    return "Destrave o par A/V e suas faixas antes de desvincular."
        return ""

    @Slot(str, float, result=str)
    def gapUnavailableReason(self, track_id: str, at_seconds: float) -> str:
        if not self._project_id:
            return "Abra um projeto para editar."
        display = next((t for t in self._display_tracks if t.get("trackId") == track_id), None)
        if display is None:
            return "Faixa não encontrada."
        if display.get("locked") or display.get("inheritedLocked"):
            return "Destrave a faixa antes de fechar o vazio."
        try:
            from editor_core.common import EditorSuiteError, GapRipple
            from editor_core.composition_drop import _destination
            from editor_core.composition_ripple import run_operation
            from editor_core.composition_tracks import source_context
            from editor_core.group_composition import sequence_source_clock
            from editor_core.root_clock import timeline_time

            with self._suite.lock:
                project = copy.deepcopy(self._suite._load_project(self._project_id))
                if (
                    project["revision"] != self._revision
                    or project.get("activeSequenceId") != self._active_sequence_id
                ):
                    return "A timeline mudou. Atualize antes de fechar o vazio."
                if display.get("compositionPath"):
                    path = list(display["compositionPath"])
                    value, _reverse, _lift = _destination(project, path, float(at_seconds))
                    context = source_context(project, path, check_parents=True)
                    point = timeline_time(value, sequence_source_clock(context).time_map)
                    spec = GapRipple(
                        expectedRevision=project["revision"],
                        trackId=str(display["sourceTrackId"]),
                        compositionPath=path,
                        useSyncLock=True,
                        track=display["kind"],
                        atSeconds=max(0.0, float(point)),
                    )
                else:
                    kind, tid = self._resolve_track(track_id)
                    spec = GapRipple(
                        expectedRevision=project["revision"],
                        trackId=tid,
                        useSyncLock=True,
                        track=kind,
                        atSeconds=max(0.0, float(self._quantize(at_seconds))),
                    )
                _, changed = run_operation(self._suite, project, "gap", None, spec)
                return "" if changed else "Não há vazio fechado neste ponto."
        except EditorSuiteError as exc:
            return str(exc)
        except Exception as exc:
            return str(exc)[:200]

    def _trilha_de_referencia(self) -> str:
        """Trilha do clipe selecionado (ou a primeira de video, se nada)."""
        primario = self._selection.primary
        if primario:
            for clip_id, trilha, _inicio, _fim in self._presentation_spans():
                if clip_id == primario:
                    return str(trilha)
        for row in self._display_tracks:
            if row['kind']=='video' and row['clips']:return row['trackId']
        for _clip_id, trilha, _inicio, _fim in self._presentation_spans():
            if str(trilha) == "video":
                return "video"
        return ""

    def _selecionar_trilha(self, para_frente: bool) -> bool:
        """Itens 317/318: seleciona a trilha toda a partir do playhead."""
        trilha = self._trilha_de_referencia()
        if not trilha:
            self.errorOccurred.emit("Selecione um clipe para escolher a trilha.")
            return False
        t = self._playhead.time
        ids = []
        for clip_id, alvo, inicio, fim in self._presentation_spans():
            if str(alvo) != trilha:
                continue
            if para_frente:
                if fim > t + 1e-6:
                    ids.append(clip_id)
            else:
                if inicio < t - 1e-6:
                    ids.append(clip_id)
        if not self._selection.set(self._av_selection_ids(ids)):
            return False
        self._emit_selection()
        return True

    @Slot(result=bool)
    def trackSelectForward(self) -> bool:
        """Item 317: seleciona a trilha do playhead para a frente."""
        return self._selecionar_trilha(True)

    @Slot(result=bool)
    def trackSelectBackward(self) -> bool:
        """Item 318: seleciona a trilha do playhead para tras."""
        return self._selecionar_trilha(False)

    @Slot(result="QVariantMap")
    def matchFrame(self) -> dict:
        """Item 302: clipe sob o playhead e o tempo de ORIGEM correspondente."""
        t = self._playhead.time
        alvo = None
        for clip in self._clips_do_projeto():
            inicio = float(clip.get("timelineStart") or 0.0)
            velocidade = max(0.1, float(clip.get("speed") or 1.0))
            fim = inicio + float(clip.get("duration") or 0.0) / velocidade
            if inicio - 1e-6 <= t <= fim + 1e-6:
                if alvo is None or inicio >= float(alvo.get("timelineStart") or 0.0):
                    alvo = clip
        if alvo is None:
            return {}
        velocidade = max(0.1, float(alvo.get("speed") or 1.0))
        decorrido = (t - float(alvo.get("timelineStart") or 0.0)) * velocidade
        if alvo.get("reverse"):
            base = float(alvo.get("sourceEnd") or 0.0)
            origem = base - decorrido
        else:
            origem = float(alvo.get("sourceStart") or 0.0) + decorrido
        return {
            "clipId": str(alvo.get("clipId") or ""),
            "assetId": str(alvo.get("assetId") or ""),
            "track": str(alvo.get("track") or ""),
            "sourceTime": round(max(0.0, origem), 6),
            "timelineTime": round(t, 6),
        }

    @Slot(float, float, float, float, float, float, bool, result=bool)
    def selectInRect(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        label_width: float,
        lane_height: float,
        additive: bool = False,
    ) -> bool:
        """Selecao por retangulo. A projecao tempo->pixel fica AQUI.

        O QML informa a area em pixels; o controlador e quem sabe onde cada
        clipe esta. Fazer o QML calcular a caixa de cada clipe seria a
        segunda copia da regra de posicionamento.
        """
        boxes: List[dict] = []
        for index, track in enumerate(self._display_tracks):
            for clip in track["clips"]:
                boxes.append(
                    {
                        "clipId": clip["clipId"],
                        "x": self._mapper.time_to_pixel(clip["timelineStart"]),
                        "y": index * lane_height + 5,
                        "w": max(10.0, self._mapper.seconds_to_pixels(clip["outputDuration"])),
                        "h": max(0.0, lane_height - 10),
                    }
                )
        rect = (x1 - label_width, y1, x2 - label_width, y2)
        had_owner=bool(self._selected_composition_id)
        changed=self._selection.select_in_rect(boxes, rect, additive=additive)
        changed=self._selection.set(self._av_selection_ids(self._selection.as_list())) or changed
        self._selected_composition_id=''
        if changed or had_owner:
            self._emit_selection()
            return True
        return False

    # ------------------------------------------------------------------
    # ima (secoes 3 a 6)
    # ------------------------------------------------------------------
    def _get_snap_enabled(self) -> bool:
        return self._snap_enabled

    def _set_snap_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._snap_enabled:
            return
        self._snap_enabled = enabled
        if not enabled:
            self._set_snap_indicator(False, 0.0, "")
        self.snapChanged.emit()
        self._emit_debug()

    snapEnabled = Property(bool, _get_snap_enabled, _set_snap_enabled, notify=snapChanged)

    @Slot(bool)
    def setSnapEnabled(self, enabled: bool) -> None:
        self._set_snap_enabled(enabled)

    def _get_snap_threshold(self) -> float:
        return self._snap.threshold_px

    snapThresholdPx = Property(float, _get_snap_threshold, notify=snapChanged)

    @Slot(float)
    def setSnapThresholdPx(self, value: float) -> None:
        self._snap.threshold_px = value
        self.snapChanged.emit()

    def _presentation_spans(self):
        return [(c['clipId'],t['trackId'],c['timelineStart'],c['timelineEnd']) for t in self._display_tracks for c in t['clips']]

    def _targets(self, skip: Any = ()) -> list:
        """Alvos de encaixe do estado atual (secao 4)."""
        return collect_targets(
            self._presentation_spans(),
            playhead=self._playhead.time,
            markers=[(m.get("markerId", ""), m.get("time", 0.0)) for m in self._markers],
            region=(
                (self._region.get("in"), self._region.get("out")) if self._region else None
            ),
            sequence_end=self._duration,
            skip=skip,
        )

    def _resolve(self, candidate: float, *, skip: Any = (), offset: float = 0.0,
                 scale: Optional[float] = None) -> SnapResult:
        return self._snap.resolve(
            candidate,
            self._targets(skip),
            px_per_second=self._mapper.px_per_second if scale is None else scale,
            enabled=self._snap_enabled,
            offset=offset,
        )

    @Slot(float, str, result=float)
    def snapValue(self, seconds: float, clip_id: str) -> float:
        """Tempo magnetizado (sem quantizar): o QML usa para o feedback."""
        return self._resolve(seconds, skip=(clip_id,) if clip_id else ()).time

    @Slot(float, float, result="QVariantMap")
    def resolveTime(self, seconds: float, offset: float = 0.0) -> dict:
        """Resposta completa do ima (tempo, alvo, se encaixou)."""
        result = self._resolve(seconds, offset=offset)
        return {
            "time": result.time,
            "snapped": result.snapped,
            "kind": result.kind,
            "target": result.ref,
            "threshold": result.threshold,
        }

    # -- indicador visual (secao 6) -------------------------------------
    def _get_snap_indicator_visible(self) -> bool:
        return bool(self._snap_indicator["visible"])

    def _get_snap_indicator_time(self) -> float:
        return _num(self._snap_indicator["time"])

    def _get_snap_indicator_kind(self) -> str:
        return str(self._snap_indicator["kind"])

    snapIndicatorVisible = Property(
        bool, _get_snap_indicator_visible, notify=snapIndicatorChanged
    )
    snapIndicatorTime = Property(float, _get_snap_indicator_time, notify=snapIndicatorChanged)
    snapIndicatorKind = Property(str, _get_snap_indicator_kind, notify=snapIndicatorChanged)

    def _set_snap_indicator(self, visible: bool, time: float, kind: str) -> None:
        state = {"visible": bool(visible), "time": _num(time), "kind": str(kind)}
        if state == self._snap_indicator:
            return
        self._snap_indicator = state
        self.snapIndicatorChanged.emit()

    # ------------------------------------------------------------------
    # zoom (secao 2: a projecao mora no TimeMapper)
    # ------------------------------------------------------------------
    @Slot(float)
    def setPxPerSecond(self, px_per_second: float) -> None:
        """O zoom vem do QML; o piso evita tolerancia absurda de ima."""
        value = _num(px_per_second, MIN_PX_PER_SECOND)
        self._mapper.set_zoom(max(MIN_PX_PER_SECOND, min(MAX_PX_PER_SECOND, value)))

    @Slot(float, float, float)
    def setZoomAt(self, px_per_second: float, anchor_time: float, anchor_px: float) -> None:
        """Zoom ancorado: o tempo sob o mouse nao sai de lugar."""
        self._mapper.set_zoom(
            px_per_second, anchor_time=anchor_time, anchor_px=anchor_px
        )

    # ------------------------------------------------------------------
    # execucao de comandos
    # ------------------------------------------------------------------
    def _capture_history_selection(self, project_id):
        # Pure Python read: history capture can also originate in a worker.
        if project_id!=self._project_id:return None
        if self._selected_composition_id:return dict(clipIds=[],compositionGroupId=self._selected_composition_id)
        return self._selection.as_list()

    def _execute(self, command: Any, *, coalesce: Optional[str] = None, selection_after: str = '') -> bool:
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes de editar.")
            return False
        if coalesce is not None:
            command.coalesce_key = coalesce
            gesture = self._parameter_gesture
            if gesture.get('projectId') == self._project_id and gesture.get('key') == coalesce:
                if gesture.get('sequenceId') == self._suite.get_project(self._project_id).get('activeSequenceId'):
                    command.gesture_token = gesture['token']
                else:
                    self._parameter_gesture = {}
        previous_ids = {c['clipId'] for c in self._clips_do_projeto()} if selection_after == 'new' else set()
        try:
            if (self._project_id and self._active_sequence_id
                    and self._suite.get_project(self._project_id).get('activeSequenceId') != self._active_sequence_id):
                self.errorOccurred.emit('A sequência ativa mudou. Atualize a timeline antes de editar.')
                return False
            from contextlib import nullcontext
            from editor_core.edit_publication import atomic_publication
            transaction=atomic_publication(self._suite,self._project_id) if isinstance(command,(DeleteTranscriptRangeCommand,ExtractRangeCommand)) else nullcontext()
            with transaction:
                self._commands.execute(self._project_id, command)
        except Exception as exc:  # noqa: BLE001 - o erro vira mensagem na tela
            code = getattr(exc, "code", "ERRO")
            from app.logging_setup import log_exception
            log_exception('pvs', f'operation={type(command).__name__} project={self._project_id} code={code}', exc)
            self.errorOccurred.emit(f"{command.label} [{code}]: {exc}"[:300])
            return False
        self.refresh()
        if selection_after == 'clear':
            self.clearSelection()
        elif selection_after == 'new':
            created = [c['clipId'] for c in self._clips_do_projeto() if c['clipId'] not in previous_ids]
            self._selection.set(self._av_selection_ids(created))
            self._emit_selection()
        group = getattr(command, 'history_group', None)
        if group:
            group['after']['selectionState'] = get_history(self._suite).capture_selection(self._suite, self._project_id)
        return True

    def _has_pending_sequence_edits(self) -> bool:
        return (self._dynamic_trim.get('pending') is not None
                or bool(self._automation_recording and self._automation_samples))

    @Slot(str, result=bool)
    def prepareSequenceSwitch(self, target: str) -> bool:
        """Commit staged edits to their owner, preserving them if commit fails."""
        current = str(self._suite.get_project(self._project_id).get('activeSequenceId') or '')
        if current != self._active_sequence_id:
            # An external/core caller may already have changed sequences.
            # Returning to the owner can recover the still-preserved draft.
            return target == self._active_sequence_id or not self._has_pending_sequence_edits()
        if self._automation_recording:
            saved = (copy.deepcopy(self._automation_samples),copy.deepcopy(self._automation_context))
            ok = self.stopAutomation()
            if saved[0] and not ok:
                self._automation_samples,self._automation_context = saved
                self._automation_recording = True
                self.automationChanged.emit()
                return False
        if self._dynamic_trim.get('pending') is not None:
            saved = copy.deepcopy(self._dynamic_trim)
            if not self.endDynamicTrim():
                self._dynamic_trim = saved
                self.trimModeChanged.emit()
                return False
        if self._jkl_trim.get('active'):
            self.setJklTrim(False)
        return True

    @Slot(str, result=str)
    def beginParameterGesture(self, key: str) -> str:
        if not self._project_id or not key:
            return ""
        token = uuid.uuid4().hex
        self._parameter_gesture = {'projectId': self._project_id, 'key': key, 'token': token,
                                   'sequenceId': self._suite.get_project(self._project_id).get('activeSequenceId')}
        return token

    @Slot(str)
    def endParameterGesture(self, token: str) -> None:
        if self._parameter_gesture.get('token') == token:
            self._parameter_gesture = {}

    def _find_clip(self, clip_id: str) -> Optional[dict]:
        for track in self._tracks:
            for clip in track["clips"]:
                if clip["clipId"] == clip_id:
                    return clip
        return None

    def _clips_do_projeto(self) -> List[dict]:
        """Todos os clipes das trilhas carregadas (para match frame)."""
        return [clip for track in self._tracks for clip in track.get("clips", [])]

    def _find_track(self, track_id: str) -> Optional[dict]:
        for track in [*self._tracks,*self._display_tracks]:
            if track["trackId"] == track_id:
                return track
        return None

    @Slot(str, result="QVariantMap")
    def clipInfo(self, clip_id: str) -> dict:
        return dict(self._find_clip(clip_id) or {})

    # ------------------------------------------------------------------
    # insercao
    # ------------------------------------------------------------------
    def _resolve_track(self, track: str) -> "tuple[str, Optional[str]]":
        """Resolve um `trackId` (ou tipo) para (kind, track_id).

        Se for um `trackId` conhecido, devolve o tipo da faixa e o proprio
        id. Se for so o tipo (kind), devolve a faixa padrao (track_id None).
        """
        track = str(track or "")
        if track.startswith('composition-track-'):return '',None
        for t in self._tracks:
            if t["trackId"] == track:
                return t["kind"], track
        if track in TRACK_ORDER:
            return track, None
        return "video", None

    def _assembly_track(self, track: str) -> "tuple[str, Optional[str]]":
        value = str(track or '')
        if value not in TRACK_ORDER and not any(t['trackId'] == value for t in self._tracks):
            self.errorOccurred.emit('A faixa escolhida não existe. Escolha outra faixa de destino.')
            return '', None
        return self._resolve_track(value)


    def _interval_target(self, track: str, root_time: float) -> Optional[dict]:

        """Resolve an explicit destination against the revision observed by the UI."""

        try:

            source=next((t for t in self._display_tracks if t['trackId']==track and t.get('compositionPath')),None)

            if source is None:

                kind,tid=self._assembly_track(track)

                return dict(track=kind,track_id=tid,at_seconds=self._quantize(root_time)) if kind else None

            from editor_core.composition_drop import _destination

            from editor_core.composition_tracks import source_context

            from editor_core.group_composition import sequence_source_clock

            from editor_core.root_clock import timeline_time

            with self._suite.lock:

                root=self._suite._load_project(self._project_id)

                if root['revision']!=self._revision or root.get('activeSequenceId')!=self._active_sequence_id:

                    raise ValueError('A timeline mudou. Atualize antes de editar o intervalo.')

                point=self._quantize(root_time);path=source['compositionPath']

                value,reverse,_lift=_destination(root,path,point)

                local=timeline_time(value,sequence_source_clock(source_context(root,path,check_parents=True)).time_map)

                return dict(track=source['kind'],track_id=source['sourceTrackId'],at_seconds=local,

                    composition_path=list(path),entry_at_end=reverse,root_at_seconds=point,observed_revision=self._revision)

        except Exception as exc:

            self.errorOccurred.emit(str(exc)[:300]);return None

    @Slot(str, str, float, result=bool)
    def addClipFromAsset(self, track: str, asset_id: str, timeline_start: float = 0.0) -> bool:
        if track.startswith('composition-track-'):
            return self.commitAssetDrop(self.previewAssetDrop(track,asset_id,timeline_start))
        kind, track_id = self._assembly_track(track)
        if kind not in TRACK_ORDER:
            self.errorOccurred.emit("Trilha invalida.")
            return False
        return self._execute(
            AddClipCommand(
                track=kind,
                track_id=track_id,
                asset_id=str(asset_id or ""),
                timeline_start=self._quantize(timeline_start),
            )
        )

    @Property(float, notify=timelineChanged)
    def defaultImageDuration(self) -> float:
        return float(getattr(self, '_settings', {}).get('stillImageDuration', 4.0))

    @Slot(float, result=bool)
    def setDefaultImageDuration(self, seconds: float) -> bool:
        return self._execute(SetStillImageDurationCommand(duration=seconds))

    @Slot(str, str, float, result='QVariantMap')
    def previewAssetDrop(self, track: str, asset_id: str, timeline_start: float) -> dict:
        from editor_core.common import ClipCreate
        try:
            if not self._project_id:
                return {'valid': False, 'message': 'Abra um projeto antes de editar.'}
            # Resolve against the live project, without refreshing selection/playhead.
            with self._suite.lock:
                if track.startswith('composition-track-'):
                    from editor_core.composition_drop import prepare_source_drop
                    row=self._find_track(track)
                    if not row or not row.get('compositionPath'):
                        return dict(valid=False,message='A faixa interna mudou. Arraste novamente.')
                    project=self._suite._load_project(self._project_id)
                    if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                        return dict(valid=False,message='A timeline mudou. Atualize antes de inserir.')
                    start=max(0,_num(timeline_start))
                    if self._frame_accuracy:start=quantize_time(start,self._fps)
                    _candidate,plan=prepare_source_drop(self._suite,project,row['compositionPath'],row['sourceTrackId'],
                        asset_id,start,row['compositionContextToken'])
                    return plan
                project = self._suite.get_project(self._project_id)
                lanes = self._suite._ensure_tracks(project)
                lane = next((t for t in lanes if t['trackId'] == track), None)
                if lane is None:
                    lane = next((t for t in lanes if t['kind'] == track), None)
                if lane is None:
                    return {'valid': False, 'message': 'A faixa escolhida não existe.'}
                start = self._quantize(timeline_start)
                plan = self._suite.preview_added_clip(self._project_id, ClipCreate(
                    expectedRevision=project['revision'], track=lane['kind'], trackId=lane['trackId'],
                    assetId=asset_id, timelineStart=start))
                return dict(plan, valid=True, projectId=self._project_id, assetId=asset_id,
                            requestedStart=start, kind=lane['kind'])
        except Exception as exc:
            return {'valid': False, 'message': str(exc)[:250]}

    @Slot('QVariantMap', result=bool)
    def commitAssetDrop(self, plan: dict) -> bool:
        if not plan.get('valid') or plan.get('projectId') != self._project_id:
            self.errorOccurred.emit(str(plan.get('message') or 'O projeto ou destino mudou. Arraste novamente.'))
            return False
        if plan.get('placementScope')=='composition':
            return self._execute(AddCompositionAssetCommand(plan=copy.deepcopy(plan)),selection_after='new')
        return self._execute(AddClipCommand(track=str(plan['kind']), track_id=str(plan['trackId']),
            asset_id=str(plan['assetId']), timeline_start=float(plan['requestedStart']),
            expected_revision=int(plan['revision'])))

    @Slot(str, str, result=bool)
    def applyConvertedVoice(self, asset_id: str, clip_id: str) -> bool:
        from editor_core.edit_commands import ApplyVoiceConversionCommand
        return self._execute(ApplyVoiceConversionCommand(clip_id=str(clip_id),asset_id=str(asset_id)))

    @Slot(str,float,result=bool)
    def addRecordedTake(self, asset_id: str, timeline_start: float) -> bool:
        import math
        if not math.isfinite(timeline_start) or timeline_start < 0:
            self.errorOccurred.emit('Posição da gravação inválida.')
            return False
        kind,track_id=self._resolve_track('voice')
        return self._execute(AddClipCommand(label='Adicionar tomada gravada',track=kind,track_id=track_id,
            asset_id=str(asset_id),timeline_start=timeline_start))

    @Slot(str, str, float, result=bool)
    def addAssetToTrack(self, asset_id: str, track: str = "", timeline_start: float = -1.0) -> bool:
        """Biblioteca -> timeline SEM arrasto (duplo-clique no cartao).

        Existe porque o arrasto depende do drag-and-drop do Qt, que falha
        CALADO quando o tipo MIME nao casa: o usuario arrasta o arquivo e
        nada acontece, sem mensagem nenhuma.
        """
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes de editar.")
            return False
        asset = self._assets.get(str(asset_id or ""))
        if asset is None:
            self.errorOccurred.emit("Arquivo nao encontrado na biblioteca.")
            return False
        destino = track or TRILHA_POR_TIPO.get(str(asset.get("kind") or ""), "")
        if not destino:
            self.errorOccurred.emit("Nao sei em qual trilha colocar este tipo de arquivo.")
            return False
        inicio = self._playhead.time if timeline_start < 0 else max(0.0, _num(timeline_start))
        return self.addClipFromAsset(destino, str(asset_id), inicio)

    @Slot(str, float, float, result=bool)
    def addTextClip(self, text: str, start: float, duration: float) -> bool:
        if not str(text or "").strip():
            self.errorOccurred.emit("Informe o texto do cartao.")
            return False
        return self._execute(
            AddTextClipCommand(
                text=str(text).strip()[:2000],
                start=self._quantize(start),
                duration=max(0.05, _num(duration, 3.0)),
            )
        )

    @Slot(str, str, float, result=bool)
    def insertAsset(self, asset_id: str, track: str, at_seconds: float) -> bool:
        """Insert: empurra o que ja estava para a frente."""

        target = self._interval_target(track, at_seconds)

        if target is None:
            return False
        return self._execute(
            InsertClipCommand(

                **target,
                asset_id=str(asset_id or ""),
            )
        )

    @Slot(str, str, float, result=bool)
    def overwriteAsset(self, asset_id: str, track: str, at_seconds: float) -> bool:
        """Overwrite: coloca por cima, aparando o que colidir."""

        target = self._interval_target(track, at_seconds)

        if target is None:
            return False
        return self._execute(
            OverwriteClipCommand(

                **target,
                asset_id=str(asset_id or ""),
            )
        )

    @Slot(str, str, float, float, float, result=bool)
    @Slot(str, str, float, float, float, int, result=bool)
    @Slot(str, str, float, float, float, int, float, result=bool)
    def insertAssetRange(
        self,
        asset_id: str,
        track: str,
        at_seconds: float,
        source_start: float,
        source_end: float,
        audio_stream: int = -1,
        image_duration: float = -1,
    ) -> bool:
        """Insert com recorte de origem (Source Monitor, item 146).

        `source_start`/`source_end` em segundos do arquivo. Valores
        negativos = arquivo inteiro (compatível com chamadas antigas).
        """

        target = self._interval_target(track, at_seconds)

        if target is None:
            return False
        inicio = None if _num(source_start, -1.0) < 0 else max(0.0, _num(source_start))
        fim = None if _num(source_end, -1.0) < 0 else max(0.05, _num(source_end))
        return self._execute(
            InsertClipCommand(

                **target,
                asset_id=str(asset_id or ""),
                source_start=inicio,
                source_end=fim,
                audio_stream=None if audio_stream == -1 else audio_stream,
                duration=None if image_duration == -1 else image_duration,
            )
        )

    @Slot(str, str, float, float, float, result=bool)
    @Slot(str, str, float, float, float, int, result=bool)
    @Slot(str, str, float, float, float, int, float, result=bool)
    def overwriteAssetRange(
        self,
        asset_id: str,
        track: str,
        at_seconds: float,
        source_start: float,
        source_end: float,
        audio_stream: int = -1,
        image_duration: float = -1,
    ) -> bool:
        """Overwrite com recorte de origem (Source Monitor, item 146)."""

        target = self._interval_target(track, at_seconds)

        if target is None:
            return False
        inicio = None if _num(source_start, -1.0) < 0 else max(0.0, _num(source_start))
        fim = None if _num(source_end, -1.0) < 0 else max(0.05, _num(source_end))
        return self._execute(
            OverwriteClipCommand(

                **target,
                asset_id=str(asset_id or ""),
                source_start=inicio,
                source_end=fim,
                audio_stream=None if audio_stream == -1 else audio_stream,
                duration=None if image_duration == -1 else image_duration,
            )
        )

    # ------------------------------------------------------------------
    # movimento (secoes 7 e 9)
    # ------------------------------------------------------------------
    @Slot(str, str, str, float, float, float, int, bool, result=bool)
    def assembleSourceAVRange(self, asset_id: str, video_track: str, audio_track: str,
                              at: float, start: float, end: float, stream: int, overwrite: bool) -> bool:

        video=self._interval_target(video_track,at);audio=self._interval_target(audio_track,at)

        if video is None or audio is None:return False

        if video['track']!='video' or audio['track'] not in ('voice','music','sfx') or video.get('composition_path')!=audio.get('composition_path'):

            self.errorOccurred.emit('Escolha vídeo e áudio da mesma composição, ou ambos da timeline principal.')

            return False

        video.pop('track')

        return self._execute(SourceAVAssemblyCommand(asset_id=asset_id, **video,

            audio_track_id=audio['track_id'] or audio['track'],
            source_start=None if start < 0 else start, source_end=None if end < 0 else end,
            audio_stream=stream, mode='overwrite' if overwrite else 'insert'))

    @Slot(str, str, float, float, float, int, bool, result=bool)
    def assembleSourceAudioRange(self, asset_id: str, audio_track: str, at: float,
                                 start: float, end: float, stream: int, overwrite: bool) -> bool:

        target = self._interval_target(audio_track,at)

        if target is None:return False

        if target['track'] not in ('voice', 'music', 'sfx'):
            self.errorOccurred.emit('Escolha uma faixa de áudio para o destino.')
            return False
        command = OverwriteClipCommand if overwrite else InsertClipCommand

        return self._execute(command(asset_id=asset_id, **target,

            media_component='audio',
            source_start=None if start < 0 else start, source_end=None if end < 0 else end,
            audio_stream=stream))

    @Slot(str, result=bool)
    @Slot(str, str, result=bool)
    def dragBegin(self, clip_id: str, edge: str = 'move') -> bool:
        """Comeca um gesto de arrasto. NAO grava nada ainda.

        O gesto so vira mutacao no `dragCommit`: gravar a cada mousemove
        gerava uma revisao, um grupo de desfazer e uma gravacao em disco por
        passo -- medido em ~147 ms por passo.
        """
        self._drag = {}
        self.dragPreviewChanged.emit()
        clip = self._find_clip(clip_id)
        if clip is None:
            self._drag = {}
            return False
        from editor_core.selection_edit import prepare_move
        try:
            with self._suite.lock:
                project = self._suite.get_project(self._project_id)
                ids = self._selection.as_list() if edge == 'move' and clip_id in self._selection.as_list() else [clip_id]
                members, _, _ = prepare_move(self._suite, project, ids, clip_id, clip['timelineStart'], include_groups=edge == 'move')
                if any(c.get('compositionGroupIds') for c in members):
                    if edge!='move':raise ValueError('Apare o trecho pela sua vista de composição.')
                    return self._begin_projected_move(clip_id,ids,clip['timelineStart'])
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:250])
            return False
        self._drag = {
            "clipId": clip_id,
            "edge": edge,
            "track": clip["track"],
            "origin": clip["timelineStart"],
            "mouse": clip["timelineStart"],
            "candidate": clip["timelineStart"],
            "resolved": clip["timelineStart"],
            "members": members,
            "revision": project['revision'],
            "projectId": self._project_id,
            "positions": {},
        }
        self._set_snap_indicator(False, 0.0, "")
        return True

    @Slot(str,str,str,str,float,result=bool)
    def compositionDragBegin(self,clip_id,view_id,token,edge,anchor):
        self.dragCancel()
        try:
            from editor_core.composition_views import editable_composition_view,composition_member_clock_point
            from editor_core.av_links import relation
            if edge not in ('move','start','end'):raise ValueError('Gesto desconhecido.')
            with self._suite.lock:
                project,gid=self._composition_read_project(clip_id)
                view=editable_composition_view(self._suite,project,gid,view_id,token)
                if view.member_id!=clip_id:raise ValueError('O trecho não pertence ao membro solicitado.')
                if not math.isfinite(anchor) or not view.output_start-1e-6<=anchor<=view.output_end+1e-6:
                    raise ValueError('Posicione o gesto dentro do trecho visível.')
                composition_member_clock_point(project,view,anchor)
                if edge=='move':
                    return self._begin_projected_move(clip_id,self._selection.as_list(),view.output_start,
                        context=dict(group_id=gid,view_id=view_id,context_token=token),anchor=anchor)
                if len(self._logical_clip_ids(self._selection.as_list()))!=1:
                    raise ValueError('Selecione um membro ou par A/V para este gesto.')
                members=relation(project,clip_id);origin=view.output_end if edge=='end' else view.output_start
                self._drag=dict(clipId=clip_id,edge=edge,origin=origin,resolved=origin,anchor=anchor,track=members[0]['track'],
                    members=members,projectId=self._project_id,sequenceId=project['activeSequenceId'],revision=project['revision'],positions={},
                    compositionView=dict(group_id=gid,view_id=view_id,context_token=token))
            return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    def _begin_projected_move(self,clip_id,ids,origin,*,context=None,anchor=None):
        from editor_core.projected_move import prepare_projected_move
        with self._suite.lock:
            project=self._suite._load_project(self._project_id)
            if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                raise ValueError('A timeline mudou. Atualize antes de mover.')
            plan=prepare_projected_move(self._suite,project,ids,clip_id,context=context,anchor=anchor)
        selected={cid for e in plan['entries'] for cid in e['ids']}
        self._drag=dict(projectedMove=plan,project=project,clipId=clip_id,edge='move',origin=origin,resolved=origin,
            members=[c for c in project['clips'] if c['clipId'] in selected],projectId=self._project_id,
            sequenceId=self._active_sequence_id,revision=self._revision,positions={},previewClips=[],moveError='')
        self.dragPreviewChanged.emit();return True

    @Property(bool,notify=dragPreviewChanged)
    def projectedDragActive(self):return bool(self._drag.get('projectedMove'))

    @Property('QVariantList',notify=dragPreviewChanged)
    def projectedDragIds(self):return [c['clipId'] for c in self._drag.get('members',[])] if self.projectedDragActive else []

    @Property('QVariantList',notify=dragPreviewChanged)
    def projectedDragClips(self):return copy.deepcopy(self._drag.get('previewClips',[]))

    def _projected_drag_to(self,candidate,mouse):
        from editor_core.projected_move import apply_projected_move
        from editor_core.composition_views import composition_display_tracks
        drag=self._drag;selected={c['clipId'] for c in drag['members']}
        result=self._resolve(candidate,skip=selected)
        try:
            moved=apply_projected_move(self._suite,drag['project'],drag['projectedMove'],result.time-drag['origin'])
            by_id={c['clipId']:c for c in moved['clips']};canonical=copy.deepcopy(self._tracks)
            for track in canonical:
                for clip in track['clips']:
                    clip['timelineStart']=float(by_id[clip['clipId']]['timelineStart'])
                    clip['timelineEnd']=clip['timelineStart']+clip['outputDuration']
            display=composition_display_tracks(moved,canonical)
            drag.update(resolved=result.time,moveError='',previewClips=[c for t in display for c in t['clips'] if c['clipId'] in selected])
        except Exception as exc:
            drag.update(resolved=drag['origin'],moveError=str(exc),previewClips=[])
        drag.update(candidate=candidate,mouse=mouse)
        self._set_snap_indicator(not drag['moveError'] and result.snapped,result.time,result.kind)
        self.dragPreviewChanged.emit();return drag['resolved']

    @Property('QVariantMap', notify=dragPreviewChanged)
    def dragPositions(self):
        return dict(getattr(self, '_drag', {}).get('positions', {}))

    @Slot(float, str, result=float)
    def dragTo(self, candidate_time: float, edge: str = "move") -> float:
        """Durante o arrasto: resolve o ima e devolve onde o clipe deve ficar.

        `mouseTime` e o tempo cru vindo dos pixels; `candidateTime` e esse
        tempo ja alinhado a fronteira de frame (secao 12). Os dois aparecem no
        painel de debug porque a diferenca entre eles e exatamente o que a
        precisao de frame faz -- e era o ponto onde o arrasto "pulava" sem
        explicacao visivel.
        """
        if not self._drag:
            return max(0.0, _num(candidate_time))
        clip_id = str(self._drag.get("clipId") or "")
        if self._drag.get('projectedMove'):
            candidate=max(0.0,_num(candidate_time))
            if self._frame_accuracy:candidate=quantize_time(candidate,self._fps)
            return self._projected_drag_to(candidate,_num(candidate_time))
        candidate = self._quantize(candidate_time)
        if self._drag.get('compositionView'):
            result=self._resolve(candidate,skip=[c['clipId'] for c in self._drag['members']])
            self._drag.update(candidate=candidate,mouse=_num(candidate_time),resolved=result.time)
            self._set_snap_indicator(result.snapped,result.time,result.kind)
            return result.time
        skip = [c['clipId'] for c in self._drag['members']] if edge == 'move' else [clip_id]
        result = self._resolve(candidate, skip=skip)
        resolved = result.time
        if edge == 'move':
            from editor_core.selection_edit import shifted_positions
            positions, resolved = shifted_positions(self._drag['members'], clip_id, resolved)
            self._drag['positions'] = positions
        else:
            self._drag['positions'] = {}
        self.dragPreviewChanged.emit()
        self._drag["edge"] = str(edge or "move")
        self._drag["mouse"] = _num(candidate_time)
        self._drag["candidate"] = candidate
        self._drag["resolved"] = resolved
        # A linha do ima aparece no ponto de ENCAIXE e some assim que o mouse
        # sai da tolerancia -- sem linha fantasma.
        self._set_snap_indicator(result.snapped and abs(resolved-result.time)<1e-6, resolved, result.kind)
        self._emit_debug()
        return resolved

    @Slot(result=bool)
    def dragCommit(self) -> bool:
        drag = self._drag
        self._drag = {}
        self.dragPreviewChanged.emit()
        self._set_snap_indicator(False, 0.0, "")
        if not drag:
            return False
        edge = str(drag.get("edge") or "move")
        clip_id = str(drag.get("clipId") or "")
        resolved = _num(drag.get("resolved"), 0.0)
        if drag.get('projectedMove'):
            if drag['projectId']!=self._project_id or drag['sequenceId']!=self._active_sequence_id:return False
            if drag['moveError']:
                self.errorOccurred.emit(drag['moveError']);return False
            if abs(resolved-drag['origin'])<1e-12:return True
            return self._execute(MoveProjectedSelectionCommand(plan=drag['projectedMove'],delta=resolved-drag['origin']))
        if drag.get('compositionView'):
            if drag['projectId']!=self._project_id or drag['sequenceId']!=self._active_sequence_id:return False
            if abs(resolved-drag['origin'])<1e-9:return True
            if edge=='move':
                command=MoveCompositionViewCommand(**drag['compositionView'],anchor=drag['anchor'],
                    destination=resolved+drag['anchor']-drag['origin'])
            else:command=TrimCompositionViewCommand(**drag['compositionView'],at_seconds=resolved,edge=edge,ripple=self._ripple_trim_enabled)
            return self._execute(command)
        if edge == "move":
            if drag.get('projectId') != self._project_id:
                return False
            if abs(resolved - drag['origin']) < 1e-9:
                return True
            return self._execute(MoveSelectionCommand(clip_ids=[c['clipId'] for c in drag['members']],
                anchor_id=clip_id, timeline_start=resolved, expected_revision=drag['revision']))
        return self.commitTrim(clip_id, edge, resolved)

    @Slot()
    def dragCancel(self) -> None:
        self._drag = {}
        self.dragPreviewChanged.emit()
        self._set_snap_indicator(False, 0.0, "")

    @Property(bool,notify=handToolChanged)
    def handTool(self):return self._hand_tool

    @Slot(bool)
    def setHandTool(self,enabled):
        enabled=bool(enabled) and bool(self._project_id)
        if enabled==self._hand_tool:return
        # This is transient navigation state; never a project/history edit.
        self.dragCancel();self._hand_tool=enabled;self.handToolChanged.emit()

    @Slot(str, float, result=bool)
    def moveClip(self, clip_id: str, new_start: float) -> bool:
        """Move o clipe para um instante da timeline.

        Vale para TODAS as trilhas, inclusive a principal: a posicao e do
        usuario. Antes, na V1, "mover" trocava a ORDEM e o nucleo reescrevia
        o `timelineStart` -- arrastar para 2 s nascia em 0 s, e nao havia
        como ter vazio entre dois clipes (secao 7 do plano).
        """
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        destino = self._quantize(new_start)
        if abs(_num(clip.get("timelineStart")) - destino) < 1e-9:
            # Soltar onde ja estava nao e edicao: o QML chama isto no
            # `onReleased` de todo clique, e sem esta guarda cada clique para
            # selecionar criava um grupo "Mover clipe" vazio no desfazer.
            return True
        return self._execute(MoveClipCommand(clip_id=clip_id, timeline_start=destino))

    @Slot(str, float, result=bool)
    def moveClipSnapped(self, clip_id: str, new_start: float) -> bool:
        """Arrasto com ima: o QML manda o tempo cru, o ima decide o final."""
        return self.moveClip(clip_id, self.snapValue(new_start, clip_id))

    @Slot(str, str, result=bool)
    def moveClipToTrack(self, clip_id: str, track: str) -> bool:
        """Mover entre faixas (item 8). Respeita o tipo de midia."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        kind, track_id = self._assembly_track(track)
        if not kind:
            return False
        if _media_category(kind) != _media_category(str(clip.get("track") or "")):
            self.errorOccurred.emit("A faixa de destino nao aceita este tipo de midia.")
            return False
        if track_id == str(clip.get("trackId") or ""):
            return True
        return self._execute(
            MoveClipCommand(
                clip_id=clip_id,
                timeline_start=_num(clip.get("timelineStart")),
                track=kind,
                track_id=track_id,
                label="Mover para outra trilha",
            )
        )

    # ------------------------------------------------------------------
    # aparar (secao 9)
    # ------------------------------------------------------------------
    @Slot(str, str, float, result=bool)
    def commitTrim(self, clip_id: str, edge: str, resolved_time: float) -> bool:
        """Aparar a partir de uma borda arrastada.

        `resolved_time` e o tempo da BORDA (inicio ou fim), ja magnetizado.
        O nucleo resolve a janela da fonte conforme rampa/reverso e recorta
        as curvas no tempo de saida. O arquivo de origem nao e tocado.
        """
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if edge not in {"start", "end"}:
            self.errorOccurred.emit("Borda de trim invalida.")
            return False
        start = _num(clip.get("timelineStart"))
        end = start + _num(clip.get("outputDuration"))
        target = self._quantize(resolved_time)
        old_edge = start if edge == "start" else end
        if abs(target - old_edge) < 1e-6:
            return True
        command = RippleTrimCommand if self._ripple_trim_enabled else EdgeTrimCommand
        return self._execute(command(clip_id=clip_id, edge=edge, at_seconds=target))

    @Slot(str, float, float, result=bool)
    def trimClip(self, clip_id: str, source_start: float, source_end: float) -> bool:
        """Aparar por janela de fonte (usado pelos testes e pelo Inspetor)."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if str(clip.get("track") or "") in ("text", "caption"):
            span = max(MIN_CLIP_SECONDS, _num(source_end) - _num(source_start))
            return self._execute(
                TrimClipCommand(
                    clip_id=clip_id,
                    timeline_start=_num(clip.get("timelineStart")),
                    duration=span,
                )
            )
        return self._execute(
            TrimClipCommand(
                clip_id=clip_id,
                timeline_start=_num(clip.get("timelineStart")),
                source_start=max(0.0, _num(source_start)),
                source_end=max(MIN_CLIP_SECONDS, _num(source_end)),
            )
        )

    # ------------------------------------------------------------------
    # Monitor de trim (P328)
    # ------------------------------------------------------------------
    # O monitor NAO reimplementa regra de edicao: ele mostra onde a midia
    # acaba (limites do nucleo) e reaproveita o MESMO gesto da timeline
    # (`dragBegin`/`dragTo`/`dragCommit`), que ja cuida de trava, par A/V,
    # Sync Lock, duracao minima e uma entrada de historico por gesto.
    _TRIM_MEDIA_TRACKS = ("video", "voice", "music", "sfx", "overlay")

    @Slot(result=str)
    def trimMonitorRefusalReason(self) -> str:
        """Motivo pelo qual o monitor de trim esta indisponivel ("" = ok)."""
        if not self._project_id:
            return "Abra um projeto antes de editar."
        alvos = self._logical_clip_ids(self._selection.as_list())
        if not alvos:
            return "Selecione um clipe na timeline para abrir o monitor de trim."
        if len(alvos) > 1:
            return "O monitor de trim edita um trecho por vez: selecione um clipe ou um par A/V."
        for cid in self._av_selection_ids(alvos):
            clip = self._find_clip(cid)
            if clip is None:
                return "O trecho não está mais disponível."
            if str(clip.get("track") or "") not in self._TRIM_MEDIA_TRACKS:
                return "O monitor de trim mostra limites de mídia: escolha um trecho de mídia."
            if not str(clip.get("assetId") or ""):
                return "Este trecho não tem mídia associada."
            if clip.get("locked"):
                return "O clipe está travado."
            track = self._find_track(str(clip.get("trackId") or ""))
            if track is not None and track.get("locked"):
                return "A faixa está travada."
        return ""

    @Slot(result=str)
    def enterTrimMonitor(self) -> str:
        """Abre o monitor de trim no trecho selecionado. Devolve o clipId.

        Devolve "" (e explica) quando nao ha alvo valido. O transporte e o
        foco sao restaurados por quem chamou (o QML), porque o player nao
        mora neste controller.
        """
        reason = self.trimMonitorRefusalReason()
        if reason:
            self.errorOccurred.emit(reason)
            return ""
        alvos = self._logical_clip_ids(self._selection.as_list())
        clip_id = alvos[0]
        self._trim_monitor = {"active": True, "clipId": clip_id}
        self.trimModeChanged.emit()
        return clip_id

    @Slot()
    def exitTrimMonitor(self) -> None:
        # Sair do monitor nao joga trabalho fora: o trim dinamico pendente e
        # gravado e o gesto JKL fecha.
        if self._dynamic_trim.get("pending") is not None:
            self.endDynamicTrim()
        if self._jkl_trim.get("active"):
            self.setJklTrim(False)
        if self._trim_monitor.get("active"):
            self._trim_monitor = {"active": False, "clipId": ""}
            self.trimModeChanged.emit()

    def _get_trim_monitor_active(self) -> bool:
        return bool(self._trim_monitor.get("active"))

    def _get_trim_monitor_clip_id(self) -> str:
        return str(self._trim_monitor.get("clipId") or "")

    trimMonitorActive = Property(bool, _get_trim_monitor_active, notify=trimModeChanged)
    trimMonitorClipId = Property(str, _get_trim_monitor_clip_id, notify=trimModeChanged)

    @Slot(float)
    def setTrimMonitorScale(self, px_per_second: float) -> None:
        """Escala (px/s) da banda do monitor de trim.

        O ima e medido em PIXELS: a tolerancia tem de ser a do monitor, nao a
        da timeline. Sem isto, uma banda bem ampliada (centenas de px por
        segundo) faria o encaixe puxar a borda de volta para o clipe vizinho
        a cada move.
        """
        self._trim_monitor_scale = max(0.0, float(px_per_second or 0.0))

    @Slot(float, str, result=float)
    def trimMonitorDragTo(self, candidate_time: float, edge: str = "start") -> float:
        """Arraste do monitor: mesmo gesto, ima medido na escala do MONITOR.

        O commit e o mesmo (`dragCommit` -> `commitTrim`): trava, par A/V,
        Sync Lock, duracao minima e historico continuam valendo.
        """
        if not self._drag:
            return max(0.0, _num(candidate_time))
        clip_id = str(self._drag.get("clipId") or "")
        candidate = self._quantize(candidate_time)
        result = self._resolve(candidate, skip=(clip_id,) if clip_id else (),
                               scale=self._trim_monitor_scale or None)
        self._drag["edge"] = str(edge or "move")
        self._drag["mouse"] = _num(candidate_time)
        self._drag["candidate"] = candidate
        self._drag["resolved"] = result.time
        self._set_snap_indicator(result.snapped, result.time, result.kind)
        self._emit_debug()
        return result.time

    @Slot(result="QVariantMap")
    def trimMonitorInfo(self) -> dict:
        """Tudo que o painel precisa: janela, handles e limites de midia.

        Os limites vem do NUCLEO (`trim_limits`): o painel mostra, nao recalcula.
        """
        if not self._trim_monitor.get("active"):
            return {"active": False}
        clip_id = str(self._trim_monitor.get("clipId") or "")
        clip = self._find_clip(clip_id)
        if clip is None:
            return {"active": False}
        try:
            limits = self._suite.trim_limits(self._project_id, clip_id)
        except Exception as exc:  # noqa: BLE001 - o painel nao pode quebrar
            self.errorOccurred.emit(str(exc)[:300])
            return {"active": False}
        track = self._find_track(str(clip.get("trackId") or "")) or {}
        info = {
            "active": True,
            "clipId": clip_id,
            "label": str(clip.get("label") or ""),
            "assetId": str(clip.get("assetId") or ""),
            "track": str(clip.get("track") or ""),
            "trackId": str(clip.get("trackId") or ""),
            "locked": bool(clip.get("locked")),
            "trackLocked": bool(track.get("locked")),
            "syncLock": bool(track.get("syncLock")),
            "avLinked": bool(clip.get("avLinkId")) or bool(clip.get("audioLinked")),
            "audioStream": int(clip.get("audioStream") or 0),
            "ripple": self._ripple_trim_enabled,
            "fps": self._fps,
        }
        info.update(limits)
        return info

    @Slot(float, result=float)
    def trimMonitorSourceAt(self, timeline_time: float) -> float:
        """Instante do arquivo que aparece na saida (previa do monitor).

        `timeline_time` e absoluto na timeline; o retorno e em segundos do
        arquivo de origem. Usa o mesmo mapa temporal do nucleo, para rampa,
        reverso e congelamento nao divergirem da previa.
        """
        clip_id = str(self._trim_monitor.get("clipId") or "")
        clip = self._find_clip(clip_id)
        if clip is None:
            return 0.0
        offset = _num(timeline_time) - _num(clip.get("timelineStart"))
        try:
            mapping = ClipTimeMap.from_clip({
                "sourceStart": _num(clip.get("sourceStart")),
                "sourceEnd": _num(clip.get("sourceEnd")),
                "duration": _num(clip.get("duration")),
                "speed": _num(clip.get("speed"), 1.0),
                "speedRamp": list(clip.get("speedRamp") or []),
                "reverse": bool(clip.get("reverse")),
                "freeze": bool(clip.get("freeze")),
            })
            return mapping.source_at(offset, handles=True)
        except Exception:  # noqa: BLE001 - previa nunca derruba o painel
            return _num(clip.get("sourceStart"))

    # ------------------------------------------------------------------
    # Trim dinamico (P329): a borda segue o playhead durante o transporte.
    # ------------------------------------------------------------------
    # O ajuste NAO grava o projeto a cada quadro: durante o transporte a
    # borda guarda o valor pendente (respeitando o limite da midia) e o
    # corte e gravado uma unica vez quando o transporte para. Assim a
    # corrida inteira cabe em UMA entrada de historico, como um arrasto.
    @Slot(bool)
    def setDynamicTrim(self, enabled: bool) -> None:
        """Liga/desliga o trim dinamico. Desligar grava o que ficou pendente."""
        if bool(enabled) == bool(self._dynamic_trim.get("active")):
            return
        self._dynamic_trim["active"] = bool(enabled)
        if not enabled:
            self.endDynamicTrim()
        self.trimModeChanged.emit()

    @Slot(str)
    def setTrimEdge(self, edge: str) -> None:
        """Qual borda o monitor esta mexendo: "start" (entrada) ou "end" (saida)."""
        self._trim_edge = "start" if str(edge) == "start" else "end"
        self.trimModeChanged.emit()

    def _get_trim_edge(self) -> str:
        return self._trim_edge

    trimEdge = Property(str, _get_trim_edge, notify=trimModeChanged)

    def _get_dynamic_trim_enabled(self) -> bool:
        return bool(self._dynamic_trim.get("active"))

    def _set_dynamic_trim_enabled(self, value: bool) -> None:
        self.setDynamicTrim(bool(value))

    def _get_dynamic_trim_pending(self) -> float:
        pending = self._dynamic_trim.get("pending")
        return -1.0 if pending is None else float(pending)
    dynamicTrimEnabled = Property(bool, _get_dynamic_trim_enabled, _set_dynamic_trim_enabled,
                                  notify=trimModeChanged)
    dynamicTrimPending = Property(float, _get_dynamic_trim_pending, notify=trimModeChanged)

    @Slot(float, result=float)
    def dynamicTrimTo(self, time: float) -> float:
        """A borda segue o playhead. Devolve o instante EFETIVO (com limite).

        O limite da midia e do nucleo (`trim_limits`): a borda para onde a
        midia acaba, e nao onde o mouse foi.
        """
        clip_id = str(self._trim_monitor.get("clipId") or "")
        if not self._dynamic_trim.get("active") or not clip_id:
            return float(time)
        # A borda so pode correr para FRENTE: correr para tras durante o
        # transporte faria o corte oscillar e o historico crescer a cada
        # quadro. O limite continua valendo (a media acaba onde acaba).
        anterior = self._dynamic_trim.get("pending")
        if anterior is not None and float(time) < float(anterior) - 1e-6:
            return float(anterior)
        clip = self._find_clip(clip_id)
        if clip is None:
            return float(time)
        start = _num(clip.get("timelineStart"))
        end = start + _num(clip.get("outputDuration"))
        try:
            limits = self._suite.trim_limits(self._project_id, clip_id)
        except Exception as exc:  # noqa: BLE001 - sem limites, nao mexe
            self.errorOccurred.emit(str(exc)[:300])
            return float(time)
        minimo = _num(limits.get("minDuration"), MIN_CLIP_SECONDS)
        if str(self._trim_edge) == "start":
            lo = _num(limits.get("limitInTime"), start)
            hi = max(lo, end - minimo)
            # A entrada so acompanha o playhead enquanto ele nao passou do
            # fim do trecho: depois disso a borda fica onde esta.
            if float(time) > end + 1e-6:
                return _num(self._dynamic_trim.get("pending"), float(time))
        else:
            lo = min(end, start + minimo)
            hi = _num(limits.get("limitOutTime"), end)
            # A saida so acompanha o playhead a partir do comeco do trecho.
            if float(time) < start - 1e-6:
                return _num(self._dynamic_trim.get("pending"), float(time))
        alvo = max(lo, min(hi, float(time)))
        self._dynamic_trim["pending"] = alvo
        self.trimModeChanged.emit()
        return alvo

    @Slot(result=bool)
    def endDynamicTrim(self) -> bool:
        """Grava o ajuste acumulado do trim dinamico: UMA entrada de historico."""
        pending = self._dynamic_trim.get("pending")
        clip_id = str(self._trim_monitor.get("clipId") or "")
        if pending is None or not clip_id:
            self._dynamic_trim["pending"] = None
            self.trimModeChanged.emit()
            return False
        edge = str(self._trim_edge)
        ok = self.commitTrim(clip_id, edge, float(pending))
        self._dynamic_trim["pending"] = None
        self.trimModeChanged.emit()
        return ok

    # ------------------------------------------------------------------
    # JKL trim (P330): J/K/L mexem na BORDA, e nao no transporte.
    # ------------------------------------------------------------------
    # Fora do modo, J/K/L sao transporte (como sempre). Dentro do modo, a
    # tecla move a borda do trecho e o transporte fica parado. As teclas
    # seguidas cabem em UMA entrada de historico (o token de gesto), e K
    # fecha o gesto.
    @Slot(bool)
    def setJklTrim(self, enabled: bool) -> None:
        if bool(enabled) == bool(self._jkl_trim.get("active")):
            return
        self._jkl_trim["active"] = bool(enabled)
        if not enabled:
            self.jklTrimStop()
        self.trimModeChanged.emit()

    def _get_jkl_trim_enabled(self) -> bool:
        return bool(self._jkl_trim.get("active"))

    def _set_jkl_trim_enabled(self, value: bool) -> None:
        self.setJklTrim(bool(value))

    jklTrimEnabled = Property(bool, _get_jkl_trim_enabled, _set_jkl_trim_enabled,
                              notify=trimModeChanged)

    @Slot(int, result=bool)
    def jklTrimStep(self, direction: int) -> bool:
        """J (para tras) e L (para frente) movem a borda no modo JKL trim.

        O passo e de QUADRO e acelera como o shuttle (1, 2 e 4 quadros),
        enquanto a tecla for repetida no mesmo sentido.
        """
        if not self._jkl_trim.get("active") or not self._trim_monitor.get("active"):
            return False
        clip_id = str(self._trim_monitor.get("clipId") or "")
        clip = self._find_clip(clip_id)
        if clip is None:
            return False
        sentido = -1 if int(direction) < 0 else 1
        if sentido != int(self._jkl_trim.get("direction") or 0):
            self._jkl_trim["direction"] = sentido
            self._jkl_trim["rate"] = 0
        taxa = min(2, int(self._jkl_trim.get("rate") or 0) + 1)
        self._jkl_trim["rate"] = taxa
        quadro = 1.0 / max(1.0, self._fps)
        passo = quadro * (1 << taxa) * sentido
        start = _num(clip.get("timelineStart"))
        end = start + _num(clip.get("outputDuration"))
        edge = str(self._trim_edge)
        atual = start if edge == "start" else end
        try:
            limits = self._suite.trim_limits(self._project_id, clip_id)
        except Exception as exc:  # noqa: BLE001 - sem limites, nao mexe
            self.errorOccurred.emit(str(exc)[:300])
            return False
        minimo = _num(limits.get("minDuration"), MIN_CLIP_SECONDS)
        if edge == "start":
            lo = _num(limits.get("limitInTime"), start)
            hi = max(lo, end - minimo)
        else:
            lo = min(end, start + minimo)
            hi = _num(limits.get("limitOutTime"), end)
        alvo = max(lo, min(hi, atual + passo))
        if abs(alvo - atual) < 1e-9:
            return False
        if not self._jkl_trim.get("token"):
            self._jkl_trim["token"] = self.beginParameterGesture(f"trim-jkl:{clip_id}")
        comando = RippleTrimCommand if self._ripple_trim_enabled else EdgeTrimCommand
        return self._execute(comando(clip_id=clip_id, edge=edge, at_seconds=self._quantize(alvo)),
                             coalesce=f"trim-jkl:{clip_id}")

    @Slot(result=bool)
    def jklTrimStop(self) -> bool:
        """K: fecha o gesto JKL trim. O transporte normal volta depois."""
        self._jkl_trim["rate"] = 0
        self._jkl_trim["direction"] = 0
        token = str(self._jkl_trim.get("token") or "")
        self._jkl_trim["token"] = ""
        if token:
            self.endParameterGesture(token)
        return bool(token)

    # ------------------------------------------------------------------
    # Parametric roll/slide/extend/rate stretch share the existing command history.
    _TEMPORAL_LABELS = {"roll": "Roll (mover corte)", "slide": "Slide (deslizar trecho)",
                        "extend": "Estender borda", "rate_stretch": "Ajustar duração e velocidade"}

    @Slot(str, result=str)
    def temporalRefusalReason(self, mode: str) -> str:
        if mode not in self._TEMPORAL_LABELS:
            return "Edição temporal desconhecida."
        if not self._project_id:
            return "Abra um projeto antes de editar."
        targets = self._logical_clip_ids(self._selection.as_list())
        if len(targets) != 1:
            return "Selecione um clipe ou um par A/V para editar."
        for cid in self._av_selection_ids(targets):
            clip = self._find_clip(cid)
            if clip is None:
                return "O trecho não está mais disponível."
            if clip.get("locked"):
                return "O clipe está travado."
            track = self._find_track(str(clip.get("trackId") or ""))
            if track and track.get("locked"):
                return "A faixa está travada."
            if mode == 'rate_stretch' and clip.get('freeze'):
                return 'Use a duração do quadro congelado, não sua velocidade.'
            if mode == "rate_stretch" and clip.get("track") in ("text", "caption"):
                return "Ajustar velocidade exige um clipe de mídia."
        return ""

    def _current_temporal_context(self) -> dict:
        project = self._suite.get_project(self._project_id)
        if self._selected_composition_id:
            return dict(projectId=self._project_id,sequenceId=project.get('activeSequenceId'),revision=int(project['revision']),
                targetId=self._selected_composition_id,kind='composition')
        targets = self._logical_clip_ids(self._selection.as_list())
        return {"projectId": self._project_id, "sequenceId": project.get("activeSequenceId"),
                  "revision": int(project["revision"]),
                  "targetId": self._selection.primary if len(targets) == 1 else ""}

    @Slot(str, result=str)
    def beginTemporalEdit(self, mode: str) -> str:
        self._temporal_context = {}
        reason = self.temporalRefusalReason(mode)
        if reason:
            self.errorOccurred.emit(reason)
            return ""
        try:
            context = self._current_temporal_context()
            if context["revision"] != self._revision:
                raise ValueError("O projeto mudou. Atualize e reabra a edição temporal.")
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return ""
        token = uuid.uuid4().hex
        self._temporal_context = {"token": token, "mode": mode, "context": context}
        return token

    @Slot(str)
    def endTemporalEdit(self, token: str) -> None:
        if self._temporal_context.get("token") == token:
            self._temporal_context = {}

    @Slot(str,str,result='QVariantMap')
    def beginCompositionOwnerTemporal(self,group_id,mode):
        self._temporal_context={}
        try:
            if mode not in ('extend','rate_stretch','hold_duration'):raise ValueError('Edição temporal desconhecida.')
            with self._suite.lock:
                project=self._suite._load_project(self._project_id)
                if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                    raise ValueError('A timeline mudou. Atualize antes de editar.')
                from editor_core.composition_owner_edit import _members
                from editor_core.composition_owner_scope import OwnerScope
                scope=OwnerScope(project,group_id)
                group,_=_members(scope.project,scope.group_id)
                if mode=='rate_stretch' and (group.get('parent') or {}).get('freeze'):
                    raise ValueError('Ajuste a duração da espera, não sua velocidade.')
                if mode=='hold_duration' and not (group.get('parent') or {}).get('freeze'):
                    raise ValueError('A composição não está congelada.')
                if not self.selectComposition(group_id,reveal=False):return dict(ok=False)
                token=uuid.uuid4().hex
                self._temporal_context=dict(token=token,mode=mode,context=self._current_temporal_context(),compositionOwner=group_id)
                return dict(ok=True,token=token,clockDomain='source' if len(scope.path)>1 else 'root')
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return dict(ok=False,error=str(exc))

    @Slot(str,str,str,result='QVariantMap')
    def beginCompositionTrimDialog(self,clip_id,view_id,view_token):
        self._temporal_context={}
        try:
            from editor_core.composition_views import editable_composition_view,composition_member_clock_point
            with self._suite.lock:
                project,gid=self._composition_read_project(clip_id)
                view=editable_composition_view(self._suite,project,gid,view_id,view_token)
                if view.member_id!=clip_id:raise ValueError('A vista não pertence ao membro solicitado.')
                composition_member_clock_point(project,view,view.output_start)
                self.selectClip(view.member_id)
                token=self.beginTemporalEdit('extend')
                if not token:return dict(ok=False)
                self._temporal_context['compositionView']=dict(group_id=gid,view_id=view_id,context_token=view_token)
                return dict(ok=True,token=token)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return dict(ok=False,error=str(exc))

    @Slot(str,str,str,result='QVariantMap')
    def beginCompositionRollDialog(self,clip_id,view_id,view_token):
        self._temporal_context={}
        try:
            from editor_core.composition_views import editable_composition_view,composition_roll_point
            with self._suite.lock:
                project,gid=self._composition_read_project(clip_id)
                view=editable_composition_view(self._suite,project,gid,view_id,view_token)
                if view.member_id!=clip_id:raise ValueError('A vista não pertence ao membro solicitado.')
                composition_roll_point(project,view,0)
                self.selectClip(clip_id);token=uuid.uuid4().hex
                self._temporal_context=dict(token=token,mode='roll',context=self._current_temporal_context(),
                    compositionRoll=dict(group_id=gid,view_id=view_id,context_token=view_token))
                return dict(ok=True,token=token)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return dict(ok=False,error=str(exc))

    @Slot(str,str,str,result='QVariantMap')
    def beginCompositionSlideDialog(self,clip_id,view_id,view_token):
        self._temporal_context={}
        try:
            from editor_core.composition_views import editable_composition_view,composition_slide_point
            with self._suite.lock:
                project,gid=self._composition_read_project(clip_id)
                view=editable_composition_view(self._suite,project,gid,view_id,view_token)
                if view.member_id!=clip_id:raise ValueError('A vista não pertence ao membro solicitado.')
                composition_slide_point(project,view,0)
                self.selectClip(clip_id);token=uuid.uuid4().hex
                self._temporal_context=dict(token=token,mode='slide',context=self._current_temporal_context(),
                    compositionSlide=dict(group_id=gid,view_id=view_id,context_token=view_token))
                return dict(ok=True,token=token)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return dict(ok=False,error=str(exc))

    @Slot(str,str,str,result='QVariantMap')
    def beginCompositionRateDialog(self,clip_id,view_id,view_token):
        self._temporal_context={}
        try:
            from editor_core.composition_views import editable_composition_view
            with self._suite.lock:
                project,gid=self._composition_read_project(clip_id)
                view=editable_composition_view(self._suite,project,gid,view_id,view_token)
                if view.member_id!=clip_id:raise ValueError('A vista não pertence ao membro solicitado.')
                member=next(c for c in project['clips'] if c['clipId']==clip_id)
                if member.get('freeze'):raise ValueError('Este membro está congelado; ajuste sua espera, não sua velocidade.')
                self.selectClip(clip_id)
                token=uuid.uuid4().hex
                self._temporal_context=dict(token=token,mode='rate_stretch',context=self._current_temporal_context(),
                    compositionRate=dict(group_id=gid,view_id=view_id,context_token=view_token))
                return dict(ok=True,token=token)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return dict(ok=False,error=str(exc))

    @Slot(str, float, str, result=bool)
    def applyTemporalEdit(self, token: str, value: float, edge: str) -> bool:
        captured = self._temporal_context
        try:
            if not token or captured.get("token") != token or captured["context"] != self._current_temporal_context():
                raise ValueError("O contexto mudou ou foi cancelado. Reabra a edição temporal.")
            mode = captured["mode"]
            if captured.get('compositionSlide'):
                number=float(value)
                if not math.isfinite(number) or not 1e-9 < abs(number) <= 86400:
                    raise ValueError('Informe um deslocamento finito diferente de zero, até 86400 segundos.')
                ok=self._execute(SlideCompositionViewCommand(**captured['compositionSlide'],delta=number))
                if ok:self._temporal_context={}
                return ok
            if captured.get('compositionRoll'):
                number=float(value)
                if not math.isfinite(number) or not 1e-9 < abs(number) <= 86400:
                    raise ValueError('Informe um deslocamento finito diferente de zero, até 86400 segundos.')
                ok=self._execute(RollCompositionViewCommand(**captured['compositionRoll'],delta=number))
                if ok:self._temporal_context={}
                return ok
            if captured.get('compositionRate'):
                number=float(value)
                if not math.isfinite(number) or not 0 < number <= 86400:
                    raise ValueError('Informe uma duração positiva de até 86400 segundos.')
                ok=self._execute(RateCompositionViewCommand(**captured['compositionRate'],duration=number))
                if ok:self._temporal_context={}
                return ok
            if captured.get('compositionOwner'):
                number=float(value)
                if not math.isfinite(number) or abs(number)>86400:raise ValueError('Informe um tempo finito de até 86400 segundos.')
                if mode in ('rate_stretch','hold_duration') and number<=0:raise ValueError('Informe uma duração positiva.')
                if mode=='extend' and (number<0 or edge not in ('start','end')):raise ValueError('Informe uma borda e um destino válido.')
                ok=self._execute(TemporalCompositionOwnerCommand(group_id=captured['compositionOwner'],mode=mode,
                    value=number,edge=edge,observed_revision=captured['context']['revision'],ripple=self._ripple_trim_enabled))
                if ok:self._temporal_context={}
                return ok
            reason = self.temporalRefusalReason(mode)
            if reason:
                raise ValueError(reason)
            number = float(value)
            if number != number or number in (float("inf"), float("-inf")) or abs(number) > 86400:
                raise ValueError("Informe um número finito de até 86400 segundos.")
            if mode in ("roll", "slide") and abs(number) < 1e-9:
                raise ValueError("Informe um deslocamento diferente de zero.")
            if mode == "extend" and (number < 0 or edge not in ("start", "end")):
                raise ValueError("Informe a borda e um tempo válido na sequência.")
            if mode == "rate_stretch":
                if number <= 0:
                    raise ValueError("Informe uma duração positiva.")
                clip = self._find_clip(captured["context"]["targetId"])
                span = _num(clip.get("sourceEnd")) - _num(clip.get("sourceStart"))
                if not .1 <= span / number <= 16:
                    raise ValueError("A duração exige velocidade fora do intervalo de 0,1× a 16×.")
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        if captured.get('compositionView'):
            command=TrimCompositionViewCommand(**captured['compositionView'],at_seconds=number,edge=edge,ripple=self._ripple_trim_enabled)
        else:
            command=TemporalEditCommand(clip_id=captured["context"]["targetId"],
                mode=mode, value=number, edge=edge, label=self._TEMPORAL_LABELS[mode],
                observed_revision=captured["context"]["revision"])
        ok = self._execute(command)
        if ok:
            self._temporal_context = {}
        return ok

    # slip: deslocar a janela de FONTE (item 323)
    # ------------------------------------------------------------------
    # O alvo e LOGICO: o par A/V selecionado tem dois ids fisicos e conta como
    # um. Varios alvos logicos exigem transacao de lote propria, que Slip ainda
    # nao tem; recusar e melhor do que editar so o primario em silencio.
    _SLIP_DELTA_MAXIMO = 86400.0

    @Slot(result=str)
    def slipRefusalReason(self) -> str:
        """Motivo pelo qual o Slip esta indisponivel ("" = disponivel).

        Alimenta a paleta de comandos e o catalogo de atalhos: a acao so aparece
        habilitada quando o alvo selecionado e de fato editavel.
        """
        if not self._project_id:
            return "Abra um projeto antes de editar."
        alvos = self._logical_clip_ids(self._selection.as_list())
        if not alvos:
            return "Selecione um clipe de mídia na timeline."
        if len(alvos) > 1:
            return "O Slip edita um trecho por vez: selecione um clipe ou um par A/V."
        # O alvo logico tem de ser editavel INTEIRO: a recusa do nucleo vale
        # para qualquer membro do par A/V e para a faixa concreta de cada um.
        # Olhar so o primeiro membro diria "disponivel" e o comando falharia
        # depois, com a mensagem generica do core.
        for cid in self._av_selection_ids([alvos[0]]):
            clip = self._find_clip(cid)
            if clip is None:
                continue
            if str(clip.get("track") or "") not in ("video", "voice", "music", "sfx", "overlay"):
                return "Slip só vale para clipes de mídia."
            if clip.get("locked"):
                return "O clipe está travado."
            track = self._find_track(str(clip.get("trackId") or ""))
            if track is not None and track.get("locked"):
                return "A faixa está travada."
        return ""

    @Slot(result=str)
    def slipLogicalTargetId(self) -> str:
        """Id fisico do alvo logico do Slip ("" se nao houver exatamente um)."""
        alvos = self._logical_clip_ids(self._selection.as_list())
        return alvos[0] if len(alvos) == 1 else ""

    def _current_slip_context(self) -> dict:
        project = self._suite.get_project(self._project_id)
        return {'projectId': self._project_id, 'sequenceId': project.get('activeSequenceId'),
                'revision': int(project['revision']), 'targetId': self.slipLogicalTargetId()}

    @Slot(result=str)
    def beginSlipDialog(self) -> str:
        self._slip_context = {}
        reason = self.slipRefusalReason()
        if reason:
            self.errorOccurred.emit(reason)
            return ''
        try:
            context = self._current_slip_context()
            if context['revision'] != self._revision:
                raise ValueError('O projeto mudou. Atualize a timeline e reabra o Slip.')
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return ''
        token = uuid.uuid4().hex
        self._slip_context = {'token': token, 'context': context}
        return token

    @Slot(str,str,str,result='QVariantMap')
    def beginCompositionSlipDialog(self,clip_id,view_id,view_token):
        self._slip_context={}
        try:
            from editor_core.composition_views import editable_composition_view
            with self._suite.lock:
                project,gid=self._composition_read_project(clip_id)
                view=editable_composition_view(self._suite,project,gid,view_id,view_token)
                if view.member_id!=clip_id:
                    raise ValueError('A vista não pertence ao membro solicitado.')
                self.selectClip(view.member_id)
                token=self.beginSlipDialog()
                if not token:return dict(ok=False)
                self._slip_context['compositionView']=dict(group_id=gid,view_id=view_id,context_token=view_token)
                return dict(ok=True,token=token,targetId=self.slipLogicalTargetId())
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return dict(ok=False,error=str(exc))

    @Slot(str)
    def endSlipDialog(self, token: str) -> None:
        if self._slip_context.get('token') == token:
            self._slip_context = {}
            self._slip_admission.cancel(token)

    @Property(QObject, constant=True)
    def slipAdmission(self):
        return self._slip_admission

    def _slip_request(self, delta: float, alvo_esperado: str = "", context_token: str = ""):
        """Slip de um alvo logico. `delta` e em SEGUNDOS DA FONTE.

        Nao passa por `_quantize`: aquele arredondamento usa o relogio da
        timeline, e o deslocamento aqui e no tempo da midia. Um gesto por quadro
        de fonte exigiria o contrato de FPS/PTS e VFR, que ainda nao existe.

        `alvo_esperado` e o alvo capturado quando o dialogo abriu: se a selecao,
        o projeto ou a sequencia mudarem nesse meio-tempo, o Slip recusa em vez
        de editar um clipe que o usuario nao escolheu.
        """
        observed_revision = None
        if context_token:
            try:
                captured = self._slip_context
                if captured.get('token') != context_token or captured.get('context') != self._current_slip_context():
                    raise ValueError('O contexto do Slip mudou ou foi cancelado. Reabra o diálogo.')
                observed_revision = captured['context']['revision']
            except Exception as exc:
                self._slip_context = {}
                self.errorOccurred.emit(str(exc)[:300])
                return False
        motivo = self.slipRefusalReason()
        if motivo:
            self.errorOccurred.emit(motivo)
            return False
        try:
            valor = float(delta)
        except (TypeError, ValueError):
            valor = float("nan")
        if valor != valor or valor in (float("inf"), float("-inf")):
            self.errorOccurred.emit("Informe um deslocamento numérico finito, em segundos da fonte.")
            return False
        if abs(valor) < 1e-9:
            self.errorOccurred.emit("Informe um deslocamento diferente de zero.")
            return False
        if abs(valor) > self._SLIP_DELTA_MAXIMO:
            self.errorOccurred.emit("O deslocamento máximo é 86400 s (24 h) de fonte.")
            return False
        alvo = self._logical_clip_ids(self._selection.as_list())[0]
        if alvo_esperado and alvo != alvo_esperado:
            self.errorOccurred.emit("O alvo do Slip mudou. Abra o Slip novamente.")
            return False
        view_context=self._slip_context.get('compositionView') if context_token else None
        return valor,alvo,observed_revision,view_context

    @Slot(float, str, result=bool)
    @Slot(float, str, str, result=bool)
    def slipSelected(self, delta: float, alvo_esperado: str = "", context_token: str = "", *, frozen_admission=None) -> bool:
        request=self._slip_request(delta,alvo_esperado,context_token)
        if not request:return False
        valor,alvo,observed_revision,view_context=request
        command=(SlipCompositionViewCommand(**view_context,delta=valor,frozen_admission=frozen_admission) if view_context else
                 SlipClipCommand(clip_id=alvo,delta=valor,observed_revision=observed_revision,frozen_admission=frozen_admission))
        ok = self._execute(command)
        if ok and context_token:
            self._slip_context = {}
        return ok

    # ------------------------------------------------------------------
    # corte (secao 8)
    # ------------------------------------------------------------------
    @Slot(str, float, result=bool)
    def splitClip(self, clip_id: str, at_seconds: float) -> bool:
        """Divide na posicao pedida. NAO depende do ima nem da selecao."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if clip.get('compositionGroupIds'):
            return self._split_projected([clip_id],at_seconds)
        ok = self._execute(
            SplitClipCommand(clip_id=clip_id, at_seconds=self._quantize(at_seconds)), selection_after='clear'
        )
        return ok

    @Slot(result=bool)
    def splitSelectedAtPlayhead(self) -> bool:
        """S: corta os alvos selecionados que cruzam o playhead em um commit."""
        if self._selection.is_empty:
            self.errorOccurred.emit("Selecione um clipe para dividir.")
            return False
        at = self._quantize(self._playhead.time)
        selected = set(self._selection.as_list())
        if any(c.get('compositionGroupIds') and c['clipId'] in selected for c in self._clips_do_projeto()):
            return self._split_projected(self._selection.as_list(),at)
        targets = [c['clipId'] for c in self._clips_do_projeto() if c['clipId'] in selected
                   and c['timelineStart'] < at - 1e-6 and c['timelineEnd'] > at + 1e-6]
        if not targets:
            self.errorOccurred.emit('O playhead não cruza o interior dos clipes selecionados.')
            return False
        return self._execute(SplitClipsCommand(clip_ids=self._logical_clip_ids(targets),
            at_seconds=at), selection_after='clear')

    def _split_projected(self,ids,at):
        return self._execute(SplitProjectedSelectionCommand(clip_ids=list(ids),at_seconds=self._quantize(at),
            observed_revision=self._revision,sequence_id=self._active_sequence_id),selection_after='clear')

    @Slot(result=bool)
    def nestSelected(self) -> bool:
        ids = self._selection.as_list()
        if not ids:
            self.errorOccurred.emit("Selecione clipes para aninhar.")
            return False
        if not self._execute(NestClipsCommand(clip_ids=ids), selection_after='new'):
            return False
        return True

    @Slot(result=bool)
    def flattenSelected(self) -> bool:
        clip = self._find_clip(self._selection.primary)
        if self._selection.count != 1 or not clip or not clip.get("sequenceId"):
            self.errorOccurred.emit("Selecione uma sequencia aninhada para achatar.")
            return False
        ok = self._execute(FlattenSequenceCommand(clip_id=clip["clipId"]), selection_after='clear')
        return ok

    @Slot(str, result="QVariantMap")
    def compositionGroup(self, clip_id: str) -> dict:
        clip = self._find_clip(clip_id)
        path = (clip or {}).get("compositionGroupIds") or []
        return next((copy.deepcopy(g) for g in self._composition_owners if path and g['groupId']==path[-1]),{})

    @Property('QVariantList',notify=timelineChanged)
    def compositionOwners(self):return copy.deepcopy(self._composition_owners)

    @Property(str,notify=selectionChanged)
    def selectedCompositionId(self):return self._selected_composition_id

    @Property('QVariantMap',notify=selectionChanged)
    def selectedComposition(self):
        return next((copy.deepcopy(g) for g in self._composition_owners if g['groupId']==self._selected_composition_id),{})

    @Slot(str,result=bool)
    @Slot(str,bool,result=bool)
    def selectComposition(self,group_id,reveal=True):
        owner=next((g for g in self._composition_owners if g['groupId']==group_id),None)
        if owner is None:
            self.errorOccurred.emit('A composição não está disponível nesta sequência.');return False
        self._selection.clear();self._selected_composition_id=group_id;self._emit_selection()
        if reveal:
            self.setPlayhead(owner['timelineStart']);self.compositionViewSeekRequested.emit(self.playhead)
        return True

    @Slot(str,result='QVariantMap')
    def compositionOwnerViews(self,group_id):
        try:
            with self._suite.lock:
                project=self._suite._load_project(self._project_id)
                if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                    raise EditorSuiteError('COMPOSITION_VIEW_STALE','A timeline mudou. Atualize a composição.')
                from editor_core.composition_owner_scope import scoped_views
                return scoped_views(project,group_id)
        except Exception as exc:
            return dict(ok=False,error=str(exc),code=getattr(exc,'code','COMPOSITION_VIEW_ERROR'),views=[],outsideMembers=[])

    def _composition_read_project(self, clip_id):
        project = self._suite._load_project(self._project_id)
        if (str(project.get('activeSequenceId') or '') != self._active_sequence_id
                or int(project.get('revision') or 0) != self._revision):
            raise EditorSuiteError('COMPOSITION_VIEW_STALE', 'A timeline mudou. Atualize a composicao.')
        clip = next((c for c in project.get('clips') or [] if c['clipId'] == clip_id), None)
        path = (clip or {}).get('compositionGroupIds') or []
        if not path:
            raise EditorSuiteError('COMPOSITION_NOT_FOUND', 'O clipe nao pertence a uma composicao herdada.')
        return project, path[-1]

    @Slot(str, result='QVariantMap')
    def compositionMemberViews(self, clip_id):
        try:
            with self._suite.lock:
                project, group_id = self._composition_read_project(clip_id)
                return composition_view_model(project, group_id)
        except Exception as exc:
            return dict(ok=False, error=str(exc), code=getattr(exc, 'code', 'COMPOSITION_VIEW_ERROR'),
                        views=[], outsideMembers=[])

    @Slot(str, str, float, str, result='QVariantMap')
    def compositionViewPoint(self, clip_id, view_id, timeline_time, context_token):
        try:
            with self._suite.lock:
                project, group_id = self._composition_read_project(clip_id)
                return composition_view_point(project, group_id, view_id, timeline_time, context_token)
        except Exception as exc:
            return dict(ok=False, error=str(exc), code=getattr(exc, 'code', 'COMPOSITION_VIEW_ERROR'))

    @Slot(str, str, str, result=bool)
    def revealCompositionView(self, clip_id, view_id, context_token):
        try:
            with self._suite.lock:
                project, group_id = self._composition_read_project(clip_id)
                view = resolve_composition_view(project, group_id, view_id, context_token)
            self.selectClip(view.member_id)
            self.setPlayhead(view.output_start)
            self.compositionViewSeekRequested.emit(self._playhead.time)
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc))
            return False

    @Slot(str, str, float, str, result=bool)
    def splitCompositionView(self, clip_id, view_id, timeline_time, context_token):
        try:
            with self._suite.lock:
                _, group_id = self._composition_read_project(clip_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc))
            return False
        point=max(0.0,_num(timeline_time))
        if self._frame_accuracy:point=quantize_time(point,self._fps)
        return self._execute(SplitCompositionViewCommand(group_id=group_id, view_id=view_id,
            at_seconds=point, context_token=context_token), selection_after='new')

    @Slot(str, float, result=bool)
    def setCompositionGroupVolume(self, group_id: str, volume: float) -> bool:
        return self._execute(SetCompositionGroupFieldsCommand(group_id=group_id,
                             fields={"volume": volume}, label="Volume da composicao"),
                             coalesce=f"composition-volume:{group_id}")

    @Slot(str, bool, result=bool)
    def setCompositionGroupMuted(self, group_id: str, muted: bool) -> bool:
        return self._execute(SetCompositionGroupFieldsCommand(group_id=group_id,
                             fields={"muted": muted}, label="Mudo da composicao"))

    @Slot(str, float, result=bool)
    def moveCompositionGroup(self, group_id: str, start: float) -> bool:
        point=max(0.0,_num(start))
        if self._frame_accuracy:point=quantize_time(point,self._fps)
        return self._execute(SetCompositionGroupFieldsCommand(group_id=group_id,
            fields={"timelineStart": point}, label="Mover composicao herdada"))

    @Slot(str, str, result=bool)
    def setCompositionGroupTrack(self, group_id: str, track_id: str) -> bool:
        try:
            with self._suite.lock:
                project = self._suite._load_project(self._project_id)
                if project['revision'] != self._revision or project.get('activeSequenceId') != self._active_sequence_id:
                    raise ValueError('A timeline mudou. Atualize antes de mudar a faixa.')
                return self._execute(SetCompositionGroupFieldsCommand(group_id=group_id,
                    fields={"trackId": track_id}, label="Mudar faixa da composição"))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(result=bool)
    def splitAllAtPlayhead(self) -> bool:
        """Divide TODO clipe que estiver sob o playhead (corte de pista)."""
        at = self._playhead.time
        if self._composition_owners:
            return self._split_projected([c['clipId'] for c in self._clips_do_projeto()],at)
        alvos = [
            clip["clipId"]
            for track in self._tracks
            for clip in track["clips"]
            if clip["timelineStart"] + 1e-6 < at < clip["timelineEnd"] - 1e-6
        ]
        if not alvos:
            self.errorOccurred.emit("O playhead nao esta sobre nenhum clipe.")
            return False
        ok = self._execute(SplitClipsCommand(clip_ids=self._logical_clip_ids(alvos),
                                              at_seconds=self._quantize(at)), selection_after='clear')
        return ok

    # ------------------------------------------------------------------
    # exclusao (secoes 14 e 15)
    # ------------------------------------------------------------------
    @Slot(str, result=bool)
    def deleteClip(self, clip_id: str) -> bool:
        """DELETE: remove so o clipe; o resto fica onde esta."""
        ok = self._execute(DeleteClipCommand(clip_id=clip_id))
        if ok:
            self._selection.remove(clip_id)
            self._emit_selection()
        return ok

    @Slot(result=bool)
    def deleteSelected(self) -> bool:
        if self._selected_composition_id:
            return self._execute(DeleteCompositionOwnerCommand(group_id=self._selected_composition_id),selection_after='clear')
        if self._selection.is_empty:
            self.errorOccurred.emit("Nada selecionado.")
            return False
        ids = self._logical_clip_ids(self._selection.as_list())
        if not self._execute(DeleteClipsCommand(clip_ids=ids)):
            return False
        self._selection.clear()
        self._emit_selection()
        return True

    @Slot(str, result=bool)
    def rippleDeleteClip(self, clip_id: str) -> bool:
        """Ripple delete: exclui E fecha o buraco."""
        ok = self._execute(RippleDeleteCommand(clip_id=clip_id))
        if ok:
            self._selection.remove(clip_id)
            self._emit_selection()
        return ok

    @Slot(result=bool)
    def rippleDeleteSelected(self) -> bool:
        if self._selected_composition_id:
            return self._execute(RippleDeleteCommand(group_id=self._selected_composition_id),selection_after='clear')
        if self._selection.is_empty:
            self.errorOccurred.emit("Nada selecionado.")
            return False
        ids = self._selection.as_list()
        if not self._execute(RippleDeleteCommand(clip_id=ids[0], clip_ids=ids)):
            return False
        self._selection.clear()
        self._emit_selection()
        return True

    @Slot(str, float, result=bool)
    def rippleDeleteGapAt(self, track: str, at_seconds: float) -> bool:
        """Fecha o vazio que estiver sob o playhead numa trilha."""
        source=next((t for t in self._display_tracks if t['trackId']==track and t.get('compositionPath')),None)
        if source:
            try:
                from editor_core.composition_drop import _destination
                from editor_core.composition_tracks import source_context
                from editor_core.group_composition import sequence_source_clock
                from editor_core.root_clock import timeline_time
                with self._suite.lock:
                    project=self._suite._load_project(self._project_id)
                    if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                        raise ValueError('A timeline mudou. Atualize antes de fechar o vazio.')
                    path=source['compositionPath'];value,_reverse,_lift=_destination(project,path,float(at_seconds))
                    context=source_context(project,path,check_parents=True)
                    point=timeline_time(value,sequence_source_clock(context).time_map)
                return self._execute(RippleDeleteGapCommand(track=source['kind'],track_id=source['sourceTrackId'],
                    composition_path=path,at_seconds=point,observed_revision=self._revision))
            except Exception as exc:
                self.errorOccurred.emit(str(exc)[:300]);return False
        kind, track_id = self._resolve_track(track)
        return self._execute(
            RippleDeleteGapCommand(track=kind, track_id=track_id,
                                   at_seconds=self._quantize(at_seconds),observed_revision=self._revision)
        )

    @Slot(result=bool)
    def rippleDeleteGapUnderPlayhead(self) -> bool:
        at=self._playhead.time
        clip=self._find_clip(self._selection.primary) or {}
        path=list(reversed(clip.get('compositionGroupIds') or []));tid=clip.get('trackId') or clip.get('track')
        if self._selected_composition_id:
            from editor_core.composition_owner_scope import owner_path
            path=owner_path(self._selected_composition_id)[:-1];tid=self.selectedComposition.get('trackId')
        if path:
            from editor_core.composition_tracks import track_view_id
            return self.rippleDeleteGapAt(track_view_id(path,str(tid)),at)
        try:
            with self._suite.lock:
                project=self._suite._load_project(self._project_id)
                if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                    raise ValueError('A timeline mudou. Atualize antes de fechar o vazio.')
                clips=prepare_flatten_groups(project)['clips']
                tracks=self._tracks
                for track in tracks:
                    spans=sorted(self._suite._clip_span(c) for c in clips if str(c.get('trackId') or c['track'])==track['trackId'])
                    merged=[]
                    for start,end in spans:
                        if merged and start<=merged[-1][1]+1e-6:merged[-1]=(merged[-1][0],max(end,merged[-1][1]))
                        else:merged.append((start,end))
                    if (merged and 0<=at<merged[0][0]-1e-6) or any(left[1]-1e-6<=at<right[0]-1e-6 for left,right in zip(merged,merged[1:],strict=False)):
                        return self.rippleDeleteGapAt(track['trackId'],at)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        self.errorOccurred.emit('O playhead não está sobre um vazio.')
        return False


    @Slot(str, float, float, result=bool)

    def extractSourceRange(self, track: str, at: float, duration: float) -> bool:

        if not duration>0:return False

        first=self._interval_target(track,at);last=self._interval_target(track,at+duration)

        if first is None or last is None:return False

        if not first.get('composition_path') or first.get('composition_path')!=last.get('composition_path') or first.get('observed_revision')!=last.get('observed_revision'):

            self.errorOccurred.emit('Escolha uma faixa interna e um intervalo da mesma composição.')

            return False

        start=min(first['at_seconds'],last['at_seconds']);end=max(first['at_seconds'],last['at_seconds'])

        return self._execute(ExtractRangeCommand(at_seconds=start,duration=end-start,

            composition_path=first['composition_path'],track_ids=[first['track_id']],

            use_sync_lock=True,observed_revision=first['observed_revision']))

    @Slot(float, float, result=bool)
    def extractRange(self, at_seconds: float, duration: float) -> bool:
        """Extract de intervalo (item 24): remove o trecho e fecha o vazio."""
        if _num(duration) <= 0:
            self.errorOccurred.emit("Duracao invalida.")
            return False
        return self._execute(
            ExtractRangeCommand(
                at_seconds=self._quantize(max(0.0, _num(at_seconds))),
                duration=_num(duration),
                label="Extrair trecho",
            )
        )

    def _transcript_spans(
        self, asset_id: str, source_start: float, source_end: float
    ) -> List[Dict[str, float]]:
        """Tempo do ARQUIVO -> tempos da TIMELINE (item 24).

        Para cada clipe do asset, cruza [ss,se] com a janela da fonte do
        clipe e devolve o trecho correspondente na timeline. Instancias
        multiplas viram multiplos trechos (o chamador extrai da direita
        para a esquerda para nao invalidar os tempos).
        """
        from editor_core.transcript_ranges import intervals
        from editor_core.sequence_transcript import ruler_time
        from editor_core.group_composition import sequence_source_clock
        with self._suite.lock:
            project=self._suite._load_project(self._project_id)
            duration=sequence_source_clock(project).duration
            result=[]
            for start,end in intervals(project,asset_id,source_start,source_end):
                a=ruler_time(project,start,duration);b=ruler_time(project,end,duration)
                result.append(dict(start=a,duration=b-a))
            return list(reversed(result))

    @Slot(str, float, float, result=bool)
    def deleteTranscriptRange(self,asset_id: str,source_start: float,source_end: float) -> bool:
        """One source-clock transaction and one shared history entry for every occurrence."""
        return self._execute(DeleteTranscriptRangeCommand(asset_id=str(asset_id),
            source_start=float(source_start),source_end=float(source_end),observed_revision=self._revision))

    @Slot(str, "QVariantList", float, result=bool)
    def paperEditAssemble(
        self, asset_id: str, ranges: list, at_seconds: float
    ) -> bool:
        """Paper Edit (item 25): linhas da transcricao viram clipes em
        sequencia a partir do playhead (cada uma empurra o resto para a
        direita). `ranges` = [{start, end}] em segundos do ARQUIVO, na ordem
        em que devem entrar."""
        aid = str(asset_id or "")
        asset = self._assets.get(aid)
        if asset is None:
            self.errorOccurred.emit("Arquivo nao encontrado na biblioteca.")
            return False
        kind = str(asset.get("kind") or "")
        track = "voice" if kind == "audio" else "video"
        if kind not in {"video", "audio"}:
            self.errorOccurred.emit("Paper edit e so para video ou audio.")
            return False
        limpos: List[Dict[str, float]] = []
        for item in ranges or []:
            if not isinstance(item, dict):
                continue
            ss = max(0.0, _num(item.get("start")))
            se = _num(item.get("end"))
            if se - ss < 0.05:
                continue
            limpos.append({"start": ss, "end": se})
        if not limpos:
            self.errorOccurred.emit("Selecione ao menos uma linha.")
            return False
        limpos.sort(key=lambda r: (r["start"], r["end"]))
        pos = max(0.0, _num(at_seconds))
        for trecho in limpos:
            if not self.insertAssetRange(
                aid, track, pos, trecho["start"], trecho["end"]
            ):
                return False
            pos += trecho["end"] - trecho["start"]
        return True

    @Slot(str, "QVariantList", result=bool)
    def removeTranscriptRanges(self, asset_id: str, ranges: list) -> bool:
        """Remove N trechos do arquivo da timeline (itens 26/27: fillers,
        silencios). Da direita para a esquerda; cada remocao remapeia do
        zero (os tempos do arquivo continuam validos depois do ripple)."""
        limpos: List[Dict[str, float]] = []
        for item in ranges or []:
            if not isinstance(item, dict):
                continue
            ss = max(0.0, _num(item.get("start")))
            se = _num(item.get("end"))
            if se - ss < 0.01:
                continue
            limpos.append({"start": ss, "end": se})
        if not limpos:
            return False
        limpos.sort(key=lambda r: (r["start"], r["end"]), reverse=True)
        # Segue mesmo se um trecho ja saiu (nao esta na timeline): o que
        # importa e quantos sairam. True = ao menos um removido.
        feitos = 0
        for trecho in limpos:
            if self.deleteTranscriptRange(
                str(asset_id or ""), trecho["start"], trecho["end"]
            ):
                feitos += 1
        return feitos > 0

    @Slot(str, "QVariantList", float, float, result=bool)
    def removeSilences(
        self, asset_id: str, ranges: list, pad_before: float, pad_after: float
    ) -> bool:
        """Remove silencios com respiro (item 27): cada faixa ganha `pad`
        antes/depois (preserva ataque da fala), presa a zero. Delega para o
        lote com ripple."""
        antes = max(0.0, _num(pad_before))
        depois = max(0.0, _num(pad_after))
        acolchoados: List[Dict[str, float]] = []
        for item in ranges or []:
            if not isinstance(item, dict):
                continue
            ini = max(0.0, _num(item.get("start")) - antes)
            fim = _num(item.get("end")) + depois
            if fim - ini >= 0.05:
                acolchoados.append({"start": ini, "end": fim})
        if not acolchoados:
            self.errorOccurred.emit("Nada para remover.")
            return False
        return self.removeTranscriptRanges(str(asset_id or ""), acolchoados)

    # ------------------------------------------------------------------
    # juntar (secao 10)
    # ------------------------------------------------------------------
    @Slot(result=bool)
    def joinSelected(self) -> bool:
        """Join real: so entre trechos do MESMO arquivo e continuos.

        Encostar dois clipes nao e juntar -- eles continuam dois clipes.
        """
        ids = sorted(
            self._selection.as_list(),
            key=lambda cid: _num((self._find_clip(cid) or {}).get("timelineStart")),
        )
        if len(ids) < 2:
            self.errorOccurred.emit("Selecione dois trechos vizinhos do mesmo arquivo.")
            return False
        return self._execute(JoinClipsCommand(clip_ids=tuple(ids)))

    # ------------------------------------------------------------------
    # copiar / colar / duplicar (secao 18)
    # ------------------------------------------------------------------
    @Slot(result=str)
    def nudgeUnavailableReason(self) -> str:
        if not self._project_id:return 'Abra um projeto para mover clipes.'
        ids=self._selection.as_list()
        if not ids:return 'Selecione um clipe na timeline.'
        try:
            from editor_core.selection_edit import expand_selection
            from editor_core.av_links import _editable
            project=self._pose_project;ids=expand_selection(project,ids)
            members=[c for c in project['clips'] if c['clipId'] in ids]
            _editable(self._suite,project,members)
            if any(c.get('compositionGroupIds') for c in members):
                from editor_core.projected_move import prepare_projected_move
                prepare_projected_move(self._suite,project,ids,ids[0])
        except Exception as exc:return str(getattr(exc,'message',None) or exc)
        return ''

    @Slot(int,result=bool)
    def nudgeSelectedFrames(self,frames: int) -> bool:
        if not frames or abs(frames)>1000:return False
        reason=self.nudgeUnavailableReason()
        if reason:self.errorOccurred.emit(reason);return False
        return self._execute(NudgeClipsCommand(clip_ids=self._selection.as_list(),
            delta=frames/self._fps,observed_revision=self._revision))

    @Slot(result=bool)
    def groupSelected(self) -> bool:
        return self._execute(GroupSelectionCommand(clip_ids=self._selection.as_list()))

    @Slot(result=bool)
    def ungroupSelected(self) -> bool:
        return self._execute(GroupSelectionCommand(clip_ids=self._selection.as_list(),
            ungroup=True, label='Desagrupar clipes'))

    @Slot(result=bool)
    def copySelected(self) -> bool:
        if self._selected_composition_id:
            try:
                from editor_core.composition_owner_edit import capture_owner
                with self._suite.lock:
                    project=self._suite._load_project(self._project_id)
                    if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                        raise ValueError('A timeline mudou. Atualize antes de copiar.')
                    snapshot=capture_owner(project,self._selected_composition_id)
                self._owner_clipboard=snapshot;self._clipboard=[];self._clipboard_compositions=[]
                self.clipboardChanged.emit()
                self.infoOccurred.emit('Composição inteira copiada, incluindo membros fora da janela.');return True
            except Exception as exc:
                self.errorOccurred.emit(str(exc)[:300]);return False
        if self._selection.is_empty:
            self.errorOccurred.emit("Nada selecionado.")
            return False
        try:
            from editor_core.group_composition import capture_copy_compositions
            from copy import deepcopy
            with self._suite.lock:
                project=self._suite._load_project(self._project_id)
                if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                    raise ValueError('A timeline mudou. Atualize antes de copiar.')
                raw={c['clipId']:c for c in project['clips']}
                snapshots=[deepcopy(raw[cid]) for cid in self._selection.as_list()]
                compositions=capture_copy_compositions(project,snapshots)
            self._clipboard=snapshots;self._clipboard_compositions=compositions;self._owner_clipboard=None
            self.clipboardChanged.emit()
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        has_context=any(g.get('_clipboardWindow',{}).get('support') or g.get('_clipboardWindow',{}).get('rootEnvelope')
                        for g in self._clipboard_compositions)
        suffix=' com contexto de transição.' if has_context else '.'
        self.infoOccurred.emit(f"{len(self._clipboard)} clipe(s) copiado(s)"+suffix)
        return True

    @Slot(float, result=bool)
    def pasteAt(self, at_seconds: float) -> bool:
        if self._owner_clipboard:
            return self._paste_owner(self._owner_clipboard,self._quantize(at_seconds))
        if not self._clipboard:
            self.errorOccurred.emit("Nada na area de transferencia.")
            return False
        destination=self._quantize(at_seconds)
        if self._clipboard_compositions:
            destination=max(0.0,_num(at_seconds))
            if self._frame_accuracy:destination=quantize_time(destination,self._fps)
        return self._execute(CopySourceClipsCommand(
            snapshots=self._clipboard, compositions=self._clipboard_compositions, at_seconds=destination,
            label="Colar clipes"), selection_after='new')

    @Slot(result=bool)
    def pasteAtPlayhead(self) -> bool:
        return self.pasteAt(self._playhead.time)

    @Slot(result=bool)
    def duplicateSelected(self) -> bool:
        """Copy the selection after its end, preserving relative offsets."""
        if self._selected_composition_id:
            try:
                from editor_core.composition_owner_edit import capture_owner
                from editor_core.group_composition import composition_context
                with self._suite.lock:
                    project=self._suite._load_project(self._project_id)
                    if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                        raise ValueError('A timeline mudou. Atualize antes de duplicar.')
                    snapshot=capture_owner(project,self._selected_composition_id)
                    _,parent=composition_context(snapshot['owner'],snapshot['members'])
                    snapshot['destinationPath']=snapshot.get('sourcePath',[])[:-1]
                    end=float(parent.get('timelineStart') or 0)+clip_output_duration(parent)
                    return self._paste_owner(snapshot,end,observed_revision=project['revision'])
            except Exception as exc:
                self.errorOccurred.emit(str(exc)[:300]);return False
        if self._selection.is_empty:
            self.errorOccurred.emit("Nada selecionado.")
            return False
        try:
            selected = set(self._selection.as_list())
            from editor_core.group_composition import capture_copy_compositions
            with self._suite.lock:
                project=self._suite._load_project(self._project_id)
                if project['revision']!=self._revision or project.get('activeSequenceId')!=self._active_sequence_id:
                    raise ValueError('A timeline mudou. Atualize antes de duplicar.')
                snapshots = [copy.deepcopy(c) for c in project['clips'] if c['clipId'] in selected]
                if not snapshots:return False
                compositions=capture_copy_compositions(project,snapshots)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        ends=[self._suite._clip_span(c)[1] for c in snapshots if not c.get('compositionGroupIds')]
        ends.extend(g['_clipboardWindow']['end'] for g in compositions)
        end = self._quantize(max(ends))
        if compositions:
            end=max(ends)
            if self._frame_accuracy:end=quantize_time(end,self._fps)
        return self._execute(CopySourceClipsCommand(
            snapshots=snapshots, compositions=compositions,
            at_seconds=end, label="Duplicar clipes"), selection_after='new')

    def _paste_owner(self,snapshot,at,*,observed_revision=None):
        command=PasteCompositionOwnerCommand(snapshot=snapshot,at_seconds=at,observed_revision=observed_revision)
        if not self._execute(command):return False
        self.selectComposition(command.created_group_id,reveal=False)
        if command.history_group:
            command.history_group['after']['selectionState']=get_history(self._suite).capture_selection(self._suite,self._project_id)
        return True

    # ------------------------------------------------------------------
    # desfazer / refazer (secao 16)
    # ------------------------------------------------------------------
    @Slot(result="QVariantMap")
    def undoLast(self) -> dict:
        if not self._project_id:
            return {}
        try:
            group = self._commands.undo(self._project_id)
            self._refresh_after_history('libraryChange' in group.get('before', {}), group['before'].get('selectionState'))
            return {"ok": True, "label": group["label"]}
        except Exception as exc:  # noqa: BLE001
            self.errorOccurred.emit(str(exc)[:300])
            return {}

    @Slot(result="QVariantMap")
    def redoLast(self) -> dict:
        if not self._project_id:
            return {}
        try:
            group = self._commands.redo(self._project_id)
            self._refresh_after_history('libraryChange' in group.get('after', {}), group['after'].get('selectionState'))
            return {"ok": True, "label": group["label"]}
        except Exception as exc:  # noqa: BLE001
            self.errorOccurred.emit(str(exc)[:300])
            return {}

    @Slot(result=bool)
    def canUndo(self) -> bool:
        if not self._project_id:
            return False
        try:
            return self._commands.can_undo(self._project_id)
        except Exception:  # noqa: BLE001
            return False

    def _refresh_after_history(self, library_only: bool, selection_state=None) -> None:
        self.historyRefreshStarted.emit(library_only)
        self.refresh()
        if not library_only and isinstance(selection_state, dict):
            project = self._suite.get_project(self._project_id)
            if selection_state.get('sequenceId') == project.get('activeSequenceId'):
                owner=selection_state.get('compositionGroupId')
                if owner in {g['groupId'] for g in self._composition_owners}:
                    self.selectComposition(owner,reveal=False)
                    self.historyRestored.emit();return
                self._selected_composition_id=''
                alive = {c['clipId'] for c in self._clips_do_projeto()}
                self._selection.set(self._av_selection_ids([cid for cid in selection_state.get('clipIds', []) if cid in alive]))
                self._emit_selection()
        self.historyRestored.emit()

    @Slot(result=bool)
    def canRedo(self) -> bool:
        if not self._project_id:
            return False
        try:
            return self._commands.can_redo(self._project_id)
        except Exception:  # noqa: BLE001
            return False

    @Slot(result="QVariantList")
    def historyStack(self) -> list:
        if not self._project_id:
            return []
        try:
            return self._commands.describe_stack(self._project_id)
        except Exception:  # noqa: BLE001
            return []

    # ------------------------------------------------------------------
    # Historico (item 294): a lista de acoes para o painel
    # ------------------------------------------------------------------
    def _refresh_history(self) -> None:
        """Recomputa a lista de estados que o painel de Historico mostra.

        O estado e lido do nucleo (TaskHistory); aqui so se guarda o cache
        que a Property QML entrega, para o binding nao recalcular a cada
        leitura.
        """
        if not self._project_id:
            self._history_items = []
            self._history_index = 0
            self._history_recovery = ''
        else:
            try:
                estado = self._commands.states(self._project_id)
            except Exception:  # noqa: BLE001 - a UI nao pode morrer por isso
                estado = {"entries": [], "index": 0}
            self._history_items = [dict(item) for item in estado.get("entries", [])]
            self._history_index = int(estado.get("index") or 0)
            self._history_recovery = str(estado.get('recoveryMessage') or '')
        self.historyChanged.emit()

    def _get_history_items(self) -> list:
        return getattr(self, "_history_items", [])

    def _get_history_index(self) -> int:
        return int(getattr(self, "_history_index", 0))

    historyItems = Property("QVariantList", _get_history_items, notify=historyChanged)
    historyIndex = Property(int, _get_history_index, notify=historyChanged)
    historyRecoveryMessage = Property(str,lambda self:getattr(self,'_history_recovery',''),notify=historyChanged)

    @Slot(int, result=bool)
    def jumpHistory(self, index: int) -> bool:
        """Item 294: clique num estado do painel -> desfaz/refaz ate ele."""
        if not self._project_id:
            return False
        library_only = self._commands.library_only_between(self._project_id, int(index))
        try:
            result = self._commands.jump_to(self._project_id, int(index))
        except Exception as exc:  # noqa: BLE001
            # A jump may have committed earlier steps before a later conflict.
            self._refresh_after_history(library_only, get_history(self._suite).restored_selection(self._project_id))
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self._refresh_after_history(library_only, result.get('selectionState'))
        return True

    # ------------------------------------------------------------------
    # mesa de audio (itens 58/59/60): ganho e pan por FAIXA
    # ------------------------------------------------------------------
    @Slot(str, float, result=bool)
    def setTrackVolume(self, track_id: str, volume: float) -> bool:
        """Fader da faixa. Arrastar e gesto continuo -> chave por faixa."""
        value = _num(volume, 1.0)
        if not 0.0 <= value <= 4.0:
            self.errorOccurred.emit("Ganho da faixa entre 0 e 4.")
            return False
        return self._set_track_fields(track_id,{'volume':value},'Ganho da faixa',coalesce=f'track-volume:{track_id}')

    def _set_track_fields(self,track_id,fields,label,*,coalesce=None):
        track=self._find_track(track_id)
        if track and track.get('compositionPath'):
            command=SetCompositionTrackFieldsCommand(path=track['compositionPath'],track_id=track['sourceTrackId'],
                context_token=track['compositionContextToken'],observed_revision=self._revision,
                sequence_id=self._active_sequence_id,fields=fields,label=label)
        else:command=SetTrackFieldsCommand(track_id=track_id,fields=fields,label=label)
        return self._execute(command,coalesce=coalesce)

    @Property('QVariantList', notify=timelineChanged)
    def mixBuses(self):
        return getattr(self, '_mix_buses', [])

    @Property('QVariantList', notify=timelineChanged)
    def mixTracks(self):
        from editor_core.submix import submix_do_track
        return [{**t,'mixDestination':submix_do_track(t,self.mixBuses)} for t in self._get_tracks()]

    @Slot(str,result='QVariantList')
    def visualParameterSpecs(self,kind):
        from editor_core.visual_controls import parameter_specs
        return parameter_specs(kind,int(self._settings.get('width') or 1920),int(self._settings.get('height') or 1080))

    @Slot(str,str,str,'QVariant',result=bool)
    def setClipVisual(self,clip_id,kind,key,value):
        from editor_core.visual_controls import update_visual
        clip=self._find_clip(clip_id)
        if clip is None or clip.get('track')!='video':
            self.errorOccurred.emit('Selecione um clipe de uma faixa de vídeo.');return False
        try:
            cfg=update_visual(kind,clip.get(kind),key,value,
                int(self._settings.get('width') or 1920),int(self._settings.get('height') or 1080))
        except (ValueError,TypeError,OverflowError) as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        return self._execute(SetClipFieldsCommand(clip_id=clip_id,fields={kind:cfg},label='Ajustar máscara/chave'),
            coalesce=f'visual:{clip_id}:{kind}:{key}' if isinstance(value,(int,float)) and not isinstance(value,bool) else None)

    @Slot(str,str,result=bool)
    def clearClipVisual(self,clip_id,kind):
        if kind not in ('mask','chromaKey','visualTransform'):
            self.errorOccurred.emit('Controle visual inválido.');return False
        return self._execute(SetClipFieldsCommand(clip_id=clip_id,
            fields={dict(mask='clearMask',chromaKey='clearChromaKey',visualTransform='clearVisualTransform')[kind]:True},label='Remover máscara/chave'))

    @Slot(str,result='QVariantList')
    def matteSources(self,target):
        return [dict(trackId='',name='Sem matte')]+[
            dict(trackId=t['trackId'],name=t['name']) for t in self._tracks if t['kind']=='video' and t['trackId']!=target]

    @Slot(str,str,str,bool,bool,result=bool)
    def setTrackMatte(self,target,source,mode,invert,show_source):
        if mode not in ('alpha','luma'):
            self.errorOccurred.emit('Matte deve ser Alfa ou Luma.');return False
        fields={'trackMatte':dict(sourceTrackId=source,mode=mode,invert=invert,showSource=show_source)} if source else {'clearTrackMatte':True}
        return self._execute(SetTrackFieldsCommand(track_id=target,fields=fields,label='Track matte'))

    @Slot(str, str, result=bool)
    def createMixBus(self, name, kind):
        if not name.strip():
            self.errorOccurred.emit('Dê um nome ao bus.');return False
        return self._execute(AudioMixCommand(operation='create',target='bus_'+uuid.uuid4().hex[:12],
            changes=dict(name=name.strip(),kind=kind),label='Criar bus'))

    @Slot(str, result=bool)
    def removeMixBus(self, bus_id):
        return self._execute(AudioMixCommand(operation='remove',target=bus_id,label='Remover bus'))

    @Slot(str, str, 'QVariant', result=bool)
    def setMixBus(self, bus_id, key, value):
        if bus_id == 'master' and key == 'solo':
            self.errorOccurred.emit('Use Solo nos buses de entrada; o Master é a saída final.');return False
        if key not in ('name','volume','pan','muted','solo','output'):
            self.errorOccurred.emit('Campo de bus inválido.');return False
        return self._execute(AudioMixCommand(target=bus_id,changes={key:value},label='Ajustar bus'),
            coalesce=f'mix:{bus_id}:{key}' if key in ('volume','pan') else None)

    @Slot(str, str, result=bool)
    def routeMixTrack(self, track_id, bus_id):
        return self._execute(AudioMixCommand(operation='route',target=track_id,
            changes={'submixId':bus_id},label='Rotear faixa'))

    def _bus_effects(self, bus_id):
        bus = next((b for b in self.mixBuses if b['id']==bus_id), None)
        if bus is None:raise ValueError('Bus não encontrado.')
        return editable_effects(bus.get('effects') or [], 'bus:'+bus_id)

    def _change_bus_effects(self,bus_id,change,coalesce=None):
        try:
            entries=self._bus_effects(bus_id);change(entries)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300]);return False
        return self._execute(AudioMixCommand(target=bus_id,changes={'effects':entries},
            label='Efeitos do bus'),coalesce=coalesce)

    @Slot(str,str,result=bool)
    def addMixEffect(self,bus_id,kind):
        def add(entries):
            if kind not in REGISTRO_AUDIO or len(entries)>=MAX_AUDIO_EFFECTS:
                raise ValueError('Efeito inválido ou limite de efeitos atingido.')
            entries.append(dict(id=uuid.uuid4().hex[:12],type=kind,enabled=True,
                                params=normalize_audio_values(kind,{})))
        return self._change_bus_effects(bus_id,add)

    @Slot(str,str,str,'QVariant',result=bool)
    def editMixEffect(self,bus_id,effect_id,key,value):
        def change(entries):
            index=next((i for i,e in enumerate(entries) if e['id']==effect_id),None)
            if index is None:raise ValueError('Efeito do bus não encontrado.')
            if key=='remove':entries.pop(index)
            elif key=='enabled':entries[index]['enabled']=bool(value)
            elif key=='move':
                target=index+int(value)
                if not 0<=target<len(entries):raise ValueError('Ordem de efeito inválida.')
                entries[index],entries[target]=entries[target],entries[index]
            else:
                spec=next(s for s in audio_effect_specs() if s['id']==entries[index]['type'])
                if key not in {p['key'] for p in spec['params']}:raise ValueError('Parâmetro de áudio inválido.')
                entries[index]['params']=normalize_audio_values(entries[index]['type'],
                    {**entries[index].get('params',{}),key:value})
        coalesce=f'mix-fx:{bus_id}:{effect_id}:{key}' if key not in ('remove','enabled','move') else None
        return self._change_bus_effects(bus_id,change,coalesce)

    @Slot(str, float, result=bool)
    def setTrackPan(self, track_id: str, pan: float) -> bool:
        """-1 = todo a esquerda, 0 = centro, +1 = todo a direita."""
        value = _num(pan, 0.0)
        if not -1.0 <= value <= 1.0:
            self.errorOccurred.emit("Pan entre -1 e 1.")
            return False
        return self._set_track_fields(track_id,{'pan':value},'Pan da faixa',coalesce=f'track-pan:{track_id}')

    @Slot(str, str, result=bool)
    def setTrackBlendMode(self, track_id: str, mode: str) -> bool:
        """Itens 42/74: modo de mescla da faixa. Desconhecido vira `normal`."""
        return self._set_track_fields(track_id,{'blendMode':normalize_blend_mode(mode)},'Modo de mescla')

    def _get_ripple_trim_enabled(self) -> bool:
        return self._ripple_trim_enabled

    def _set_ripple_trim_enabled(self, value: bool) -> None:
        if self._ripple_trim_enabled != bool(value):
            self._ripple_trim_enabled = bool(value)
            self.trimModeChanged.emit()

    rippleTrimEnabled = Property(bool, _get_ripple_trim_enabled, _set_ripple_trim_enabled,
                                 notify=trimModeChanged)

    @Slot(str, result=bool)
    def toggleTrackLocked(self, track_id: str) -> bool:
        track = self._find_track(track_id)
        if track is None:
            self.errorOccurred.emit("Faixa nao encontrada.")
            return False
        if track.get("inheritedLocked"):
            self.errorOccurred.emit("A composição pai está travada.")
            return False
        return self._set_track_fields(track_id, {"locked": not bool(track.get("locked", False))}, "Trava da faixa")

    @Slot(str, result=bool)
    def toggleTrackSyncLock(self, track_id: str) -> bool:
        track = self._find_track(track_id)
        if track is None:
            self.errorOccurred.emit("Faixa nao encontrada.")
            return False
        return self._set_track_fields(track_id,{'syncLock':not bool(track.get('syncLock',False))},'Sync Lock da faixa')

    @Slot(str, result=bool)
    def toggleTrackMuted(self, track_id: str) -> bool:
        track = self._find_track(track_id)
        if track is None:
            self.errorOccurred.emit("Faixa nao encontrada.")
            return False
        return self._set_track_fields(track_id,{'muted':not bool(track.get('muted',False))},'Mudo da faixa')

    @Slot(str, result=bool)
    def toggleTrackSolo(self, track_id: str) -> bool:
        """Solo: so as faixas em solo soam; se nenhuma, todas soam."""
        track = self._find_track(track_id)
        if track is None:
            self.errorOccurred.emit("Faixa nao encontrada.")
            return False
        return self._set_track_fields(track_id,{'solo':not bool(track.get('solo',False))},'Solo da faixa')

    # ------------------------------------------------------------------
    # propriedades do clipe
    # ------------------------------------------------------------------
    @Slot(str, str, result=bool)
    def setClipText(self, clip_id: str, text: str) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None or clip.get("track") not in {"text", "caption"}:
            self.errorOccurred.emit("Selecione um cartão de texto ou uma legenda.")
            return False
        value = str(text or "").strip()
        if not value or len(value) > 2000:
            self.errorOccurred.emit("Informe um texto entre 1 e 2000 caracteres.")
            return False
        if value == str(clip.get("text") or ""):
            return True
        return self._execute(SetClipFieldsCommand(
            clip_id=clip_id, fields={"text": value}, label="Editar texto do clipe"))

    @Slot(str, int, result=bool)
    def setClipAudioStream(self, clip_id: str, ordinal: int) -> bool:
        return self._execute(SetClipFieldsCommand(
            clip_id=clip_id, fields={"audioStream": ordinal}, label="Faixa de áudio do clipe"))

    def _get_audio_streams_loading(self) -> bool:
        return self._audio_streams_loading

    audioStreamsLoading = Property(bool, _get_audio_streams_loading, notify=audioStreamsLoadingChanged)

    @Slot(str, result=bool)
    def loadClipAudioStreams(self, clip_id: str) -> bool:
        if not self._project_id or self._audio_streams_loading:
            return False
        project_id = self._project_id
        try:
            project = self._suite.get_project(project_id)
            clip = next(c for c in project.get("clips", []) if c.get("clipId") == clip_id)
            asset_id = str(clip["assetId"])
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self._audio_streams_loading = True
        self.audioStreamsLoadingChanged.emit()

        def work() -> None:
            error = ""
            try:
                self._suite.refresh_audio_streams(project_id, asset_id)
            except Exception as exc:
                error = str(exc)[:300]
            try:
                self._audioStreamsLoaded.emit(project_id, error)
            except RuntimeError:
                pass  # A janela foi fechada enquanto o FFprobe trabalhava.

        threading.Thread(target=work, name="audio-stream-probe", daemon=True).start()
        return True

    @Slot(str, str)
    def _finish_audio_streams(self, project_id: str, error: str) -> None:
        self._audio_streams_loading = False
        self.audioStreamsLoadingChanged.emit()
        if project_id == self._project_id:
            if error:
                self.errorOccurred.emit(error)
            else:
                self.refresh()

    @Slot(str, float, result=bool)
    def setClipVolume(self, clip_id: str, volume: float) -> bool:
        """`Inspector.qml` e `Timeline.qml` chamam no `onMoved` do slider, ou
        seja a cada passo do arrasto -- dai a chave de gesto."""
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"volume": max(0.0, min(4.0, _num(volume, 1.0)))},
                label="Volume do clipe",
            ),
            coalesce=f"volume:{clip_id}",
        )

    @Slot(str, float, result=bool)
    def setClipSpeed(self, clip_id: str, speed: float) -> bool:
        try:
            value = float(speed)
        except (TypeError, ValueError):
            self.errorOccurred.emit("Velocidade invalida.")
            return False
        if not 0.1 <= value <= 16.0:
            self.errorOccurred.emit("Velocidade entre 0.10 e 16.")
            return False
        # Acao DISCRETA: sem chave de gesto, de proposito.
        return self._execute(
            SetClipFieldsCommand(clip_id=clip_id, fields={"speed": value}, label="Velocidade do clipe")
        )

    @Slot(str, result=bool)
    def toggleClipMuted(self, clip_id: str) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id, fields={"muted": not clip["muted"]}, label="Mudo do clipe"
            )
        )

    @Slot(str, bool, result=bool)
    def setAudioLinked(self, clip_id: str, linked: bool) -> bool:
        """LINKED/UNLINKED explicito (secao 22)."""
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"audioLinked": bool(linked)},
                label="Vincular audio" if linked else "Desvincular audio",
            )
        )

    @Slot(str, result=bool)
    def toggleAudioLinked(self, clip_id: str) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        return self.setAudioLinked(clip_id, not clip["audioLinked"])

    @Slot(str, result=bool)
    def unlinkSourceAV(self, clip_id: str) -> bool:
        return self._execute(UnlinkSourceAVCommand(clip_id=clip_id))

    @Slot(str, result=bool)
    def toggleClipLock(self, clip_id: str) -> bool:
        """Cadeado do Inspector: trava/destrava o clipe.

        Acao discreta (como a velocidade): cada clique e um passo proprio no
        desfazer, sem chave de gesto. Travar nunca e recusado pelo core —
        `locked` e o unico campo que pode mudar num clipe travado.
        """
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id, fields={"locked": not clip["locked"]}, label="Trava do clipe"
            )
        )

    # ------------------------------------------------------------------
    # graficos responsivos (item 32)
    # ------------------------------------------------------------------
    def _get_aspect_ratio(self) -> str:
        ajustes = self._settings or {}
        return aspect_of(ajustes.get("width"), ajustes.get("height"))

    def _get_aspect_presets(self) -> list:
        """`[{id, label, width, height}]` para o ComboBox."""
        return [
            {
                "id": chave,
                "label": ASPECT_PRESETS[chave][2],
                "width": ASPECT_PRESETS[chave][0],
                "height": ASPECT_PRESETS[chave][1],
            }
            for chave in ASPECT_PRESET_IDS
        ]

    aspectRatio = Property(str, _get_aspect_ratio, notify=timelineChanged)
    aspectPresets = Property(
        "QVariantList", _get_aspect_presets, notify=timelineChanged
    )

    @Slot(str, result=bool)
    def setAspectRatio(self, preset: str) -> bool:
        """Troca a proporcao e reenquadra as sobreposicoes num so passo."""
        chave = normalize_aspect(preset)
        if not chave:
            self.errorOccurred.emit(
                "Proporcao invalida (16:9, 9:16, 1:1 ou 4:5)."
            )
            return False
        return self._execute(
            SetAspectRatioCommand(
                preset=chave,
                label=f"Proporcao {chave}",
            )
        )

    # ------------------------------------------------------------------
    # alinhar / distribuir (item 31)
    # ------------------------------------------------------------------
    @Slot(str, str, result=bool)
    def alignSelection(self, axis: str, mode: str) -> bool:
        """Alinha (`start`/`center`/`end`) ou distribui a selecao.

        `axis`: horizontal (overlayX) ou vertical (overlayY). Aplica aos
        clipes selecionados; com um so clipe, alinha ao quadro.
        """
        eixo = str(axis or "").strip().lower()
        # A UI fala a lingua do Premiere (left/top); o nucleo guarda a forma
        # neutra (start/end). Os sinonimos valem os dois.
        modo = _ALINHAR_SINONIMOS.get(str(mode or "").strip().lower(),
                                     str(mode or "").strip().lower())
        if eixo not in {"horizontal", "vertical"}:
            self.errorOccurred.emit("Eixo invalido (horizontal/vertical).")
            return False
        if modo not in {"start", "center", "end", "distribute"}:
            self.errorOccurred.emit("Modo invalido.")
            return False
        ids = list(self._selection.ids)
        if not ids:
            self.errorOccurred.emit("Selecione os clipes na timeline.")
            return False
        rotulos = {"start": "Esquerda/Topo", "center": "Centro",
                   "end": "Direita/Base", "distribute": "Distribuir"}
        return self._execute(
            AlignClipsCommand(
                clip_ids=ids,
                axis=eixo,
                at_seconds=self._playhead.time,
                observed_revision=self._revision,
                mode=modo,
                label=f"{rotulos.get(modo, 'Alinhar')} ({eixo})",
            )
        )

    # ------------------------------------------------------------------
    # pilha de efeitos (itens 77/79)
    # ------------------------------------------------------------------
    @staticmethod
    def _efeitos_do_clipe(clip: Optional[dict]) -> List[dict]:
        brutos = (clip or {}).get("effects") or []
        return editable_effects(brutos, (clip or {}).get("clipId", "clip"))

    @Slot(str, result="QVariantList")
    def effectStack(self, clip_id: str) -> list:
        """A pilha do clipe para a UI, na ordem de aplicacao."""
        return self._efeitos_do_clipe(self._find_clip(clip_id))

    @Slot(str, str, float, result=bool)
    def addEffect(self, clip_id: str, kind: str, value: float = 0.0) -> bool:
        """Acrescenta no TOPO da pilha (o ultimo da lista e o mais ao topo).

        Item 43: aceita os seis efeitos legados E os 49 do registro. Tipo
        desconhecido e RECUSADO com mensagem -- antes qualquer string era
        gravada e o render a descartava calada, entao o usuario adicionava um
        efeito e nao acontecia nada, sem explicacao.
        """
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        tipo = str(kind or "").strip().lower()
        if tipo not in EFFECT_RANGES and tipo not in REGISTRO_EFEITOS:
            self.errorOccurred.emit(f"Efeito desconhecido: {kind}")
            return False
        efeitos = self._efeitos_do_clipe(clip)
        if len(efeitos) >= MAX_EFFECTS:
            self.errorOccurred.emit(f"Limite de {MAX_EFFECTS} efeitos por clipe.")
            return False
        # Item 43: efeito ESTRUTURAL muda a contagem/ordem de quadros, entao
        # nada pode entrar DEPOIS dele -- o efeito de cima passaria a valer
        # para outro video. Como o novo entra no TOPO, basta olhar o topo
        # atual. O `normalize_stack` do registro ja recusa isso; o caminho do
        # clipe nao passa por ele, entao a guarda mora aqui.
        if efeitos:
            topo = REGISTRO_EFEITOS.get(str(efeitos[-1].get("type") or ""))
            if topo is not None and topo.estrutural:
                self.errorOccurred.emit(
                    f"'{topo.label}' muda a contagem de quadros: tem de ser o "
                    "ultimo efeito da pilha."
                )
                return False
        entrada: Dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "type": tipo,
            "enabled": True,
        }
        # Efeito do registro tem parametros proprios; o legado tem um valor so.
        if tipo in REGISTRO_EFEITOS and tipo not in EFFECT_RANGES:
            entrada["params"] = normalize_effect_values(tipo, None)
        else:
            entrada["value"] = float(value)
        efeitos.append(entrada)
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"effects": efeitos},
                label="Adicionar efeito",
            )
        )

    @Slot(str, str, str, float, result=bool)
    def setEffectParam(self, clip_id: str, effect_id: str, chave: str, valor: float) -> bool:
        """Um parametro nomeado do efeito do registro (slider arrastado)."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        efeitos = self._efeitos_do_clipe(clip)
        alvo = next((e for e in efeitos if str(e.get("id")) == effect_id), None)
        if alvo is None:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        tipo = str(alvo.get("type") or "")
        if tipo not in REGISTRO_EFEITOS:
            self.errorOccurred.emit("Este efeito tem um valor so, nao parametros.")
            return False
        parametros = normalize_effect_values(
            tipo, {**(alvo.get("params") or {}), str(chave or ""): valor}
        )
        alvo["params"] = parametros
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"effects": efeitos},
                label="Valor do efeito",
            ),
            coalesce=f"effect:{clip_id}:{effect_id}:{chave}",
        )

    @Slot(str, str, float, result=bool)
    def setEffectValue(self, clip_id: str, effect_id: str, value: float) -> bool:
        """Slider do efeito: gesto continuo -> um passo no desfazer."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        efeitos = self._efeitos_do_clipe(clip)
        for efeito in efeitos:
            if str(efeito.get("id")) == effect_id:
                efeito["value"] = float(value)
                break
        else:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"effects": efeitos},
                label="Valor do efeito",
            ),
            coalesce=f"effect:{clip_id}:{effect_id}",
        )

    @Slot(str, str, bool, result=bool)
    def setEffectEnabled(self, clip_id: str, effect_id: str, enabled: bool) -> bool:
        """Ligar/desligar NAO remove: o valor fica guardado."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        efeitos = self._efeitos_do_clipe(clip)
        for efeito in efeitos:
            if str(efeito.get("id")) == effect_id:
                efeito["enabled"] = bool(enabled)
                break
        else:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"effects": efeitos},
                label="Ligar efeito" if enabled else "Desligar efeito",
            )
        )

    @Slot(str, str, result=bool)
    def removeEffect(self, clip_id: str, effect_id: str) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        efeitos = [
            e
            for e in self._efeitos_do_clipe(clip)
            if str(e.get("id")) != effect_id
        ]
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id, fields={"effects": efeitos}, label="Remover efeito"
            )
        )

    @Slot(str, str, int, result=bool)
    def moveEffect(self, clip_id: str, effect_id: str, delta: int) -> bool:
        """Reordena a pilha: -1 sobe, +1 desce (a ordem muda o resultado)."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        efeitos = self._efeitos_do_clipe(clip)
        atual = next(
            (i for i, e in enumerate(efeitos)
             if str(e.get("id")) == effect_id),
            -1,
        )
        if atual < 0:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        destino = atual + int(delta)
        if destino < 0 or destino >= len(efeitos):
            return False  # ja esta na ponta: nao e erro, nao ha o que mover
        efeitos.insert(destino, efeitos.pop(atual))
        if not self._validar_ordem_efeitos(efeitos):
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id, fields={"effects": efeitos}, label="Reordenar efeito"
            )
        )

    # ------------------------------------------------------------------
    # pilha composta: mestre (asset) + trilha (itens 15/78/80)
    # ------------------------------------------------------------------
    # O clipe continua com os slots proprios acima (testados, em uso). O
    # mestre e a trilha entram por estes slots GENERICOS com `escopo`:
    # "master" (ref = assetId, vale para todas as instancias) ou "track"
    # (ref = trackId, vale para a faixa inteira). Mesma validacao do clipe
    # (tipo conhecido, teto, estrutural por ultimo) e mesmo formato de
    # pilha (id/enabled/ordem) — o render empilha mestre+clipe+trilha.
    ESCOPOS_PILHA = ("master", "track", "composition")

    def _pilha_ler(self, escopo: str, ref: str) -> List[dict]:
        if escopo == "master":
            brutos = (self._assets.get(str(ref or ""), {}) or {}).get("masterEffects") or []
        elif escopo == "track":
            faixa = self._find_track(str(ref or ""))
            brutos = (faixa or {}).get("effects") or []
        elif escopo == "composition":
            owner=next((g for g in self._composition_owners if g['groupId']==str(ref)),{})
            brutos=owner.get('effects') or []
        else:
            return []
        return editable_effects(brutos, f"{escopo}:{ref}")

    def _validar_ordem_efeitos(self, efeitos: List[dict]) -> bool:
        try:
            validate_effect_order(efeitos)
            return True
        except ValueError as exc:
            self.errorOccurred.emit(str(exc))
            return False

    def _pilha_gravar(
        self, escopo: str, ref: str, efeitos: List[dict], label: str, coalesce: Optional[str] = None
    ) -> bool:
        if not self._validar_ordem_efeitos(efeitos):
            return False
        if escopo == "master":
            return self._execute(
                SetMasterEffectsCommand(asset_id=str(ref or ""), effects=efeitos, label=label),
                coalesce=coalesce,
            )
        if escopo == "track":
            if self._find_track(str(ref or "")) is None:
                self.errorOccurred.emit("Trilha nao encontrada.")
                return False
            return self._execute(
                SetTrackFieldsCommand(track_id=str(ref or ""), fields={"effects": efeitos}),
                coalesce=coalesce,
            )
        if escopo == "composition":
            return self._execute(SetCompositionGroupFieldsCommand(group_id=ref,
                                 fields={"effects": efeitos},
                                 label=label.replace("trilha", "composicao").replace("mestre", "composicao")),
                                 coalesce=coalesce)
        self.errorOccurred.emit(f"Escopo desconhecido: {escopo}")
        return False

    def _pilha_validar_tipo(self, kind: str) -> str:
        tipo = str(kind or "").strip().lower()
        if tipo not in EFFECT_RANGES and tipo not in REGISTRO_EFEITOS:
            self.errorOccurred.emit(f"Efeito desconhecido: {kind}")
            return ""
        return tipo

    def _pilha_guarda_topo(self, efeitos: List[dict]) -> bool:
        """Nada entra depois de efeito estrutural (mesma regra do clipe)."""
        if not efeitos:
            return True
        topo = REGISTRO_EFEITOS.get(str(efeitos[-1].get("type") or ""))
        if topo is not None and topo.estrutural:
            self.errorOccurred.emit(
                f"'{topo.label}' muda a contagem de quadros: tem de ser o "
                "ultimo efeito da pilha."
            )
            return False
        return True

    @Slot(str, str, result="QVariantList")
    def stackFor(self, escopo: str, ref: str) -> list:
        """A pilha do mestre ou da trilha para a UI, na ordem de aplicacao."""
        return self._pilha_ler(escopo, ref)

    @Slot(str, str, str, float, result=bool)
    def addStackEffect(self, escopo: str, ref: str, kind: str, value: float = 0.0) -> bool:
        """Acrescenta no TOPO da pilha do mestre ou da trilha."""
        tipo = self._pilha_validar_tipo(kind)
        if not tipo:
            return False
        efeitos = self._pilha_ler(escopo, ref)
        if escopo not in self.ESCOPOS_PILHA:
            self.errorOccurred.emit(f"Escopo desconhecido: {escopo}")
            return False
        if len(efeitos) >= MAX_EFFECTS:
            self.errorOccurred.emit(f"Limite de {MAX_EFFECTS} efeitos por pilha.")
            return False
        if not self._pilha_guarda_topo(efeitos):
            return False
        entrada: Dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "type": tipo,
            "enabled": True,
        }
        if tipo in REGISTRO_EFEITOS and tipo not in EFFECT_RANGES:
            entrada["params"] = normalize_effect_values(tipo, None)
        else:
            entrada["value"] = float(value)
        efeitos.append(entrada)
        rotulo = "Adicionar efeito ao mestre" if escopo == "master" else "Adicionar efeito a trilha"
        return self._pilha_gravar(escopo, ref, efeitos, rotulo)

    @Slot(str, str, str, str, float, result=bool)
    def setStackEffectParam(
        self, escopo: str, ref: str, effect_id: str, chave: str, valor: float
    ) -> bool:
        """Um parametro nomeado do efeito do registro (slider arrastado)."""
        efeitos = self._pilha_ler(escopo, ref)
        alvo = next((e for e in efeitos if str(e.get("id")) == effect_id), None)
        if alvo is None:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        tipo = str(alvo.get("type") or "")
        if tipo not in REGISTRO_EFEITOS:
            self.errorOccurred.emit("Este efeito tem um valor so, nao parametros.")
            return False
        alvo["params"] = normalize_effect_values(
            tipo, {**(alvo.get("params") or {}), str(chave or ""): valor}
        )
        rotulo = "Valor do efeito do mestre" if escopo == "master" else "Valor do efeito da trilha"
        return self._pilha_gravar(
            escopo, ref, efeitos, rotulo, coalesce=f"stack:{escopo}:{ref}:{effect_id}:{chave}"
        )

    @Slot(str, str, str, float, result=bool)
    def setStackEffectValue(self, escopo: str, ref: str, effect_id: str, value: float) -> bool:
        """Slider do efeito legado: gesto continuo -> um passo no desfazer."""
        efeitos = self._pilha_ler(escopo, ref)
        for efeito in efeitos:
            if str(efeito.get("id")) == effect_id:
                efeito["value"] = float(value)
                break
        else:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        rotulo = "Valor do efeito do mestre" if escopo == "master" else "Valor do efeito da trilha"
        return self._pilha_gravar(
            escopo, ref, efeitos, rotulo, coalesce=f"stack:{escopo}:{ref}:{effect_id}"
        )

    @Slot(str, str, str, bool, result=bool)
    def setStackEffectEnabled(
        self, escopo: str, ref: str, effect_id: str, enabled: bool
    ) -> bool:
        """Ligar/desligar NAO remove: o valor fica guardado."""
        efeitos = self._pilha_ler(escopo, ref)
        for efeito in efeitos:
            if str(efeito.get("id")) == effect_id:
                efeito["enabled"] = bool(enabled)
                break
        else:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        if enabled:
            rotulo = "Ligar efeito do mestre" if escopo == "master" else "Ligar efeito da trilha"
        else:
            rotulo = "Desligar efeito do mestre" if escopo == "master" else "Desligar efeito da trilha"
        return self._pilha_gravar(escopo, ref, efeitos, rotulo)

    @Slot(str, str, str, result=bool)
    def removeStackEffect(self, escopo: str, ref: str, effect_id: str) -> bool:
        efeitos = [
            e
            for e in self._pilha_ler(escopo, ref)
            if str(e.get("id")) != effect_id
        ]
        rotulo = "Remover efeito do mestre" if escopo == "master" else "Remover efeito da trilha"
        return self._pilha_gravar(escopo, ref, efeitos, rotulo)

    @Slot(str, str, str, int, result=bool)
    def moveStackEffect(self, escopo: str, ref: str, effect_id: str, delta: int) -> bool:
        """Reordena a pilha: -1 sobe, +1 desce (a ordem muda o resultado)."""
        efeitos = self._pilha_ler(escopo, ref)
        atual = next(
            (i for i, e in enumerate(efeitos) if str(e.get("id")) == effect_id),
            -1,
        )
        if atual < 0:
            self.errorOccurred.emit("Efeito nao encontrado.")
            return False
        destino = atual + int(delta)
        if destino < 0 or destino >= len(efeitos):
            return False  # ja esta na ponta: nao e erro, nao ha o que mover
        efeitos.insert(destino, efeitos.pop(atual))
        rotulo = "Reordenar efeito do mestre" if escopo == "master" else "Reordenar efeito da trilha"
        return self._pilha_gravar(escopo, ref, efeitos, rotulo)

    # ------------------------------------------------------------------
    # audio: catalogo e cadeia do clipe (item 61)
    # ------------------------------------------------------------------
    @staticmethod
    def _audio_do_clipe(clip: Optional[dict]) -> List[dict]:
        brutos = (clip or {}).get("audioEffects") or []
        return editable_effects(brutos, "audio:" + str((clip or {}).get("clipId", "clip")))

    @Property(int, constant=True)
    def audioEffectLimit(self) -> int:
        return MAX_AUDIO_EFFECTS

    @Slot(str, result=bool)
    def clipHasAudio(self, clip_id: str) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None:
            return False
        if clip.get("sequenceId"):
            return True
        asset = self._assets.get(clip.get("assetId"), {})
        return bool(asset.get("kind") == "audio" or asset.get("hasAudio"))

    def _get_audio_catalog(self) -> List[dict]:
        return audio_effect_specs()

    audioEffectCatalog = Property(
        "QVariantList", _get_audio_catalog, notify=timelineChanged
    )

    def _get_audio_categories(self) -> List[dict]:
        # LISTA, nao dict: a armadilha ja foi paga duas vezes neste projeto --
        # um dict entregue a `QVariantList` nao da erro visivel, o QML recebe
        # lista vazia e a arvore de categorias fica sem nada.
        return audio_category_specs()

    audioEffectCategories = Property(
        "QVariantList", _get_audio_categories, notify=timelineChanged
    )

    @Slot(str, result="QVariantList")
    def audioEffectStack(self, clip_id: str) -> list:
        """A cadeia de audio do clipe, na ordem em que o render a executa."""
        return self._audio_do_clipe(self._find_clip(clip_id))

    @Slot(str, str, result=bool)
    def addAudioEffect(self, clip_id: str, effect_id: str) -> bool:
        """Acrescenta no FIM da cadeia e devolve um `id` para os controles.

        Tipo desconhecido e RECUSADO com mensagem: gravar qualquer string e
        deixar o render descartar calado faria o usuario clicar e nao
        acontecer nada, sem explicacao.
        """
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if not self.clipHasAudio(clip_id):
            self.errorOccurred.emit("Este clipe não contém áudio para receber o efeito.")
            return False
        tipo = str(effect_id or "").strip().lower()
        if tipo not in REGISTRO_AUDIO:
            self.errorOccurred.emit(f"Efeito de audio desconhecido: {effect_id}")
            return False
        cadeia = self._audio_do_clipe(clip)
        if len(cadeia) >= MAX_AUDIO_EFFECTS:
            self.errorOccurred.emit(
                f"Limite de {MAX_AUDIO_EFFECTS} efeitos de audio por clipe."
            )
            return False
        try:
            padroes = normalize_audio_values(tipo, {})
        except ValueError as exc:
            self.errorOccurred.emit(str(exc))
            return False
        novo = {
            "type": tipo,
            "params": padroes,
            "enabled": True,
            "id": f"{tipo}_{len(cadeia) + 1}_{uuid.uuid4().hex[:6]}",
        }
        cadeia.append(novo)
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"audioEffects": cadeia},
                label=f"Adicionar {REGISTRO_AUDIO[tipo].label}",
            )
        )

    @Slot(str, str, str, float, result=bool)
    def setAudioEffectParam(
        self, clip_id: str, effect_id: str, chave: str, valor: float
    ) -> bool:
        """Um parametro da cadeia (slider arrastado). Um passo no desfazer.

        O `@Slot` declara os QUATRO parametros: com tres, o Qt engolia a chave
        e o slot estourava TypeError dentro do PySide6 -- o slider andava e
        nada acontecia, sem mensagem na tela. Quem pegou foi
        `tools/varre_slots.py`, o mesmo detector do item 76.
        """
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        cadeia = self._audio_do_clipe(clip)
        alvo = next((e for e in cadeia if str(e.get("id")) == effect_id), None)
        if alvo is None:
            self.errorOccurred.emit("Efeito de audio nao encontrado.")
            return False
        tipo = str(alvo.get("type") or "")
        if tipo not in REGISTRO_AUDIO:
            self.errorOccurred.emit("Efeito de audio desconhecido na cadeia.")
            return False
        parametros = normalize_audio_values(
            tipo, {**(alvo.get("params") or {}), str(chave or ""): valor}
        )
        alvo["params"] = parametros
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"audioEffects": cadeia},
                label="Ajustar efeito de audio",
            ),
            coalesce=f"audio:{clip_id}:{effect_id}:{chave}",
        )

    @Slot(str, str, bool, result=bool)
    def setAudioEffectEnabled(self, clip_id: str, effect_id: str, ligado: bool) -> bool:
        """Desligar NAO e remover: o valor fica e o usuario religa."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        cadeia = self._audio_do_clipe(clip)
        alvo = next((e for e in cadeia if str(e.get("id")) == effect_id), None)
        if alvo is None:
            self.errorOccurred.emit("Efeito de audio nao encontrado.")
            return False
        alvo["enabled"] = bool(ligado)
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"audioEffects": cadeia},
                label="Ligar/desligar efeito de audio",
            )
        )

    @Slot(str, str, int, result=bool)
    def moveAudioEffect(self, clip_id: str, effect_id: str, delta: int) -> bool:
        """Reordena a cadeia: a ordem muda o resultado (limitador por ultimo)."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        cadeia = self._audio_do_clipe(clip)
        atual = next(
            (i for i, e in enumerate(cadeia) if str(e.get("id")) == effect_id), -1
        )
        if atual < 0:
            self.errorOccurred.emit("Efeito de audio nao encontrado.")
            return False
        destino = max(0, min(len(cadeia) - 1, atual + int(delta)))
        if destino == atual:
            return False  # ja esta na ponta: nao e erro, nao ha o que mover
        cadeia.insert(destino, cadeia.pop(atual))
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"audioEffects": cadeia},
                label="Reordenar efeito de audio",
            )
        )

    @Slot(str, str, result=bool)
    def removeAudioEffect(self, clip_id: str, effect_id: str) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        cadeia = [
            e
            for e in self._audio_do_clipe(clip)
            if str(e.get("id")) != effect_id
        ]
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"audioEffects": cadeia},
                label="Remover efeito de audio",
            )
        )

    @Slot(str, result=bool)
    def clearAudioEffects(self, clip_id: str) -> bool:
        if self._find_clip(clip_id) is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"audioEffects": []},
                label="Limpar efeitos de audio",
            )
        )

    @Slot(str, result="QVariantMap")
    def overlayFields(self, clip_id: str) -> dict:
        """Campos de overlay do clipe + faixas/animacoes para o painel."""
        clip = self._find_clip(clip_id)
        return {
            "fields": [
                {
                    "key": key,
                    "min": OVERLAY_RANGES[key][0],
                    "max": OVERLAY_RANGES[key][1],
                    "default": OVERLAY_DEFAULTS[key],
                }
                for key in (
                    "overlayX",
                    "overlayY",
                    "overlayScale",
                    "overlayOpacity",
                    "overlayRotation",
                )
            ],
            "animations": list(OVERLAY_ANIMATIONS),
            "clip": {k: v for k, v in (clip or {}).items() if k.startswith("overlay")},
        }

    @Slot(str, str, float, result=bool)
    def setOverlayField(self, clip_id: str, key: str, value: float) -> bool:
        """Um campo de sobreposicao por chamada (slider arrastado)."""
        key = str(key or "").strip()
        if key not in OVERLAY_RANGES:
            self.errorOccurred.emit(f"Campo de sobreposicao desconhecido: {key}")
            return False
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if clip["track"] != "overlay":
            self.errorOccurred.emit("Os ajustes de sobreposicao so valem na trilha V2.")
            return False
        low, high = OVERLAY_RANGES[key]
        try:
            number = max(low, min(high, float(value)))
        except (TypeError, ValueError):
            self.errorOccurred.emit("Valor invalido.")
            return False
        # A chave leva o CAMPO alem do clipe: posicao X e opacidade sao dois
        # gestos diferentes.
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id, fields={key: number}, label="Ajustar sobreposicao"
            ),
            coalesce=f"overlay:{clip_id}:{key}",
        )

    # ------------------------------------------------------------------
    # efeitos: catalogo do registro (item 43)
    # ------------------------------------------------------------------
    def _get_effect_catalog(self) -> List[dict]:
        return effect_specs()

    effectCatalog = Property("QVariantList", _get_effect_catalog, notify=timelineChanged)

    def _get_effect_categories(self) -> List[dict]:
        # `category_specs`, nao `list_by_category`: aquele devolve dict e a
        # conversao para `QVariantList` falha em silencio (o QML recebia
        # lista vazia e a arvore de categorias ficava sem nada).
        return effect_category_specs()

    effectCategories = Property("QVariantList", _get_effect_categories, notify=timelineChanged)

    @Slot(str, str, result=bool)
    def addRegistryEffect(self, clip_id: str, effect_id: str) -> bool:
        """Efeito do registro com os parametros padrao ja preenchidos.

        O `@Slot` tem de declarar os DOIS parametros: o Qt so encaminha o que
        esta declarado. Com `@Slot(str, ...)` o QML chamava com dois e o slot
        recebia um -- `TypeError` engolido pelo PySide6, clique sem efeito
        nenhum na tela.
        """
        value = (normalize_effect_values(effect_id, None).get("value", 0.0)
                 if effect_id in EFFECT_RANGES and effect_id in REGISTRO_EFEITOS else 0.0)
        return self.addEffect(clip_id, effect_id, value)

    # ------------------------------------------------------------------
    # presets (itens 45 e 82)
    # ------------------------------------------------------------------
    def _get_preset_library(self) -> dict:
        """Uma leitura so para a biblioteca inteira.

        Tres propriedades separadas (catalogo/tipos/invalidos) leriam o disco
        tres vezes por atualizacao da timeline -- e o diretorio de presets e
        do usuario, pode ter dezenas de arquivos.
        """
        try:
            return self._suite.list_presets()
        except Exception as exc:  # pragma: no cover - defensivo
            self.errorOccurred.emit(f"Nao foi possivel ler a biblioteca de presets: {exc}")
            return {"presets": [], "kinds": [], "invalidos": []}

    presetLibrary = Property("QVariantMap", _get_preset_library, notify=timelineChanged)

    @Slot(str, str, result=bool)
    def savePresetFromClip(self, clip_id: str, label: str) -> bool:
        """Salvar a pilha do clipe como preset (item 45)."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        try:
            preset = preset_from_stack(clip.get("effects"), label=label)
        except ValueError as exc:
            self.errorOccurred.emit(str(exc))
            return False
        try:
            self._suite.save_preset(preset)
        except Exception as exc:
            self.errorOccurred.emit(str(exc) or "Nao foi possivel salvar o preset.")
            return False
        self.timelineChanged.emit()
        self.infoOccurred.emit(f"Preset '{preset.label}' salvo.")
        return True

    @Slot(str, str, result=bool)
    def saveAudioPresetFromClip(self, clip_id: str, label: str) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None or not self.clipHasAudio(clip_id):
            self.errorOccurred.emit("Selecione um clipe com áudio para salvar a cadeia.")
            return False
        try:
            preset = preset_from_audio_stack(self._audio_do_clipe(clip), label=label)
            self._suite.save_preset(preset)
        except Exception as exc:
            self.errorOccurred.emit(str(exc) or "Não foi possível salvar o preset de áudio.")
            return False
        self.timelineChanged.emit()
        self.infoOccurred.emit(f"Preset de áudio '{preset.label}' salvo.")
        return True

    @Slot(str, str, str, result=bool)
    def applyPresetToClip(self, clip_id: str, preset_id: str, modo: str = "substituir") -> bool:
        """Aplicar um preset no clipe, como UM passo no desfazer."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        try:
            info = self._suite.preset_effect_stack(preset_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc) or "Nao foi possivel ler o preset.")
            return False
        preset = info["preset"]
        if preset.kind == "audio" and not self.clipHasAudio(clip_id):
            self.errorOccurred.emit("Este preset precisa de um clipe com áudio.")
            return False
        if preset.kind == "color":
            # O preset de cor daqui e o da camada de COR DO PROJETO, nao do
            # clipe. Aplicar no clipe seria mentir sobre onde ele mexe.
            self.errorOccurred.emit(
                f"'{preset_id}' e um preset de cor do projeto: aplique pelo painel de cor."
            )
            return False
        try:
            patch = apply_preset(preset, atual=clip, modo=modo)
        except ValueError as exc:
            self.errorOccurred.emit(str(exc))
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields=patch,
                label=f"Aplicar preset '{preset.label}'",
            )
        )

    @Slot(str, result=bool)
    def deletePreset(self, preset_id: str) -> bool:
        try:
            self._suite.delete_preset(preset_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc) or "Nao foi possivel apagar o preset.")
            return False
        self.timelineChanged.emit()
        return True

    @Slot(str, str, result=bool)
    def exportPreset(self, preset_id: str, destino: str) -> bool:
        """Exportar para um arquivo que outra pessoa importa."""
        alvo = local_path(destino)
        if not alvo:
            self.errorOccurred.emit("Informe o arquivo de destino.")
            return False
        try:
            info = self._suite.export_preset(preset_id, alvo)
        except Exception as exc:
            self.errorOccurred.emit(str(exc) or "Nao foi possivel exportar o preset.")
            return False
        self.infoOccurred.emit(f"Preset exportado para {info['arquivo']}")
        return True

    @Slot(str, result=bool)
    def importPreset(self, caminho: str) -> bool:
        """Importar de um arquivo. Os avisos vao para o usuario, nao para o log."""
        origem = local_path(caminho)
        if not origem:
            self.errorOccurred.emit("Informe o arquivo do preset.")
            return False
        try:
            info = self._suite.import_preset(origem)
        except Exception as exc:
            self.errorOccurred.emit(str(exc) or "Nao foi possivel importar o preset.")
            return False
        self.timelineChanged.emit()
        avisos = info["avisos"]
        if avisos:
            self.infoOccurred.emit(
                f"Preset '{info['preset']['label']}' importado com ressalvas: "
                + "; ".join(avisos)
            )
        else:
            self.infoOccurred.emit(f"Preset '{info['preset']['label']}' importado.")
        return True

    # ------------------------------------------------------------------
    # navegador de efeitos (item 76)
    # ------------------------------------------------------------------
    def _resolver_favorito(self, kind: str, item_id: str) -> Optional[dict]:
        """Um favorito vira ficha com rotulo. Id que sumiu NAO e escondido.

        Um efeito pode sair do registro numa atualizacao e um preset pode ser
        apagado: o favorito fica apontando para o vazio. Some-lo seria pior
        que mostra-lo riscado -- o usuario veria o favorito desaparecer sem
        explicacao.
        """
        if kind == "effect":
            efeito = REGISTRO_EFEITOS.get(item_id)
            if efeito is None:
                return None
            return {
                "kind": kind, "id": item_id, "label": efeito.label,
                "sub": efeito.categoria, "aplicavel": True,
            }
        if kind == "audioEffect":
            efeito_audio = REGISTRO_AUDIO.get(item_id)
            if efeito_audio is None:
                return None
            return {
                "kind": kind, "id": item_id, "label": efeito_audio.label,
                "sub": efeito_audio.categoria, "aplicavel": True,
                "descricao": efeito_audio.descricao,
            }
        if kind == "transition":
            transicao = get_transition(item_id)
            if transicao is None:
                return None
            return {
                "kind": kind, "id": item_id, "label": transicao.label,
                "sub": transicao.categoria, "aplicavel": True,
            }
        if kind == "preset":
            try:
                ficha = self._suite.get_preset(item_id)["preset"]
            except Exception:
                return None
            return {
                "kind": kind, "id": item_id, "label": ficha["label"],
                "sub": ficha["kindLabel"], "aplicavel": True,
                "presetKind": ficha["kind"],
                "gradePreset": ficha.get("gradePreset", ""),
            }
        return None

    def _get_browser_library(self) -> dict:
        """Tudo o que o navegador mostra, numa leitura so.

        Uma propriedade em vez de sete: cada uma leria a biblioteca de presets
        e o disco de favoritos de novo, e o QML le isto a cada mudanca na
        timeline.
        """
        favoritos = {}
        try:
            favoritos = self._suite.list_favorites()
        except Exception as exc:  # pragma: no cover - defensivo
            self.errorOccurred.emit(f"Nao foi possivel ler os favoritos: {exc}")
        marcados = {
            (tipo, alvo) for tipo, ids in favoritos.items() for alvo in ids
        }

        def marcar(kind: str, item: dict) -> dict:
            return {**item, "favorito": (kind, item["id"]) in marcados}

        efeitos = [
            marcar("effect", {
                "kind": "effect",
                "id": item["id"], "label": item["label"],
                "sub": item["category"], "estrutural": item["estrutural"],
            })
            for item in effect_specs()
        ]
        transicoes = [
            marcar("transition", {
                "kind": "transition",
                "id": item["id"], "label": item["label"],
                "sub": item["categoryLabel"], "direcoes": item["direcoes"],
            })
            for item in transition_specs()
        ]

        audio = [
            marcar("audioEffect", {
                "kind": "audioEffect",
                "id": item["id"], "label": item["label"],
                "sub": item["category"], "descricao": item["descricao"],
            })
            for item in audio_effect_specs()
        ]

        biblioteca = self._get_preset_library()
        presets = [
            marcar("preset", {
                "kind": "preset",
                "id": item["id"], "label": item["label"], "sub": item["kindLabel"],
                "presetKind": item["kind"], "gradePreset": item.get("gradePreset", ""),
                "builtin": item["builtin"], "descricao": item["descricao"],
            })
            for item in biblioteca["presets"]
        ]

        favoritos_resolvidos = []
        for tipo, ids in favoritos.items():
            for alvo in ids:
                item = self._resolver_favorito(tipo, alvo)
                if item is None:
                    favoritos_resolvidos.append({
                        "kind": tipo, "id": alvo, "label": alvo, "sub": tipo,
                        "aplicavel": False, "favorito": True,
                        "motivo": "Nao existe mais nesta versao.",
                    })
                else:
                    favoritos_resolvidos.append({**item, "favorito": True})

        return {
            "videoEffects": efeitos,
            "audioEffects": audio,
            "transitions": transicoes,
            "presets": [p for p in presets if p["builtin"]],
            "custom": [p for p in presets if not p["builtin"]],
            "favorites": favoritos_resolvidos,
            "invalidos": biblioteca["invalidos"],
            "notas": {
                # O item 61 (os dezoito efeitos) fechou. O que falta de audio
                # no plano e 62-67: classificacao por tipo, Enhance Speech,
                # remocao de ruido, ducking, remix e deteccao de batida.
                "audioEffects": (
                    "Classificacao por tipo, Enhance Speech, ducking, remix e "
                    "deteccao de batida chegam com os itens 62-67 do plano."
                ),
                "favorites": (
                    "Marque com a estrela nos outros separadores."
                    if not favoritos_resolvidos else ""
                ),
            },
        }

    browserLibrary = Property("QVariantMap", _get_browser_library, notify=timelineChanged)

    @Slot(str, str, result=bool)
    def toggleFavorite(self, kind: str, item_id: str) -> bool:
        """Marca/desmarca e devolve o estado NOVO (o QML pinta a estrela)."""
        try:
            info = self._suite.toggle_favorite(kind, item_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc) or "Nao foi possivel marcar o favorito.")
            return False
        self.timelineChanged.emit()
        return bool(info["favorito"])

    @Slot(str, result=bool)
    def toggleFavoriteEffect(self, effect_id: str) -> bool:
        return self.toggleFavorite("effect", effect_id)

    @Slot(str, result=bool)
    def toggleFavoriteTransition(self, transition_id: str) -> bool:
        return self.toggleFavorite("transition", transition_id)

    @Slot(str, result=bool)
    def toggleFavoriteAudioEffect(self, effect_id: str) -> bool:
        return self.toggleFavorite("audioEffect", effect_id)

    @Slot(str, result=bool)
    def toggleFavoritePreset(self, preset_id: str) -> bool:
        return self.toggleFavorite("preset", preset_id)

    # ------------------------------------------------------------------
    # transicoes (item 44)
    # ------------------------------------------------------------------
    def _get_transition_catalog(self) -> List[dict]:
        return transition_specs()

    transitionCatalog = Property(
        "QVariantList", _get_transition_catalog, notify=timelineChanged
    )

    def _get_transition_categories(self) -> List[dict]:
        return transition_categories()

    transitionCategories = Property(
        "QVariantList", _get_transition_categories, notify=timelineChanged
    )

    def _get_transition_alignments(self) -> List[str]:
        return list(TRANSITION_ALIGNMENTS)

    transitionAlignments = Property(
        "QVariantList", _get_transition_alignments, notify=timelineChanged
    )

    def _get_transition_easings(self) -> List[str]:
        return list(TRANSITION_EASINGS)

    transitionEasings = Property(
        "QVariantList", _get_transition_easings, notify=timelineChanged
    )

    @Slot(str, result="QVariantMap")
    def clipTransition(self, clip_id: str) -> dict:
        """O que esta aplicado hoje, ja no formato que a interface mostra."""
        clip = self._find_clip(clip_id)
        if clip is None:
            return {}
        return dict(clip.get("transitionIn") or {})

    @Slot(str, result="QVariantMap")
    def clipTransitionStatus(self, clip_id: str) -> dict:
        if not self._project_id or not clip_id:return {}
        from editor_core.transition_edit import transition_status
        try:return transition_status(self._suite.get_project(self._project_id),clip_id)
        except Exception as exc:return dict(available=False,reason=str(exc))

    @Slot(str, str, float, str, str, str, result=bool)
    def setClipTransition(
        self,
        clip_id: str,
        transition_type: str,
        duration: float = 0.6,
        direction: str = "",
        alignment: str = "end",
        easing: str = "linear",
    ) -> bool:
        """Aplica a transicao de entrada do clipe -- UM passo no desfazer.

        Valida antes de gravar porque o nucleo nao reclama: uma transicao no
        primeiro clipe da faixa simplesmente nao acontece (nao ha clipe antes
        para misturar), e o usuario ficaria clicando sem entender o silencio.
        """
        return self._aplicar_transicao(
            clip_id,
            {
                "type": transition_type,
                "duration": duration,
                "direction": direction or None,
                "alignment": alignment,
                "easing": easing,
            },
        )

    def _aplicar_transicao(
        self, clip_id: str, bruto: Dict[str, Any], *, coalesce: Optional[str] = None
    ) -> bool:
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if clip.get("track") not in ("video", "overlay"):
            self.errorOccurred.emit("Transicao so vale em clipe de video.")
            return False
        # Nome desconhecido e RECUSADO aqui. O nucleo, de proposito, cai no
        # cross dissolve para nao invalidar projeto salvo -- mas na fronteira
        # da interface isso seria trocar a escolha do usuario em silencio.
        tipo = str(bruto.get("type") or "").strip().lower()
        if tipo not in TRANSITION_LEGADOS and get_transition(tipo) is None:
            self.errorOccurred.emit(f"Transicao desconhecida: {bruto.get('type')}")
            return False

        descritor = normalize_transition_v2(bruto)
        if descritor is None:
            self.errorOccurred.emit("Duracao de transicao invalida.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"transitionIn": descritor},
                label="Aplicar transicao",
            ),
            coalesce=coalesce,
        )

    @Slot(result="QVariantMap")
    def defaultTransition(self) -> dict:
        """Item 88: transicao padrao do projeto (para o painel/atalho)."""
        if not self._project_id:
            return {}
        try:
            info = self._suite.get_default_transition(self._project_id)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}
        return dict(info.get("transition") or {})

    @Slot(str, float, str, str, str, result=bool)
    def setDefaultTransition(
        self,
        transition_type: str,
        duration: float = 0.6,
        direction: str = "",
        alignment: str = "end",
        easing: str = "linear",
    ) -> bool:
        """Item 88: grava a transicao que o atalho aplica (preferencia)."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto antes.")
            return False
        from editor_suite import DefaultTransition

        try:
            self._suite.set_default_transition(
                self._project_id,
                DefaultTransition(
                    expectedRevision=self._revision,
                    type=str(transition_type or "cross_dissolve"),
                    duration=float(duration or 0.6),
                    direction=str(direction or "") or None,
                    alignment=str(alignment or "end"),
                    easing=str(easing or "linear"),
                ),
            )
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        return True

    @Slot(result=bool)
    def applyDefaultTransition(self) -> bool:
        """Item 88: aplica a transicao padrao ao clipe selecionado."""
        info = self.defaultTransition()
        if not info:
            self.errorOccurred.emit("Nenhuma transicao padrao definida.")
            return False
        clip_id = self._selection.primary
        if not clip_id:
            self.errorOccurred.emit("Selecione um clipe.")
            return False
        return self.setClipTransition(
            clip_id,
            str(info.get("type") or "cross_dissolve"),
            float(info.get("duration") or 0.6),
            str(info.get("direction") or ""),
            str(info.get("alignment") or "end"),
            str(info.get("easing") or "linear"),
        )

    @Slot(str, float, result=bool)
    def setClipTransitionDuration(self, clip_id: str, duration: float) -> bool:
        """Arrastar o slider de duracao: gesto continuo, um so CTRL+Z."""
        atual = self.clipTransition(clip_id)
        if not atual:
            self.errorOccurred.emit("Aplique a transicao antes de ajustar a duracao.")
            return False
        return self._aplicar_transicao(
            clip_id,
            {**atual, "duration": duration},
            coalesce=f"transicao:{clip_id}",
        )

    @Slot(str, result=bool)
    def clearClipTransition(self, clip_id: str) -> bool:
        if self._find_clip(clip_id) is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        # `clearTransition`, NAO `transitionIn=None`: o Pydantic exclui None do
        # dump e o patch chegaria vazio -- o clipe continuaria com a transicao
        # e o botao de remover nao faria nada, sem erro nenhum.
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"clearTransition": True},
                label="Remover transicao",
            )
        )

    def _primeiro_do_track(self, clip: dict) -> Optional[dict]:
        track = self._find_track(str(clip.get("trackId") or ""))
        if track is None or not track["clips"]:
            return None
        return track["clips"][0]

    # ------------------------------------------------------------------
    # atributos: copiar / colar / remover (itens 83/84)
    # ------------------------------------------------------------------
    @Slot(str, result="QVariantMap")
    def copyClipAttributes(self, clip_id: str) -> dict:
        """Devolve os grupos copiaveis do clipe (para colar depois)."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto.")
            return {}
        try:
            return self._suite.copy_clip_attributes(self._project_id, clip_id)
        except Exception as exc:  # noqa: BLE001
            self.errorOccurred.emit(str(exc) or "Falha ao copiar atributos.")
            return {}

    @Slot(str, "QVariantList", "QVariantList", result=bool)
    def pasteClipAttributes(
        self, source_clip_id: str, target_clip_ids: list, groups: list
    ) -> bool:
        """Cola os atributos da origem nos alvos. `groups` vazio = todos."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto.")
            return False
        return self._execute(
            PasteAttributesCommand(
                source_clip_id=str(source_clip_id or ""),
                target_clip_ids=[str(i) for i in target_clip_ids or []],
                groups=[str(g) for g in groups or []] or None,
            )
        )

    @Slot(str, "QVariantList", result=bool)
    def removeClipAttributes(self, clip_id: str, groups: list) -> bool:
        """Remove grupos de atributos do clipe (efeitos, transform, audio...)."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto.")
            return False
        return self._execute(
            RemoveAttributesCommand(
                clip_id=str(clip_id or ""),
                groups=[str(g) for g in groups or []],
            )
        )

    @Slot(str, "QVariant", result=bool)
    def setClipKeyframes(self, clip_id: str, keyframes: Any) -> bool:
        """Define curvas visuais de vídeo ou sobreposição.
        `keyframes` é um dict prop -> lista de {t, v} (tempo
        relativo ao clipe). O QML manda um objeto JS que vira QVariant(dict)."""
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if clip["track"] not in ("video", "overlay"):
            self.errorOccurred.emit("Transformações exigem um clipe de vídeo ou sobreposição.")
            return False
        if not isinstance(keyframes, dict):
            self.errorOccurred.emit("Keyframes invalidos.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"keyframes": dict(keyframes)},
                label="Keyframes do clipe",
            )
        )

    # ------------------------------------------------------------------
    # Editor de Curvas / Graph Editor (item 17)
    # ------------------------------------------------------------------
    # O painel edita SEMPRE o clipe selecionado: nao recebe id por parametro de
    # proposito -- mexer no keyframe de um clipe que nao esta na tela deixaria
    # o usuario animando as cegas. A propriedade escolhida mora AQUI (e nao no
    # QML) para que lista, rotulo e curva venham do mesmo lugar.
    def _clip_do_painel(self) -> Optional[dict]:
        """O clipe selecionado, ou None (sem projeto, faixa ou selecao)."""
        alvo = self._get_selected_clip_id() if getattr(self, "_selection", None) else ""
        if not alvo:
            return None
        for track in getattr(self, "_tracks", None) or []:
            for clip in track.get("clips") or []:
                if clip.get("clipId") == alvo:
                    return clip
        return None

    def _tempo_no_clipe(self) -> float:
        """Tempo do playhead RELATIVO ao clipe (o keyframe e relativo)."""
        clip = self._clip_do_painel()
        if clip is None:
            return 0.0
        from editor_core.alignment_pose import clip_pose
        try:
            return clip_pose(self._pose_project,clip,self._get_playhead(),sampled=self._get_keyframe_prop()!='volume')[0]
        except Exception:return 0.0

    def _get_keyframe_prop(self) -> str:
        clip = self._clip_do_painel()
        chosen = getattr(self, "_keyframe_prop", None)
        allowed = [p for p in KEYFRAME_PROPS if not clip or
                   (self._volume_animatable(clip) if p == "volume"
                    else clip.get("track") in ("video", "overlay"))]
        if chosen in allowed:
            return chosen
        if clip and clip.get("track") != "overlay" and self._volume_animatable(clip):
            return "volume"
        return allowed[0] if allowed else "opacity"

    def _volume_animatable(self, clip: dict) -> bool:
        return (clip.get("track") in {"voice", "music", "sfx"}
                or bool(clip.get("hasAudio")) and clip.get("mediaComponent") != "video")

    def _keyframe_editable(self, clip: Optional[dict]) -> bool:
        if not clip or clip.get("locked"):
            return False
        track = self._find_track(str(clip.get("trackId") or clip.get("track") or ""))
        if track and track.get("locked"):
            return False
        return (self._volume_animatable(clip) if self._get_keyframe_prop() == "volume"
                else clip.get("track") in ("video", "overlay"))

    def _set_keyframe_prop(self, prop: str) -> None:
        escolhida = str(prop or "")
        if escolhida not in KEYFRAME_PROPS or escolhida == self._get_keyframe_prop():
            return
        self._keyframe_prop = escolhida
        self._fim_do_gesto()
        self.keyframesChanged.emit()

    def _keyframes_do_clipe(self) -> Any:
        clip = self._clip_do_painel()
        return (clip or {}).get("keyframes")

    def _valor_no_tempo(self, t: float) -> float:
        """O valor que a TELA mostra no instante (o losango nao inventa valor)."""
        pontos = keyframe_points(self._keyframes_do_clipe(), self._get_keyframe_prop())
        if not pontos:
            return keyframe_static_value(self._clip_do_painel(), self._get_keyframe_prop())
        value = keyframe_value_at(pontos, max(0.0, _num(t, 0.0)))
        if self._get_keyframe_prop() != "volume":
            low,high = keyframe_range(self._get_keyframe_prop())
            return max(low,min(high,value))
        return value

    def _ponto_em(self, t: float) -> bool:
        pontos = keyframe_points(self._keyframes_do_clipe(), self._get_keyframe_prop())
        return keyframe_index_at(pontos, t, self._keyframe_tolerance()) is not None

    def _keyframe_tolerance(self) -> float:
        return min(0.02, .5 / max(1.0, self._fps))

    def _get_keyframe_props(self) -> List[dict]:
        """A lista do painel: as cinco propriedades, com o estado de cada uma."""
        clip = self._clip_do_painel()
        fontes = self._keyframes_do_clipe()
        itens = []
        for prop in KEYFRAME_PROPS:
            if clip is None and prop == "volume":
                continue
            if clip and (prop == "volume" and not self._volume_animatable(clip)
                         or prop != "volume" and clip.get("track") not in ("video", "overlay")):
                continue
            pontos = keyframe_points(fontes, prop)
            itens.append(
                {
                    "prop": prop,
                    "rotulo": KEYFRAME_LABELS.get(prop, prop),
                    "campo": KEYFRAME_FIELDS.get(prop, ""),
                    "faixa": list(keyframe_range(prop)),
                    "estatico": keyframe_static_value(clip, prop),
                    "quantos": len(pontos),
                    "tem": bool(pontos),
                }
            )
        return itens

    def _get_keyframe_graph(self) -> dict:
        """Curva, diamantes e faixa da propriedade escolhida."""
        prop = self._get_keyframe_prop()
        clip = self._clip_do_painel()
        if clip is None:
            # Sem clipe o painel fica com a faixa certa e sem curva: o QML nao
            # precisa de um segundo caminho para "vazio".
            low, high = keyframe_range(prop)
            return {
                "prop": prop,
                "rotulo": KEYFRAME_LABELS.get(prop, prop),
                "campo": KEYFRAME_FIELDS.get(prop, ""),
                "faixa": [low, high],
                "duracao": 0.0,
                "estatico": low,
                "temKeyframes": False,
                "pontos": [],
                "curva": [],
                "tipos": list(KEYFRAME_EDITOR_TYPES),
                "temClipe": False,
                "animavel": False,
                "tempoNoClipe": 0.0,
                "valorNoTempo": low,
            }
        dados = keyframe_graph_data(clip, prop)
        dados["temClipe"] = True
        # O painel usa o mesmo suporte de propriedade/faixa do núcleo:
        # DESABILITA em vez de deixar clicar para depois receber recusa.
        dados["animavel"] = self._keyframe_editable(clip)
        tempo = self._tempo_no_clipe()
        dados["tempoNoClipe"] = tempo
        dados["valorNoTempo"] = self._valor_no_tempo(tempo)
        return dados

    keyframeProp = Property(
        str, _get_keyframe_prop, _set_keyframe_prop, notify=keyframesChanged
    )
    keyframeProps = Property("QVariantList", _get_keyframe_props, notify=keyframesChanged)
    keyframeGraph = Property("QVariantMap", _get_keyframe_graph, notify=keyframesChanged)

    def _aplicar_keyframes(
        self,
        novo: Any,
        label: str,
        coalesce: Optional[str] = None,
        arrasto: bool = False,
    ) -> bool:
        """Grava os keyframes do clipe do painel, com os guards num lugar so.

        Guardas: precisa de clipe e propriedade suportada pelo render, e a
        mudanca tem de MUDAR alguma coisa -- acao morta nao entra no historico
        (empilharia um "desfazer" que nao devolve nada).

        `arrasto` diz se a chamada faz parte de um arrasto em andamento: nesse
        caso a memoria do gesto SOBREVIVE (o proximo passo do arrasto depende
        dela); em qualquer outra operacao o gesto terminou.
        """
        clip = self._clip_do_painel()
        if clip is None:
            self.errorOccurred.emit("Selecione um clipe para animar.")
            return False
        if not self._keyframe_editable(clip):
            self.errorOccurred.emit("Clipe/faixa travado ou propriedade sem suporte: transformação exige vídeo; volume exige áudio.")
            return False
        if not isinstance(novo, dict):
            self.errorOccurred.emit("Keyframes invalidos.")
            return False
        if same_keyframes(clip.get("keyframes"), novo):
            self.errorOccurred.emit("Nada para alterar nos keyframes.")
            return False
        ok = self._execute(
            SetClipFieldsCommand(
                clip_id=str(clip.get("clipId") or ""),
                fields={"keyframes": novo},
                observed_revision=self._revision,
                label=label,
            ),
            coalesce=coalesce,
        )
        if ok and not arrasto:
            # Operacao que nao e arrasto encerra o gesto anterior.
            self._fim_do_gesto()
        return ok

    @Slot(result=float)
    def keyframeTime(self) -> float:
        """Tempo do playhead relativo ao clipe (o painel nao faz essa conta)."""
        return self._tempo_no_clipe()

    @Slot(float, float, result=bool)
    def addKeyframe(self, t: float, v: float) -> bool:
        """Cria (ou ajusta) o keyframe no tempo/valor dados -- clique na curva."""
        if not math.isfinite(t) or not math.isfinite(v):
            return False
        t = self._keyframe_time_resolved(t)
        novo = add_keyframe(self._keyframes_do_clipe(), self._get_keyframe_prop(), t, v,
                           tol=self._keyframe_tolerance())
        return self._aplicar_keyframes(novo, "Keyframe criado")

    @Slot(float, result=bool)
    def toggleKeyframe(self, t: float) -> bool:
        """O losango: cria com o valor que a TELA mostra, ou apaga o do instante."""
        existia = self._ponto_em(t)
        novo = toggle_keyframe(
            self._keyframes_do_clipe(), self._get_keyframe_prop(), t, self._valor_no_tempo(t),
            tol=self._keyframe_tolerance()
        )
        rotulo = "Keyframe removido" if existia else "Keyframe criado"
        return self._aplicar_keyframes(novo, rotulo)

    def _tempo_do_arrasto(self, chave: str, t: float) -> float:
        """Tempo ATUAL do ponto que esta sendo arrastado.

        O QML manda sempre o tempo de ORIGEM do gesto, mas depois do primeiro
        movimento o ponto ja saiu de la. Sem esta memoria, o segundo passo do
        arrasto nao acharia o ponto e o gesto morreria no primeiro pixel --
        medido ao escrever o teste do historico.
        """
        arrasto = getattr(self, "_arrasto", None)
        if arrasto is not None and arrasto[0] == chave:
            return arrasto[1]
        return t

    def _fim_do_gesto(self) -> None:
        """Qualquer outra operacao encerra o arrasto em andamento."""
        self._arrasto = None
        gesture = getattr(self, "_keyframe_gesture", {})
        if gesture:
            self.endParameterGesture(gesture["token"])
        self._keyframe_gesture = {}

    def _keyframe_context(self) -> tuple:
        project = self._suite.get_project(self._project_id) if self._project_id else {}
        clip = self._clip_do_painel() or {}
        return (self._project_id, project.get("activeSequenceId"), clip.get("clipId"),
                self._get_keyframe_prop(), project.get("revision"))

    @Slot(float, result=str)
    def beginKeyframeGesture(self, t: float) -> str:
        self._fim_do_gesto()
        clip = self._clip_do_painel()
        if not self._keyframe_editable(clip) or not self._ponto_em(t):
            return ""
        key = f"keyframe:{clip['clipId']}:{self._get_keyframe_prop()}:{t:.3f}"
        token = self.beginParameterGesture(key)
        self._keyframe_gesture = {"context": self._keyframe_context(), "token": token}
        return token

    @Slot()
    def endKeyframeGesture(self) -> None:
        self._fim_do_gesto()
        self._set_snap_indicator(False, 0.0, "")

    def _keyframe_time_resolved(self, t: float, moving: Optional[float] = None) -> float:
        if self._get_keyframe_prop() != "volume":
            return t
        clip = self._clip_do_painel() or {}
        from editor_core.keyframe_snap import volume_snap_space
        space = volume_snap_space(self._pose_project,clip,self._get_playhead(),
                                  self._targets(skip=(clip.get("clipId"),)))
        duration = space.duration
        candidate = min(duration, max(0.0, t))
        if self._frame_accuracy:
            candidate = quantize_time(candidate,space.fps)
        targets = space.targets
        targets += [SnapTarget(0.0, "clipStart"), SnapTarget(duration, "clipEnd")]
        targets += [SnapTarget(p["t"], "keyframe")
                    for p in keyframe_points(clip.get("keyframes"), "volume")
                    if moving is None or abs(p["t"] - moving) > self._keyframe_tolerance()]
        scale = getattr(self, "_keyframe_graph_scale", self._mapper.px_per_second)
        result = self._snap.resolve(candidate, targets, px_per_second=scale,
                                    enabled=self._snap_enabled)
        root = space.root_at(result.time) if result.snapped else None
        self._set_snap_indicator(root is not None,root or 0.0,result.kind)
        return min(duration, max(0.0, result.time))

    @Slot(float, float, float, result=bool)
    def moveKeyframe(self, t: float, new_t: float, new_v: float) -> bool:
        """Arrasta o ponto no grafico. O gesto inteiro vira UM passo no historico."""
        clip = self._clip_do_painel()
        if not all(math.isfinite(n) for n in (t, new_t, new_v)):
            return False
        gesture = getattr(self, "_keyframe_gesture", {})
        if gesture and gesture["context"] != self._keyframe_context():
            self._fim_do_gesto()
            self.errorOccurred.emit("O contexto mudou durante o gesto. Inicie outro arrasto.")
            return False
        prop = self._get_keyframe_prop()
        dono = str((clip or {}).get("clipId") or "")
        chave = f"keyframe:{dono}:{prop}:{_num(t, 0.0):.3f}"
        atual = self._tempo_do_arrasto(chave, t)
        new_t = self._keyframe_time_resolved(new_t, atual)
        if not self._ponto_em(atual):
            self.errorOccurred.emit("Nenhum keyframe nesse instante.")
            return False
        novo = move_keyframe(
            self._keyframes_do_clipe(),
            prop,
            atual,
            new_t,
            new_v,
            tol=self._keyframe_tolerance(),
            duration=_num((clip or {}).get("outputDuration"), 0.0),
        )
        ok = self._aplicar_keyframes(novo, "Keyframe movido", coalesce=chave, arrasto=True)
        if ok:
            self._arrasto = (chave, new_t)
            if gesture:
                gesture["context"] = self._keyframe_context()
        return ok

    @Slot(float, result=bool)
    def removeKeyframe(self, t: float) -> bool:
        """Apaga o keyframe do instante (botao de lixeira do painel)."""
        if not self._ponto_em(t):
            self.errorOccurred.emit("Nenhum keyframe nesse instante.")
            return False
        novo = remove_keyframe(
            self._keyframes_do_clipe(), self._get_keyframe_prop(), t, tol=self._keyframe_tolerance()
        )
        return self._aplicar_keyframes(novo, "Keyframe removido")

    @Slot(float, str, result=bool)
    def setKeyframeType(self, t: float, kind: str) -> bool:
        """Troca a interpolacao do ponto (Linear/Bezier/Ease In/Ease Out...)."""
        tipo = str(kind or "").strip().lower()
        if tipo not in KEYFRAME_EDITOR_TYPES:
            self.errorOccurred.emit(f"Interpolacao desconhecida: {kind}")
            return False
        if not self._ponto_em(t):
            self.errorOccurred.emit("Nenhum keyframe nesse instante.")
            return False
        novo = set_keyframe_type(
            self._keyframes_do_clipe(), self._get_keyframe_prop(), t, tipo,
            tol=self._keyframe_tolerance()
        )
        return self._aplicar_keyframes(novo, "Interpolação do keyframe")

    @Slot(float, float, float, float, result="QVariantMap")
    def keyframeFromGraph(self, px: float, py: float, width: float, height: float) -> dict:
        """Clique no grafico -> ``{t, v}``.

        A conta mora no nucleo (`graph_point_to_keyframe`), nao no QML: e o
        INVERSO da normalizacao que desenha a curva, e as duas tem de casar.
        """
        mapa = self._get_keyframe_graph()
        duration = _num(mapa.get("duracao"), 0.0)
        if width > 0 and duration > 0:
            self._keyframe_graph_scale = width / duration
        return dict(
            keyframe_graph_point(
                px,
                py,
                width,
                height,
                _num(mapa.get("duracao"), 0.0),
                self._get_keyframe_prop(),
            )
        )

    # ------------------------------------------------------------------
    # Automacao de keyframes (itens 344/345)
    # ------------------------------------------------------------------
    def _get_automation_mode(self) -> str:
        return self._automation_mode

    def _set_automation_mode(self, value: str) -> None:
        modo = normalize_automation_mode(value)
        if modo != self._automation_mode:
            self._automation_mode = modo
            self._automation_samples = []
            self._automation_recording = False
            self.automationChanged.emit()

    automationMode = Property(
        str, _get_automation_mode, _set_automation_mode, notify=automationChanged
    )

    def _get_automation_modes(self) -> list:
        return list(AUTOMATION_MODES)

    automationModes = Property(
        "QVariantList", _get_automation_modes, notify=automationChanged
    )

    def _get_automation_recording(self) -> bool:
        return self._automation_recording

    automationRecording = Property(
        bool, _get_automation_recording, notify=automationChanged
    )

    def _get_automation_count(self) -> int:
        return len(self._automation_samples)

    automationCount = Property(int, _get_automation_count, notify=automationChanged)

    @Slot(str, result=bool)
    def setAutomationMode(self, mode: str) -> bool:
        """Item 344/345: Off, Read (so toca), Write, Latch ou Touch."""
        self._set_automation_mode(mode)
        return True

    @Slot(result=bool)
    def startAutomation(self) -> bool:
        """Comeca a captura (limpa as amostras). Exige um modo que grava."""
        if not self._keyframe_editable(self._clip_do_painel()):
            self.errorOccurred.emit("Selecione um clipe editável com áudio ou uma sobreposição.")
            return False
        if not automation_records(self._automation_mode):
            self.errorOccurred.emit(
                "Modo de automacao nao grava. Escolha Write, Latch ou Touch."
            )
            return False
        self._automation_samples = []
        self._automation_context = self._keyframe_context()
        self._automation_recording = True
        self.automationChanged.emit()
        return True

    @Slot(float, result=bool)
    def automationSample(self, value: float) -> bool:
        """Registra o valor no tempo do playhead (uma amostra do gesto)."""
        if not self._automation_recording:
            return False
        if self._automation_context != self._keyframe_context() or not math.isfinite(value):
            self._automation_samples = []
            self._automation_recording = False
            self.automationChanged.emit()
            self.errorOccurred.emit("O contexto mudou. A captura foi cancelada sem aplicar em outro clipe.")
            return False
        t = self._tempo_no_clipe()
        duration = _num((self._clip_do_painel() or {}).get("outputDuration"), 0.0)
        t = min(duration, t)
        self._automation_samples.append({"t": t, "v": float(value)})
        self.automationChanged.emit()
        return True

    @Slot(result=bool)
    def stopAutomation(self) -> bool:
        """Encerra a captura e grava os keyframes conforme o modo (com undo)."""
        if not self._automation_recording:
            return False
        self._automation_recording = False
        if self._automation_context != self._keyframe_context():
            self._automation_samples = []
            self.automationChanged.emit()
            self.errorOccurred.emit("O contexto mudou. Captura descartada.")
            return False
        return self._commitAutomation()

    @Slot(result=bool)
    def recordAutomationAtPlayhead(self) -> bool:
        """Grava UMA amostra do valor atual no playhead (sem captura previa)."""
        if not automation_records(self._automation_mode):
            self.errorOccurred.emit(
                "Modo de automacao nao grava. Escolha Write, Latch ou Touch."
            )
            return False
        t = self._tempo_no_clipe()
        self._automation_samples = [{"t": t, "v": self._valor_no_tempo(t)}]
        return self._commitAutomation()

    def _commitAutomation(self) -> bool:
        if not self._automation_samples:
            self.automationChanged.emit()
            self.errorOccurred.emit("Nenhuma amostra capturada para gravar.")
            return False
        novo = apply_automation(
            self._keyframes_do_clipe(),
            self._get_keyframe_prop(),
            self._automation_samples,
            self._automation_mode,
        )
        self._automation_samples = []
        self.automationChanged.emit()
        return self._aplicar_keyframes(novo, "Automação gravada")

    @Slot(str, str, result=bool)
    def setOverlayAnimation(self, clip_id: str, animation: str) -> bool:
        animation = str(animation or "none").strip().lower()
        if animation not in OVERLAY_ANIMATIONS:
            self.errorOccurred.emit(f"Animacao desconhecida: {animation}")
            return False
        clip = self._find_clip(clip_id)
        if clip is None:
            self.errorOccurred.emit("Clipe nao encontrado.")
            return False
        if clip["track"] != "overlay":
            self.errorOccurred.emit("Os ajustes de sobreposicao so valem na trilha V2.")
            return False
        return self._execute(
            SetClipFieldsCommand(
                clip_id=clip_id,
                fields={"overlayAnimation": animation},
                label="Animacao da sobreposicao",
            )
        )

    # ------------------------------------------------------------------
    # marcadores e regiao (secao 4)
    # ------------------------------------------------------------------
    @Slot(str, bool, result=bool)
    def exportMarkersCsv(self, output_path: str, overwrite: bool = False) -> bool:
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto.")
            return False
        try:
            result = self._suite.export_markers_csv(
                self._project_id, local_path(output_path), overwrite=overwrite,
            )
            self.infoOccurred.emit(f"CSV salvo: {result['markers']} marcador(es).")
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(str, "QVariant", result=bool)
    def updateMarker(self, marker_id: str, fields: Any) -> bool:
        """Item 22: editar nome, cor, tipo, descricao ou duracao do marcador."""
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto.")
            return False
        if not isinstance(fields, dict) or not fields:
            self.errorOccurred.emit("Nada para alterar no marcador.")
            return False
        return self._execute(
            PatchMarkerCommand(
                marker_id=str(marker_id or ""),
                fields=dict(fields),
            )
        )

    @Slot(result=float)
    def goToNextMarker(self) -> float:
        """Leva o playhead ao marcador seguinte; -1 se nao ha proximo."""
        return self._pular_marcador(para_frente=True)

    @Slot(result=float)
    def goToPreviousMarker(self) -> float:
        """Leva o playhead ao marcador anterior; -1 se nao ha anterior."""
        return self._pular_marcador(para_frente=False)

    def _pular_marcador(self, *, para_frente: bool) -> float:
        if not self._project_id:
            self.errorOccurred.emit("Abra um projeto.")
            return -1.0
        tempos = sorted(_num(m.get("time"), 0.0) for m in self._markers)
        if not tempos:
            return -1.0
        atual = self._playhead.time
        if para_frente:
            alvo = next((t for t in tempos if t > atual + 1e-6), None)
        else:
            alvo = next((t for t in reversed(tempos) if t < atual - 1e-6), None)
        if alvo is None:
            return -1.0
        self.setPlayhead(alvo)
        return float(alvo)

    @Slot(result=bool)
    def addMarkerAtPlayhead(self) -> bool:
        return self._execute(
            AddMarkerCommand(time=self._playhead.time, marker_label="")
        )

    @Slot(float, result=bool)
    def addMarkerAt(self, seconds: float) -> bool:
        return self._execute(AddMarkerCommand(time=self._quantize(seconds), marker_label=""))

    @Slot(str, result=bool)
    def removeMarker(self, marker_id: str) -> bool:
        return self._execute(RemoveMarkerCommand(marker_id=marker_id))

    @Slot(result=bool)
    def setRegionIn(self) -> bool:
        return self._execute(SetRegionCommand(region_in=self._playhead.time))

    @Slot(result=bool)
    def setRegionOut(self) -> bool:
        return self._execute(SetRegionCommand(region_out=self._playhead.time))

    @Slot(result=bool)
    def clearRegion(self) -> bool:
        return self._execute(SetRegionCommand(region_in=None, region_out=None))

    # ------------------------------------------------------------------
    # dados auxiliares
    # ------------------------------------------------------------------
    @Slot(str, result="QVariantList")
    def peaksForClip(self, clip_id: str) -> list:
        """Picos p/ waveform (le cache; sem FFmpeg — seguro na UI)."""
        if not self._project_id:
            return []
        try:
            return list(self._suite.clip_peaks(self._project_id, clip_id, 160))
        except Exception:  # noqa: BLE001
            return []

    @Slot(result="QVariantMap")
    def debugState(self) -> dict:
        return dict(getattr(self, "_debug", {}) or {})

    def _get_debug(self) -> dict:
        # Mesma guarda do `_get_playhead`: o Qt avalia a Property antes de
        # `__init__` terminar e no teardown.
        return getattr(self, "_debug", {}) or {}

    def _emit_debug(self) -> None:
        """Painel TIMELINE DEBUG (secao 24)."""
        drag = self._drag or {}
        clip = self._find_clip(str(drag.get("clipId") or self._selection.primary)) or {}
        self._debug = {
            "mouseTime": _num(drag.get("mouse")),
            "candidateTime": _num(drag.get("candidate")),
            "resolvedTime": _num(drag.get("resolved")),
            "snapEnabled": self._snap_enabled,
            "snapTarget": str(self._snap_indicator["kind"]),
            "snapIndicatorTime": _num(self._snap_indicator["time"]),
            "selectedClip": self._selection.primary,
            "selectionCount": self._selection.count,
            "clipStart": _num(clip.get("timelineStart")),
            "clipEnd": _num(clip.get("timelineEnd")),
            "sourceIn": _num(clip.get("sourceStart")),
            "sourceOut": _num(clip.get("sourceEnd")),
            "playheadTime": self._playhead.time,
            "playheadFrame": self._playhead.frame,
            "zoom": self._mapper.px_per_second,
            "trackId": str(clip.get("track") or ""),
            "fps": self._fps,
            "revision": self._revision,
            "duration": self._duration,
            "edge": str(drag.get("edge") or ""),
            "dragging": bool(drag),
        }
        self.debugChanged.emit()

    debug = Property("QVariantMap", _get_debug, notify=debugChanged)
