"""Importacao de legendas (item 123): SRT, VTT, ASS e SSA.

Parser PURO (sem disco): recebe nome + texto/bytes e devolve segmentos
``{start, end, text}``. Nao levanta por linha torta -- pula a linha e segue;
so levanta quando o arquivo nao tem nenhum segmento utilizavel ou o formato
nao e reconhecido. O I/O e a criacao dos clipes ficam na suite.
"""

from __future__ import annotations

import re

from .common import *  # noqa: F401,F403

__all__ = [
    "CAPTION_EXTENSIONS",
    "CAPTION_FORMATS",
    "detect_caption_format",
    "parse_caption_text",
    "parse_srt",
    "parse_vtt",
    "parse_ass",
    "build_caption_text",
    "build_srt",
    "build_vtt",
    "build_ass",
]

CAPTION_EXTENSIONS = (".srt", ".vtt", ".ass", ".ssa")
CAPTION_FORMATS = ("srt", "vtt", "ass", "ssa")
_FORMAT_BY_EXT = {".srt": "srt", ".vtt": "vtt", ".ass": "ass", ".ssa": "ssa"}
_MAX_SEGMENTS = 20000
_MAX_TEXT = 2000
_MIN_DURATION = 0.04
_ASS_FIELDS = (
    "layer", "start", "end", "style", "name",
    "marginl", "marginr", "marginv", "effect", "text",
)
_ASS_STYLE = (
    "Style: Default,Arial,64,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,"
    "0,0,0,0,100,100,0,0,1,3,0,2,40,40,48,1"
)
_ASS_STYLE_FORMAT = (
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
    "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
    "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
    "MarginL, MarginR, MarginV, Encoding"
)


def detect_caption_format(filename: str) -> str:
    """Formato pela extensao do arquivo ("" quando nao e legenda conhecida)."""
    name = str(filename or "").strip().lower()
    for suffix, fmt in _FORMAT_BY_EXT.items():
        if name.endswith(suffix):
            return fmt
    return ""


def _decode(content: Any) -> str:
    if isinstance(content, (bytes, bytearray)):
        texto = bytes(content).decode("utf-8-sig", errors="replace")
    else:
        texto = str(content or "").lstrip("\ufeff")
    # Normaliza CRLF/CR: o split de blocos depende de "\n" puro.
    return texto.replace("\r\n", "\n").replace("\r", "\n")


def _to_seconds(raw: Any) -> Optional[float]:
    """``HH:MM:SS,mmm`` / ``MM:SS.mmm`` / ``H:MM:SS.cc`` -> segundos."""
    value = str(raw or "").strip()
    if not value:
        return None
    # ASS usa centesimos; aceitamos ponto ou virgula em qualquer formato.
    value = value.replace(",", ".").split()[0] if value.split() else value
    parts = value.split(":")
    if len(parts) == 3:
        horas, minutos, segundos = parts
    elif len(parts) == 2:
        horas, minutos, segundos = "0", parts[0], parts[1]
    else:
        return None
    try:
        total = int(horas) * 3600 + int(minutos) * 60 + float(segundos)
    except ValueError:
        return None
    if total != total:  # NaN
        return None
    return max(0.0, total)


def _clean_text(text: Any, *, strip_tags: bool = False, ass: bool = False) -> str:
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    if ass:
        # Blocos de override do ASS: {\i1}, {\pos(...)}...
        value = re.sub(r"\{[^}]*\}", "", value)
        value = value.replace("\\N", "\n").replace("\\n", "\n")
    if strip_tags:
        value = re.sub(r"<[^>]*>", "", value)
    linhas = [linha.strip() for linha in value.split("\n")]
    return "\n".join(linha for linha in linhas if linha).strip()


def _segment(start: Optional[float], end: Optional[float], text: str, out: List[Dict[str, Any]]) -> None:
    if start is None or not text or len(out) >= _MAX_SEGMENTS:
        return
    if end is None or end <= start:
        end = start + _MIN_DURATION
    out.append(
        {
            "start": round(start, 3),
            "end": round(end, 3),
            "text": text[:_MAX_TEXT],
        }
    )


def _finish(out: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out.sort(key=lambda seg: (seg["start"], seg["end"]))
    return out


def _cue_lines(block: str) -> Optional[tuple]:
    """(start, end, corpo) de um bloco SRT/VTT, ou None se nao for cue."""
    linhas = block.split("\n")
    indice = next((i for i, linha in enumerate(linhas) if "-->" in linha), -1)
    if indice < 0:
        return None
    esquerda, _, direita = linhas[indice].partition("-->")
    inicio = _to_seconds(esquerda)
    # No VTT o fim vem seguido de settings (align/position...); pega o 1o token.
    tokens = direita.strip().split()
    fim = _to_seconds(tokens[0]) if tokens else None
    corpo = "\n".join(linhas[indice + 1:])
    return inicio, fim, corpo


def parse_srt(content: Any) -> List[Dict[str, Any]]:
    texto = _decode(content)
    out: List[Dict[str, Any]] = []
    for bloco in re.split(r"\n[ \t]*\n", texto):
        cue = _cue_lines(bloco)
        if cue is None:
            continue
        inicio, fim, corpo = cue
        _segment(inicio, fim, _clean_text(corpo), out)
    return _finish(out)


def parse_vtt(content: Any) -> List[Dict[str, Any]]:
    texto = _decode(content)
    out: List[Dict[str, Any]] = []
    for bloco in re.split(r"\n[ \t]*\n", texto):
        cue = _cue_lines(bloco)
        if cue is None:
            continue
        inicio, fim, corpo = cue
        _segment(inicio, fim, _clean_text(corpo, strip_tags=True), out)
    return _finish(out)


def parse_ass(content: Any) -> List[Dict[str, Any]]:
    """ASS e SSA compartilham o mesmo [Events]/Dialogue."""
    texto = _decode(content)
    out: List[Dict[str, Any]] = []
    campos: Optional[List[str]] = None
    em_eventos = False
    for linha_bruta in texto.split("\n"):
        linha = linha_bruta.strip()
        if linha.startswith("[") and linha.endswith("]"):
            em_eventos = linha.lower() == "[events]"
            campos = None
            continue
        if not em_eventos or ":" not in linha:
            continue
        chave, _, valor = linha.partition(":")
        chave = chave.strip().lower()
        if chave == "format":
            campos = [item.strip().lower() for item in valor.split(",")]
            continue
        if chave != "dialogue":
            continue
        nomes = campos or list(_ASS_FIELDS)
        partes = valor.lstrip().split(",", len(nomes) - 1)
        if len(partes) < len(nomes):
            continue
        dados = dict(zip(nomes, partes, strict=False))
        _segment(
            _to_seconds(dados.get("start")),
            _to_seconds(dados.get("end")),
            _clean_text(dados.get("text"), ass=True),
            out,
        )
    return _finish(out)


def _sniff_format(texto: str) -> str:
    cabeca = texto.lstrip()[:2000].lower()
    if cabeca.startswith("webvtt") or "webvtt" in cabeca.split("\n", 1)[0]:
        return "vtt"
    if "[events]" in cabeca:
        return "ass"
    if "-->" in texto and "," in texto:
        return "srt"
    if "-->" in texto:
        return "vtt"
    return ""


def parse_caption_text(
    filename: str, content: Any, forced_format: str = ""
) -> Dict[str, Any]:
    """{format, segments} a partir de um arquivo de legenda."""
    fmt = str(forced_format or "").strip().lower()
    if fmt not in ("srt", "vtt", "ass", "ssa"):
        fmt = detect_caption_format(filename) or _sniff_format(_decode(content))
    if fmt not in ("srt", "vtt", "ass", "ssa"):
        raise EditorSuiteError(
            "UNSUPPORTED_CAPTION_FORMAT",
            "Formato nao suportado. Use SRT, VTT, ASS ou SSA.",
            422,
        )
    parser = {"srt": parse_srt, "vtt": parse_vtt, "ass": parse_ass, "ssa": parse_ass}[fmt]
    segments = parser(content)
    if not segments:
        raise EditorSuiteError(
            "EMPTY_CAPTION_FILE",
            "Nenhuma legenda com tempo valido foi encontrada no arquivo.",
            422,
        )
    return {"format": fmt, "segments": segments}


# ---------------------------------------------------------------------------
# Escrita (item 124): exportar as legendas do projeto de volta para os 4
# formatos. A saida e deterministica e sempre ordenada por tempo.
# ---------------------------------------------------------------------------


def _num(value: Any, default: float = 0.0) -> float:
    try:
        resultado = float(value)
    except (TypeError, ValueError):
        return float(default)
    return float(default) if resultado != resultado else resultado


def _cues(segments: Any) -> List[Dict[str, Any]]:
    """Normaliza a lista de segmentos para escrita (ordem, texto, duracao)."""
    out: List[Dict[str, Any]] = []
    for segment in (segments or []):
        if not isinstance(segment, dict):
            continue
        texto = str(segment.get("text") or "").strip()
        if not texto:
            continue
        inicio = max(0.0, _num(segment.get("start"), 0.0))
        fim = _num(segment.get("end"), inicio + _MIN_DURATION)
        if fim <= inicio:
            fim = inicio + _MIN_DURATION
        out.append({"start": inicio, "end": fim, "text": texto[:_MAX_TEXT]})
    out.sort(key=lambda seg: (seg["start"], seg["end"]))
    return out[: _MAX_SEGMENTS]


def _clock(seconds: float) -> tuple:
    total = int(round(max(0.0, _num(seconds, 0.0)) * 1000))
    horas, resto = divmod(total, 3_600_000)
    minutos, resto = divmod(resto, 60_000)
    segundos, millis = divmod(resto, 1_000)
    return horas, minutos, segundos, millis


def _fmt_srt_time(seconds: float) -> str:
    h, m, s, ms = _clock(seconds)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_vtt_time(seconds: float) -> str:
    h, m, s, ms = _clock(seconds)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    h, m, s, ms = _clock(seconds)
    return f"{h}:{m:02d}:{s:02d}.{ms // 10:02d}"


def build_srt(segments: Any) -> str:
    blocos = []
    for indice, cue in enumerate(_cues(segments), start=1):
        texto = cue["text"].replace("\n", "\r\n")
        blocos.append(
            f"{indice}\r\n{_fmt_srt_time(cue['start'])} --> "
            f"{_fmt_srt_time(cue['end'])}\r\n{texto}\r\n"
        )
    return "\r\n".join(blocos)


def build_vtt(segments: Any) -> str:
    linhas = ["WEBVTT", ""]
    for indice, cue in enumerate(_cues(segments), start=1):
        linhas.append(str(indice))
        linhas.append(
            f"{_fmt_vtt_time(cue['start'])} --> {_fmt_vtt_time(cue['end'])}"
        )
        linhas.append(cue["text"])
        linhas.append("")
    return "\n".join(linhas)


def build_ass(segments: Any, *, title: str = "Legendas", ssa: bool = False) -> str:
    """ASS (v4.00+) ou SSA (v4.00). Estilo padrao sobrio, 1080p."""
    cabecalho = [
        "[Script Info]",
        f"ScriptType: {'v4.00' if ssa else 'v4.00+'}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "PlayResX: 1920",
        "PlayResY: 1080",
        f"Title: {str(title or 'Legendas').replace(chr(10), ' ')[:80]}",
        "",
        f"[{'V4 Styles' if ssa else 'V4+ Styles'}]",
        _ASS_STYLE_FORMAT,
        _ASS_STYLE,
        "",
        "[Events]",
        (
            "Format: Marked, Start, End, Style, Name, MarginL, MarginR, "
            "MarginV, Effect, Text"
            if ssa
            else "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
            "MarginV, Effect, Text"
        ),
    ]
    eventos = []
    for cue in _cues(segments):
        texto = cue["text"].replace("\n", "\\N")
        prefixo = "Marked=0" if ssa else "0"
        eventos.append(
            f"Dialogue: {prefixo},{_fmt_ass_time(cue['start'])},"
            f"{_fmt_ass_time(cue['end'])},Default,,0,0,0,,{texto}"
        )
    return "\n".join([*cabecalho, *eventos]) + "\n"


def build_caption_text(segments: Any, fmt: str = "srt") -> str:
    """Serializa os segmentos no formato pedido (srt/vtt/ass/ssa)."""
    fmt = str(fmt or "srt").strip().lower()
    if fmt == "srt":
        return build_srt(segments)
    if fmt == "vtt":
        return build_vtt(segments)
    if fmt == "ass":
        return build_ass(segments)
    if fmt == "ssa":
        return build_ass(segments, ssa=True)
    raise EditorSuiteError(
        "UNSUPPORTED_CAPTION_FORMAT",
        "Formato nao suportado. Use SRT, VTT, ASS ou SSA.",
        422,
    )
