"""Catálogo das faixas de áudio e seleção por ordinal FFmpeg (a:N)."""

from __future__ import annotations

import hashlib
import json


def media_source_key(asset: dict) -> str:
    """Identity of an imported/relinked generation; not a content checksum."""
    parts = [str(asset.get(key) or '') for key in ('assetId', 'relativePath', 'mediaGeneration')]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def audio_variant_matches_source(variant: dict, original: dict) -> bool:
    key = variant.get('sourceMediaKey')
    if key is None:
        # Legacy variants are unambiguous only before the first supported relink.
        return not original.get('mediaGeneration')
    return key == media_source_key(original)


def audio_stream_catalog(streams: list) -> list[dict]:
    result = []
    for stream in streams:
        if not isinstance(stream, dict) or stream.get("codec_type") != "audio":
            continue
        tags = stream.get("tags") or {}
        ordinal = len(result)
        language = str(tags.get("language") or "und")[:24]
        handler = str(tags.get("handler_name") or "")
        if handler == "SoundHandler":
            handler = ""
        title = str(tags.get("title") or handler)[:160]
        codec = str(stream.get("codec_name") or "")[:32]
        channels = int(stream.get("channels") or 0)
        label = f"{ordinal + 1} · {language} · {codec} · {channels} canais"
        if title:
            label += f" · {title}"
        result.append(
            {
                "ordinal": ordinal,
                "index": int(stream.get("index", ordinal)),
                "language": language,
                "title": title,
                "codec": codec,
                "channels": channels,
                "label": label,
            }
        )
    return result


def audio_input_label(input_index: int, clip: dict) -> str:
    selection = clip.get("audioStream")
    if selection is None:
        return f"{input_index}:a"
    if type(selection) is not int or selection < 0 or selection > 255:
        raise ValueError("Faixa de áudio inválida")
    return f"{input_index}:a:{selection}"
