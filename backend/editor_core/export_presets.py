"""Perfis de entrega com restrições verificáveis pelo renderizador."""

from __future__ import annotations


def delivery_spec(spec: dict | None, settings: dict) -> dict:
    result = dict(spec or {})
    if result.get("compatibilityPreset") == "tvbox480":
        result.update(
            resolution="480p",
            width=None,
            height=None,
            fps=min(30.0, float(settings.get("fps") or 30.0)),
            container="mp4",
            upscale=False,
            compression="leve",
            crf=25,
            preset="fast",
            audioBitrateKbps=128,
            maxBitrateKbps=1200,
        )
    return result
