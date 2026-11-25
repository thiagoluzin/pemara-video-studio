"""Templates HyperFrames (FASE 19): title, technical_card, chart,
comparison, callout. Render 100% FFmpeg, deterministico.

Texto NUNCA gerado por modelo (secao 63): vem dos parametros, renderizado
por drawtext com fonte do sistema.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

FONT = "C\\\\:/Windows/Fonts/arial.ttf"


def _esc(text: str) -> str:
    """Escapa texto para drawtext dentro de aspas simples.

    O DOIS-PONTOS tem de ser escapado mesmo DENTRO de `'...'`: as aspas
    protegem a virgula, mas o parser de opcoes do FFmpeg corta no primeiro
    `:` cru e o filtro quebra ("No option name near ..."). Um titulo como
    "Capitulo 1: Introducao" derrubava o render -- e o texto vem do
    usuario, entao nao tem como evitar.
    """
    out = str(text or "").replace("\\", "\\\\").replace("'", "\\'")
    out = out.replace(":", "\\:")
    return out[:160]


def _drawtext(
    text: str,
    x: str,
    y: str,
    size: int,
    color: str = "white",
    alpha_in: float = 0.0,
    alpha_out: float = 0.0,
    duration: float = 0.0,
) -> str:
    """drawtext com fade opcional. Dentro de '...' virgula e dois-pontos
    sao literais (sem escape); FORA (fontfile) o `:` do drive e `\\\\:`."""
    fades = []
    if alpha_in > 0:
        fades.append(f"if(lt(t,{alpha_in}),t/{alpha_in},1)")
    if alpha_out > 0 and duration > 0:
        fades.append(f"if(gt(t,{duration - alpha_out}),({duration}-t)/{alpha_out},1)")
    base = f"drawtext=fontfile={FONT}:text='{_esc(text)}':x={x}:y={y}:fontsize={size}:fontcolor={color}"
    if fades:
        base += ":alpha='" + "*".join(fades) + "'"
    return base


def _base(width: int, height: int, color: str, duration: float, fps: int) -> list[str]:
    return [
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={width}x{height}:d={duration}:r={fps}",
    ]


def _run(ffmpeg: str, args: list[str], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args, str(target)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0 or not target.is_file():
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        raise RuntimeError(f"HyperFrame falhou: {proc.stderr[-500:]}")


def render_title(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    title = str(p.get("title") or "Titulo")
    subtitle = str(p.get("subtitle") or "")
    vf = ",".join(
        [
            _drawtext(
                title,
                "(w-text_w)/2",
                f"{h // 2 - 40}",
                max(24, h // 12),
                alpha_in=0.5,
                alpha_out=0.5,
                duration=duration,
            ),
            _drawtext(
                subtitle,
                "(w-text_w)/2",
                f"{h // 2 + 30}",
                max(16, h // 24),
                color="0xCCCCCC",
                alpha_in=0.8,
                alpha_out=0.5,
                duration=duration,
            ),
        ]
    )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x101828", duration, fps),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
        ],
        target,
    )


def render_technical_card(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    title = str(p.get("title") or "Hardware")
    lines = [str(x) for x in (p.get("lines") or [])][:4]
    filters = [
        f"drawbox=x=40:y=40:w=6:h={h - 80}:c=0x4DA3FF:t=fill",
        _drawtext(title, "70", "60", max(22, h // 14), color="0x4DA3FF"),
    ]
    for index, line in enumerate(lines):
        filters.append(_drawtext(line, "70", str(120 + index * 44), max(16, h // 26)))
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x0B0F19", duration, fps),
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
        ],
        target,
    )


def render_chart(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    title = str(p.get("title") or "Comparativo")
    raw = p.get("bars") or []
    bars = []
    for entry in raw[:5]:
        if isinstance(entry, dict):
            bars.append(
                (str(entry.get("label") or "")[:12], max(0.0, float(entry.get("value") or 0.0)))
            )
    if not bars:
        raise ValueError("chart precisa de bars:[{label,value}].")
    peak = max(value for _, value in bars) or 1.0
    filters = [_drawtext(title, "40", "30", max(20, h // 15))]
    area_w, area_h = w - 80, h - 140
    slot = area_w / len(bars)
    for index, (label, value) in enumerate(bars):
        bar_h = max(8.0, (value / peak) * area_h)
        x = 40 + index * slot + slot * 0.2
        filters.append(
            f"drawbox=x={x:.0f}:y={90 + area_h - bar_h:.0f}:w={slot * 0.6:.0f}:h={bar_h:.0f}:c=0x4DA3FF:t=fill"
        )
        filters.append(_drawtext(label, f"{x:.0f}", str(100 + area_h), max(12, h // 32)))
        filters.append(
            _drawtext(
                f"{value:g}",
                f"{x:.0f}",
                f"{86 + area_h - bar_h:.0f}",
                max(12, h // 32),
                color="0xFFDD55",
            )
        )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x101828", duration, fps),
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
        ],
        target,
    )


def render_comparison(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    left = str(p.get("left") or "A")
    right = str(p.get("right") or "B")
    filters = [
        f"drawbox=x=0:y=0:w={w // 2}:h={h}:c=0x14324A:t=fill",
        f"drawbox=x={w // 2}:y=0:w={w - w // 2}:h={h}:c=0x3A1F1F:t=fill",
        _drawtext(left, f"{w // 4 - 60}", f"{h // 2 - 20}", max(24, h // 12)),
        _drawtext(right, f"{w // 2 + w // 4 - 60}", f"{h // 2 - 20}", max(24, h // 12)),
        _drawtext("VS", f"{w // 2 - 20}", f"{h // 2 - 20}", max(20, h // 14), color="0xFFDD55"),
    ]
    _run(
        ffmpeg,
        [
            *_base(w, h, "black", duration, fps),
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
        ],
        target,
    )


def render_callout(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    text = str(p.get("text") or "Detalhe")
    filters = [
        f"drawbox=x=60:y={h // 2 - 50}:w={w - 120}:h=100:c=0xF5B301:t=fill",
        _drawtext(text, "90", f"{h // 2 - 18}", max(20, h // 15), color="0x1A1A1A"),
    ]
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x101828", duration, fps),
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(fps),
        ],
        target,
    )


def render_lower_third(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    """Item 33: barra inferior (o "lower third" de telejornal).

    Tarja na base com acento na esquerda: nome grande, cargo pequeno. O
    fade de entrada vem do `alpha` do drawtext, nao de um filtro a parte.
    """
    title = str(p.get("title") or "Nome")
    subtitle = str(p.get("subtitle") or "")
    band_h = max(90, h // 6)
    top = h - band_h - max(40, h // 12)
    filters = [
        f"drawbox=x=60:y={top}:w={w - 120}:h={band_h}:c=0x0B0F19@0.82:t=fill",
        f"drawbox=x=60:y={top}:w=8:h={band_h}:c=0xF5B301:t=fill",
        _drawtext(
            title, "96", str(top + band_h // 5), max(22, h // 14),
            alpha_in=0.4, alpha_out=0.4, duration=duration,
        ),
    ]
    if subtitle:
        filters.append(
            _drawtext(
                subtitle, "96", str(top + band_h // 2), max(14, h // 26),
                color="0xCCCCCC", alpha_in=0.6, alpha_out=0.4, duration=duration,
            )
        )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x101828", duration, fps),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
        ],
        target,
    )


def render_table(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    """Item 33: tabela. `rows` e lista de linhas; `headers` e opcional."""
    headers = [str(x) for x in (p.get("headers") or [])][:6]
    raw = [r for r in (p.get("rows") or []) if isinstance(r, (list, tuple))][:8]
    if not raw:
        raise ValueError("table precisa de rows (lista de listas).")
    colunas = max([len(headers), *(len(r) for r in raw)]) or 1
    colunas = max(1, min(colunas, 6))
    linhas = ([headers] if headers else []) + [
        [str(c) for c in r[:colunas]] for r in raw
    ]

    margem = 60
    topo = 90
    area_w = w - 2 * margem
    altura_linha = max(34, (h - topo - 80) // max(1, len(linhas)))
    col_w = area_w / colunas
    filters = []
    titulo = str(p.get("title") or "")
    if titulo:
        filters.append(_drawtext(titulo, str(margem), "30", max(20, h // 16)))
    # Grade: uma caixa por celula (borda) + o texto por cima.
    for li, linha in enumerate(linhas):
        y = topo + li * altura_linha
        for ci in range(colunas):
            x = margem + ci * col_w
            filters.append(
                f"drawbox=x={x:.0f}:y={y}:w={col_w:.0f}:h={altura_linha}:"
                f"c=0x2A3A52:t=1"
            )
            if ci < len(linha):
                cor = "0x4DA3FF" if (li == 0 and headers) else "white"
                filters.append(
                    _drawtext(
                        linha[ci], f"{x + 12:.0f}",
                        f"{y + altura_linha // 3:.0f}",
                        max(14, h // 30), color=cor,
                    )
                )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x0B0F19", duration, fps),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
        ],
        target,
    )


def render_intro(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    """Item 33: abertura. Titulo entra do fundo e uma tarja cresce.

    A tarja cresce com expressao em `t` do proprio drawbox (`w='min(...)'`),
    o que evita um filtro de animacao a parte -- e o FFmpeg valida a
    expressao na hora de montar o grafo.
    """
    title = str(p.get("title") or "Titulo")
    subtitle = str(p.get("subtitle") or "")
    meio = h // 2
    # A tarja cresce do CENTRO: `x` e `w` sao a mesma expressao, entao as
    # duas pontas andam juntas.
    largura = max(200, w // 3)
    filters = [
        f"drawbox=x='(w-min(t*{max(120, w // 2)},{largura}))/2':y={meio + 30}"
        f":w='min(t*{max(120, w // 2)},{largura})':h=4:c=0xF5B301:t=fill",
        _drawtext(
            title, "(w-text_w)/2", str(meio - 40), max(28, h // 9),
            alpha_in=0.6, alpha_out=0.4, duration=duration,
        ),
    ]
    if subtitle:
        filters.append(
            _drawtext(
                subtitle, "(w-text_w)/2", str(meio + 60), max(16, h // 24),
                color="0xCCCCCC", alpha_in=0.9, alpha_out=0.4, duration=duration,
            )
        )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x05070C", duration, fps),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
        ],
        target,
    )


def render_outro(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    """Item 33: encerramento. Titulo + creditos subindo (scroll)."""
    title = str(p.get("title") or "Obrigado")
    lines = [str(x) for x in (p.get("lines") or [])][:8]
    filters = [
        _drawtext(
            title, "(w-text_w)/2", str(max(40, h // 6)), max(26, h // 10),
            alpha_in=0.4, duration=duration,
        )
    ]
    # Scroll: `y` e expressao em `t`, entao os creditos sobem sozinhos.
    # SEM VIRGULA na expressao: drawtext termina a opcao na primeira virgula
    # fora de `text='...'`, e um `mod(a, b)` aqui partia o filtro no meio.
    vel = max(80, h // 5)
    for index, line in enumerate(lines):
        filters.append(
            _drawtext(
                line, "(w-text_w)/2",
                f"'{h + index * 60}-t*{vel}'",
                max(16, h // 26), color="0xBBBBBB",
            )
        )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x05070C", duration, fps),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
        ],
        target,
    )


def render_education(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    """Item 33: cartao de aula -- passos numerados com badge redondo."""
    title = str(p.get("title") or "Passo a passo")
    steps = [str(x) for x in (p.get("steps") or [])][:6]
    filters = [
        f"drawbox=x=50:y=40:w={w - 100}:h={h - 80}:c=0x0B0F19@0.7:t=1",
        _drawtext(title, "90", "80", max(22, h // 14), color="0x4DA3FF"),
    ]
    if not steps:
        steps = [str(p.get("body") or "Conteudo")]
    altura = max(40, (h - 220) // len(steps))
    for index, step in enumerate(steps):
        y = 170 + index * altura
        filters.append(
            f"drawbox=x=90:y={y}:w={max(36, altura - 14)}:h={max(36, altura - 14)}"
            f":c=0xF5B301:t=fill"
        )
        filters.append(
            _drawtext(str(index + 1), f"{90 + max(36, altura - 14) // 3}",
                      f"{y + 8}", max(18, h // 26), color="0x1A1A1A")
        )
        filters.append(
            _drawtext(step, f"{150 + max(36, altura - 14)}", f"{y + 10}",
                      max(16, h // 28))
        )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x101828", duration, fps),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
        ],
        target,
    )


def render_social(
    p: dict, ffmpeg: str, target: Path, w: int, h: int, duration: float, fps: int
) -> None:
    """Item 33: chamada de rede social -- @handle em destaque + tags."""
    handle = str(p.get("handle") or "@pemara")
    if not handle.startswith("@"):
        handle = "@" + handle
    text = str(p.get("text") or "")
    tags = [str(t) for t in (p.get("tags") or [])][:4]
    tags = [t if t.startswith("#") else f"#{t}" for t in tags]
    filters = [
        f"drawbox=x=0:y={h // 3}:w={w}:h={h // 3}:c=0x1B2A4A:t=fill",
        _drawtext(
            handle, "(w-text_w)/2", str(h // 3 + 30), max(28, h // 11),
            color="0xF5B301", alpha_in=0.4, alpha_out=0.4, duration=duration,
        ),
    ]
    if text:
        filters.append(
            _drawtext(text, "(w-text_w)/2", str(h // 2 - 10), max(18, h // 22))
        )
    if tags:
        filters.append(
            _drawtext(
                " ".join(tags), "(w-text_w)/2", str(h // 2 + 60),
                max(14, h // 30), color="0x9FC4FF",
            )
        )
    _run(
        ffmpeg,
        [
            *_base(w, h, "0x080B12", duration, fps),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps),
        ],
        target,
    )


TEMPLATES = {
    "title": {"render": render_title, "required": ["title"], "optional": ["subtitle"]},
    "technical_card": {
        "render": render_technical_card,
        "required": ["title"],
        "optional": ["lines"],
    },
    "chart": {"render": render_chart, "required": ["bars"], "optional": ["title"]},
    "comparison": {"render": render_comparison, "required": ["left", "right"], "optional": []},
    "callout": {"render": render_callout, "required": ["text"], "optional": []},
    # Item 33: os dez templates do plano (MGT do Premiere).
    "lower_third": {
        "render": render_lower_third,
        "required": ["title"],
        "optional": ["subtitle"],
    },
    "table": {
        "render": render_table,
        "required": ["rows"],
        "optional": ["headers", "title"],
    },
    "intro": {"render": render_intro, "required": ["title"], "optional": ["subtitle"]},
    "outro": {"render": render_outro, "required": ["title"], "optional": ["lines"]},
    "education": {
        "render": render_education,
        "required": ["title"],
        "optional": ["steps", "body"],
    },
    "social": {"render": render_social, "required": ["handle"], "optional": ["text", "tags"]},
}

# Os dez do item 33. `technical_card` continua valendo (projeto antigo), mas
# nao e do plano -- fica fora da lista para a UI nao prometer demais.
PLAN_TEMPLATES: tuple[str, ...] = (
    "title",
    "lower_third",
    "chart",
    "table",
    "callout",
    "comparison",
    "intro",
    "outro",
    "education",
    "social",
)


def list_templates() -> list[str]:
    return sorted(TEMPLATES)


def template_specs() -> list[dict]:
    """Ficha de cada template para a UI (ComboBox + formulario).

    Devolve so os campos serializaveis: a funcao de render nao atravessa a
    ponte QML.
    """
    return [
        {
            "id": key,
            "required": list(TEMPLATES[key]["required"]),
            "optional": list(TEMPLATES[key]["optional"]),
        }
        for key in PLAN_TEMPLATES
    ]


def validate(template: str, parameters: object) -> dict:
    """Valida template + parametros (sandbox de entrada, FASE 21 usa junto)."""
    info = TEMPLATES.get(str(template or ""))
    if info is None:
        raise ValueError(f"Template desconhecido: {template}. Use {list_templates()}.")
    if not isinstance(parameters, dict):
        raise ValueError("Parametros devem ser um objeto.")
    missing = [k for k in info["required"] if not parameters.get(k)]
    if missing:
        raise ValueError(f"Faltando: {', '.join(missing)}.")
    known = set(info["required"]) | set(info["optional"])
    unknown = sorted(set(parameters) - known - {"duration", "width", "height", "fps"})
    if unknown:
        raise ValueError(f"Parametros desconhecidos: {', '.join(unknown)}.")
    return dict(parameters)
