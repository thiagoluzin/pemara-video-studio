"""Executa os grafos de SUBMIXAGEM (item 60) no FFmpeg de verdade.

Mesma regra da `sonda_audio.py`: comparar a string do `filter_complex` nao
prova nada. Aqui cada caso e MONTADO e RODADO, e o `stderr` do FFmpeg decide.

Duas licoes que esta sonda aprendeu na pratica e que valem para quem for
mexer nela:

1. **O grafo tem de ser montado como o `render.py` monta.** A primeira versao
   passava `[a0]` como se fosse um rotulo existente, sem `build_audio_sources`
   produzir nada. Medido: o FFmpeg **aceita um rotulo indefinido em silencio**
   e o liga a PRIMEIRA entrada -- `[zzz]anull[m]` roda com `rc=0` e processa o
   audio do input 0. Com isso as medicoes de solo e de fader mediam a mesma
   entrada duas vezes e davam resultados que pareciam plausiveis. Por isso
   cada caso aqui comeca por `build_audio_sources`.
2. **`volume=0` e silencio, mas isso nao basta para provar um mudo**: o que
   se mede e o que sai no master, com um filtro que isole a banda do tom.

Uso:  .venv/Scripts/python.exe tools/sonda_submix.py
Sai com 1 se qualquer caso falhar.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))

from editor_core.render_graph import (  # noqa: E402
    build_audio_sources,
    build_submix_graph,
    rotulos_do_grafo,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
# Tons distintos por entrada: sem isso "solo" e "bus -> bus" nao tem como ser
# medidos -- com duas fontes iguais o resultado e o mesmo dos dois jeitos.
GRAVE = "sine=frequency=440:sample_rate=48000:duration=1.0"
AGUDO = "sine=frequency=3000:sample_rate=48000:duration=1.0"
# Tres `lowpass` em cascata (36 dB/oitava) isolam o tom grave. Calibrado:
# grave -24.4 dB, agudo -74.3 dB. Um `lowpass` so nao bastava (12 dB/oitava
# deixa vazar o agudo) e um `bandpass` estreito tambem nao.
CASCATA = "lowpass=f=600,lowpass=f=600,lowpass=f=600"

MASTER = {"id": "master", "name": "Master"}


def _buses(*extras: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [dict(extra) for extra in extras] + [dict(MASTER)]


def _especificacoes(tons: Sequence[str]) -> List[Dict[str, Any]]:
    """Uma entrada de audio por tom, como o `render.py` monta."""
    return [
        {
            "input": indice,
            "sourceStart": 0.0,
            "duration": 1.0,
            "speed": 1.0,
            "volume": 1.0,
        }
        for indice in range(len(tons))
    ]


def monta(
    tons: Sequence[str],
    destino_por_entrada: Sequence[str],
    buses: Sequence[Dict[str, Any]],
) -> Tuple[List[str], str, int, Sequence[str]]:
    """(filtros, rotulo de saida, n_entradas, tons) -- como o caminho do render."""
    especificacoes = _especificacoes(tons)
    fonte, labels = build_audio_sources(especificacoes, prefix="a")
    rotas = [
        (labels[indice], destino)
        for indice, destino in enumerate(destino_por_entrada)
    ]
    bus_filtros, rotulo = build_submix_graph(rotas, buses)
    return list(fonte) + list(bus_filtros), rotulo, len(tons), tons


def _roda(filtros: Sequence[str], rotulo: str, tons: Sequence[str]) -> Tuple[int, str]:
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
    for tom in tons:
        cmd += ["-f", "lavfi", "-i", tom]
    cmd += ["-filter_complex", ";".join(filtros), "-map", f"[{rotulo}]", "-f", "null", "-"]
    processo = subprocess.run(cmd, capture_output=True, text=True)
    return processo.returncode, (processo.stderr or "").strip()[:600]


def _rms(
    filtros: Sequence[str],
    rotulo: str,
    tons: Sequence[str],
    medida: str = "",
) -> float:
    """Nivel (dB) da saida. -100.0 quando e silencio."""
    extra = f"{medida}," if medida else ""
    cmd = [FFMPEG, "-hide_banner", "-y"]
    for tom in tons:
        cmd += ["-f", "lavfi", "-i", tom]
    cmd += [
        "-filter_complex",
        ";".join(list(filtros) + [f"[{rotulo}]{extra}volumedetect[medido]"]),
        "-map",
        "[medido]",
        "-f",
        "null",
        "-",
    ]
    processo = subprocess.run(cmd, capture_output=True, text=True)
    texto = (processo.stdout or "") + (processo.stderr or "")
    achado = re.search(r"mean_volume:\s*(-?[\d.]+|-inf)\s*dB", texto)
    if not achado:
        return -100.0
    return -100.0 if achado.group(1) == "-inf" else float(achado.group(1))


TRES_BUSES = _buses(
    {"id": "dialogue", "name": "Dialogue Bus", "kind": "voice"},
    {"id": "music", "name": "Music Bus", "kind": "music"},
    {"id": "effects", "name": "Effects Bus", "kind": "sfx"},
)

# nome -> (tons, destino de cada entrada, buses)
CASOS: Dict[str, Tuple[Sequence[str], Sequence[str], List[Dict[str, Any]]]] = {
    "uma trilha no master": ((GRAVE,), ("master",), _buses()),
    "duas trilhas no master": ((GRAVE, AGUDO), ("master", "master"), _buses()),
    "os tres buses do plano": (
        (GRAVE, AGUDO, GRAVE),
        ("dialogue", "music", "effects"),
        TRES_BUSES,
    ),
    "bus mudo": ((GRAVE,), ("dialogue",), _buses({"id": "dialogue", "muted": True})),
    "bus em solo cala os outros": (
        (GRAVE, AGUDO),
        ("dialogue", "music"),
        _buses({"id": "dialogue"}, {"id": "music", "solo": True}),
    ),
    "bus alimenta bus": (
        (GRAVE,),
        ("passos",),
        _buses({"id": "passos", "output": "effects"}, {"id": "effects", "output": "master"}),
    ),
    "bus com compressor multibanda": (
        (GRAVE,),
        ("dialogue",),
        _buses(
            {"id": "dialogue", "effects": [{"type": "multiband_compressor", "params": {}}]}
        ),
    ),
    "bus com pan": ((GRAVE,), ("dialogue",), _buses({"id": "dialogue", "pan": -0.8})),
    "bus com reverb": (
        (GRAVE,),
        ("effects",),
        _buses({"id": "effects", "effects": [{"type": "reverb", "params": {}}]}),
    ),
    "ciclo entre buses": (
        (GRAVE,),
        ("a",),
        _buses({"id": "a", "output": "b"}, {"id": "b", "output": "a"}),
    ),
    "bus que nao existe": ((GRAVE,), ("fantasma",), _buses()),
    "todos os buses mudos": (
        (GRAVE, AGUDO),
        ("dialogue", "music"),
        _buses({"id": "dialogue", "muted": True}, {"id": "music", "muted": True}),
    ),
    "bus mudo com efeito que levanta sinal": (
        (GRAVE,),
        ("dialogue",),
        _buses(
            {
                "id": "dialogue",
                "muted": True,
                "effects": [{"type": "normalize", "params": {}}],
            }
        ),
    ),
    "os dezoito efeitos num bus": (
        (GRAVE,),
        ("dialogue",),
        _buses(
            {
                "id": "dialogue",
                "effects": [
                    {"type": tipo, "params": {}}
                    for tipo in (
                        "parametric_eq",
                        "graphic_eq",
                        "compressor",
                        "multiband_compressor",
                        "limiter",
                        "noise_gate",
                        "expander",
                        "de_esser",
                        "high_pass",
                        "low_pass",
                        "notch",
                        "chorus",
                        "flanger",
                        "pitch_shift",
                        "reverb",
                        "delay",
                        "normalize",
                        "loudness",
                    )
                ],
            }
        ),
    ),
}


def main() -> int:
    falhas = 0
    for nome, (tons, destinos, buses) in CASOS.items():
        filtros, rotulo, n_entradas, _tons = monta(tons, destinos, buses)
        if not filtros:
            esperado_vazio = not tons
            print(("ok   " if esperado_vazio else "FALHA") + f" {nome} (grafo vazio)")
            if not esperado_vazio:
                falhas += 1
            continue

        consumidos, produzidos = rotulos_do_grafo(filtros, n_entradas)
        faltando = consumidos - produzidos
        if faltando:
            # O FFmpeg nao reclamaria: ele ligaria o rotulo a primeira entrada.
            print(f"FALHA {nome} (rotulos consumidos e nao produzidos: {sorted(faltando)})")
            falhas += 1
            continue

        codigo, erro = _roda(filtros, rotulo, tons)
        print(("ok   " if codigo == 0 else "FALHA") + f" {nome}")
        if codigo != 0:
            falhas += 1
            print("      grafo:", ";".join(filtros)[:400])
            print("      erro :", erro)

    # Medicoes. Cada uma separa duas hipoteses que a execucao sozinha nao
    # separa: "o grafo roda" nao quer dizer "o fader vale".
    _SEM_SOLO = _buses({"id": "dialogue"}, {"id": "music"})
    _COM_SOLO = _buses({"id": "dialogue"}, {"id": "music", "solo": True})

    medicoes = [
        (
            "fader do bus a 0.5 abaixa ~6 dB",
            monta((GRAVE,), ("dialogue",), _buses({"id": "dialogue"})),
            monta((GRAVE,), ("dialogue",), _buses({"id": "dialogue", "volume": 0.5})),
            "",
            lambda a, b: b < a - 5.0,
        ),
        (
            "bus mudo e silencio",
            monta((GRAVE,), ("dialogue",), _buses({"id": "dialogue"})),
            monta((GRAVE,), ("dialogue",), _buses({"id": "dialogue", "muted": True})),
            "",
            lambda a, b: b < -60.0,
        ),
        (
            "somar duas trilhas NAO abaixa a primeira",
            monta((GRAVE,), ("master",), _buses()),
            monta((GRAVE, GRAVE), ("master", "master"), _buses()),
            "",
            lambda a, b: b > a - 1.0,
        ),
        (
            "solo no music tira o dialogue do mix",
            monta((GRAVE, AGUDO), ("dialogue", "music"), _SEM_SOLO),
            monta((GRAVE, AGUDO), ("dialogue", "music"), _COM_SOLO),
            CASCATA,
            lambda a, b: b < a - 40.0,
        ),
        (
            "bus alimentando bus mantem o sinal",
            monta((GRAVE,), ("passos",), _buses({"id": "passos"})),
            monta(
                (GRAVE,),
                ("passos",),
                _buses({"id": "passos", "output": "effects"}, {"id": "effects"}),
            ),
            "",
            lambda a, b: abs(a - b) < 1.0,
        ),
        (
            "o fader do bus PAI vale para o bus filho",
            monta(
                (GRAVE,),
                ("passos",),
                _buses({"id": "passos", "output": "effects"}, {"id": "effects"}),
            ),
            monta(
                (GRAVE,),
                ("passos",),
                _buses(
                    {"id": "passos", "output": "effects"},
                    {"id": "effects", "volume": 0.5},
                ),
            ),
            "",
            lambda a, b: b < a - 5.0,
        ),
    ]
    for nome, (f_um, r_um, _n_um, t_um), (f_dois, r_dois, _n_dois, t_dois), medida, verifica in medicoes:
        if not f_um or not f_dois:
            print(f"FALHA {nome} (grafo vazio)")
            falhas += 1
            continue
        nivel_a = _rms(f_um, r_um, t_um, medida)
        nivel_b = _rms(f_dois, r_dois, t_dois, medida)
        ok = verifica(nivel_a, nivel_b)
        print(("ok   " if ok else "FALHA") + f" {nome} ({nivel_a:.1f} -> {nivel_b:.1f} dB)")
        if not ok:
            falhas += 1

    total = len(CASOS) + len(medicoes)
    if falhas:
        print(f"\n{total} casos, {falhas} FALHAS")
        return 1
    print(f"\n{total} casos: todos executaram, fecharam o grafo e mediram o esperado")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
