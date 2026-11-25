"""Item 35: Scene Text — os seis modos de texto na cena.

O Premiere tem "Scene Text Detection" e pouco mais. O plano pede SEIS
modos; `Tracked Card` e `Callout` ja existiam (`overlay.py`, FASE 22).
Faltavam quatro, e estao aqui:

======================  ================================================
``object_text``         texto grudado no objeto: cresce e encolhe com a
                        caixa rastreada.
``spatial_text``        texto com PROFUNDIDADE: caixa maior = mais perto =
                        fonte maior e mais baixa, com sombra para o relevo.
``surface_text``        texto DEFORMADO numa superficie: a placa e gerada,
                        passa por `perspective` e cai no quadrilatero
                        rastreado ("letreiro na parede vista de lado").
``screen_replacement``  troca a tela: mesma deformacao, mas a placa e a
                        imagem que o usuario mandou (celular, TV, monitor).
======================  ================================================

Os dois ultimos sao a MESMA maquina (gerar placa -> `perspective` ->
`overlay`); so muda de onde vem a placa. Object e spatial sao drawtext puro.

Duas armadilhas do `perspective`, ambas descobertas medindo pixel:

1. **Ele nao e um compositor.** O quadro de saida tem o tamanho da entrada e
   o que fica FORA do quadrilatero e preenchido com o pixel de borda. Por
   isso a placa tem uma MARGEM TRANSPARENTE: o vazamento de borda vira
   transparente e o `overlay` deixa o video passar.
2. **O sentido e o "destination"**, ao contrario do que o nome sugere na
   primeira leitura: os `x0..y3` sao onde os cantos da FONTE caem. Com
   `sense=source` a placa toma o quadro inteiro.

E uma terceira, do `drawbox`: sem `replace=1` ele pinta o RGB e deixa o
alpha em zero -- a placa sairia invisivel (o `overlay` nao ve nada).
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

FONT = "C\\\\:/Windows/Fonts/arial.ttf"

__all__ = [
    "MODES_COM_PLACA",
    "SCENE_TEXT_LABELS",
    "SCENE_TEXT_MODES",
    "build_plate_filters",
    "build_scene_text_filters",
    "normalize_mode",
    "render_scene_text",
    "track_segments",
]

SCENE_TEXT_MODES: Tuple[str, ...] = (
    "surface_text",
    "object_text",
    "tracked_card",
    "spatial_text",
    "callout",
    "screen_replacement",
)

SCENE_TEXT_LABELS: Dict[str, str] = {
    "surface_text": "Texto em superficie",
    "object_text": "Texto no objeto",
    "tracked_card": "Cartao rastreado",
    "spatial_text": "Texto espacial",
    "callout": "Chamada",
    "screen_replacement": "Troca de tela",
}

# Modos que precisam de uma SEGUNDA entrada (a placa a deformar).
MODES_COM_PLACA = ("surface_text", "screen_replacement")

# Fracao da altura da caixa que vira corpo de texto.
TEXTO_RAZAO = 0.30
# Relevo do modo espacial: a sombra sai deslocada deste tanto.
SOMBRA_PX = 3
# Margem transparente da placa, em fracao do lado. Ver armadilha (1) acima.
MARGEM_PLACA = 0.04


def _esc(text: str) -> str:
    out = str(text or "").replace("\\", "\\\\").replace("'", "\\'")
    return out.replace(":", "\\:")[:80]


def normalize_mode(raw: Any) -> str:
    """Id canonico do modo; `""` se nao for nenhum dos seis."""
    chave = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    return chave if chave in SCENE_TEXT_MODES else ""


def _quad_do_ponto(ponto: Dict[str, Any], x: float, y: float, w: float, h: float):
    """Quatro cantos (TL, TR, BL, BR) da amostra.

    O tracking planar pode trazer `quad` com os quatro cantos de verdade
    (`planar.py`); quando so ha a caixa alinhada, derivamos os cantos dela —
    a deformacao vira identidade, e o texto ainda cai no lugar certo.
    """
    cru = ponto.get("quad")
    if isinstance(cru, (list, tuple)) and len(cru) == 4:
        cantos = []
        for canto in cru:
            if not isinstance(canto, (list, tuple)) or len(canto) < 2:
                break
            cantos.append((float(canto[0]), float(canto[1])))
        else:
            return tuple(cantos)
    return ((x, y), (x + w, y), (x, y + h), (x + w, y + h))


def track_segments(track: Any) -> List[Dict[str, Any]]:
    """Tracking -> amostras validas, ordenadas por tempo.

    Amostra sem `x`/`y` e buraco de tracking (o objeto saiu de quadro): cai
    fora, e o trecho anterior se estica ate a proxima amostra valida.
    """
    if not isinstance(track, (list, tuple)):
        return []
    pontos: List[Dict[str, Any]] = []
    for ponto in track:
        if not isinstance(ponto, dict):
            continue
        if ponto.get("x") is None or ponto.get("y") is None:
            continue
        try:
            x = float(ponto["x"])
            y = float(ponto["y"])
            w = float(ponto.get("w") or 120.0)
            h = float(ponto.get("h") or 60.0)
            t = float(ponto.get("t") or 0.0)
        except (TypeError, ValueError):
            continue
        pontos.append(
            {"t": t, "x": x, "y": y, "w": w, "h": h,
             "quad": _quad_do_ponto(ponto, x, y, w, h)}
        )
    pontos.sort(key=lambda p: p["t"])
    return pontos


def _janelas(pontos: Sequence[Dict[str, Any]]):
    """Cada amostra com a janela [inicio, fim) em que ela vale."""
    saida = []
    for indice, ponto in enumerate(pontos):
        fim = pontos[indice + 1]["t"] if indice + 1 < len(pontos) else ponto["t"] + 3600.0
        saida.append((ponto["t"], max(fim, ponto["t"] + 0.001), ponto))
    return saida


# ----------------------------------------------------------------------
# modos de drawtext (object / spatial)
# ----------------------------------------------------------------------
def _drawtext_em(
    texto: str, x: float, y: float, size: float, cor: str, inicio: float, fim: float
) -> str:
    return (
        f"drawtext=fontfile={FONT}:text='{_esc(texto)}':x={x:.0f}:y={y:.0f}"
        f":fontsize={max(8, size):.0f}:fontcolor={cor}"
        f":enable='between(t,{inicio:.3f},{fim:.3f})'"
    )


def build_object_text_filters(
    pontos: Sequence[Dict[str, Any]],
    text: str,
    *,
    cor: str = "0xF5B301",
) -> List[str]:
    """Texto que acompanha a caixa: a fonte e uma fracao da ALTURA dela."""
    if not pontos:
        raise ValueError("Tracking sem pontos validos.")
    filtros = []
    for inicio, fim, ponto in _janelas(pontos):
        x, y, w, h = ponto["x"], ponto["y"], ponto["w"], ponto["h"]
        size = h * TEXTO_RAZAO
        # Placa: um pouco maior que o texto, do mesmo tamanho da caixa.
        filtros.append(
            f"drawbox=x={x:.0f}:y={y:.0f}:w={w:.0f}:h={size * 1.25:.0f}"
            f":c=0x0B0F19@0.55:t=fill"
            f":enable='between(t,{inicio:.3f},{fim:.3f})'"
        )
        filtros.append(_drawtext_em(text, x + 8, y + size * 0.1, size, cor, inicio, fim))
    return filtros


def build_spatial_text_filters(
    pontos: Sequence[Dict[str, Any]],
    text: str,
    *,
    cor: str = "white",
    sombra: str = "0x000000@0.65",
) -> List[str]:
    """Profundidade: a maior caixa da trilha define o "perto".

    `profundidade` vai de 0 (longe) a 1 (perto) e escala a fonte; o texto
    tambem desce um pouco quando chega perto, como um letreiro em perspectiva.
    """
    if not pontos:
        raise ValueError("Tracking sem pontos validos.")
    maior_w = max(p["w"] for p in pontos) or 1.0
    filtros = []
    for inicio, fim, ponto in _janelas(pontos):
        x, y, w, h = ponto["x"], ponto["y"], ponto["w"], ponto["h"]
        profundidade = min(1.0, max(0.0, w / maior_w))
        size = (h * TEXTO_RAZAO) * (0.6 + 0.4 * profundidade)
        # Perto = mais baixo no quadro (a "base" da cena).
        y_efetivo = y + (h - size) * (0.35 + 0.5 * profundidade)
        filtros.append(
            _drawtext_em(text, x + SOMBRA_PX, y_efetivo + SOMBRA_PX, size, sombra, inicio, fim)
        )
        filtros.append(_drawtext_em(text, x, y_efetivo, size, cor, inicio, fim))
    return filtros


# ----------------------------------------------------------------------
# modos com placa (surface / screen replacement)
# ----------------------------------------------------------------------
def build_plate_filters(
    pontos: Sequence[Dict[str, Any]],
) -> List[str]:
    """Deforma a SEGUNDA entrada (`[1]`) sobre cada quadrilatero rastreado.

    Um `perspective` por trecho, cada um com `enable` na sua janela, e um
    `overlay` por trecho emendando na cadeia. `split` alimenta todos.

    A placa ja vem do tamanho do QUADRO com margem transparente (ver
    `_placa`), e `sense=destination` diz que os cantos da fonte caem nos
    cantos do quadrilatero.
    """
    if not pontos:
        raise ValueError("Tracking sem pontos validos.")
    janelas = _janelas(pontos)
    filtros: List[str] = []
    if len(janelas) > 1:
        filtros.append(
            f"[1]split={len(janelas)}" + "".join(f"[s{i}]" for i in range(len(janelas)))
        )
    for indice, (_inicio, _fim, ponto) in enumerate(janelas):
        entrada = f"[s{indice}]" if len(janelas) > 1 else "[1]"
        (tl, tr, bl, br) = ponto["quad"]
        filtros.append(
            f"{entrada}format=rgba,"
            f"perspective=x0={tl[0]:.1f}:y0={tl[1]:.1f}:x1={tr[0]:.1f}:y1={tr[1]:.1f}"
            f":x2={bl[0]:.1f}:y2={bl[1]:.1f}:x3={br[0]:.1f}:y3={br[1]:.1f}"
            f":interpolation=cubic:sense=destination[p{indice}]"
        )
    rotulo = "[0]"
    for indice, (inicio, fim, _ponto) in enumerate(janelas):
        proximo = "[saida]" if indice == len(janelas) - 1 else f"[m{indice}]"
        filtros.append(
            f"{rotulo}[p{indice}]overlay=eof_action=pass"
            f":enable='between(t,{inicio:.3f},{fim:.3f})'{proximo}"
        )
        rotulo = proximo
    return filtros


def build_scene_text_filters(
    mode: str,
    track: Any,
    text: str = "",
    **opcoes: Any,
) -> List[str]:
    """Filtros FFmpeg de um modo. Puro: nao roda nada, nao toca disco.

    `surface_text`/`screen_replacement` devolvem um grafo de DUAS entradas
    (o video em `[0]`, a placa em `[1]`); os outros, filtros de corrente
    simples sobre `[0]`.
    """
    chave = normalize_mode(mode)
    if not chave:
        raise ValueError(f"Modo desconhecido: {mode}. Use {list(SCENE_TEXT_MODES)}.")
    pontos = track_segments(track)
    if not pontos:
        raise ValueError("Tracking sem pontos validos.")
    if chave == "object_text":
        return build_object_text_filters(pontos, text, **opcoes)
    if chave == "spatial_text":
        return build_spatial_text_filters(pontos, text, **opcoes)
    if chave in MODES_COM_PLACA:
        return build_plate_filters(pontos, **opcoes)
    # `tracked_card` e `callout` seguem em `overlay.py` (FASE 22): este
    # modulo nao reimplementa o que ja funciona.
    raise ValueError(
        f"'{chave}' e renderizado por render_tracked_callout (overlay.py)."
    )


# ----------------------------------------------------------------------
# render
# ----------------------------------------------------------------------
def frame_size(ffprobe: str, source: Path) -> Tuple[int, int]:
    """(largura, altura) do primeiro stream de video."""
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", str(source)],
        capture_output=True, text=True, timeout=60,
    )
    try:
        largura, altura = proc.stdout.strip().split(",")[:2]
        return max(2, int(largura)), max(2, int(altura))
    except (ValueError, AttributeError):
        raise RuntimeError("Nao consegui medir o video de entrada.") from None


def _placa_de_texto(
    ffmpeg: str, text: str, destino: Path, w: int, h: int
) -> Path:
    """Placa de texto: quadro inteiro, fundo TRANSPARENTE, margem livre.

    `replace=1` no `drawbox` e obrigatorio: sem ele o drawbox pinta o RGB e
    deixa o alpha em zero, e o `overlay` nao ve placa nenhuma.
    """
    mx, my = max(2, int(w * MARGEM_PLACA)), max(2, int(h * MARGEM_PLACA))
    vf = (
        "colorchannelmixer=aa=0,"
        f"drawbox=x={mx}:y={my}:w={w - 2 * mx}:h={h - 2 * my}"
        ":c=0x0B0F19@0.85:t=fill:replace=1"
    )
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:d=1,format=rgba",
        "-vf", vf, "-frames:v", "1", str(destino),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0 or not destino.is_file():
        raise RuntimeError(f"Nao gerei a placa: {(proc.stderr or '').strip()[-300:]}")
    return destino


def _placa_de_imagem(
    ffmpeg: str, imagem: Path, destino: Path, w: int, h: int
) -> Path:
    """Placa a partir da imagem do usuario: escalada e CENTRADA, com margem
    transparente em volta (a margem e o que impede o vazamento do warp)."""
    mx, my = max(2, int(w * MARGEM_PLACA)), max(2, int(h * MARGEM_PLACA))
    largura, altura = w - 2 * mx, h - 2 * my
    vf = (
        f"format=rgba,scale={largura}:{altura}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black@0"
    )
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(imagem), "-vf", vf, "-frames:v", "1", str(destino),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0 or not destino.is_file():
        raise RuntimeError(f"Nao preparei a imagem: {(proc.stderr or '').strip()[-300:]}")
    return destino


def render_scene_text(
    ffmpeg: str,
    source: Path,
    track: Any,
    text: str,
    target: Path,
    *,
    mode: str = "object_text",
    replacement: Optional[Path] = None,
    ffprobe: Optional[str] = None,
) -> Path:
    """Renderiza o modo escolhido sobre `source`. FFmpeg de verdade."""
    chave = normalize_mode(mode)
    if not chave:
        raise ValueError(f"Modo desconhecido: {mode}.")
    filtros = build_scene_text_filters(chave, track, text)
    fonte = Path(source)
    alvo = Path(target)
    alvo.parent.mkdir(parents=True, exist_ok=True)
    temporario = alvo.with_name(f".{alvo.stem}.{uuid.uuid4().hex}.mp4")

    pasta: Optional[Path] = None
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(fonte)]
    try:
        if chave in MODES_COM_PLACA:
            pasta = Path(tempfile.mkdtemp(prefix="pvs-scene-"))
            sonda = ffprobe or shutil.which("ffprobe") or "ffprobe"
            largura, altura = frame_size(sonda, fonte)
            if chave == "screen_replacement":
                if replacement is None or not Path(replacement).is_file():
                    raise ValueError("screen_replacement precisa de uma imagem de troca.")
                placa = _placa_de_imagem(
                    ffmpeg, Path(replacement), pasta / "placa.png", largura, altura
                )
            else:
                placa = _placa_de_texto(
                    ffmpeg, text, pasta / "placa.png", largura, altura
                )
            cmd += ["-loop", "1", "-i", str(placa)]
        # Em `-filter_complex` todo filtro precisa de entrada E saida
        # rotuladas: sem o `[0]...[saida]` o FFmpeg responde "Cannot find an
        # unused video input stream to feed the unlabeled input pad".
        if chave in MODES_COM_PLACA:
            grafo = ";".join(filtros)
        else:
            grafo = "[0]" + ",".join(filtros) + "[saida]"
        cmd += [
            "-filter_complex", grafo,
            "-map", "[saida]",
            # `?` = o audio e opcional: fonte sem faixa de som nao pode
            # derrubar o render.
            "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "copy", str(temporario),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if proc.returncode != 0 or not temporario.is_file():
            raise RuntimeError(
                f"Scene Text falhou: {(proc.stderr or '').strip()[-400:]}"
            )
        temporario.replace(alvo)
        return alvo
    finally:
        if pasta is not None:
            shutil.rmtree(pasta, ignore_errors=True)
        if temporario.is_file():
            try:
                temporario.unlink()
            except OSError:
                pass
