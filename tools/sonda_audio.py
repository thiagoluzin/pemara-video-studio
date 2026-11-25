"""Executa CADA efeito de audio do registro no FFmpeg real.

Por que existe: `ffmpeg -h filter=X` responder OK **nao prova que o filtro
roda**. Neste projeto isso ja custou caro duas vezes -- `squeezev` esta
listado em `-h filter=xfade` e SEGFAULTA em qualquer resolucao.

Aqui a prova e a execucao: cadeia montada, `-f null -`, e o `stderr` do
FFmpeg na assercao. Roda com o valor PADRAO, o MINIMO e o MAXIMO de cada
parametro -- um efeito que so funciona no padrao nao esta pronto.

Uso:  python tools/sonda_audio.py
Saida: uma linha por efeito; codigo de saida 1 se algum falhar.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))

from editor_core.audio_registry import (  # noqa: E402
    AUDIO_EFFECTS,
    build_audio_effect,
    normalize_audio_values,
)

FONTE = "sine=frequency=440:sample_rate=48000:duration=0.35"


def _roda(cadeia: str) -> tuple[bool, str]:
    r = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", FONTE, "-af", cadeia, "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    erro = (r.stderr or "").strip().splitlines()
    return r.returncode == 0, (erro[0] if erro else "")


def _casos(efeito_id: str):
    """(rotulo, valores) -- padrao, tudo no minimo, tudo no maximo."""
    from editor_core.audio_registry import AUDIO_EFFECTS as R

    efeito = R[efeito_id]
    padrao = {p.key: p.padrao for p in efeito.params}
    minimo = {p.key: p.minimo for p in efeito.params}
    maximo = {p.key: p.maximo for p in efeito.params}
    return [
        ("padrao", padrao),
        ("minimo", minimo),
        ("maximo", maximo),
    ]


def main() -> int:
    falhas = []
    for efeito_id in AUDIO_EFFECTS:
        for rotulo, valores in _casos(efeito_id):
            # Passa pelo normalizador, como o render passa.
            limpos = normalize_audio_values(efeito_id, valores)
            try:
                cadeia = build_audio_effect(efeito_id, limpos)
            except Exception as exc:  # noqa: BLE001
                falhas.append(f"{efeito_id} [{rotulo}]: nao montou a cadeia: {exc}")
                print(f"FALHA {efeito_id:22} [{rotulo}] nao montou: {exc}")
                continue
            ok, erro = _roda(cadeia)
            if ok:
                print(f"ok    {efeito_id:22} [{rotulo}]")
            else:
                falhas.append(f"{efeito_id} [{rotulo}]: {erro[:160]}")
                print(f"FALHA {efeito_id:22} [{rotulo}] {erro[:110]}")

    print()
    if falhas:
        print(f"{len(falhas)} falha(s):")
        for item in falhas:
            print(" -", item)
        return 1
    print(f"{len(AUDIO_EFFECTS)} efeitos x 3 conjuntos de valores: todos executaram")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
