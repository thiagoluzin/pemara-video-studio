"""Item 61: os dezoito efeitos de audio do plano.

O que estes testes provam, e por que assim
------------------------------------------
1. **Cada efeito EXECUTA no FFmpeg de verdade.** Nao comparamos string de
   filtro: `ffmpeg -h filter=X` responder OK nao prova que o filtro roda --
   `squeezev` esta listado em `-h filter=xfilter` e SEGFAULTA. Cada efeito e
   montado, executado com `-f null -` e o `stderr` do FFmpeg entra na
   assercao. Roda com o valor PADRAO, o MINIMO e o MAXIMO: um efeito que so
   funciona no padrao nao esta pronto.

2. **O multibanda nao pode abaixar o audio.** `amix` sem `normalize=0` divide
   a soma pelo numero de entradas: o usuario comprime e o som ABAIXA 6 dB.
   Medido com `volumedetect`: -36,4 dB com `normalize=0` contra -42,4 dB sem.
   A assercao e sobre a DIFERENCA, nao sobre um numero absoluto -- assim ela
   nao quebra quando o compressor mudar.

3. **O expansor com razao 1 e transparente.** Medido: -21,1 dB na saida contra
   -21,1 dB na entrada. A primeira versao punha o joelho no primeiro ponto da
   curva e deixava a saida PLANA entre os dois extremos: aquilo e um portao,
   nao um expansor, e derrubaria o tom em ~29 dB. A assercao de transparencia
   e o que separa os dois.

4. **Duas honestidades ficam pinadas**: `aexpand` NAO EXISTE neste FFmpeg (o
   expansor e `compand`) e o "Reverb" e eco multi-tap, nao convolucao. Sem
   isso, alguem "melhora" o rotulo para o que o Premiere faz e o texto passa a
   mentir.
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

from editor_core.audio_registry import (  # noqa: E402
    AUDIO_EFFECTS,
    CATEGORIAS,
    audio_category_specs,
    audio_effect_specs,
    build_audio_effect,
    normalize_audio_stack,
    normalize_audio_values,
    semitonos_para_ratio,
)

#: Os dezoito nomes do plano, na ordem em que ele os lista. A chave e o nome do
#: plano; o valor e o id do registro. Se um sumir, o teste aponta qual.
DO_PLANO = {
    "Parametric EQ": "parametric_eq",
    "Graphic EQ": "graphic_eq",
    "Compressor": "compressor",
    "Multiband Compressor": "multiband_compressor",
    "Limiter": "limiter",
    "Noise Gate": "noise_gate",
    "Expander": "expander",
    "De-esser": "de_esser",
    "Reverb": "reverb",
    "Delay": "delay",
    "Chorus": "chorus",
    "Flanger": "flanger",
    "Pitch Shift": "pitch_shift",
    "High Pass": "high_pass",
    "Low Pass": "low_pass",
    "Notch": "notch",
    "Normalize": "normalize",
    "Loudness": "loudness",
}

FONTE = "sine=frequency=440:sample_rate=48000:duration=0.35"

#: Medir NIVEL exige fonte longa. O `compand` (expansor) leva tempo para
#: assentar o ganho: medido com o MESMO filtro, -0,2 dB em 0,35 s contra
#: -7,0 dB em 4 s. Com a fonte curta o expansor parece nao fazer nada e o
#: teste acusaria o produto por um erro do proprio teste.
FONTE_LONGA = "sine=frequency=440:sample_rate=48000:duration=2.0"


def _roda(cadeia: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", FONTE, "-af", cadeia, "-f", "null", "-"],
        capture_output=True, text=True,
    )


def _rms(cadeia: str | None, fonte: str = FONTE_LONGA) -> float:
    """Nivel medio em dB, medido pelo proprio FFmpeg."""
    completa = f"{cadeia},volumedetect" if cadeia else "volumedetect"
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-v", "info", "-f", "lavfi", "-i", fonte,
         "-af", completa, "-f", "null", "-"],
        capture_output=True, text=True,
    )
    achado = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
    assert achado is not None, r.stderr[-400:]
    return float(achado.group(1))


def _conjuntos(efeito_id: str):
    """(rotulo, valores) -- padrao, tudo no minimo, tudo no maximo."""
    efeito = AUDIO_EFFECTS[efeito_id]
    return [
        ("padrao", {p.key: p.padrao for p in efeito.params}),
        ("minimo", {p.key: p.minimo for p in efeito.params}),
        ("maximo", {p.key: p.maximo for p in efeito.params}),
    ]


# ---------------------------------------------------------------------------
# O catalogo
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nome,efeito_id", sorted(DO_PLANO.items()))
def test_os_dezoito_efeitos_do_plano_existem(nome, efeito_id):
    assert efeito_id in AUDIO_EFFECTS, f"o plano pede '{nome}' e nao ha {efeito_id}"
    assert AUDIO_EFFECTS[efeito_id].params, f"{nome} sem nenhum controle"


def test_o_registro_tem_exatamente_os_dezoito():
    """Contra-prova: um efeito a mais no registro e uma promessa a mais."""
    assert len(AUDIO_EFFECTS) == 18, sorted(AUDIO_EFFECTS)


def test_toda_categoria_tem_pelo_menos_um_efeito():
    for categoria in CATEGORIAS:
        assert [e for e in AUDIO_EFFECTS.values() if e.categoria == categoria], categoria


def test_o_catalogo_que_atravessa_e_lista():
    """`QVariantList` alimentado com dict nao da erro: o QML recebe vazio."""
    categorias = audio_category_specs()
    assert isinstance(categorias, list)
    assert len(categorias) == len(CATEGORIAS)
    for item in categorias:
        assert isinstance(item, dict)
        assert item["id"] and item["label"]
        assert isinstance(item["effectIds"], list) and item["effectIds"]
    fichas = audio_effect_specs()
    assert isinstance(fichas, list) and len(fichas) == 18
    for ficha in fichas:
        assert isinstance(ficha["params"], list) and ficha["params"]
        for parametro in ficha["params"]:
            assert parametro["min"] <= parametro["default"] <= parametro["max"]


# ---------------------------------------------------------------------------
# A prova que importa: EXECUTAR
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("efeito_id", sorted(AUDIO_EFFECTS))
@pytest.mark.parametrize("rotulo", ["padrao", "minimo", "maximo"])
def test_cada_efeito_executa_no_ffmpeg(efeito_id, rotulo):
    """Nao comparamos texto de filtro: executamos e olhamos o stderr."""
    valores = dict(_conjuntos(efeito_id))[rotulo]
    limpos = normalize_audio_values(efeito_id, valores)
    cadeia = build_audio_effect(efeito_id, limpos)
    resultado = _roda(cadeia)
    assert resultado.returncode == 0, (
        f"{efeito_id} [{rotulo}] nao executou:\n{cadeia}\n{resultado.stderr[-500:]}"
    )


def test_o_multibanda_nao_abaixa_seis_db():
    """`amix` sem `normalize=0` divide pelo numero de entradas."""
    com_flag = _rms(build_audio_effect("multiband_compressor", {}))
    sem_flag = _rms(build_audio_effect("multiband_compressor", {}).replace(":normalize=0", ""))
    # Medido: -36,4 contra -42,4 dB -- 6,0 dB de diferenca.
    assert com_flag > sem_flag + 5.0, (com_flag, sem_flag)
    assert ":normalize=0" in build_audio_effect("multiband_compressor", {})


def test_o_expansor_com_razao_um_e_transparente():
    """Razao 1 = identidade. A versao antiga cortava ~29 dB aqui."""
    limpo = _rms(None)
    saida = _rms(build_audio_effect("expander", {"razao": 1.0, "limiar": -10.0}))
    assert saida == pytest.approx(limpo, abs=0.5), (limpo, saida)


def test_o_expansor_com_razao_alta_derruba_o_sinal_baixo():
    """O outro lado da moeda: com razao alta ele tem de agir."""
    limpo = _rms(None)
    saida = _rms(build_audio_effect("expander", {"razao": 6.0, "limiar": -10.0}))
    assert saida < limpo - 0.5, (limpo, saida)


def test_passa_alta_derruba_o_que_esta_abaixo_do_corte():
    """Um tom de 440 Hz com corte em 2 kHz tem de quase sumir."""
    limpo = _rms(None)
    filtrado = _rms(build_audio_effect("high_pass", {"frequencia": 2000}))
    assert filtrado < limpo - 20.0, (limpo, filtrado)


def test_passa_baixa_derruba_o_que_esta_acima_do_corte():
    limpo = _rms(None)
    filtrado = _rms(build_audio_effect("low_pass", {"frequencia": 100}))
    assert filtrado < limpo - 20.0, (limpo, filtrado)


def test_notch_na_frequencia_do_tom_derruba_o_tom():
    limpo = _rms(None)
    filtrado = _rms(build_audio_effect("notch", {"frequencia": 440, "q": 8}))
    assert filtrado < limpo - 10.0, (limpo, filtrado)


def test_eq_parametrico_levanta_o_tom_que_ele_aponta():
    limpo = _rms(None)
    levantado = _rms(build_audio_effect("parametric_eq", {"frequencia": 440, "ganho": 12}))
    assert levantado > limpo + 6.0, (limpo, levantado)


# ---------------------------------------------------------------------------
# Normalizacao e ordem
# ---------------------------------------------------------------------------


def test_valor_fora_da_faixa_e_preso():
    preso = normalize_audio_values("parametric_eq", {"frequencia": 999999, "ganho": -900})
    assert preso["frequencia"] == 20000
    assert preso["ganho"] == -24


def test_valor_nao_numerico_cai_no_padrao():
    preso = normalize_audio_values("compressor", {"razao": "muito"})
    assert preso["razao"] == 3


def test_efeito_desconhecido_e_recusado():
    with pytest.raises(ValueError, match="desconhecido"):
        build_audio_effect("reverb_de_catedral", {})


def test_a_ordem_da_pilha_e_preservada():
    """Limitador antes do compressor muda o resultado -- a ordem importa."""
    primeira = normalize_audio_stack(
        [{"type": "limiter"}, {"type": "compressor"}]
    )
    segunda = normalize_audio_stack(
        [{"type": "compressor"}, {"type": "limiter"}]
    )
    assert primeira != segunda
    assert primeira[0].startswith("alimiter")
    assert segunda[0].startswith("acompressor")


def test_a_pilha_recusa_item_invalido():
    with pytest.raises(ValueError, match="invalido"):
        normalize_audio_stack([42])
    with pytest.raises(ValueError, match="desconhecido"):
        normalize_audio_stack(["nao_existe"])


def test_semitonos_viram_razao():
    assert semitonos_para_ratio(0) == pytest.approx(1.0)
    assert semitonos_para_ratio(12) == pytest.approx(2.0)
    assert semitonos_para_ratio(-12) == pytest.approx(0.5)
    assert semitonos_para_ratio(7) == pytest.approx(1.4983, abs=1e-3)


# ---------------------------------------------------------------------------
# As duas honestidades
# ---------------------------------------------------------------------------


def test_o_expansor_usa_compand_porque_aexpand_nao_existe():
    """Pinado: se um dia existir, o comentario do modulo tem de ser revisto."""
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-h", "filter=aexpand"],
        capture_output=True, text=True,
    )
    assert "Unknown filter" in (r.stdout + r.stderr)
    assert build_audio_effect("expander", {}).startswith("compand")


def test_o_reverb_diz_que_nao_e_convolucao():
    """Um rotulo que promete o que o Premiere faz faria o texto mentir."""
    reverb = AUDIO_EFFECTS["reverb"]
    assert "convolucao" in reverb.descricao.lower()
    assert build_audio_effect("reverb", {}).startswith("aecho")


def test_o_catalogo_nao_promete_efeito_que_nao_roda():
    """Contra-prova do catalogo: toda ficha tem execucao por tras.

    Se alguem acrescentar um efeito sem testar, este teste o pega: ele executa
    cada ficha do catalogo publicado, uma vez, com os valores padrao.
    """
    for ficha in audio_effect_specs():
        cadeia = build_audio_effect(ficha["id"], {})
        resultado = _roda(cadeia)
        assert resultado.returncode == 0, f"{ficha['id']}: {resultado.stderr[-300:]}"
