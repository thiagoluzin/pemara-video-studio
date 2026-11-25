"""Testes do grafo de submixagem EXECUTADO no FFmpeg (item 60).

A sonda (`tools/sonda_submix.py`) ja provou 20 casos. Estes testes
repetem a prova na suite, para que qualquer regressao no grafo seja
pega pelo CI -- nao por uma sonda manual.

A regra do item: comparar o TEXTO do filter_complex nao prova que o
FFmpeg aceita o grafo. Executar e a unica prova.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any, Dict, List, Sequence, Tuple

import pytest

from editor_core.render_graph import build_audio_sources, build_submix_graph, rotulos_do_grafo
from editor_core.submix import MASTER, normalize_submixes

FFMPEG = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
TEM_FFMPEG = FFMPEG is not None
skip_sem_ffmpeg = pytest.mark.skipif(not TEM_FFMPEG, reason="ffmpeg nao instalado")

TOM = "sine=frequency=440:sample_rate=48000:duration=1.0"


def _especificacoes(tons: Sequence[str]) -> List[Dict[str, Any]]:
    """Especificações de áudio como o `render.py` as monta."""
    return [
        {
            "input": i,
            "sourceStart": 0.0,
            "duration": 1.0,
            "speed": 1.0,
            "volume": 1.0,
            "pan": 0.0,
            "delay": 0.0,
            "audioEffects": None,
            "transitionIn": None,
        }
        for i, _ in enumerate(tons)
    ]


def _buses(*args, **kw):
    """Buses normalizados a partir de dicts soltos + master."""
    return normalize_submixes(list(args) + [{"id": MASTER}])


def _monta(
    tons: Sequence[str],
    destinos: Sequence[str],
    buses: Sequence[Dict[str, Any]],
) -> Tuple[List[str], str, int]:
    """Monta o grafo completo: fontes + buses, como o `render.py` faz."""
    specs = _especificacoes(tons)
    fonte_filtros, labels = build_audio_sources(specs, prefix="a")
    rotas = [(labels[i], dest) for i, dest in enumerate(destinos)]
    bus_filtros, rotulo = build_submix_graph(rotas, buses)
    return list(fonte_filtros) + list(bus_filtros), rotulo, len(tons)


def _roda(filtros, rotulo, n_entradas=2):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y"]
    for _ in range(n_entradas):
        cmd += ["-f", "lavfi", "-i", TOM]
    cmd += ["-filter_complex", ";".join(filtros), "-map", f"[{rotulo}]", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stderr or "").strip()[:500]


def _rms(filtros, rotulo, n_entradas=2):
    cmd = [FFMPEG, "-hide_banner", "-y"]
    for _ in range(n_entradas):
        cmd += ["-f", "lavfi", "-i", TOM]
    cmd += [
        "-filter_complex",
        ";".join(list(filtros) + [f"[{rotulo}]volumedetect[medido]"]),
        "-map", "[medido]", "-f", "null", "-",
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    texto = (p.stdout or "") + (p.stderr or "")
    m = re.search(r"mean_volume:\s*(-?[\d.]+|-inf)\s*dB", texto)
    if not m:
        return -100.0
    return -100.0 if m.group(1) == "-inf" else float(m.group(1))


# -- execucao ---------------------------------------------------------------

@skip_sem_ffmpeg
@pytest.mark.parametrize("nome,tons,destinos,buses_raw", [
    ("uma trilha no master", ["a"], ["master"], [{"id": "master"}]),
    ("duas trilhas no master", ["a", "b"], ["master", "master"], [{"id": "master"}]),
    ("tres buses do plano", ["a", "b"], ["dialogue", "music"], [
        {"id": "dialogue"}, {"id": "music"}, {"id": "effects"}, {"id": "master"},
    ]),
    ("bus mudo", ["a"], ["dialogue"], [{"id": "dialogue", "muted": True}, {"id": "master"}]),
    ("solo no music", ["a", "b"], ["dialogue", "music"], [
        {"id": "dialogue"}, {"id": "music", "solo": True}, {"id": "master"},
    ]),
    ("bus alimenta bus", ["a"], ["passos"], [
        {"id": "passos", "output": "effects"},
        {"id": "effects", "output": "master"},
        {"id": "master"},
    ]),
    ("bus com multibanda", ["a"], ["dialogue"], [
        {"id": "dialogue", "effects": [{"type": "multiband_compressor", "params": {}}]},
        {"id": "master"},
    ]),
    ("bus com pan", ["a"], ["dialogue"], [{"id": "dialogue", "pan": -0.8}, {"id": "master"}]),
    ("ciclo entre buses", ["a"], ["a"], [
        {"id": "a", "output": "b"}, {"id": "b", "output": "a"}, {"id": "master"},
    ]),
    ("rota para bus inexistente", ["a"], ["fantasma"], [{"id": "master"}]),
    ("todos os buses mudos", ["a"], ["dialogue"], [
        {"id": "dialogue", "muted": True}, {"id": "music", "muted": True}, {"id": "master"},
    ]),
])
def test_o_grafo_de_submix_e_aceito_pelo_ffmpeg(nome, tons, destinos, buses_raw):
    buses = normalize_submixes(buses_raw)
    filtros, rotulo, n = _monta(tons, destinos, buses)
    if not filtros:
        # Grafo vazio so e resposta certa quando NADA chega ao master.
        assert nome in {"todos os buses mudos"}, f"grafo vazio para {nome}"
        return
    # O grafo tem de ser FECHADO.
    consumidos, produzidos = rotulos_do_grafo(filtros, n)
    orfaos = consumidos - produzidos
    assert not orfaos, f"rotulos orfaos: {orfaos}"
    rc, err = _roda(filtros, rotulo, n)
    assert rc == 0, f"FFmpeg recusou {nome}: {err}"


# -- medicao de nivel -------------------------------------------------------

@skip_sem_ffmpeg
def test_o_fader_do_bus_a_meio_abaixa_seis_db():
    buses = _buses({"id": "dialogue"})
    f_norm, r_norm, n = _monta(["a"], ["dialogue"], buses)
    f_baix, r_baix, _ = _monta(["a"], ["dialogue"], _buses({"id": "dialogue", "volume": 0.5}))
    nivel_normal = _rms(f_norm, r_norm, n)
    nivel_baixo = _rms(f_baix, r_baix, n)
    assert nivel_baixo < nivel_normal - 5.0, (
        f"fader 0.5 deveria abaixar ~6 dB: {nivel_normal} -> {nivel_baixo}"
    )


@skip_sem_ffmpeg
def test_o_bus_mudo_e_silencio():
    f_norm, r_norm, n = _monta(["a"], ["dialogue"], _buses({"id": "dialogue"}))
    f_mudo, r_mudo, _ = _monta(["a"], ["dialogue"], _buses({"id": "dialogue", "muted": True}))
    assert _rms(f_mudo, r_mudo, n) < -60.0


@skip_sem_ffmpeg
def test_somar_duas_trilhas_nao_abaixa_a_primeira():
    f_um, r_um, n_um = _monta(["a"], ["master"], _buses())
    f_dois, r_dois, n_dois = _monta(["a", "b"], ["master", "master"], _buses())
    nivel_um = _rms(f_um, r_um, n_um)
    nivel_dois = _rms(f_dois, r_dois, n_dois)
    assert nivel_dois > nivel_um - 1.0, (
        f"somar trilhas nao deveria abaixar: {nivel_um} -> {nivel_dois}"
    )


@skip_sem_ffmpeg
def test_o_fader_do_bus_pai_vale_para_o_bus_filho():
    buses_normal = _buses(
        {"id": "passos", "output": "effects"},
        {"id": "effects", "output": "master"},
    )
    buses_baixo = _buses(
        {"id": "passos", "output": "effects"},
        {"id": "effects", "output": "master", "volume": 0.5},
    )
    f_norm, r_norm, n = _monta(["a"], ["passos"], buses_normal)
    f_baix, r_baix, _ = _monta(["a"], ["passos"], buses_baixo)
    nivel_normal = _rms(f_norm, r_norm, n)
    nivel_baixo = _rms(f_baix, r_baix, n)
    assert nivel_baixo < nivel_normal - 5.0, (
        f"fader do bus pai deveria abaixar: {nivel_normal} -> {nivel_baixo}"
    )


@skip_sem_ffmpeg
def test_o_grafo_e_fechado_sem_rotulos_orfaos():
    buses = normalize_submixes([
        {"id": "dialogue"}, {"id": "music"}, {"id": "effects"}, {"id": "master"},
    ])
    filtros, rotulo, n = _monta(
        ["a", "b", "c"], ["dialogue", "music", "effects"], buses
    )
    consumidos, produzidos = rotulos_do_grafo(filtros, n)
    orfaos = consumidos - produzidos
    assert not orfaos, f"rotulos orfaos: {orfaos}"
