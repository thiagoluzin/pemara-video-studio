"""Uma grade CFR para fragmentos editaveis do mesmo relogio de fonte.

So guarda o mapa temporal e a janela de saida, nunca atributos de imagem,
audio ou uma segunda lista de clipes. Cada metade conserva seus ajustes.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import math

from .common import EditorSuiteError
from .temporal_map import ClipTimeMap

FIELD = 'frameSamplingWindow'
TIMING_FIELDS = ('sourceStart', 'sourceEnd', 'duration', 'speed', 'speedRamp', 'reverse', 'freeze')


@dataclass(frozen=True)
class SamplingWindow:
    timing: dict
    start: float
    end: float
    total: float
    rate: float = 1.0
    offset: float = 0.0

    def render_span(self) -> tuple[dict, float]:
        """Cover extended handles without rewriting the original edit clock."""
        lower, upper = min(0.0, self.start), max(self.total, self.end)
        if lower == 0 and upper == self.total:
            return self.timing, 0.0
        return _project_timing(self, lower, upper, rate=1.0), lower

    def frame_bounds(self, fps: float) -> tuple[int, int | None, float]:
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError('FPS invalido.')
        start = self.offset+self.start/self.rate
        first = math.ceil(start*fps-1e-7)
        last = None if abs(self.end-self.total) <= 1e-5 else max(first, math.ceil((self.offset+self.end/self.rate)*fps-1e-7))
        return first, last, max(0.0, first/fps-start)


def sampling_window(clip: dict) -> SamplingWindow | None:
    raw = clip.get(FIELD)
    if raw is None:
        return None
    try:
        if not isinstance(raw, dict) or raw.get('version') != 1 or not isinstance(raw.get('timing'), dict):
            raise ValueError('Formato invalido.')
        timing = {k: copy.deepcopy(v) for k, v in raw['timing'].items() if k in TIMING_FIELDS}
        base = ClipTimeMap.from_clip(timing)
        current = ClipTimeMap.from_clip(clip)
        start, end = float(raw['start']), float(raw['end'])
        rate = float(raw.get('rate', 1.0))
        offset = float(raw.get('offset', 0.0))
        total = base.output_duration
        if (not all(math.isfinite(v) for v in (start, end, total, rate, offset)) or rate <= 0
                or end <= start
                or abs(current.output_duration-(end-start)/rate) > 1e-5
                or current.reverse != base.reverse or current.freeze != base.freeze):
            raise ValueError('Janela divergente.')
        if not math.isfinite(offset+total/rate) or not math.isfinite(offset+start/rate):
            raise ValueError('Origem de amostragem invalida.')
        points = {0.0, current.output_duration}
        points.update(t for t, _ in current.rates if 0 < t < current.output_duration)
        points.update((t-start)/rate for t, _ in base.rates if start < t < end)
        if any(abs(current.source_at(t, handles=True)-base.source_at(start+t*rate, handles=True)) > 1e-5 for t in points):
            raise ValueError('Mapa divergente.')
        return SamplingWindow(timing, start, end, total, rate, offset)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise EditorSuiteError('FRAME_SAMPLING_WINDOW_INVALID',
            'O relogio de amostragem do trecho diverge de sua janela de fonte.') from exc


def ensure_sampling_window(clip: dict) -> None:
    if clip.get('track') not in ('video','voice','music','sfx'):
        return
    if sampling_window(clip) is not None:
        return
    base = ClipTimeMap.from_clip(clip)
    clip[FIELD] = dict(version=1, timing={k: copy.deepcopy(clip[k]) for k in TIMING_FIELDS if k in clip},
                       start=0.0, end=base.output_duration)


def slice_sampling_window(clip: dict, head: float, tail: float) -> None:
    window = sampling_window(clip)
    if window is None:
        return
    start = window.start+head*window.rate
    end = window.start+tail*window.rate
    clip[FIELD] = dict(version=1, timing=copy.deepcopy(window.timing),
                       start=start, end=end,
                       rate=window.rate, offset=window.offset)


def restored_sampling_timing(clip: dict, head: float, tail: float) -> dict | None:
    """Recover hidden rates and extrapolate endpoint rates into physical handles."""
    window = sampling_window(clip)
    if window is None or (head >= -1e-6 and tail <= (window.end-window.start)/window.rate+1e-5):
        return None
    start, end = window.start+head*window.rate, window.start+tail*window.rate
    return _project_timing(window, start, end, rate=window.rate)


def _project_timing(window: SamplingWindow, start: float, end: float, *, rate: float) -> dict:
    base = ClipTimeMap.from_clip(window.timing)
    if base.freeze:
        return dict(window.timing, sourceStart=base.source_start, sourceEnd=base.source_start+(end-start)/rate,
                    duration=(end-start)/rate, speed=1.0, speedRamp=[])
    active = next((value for t, value in reversed(base.rates) if t <= start+1e-12),base.rates[0][1])
    rates = [(0.0, active*rate)]
    for t, value in base.rates:
        if start < t < end and value*rate != rates[-1][1]:
            rates.append(((t-start)/rate, value*rate))
    if any(not .1-1e-12 <= rate <= 16+1e-12 for _, rate in rates):
        raise EditorSuiteError('INVALID_EXTEND', 'A extensão recuperaria velocidade fora do limite de 0.1–16×.', 422)
    a, b = base.source_at(start, handles=True), base.source_at(end, handles=True)
    ss, se = (b, a) if base.reverse else (a, b)
    return dict(window.timing, sourceStart=round(ss, 6), sourceEnd=round(se, 6), duration=round(se-ss, 6),
                speed=rates[0][1], speedRamp=[dict(t=t, speed=rate) for t, rate in rates] if len(rates)>1 else [])


def stretch_sampling_window(clip: dict, factor: float) -> None:
    window = sampling_window(clip)
    if window is None:
        return
    if not math.isfinite(factor) or factor <= 0 or not math.isfinite(window.rate*factor):
        raise EditorSuiteError('FRAME_SAMPLING_WINDOW_INVALID', 'Fator temporal de amostragem invalido.')
    # O mapa original fica intacto, inclusive rampas fora da janela visivel.
    # Multiplicar suas velocidades poderia satura-las no limite publico16x.
    rate = window.rate*factor
    offset = window.offset+window.start/window.rate-window.start/rate
    clip[FIELD] = dict(version=1, timing=copy.deepcopy(window.timing),
                       start=window.start, end=window.end, rate=rate, offset=offset)


def shift_sampling_window(clip: dict, delta: float) -> None:
    """Translate source coordinates, preserving the original output sample grid.

    Hidden prefix/suffix coordinates may leave physical handles. The visible
    source window is still bounded by slip; rendering retains the virtual clock
    rather than clamping/rebasing its hidden prefix.
    """
    window = sampling_window(clip)
    if window is None:
        return
    if not math.isfinite(delta):
        raise EditorSuiteError('FRAME_SAMPLING_WINDOW_INVALID', 'Deslocamento de fonte invalido.')
    timing = copy.deepcopy(window.timing)
    start = float(timing.get('sourceStart') or 0)
    end = float(timing.get('sourceEnd', start+float(timing.get('duration') or 0)))
    timing['sourceStart'] = start+delta
    timing['sourceEnd'] = end+delta
    clip[FIELD] = dict(version=1, timing=timing, start=window.start, end=window.end,
                       rate=window.rate, offset=window.offset)


def observed_forward_anchor(ffprobe, path, window: SamplingWindow) -> float:
    """Observe the retained trim's first decoded PTS, never infer it from FPS."""
    original = ClipTimeMap.from_clip(window.timing)
    anchor = observed_sampling_start(ffprobe, path, window)-max(0.0,-original.source_start)
    return anchor+original.consumed_at(min(0.0,window.start))


def observed_sampling_start(ffprobe, path, window: SamplingWindow) -> float:
    """First physical PTS of the original retained trim, in AVTB seconds."""
    from fractions import Fraction
    from .frame_index import BoundedFrameProbe, FrameProbeError
    from .frame_sampling import _nearest
    from .render_graph import fmt
    original = ClipTimeMap.from_clip(window.timing)
    start = max(0.0, original.source_start)
    observed = BoundedFrameProbe(ffprobe).read(path, start, start+1.0)
    threshold = _nearest(Fraction(fmt(start))/observed.time_base)*observed.time_base
    first = next((p for p in observed.decoder_pts if p >= threshold),None)
    if first is None:
        raise FrameProbeError('Nenhum PTS observado para a origem da amostragem.')
    # Retiming's settb=AVTB rounds the original first PTS before STARTPTS.
    microsecond = Fraction(1,1000000)
    return float(_nearest(first/microsecond)*microsecond)
