"""Cadeias `-af` do motor de audio (FASE 18). Puras: sem subprocesso."""

from __future__ import annotations

import math

SUPPORTED_OPS = ("normalize", "denoise", "compress", "limit", "duck", "enhance", "equalize")


def _equalize_bands(value: object) -> list[dict]:
    if not isinstance(value, list) or not 1 <= len(value) <= 8:
        raise ValueError('EQ exige 1 a 8 bandas com frequencyHz, gainDb e q opcional.')
    result = []
    for band in value:
        if not isinstance(band, dict) or set(band) - {'frequencyHz', 'gainDb', 'q'}:
            raise ValueError('Banda de EQ inválida.')
        clean = {}
        for field, minimum, maximum in (('frequencyHz', 20, 20000), ('gainDb', -24, 24), ('q', .1, 12)):
            number = band.get(field, 1 if field == 'q' else None)
            if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number):
                raise ValueError(f'Parâmetro de EQ inválido: {field}.')
            if not minimum <= number <= maximum:
                raise ValueError(f'{field} deve ficar entre {minimum} e {maximum}.')
            clean[field] = float(number)
        result.append(clean)
    return result

# Item 62/190: Essential Sound -- papeis de audio e a cadeia de cada um.
AUDIO_ROLES = ("dialogue", "music", "sfx", "ambience")
ROLE_OPS = {
    "dialogue": ("enhance",),
    "music": ("normalize",),
    "sfx": ("normalize", "limit"),
    "ambience": ("denoise", "normalize"),
}


def normalize_audio_role(role: object) -> str:
    """Papel desconhecido cai em dialogue (nunca quebra o processamento)."""
    texto = str(role or "").strip().lower()
    return texto if texto in AUDIO_ROLES else "dialogue"


def build_af(ops: list[dict], *, duck_source: bool = False) -> str:
    """Monta o filtro. `duck_source` indica cadeia do bed (sidechain)."""
    if not ops:
        raise ValueError("Nenhuma operacao de audio.")
    chain: list[str] = []
    for op in ops:
        kind = str(op.get("op") or "")
        if kind == "normalize":
            chain.append("loudnorm=I=-16:TP=-1.5:LRA=11")
        elif kind == 'equalize':
            for band in _equalize_bands(op.get('bands')):
                # Same parametric filter/units used by the clip effects registry.
                chain.append(f"equalizer=f={band['frequencyHz']:.4f}:t=q:w={band['q']:.4f}:g={band['gainDb']:.4f}")
        elif kind == "denoise":
            chain.append("afftdn=nf=-25")
        elif kind == "enhance":
            # Item 63: realce de fala -- tira o rumble grave, rebaixa o ruido
            # de fundo, comprime a dinamica e normaliza a loudness.
            chain.extend(
                [
                    "highpass=f=80",
                    "afftdn=nf=-25",
                    "acompressor=threshold=-20dB:ratio=3:attack=15:release=200",
                    "loudnorm=I=-16:TP=-1.5:LRA=11",
                ]
            )
        elif kind == "compress":
            chain.append("acompressor=threshold=-18dB:ratio=3:attack=20:release=250")
        elif kind == "limit":
            chain.append("alimiter=limit=0.95:latency=1:level=0")
        elif kind == "duck":
            if not duck_source:
                raise ValueError("duck exige faixa de voz (sidechain).")
            chain.append("sidechaincompress=threshold=-25dB:ratio=6:attack=20:release=400")
        else:
            raise ValueError(f"Operacao desconhecida: {kind}. Use {SUPPORTED_OPS}.")
    return ",".join(chain)


def validate_ops(ops: object) -> list[dict]:
    """Normaliza e valida a lista vinda da UI/Copiloto (sandbox leve)."""
    if not isinstance(ops, list) or not ops or len(ops) > 4:
        raise ValueError("Informe 1 a 4 operacoes.")
    clean = []
    for op in ops:
        if not isinstance(op, dict):
            raise ValueError("Operacao invalida.")
        kind = str(op.get("op") or "")
        if kind not in SUPPORTED_OPS:
            raise ValueError(f"Operacao desconhecida: {kind}.")
        if kind == 'equalize':
            if set(op) - {'op', 'bands'}:
                raise ValueError('Parâmetros desconhecidos de EQ.')
            clean.append({'op': kind, 'bands': _equalize_bands(op.get('bands'))})
        else:
            clean.append({"op": kind})
    if sum(1 for op in clean if op["op"] == "duck") > 1:
        raise ValueError("Um duck por vez.")
    return clean
