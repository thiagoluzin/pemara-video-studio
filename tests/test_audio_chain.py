"""Item 61: a cadeia de audio do clipe DENTRO do grafo de render.

O problema que este arquivo cobre
---------------------------------
Quase todo efeito de audio e um filtro simples e vira `a,b,c`. O compressor
multibanda **nao**: ele e um GRAFO (`asplit` + dois caminhos + `amix`) e um
grafo nao pode ser emendado com virgula. Se a cadeia fosse montada como
string simples, o grafo sairia invalido e o usuario perderia o render
inteiro por causa de um efeito -- o pior modo de falha possivel.

Alem disso, dois multibandas na mesma cadeia usariam os MESMOS rotulos
internos (`[mb_a]`) e o FFmpeg recusaria o grafo. Os rotulos ganham prefixo
por posicao.

Regra da casa: **nao comparamos texto de filtro como prova**. Comparamos para
achar o defeito, e EXECUTAMOS o grafo para provar que o FFmpeg o aceita.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.render_graph import (  # noqa: E402
    audio_effect_chains,
    build_audio_sources,
    normalize_audio_effects,
)

FONTE = "sine=frequency=440:sample_rate=48000:duration=0.8"


def _executa(specs, prefix="av"):
    """Monta o grafo como o render monta e EXECUTA no FFmpeg."""
    filtros, labels = build_audio_sources(specs, prefix=prefix)
    grafo = ";".join(filtros) + f";[{labels[0]}]anull[saida]"
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", FONTE, "-filter_complex", grafo, "-map", "[saida]",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )


def _spec(efeitos, **extra):
    base = {
        "input": 0,
        "sourceStart": 0.0,
        "duration": 0.8,
        "speed": 1.0,
        "volume": 1.0,
        "pan": 0.0,
        "audioEffects": efeitos,
    }
    base.update(extra)
    return [base]


# ---------------------------------------------------------------------------
# Normalizacao
# ---------------------------------------------------------------------------


def test_efeito_desconhecido_sai_da_cadeia_sem_derrubar_nada():
    limpo = normalize_audio_effects(
        [{"type": "reverb_de_catedral"}, {"type": "limiter"}]
    )
    assert [item["type"] for item in limpo] == ["limiter"]


def test_a_cadeia_recusa_lixo_sem_levantar():
    assert normalize_audio_effects(None) == []
    assert normalize_audio_effects("compressor") == []
    assert normalize_audio_effects([42, "x", None]) == []


def test_valores_fora_da_faixa_sao_presos_na_cadeia():
    limpo = normalize_audio_effects([{"type": "parametric_eq", "params": {"ganho": 900}}])
    assert limpo[0]["params"]["ganho"] == 24


def test_desligado_fica_no_projeto_mas_sai_do_render():
    """Desligar nao e remover: o valor tem de continuar la para religar."""
    efeitos = [
        {"type": "compressor", "enabled": True},
        {"type": "limiter", "enabled": False},
    ]
    guardados = normalize_audio_effects(efeitos)
    assert [item["type"] for item in guardados] == ["compressor", "limiter"]
    assert guardados[1]["enabled"] is False
    assert len(audio_effect_chains(efeitos)) == 1


def test_a_cadeia_respeita_o_teto():
    from editor_core.audio_registry import MAX_AUDIO_EFFECTS

    muitos = [{"type": "limiter"} for _ in range(MAX_AUDIO_EFFECTS + 5)]
    assert len(normalize_audio_effects(muitos)) == MAX_AUDIO_EFFECTS


# ---------------------------------------------------------------------------
# Composicao do grafo
# ---------------------------------------------------------------------------


def test_so_filtros_simples_viram_uma_virgula_so():
    filtros, labels = build_audio_sources(_spec([{"type": "compressor"}]), prefix="av")
    assert len(filtros) == 1
    assert "," in filtros[0] and ";" not in filtros[0]
    assert filtros[0].endswith(f"[{labels[0]}]")


def test_o_multibanda_vira_um_no_de_grafo():
    """Um simples antes do grafo, o grafo, e o no de saida: tres fragmentos."""
    filtros, labels = build_audio_sources(
        _spec([{"type": "compressor"}, {"type": "multiband_compressor"}]),
        prefix="av",
    )
    assert len(filtros) == 3, filtros
    assert ";" not in filtros[0], "o compressor devia ser um no simples"
    assert ";" in filtros[1], "o multibanda nao virou grafo"
    assert filtros[-1].endswith(f"[{labels[0]}]")


def test_a_ordem_da_cadeia_e_respeitada_no_grafo():
    filtros, _ = build_audio_sources(
        _spec([{"type": "limiter"}, {"type": "multiband_compressor"}, {"type": "delay"}]),
        prefix="av",
    )
    texto = ";".join(filtros)
    assert texto.index("alimiter") < texto.index("asplit")
    assert texto.index("asplit") < texto.index("aecho")


def test_dois_multibandas_nao_colidem_de_rotulo():
    """Sem o prefixo por posicao os dois usariam `[mb_a]` e o FFmpeg recusaria."""
    filtros, _ = build_audio_sources(
        _spec([{"type": "multiband_compressor"}, {"type": "multiband_compressor"}]),
        prefix="av",
    )
    texto = ";".join(filtros)
    assert "[mb_a]" not in texto, "rotulo interno vazou sem prefixo"
    # Cada rotulo aparece no maximo DUAS vezes: uma como saida de um no, uma
    # como entrada do proximo. Mais que isso e colisao.
    rotulos = re.findall(r"\[([A-Za-z0-9_]+)\]", texto)
    repetidos = {r for r in rotulos if rotulos.count(r) > 2}
    assert repetidos == set(), f"rotulo repetido demais: {repetidos}"
    # E os dois grafos tem de ter conjuntos de rotulos internos diferentes.
    internos = [r for r in set(rotulos) if r.endswith(("mb_a", "mb_b"))]
    assert len(internos) == 4, internos


def test_o_pan_da_faixa_vem_depois_da_cadeia_do_clipe():
    """O pan e da FAIXA: se viesse antes, a cadeia reprocessaria o sinal ja panoramizado."""
    filtros, _ = build_audio_sources(
        _spec([{"type": "compressor"}], pan=0.5), prefix="av"
    )
    texto = ",".join(filtros)
    assert texto.index("acompressor") < texto.index("pan=stereo")


def test_nenhum_no_fica_com_lista_de_filtros_vazia():
    """Um no sem filtro nenhum e grafo invalido no FFmpeg.

    O `anull` de reserva so entra quando o chamador nao passa filtro nenhum --
    por isso o teste chama a funcao DIRETO, e nao pelo `build_audio_sources`,
    que sempre passa `atrim`/`asetpts`/`volume`.
    """
    from editor_core.render_graph import audio_source_fragments

    filtros = audio_source_fragments(0, [], [], "saida")
    assert len(filtros) == 1
    assert "anull" in filtros[0]
    assert filtros[0].endswith("[saida]")


def test_todo_no_termina_com_um_rotulo():
    filtros, labels = build_audio_sources(
        _spec([{"type": "compressor"}, {"type": "multiband_compressor"}]),
        prefix="av",
    )
    for fragmento in filtros:
        assert fragmento.endswith("]"), fragmento
    assert filtros[-1].endswith(f"[{labels[0]}]")


# ---------------------------------------------------------------------------
# A prova: EXECUTAR
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nome,efeitos",
    [
        ("vazio", []),
        ("um simples", [{"type": "compressor"}]),
        ("varios simples", [{"type": "parametric_eq"}, {"type": "compressor"}, {"type": "limiter"}]),
        ("um multibanda", [{"type": "multiband_compressor"}]),
        ("multibanda no meio", [
            {"type": "compressor"},
            {"type": "multiband_compressor"},
            {"type": "limiter"},
        ]),
        ("DOIS multibandas", [
            {"type": "multiband_compressor"},
            {"type": "multiband_compressor", "params": {"corte": 2000}},
        ]),
        ("desligado no meio", [
            {"type": "compressor"},
            {"type": "multiband_compressor", "enabled": False},
            {"type": "limiter"},
        ]),
        ("os dezoito", [{"type": eid} for eid in (
            "parametric_eq", "graphic_eq", "compressor", "limiter", "noise_gate",
            "expander", "de_esser", "high_pass", "low_pass",
        )]),
    ],
)
def test_o_grafo_de_audio_e_aceito_pelo_ffmpeg(nome, efeitos):
    """Nao basta a string estar certa: o FFmpeg tem de ACEITAR o grafo."""
    resultado = _executa(_spec(efeitos))
    assert resultado.returncode == 0, f"{nome}:\n{resultado.stderr[-600:]}"


@pytest.mark.parametrize("pan", [-0.8, 0.0, 0.8])
def test_o_grafo_com_pan_da_faixa_e_aceito(pan):
    resultado = _executa(_spec([{"type": "multiband_compressor"}], pan=pan))
    assert resultado.returncode == 0, resultado.stderr[-600:]


def test_dois_clipes_com_multibanda_no_mesmo_grafo():
    """O caso que quebra se os rotulos nao forem unicos entre clipes."""
    specs = [
        {"input": 0, "sourceStart": 0.0, "duration": 0.8, "speed": 1.0,
         "volume": 1.0, "pan": 0.0,
         "audioEffects": [{"type": "multiband_compressor"}]},
        {"input": 0, "sourceStart": 0.0, "duration": 0.8, "speed": 1.0,
         "volume": 1.0, "pan": 0.0,
         "audioEffects": [{"type": "multiband_compressor"}]},
    ]
    filtros, labels = build_audio_sources(specs, prefix="av")
    assert len(labels) == 2
    grafo = ";".join(filtros) + f";[{labels[0]}][{labels[1]}]amix=inputs=2:normalize=0[saida]"
    resultado = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", FONTE, "-filter_complex", grafo, "-map", "[saida]",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )
    assert resultado.returncode == 0, resultado.stderr[-600:]
