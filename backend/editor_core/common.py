# Gerado pela divisao de editor_suite.py -- nao editar a mao sem motivo.
# Reune constantes, modelos Pydantic e funcoes auxiliares compartilhadas
# pelos mixins de backend/editor_core/.

"""Maestro Editor IA: timeline local, voz privada e copiloto por Ollama.

O modulo e deliberadamente isolado do pipeline generativo. Ele nao carrega
modelos na importacao e nao usa a GPU ate uma acao explicita do usuario.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unicodedata
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Literal, Optional, Tuple

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from editor_core.effects_registry import EFFECTS as EFFECTS
from editor_core.audio_registry import MAX_AUDIO_EFFECTS as MAX_AUDIO_EFFECTS
from editor_core.submix import BUS_POR_TIPO as _BUS_POR_TIPO
from editor_core.render_graph import EFFECT_RANGES as EFFECT_RANGES
from editor_core.transitions_registry import (
    ALIGNMENTS as TRANSITION_ALIGNMENTS,
    EASINGS as TRANSITION_EASINGS,
    LEGADOS_DIRECAO as TRANSITION_LEGADOS_DIRECAO,
    normalize_transition_v2,
)

from capcut_handoff import CapCutHandoffError, create_capcut_local_handoff
from voice_providers import (
    ElevenLabsVoiceProvider,
    PERFORMANCE_DIRECTIONS,
    VoiceProviderError,
    VoiceSettings,
    resolve_chatterbox_settings,
)


SCHEMA_VERSION = 1
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MEDIA_SUFFIXES = VIDEO_SUFFIXES | AUDIO_SUFFIXES | IMAGE_SUFFIXES
# Item 122: "caption" e a faixa PROPRIA de legendas, separada de "text"
# (cartoes de texto do usuario). As duas sao midia de texto para o render,
# mas vivem em faixas distintas -- como o caption track do Premiere.
TRACKS = {"video", "voice", "music", "sfx", "text", "overlay", "caption"}
# Onda 6: logo, marca d'agua, sticker e desenho sao uma trilha propria,
# empilhada sobre o video base (filtro `overlay` do FFmpeg). A posicao e
# normalizada -- fracao do espaco livre do quadro -- entao a mesma marca
# d'agua cai no mesmo lugar em 1080p, QHD e 4K, sem recalcular nada quando
# o usuario troca a resolucao na exportacao.
OVERLAY_ANIMATIONS = ("none", "fade", "slide")
# --- trilhas (faixas) multiplas: base do NLE profissional (itens 8,12,14,20,165) ---
# Cada "track" e uma FAIXA concreta (V1, V2, A1, A2...). O campo `track` do
# clipe continua sendo o *tipo* (video/voice/music/sfx/text/overlay) para
# nao quebrar o render e a validacao de asset; `trackId` aponta para a faixa.
TRACK_KINDS = ("video", "voice", "music", "sfx", "text", "overlay", "caption", "adjustment")
# Ordem de exibicao padrao (topo -> base da timeline) e dos indices.
# A faixa de ajuste (item 14) NAO entra aqui de proposito: ela e OPT-IN (o
# usuario cria quando precisa). Criar uma por padrao mudaria o grafo de todo
# projeto novo e de todo projeto antigo -- retrocompatibilidade primeiro.
DEFAULT_TRACK_ORDER = ("video", "overlay", "text", "voice", "music", "sfx")
_TRACK_KIND_DEFAULT_NAME = {
    "video": "V1",
    "overlay": "V2",
    "text": "T1",
    # Item 122: faixa de legendas (nao entra em DEFAULT_TRACK_ORDER: e criada
    # quando o usuario gera legendas, como a faixa de ajuste e opt-in).
    "caption": "C1",
    "voice": "A1",
    "music": "A2",
    "sfx": "A3",
    # Item 14: faixa de ajuste -- nao tem midia, aplica efeitos ao que
    # estiver ABAIXO dela. (O sufixo numerico e acrescentado por faixa:
    # "ADJ1", "ADJ2"... igual a V1/V2.)
    "adjustment": "ADJ1",
}
MAX_TRACKS = 64
# Itens 77/79: teto de efeitos na pilha de um clipe.
MAX_EFFECTS = 12
_TRACK_ID_RE = re.compile(r"^[A-Za-z0-9_:@.\-]{1,80}$")


def _track_payload(kind: str, index: int) -> Dict[str, Any]:
    """Faixa nova de um tipo (usada pelo padrao e pela faixa de legendas)."""
    return {
        "trackId": kind,
        "kind": kind,
        "name": _TRACK_KIND_DEFAULT_NAME[kind],
        "locked": False,
        "muted": False,
        "hidden": False,
        "solo": False,
        "targeted": True,
        # Mesa de audio (itens 58/59): ganho e pan por faixa.
        "volume": 1.0,
        "pan": 0.0,
        # Item 60: o audio desta faixa ja nasce roteado para o bus do
        # tipo (Voice -> Dialogue Bus, Music -> Music Bus, SFX ->
        # Effects Bus; o resto vai direto ao master).
        "submixId": _BUS_POR_TIPO.get(kind, "master"),
        "index": index,
    }


def _default_tracks() -> List[Dict[str, Any]]:
    """Seis faixas padrao (uma por tipo), compativel com o modelo antigo.

    O `trackId` de cada faixa padrao e igual ao proprio `kind` -- entao um
    projeto antigo (sem `tracks`) continua funcionando: o clipe com
    `track=="video"` cai na faixa `video`, que existe.
    """
    return [_track_payload(kind, index) for index, kind in enumerate(DEFAULT_TRACK_ORDER)]


def _safe_track_id(value: str, label: str = "Trilha") -> str:
    clean = str(value or "").strip()
    if not _TRACK_ID_RE.match(clean):
        raise EditorSuiteError("INVALID_ID", f"{label} invalida.", 400)
    return clean


def _media_category(kind: str) -> str:
    """Categoria de midia de uma faixa: video / audio / text / overlay.

    voice/music/sfx sao tipos de audio diferentes, mas a MESMA midia -- um
    clipe de audio pode mudar de A1 para A2. video/text/overlay sao categorias
    proprias. Usado para validar movimento de clipe entre faixas.
    """
    kind = str(kind)
    if kind == "video":
        return "video"
    if kind in ("voice", "music", "sfx"):
        return "audio"
    if kind == "text":
        return "text"
    if kind == "caption":
        # Item 122: legenda e categoria propria -- nao se move para uma faixa
        # de cartao de texto (nem o contrario), como no Premiere.
        return "caption"
    if kind == "overlay":
        return "overlay"
    return kind


DEFAULT_SEQUENCE_ID = "master"


def _sequence_duration(sequence: Dict[str, Any]) -> float:
    """Duracao de uma sequencia: maior fim entre os clipes (0 se vazia)."""
    from .render_graph import clip_output_duration

    fim = 0.0
    for clip in (sequence or {}).get("clips") or []:
        if not isinstance(clip, dict):
            continue
        fim = max(
            fim,
            _float(clip.get("timelineStart"), 0.0) + clip_output_duration(clip),
        )
    return fim


ASSISTANT_ACTIONS = {
    "rename_project",
    "trim_clip",
    "move_clip",
    "set_volume",
    "delete_clip",
    "add_text",
    # ondas 2 e 3: sem estas o copiloto nao e um editor, e um espectador.
    "split_clip",
    "set_speed",
    "add_transition",
    "clear_transition",
    "set_effect",
    "clear_effects",
    "reorder_clip",
}
ASSISTANT_TRANSITIONS = (
    "fade", "dissolve", "wipeleft", "wiperight", "wipeup", "wipedown",
    "slideleft", "pixelize", "circleopen",
)
ASSISTANT_EFFECTS = (
    "brightness", "contrast", "saturation", "temperature", "blur", "vignette",
)
TERMINAL_JOB_STATES = {"completed", "failed", "canceled", "interrupted"}
VOICE_PREVIEW_MAX_CHARS = 320
CHATTERBOX_MIN_FREE_VRAM_GB = 8.0

# --- exportacao: resolucao, FPS e container ------------------------------
# Antes a exportacao herdava cegamente width/height/fps do projeto: nao
# existia QHD nem 4K, o FPS precisava ser digitado em outro lugar e o
# arquivo saia sempre em MP4. A lista e a fonte unica de verdade -- o
# frontend monta os <select> a partir dela (GET /api/editor/export-options),
# entao nao ha risco de a interface oferecer algo que o FFmpeg nao faz.
EXPORT_RESOLUTIONS: List[Dict[str, Any]] = [
    {"id": "source", "label": "Igual ao projeto", "width": 0, "height": 0},
    {"id": "480p", "label": "SD 480p (854x480)", "width": 854, "height": 480},
    {"id": "720p", "label": "HD 720p (1280x720)", "width": 1280, "height": 720},
    {"id": "1080p", "label": "Full HD 1080p (1920x1080)", "width": 1920, "height": 1080},
    {"id": "qhd", "label": "QHD 2K 1440p (2560x1440)", "width": 2560, "height": 1440},
    {"id": "4k", "label": "4K UHD 2160p (3840x2160)", "width": 3840, "height": 2160},
]
# 120 e o teto pedido pelo usuario; 24/25/50 ficam para projeto cinematografico
# e para material de TV (PAL).
EXPORT_FPS_CHOICES: List[float] = [24.0, 25.0, 30.0, 50.0, 60.0, 90.0, 120.0]
EXPORT_CONTAINERS: List[Dict[str, Any]] = [
    {
        "id": "mp4",
        "label": "MP4",
        "extension": "mp4",
        "format": "mp4",
        "mediaType": "video/mp4",
    },
    {
        "id": "mkv",
        "label": "MKV",
        "extension": "mkv",
        "format": "matroska",
        "mediaType": "video/x-matroska",
    },
    {
        "id": "mov",
        "label": "MOV",
        "extension": "mov",
        "format": "mov",
        "mediaType": "video/quicktime",
    },
]
EXPORT_CONTAINER_IDS = {str(item["id"]) for item in EXPORT_CONTAINERS}

# --- exportacao: compressao ---------------------------------------------
# O usuario queria "diminuir o tamanho sem perder qualidade" e nao tinha
# NENHUMA opcao: a exportacao sempre saia em CRF 18 (praticamente sem perda,
# arquivo grande). A escada abaixo e o controle que faltava.
#
# CRF e a alavanca certa: e qualidade CONSTANTE, nao taxa fixa — o arquivo
# gasta bits onde a imagem precisa e economiza onde nao precisa. Por isso o
# "tamanho" de cada degrau e uma FAIXA, nao um numero: depende do conteudo
# (movimento, ruido, granulado). Quem precisa de tamanho exato usa o teto de
# tamanho, que vira `-maxrate`.
EXPORT_COMPRESSIONS: List[Dict[str, Any]] = [
    {
        "id": "original",
        "label": "Original — qualidade máxima",
        "crf": 18,
        "preset": "medium",
        "audioKbps": 192,
        "hint": "Sem perda visível. É o arquivo maior.",
    },
    {
        "id": "equilibrado",
        "label": "Equilibrado — recomendado",
        "crf": 22,
        "preset": "medium",
        "audioKbps": 160,
        "hint": "Cerca de 35% menor, sem perda que se note.",
    },
    {
        "id": "leve",
        "label": "Leve — para web e WhatsApp",
        "crf": 26,
        "preset": "slow",
        "audioKbps": 128,
        "hint": "Cerca de 60% menor. Ótimo para enviar e publicar.",
    },
    {
        "id": "minimo",
        "label": "Mínimo — cabe em qualquer lugar",
        "crf": 30,
        "preset": "slower",
        "audioKbps": 96,
        "hint": "Cerca de 75% menor. Aparece perda em cenas com movimento.",
    },
]
EXPORT_COMPRESSION_IDS = {str(item["id"]) for item in EXPORT_COMPRESSIONS}

# Faixa util de CRF no x264: 0 = sem perda (arquivo enorme), 51 = lixo.
EXPORT_CRF_MIN = 14
EXPORT_CRF_MAX = 34


class EditorSuiteError(RuntimeError):
    def __init__(self, code: str, message: str, status: int = 422, details: Any = None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="Novo projeto", min_length=1, max_length=120)
    width: int = Field(default=1920, ge=320, le=7680)
    height: int = Field(default=1080, ge=240, le=4320)
    fps: float = Field(default=30.0, ge=1.0, le=120.0)


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    width: Optional[int] = Field(default=None, ge=320, le=7680)
    height: Optional[int] = Field(default=None, ge=240, le=4320)
    fps: Optional[float] = Field(default=None, ge=1.0, le=120.0)
    stillImageDuration: Optional[float] = Field(default=None, ge=0.1, le=86400.0, allow_inf_nan=False)


class ProjectDuplicate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)


class GradePatch(BaseModel):
    """Onda 7: camada global de cor do projeto.

    Campos ausentes (None) mantem o valor atual -- o painel manda so o que
    mudou. `preset` e aplicado antes dos campos avulsos, entao da para
    escolher um preset e afinar um slider na mesma chamada.
    """

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    enabled: Optional[bool] = None
    preset: Optional[str] = Field(default=None, max_length=40)
    exposure: Optional[float] = Field(default=None, ge=-3.0, le=3.0)
    brightness: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    contrast: Optional[float] = Field(default=None, ge=0.0, le=2.0)
    saturation: Optional[float] = Field(default=None, ge=0.0, le=3.0)
    temperature: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    blur: Optional[float] = Field(default=None, ge=0.0, le=8.0)
    sharpen: Optional[float] = Field(default=None, ge=0.0, le=1.5)
    vignette: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    # Item 48: tone mapping (HDR/LOG/gamut -> SDR). "none" desliga.
    toneMap: Optional[str] = Field(default=None, max_length=24)
    # Itens 47/50/51/52: blocos de cor do painel Lumetri. Dicionarios livres --
    # normalizadores prendem os valores; pipeline de cor v2 recusa opções inválidas.
    colorManagement: Optional[Dict[str, Any]] = None
    curves: Optional[Dict[str, Any]] = None
    wheels: Optional[Dict[str, Any]] = None
    hslSecondary: Optional[Dict[str, Any]] = None
    # Item 208: LUT de entrada (.cube) + intensidade.
    lut: Optional[Dict[str, Any]] = None


class ClipEffect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Item 43: o catalogo deixou de ser uma lista fixa de seis nomes. O campo
    # aceita qualquer id do registro de efeitos (49 no total) e quem valida e
    # o registro -- assim o catalogo cresce sem tocar no modelo.
    type: str = Field(default="brightness", max_length=80)
    # Valor do efeito LEGADO (um parametro so). O teto antigo era 8; efeitos
    # do registro com faixa maior mandam por `params`.
    value: float = Field(default=0.0, ge=-64.0, le=64.0)
    # Item 43: efeito de varios parametros. Dicionario livre -- quem prende
    # cada valor na faixa e `effects_registry.normalize_effect_values`.
    params: Dict[str, float] = Field(default_factory=dict)
    # Item 77/79 (Effect Stack): a ordem da lista e a ordem da pilha e cada
    # efeito pode ser desligado SEM sair do modelo -- desligar nao e remover,
    # o usuario religa depois e o valor continua la.
    enabled: bool = True
    id: Optional[str] = Field(default=None, max_length=80)

    @field_validator("type")
    @classmethod
    def _tipo_conhecido(cls, valor: str) -> str:
        texto = str(valor or "").strip().lower()
        if texto in EFFECT_RANGES or texto in EFFECTS:
            return texto
        return "brightness"


class ClipAudioEffect(BaseModel):
    """Item 61: um efeito de audio na cadeia do clipe.

    Mesmo desenho do `ClipEffect`: a ordem da lista E a ordem da cadeia, e
    desligar nao e remover (o valor continua la para o usuario religar).
    Quem valida id e faixas e `audio_registry` -- assim o catalogo cresce sem
    tocar no modelo.
    """

    model_config = ConfigDict(extra="forbid")

    type: str = Field(default="compressor", max_length=80)
    # Dicionario livre: quem prende cada valor na faixa do parametro e
    # `audio_registry.normalize_audio_values`.
    params: Dict[str, float] = Field(default_factory=dict)
    enabled: bool = True
    id: Optional[str] = Field(default=None, max_length=80)

    @field_validator("type")
    @classmethod
    def _tipo_conhecido(cls, valor: str) -> str:
        from .audio_registry import AUDIO_EFFECTS

        texto = str(valor or "").strip().lower()
        return texto if texto in AUDIO_EFFECTS else "compressor"


class ClipTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Item 44: o catalogo deixou de ser uma lista fixa de nove nomes. O campo
    # continua aceitando string e quem valida e o registro de transicoes --
    # assim o catalogo cresce sem tocar no modelo, nomes antigos seguem
    # validos e nunca entra um tipo que o FFmpeg nao saiba executar.
    type: str = Field(default="cross_dissolve", max_length=80)
    duration: float = Field(default=0.6, gt=0.0, le=5.0)
    # Direcao so faz sentido em algumas familias; quem decide e o registro.
    direction: Optional[str] = Field(default=None, max_length=20)
    # Onde a transicao cai em relacao ao corte (ver `alignment_offset`).
    alignment: Literal["start", "center", "end"] = "end"
    easing: Literal[
        "linear", "ease_in", "ease_out", "ease_in_out", "ease_out_in", "hold"
    ] = "linear"
    params: Dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _expande_nome_legado(cls, dados: Any) -> Any:
        """`wiperight` (nome antigo) carrega a direcao DENTRO do nome.

        Sem isto o projeto salvo antes do item 44 trocaria de lado em
        silencio: `wiperight` vira a familia `wipe` e, sem direcao explicita,
        cairia no padrao `left`. O validador transforma o nome antigo em
        familia + direcao.
        """
        if not isinstance(dados, dict):
            return dados
        tipo = str(dados.get("type") or "").strip().lower()
        if tipo in TRANSITION_LEGADOS_DIRECAO and not dados.get("direction"):
            copia = dict(dados)
            copia["direction"] = TRANSITION_LEGADOS_DIRECAO[tipo]
            return copia
        return dados

    @field_validator("type")
    @classmethod
    def _tipo_do_registro(cls, valor: str) -> str:
        normalizado = normalize_transition_v2({"type": valor, "duration": 0.6})
        if normalizado is None:
            return "cross_dissolve"
        return normalizado["type"]

    @field_validator("direction")
    @classmethod
    def _direcao_conhecida(cls, valor: Optional[str]) -> Optional[str]:
        if valor is None:
            return None
        texto = str(valor).strip().lower()
        return texto or None

    @field_validator("alignment")
    @classmethod
    def _alinhamento_conhecido(cls, valor: str) -> str:
        texto = str(valor or "end").strip().lower()
        return texto if texto in TRANSITION_ALIGNMENTS else "end"

    @field_validator("easing")
    @classmethod
    def _easing_conhecido(cls, valor: str) -> str:
        texto = str(valor or "linear").strip().lower()
        return texto if texto in TRANSITION_EASINGS else "linear"


class DefaultTransition(BaseModel):
    """Item 88: transicao padrao do projeto (atalho de aplicar)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    type: str = Field(default="cross_dissolve", max_length=80)
    duration: float = Field(default=0.6, gt=0.0, le=5.0)
    direction: Optional[str] = Field(default=None, max_length=20)
    alignment: Literal["start", "center", "end"] = "end"
    easing: Literal[
        "linear", "ease_in", "ease_out", "ease_in_out", "ease_out_in", "hold"
    ] = "linear"


class ClipCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    track: Literal["video", "voice", "music", "sfx", "text", "overlay", "caption"]
    # Faixa concreta (V1, V2, A1...). Opcional: cai na faixa padrao do `track`.
    trackId: Optional[str] = Field(default=None, max_length=80)
    assetId: Optional[str] = Field(default=None, max_length=80)
    mediaComponent: Optional[Literal["audio"]] = None
    # Item 12: clipe ANINHADO -- referencia uma sequencia filha em vez de um
    # arquivo. O render expande a sequencia na posicao do clipe.
    sequenceId: Optional[str] = Field(default=None, max_length=80)
    text: Optional[str] = Field(default=None, max_length=2000)
    sourceStart: float = Field(default=0.0, ge=0.0, le=86400.0)
    sourceEnd: Optional[float] = Field(default=None, gt=0.0, le=86400.0)
    timelineStart: Optional[float] = Field(default=None, ge=0.0, le=86400.0)
    duration: Optional[float] = Field(default=None, gt=0.04, le=86400.0)
    volume: float = Field(default=1.0, ge=0.0, le=4.0)
    label: Optional[str] = Field(default=None, max_length=160)
    speed: float = Field(default=1.0, gt=0.05, le=16.0)
    # Item 18: time remapping. `reverse` toca o trecho de tras para a frente;
    # `freeze` segura o primeiro quadro (sourceStart) por toda a duracao.
    reverse: bool = False
    freeze: bool = False
    # Item 19: interpolacao de quadros em camera lenta. "sampling" (padrao),
    # "blending" (mistura), "optical_flow" (minterpolate mci) ou "ai" (usa o
    # melho local: cai em optical_flow, ja que nao ha modelo de IA embarcado).
    timeInterpolation: Literal["sampling", "blending", "optical_flow", "ai"] = (
        "sampling"
    )
    # Item 18: speed ramp por degraus. Cada ponto {t: segundos de SAIDA na
    # timeline do clipe, speed: fator}. O primeiro ponto deve ser t=0.
    speedRamp: Optional[List[Dict[str, float]]] = Field(default=None, max_length=16)
    # Itens 338/339: encaixe no quadro. False = "set to frame size" (escala
    # por inteiro, com barras); True = "scale to frame size" (preenche e apara).
    fillFrame: bool = False
    effects: Optional[List[ClipEffect]] = Field(default=None, max_length=MAX_EFFECTS)
    # Item 61: cadeia de audio do clipe (EQ, compressor, limitador...).
    audioEffects: Optional[List[ClipAudioEffect]] = Field(
        default=None, max_length=MAX_AUDIO_EFFECTS
    )
    transitionIn: Optional[ClipTransition] = None
    # Secao 22: A/V vinculado como estado explicito. Desvincular descarta o
    # audio embutido do video; o arquivo nao muda.
    audioLinked: bool = True
    audioStream: Optional[int] = Field(default=None, ge=0, le=255, strict=True)
    # Onda 6: so valem na trilha "overlay". `overlayX`/`overlayY` sao a fracao
    # do espaco livre (0 = encostado a esquerda/topo, 1 = a direita/base) e
    # `overlayScale` e a largura da sobreposicao como fracao do quadro.
    overlayX: Optional[float] = Field(default=None, ge=-1.0, le=2.0)
    overlayY: Optional[float] = Field(default=None, ge=-1.0, le=2.0)
    overlayScale: Optional[float] = Field(default=None, ge=0.02, le=2.0)
    overlayOpacity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    overlayRotation: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    overlayAnimation: Optional[Literal["none", "fade", "slide"]] = None


class ClipPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    # 1.5: permite mover um clipe entre trilhas compativeis por arrasto.
    track: Optional[Literal["video", "voice", "music", "sfx", "text", "overlay", "caption"]] = None
    # Faixa concreta de destino quando se move o clipe (item 8).
    trackId: Optional[str] = Field(default=None, max_length=80)
    sequenceId: Optional[str] = Field(default=None, max_length=80)
    sourceStart: Optional[float] = Field(default=None, ge=0.0, le=86400.0)
    sourceEnd: Optional[float] = Field(default=None, gt=0.0, le=86400.0)
    timelineStart: Optional[float] = Field(default=None, ge=0.0, le=86400.0)
    duration: Optional[float] = Field(default=None, gt=0.04, le=86400.0)
    volume: Optional[float] = Field(default=None, ge=0.0, le=4.0)
    muted: Optional[bool] = None
    # Trava de clipe: travado recusa mover/aparar/dividir/excluir/efeito.
    # So a propria trava pode mudar num clipe travado (para destravar).
    locked: Optional[bool] = None
    order: Optional[int] = Field(default=None, ge=0, le=10000)
    label: Optional[str] = Field(default=None, max_length=160)
    text: Optional[str] = Field(default=None, max_length=2000)
    speed: Optional[float] = Field(default=None, gt=0.05, le=16.0)
    reverse: Optional[bool] = None
    freeze: Optional[bool] = None
    timeInterpolation: Optional[
        Literal["sampling", "blending", "optical_flow", "ai"]
    ] = None
    speedRamp: Optional[List[Dict[str, float]]] = Field(default=None, max_length=16)
    fillFrame: Optional[bool] = None
    effects: Optional[List[ClipEffect]] = Field(default=None, max_length=MAX_EFFECTS)
    # Item 61: cadeia de audio do clipe.
    audioEffects: Optional[List[ClipAudioEffect]] = Field(
        default=None, max_length=MAX_AUDIO_EFFECTS
    )
    transitionIn: Optional[ClipTransition] = None
    # Secao 22: LINKED/UNLINKED do par audio+video.
    audioLinked: Optional[bool] = None
    audioStream: Optional[int] = Field(default=None, ge=0, le=255, strict=True)
    # Onda 6: ajustes da sobreposicao (ver ClipCreate).
    overlayX: Optional[float] = Field(default=None, ge=-1.0, le=2.0)
    overlayY: Optional[float] = Field(default=None, ge=-1.0, le=2.0)
    overlayScale: Optional[float] = Field(default=None, ge=0.02, le=2.0)
    overlayOpacity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    overlayRotation: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    overlayAnimation: Optional[Literal["none", "fade", "slide"]] = None
    # Fase 2 (itens 16/89/90) + item 17: keyframes de transform da sobreposicao.
    # Dicionario prop -> lista de {"t", "v", "type", "in", "out"} (tempo RELATIVO
    # ao clipe). Dicionario LIVRE de proposito: quem valida e
    # `keyframes.normalize_keyframes`, que prende as faixas, ordena e descarta
    # ponto torto -- uma animacao mal formada nao pode impedir a edicao.
    #
    # Tipar como `Dict[str, List[Dict[str, float]]]` (como estava) RECUSAVA o
    # campo "type": "ease-in" nao e float e o pydantic levantava
    # `1 validation error ... unable to parse string as a number`. Ou seja, o
    # caminho de ESCRITA (PATCH /clips/{id} e `setClipKeyframes`) nunca
    # funcionou -- os testes do nucleo nao passavam por ClipPatch e por isso
    # ficaram verdes. Achado pelo teste do painel (item 17).
    keyframes: Optional[Dict[str, Any]] = None
    autoReframe: Optional[Dict[str, Any]] = None
    # Itens 36-41: mascara e chroma key do clipe. Dicionarios livres --
    # quem valida e `mask_graph.normalize_mask`/`normalize_chroma_key`,
    # que nunca levantam: uma mascara torta nao pode impedir o render.
    mask: Optional[Dict[str, Any]] = None
    chromaKey: Optional[Dict[str, Any]] = None
    visualTransform: Optional[Dict[str, Any]] = None
    warp: Optional[Dict[str, Any]] = None
    # Pydantic exclui None do dump; sem estes sinalizadores nao ha como
    # remover um efeito ou transicao por PATCH.
    clearEffects: Optional[bool] = None
    clearTransition: Optional[bool] = None
    clearMask: Optional[bool] = None
    clearChromaKey: Optional[bool] = None
    clearVisualTransform: Optional[bool] = None
    clearWarp: Optional[bool] = None
    # Item 61: limpar a cadeia de audio por PATCH (Pydantic exclui None).
    clearAudioEffects: Optional[bool] = None


# Item 83/84: grupos de atributos que podem ser copiados, colados e removidos
# entre clipes. Separar por grupo e o que permite colar so o audio ou so a
# cor -- colar tudo sempre, como um "duplicar clipe", nao e util.
ATTRIBUTE_GROUPS = ("effects", "transform", "audio", "speed", "text")


class ClipPasteAttributes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    sourceClipId: str = Field(min_length=1, max_length=80)
    targetClipIds: List[str] = Field(min_length=1, max_length=200)
    # None = todos os grupos do clipe de origem.
    groups: Optional[List[Literal["effects", "transform", "audio", "speed", "text"]]] = None


class ClipRemoveAttributes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    groups: List[Literal["effects", "transform", "audio", "speed"]] = Field(
        min_length=1, max_length=5
    )


class ClipDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)


class ClipSplit(BaseModel):
    """1.1: corta um clipe na posicao informada, na timeline."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    atSeconds: float = Field(ge=0.0, le=86400.0)


class ClipReorder(BaseModel):
    """1.5: reordena a trilha de video em uma unica revisao."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    track: Literal["video", "voice", "music", "sfx", "text", "overlay", "caption"] = "video"
    clipIds: List[str] = Field(min_length=1, max_length=2000)


class ClipRipple(BaseModel):
    """Ripple delete: exclui o clipe e fecha o buraco (secao 15).

    `tracks` existe para o caso A/V: um clipe de video carrega o proprio
    audio, mas quando o usuario mantem uma trilha de audio separada que
    acompanha a imagem, ele diz quais trilhas andam junto. O padrao e so a
    trilha do clipe -- mexer em trilha alheia sem pedir seria surpresa.
    """

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipIds: Optional[List[str]] = Field(default=None, min_length=1, max_length=2000)
    useSyncLock: bool = False
    tracks: Optional[List[Literal["video", "voice", "music", "sfx", "text", "overlay", "caption"]]] = (
        Field(default=None, max_length=6)
    )


class ClipEdgeTrim(BaseModel):
    """Aparar uma borda no tempo de saida, preservando os outros clipes."""

    model_config = ConfigDict(extra="forbid")
    expectedRevision: int = Field(ge=1)
    edge: Literal["start", "end"]
    atSeconds: float = Field(ge=0.0, le=86400.0)


class ClipRippleTrim(BaseModel):
    """Aparar uma borda mantendo o inicio do clipe e deslocando acompanhantes."""

    model_config = ConfigDict(extra="forbid")
    expectedRevision: int = Field(ge=1)
    edge: Literal["start", "end"]
    atSeconds: float = Field(ge=0.0, le=86400.0)
    useSyncLock: bool = True


class GapRipple(BaseModel):
    """Ripple delete de um VAZIO: tudo depois dele anda para tras."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    track: Literal["video", "voice", "music", "sfx", "text", "overlay", "caption"]
    trackId: Optional[str] = Field(default=None, max_length=80)
    compositionPath: Optional[List[str]] = Field(default=None, min_length=1, max_length=2000)
    useSyncLock: bool = False
    atSeconds: float = Field(ge=0.0, le=86400.0)


class ClipExtractRange(BaseModel):
    """Extract de um INTERVALO (item 24): remove [atSeconds, atSeconds +
    duration) das trilhas e fecha o vazio (ripple). E o "delete frase"
    da edicao por texto e a base do paper edit, fillers e silencio."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    compositionPath: Optional[List[str]] = Field(default=None, min_length=1, max_length=2000)
    trackIds: Optional[List[str]] = Field(default=None, min_length=1, max_length=2000)
    useSyncLock: bool = False
    atSeconds: float = Field(ge=0.0, le=86400.0)
    duration: float = Field(gt=0.0, le=86400.0)
    tracks: Optional[
        List[Literal["video", "voice", "music", "sfx", "text", "overlay", "caption"]]
    ] = Field(default=None, max_length=6)


class ClipInsert(BaseModel):
    """Insert edit: insere empurrando o que ja estava (padrao do Premiere)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    compositionPath: Optional[List[str]] = Field(default=None, min_length=1, max_length=2000)
    entryAtEnd: bool = False
    rootAtSeconds: Optional[float] = Field(default=None, ge=0, le=86400)
    atSeconds: float = Field(default=0.0, ge=0.0, le=86400.0)
    track: Literal["video", "voice", "music", "sfx", "text", "overlay", "caption"]
    # Faixa concreta (V1, V2, A1...). Opcional: cai na faixa padrao do `track`.
    trackId: Optional[str] = Field(default=None, max_length=80)
    useSyncLock: bool = False
    assetId: Optional[str] = Field(default=None, max_length=80)
    mediaComponent: Optional[Literal["audio"]] = None
    audioStream: Optional[int] = Field(default=None, ge=0, le=255, strict=True)
    text: Optional[str] = Field(default=None, max_length=2000)
    # Item 146 (Source In/Out): recorte do arquivo de origem. None = arquivo
    # inteiro (comportamento anterior preservado).
    sourceStart: Optional[float] = Field(default=None, ge=0.0, le=86400.0)
    sourceEnd: Optional[float] = Field(default=None, gt=0.0, le=86400.0)
    duration: Optional[float] = Field(default=None, gt=0.04, le=86400.0)
    volume: float = Field(default=1.0, ge=0.0, le=4.0)
    label: Optional[str] = Field(default=None, max_length=160)
    speed: float = Field(default=1.0, gt=0.05, le=16.0)


class ClipOverwrite(ClipInsert):
    """Overwrite edit: coloca por cima, aparando o que colidir."""


class SourceAVAssembly(ClipInsert):
    """Explicit core transaction for a visual member and its original audio."""

    track: Literal["video"] = "video"
    mediaComponent: None = None
    audioTrackId: str = Field(min_length=1, max_length=80)
    audioStream: int = Field(default=0, ge=0, le=255, strict=True)
    mode: Literal["insert", "overwrite"] = "insert"


class TrackCreate(BaseModel):
    """Cria uma faixa (item 8: trilhas de video/audio ilimitadas)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    kind: Literal["video", "voice", "music", "sfx", "text", "overlay", "caption", "adjustment"]
    name: Optional[str] = Field(default=None, max_length=40)
    # Posicao de insercao na ordem de exibicao; None = no fim.
    index: Optional[int] = Field(default=None, ge=0, le=1000)
    # Itens 58/59 (mesa de audio): ganho e pan da faixa. O ganho da faixa
    # MULTIPLICA o do clipe (o clipe continua sendo o ajuste fino).
    volume: Optional[float] = Field(default=None, ge=0.0, le=4.0)
    pan: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    # Itens 42/74: modo de mescla inicial da faixa.
    blendMode: Optional[str] = Field(default=None, max_length=24)
    # Itens 14/80: efeitos da faixa (pilha com id/enabled, como a do clipe).
    effects: Optional[List[Dict[str, Any]]] = None
    # Item 60: bus para onde o audio da faixa vai (Voice -> Dialogue Bus).
    submixId: Optional[str] = Field(default=None, max_length=32)


class TrackPatch(BaseModel):
    """Estado da faixa: nome e locks (item 8)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: Optional[str] = Field(default=None, max_length=40)
    locked: Optional[bool] = None
    muted: Optional[bool] = None
    hidden: Optional[bool] = None
    solo: Optional[bool] = None
    targeted: Optional[bool] = None
    syncLock: Optional[bool] = None
    # Reordenar a faixa na timeline.
    index: Optional[int] = Field(default=None, ge=0, le=1000)
    # Itens 58/59: ganho e pan da faixa (mesa de audio).
    volume: Optional[float] = Field(default=None, ge=0.0, le=4.0)
    pan: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    # Itens 42/74: modo de mescla da faixa (normal, multiply, screen...).
    blendMode: Optional[str] = Field(default=None, max_length=24)
    # Itens 14/80: efeitos da FAIXA. Numa faixa `adjustment` eles se aplicam
    # a tudo que esta abaixo; numa faixa comum, ao proprio conteudo dela.
    effects: Optional[List[Dict[str, Any]]] = None
    # Item 60: para qual bus esta faixa manda o audio dela.
    submixId: Optional[str] = Field(default=None, max_length=32)
    trackMatte: Optional[Dict[str, Any]] = None
    clearTrackMatte: Optional[bool] = None


class SubmixCreate(BaseModel):
    """Cria um bus de submixagem (item 60)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    # O id entra no rotulo do grafo (`[bus_dialogue]`), entao e um slug.
    id: Optional[str] = Field(default=None, max_length=32)
    name: Optional[str] = Field(default=None, max_length=40)
    kind: Literal["voice", "music", "sfx", "video", "text", "overlay", "caption", "adjustment"] = "voice"
    # Itens 58/59 aplicados ao bus: o fader da categoria inteira.
    volume: Optional[float] = Field(default=None, ge=0.0, le=4.0)
    pan: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    muted: Optional[bool] = None
    solo: Optional[bool] = None
    # Para qual bus este manda o que recebeu (bus alimenta bus).
    output: Optional[str] = Field(default=None, max_length=32)
    # Item 61 aplicado ao bus: a cadeia da categoria inteira.
    effects: Optional[List[Dict[str, Any]]] = None


class SubmixPatch(BaseModel):
    """Ajusta um bus: fader, pan, mudo, solo, destino e cadeia."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: Optional[str] = Field(default=None, max_length=40)
    volume: Optional[float] = Field(default=None, ge=0.0, le=4.0)
    pan: Optional[float] = Field(default=None, ge=-1.0, le=1.0)
    muted: Optional[bool] = None
    solo: Optional[bool] = None
    output: Optional[str] = Field(default=None, max_length=32)
    effects: Optional[List[Dict[str, Any]]] = None


class TrackRouteSubmix(BaseModel):
    """Encaminha uma faixa para um bus (item 60)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    trackId: str = Field(min_length=1, max_length=80)
    submixId: str = Field(min_length=1, max_length=32)


class TrackDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)


class ClipMoveTrack(BaseModel):
    """Move um clipe para outra faixa (mantem o tipo de midia)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    trackId: str = Field(min_length=1, max_length=80)
    timelineStart: Optional[float] = Field(default=None, ge=0.0, le=86400.0)


class ClipJoin(BaseModel):
    """Junta trechos compativeis num clipe so (secao 10)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipIds: List[str] = Field(min_length=2, max_length=2000)


# Item 22: tipos de marcador. `clip` carrega `clipId` (marcador do clipe, e nao
# da sequencia) e acompanha o clipe quando ele e movido no tempo.
MARKER_KINDS = (
    "sequence",
    "clip",
    "chapter",
    "comment",
    "todo",
    "ai",
    "sync",
    "review",
)

# Item 376: estado de um marcador de revisao.
MARKER_STATUSES = (
    "pending",
    "approved",
    "changes",
    "rejected",
)


class MarkerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    time: float = Field(ge=0.0, le=86400.0)
    label: Optional[str] = Field(default=None, max_length=80)
    color: Optional[str] = Field(default=None, max_length=20)
    kind: Literal[MARKER_KINDS] = "sequence"  # type: ignore[valid-type]
    duration: Optional[float] = Field(default=None, gt=0.0, le=86400.0)
    description: Optional[str] = Field(default=None, max_length=2000)
    # Marcador de clipe: sem `clipId` o marcador e da SEQUENCIA.
    clipId: Optional[str] = Field(default=None, max_length=80)
    url: Optional[str] = Field(default=None, max_length=2048)
    # Item 376: marcador de revisao (review) tem estado de aprovacao.
    status: Optional[Literal["pending", "approved", "changes", "rejected"]] = None


class MarkerPatch(BaseModel):
    """Edição de um marcador existente (item 22: nome, cor, descrição...)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    time: Optional[float] = Field(default=None, ge=0.0, le=86400.0)
    label: Optional[str] = Field(default=None, max_length=80)
    color: Optional[str] = Field(default=None, max_length=20)
    kind: Optional[Literal[MARKER_KINDS]] = None  # type: ignore[valid-type]
    duration: Optional[float] = Field(default=None, gt=0.0, le=86400.0)
    description: Optional[str] = Field(default=None, max_length=2000)
    url: Optional[str] = Field(default=None, max_length=2048)
    status: Optional[Literal["pending", "approved", "changes", "rejected"]] = None
    clearDuration: Optional[bool] = None


class ProjectNotes(BaseModel):
    """Item 374: anotacoes livres do projeto."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    notes: str = Field(default="", max_length=20000)


class CacheClear(BaseModel):
    """Item 359: limpa caches de midia (miniaturas, waveforms, proxies)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    scope: Literal["thumbnails", "waveforms", "proxies", "all"] = "all"


class MergeExternalAudio(BaseModel):
    """Item 341: casa um audio externo com o clipe de camera (por waveform)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipId: str = Field(min_length=1, max_length=80)
    assetId: str = Field(min_length=1, max_length=80)


class RegionPatch(BaseModel):
    """Regiao In/Out: alvo de encaixe e area de preview."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    regionIn: Optional[float] = Field(default=None, ge=0.0, le=86400.0)
    regionOut: Optional[float] = Field(default=None, ge=0.0, le=86400.0)


class ProjectRestore(BaseModel):
    """1.2: desfazer/refazer por snapshot revalidado.

    O servidor revalida cada clipe com `_normalize_clip`; desfazer nao e
    atalho para burlar validacao.
    """

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    project: Dict[str, Any]


class PreviewCreate(BaseModel):
    """2.1: preview renderizado (o mesmo grafo do export, em 480p)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    encoder: Literal["cpu", "nvenc"] = "cpu"
    # None preserva o contrato legado de 480 pixels/24 fps. O desktop usa
    # frações da resolução do projeto e preserva o FPS da sequência.
    resolutionDivisor: Optional[Literal[1, 2, 4, 8]] = None
    highQualityPlayback: bool = True
    regionOnly: bool = False
    sourceKey: str = Field(default="", pattern=r"^[a-f0-9]{0,32}$")
    segmentCache: bool = False
    rebuildCache: bool = False


class RenderCreate(BaseModel):
    compatibilityPreset: Literal["none", "tvbox480"] = "none"
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    profile: Literal["preview", "quality"] = "quality"
    encoder: Literal["cpu", "nvenc"] = "cpu"
    # Onda 5: a exportacao deixa de herdar cegamente as configuracoes do
    # projeto. `resolution` e um id de EXPORT_RESOLUTIONS ("source" =
    # usa o projeto); width/height/fps explicitos ganham do id.
    resolution: str = "source"
    width: Optional[int] = Field(default=None, ge=320, le=7680)
    height: Optional[int] = Field(default=None, ge=240, le=4320)
    fps: Optional[float] = Field(default=None, ge=1.0, le=240.0)
    container: Literal["mp4", "mkv", "mov"] = "mp4"
    # Lanczos + leve nitidez: ampliar 1080p -> 4K com bicubic borracha.
    upscale: bool = False
    # Compressao: id de EXPORT_COMPRESSIONS ("original", "equilibrado"...).
    # `crf`/`preset`/`audioBitrateKbps` explicitos ganham do degrau — e o
    # caminho de quem quer um valor fino em vez da escada pronta.
    compression: str = "original"
    crf: Optional[int] = Field(default=None, ge=0, le=51)
    preset: Optional[str] = Field(default=None, max_length=12)
    audioBitrateKbps: Optional[int] = Field(default=None, ge=48, le=512)
    # Teto de taxa de bits (kbps): o arquivo NAO passa disso. E como se
    # responde "quero no maximo 50 MB" sem 2 passadas.
    maxBitrateKbps: Optional[int] = Field(default=None, ge=120, le=200000)
    targetSizeMb: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    # Vazio = pasta "exports" do projeto. Absoluto = destino escolhido.
    outputDir: Optional[str] = Field(default=None, max_length=400)
    # Item 125: queima a legenda (faixa "caption") no video. Cartoes de texto
    # do usuario continuam saindo sempre; False so omite a legenda.
    burnCaptions: bool = True
    # Item 126: grava tambem um arquivo de legenda ao lado do video exportado.
    captionSidecar: Optional[Literal["srt", "vtt", "ass", "ssa"]] = None
    # Item 364: Render In/Out -- exporta SÓ a região marcada na timeline
    # (project["region"] = {"in", "out"}) em vez da sequência inteira.
    regionOnly: bool = False
    # Selection is an immutable list captured when enqueueing, not a live UI
    # selection. Mutually exclusive with regionOnly; same render worker/options.
    selectedClipIds: Optional[List[str]] = Field(default=None, min_length=1, max_length=2000)
    smartRendering: bool = False
    includeAudio: bool = True
    audioChannels: Optional[Literal[1,2]] = None


class FrameCreate(BaseModel):
    """Item 273: exporta UM quadro da timeline como imagem (PNG/JPEG/TIFF)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: Optional[int] = Field(default=None, ge=1)
    time: float = Field(ge=0.0, le=86400.0)
    format: Literal["png", "jpeg", "tiff"] = "png"
    encoder: Literal["cpu", "nvenc"] = "cpu"
    # Vazio = pasta "exports" do projeto. Absoluto = destino escolhido.
    outputDir: Optional[str] = Field(default=None, max_length=400)


class OpenPathPayload(BaseModel):
    """Abre uma pasta/arquivo no gerenciador de arquivos do sistema."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=400)
    reveal: bool = False


class VoiceConvert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expectedRevision: int = Field(ge=1, strict=True)
    clipId: str = Field(min_length=1, max_length=80)
    voiceProfileId: str = Field(min_length=1, max_length=80)
    locale: Literal["pt-BR"] = "pt-BR"
    singleSpeakerConfirmed: bool = Field(default=False, strict=True)
    preserveBackground: bool = Field(default=True, strict=True)


class VoiceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=5000)
    engine: Literal["auto", "chatterbox", "omnivoice", "system", "elevenlabs_cloud"] = "auto"
    voiceProfileId: Optional[str] = Field(default=None, max_length=80)
    referenceText: Optional[str] = Field(default=None, max_length=5000)
    referenceTextVerified: bool = False
    systemVoice: Optional[str] = Field(default=None, max_length=160)
    language: str = Field(default="pt", min_length=2, max_length=12)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    preset: Literal[
        "natural",
        "intense",
        "dramatic",
        "whisper",
        "joyful",
        "sad",
        "angry",
    ] = "natural"
    intensity: float = Field(default=0.5, ge=0.0, le=1.0)
    exaggeration: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    cfgWeight: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    temperature: Optional[float] = Field(default=None, ge=0.05, le=2.0)
    repetitionPenalty: Optional[float] = Field(default=None, ge=1.0, le=3.0)
    minP: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    topP: Optional[float] = Field(default=None, ge=0.05, le=1.0)
    providerVoiceId: Optional[str] = Field(default=None, max_length=160)
    modelId: Optional[str] = Field(default=None, max_length=160)
    performanceDirection: Optional[str] = Field(default=None, max_length=500)
    stability: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    similarityBoost: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    style: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    speakerBoost: Optional[bool] = None
    mode: Literal["preview", "final"] = "final"
    timelineStart: float = Field(default=0.0, ge=0.0, le=86400.0)
    addToTimeline: bool = True


class AssistantCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    instruction: str = Field(min_length=2, max_length=4000)
    apply: bool = False
    model: Optional[str] = Field(default=None, max_length=160)
    providerContextToken: Optional[str] = Field(default=None, min_length=64, max_length=64)


class AssistantAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal[
        "rename_project",
        "trim_clip",
        "move_clip",
        "set_volume",
        "delete_clip",
        "add_text",
        "split_clip",
        "set_speed",
        "add_transition",
        "clear_transition",
        "set_effect",
        "clear_effects",
        "reorder_clip",
    ]
    clipId: Optional[str] = Field(default=None, max_length=80)
    name: Optional[str] = Field(default=None, max_length=120)
    text: Optional[str] = Field(default=None, max_length=2000)
    start: Optional[float] = Field(default=None, ge=0.0, le=86400.0)
    end: Optional[float] = Field(default=None, gt=0.0, le=86400.0)
    duration: Optional[float] = Field(default=None, gt=0.04, le=86400.0)
    volume: Optional[float] = Field(default=None, ge=0.0, le=4.0)
    order: Optional[int] = Field(default=None, ge=0, le=10000)
    atSeconds: Optional[float] = Field(default=None, gt=0.0, le=86400.0)
    # limites largos: os normalizadores do render_graph clampam para o
    # intervalo que o FFmpeg aceita. Aceitar mais aqui evita que um lote
    # inteiro falhe com 422 so porque o modelo devolveu 5s de transicao
    # em vez de 2s.
    speed: Optional[float] = Field(default=None, ge=0.01, le=16.0)
    transitionType: Optional[str] = Field(default=None, max_length=24)
    transitionDuration: Optional[float] = Field(default=None, gt=0.0, le=10.0)
    effectType: Optional[str] = Field(default=None, max_length=24)
    effectValue: Optional[float] = Field(default=None, ge=-10.0, le=10.0)


class AssistantApply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    proposalId: Optional[str] = Field(default=None, max_length=80)
    actions: List[AssistantAction] = Field(min_length=1, max_length=20)


class CaptionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    source: Literal["asset", "project"] = "asset"
    assetId: Optional[str] = Field(default=None, max_length=80)
    language: Optional[str] = Field(default="pt", min_length=2, max_length=12)
    timelineStart: float = Field(default=0.0, ge=0.0, le=86400.0)
    replaceExisting: bool = False
    mode: Literal["apply", "analyze"] = "apply"
    # Item 120: "segment" (padrao, um clipe por frase) ou "word" (karaoke,
    # um clipe por palavra; sem words no segmento cai para a frase inteira).
    granularity: Literal["segment", "word"] = "segment"
    # Item 121: estilo de legenda aplicado a todos os clipes gerados. None =
    # usa o estilo padrao do projeto no momento da geracao.
    style: Optional[Dict[str, Any]] = Field(default=None)


class CaptionImport(BaseModel):
    """Item 123: importa um arquivo de legenda (SRT/VTT/ASS/SSA)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    filename: str = Field(min_length=1, max_length=200)
    # Texto do arquivo (ja decodificado). 8 MB cobre um longa inteiro de SRT.
    content: str = Field(min_length=1, max_length=8_000_000)
    # Deslocamento de todas as legendas na timeline.
    timelineStart: float = Field(default=0.0, ge=0.0, le=86400.0)
    # Substitui as legendas ja existentes (ASR e importadas) antes de inserir.
    replaceExisting: bool = False
    language: Optional[str] = Field(default="", max_length=12)
    # Forca o parser; None = detecta pela extensao (e pelo conteudo).
    format: Optional[Literal["srt", "vtt", "ass", "ssa"]] = None


class CaptionExport(BaseModel):
    """Item 124: exporta as legendas do projeto (SRT/VTT/ASS/SSA)."""

    model_config = ConfigDict(extra="forbid")

    # Define o formato quando nao vier explicito (a extensao manda).
    filename: str = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=4096)
    format: Optional[Literal["srt", "vtt", "ass", "ssa"]] = None
    # Inclui tambem cartoes de texto do usuario (por padrao so legendas).
    includeTextTrack: bool = False


class SequenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: Optional[str] = Field(default=None, max_length=60)


class SequenceOpen(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    sequenceId: str = Field(min_length=1, max_length=80)


class SequencePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=60)


class SequenceDuplicate(BaseModel):
    """Item 171: copia uma sequencia (clipes, faixas e ajustes)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    sequenceId: str = Field(min_length=1, max_length=80)
    name: Optional[str] = Field(default=None, max_length=60)


class SequenceSettings(BaseModel):
    """Item 172: ajustes da sequencia (quadro, fps, sample rate, cor)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    sequenceId: str = Field(min_length=1, max_length=80)
    width: Optional[int] = Field(default=None, ge=16, le=16384)
    height: Optional[int] = Field(default=None, ge=16, le=16384)
    fps: Optional[float] = Field(default=None, gt=0.0, le=1000.0)
    sampleRate: Optional[int] = Field(default=None, ge=8000, le=192000)
    colorSpace: Optional[str] = Field(default=None, max_length=40)


class SequenceNest(BaseModel):
    """Item 12/13: os clipes selecionados viram uma sequencia FILHA e sao
    substituidos por um clipe aninhado (subsequencia)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipIds: List[str] = Field(min_length=1, max_length=2000)
    name: Optional[str] = Field(default=None, max_length=60)


class SequenceFlatten(BaseModel):
    """Item 12: desfaz o aninhamento devolvendo os clipes da sequencia."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipId: str = Field(min_length=1, max_length=80)


class SequenceDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)


class MulticamCreate(BaseModel):
    """Item 20: fonte multicam com 2+ angulos sincronizados."""

    model_config = ConfigDict(extra="forbid",allow_inf_nan=False)

    expectedRevision: int = Field(ge=1)
    assetIds: List[str] = Field(min_length=2, max_length=16)
    name: Optional[str] = Field(default=None, max_length=60)
    # inpoint: todos comecam juntos; outpoint: alinha os finais;
    # timecode: alinha pelo timecode inicial; marker: alinha por um
    # ponto de sincronia informado por angulo; audio: correlaciona o
    # envelope de energia das trilhas.
    sync: Literal["inpoint", "outpoint", "timecode", "marker", "audio"] = "inpoint"
    # syncPoints[assetId] = instante da fonte que deve coincidir entre os
    # ângulos (segundos). Timecode inicial e ponto de marcador exigem todos.
    syncPoints: Optional[Dict[str, float]] = None
    # Janela (s) decodificada na sincronia por audio.
    audioSeconds: Optional[float] = Field(default=None, gt=0.0, le=600.0)


class MulticamAnglePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    angleId: str = Field(min_length=1,max_length=80)
    offset: Optional[float] = Field(default=None,ge=-86400,le=86400)
    inPoint: Optional[float] = Field(default=None,ge=0,le=86400)
    outPoint: Optional[float] = Field(default=None,gt=0,le=86400)
    audioStream: Optional[int] = Field(default=None,ge=-1,le=63)


class MulticamPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    expectedRevision: int = Field(ge=1)
    angles: Optional[List[MulticamAnglePatch]] = Field(default=None,max_length=16)
    audioMode: Optional[Literal["follow","master","none"]] = None
    masterAngleId: Optional[str] = Field(default=None,max_length=80)
    masterAudioStream: Optional[int] = Field(default=None,ge=0,le=63)


class MulticamAngleCut(BaseModel):
    """Um trecho atribuido a um angulo (tempo na timeline do multicam)."""

    model_config = ConfigDict(extra="forbid")

    angleId: str = Field(min_length=1, max_length=80)
    start: float = Field(ge=0.0, le=86400.0)
    duration: float = Field(gt=0.04, le=86400.0)
    audioStream: Optional[int] = Field(default=None,ge=-1,le=63)


class MulticamCut(BaseModel):
    """Item 20: aplica os cortes de camera na timeline."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    multicamId: str = Field(min_length=1, max_length=80)
    trackId: Optional[str] = Field(default=None, max_length=80)
    cuts: List[MulticamAngleCut] = Field(min_length=1, max_length=500)
    # None preserves the API's original global timeline origin. An explicit
    # cursor places the first selected source cut there, retaining its offsets.
    atSeconds: Optional[float] = Field(default=None,ge=0,le=86400)
    audioTrackId: Optional[str] = Field(default=None,max_length=80)
    audioMode: Optional[Literal["follow","master","none"]] = None


# Paleta de rotulos (item 137). "none" = sem cor.
ASSET_LABELS: Tuple[str, ...] = (
    "none", "azul", "ciano", "verde", "amarelo",
    "laranja", "vermelho", "rosa", "roxo", "magenta",
)


class BinCreate(BaseModel):
    """Item 135: pasta virtual da biblioteca."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=60)


class BinPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=60)


class AssetMetadataPatch(BaseModel):
    """Itens 137/138/139: cor, nota, favorito, bin, tags e descricao."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    # -1 = rejeitado, 0 = sem nota, 1..5 = estrelas.
    rating: Optional[int] = Field(default=None, ge=-1, le=5)
    favorite: Optional[bool] = None
    label: Optional[str] = Field(default=None, max_length=24)
    # "" = raiz (sem bin).
    binId: Optional[str] = Field(default=None, max_length=80)
    tags: Optional[List[str]] = Field(default=None, max_length=32)
    description: Optional[str] = Field(default=None, max_length=2000)


class AssetRelink(BaseModel):
    """Item 141: reconecta um asset a um arquivo do disco."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    path: str = Field(min_length=1, max_length=4096)


class MediaRemoveUnused(BaseModel):
    """Item 280: remove da biblioteca os assets que nenhum clipe usa."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    dryRun: bool = False


class ProjectConsolidate(BaseModel):
    """Itens 143/144: copia o projeto (midia usada ou tudo) para uma pasta."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    destination: str = Field(min_length=1, max_length=4096)
    # False = so a midia usada (Consolidate); True = o projeto inteiro
    # (Project Manager / pacote completo).
    includeAll: bool = False
    zip: bool = False


class ClipSlip(BaseModel):
    """Item 323: desliza a janela de FONTE sem mexer na timeline."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    # Positivo = adianta a fonte; negativo = atrasa.
    delta: float = Field(ge=-86400.0, le=86400.0)


class ShapeCreate(BaseModel):
    """Item 104: cria uma forma grafica como clipe de sobreposicao."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    shape: Literal["rectangle", "ellipse", "polygon", "line", "arrow"] = "rectangle"
    color: str = Field(default="0xFFCC00", max_length=32)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    # Geometria em fracoes do quadro (0..1).
    x: float = Field(default=0.15, ge=0.0, le=1.0)
    y: float = Field(default=0.15, ge=0.0, le=1.0)
    w: float = Field(default=0.4, ge=0.01, le=1.0)
    h: float = Field(default=0.4, ge=0.01, le=1.0)
    points: List[List[float]] = Field(default_factory=list, max_length=64)
    thickness: float = Field(default=0.02, ge=0.002, le=0.2)
    duration: float = Field(default=3.0, ge=0.04, le=3600.0)
    timelineStart: float = Field(default=0.0, ge=0.0, le=86400.0)


class SelectionExport(BaseModel):
    """Item 271: exporta apenas os clipes selecionados."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: Optional[int] = Field(default=None, ge=1)
    clipIds: List[str] = Field(min_length=1, max_length=2000)
    outputDir: Optional[str] = Field(default=None, max_length=400)
    container: Literal["mp4", "mkv", "mov"] = "mp4"


class BatchAssets(BaseModel):
    """Item 383: aplica uma operacao de midia a varios assets."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: Optional[int] = Field(default=None, ge=1)
    assetIds: List[str] = Field(min_length=1, max_length=500)
    operation: Literal["copy", "proxy", "transcode"] = "copy"
    makeProxy: bool = False
    proxyPreset: Literal["540p", "720p", "1080p"] = "720p"
    codec: Literal["h264", "h265", "prores"] = "h264"


class PluginInstall(BaseModel):
    """Item 379: instala um plugin a partir de um arquivo .pyscript local."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=1024)
    name: Optional[str] = Field(default=None, max_length=60)


class PluginPatch(BaseModel):
    """Item 379: atualiza o conteudo e/ou o estado ligado/desligado."""

    model_config = ConfigDict(extra="forbid")

    enabled: Optional[bool] = None
    source: Optional[str] = Field(default=None, max_length=1024)


class WorkspaceSave(BaseModel):
    """Itens 287/288: salva um workspace com o layout atual."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    layout: Dict[str, Any] = Field(default_factory=dict)


class AutomationCall(BaseModel):
    """Item 381: chamada a Automation API (ferramenta do copiloto)."""

    model_config = ConfigDict(extra="forbid")

    projectId: str = Field(min_length=1, max_length=80)
    tool: str = Field(min_length=3, max_length=60)
    args: Dict[str, Any] = Field(default_factory=dict)


class ImageSequenceImport(BaseModel):
    """Item 258: importa uma sequencia de imagens numeradas como video."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    folder: str = Field(min_length=1, max_length=400)
    # Padrao printf relativo a pasta (ex.: img_%04d.png).
    pattern: str = Field(min_length=1, max_length=120)
    fps: float = Field(default=24.0, ge=1.0, le=120.0)
    name: str = Field(default="Sequencia de imagens", max_length=120)


class CopyAsset(BaseModel):
    """Item 252/255: duplica o arquivo do asset (com proxy opcional)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    makeProxy: bool = False
    proxyPreset: Literal["540p", "720p", "1080p"] = "720p"


class TranscodeSpec(BaseModel):
    """Itens 253/256/257: re-codifica o asset para outro codec."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    codec: Literal["h264", "h265", "prores"] = "h264"
    crf: Optional[int] = Field(default=None, ge=0, le=51)


class BatchExport(BaseModel):
    """Item 270: exporta varias sequencias de uma vez."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: Optional[int] = Field(default=None, ge=1)
    sequenceIds: List[str] = Field(min_length=1, max_length=100)
    outputDir: Optional[str] = Field(default=None, max_length=400)
    container: Literal["mp4", "mkv", "mov"] = "mp4"


class SequenceExport(BaseModel):
    """Item 272: exporta UMA sequencia do projeto, por id."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: Optional[int] = Field(default=None, ge=1)
    sequenceId: str = Field(min_length=1, max_length=80)
    outputDir: Optional[str] = Field(default=None, max_length=400)
    container: Literal["mp4", "mkv", "mov"] = "mp4"


class ReviewCopy(BaseModel):
    """Item 377: exporta uma copia leve (480p) para revisao."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: Optional[int] = Field(default=None, ge=1)
    outputDir: Optional[str] = Field(default=None, max_length=400)


class ShortcutPatch(BaseModel):
    """Item 290: sobrepoe (ou limpa) um atalho de teclado."""

    model_config = ConfigDict(extra="forbid")

    action: str = Field(min_length=3, max_length=80)
    keys: str = Field(default="", max_length=40)


class VersionRestore(BaseModel):
    """Item 275: restaura uma revisao do historico do projeto."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    revision: int = Field(ge=1)
    expectedSnapshotToken: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class MacroStep(BaseModel):
    """Item 382: um passo de macro = uma ferramenta do copiloto + argumentos."""

    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=3, max_length=60)
    args: Dict[str, Any] = Field(default_factory=dict)


class MacroSave(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=60)
    macroId: Optional[str] = Field(default=None, max_length=80)
    steps: List[MacroStep] = Field(min_length=1, max_length=50)


class MacroRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: Optional[int] = Field(default=None, ge=1)


class TimecodeOverlay(BaseModel):
    """Item 236: overlay de timecode queimado no video."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    enabled: bool = True
    position: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = (
        "bottom-right"
    )
    fontSize: float = Field(default=0.045, ge=0.01, le=0.25)
    color: str = Field(default="white", max_length=32)
    box: bool = True


class BeatMarkers(BaseModel):
    """Item 67: detecta as batidas do audio de um clipe e marca na timeline."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipId: str = Field(min_length=1, max_length=80)
    # Quanto acima da media o pico precisa estar (em desvios-padrao).
    sensitivity: float = Field(default=1.5, ge=0.2, le=8.0)
    # Separacao minima entre batidas (segundos).
    minGap: float = Field(default=0.25, ge=0.02, le=5.0)


class ClipColorMatch(BaseModel):
    """Item 55: casa a cor de um clipe com a de um clipe de referencia."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    referenceClipId: str = Field(min_length=1, max_length=80)
    # 0 = nao mexe; 1 = casamento cheio.
    strength: float = Field(default=1.0, ge=0.0, le=1.0)
    # Instante (segundos da fonte) de onde sai a cor media de cada clipe.
    at: float = Field(default=0.0, ge=0.0, le=86400.0)


class ProjectLock(BaseModel):
    """Item 277: trava/libera o projeto contra outra instancia."""

    model_config = ConfigDict(extra="forbid")

    # Ignora (e substitui) um lock existente -- inclusive de outra instancia.
    force: bool = False


class ClipFrameHold(BaseModel):
    """Item 97: congela um quadro no meio do clipe (frame hold segment)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    # Tempo (na timeline) onde entra o congelamento.
    atSeconds: float = Field(ge=0.0, le=86400.0)
    # Quanto tempo o quadro fica congelado.
    duration: float = Field(default=1.0, ge=0.04, le=3600.0)


class ClipNudge(BaseModel):
    """Itens 331/332: move clipes no tempo por um delta (em segundos)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipIds: List[str] = Field(min_length=1, max_length=2000)
    delta: float = Field(ge=-86400.0, le=86400.0)


class ClipGroup(BaseModel):
    """Item 298: agrupa/desagrupa clipes (movem juntos)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipIds: List[str] = Field(min_length=1, max_length=2000)


class ClipRoll(BaseModel):
    """Item 320: move o corte entre este clipe e o vizinho seguinte."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    delta: float = Field(ge=-86400.0, le=86400.0)


class ClipSlide(BaseModel):
    """Item 324: desliza o clipe no tempo; os vizinhos acompanham."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    delta: float = Field(ge=-86400.0, le=86400.0)


class ClipExtend(BaseModel):
    """Item 333: estende a borda do clipe ate um tempo absoluto."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    toSeconds: float = Field(ge=0.0, le=86400.0)
    edge: Literal["start", "end"] = "end"


class ClipRateStretch(BaseModel):
    """Item 321: muda a velocidade para o clipe encaixar numa duracao."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    targetDuration: float = Field(gt=0.0, le=86400.0)


class ClipAssumeFrameRate(BaseModel):
    """Item 337: interpreta o material numa taxa de quadros diferente."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    fps: float = Field(gt=0.0, le=1000.0)


class ClipSync(BaseModel):
    """Item 335: alinha clipes selecionados (inicio ou fim)."""

    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(ge=1)
    clipIds: List[str] = Field(min_length=2, max_length=2000)
    mode: Literal["start", "end"] = "start"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _clone(value: Any) -> Any:
    return copy.deepcopy(value)


def _safe_leaf(value: str, fallback: str = "arquivo") -> str:
    leaf = (value or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    leaf = "".join(
        char if char.isalnum() or char in {" ", ".", "-", "_", "(", ")"} else "_"
        for char in leaf
    ).strip(" .")
    return (leaf or fallback)[:160]


def _export_container(container_id: Any) -> Dict[str, Any]:
    """Resolve o container pedido; desconhecido cai para MP4 (nunca quebra)."""
    key = str(container_id or "mp4").strip().lower()
    for item in EXPORT_CONTAINERS:
        if item["id"] == key:
            return item
    return EXPORT_CONTAINERS[0]


def _export_resolution(resolution_id: Any) -> Optional[Dict[str, Any]]:
    key = str(resolution_id or "").strip().lower()
    if not key:
        return None
    for item in EXPORT_RESOLUTIONS:
        if item["id"] == key:
            return item
    return None


def _export_compression(compression_id: Any) -> Dict[str, Any]:
    """Degrau de compressao pedido; desconhecido cai no "original"."""
    key = str(compression_id or "").strip().lower()
    for item in EXPORT_COMPRESSIONS:
        if item["id"] == key:
            return item
    return EXPORT_COMPRESSIONS[0]


# Preset do x264 -> preset do NVENC (p1 rapido .. p7 melhor). O "medium"
# mapeia em p6, que e o que o projeto sempre usou: a escada de compressao
# nao pode mudar, de lado, o comportamento de quem nao pediu compressao.
_NVENC_PRESETS = {
    "ultrafast": "p1",
    "superfast": "p2",
    "veryfast": "p4",
    "faster": "p4",
    "fast": "p5",
    "medium": "p6",
    "slow": "p7",
    "slower": "p7",
    "veryslow": "p7",
}


def _nvenc_preset(preset: Any) -> str:
    return _NVENC_PRESETS.get(str(preset or "").strip().lower(), "p6")


def _even(value: Any, fallback: int, low: int, high: int) -> int:
    """Largura/altura sempre PAR: yuv420p rejeita dimensao impar no x264."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        number = fallback
    number = max(low, min(high, number))
    if number % 2:
        number -= 1
    return max(low, number)


def _safe_project_name(value: str) -> str:
    clean = " ".join((value or "").split()).strip()
    if not clean:
        raise EditorSuiteError("INVALID_PROJECT_NAME", "Informe um nome para o projeto.")
    return clean[:120]


def _safe_id(value: str, label: str) -> str:
    clean = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", clean):
        raise EditorSuiteError("INVALID_ID", f"{label} invalido.", 400)
    return clean


def _float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if result != result or result in {float("inf"), float("-inf")}:
        return default
    return result


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "sim", "on"}


def _local_voice_controls(spec: Dict[str, Any]) -> Dict[str, float]:
    """Resolve controles expressivos sem carregar ou executar o modelo neural."""

    aliases = {
        "exaggeration": "exaggeration",
        "cfgWeight": "cfgWeight",
        "temperature": "temperature",
        "repetitionPenalty": "repetitionPenalty",
        "minP": "minP",
        "topP": "topP",
    }
    overrides = {
        output_name: spec[input_name]
        for input_name, output_name in aliases.items()
        if spec.get(input_name) is not None
    }
    return resolve_chatterbox_settings(
        str(spec.get("preset") or "natural"),
        _float(spec.get("intensity"), 0.5),
        overrides or None,
    )


_ELEVENLABS_EDITOR_PRESETS = {
    "natural": "stable_longform",
    "intense": "expressive_v3",
    "dramatic": "expressive_v3",
    "whisper": "expressive_v3",
    "joyful": "expressive_v3",
    "sad": "expressive_v3",
    "angry": "expressive_v3",
}
_ELEVENLABS_MODEL_PRESETS = {
    "eleven_v3": "expressive_v3",
    "eleven_multilingual_v2": "stable_longform",
    "eleven_flash_v2_5": "preview",
}


def _elevenlabs_direction(spec: Dict[str, Any]) -> str:
    """Map the editor's free direction field to the provider allowlist."""

    preset = str(spec.get("preset") or "natural").strip().lower()
    direction = str(spec.get("performanceDirection") or "").strip().lower()
    for candidate in PERFORMANCE_DIRECTIONS:
        if candidate in direction:
            return candidate
    for keyword, candidate in (
        ("sussur", "whisper"),
        ("íntim", "intimate"),
        ("intim", "intimate"),
        ("suspense", "suspenseful"),
        ("sarcast", "sarcastic"),
        ("alegr", "joyful"),
        ("triste", "sad"),
        ("raiva", "angry"),
        ("furios", "angry"),
        ("dramát", "dramatic"),
        ("dramat", "dramatic"),
        ("intens", "intense"),
    ):
        if keyword in direction:
            return candidate
    return preset if preset in PERFORMANCE_DIRECTIONS else "neutral"


def _elevenlabs_request(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Build one safe, shared cloud contract from the editor controls."""

    requested_model = str(spec.get("modelId") or "").strip()
    preset = _ELEVENLABS_MODEL_PRESETS.get(
        requested_model,
        _ELEVENLABS_EDITOR_PRESETS.get(str(spec.get("preset") or "natural"), "stable_longform"),
    )
    direction = _elevenlabs_direction(spec)
    speed = max(0.5, min(2.0, _float(spec.get("speed"), 1.0)))
    model_id = requested_model or {
        "expressive_v3": "eleven_v3",
        "stable_longform": "eleven_multilingual_v2",
        "preview": "eleven_flash_v2_5",
    }[preset]
    is_v3 = model_id.startswith("eleven_v3")
    provider_speed = 1.0 if is_v3 else max(0.7, min(1.2, speed))
    if not is_v3:
        # v2/Flash do not accept v3 performance tags; preserve the request by
        # using their stable provider contract instead of failing late upstream.
        direction = "neutral"
    voice_settings = None
    if not is_v3 and any(
        spec.get(key) is not None
        for key in ("stability", "similarityBoost", "style", "speakerBoost")
    ):
        voice_settings = VoiceSettings(
            stability=max(0.0, min(1.0, _float(spec.get("stability"), 0.62))),
            similarity_boost=max(0.0, min(1.0, _float(spec.get("similarityBoost"), 0.78))),
            style=max(0.0, min(1.0, _float(spec.get("style"), 0.08))),
            use_speaker_boost=(
                bool(spec.get("speakerBoost"))
                if spec.get("speakerBoost") is not None
                else True
            ),
            speed=provider_speed,
        )
    return {
        "preset": preset,
        "model_id": model_id,
        "language_code": str(spec.get("language") or "pt").replace("_", "-"),
        "direction": direction,
        "audio_tags": list(PERFORMANCE_DIRECTIONS.get(direction, ())) if is_v3 else [],
        "voice_settings": voice_settings,
        "requested_speed": speed,
        "provider_speed": provider_speed,
    }


def _caption_key(text: str) -> str:
    """Forma comparavel de uma legenda: minuscula, sem acento e sem pontuacao.

    O ASR e o modelo escrevem a mesma fala de jeitos diferentes ("avanca" vs
    "avança", com ou sem ponto final), entao a comparacao precisa achatar isso.
    """
    lowered = unicodedata.normalize("NFKD", str(text or "").lower())
    plain = "".join(ch for ch in lowered if not unicodedata.combining(ch))
    plain = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in plain)
    return " ".join(plain.split())


def _discard_temp(path: Path) -> None:
    """Remove um temporario sem nunca mascarar o erro que causou a limpeza.

    Chamado de blocos ``finally``: se o ``unlink`` levantasse, ele substituiria
    a excecao original e o usuario veria a falha errada.
    """
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


#: No Windows, `os.replace` sobre um arquivo que outro processo abriu --
#: antivirus varrendo o temporario recem-escrito, indexador, ou o proprio
#: editor lendo o projeto -- falha com `WinError 5` (PermissionError). E
#: transitorio: a mesma chamada passa milissegundos depois. Sem esperar, um
#: salvamento vira erro na cara do usuario e o trabalho se perde.
#: A espera NAO entra no caminho feliz: so quando o `replace` falha.
_REPLACE_TENTATIVAS = 6
_REPLACE_ESPERA = 0.02


def _replace_com_espera(temp: Path, destino: Path) -> None:
    """`os.replace` com algumas tentativas. Levanta na ultima.

    Nao engole o erro: se o arquivo estiver realmente preso, a excecao sobe
    na ultima tentativa -- melhor um erro visivel que um salvamento perdido
    em silencio.
    """
    for tentativa in range(_REPLACE_TENTATIVAS):
        try:
            os.replace(temp, destino)
            return
        except PermissionError:
            if tentativa == _REPLACE_TENTATIVAS - 1:
                raise
            time.sleep(_REPLACE_ESPERA * (tentativa + 1))


def _atomic_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        _replace_com_espera(temp, path)
    finally:
        _discard_temp(temp)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise EditorSuiteError("NOT_FOUND", "Registro nao encontrado.", 404) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise EditorSuiteError("CORRUPT_STATE", "O estado salvo esta corrompido.", 500) from exc
    if not isinstance(data, dict):
        raise EditorSuiteError("CORRUPT_STATE", "O estado salvo e invalido.", 500)
    return data


def _bounded_copy(upload: UploadFile, target: Path, max_bytes: int) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.upload")
    total = 0
    try:
        upload.file.seek(0)
        with temp.open("xb") as handle:
            while True:
                chunk = upload.file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise EditorSuiteError(
                        "UPLOAD_TOO_LARGE",
                        f"O arquivo excede o limite de {max_bytes // (1024 * 1024)} MB.",
                        413,
                    )
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
        return total
    finally:
        _discard_temp(temp)
        try:
            upload.file.close()
        except Exception:
            pass


def _powershell_encoded(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def _error_response(exc: EditorSuiteError) -> JSONResponse:
    body: Dict[str, Any] = {
        "ok": False,
        "error": {"code": exc.code, "message": str(exc)},
    }
    if exc.details is not None:
        body["error"]["details"] = exc.details
    return JSONResponse(status_code=exc.status, content=body)



__all__ = [
    "MulticamPatch", "MulticamAnglePatch",
    "SourceAVAssembly",
    "APIRouter",
    "ASSISTANT_ACTIONS",
    "ASSISTANT_TRANSITIONS",
    "ASSISTANT_EFFECTS",
    "AUDIO_SUFFIXES",
    "Any",
    "AssistantAction",
    "AssistantApply",
    "AssistantCreate",
    "BaseModel",
    "CHATTERBOX_MIN_FREE_VRAM_GB",
    "Callable",
    "ATTRIBUTE_GROUPS",
    "CapCutHandoffError",
    "CaptionCreate",
    "CaptionImport",
    "CaptionExport",
    "SequenceCreate",
    "SequenceOpen",
    "SequencePatch",
    "SequenceNest",
    "SequenceFlatten",
    "SequenceDelete",
    "SequenceDuplicate",
    "SequenceSettings",
    "MulticamCreate",
    "MulticamAngleCut",
    "MulticamCut",
    "ASSET_LABELS",
    "BinCreate",
    "BinPatch",
    "AssetMetadataPatch",
    "AssetRelink",
    "MediaRemoveUnused",
    "ProjectConsolidate",
    "BeatMarkers",
    "MacroStep",
    "MacroSave",
    "MacroRun",
    "ShapeCreate",
    "ReviewCopy",
    "SelectionExport",
    "SequenceExport",
    "BatchExport",
    "BatchAssets",
    "WorkspaceSave",
    "PluginInstall",
    "PluginPatch",
    "AutomationCall",
    "CopyAsset",
    "TranscodeSpec",
    "ImageSequenceImport",
    "ShortcutPatch",
    "VersionRestore",
    "TimecodeOverlay",
    "ClipColorMatch",
    "ProjectLock",
    "ClipSlip",
    "ClipNudge",
    "ClipFrameHold",
    "ClipGroup",
    "ClipRoll",
    "ClipSlide",
    "ClipExtend",
    "ClipRateStretch",
    "ClipAssumeFrameRate",
    "ClipSync",
    "ClipCreate",
    "ClipDelete",
    "ClipEffect",
    "ClipInsert",
    "ClipJoin",
    "ClipOverwrite",
    "ClipPasteAttributes",
    "ClipPatch",
    "ClipRemoveAttributes",
    "ClipReorder",
    "ClipRipple",
    "ClipRippleTrim",
    "ClipEdgeTrim",
    "ClipSplit",
    "ClipTransition",
    "DefaultTransition",
    "ConfigDict",
    "Dict",
    "EditorSuiteError",
    "ElevenLabsVoiceProvider",
    "EXPORT_COMPRESSIONS",
    "EXPORT_COMPRESSION_IDS",
    "EXPORT_CONTAINERS",
    "EXPORT_CONTAINER_IDS",
    "EXPORT_CRF_MAX",
    "EXPORT_CRF_MIN",
    "EXPORT_FPS_CHOICES",
    "EXPORT_RESOLUTIONS",
    "Field",
    "File",
    "FileResponse",
    "Form",
    "FrameCreate",
    "GradePatch",
    "GapRipple",
    "IMAGE_SUFFIXES",
    "Iterable",
    "JSONResponse",
    "List",
    "Literal",
    "MEDIA_SUFFIXES",
    "MARKER_KINDS",
    "MARKER_STATUSES",
    "MarkerCreate",
    "MarkerPatch",
    "ProjectNotes",
    "CacheClear",
    "MergeExternalAudio",
    "MAX_EFFECTS",
    "MAX_AUDIO_EFFECTS",
    "MAX_TRACKS",
    "OpenPathPayload",
    "TRACK_KINDS",
    "TrackCreate",
    "TrackDelete",
    "TrackPatch",
    "SubmixCreate",
    "SubmixPatch",
    "TrackRouteSubmix",
    "ClipMoveTrack",
    "DEFAULT_TRACK_ORDER",
    "DEFAULT_SEQUENCE_ID",
    "_sequence_duration",
    "_TRACK_KIND_DEFAULT_NAME",
    "_TRACK_ID_RE",
    "_media_category",
    "_default_tracks",
    "_track_payload",
    "_safe_track_id",
    "Optional",
    "OVERLAY_ANIMATIONS",
    "PERFORMANCE_DIRECTIONS",
    "Path",
    "PreviewCreate",
    "ProjectCreate",
    "ProjectPatch",
    "ProjectDuplicate",
    "ProjectRestore",
    "RegionPatch",
    "RenderCreate",
    "Request",
    "SCHEMA_VERSION",
    "TERMINAL_JOB_STATES",
    "TRACKS",
    "UploadFile",
    "VIDEO_SUFFIXES",
    "VOICE_PREVIEW_MAX_CHARS",
    "VoiceCreate",
    "VoiceConvert",
    "VoiceProviderError",
    "VoiceSettings",
    "_ELEVENLABS_EDITOR_PRESETS",
    "_ELEVENLABS_MODEL_PRESETS",
    "_atomic_json",
    "_bounded_copy",
    "_caption_key",
    "_clone",
    "_discard_temp",
    "_elevenlabs_direction",
    "_elevenlabs_request",
    "_env_bool",
    "_error_response",
    "_even",
    "_export_container",
    "_export_resolution",
    "_export_compression",
    "_nvenc_preset",
    "_float",
    "_local_voice_controls",
    "_now_iso",
    "_powershell_encoded",
    "_read_json",
    "_safe_id",
    "_safe_leaf",
    "_safe_project_name",
    "_sha256_file",
    "base64",
    "copy",
    "create_capcut_local_handoff",
    "hashlib",
    "importlib",
    "json",
    "mimetypes",
    "os",
    "re",
    "resolve_chatterbox_settings",
    "shutil",
    "subprocess",
    "sys",
    "tempfile",
    "threading",
    "time",
    "urllib",
    "uuid",
]
