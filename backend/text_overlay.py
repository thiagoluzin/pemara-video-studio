"""Inserção de texto no vídeo a partir de um roteiro.

Não é legenda: cada frase do roteiro vira uma peça visual (título, chamada,
citação) posicionada e animada, queimada no vídeo pelo filtro drawtext do
FFmpeg. O resultado volta para a biblioteca do projeto.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any, Dict, List

from font_paths import default_font, render_font_file

from media_tools import (
    QUALITY,
    JobManager,
    ToolError,
    _pick_video_encoder,
    _work_dir,
    register_asset,
    run_ffmpeg,
)

# Cada preset define como o texto "vive" dentro do quadro.
STYLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "impacto": {
        "label": "Impacto (centro, grande)",
        "fontsize": "h*0.095",
        "x": "(w-tw)/2",
        "y": "h*0.36",
        "box": 0,
        "line_spacing": 12,
        "borderw": 5,
        "shadow": True,
    },
    "inferior": {
        "label": "Chamada inferior",
        "fontsize": "h*0.055",
        "x": "(w-tw)/2",
        "y": "h*0.78",
        "box": 1,
        "boxcolor": "black@0.45",
        "boxborderw": 14,
        "line_spacing": 8,
        "borderw": 3,
        "shadow": False,
    },
    "superior": {
        "label": "Título superior",
        "fontsize": "h*0.07",
        "x": "(w-tw)/2",
        "y": "h*0.10",
        "box": 0,
        "line_spacing": 10,
        "borderw": 4,
        "shadow": True,
    },
    "citacao": {
        "label": "Citação (centro, sereno)",
        "fontsize": "h*0.062",
        "x": "(w-tw)/2",
        "y": "h*0.42",
        "box": 1,
        "boxcolor": "black@0.35",
        "boxborderw": 18,
        "line_spacing": 14,
        "borderw": 2,
        "shadow": False,
    },
    "minimal": {
        "label": "Minimal (rodapé discreto)",
        "fontsize": "h*0.042",
        "x": "(w-tw)/2",
        "y": "h*0.88",
        "box": 0,
        "line_spacing": 6,
        "borderw": 3,
        "shadow": True,
    },
}

ANIMATIONS = {
    "fade": "Surgir e sumir suave",
    "slide": "Subir entrando",
    "none": "Sem animação",
}


def _escape_path(path: Path) -> str:
    """Escapa caminho do Windows para dentro do filtergraph."""
    return str(path).replace("\\", "/").replace(":", "\\:")


def _wrap_text(text: str, max_chars: int = 34) -> str:
    """Quebra o texto em linhas curtas, como em peças de vídeo."""
    words = re.split(r"\s+", " ".join((text or "").split()))
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return "\n".join(lines)


# Largura média de um caractere em fonte bold sans-serif, em múltiplos do
# tamanho da fonte. Serve para estimar quantos caracteres cabem numa linha.
_CHAR_WIDTH_FACTOR = 0.58
# Fração da largura do quadro que o texto pode ocupar (deixa margem nas laterais).
_TEXT_WIDTH_RATIO = 0.88


def _fontsize_ratio(preset: Dict[str, Any]) -> float:
    """Extrai a proporção da fonte em relação à altura (ex.: 'h*0.095' -> 0.095)."""
    raw = str(preset.get("fontsize") or "").strip().lower()
    match = re.match(r"^h\s*\*\s*([0-9.]+)$", raw)
    if match:
        return float(match.group(1))
    try:
        return max(0.01, float(raw) / 1080.0)
    except ValueError:
        return 0.06


def _fit_text(
    text: str,
    preset: Dict[str, Any],
    width: int,
    height: int,
    max_height_ratio: float = 0.5,
) -> tuple[str, int]:
    """Quebra o texto e ajusta a fonte até caber no quadro.

    Sem isso, uma frase longa num vídeo vertical (1080x1920) transborda as
    laterais: o tamanho da fonte era calculado só pela altura do vídeo.
    Aqui a fonte encolhe até o texto caber na largura E na altura reservada.
    """
    limpo = " ".join((text or "").split())
    largura = width or 1920
    altura_video = height or 1080
    if not limpo:
        return "", max(12, int(round(altura_video * _fontsize_ratio(preset))))

    disponivel_w = largura * _TEXT_WIDTH_RATIO
    disponivel_h = altura_video * max_height_ratio
    fonte = altura_video * _fontsize_ratio(preset)

    linhas: List[str] = [limpo]
    for _ in range(16):
        max_chars = max(6, int(disponivel_w / (_CHAR_WIDTH_FACTOR * fonte)))
        linhas = _wrap_text(limpo, max_chars).split("\n")
        ocupado = len(linhas) * fonte * 1.25  # 1.25 = altura da linha + espaçamento
        if ocupado <= disponivel_h or fonte <= 14:
            break
        fonte *= 0.92

    # Rede de segurança: nenhuma linha pode passar da largura disponível.
    maior = max((len(linha) for linha in linhas), default=0)
    if maior and maior * _CHAR_WIDTH_FACTOR * fonte > disponivel_w:
        fonte = disponivel_w / (maior * _CHAR_WIDTH_FACTOR)

    return "\n".join(linhas), max(12, int(round(fonte)))


def split_script(script: str, seconds_per_card: float = 3.0, max_chars: int = 34) -> List[Dict[str, Any]]:
    """Divide um roteiro em cartões de texto (sem IA)."""
    chunks = re.split(r"(?<=[.!?])\s+|\n+", (script or "").strip())
    cards: List[Dict[str, Any]] = []
    start = 0.0
    for chunk in chunks:
        clean = " ".join(chunk.split())
        if not clean:
            continue
        # divide frases longas em blocos de até ~2 linhas
        pieces = [clean[i : i + max_chars * 2] for i in range(0, len(clean), max_chars * 2)] or [clean]
        for piece in pieces:
            cards.append(
                {
                    "text": _wrap_text(piece, max_chars),
                    "start": round(start, 2),
                    "duration": round(seconds_per_card, 2),
                }
            )
            start += seconds_per_card
    return cards


def _build_filters(
    cards: List[Dict[str, Any]],
    preset: Dict[str, Any],
    animation: str,
    font_file: str,
    work: Path,
    width: int = 0,
    height: int = 0,
) -> str:
    filters: List[str] = []
    if any(str(card.get("text") or "").strip() for card in cards):
        font_file = render_font_file(font_file)
    for card in cards:
        raw_text = (card.get("text") or "").strip()
        if not raw_text:
            continue
        start = max(0.0, float(card.get("start") or 0.0))
        duration = max(0.3, float(card.get("duration") or 3.0))
        end = round(start + duration, 3)

        # Ajusta a quebra de linha e o tamanho da fonte ao quadro do vídeo.
        text, font_size = _fit_text(raw_text, preset, width, height)
        linhas = [linha for linha in text.split("\n") if linha.strip()] or [raw_text]

        # Uma diretiva drawtext por LINHA, com o "y" calculado.
        # Motivo: neste build do FFmpeg (Windows) o "\n" dentro de textfile é
        # desenhado como um quadradinho de glifo ausente. Desenhando linha a
        # linha o resultado fica previsível e o texto nunca transborda.
        # Com máscara (box) as linhas ficam mais juntas, formando um bloco só.
        fator_linha = 1.06 if preset.get("box") else 1.18
        altura_linha = int(round(font_size * fator_linha)) + int(preset.get("line_spacing", 8))
        base_y = str(preset["y"])

        for indice, linha in enumerate(linhas):
            text_file = work / f"txt_{uuid.uuid4().hex}.txt"
            # Bytes (e não modo texto) para não introduzir CRLF no Windows.
            text_file.write_bytes(linha.encode("utf-8"))

            deslocamento = indice * altura_linha
            if animation == "slide":
                slide = min(0.5, duration / 3)
                y_expr = (
                    f"'{base_y}+h*0.05*(1-min(1,(t-{start})/{slide}))"
                    f"{'+' + str(deslocamento) if deslocamento else ''}'"
                )
            elif deslocamento:
                y_expr = f"{base_y}+{deslocamento}"
            else:
                y_expr = base_y

            # Importante: o nome do filtro usa "=" e os valores vêm entre aspas.
            # Usar "drawtext:fontfile=..." quebra o parser do FFmpeg no Windows.
            parts = [
                f"fontfile='{_escape_path(font_file)}'" if font_file else "font=Arial",
                f"textfile='{_escape_path(text_file)}'",
                f"fontsize={font_size}",
                "fontcolor=white",
                f"borderw={preset.get('borderw', 3)}",
                "bordercolor=black@0.85",
                f"x={preset['x']}",
                f"y={y_expr}",
                "fix_bounds=1",
                f"enable='between(t,{start},{end})'",
            ]

            if preset.get("shadow"):
                parts += ["shadowcolor=black@0.55", "shadowx=3", "shadowy=3"]
            if preset.get("box"):
                parts += [
                    "box=1",
                    f"boxcolor={preset.get('boxcolor', 'black@0.4')}",
                    f"boxborderw={preset.get('boxborderw', 14)}",
                ]

            if animation == "fade":
                fade_in = min(0.4, duration / 3)
                fade_out = min(0.4, duration / 3)
                parts.append(
                    f"alpha='if(lt(t-{start},{fade_in}),(t-{start})/{fade_in},"
                    f"if(lt({end}-t,{fade_out}),({end}-t)/{fade_out},1))'"
                )
            elif animation == "slide":
                slide = min(0.5, duration / 3)
                parts.append(
                    f"alpha='if(lt(t-{start},{slide}),(t-{start})/{slide},"
                    f"if(lt({end}-t,{slide}),({end}-t)/{slide},1))'"
                )

            filters.append("drawtext=" + ":".join(parts))
    return ",".join(filters)


def burn_text(
    suite,
    jobs: JobManager,
    job_id: str,
    project_id: str,
    asset_id: str,
    cards: List[Dict[str, Any]],
    style: str = "impacto",
    animation: str = "fade",
    font_file: str = "",
    encoder: str = "cpu",
    quality: str = "media",
    add_to_timeline: bool = False,
) -> Dict[str, Any]:
    """Queima os cartões de texto no vídeo escolhido."""
    if not cards:
        raise ToolError("NO_TEXT", "Nenhum texto para inserir.", 400)

    preset = STYLE_PRESETS.get(style) or STYLE_PRESETS["impacto"]
    font_file = font_file or default_font()
    path, asset = suite.asset_path(project_id, asset_id)
    if asset.get("kind") == "audio":
        raise ToolError("NEED_VIDEO", "Escolha um vídeo para receber o texto.", 422)

    # Dimensões reais do vídeo: sem elas o texto transborda em vídeo vertical.
    width = int(asset.get("width") or 0)
    height = int(asset.get("height") or 0)
    if not width or not height:
        try:
            probe = suite._probe(path)
            width = width or int(probe.get("width") or 0)
            height = height or int(probe.get("height") or 0)
        except Exception:  # noqa: BLE001 - segue com o padrão se o probe falhar
            pass

    work = _work_dir(suite, project_id)
    filter_chain = _build_filters(cards, preset, animation, font_file, work, width, height)
    if not filter_chain:
        raise ToolError("NO_TEXT", "Nenhum texto válido para inserir.", 400)

    out = work / f"{uuid.uuid4().hex}.mp4"
    video_codec = _pick_video_encoder(suite, "mp4", encoder)
    command = [suite.ffmpeg, "-i", str(path), "-vf", filter_chain, "-c:v", video_codec]
    if video_codec.endswith("_nvenc"):
        command += ["-rc", "vbr", "-cq", QUALITY.get(quality, QUALITY["media"])["cq"]]
    else:
        command += ["-preset", "veryfast", "-crf", QUALITY.get(quality, QUALITY["media"])["crf"]]
    if asset.get("hasAudio"):
        command += ["-c:a", "aac", "-b:a", "192k"]
    else:
        command += ["-an"]
    command += [str(out)]

    jobs.update(job_id, stage="Queimando texto no vídeo", percent=5)
    run_ffmpeg(
        jobs,
        job_id,
        command,
        duration=float(asset.get("duration") or 0),
        stage="Queimando texto no vídeo",
    )

    stem = Path(asset.get("name") or "video").stem
    created = register_asset(suite, project_id, out, f"{stem}_texto.mp4", kind="video")

    if add_to_timeline:
        with suite.lock:
            project = suite._load_project(project_id)
            from editor_suite import ClipCreate  # import local para evitar ciclo

            spec = ClipCreate(
                expectedRevision=int(project["revision"]),
                track="video",
                assetId=created["assetId"],
            )
            suite.add_clip(project_id, spec)

    return {"assets": [created], "cards": len(cards)}
