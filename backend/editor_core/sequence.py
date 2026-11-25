"""Sequence — o que a timeline TOCA em cada instante (FASE A do player).

Modulo puro, sem Qt e sem FFmpeg: recebe os clipes ja resolvidos (os mesmos
dicionarios que o controlador da timeline publica para o QML) e responde
perguntas de tempo:

    em t = 3,2 s, qual clipe esta na tela?
    em que ponto do ARQUIVO esse clipe esta?
    t esta num vazio?

Existe separado do `PlayerController` porque a regra que erra e sempre a
mesma — sobreposicao, vazio, velocidade — e ela tem de ser provavel por
teste puro, sem abrir audio nem video. O controlador so obedece: pergunta
ao `Sequence` e manda o `QMediaPlayer` para o ponto certo.

Convencoes (as mesmas do resto do nucleo):

* Intervalos sao **semiabertos** `[inicio, fim)`. Dois clipes que apenas se
  tocam nao disputam o mesmo instante — sem isso o quadro da emenda pisca
  duas vezes e o "qual clipe esta ativo" fica ambiguo.
* O tempo da timeline e o tempo de SAIDA (o que o usuario ve). O tempo de
  origem (posicao dentro do arquivo) e `sourceStart + (t - inicio) * speed`.
* Camadas visuais: `overlay` desenha por cima de `video`. Texto nao entra
  aqui — o player nao desenha texto (isso e do render).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence as SequenceT

from .time_model import DEFAULT_FPS, EPSILON, normalize_fps

# Ordem de empilhamento visual, do FUNDO para o topo. O ultimo que cobre o
# instante e o que aparece.
VISUAL_LAYERS: tuple[str, ...] = ("video", "overlay")

# Trilhas que so carregam som.
AUDIO_LAYERS: tuple[str, ...] = ("voice", "music", "sfx")

# Tipos de arquivo que o player consegue abrir. `image` fica de fora de
# proposito: o QMediaPlayer nao sustenta um quadro parado como fonte, entao
# uma imagem vira vazio para o player (e aparece no render, que e quem sabe
# desenha-la).
PLAYABLE_KINDS: frozenset[str] = frozenset({"video", "audio"})


def _num(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


@dataclass(frozen=True)
class SequenceClip:
    """Um clipe da timeline, no vocabulario do player."""

    clip_id: str
    track: str
    asset_id: str
    kind: str
    start: float
    end: float
    source_start: float
    source_end: float
    speed: float = 1.0
    muted: bool = False
    volume: float = 1.0
    audio_linked: bool = True
    label: str = ""

    @property
    def output_duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def source_duration(self) -> float:
        return max(0.0, self.source_end - self.source_start)

    @property
    def playable(self) -> bool:
        """Tem arquivo que o player abre?"""
        return bool(self.asset_id) and self.kind in PLAYABLE_KINDS

    @property
    def has_audio(self) -> bool:
        """O som DESTE clipe entra na previa?"""
        if self.muted or self.volume <= 0.0:
            return False
        if self.kind == "audio":
            return True
        return self.kind == "video" and self.audio_linked

    def covers(self, time: float) -> bool:
        return self.start - EPSILON <= time < self.end - EPSILON

    def source_at(self, time: float) -> float:
        """Posicao dentro do ARQUIVO para um instante da timeline."""
        speed = self.speed or 1.0
        return self.source_start + (time - self.start) * speed

    def timeline_at(self, source_time: float) -> float:
        """Inverso de `source_at`."""
        speed = self.speed or 1.0
        return self.start + (source_time - self.source_start) / speed

    def remaining(self, time: float) -> float:
        return max(0.0, self.end - time)


def clip_from_mapping(raw: Dict[str, Any]) -> Optional[SequenceClip]:
    """Converte o dicionario que o controlador publica para o QML.

    Aceita tanto o formato do controlador (`timelineStart`/`timelineEnd`/
    `sourceStart`/`outputDuration`) quanto o do projeto cru (`timelineStart`
    + `duration` + `speed`). Devolve `None` para o que nao tem tempo valido:
    um clipe sem duracao nao pode virar candidato a tocar.
    """
    if not isinstance(raw, dict):
        return None
    clip_id = str(raw.get("clipId") or "")
    if not clip_id:
        return None
    track = str(raw.get("track") or "")
    speed = _num(raw.get("speed"), 1.0) or 1.0
    start = _num(raw.get("timelineStart"), 0.0)
    source_start = _num(raw.get("sourceStart"), 0.0)
    source_end = _num(raw.get("sourceEnd"), 0.0)
    duration = _num(raw.get("duration"), 0.0)
    if duration <= 0.0:
        duration = max(0.0, source_end - source_start)

    end = raw.get("timelineEnd")
    if end is None:
        end = start + duration / speed
    end = _num(end, start + duration / speed)
    if end <= start:
        return None

    return SequenceClip(
        clip_id=clip_id,
        track=track,
        asset_id=str(raw.get("assetId") or ""),
        kind=str(raw.get("kind") or ""),
        start=start,
        end=end,
        source_start=source_start,
        source_end=source_end or source_start + duration,
        speed=speed,
        muted=bool(raw.get("muted", False)),
        volume=_num(raw.get("volume"), 1.0),
        audio_linked=bool(raw.get("audioLinked", True)),
        label=str(raw.get("label") or ""),
    )


class Sequence:
    """Os clipes da timeline, ordenados e prontos para consulta por tempo."""

    def __init__(
        self,
        clips: Iterable[SequenceClip],
        *,
        duration: float = 0.0,
        fps: Any = DEFAULT_FPS,
    ) -> None:
        self.fps = normalize_fps(fps)
        self.clips: List[SequenceClip] = sorted(
            clips, key=lambda clip: (clip.start, clip.end, clip.clip_id)
        )
        # A duracao declarada nunca encolhe por causa dos clipes: um vazio no
        # fim da V1 e conteudo legitimo (o usuario pos o clipe mais a frente).
        self.duration = max([_num(duration, 0.0)] + [clip.end for clip in self.clips])

    # -- construcao -----------------------------------------------------
    @classmethod
    def from_tracks(
        cls,
        tracks: SequenceT[Dict[str, Any]],
        *,
        duration: float = 0.0,
        fps: Any = DEFAULT_FPS,
    ) -> "Sequence":
        """`tracks` = o mesmo `QVariantList` que a timeline mostra."""
        clips: List[SequenceClip] = []
        for track in tracks or []:
            if not isinstance(track, dict):
                continue
            for raw in track.get("clips") or []:
                clip = clip_from_mapping(raw)
                if clip is not None:
                    clips.append(clip)
        return cls(clips, duration=duration, fps=fps)

    @classmethod
    def from_project(cls, project: Dict[str, Any]) -> "Sequence":
        """Direto do `project.json` (testes e uso fora do Qt)."""
        settings = project.get("settings") or {}
        assets = {
            str(asset.get("assetId")): asset
            for asset in project.get("assets") or []
            if isinstance(asset, dict)
        }
        clips: List[SequenceClip] = []
        for raw in project.get("clips") or []:
            if not isinstance(raw, dict):
                continue
            asset = assets.get(str(raw.get("assetId") or ""), {})
            clip = clip_from_mapping(
                {
                    **raw,
                    "kind": asset.get("kind")
                    or ("text" if raw.get("track") in ("text", "caption") else ""),
                }
            )
            if clip is not None:
                clips.append(clip)
        return cls(clips, duration=_num(project.get("duration"), 0.0), fps=settings.get("fps"))

    # -- consultas ------------------------------------------------------
    def is_empty(self) -> bool:
        return not self.clips

    def clamp(self, time: Any) -> float:
        return max(0.0, min(_num(time, 0.0), self.duration))

    def visual_at(self, time: float) -> Optional[SequenceClip]:
        """O clipe que aparece na tela em `time` (topo do empilhamento)."""
        found: Optional[SequenceClip] = None
        found_layer = -1
        for clip in self.clips:
            if clip.track not in VISUAL_LAYERS or not clip.covers(time):
                continue
            layer = VISUAL_LAYERS.index(clip.track)
            # `>=` de proposito: dois overlays no mesmo instante — o ultimo
            # da lista ordenada (por inicio) ganha, e a escolha e estavel.
            if layer >= found_layer:
                found, found_layer = clip, layer
        return found

    def audio_at(self, time: float) -> List[SequenceClip]:
        """Fontes de som audiveis em `time`, na ordem em que entram."""
        return [clip for clip in self.clips if clip.has_audio and clip.covers(time)]

    def playable_at(self, time: float) -> Optional[SequenceClip]:
        """O clipe que o player deve carregar em `time`.

        Preferencia: a camada visual (leva imagem e som juntos). Se o
        instante e um vazio de imagem mas tem som (trilha de musica num
        trecho sem video), toca o som — senao a previa fica muda onde a
        exportacao tem audio.
        """
        visual = self.visual_at(time)
        if visual is not None and visual.playable:
            return visual
        for clip in self.audio_at(time):
            if clip.playable:
                return clip
        return None

    def is_gap(self, time: float) -> bool:
        """Vazio de IMAGEM: nada visual cobre o instante."""
        return self.visual_at(time) is None

    def boundaries(self) -> List[float]:
        """Todos os instantes em que algo muda, em ordem."""
        times = {0.0, self.duration}
        for clip in self.clips:
            times.add(clip.start)
            times.add(clip.end)
        return sorted(t for t in times if t >= 0.0)

    def next_boundary(self, time: float) -> Optional[float]:
        """Proximo instante de mudanca DEPOIS de `time`."""
        for boundary in self.boundaries():
            if boundary > time + EPSILON:
                return boundary
        return None

    def end_of(self, clip: SequenceClip) -> float:
        return clip.end

    def at_end(self, time: float) -> bool:
        return time >= self.duration - EPSILON

    def describe(self, time: float) -> Dict[str, Any]:
        """Fotografia do instante — debug e teste."""
        visual = self.visual_at(time)
        return {
            "time": round(time, 6),
            "duration": round(self.duration, 6),
            "gap": visual is None,
            "clipId": visual.clip_id if visual else "",
            "track": visual.track if visual else "",
            "sourceTime": round(visual.source_at(time), 6) if visual else 0.0,
            "audio": [clip.clip_id for clip in self.audio_at(time)],
        }
