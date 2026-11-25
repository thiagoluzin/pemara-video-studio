"""SnapEngine — o ima da timeline, e SÓ o ima (FASE C da correcao).

Contrato, e o motivo deste modulo existir separado:

    resolved = snap.resolve(candidate) if ligado else candidate

O ima **recebe** uma posicao desejada e **responde** onde ela cai. Nunca
executa movimento, nunca grava no projeto, nunca decide se a operacao
acontece. Se um dia alguem escrever `if snap_enabled: mover()`, o defeito e
de arquitetura -- e era exatamente isso que tornava mover, cortar e aparar
"impossiveis de testar" com o ima ligado.

Puro: sem Qt, sem disco, sem relogio. A tolerancia entra em PIXELS porque e
assim que o usuario a percebe (secao 5): converter para segundos e trabalho
de quem conhece o zoom, e o zoom mora no `TimeMapper`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Sequence, Tuple

# Alvos, em ordem de PRIORIDADE (empate de distancia desempata pelo menor
# numero). Playhead e borda de clipe ganham de grade/marcador: o usuario
# mirando numa borda quer a borda.
KIND_PLAYHEAD = "playhead"
KIND_CLIP_START = "clipStart"
KIND_CLIP_END = "clipEnd"
KIND_MARKER = "marker"
KIND_REGION_IN = "regionIn"
KIND_REGION_OUT = "regionOut"
KIND_SEQUENCE_START = "sequenceStart"
KIND_SEQUENCE_END = "sequenceEnd"
KIND_KEYFRAME = "keyframe"
KIND_GRID = "grid"

PRIORITY: dict[str, int] = {
    KIND_PLAYHEAD: 0,
    KIND_CLIP_START: 1,
    KIND_CLIP_END: 1,
    KIND_MARKER: 2,
    KIND_KEYFRAME: 3,
    KIND_REGION_IN: 4,
    KIND_REGION_OUT: 4,
    KIND_SEQUENCE_START: 5,
    KIND_SEQUENCE_END: 5,
    KIND_GRID: 6,
}

# Tolerancia padrao: 8 px de tela (secao 5 do plano).
DEFAULT_THRESHOLD_PX = 8.0


def _num(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(result):
        return float(default)
    return result


@dataclass(frozen=True)
class SnapTarget:
    """Um ponto de encaixe candidato."""

    time: float
    kind: str
    ref: str = ""

    @property
    def priority(self) -> int:
        return PRIORITY.get(self.kind, 99)


@dataclass(frozen=True)
class SnapResult:
    """Resposta do ima. `snapped=False` -> `time` e o proprio candidato."""

    time: float
    snapped: bool
    target: Optional[SnapTarget] = None
    delta: float = 0.0
    threshold: float = 0.0

    @property
    def kind(self) -> str:
        return self.target.kind if self.target else ""

    @property
    def ref(self) -> str:
        return self.target.ref if self.target else ""


class SnapEngine:
    """Resolve posicoes contra uma lista de alvos.

    O motor NAO guarda os alvos: quem chama monta a lista do estado atual
    (`collect_targets`) e passa a cada `resolve`. Guardar alvos aqui criaria
    estado duplicado do projeto -- a segunda fonte de verdade que este
    trabalho existe para eliminar.
    """

    __slots__ = ("_threshold_px",)

    def __init__(self, threshold_px: Any = DEFAULT_THRESHOLD_PX) -> None:
        self.threshold_px = threshold_px

    # -- configuracao -------------------------------------------------
    @property
    def threshold_px(self) -> float:
        return self._threshold_px

    @threshold_px.setter
    def threshold_px(self, value: Any) -> None:
        self._threshold_px = max(0.0, _num(value, DEFAULT_THRESHOLD_PX))

    def threshold_seconds(self, px_per_second: Any) -> float:
        """Pixels -> segundos, com o zoom atual (secao 5).

        Zoom distante -> tolerancia temporal maior; zoom proximo -> menor. A
        sensacao do mouse continua a mesma, que e o ponto.
        """
        zoom = _num(px_per_second, 0.0)
        if zoom <= 0.0:
            return 0.0
        return self._threshold_px / zoom

    # -- resolucao ----------------------------------------------------
    def resolve(
        self,
        candidate: Any,
        targets: Sequence[SnapTarget] = (),
        *,
        px_per_second: Any = 0.0,
        threshold_seconds: Optional[float] = None,
        enabled: bool = True,
        min_time: float = 0.0,
        offset: float = 0.0,
    ) -> SnapResult:
        """Onde o candidato cai.

        `offset` e a distancia entre a BORDA que o usuario arrasta e a
        posicao que ela controla: ao arrastar a borda direita de um clipe, o
        alvo natural e o fim, nao o inicio. Sem `offset` o ima tentaria
        encaixar o inicio do clipe no fim do vizinho e o resultado sairia
        deslocado pelo comprimento inteiro do clipe.
        """
        position = max(min_time, _num(candidate))
        if not enabled:
            return SnapResult(time=position, snapped=False)

        limit = (
            self.threshold_seconds(px_per_second)
            if threshold_seconds is None
            else max(0.0, _num(threshold_seconds))
        )
        if limit <= 0.0:
            return SnapResult(time=position, snapped=False, threshold=0.0)

        best: Optional[SnapTarget] = None
        best_distance = limit
        best_priority = 99
        for target in targets:
            time = _num(target.time, -1.0)
            if time < 0.0:
                continue
            # O alvo vale para a BORDA: comparamos com a borda, nao com a
            # posicao de referencia.
            distance = abs(time - (position + offset))
            if distance > limit:
                continue
            priority = target.priority
            if distance < best_distance - 1e-9 or (
                abs(distance - best_distance) <= 1e-9 and priority < best_priority
            ):
                best, best_distance, best_priority = target, distance, priority

        if best is None:
            return SnapResult(time=position, snapped=False, threshold=limit)
        resolved = max(min_time, best.time - offset)
        return SnapResult(
            time=resolved,
            snapped=True,
            target=best,
            delta=resolved - position,
            threshold=limit,
        )

    def snap_time(
        self,
        candidate: Any,
        targets: Sequence[SnapTarget] = (),
        *,
        px_per_second: Any = 0.0,
        enabled: bool = True,
    ) -> float:
        """Atalho: so o tempo resolvido (o caminho quente do arrasto)."""
        return self.resolve(
            candidate, targets, px_per_second=px_per_second, enabled=enabled
        ).time


def collect_targets(
    spans: Iterable[Tuple[str, str, float, float]] = (),
    *,
    playhead: Optional[float] = None,
    markers: Iterable[Tuple[str, float]] = (),
    region: Optional[Tuple[Optional[float], Optional[float]]] = None,
    sequence_end: Optional[float] = None,
    keyframes: Iterable[Tuple[str, float]] = (),
    grid_step: float = 0.0,
    grid_end: float = 0.0,
    skip: Iterable[str] = (),
    edges: Tuple[str, ...] = ("start", "end"),
    with_sequence_start: bool = True,
) -> list[SnapTarget]:
    """Monta os alvos do estado atual da timeline (secao 4).

    `spans` e `(clipId, track, inicio, fim)` -- tupla simples de proposito:
    o motor nao precisa conhecer o dicionario do clipe, e assim o mesmo
    codigo serve para o nucleo e para o teste puro.

    `skip` exclui o proprio clipe arrastado: sem isso ele se encaixaria em
    si mesmo e o arrasto nao sairia do lugar.
    """
    ignored = set(skip)
    targets: list[SnapTarget] = []
    if with_sequence_start:
        targets.append(SnapTarget(0.0, KIND_SEQUENCE_START))
    if playhead is not None:
        targets.append(SnapTarget(max(0.0, _num(playhead)), KIND_PLAYHEAD, "playhead"))
    for clip_id, _track, start, end in spans:
        if clip_id in ignored:
            continue
        begin = max(0.0, _num(start))
        finish = max(begin, _num(end, begin))
        if "start" in edges:
            targets.append(SnapTarget(begin, KIND_CLIP_START, clip_id))
        if "end" in edges:
            targets.append(SnapTarget(finish, KIND_CLIP_END, clip_id))
    for marker_id, time in markers:
        targets.append(SnapTarget(max(0.0, _num(time)), KIND_MARKER, str(marker_id)))
    if region:
        region_in, region_out = region
        if region_in is not None:
            targets.append(SnapTarget(max(0.0, _num(region_in)), KIND_REGION_IN, "in"))
        if region_out is not None:
            targets.append(SnapTarget(max(0.0, _num(region_out)), KIND_REGION_OUT, "out"))
    if sequence_end is not None and _num(sequence_end) > 0.0:
        targets.append(SnapTarget(_num(sequence_end), KIND_SEQUENCE_END, "end"))
    for key_id, time in keyframes:
        targets.append(SnapTarget(max(0.0, _num(time)), KIND_KEYFRAME, str(key_id)))
    step = _num(grid_step, 0.0)
    if step > 0.0:
        total = max(step, _num(grid_end, 0.0))
        count = int(total / step)
        # Teto defensivo: grade com passo minusculo e duracao longa geraria
        # milhares de alvos por movimento de mouse.
        for index in range(1, min(count, 2000) + 1):
            targets.append(SnapTarget(index * step, KIND_GRID, ""))
    return targets
