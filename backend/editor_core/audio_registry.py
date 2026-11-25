"""Item 61: registro de efeitos de AUDIO (o separador Audio Effects).

O plano lista dezoito efeitos minimos. Todos os dezoito existem aqui, cada um
foi **EXECUTADO** neste build do FFmpeg e tem teste -- mesma regra do registro
de video: um catalogo em que metade nao renderiza e pior que um menor que
renderiza, porque o usuario so descobre no export.

Tres honestidades que valem dizer
---------------------------------
1. **`aexpand` NAO EXISTE neste FFmpeg** (medido: `ffmpeg -h filter=aexpand`
   responde "Unknown filter"). O Expander do plano e montado com `compand`,
   que faz expansao por curva. Nao e o mesmo controle do Premiere e o rotulo
   nao finge que e.
2. **Nao ha reverb por convolucao.** O FFmpeg nao traz um `reverb`; `afir`
   precisa de um arquivo de resposta ao impulso, que o projeto nao tem. O
   "Reverb" daqui e um eco multi-tap (`aecho`) -- um espaco pequeno, nao uma
   sala. Esta escrito na descricao do efeito para o usuario nao esperar uma
   catedral.
3. **O compressor multibanda** usa `asplit` + `lowpass`/`highpass` +
   `acompressor` + `amix`, e nao o `mcompand`: o `mcompand` existe mas exige
   a curva inteira numa string unica, sem controle por banda.

Modulo puro: monta string, nao roda nada. Quem executa e o FFmpeg.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Sequence, Tuple

__all__ = [
    "CATEGORIAS",
    "AUDIO_EFFECTS",
    "AudioEffect",
    "AudioParam",
    "MAX_AUDIO_EFFECTS",
    "audio_effect_specs",
    "audio_category_specs",
    "build_audio_effect",
    "normalize_audio_stack",
    "normalize_audio_values",
    "semitonos_para_ratio",
]

CATEGORIAS: Tuple[str, ...] = (
    "EQ",
    "Dinamica",
    "Filtro",
    "Modulacao",
    "Ambiencia",
    "Restauracao",
    "Loudness",
)

#: Teto da cadeia de audio de um clipe. Menor que o de video (12) de
#: proposito: uma cadeia longa de audio nao e um "look", e um erro de
#: montagem -- e cada filtro custa CPU no render.
#:
#: Mora AQUI, e nao no `common.py`, porque o `render_graph` tambem precisa do
#: numero e `common` importa `render_graph` -- por o teto la criaria ciclo.
MAX_AUDIO_EFFECTS = 8


@dataclass(frozen=True)
class AudioParam:
    """Um controle do efeito. `minimo`/`maximo` sao o que o slider mostra."""

    key: str
    label: str
    minimo: float
    maximo: float
    padrao: float
    unidade: str = ""
    passo: float = 0.01


@dataclass(frozen=True)
class AudioEffect:
    id: str
    label: str
    categoria: str
    params: Tuple[AudioParam, ...]
    build: Callable[[Dict[str, float]], str]
    descricao: str = ""


def _p(
    key: str,
    label: str,
    minimo: float,
    maximo: float,
    padrao: float,
    unidade: str = "",
    *, passo: float = 0.01,
) -> AudioParam:
    return AudioParam(key, label, minimo, maximo, padrao, unidade, passo)


def _f(valor: float) -> str:
    return f"{valor:.4f}".rstrip("0").rstrip(".") or "0"


def _db(valor: float) -> str:
    """`-18` -> `-18dB`. O FFmpeg aceita o sufixo e ele evita ambiguidade."""
    return f"{_f(valor)}dB"


def semitonos_para_ratio(semitonos: float) -> float:
    """Um semitom e 2^(1/12). O slider mostra semitons; o FFmpeg quer razao."""
    return 2.0 ** (float(semitonos) / 12.0)


# ---------------------------------------------------------------------------
# EQ
# ---------------------------------------------------------------------------


def _parametric_eq(v: Dict[str, float]) -> str:
    return (
        f"equalizer=f={_f(v['frequencia'])}:t=q:w={_f(v['q'])}:g={_f(v['ganho'])}"
    )


def _graphic_eq(v: Dict[str, float]) -> str:
    """Tres bandas fixas: grave, medio e agudo.

    Uma banda so seria um ganho de banda larga disfarcado de equalizador. O
    Premiere tem dez bandas; tres e o que da para controlar sem encher o
    inspetor de sliders, e as frequencias ficam escritas no rotulo.
    """
    return ",".join(
        [
            f"equalizer=f=100:t=q:w=1:g={_f(v['grave'])}",
            f"equalizer=f=1000:t=q:w=1:g={_f(v['medio'])}",
            f"equalizer=f=10000:t=q:w=1:g={_f(v['agudo'])}",
        ]
    )


# ---------------------------------------------------------------------------
# Dinamica
# ---------------------------------------------------------------------------


def _compressor(v: Dict[str, float]) -> str:
    return (
        f"acompressor=threshold={_db(v['limiar'])}:ratio={_f(v['razao'])}"
        f":attack={_f(v['ataque'])}:release={_f(v['solta'])}"
        f":makeup={_db(v['ganho'])}"
    )


def _multiband_compressor(v: Dict[str, float]) -> str:
    """Duas bandas em paralelo, cada uma com o seu compressor.

    `amix=normalize=0` e obrigatorio: com a normalizacao ligada (o padrao) o
    `amix` divide a soma pelo numero de entradas e o resultado sai 6 dB mais
    baixo -- o usuario comprime e o audio ABAIXA.
    """
    corte = _f(v["corte"])
    return (
        f"asplit=2[mb_a][mb_b];"
        f"[mb_a]lowpass=f={corte}:poles=2,"
        f"acompressor=threshold={_db(v['limiar_grave'])}:ratio={_f(v['razao'])}"
        f":attack=20:release=250[c];"
        f"[mb_b]highpass=f={corte}:poles=2,"
        f"acompressor=threshold={_db(v['limiar_agudo'])}:ratio={_f(v['razao'])}"
        f":attack=20:release=250[d];"
        f"[c][d]amix=inputs=2:normalize=0"
    )


def _limiter(v: Dict[str, float]) -> str:
    return (
        f"alimiter=limit={_f(v['teto'])}:attack={_f(v['ataque'])}"
        f":release={_f(v['solta'])}:latency=1:level=0"
    )


def _noise_gate(v: Dict[str, float]) -> str:
    return (
        f"agate=threshold={_db(v['limiar'])}:ratio={_f(v['razao'])}"
        f":attack={_f(v['ataque'])}:release={_f(v['solta'])}"
    )


def _expander(v: Dict[str, float]) -> str:
    """Expansao por curva: abaixo do limiar a saida cai MAIS rapido.

    Os pontos sao (entrada/saida) em dB, em ordem CRESCENTE de entrada:
    o piso, o joelho no limiar e o topo. Entre o piso e o joelho a saida cai
    `razao` vezes a distancia -- e isso que e expandir. Com `razao=1` o piso
    coincide com a identidade, ou seja o efeito fica transparente.

    A primeira versao punha o joelho no PRIMEIRO ponto e deixava a saida
    plana entre os dois: aquilo e um portao, nao um expansor -- o usuario
    pedia expansao e recebia um corte.
    """
    limiar = float(v["limiar"])
    razao = float(v["razao"])
    piso = max(-90.0, limiar - 40.0)
    saida_no_piso = max(-90.0, limiar - 40.0 * razao)
    return (
        f"compand=attacks={_f(v['ataque'] / 1000.0)}"
        f":decays={_f(v['solta'] / 1000.0)}"
        f":points={_f(piso)}/{_f(saida_no_piso)}|{_f(limiar)}/{_f(limiar)}|0/0"
    )


def _de_esser(v: Dict[str, float]) -> str:
    """`deesser` so aceita 0..1 em `i` e `m`; a frequencia e 0..1 normalizada."""
    return f"deesser=i={_f(v['intensidade'])}:m={_f(v['maximo'])}:f={_f(v['frequencia'])}"


# ---------------------------------------------------------------------------
# Filtro
# ---------------------------------------------------------------------------


def _high_pass(v: Dict[str, float]) -> str:
    return f"highpass=f={_f(v['frequencia'])}:poles={int(v['polo'])}"


def _low_pass(v: Dict[str, float]) -> str:
    return f"lowpass=f={_f(v['frequencia'])}:poles={int(v['polo'])}"


def _notch(v: Dict[str, float]) -> str:
    return f"bandreject=f={_f(v['frequencia'])}:width_type=q:w={_f(v['q'])}"


# ---------------------------------------------------------------------------
# Modulacao
# ---------------------------------------------------------------------------


def _chorus(v: Dict[str, float]) -> str:
    """`profundidade` fica NUMERO ate o fim.

    Antes ela virava string cedo (`_f(...)`) e `profundidade * 0.65` virava
    "2" * 0.65 -- `TypeError` na montagem. O erro nao aparecia na interface:
    so na hora de montar a cadeia.
    """
    prof = float(v["profundidade"])
    mistura = float(v["mistura"])
    return (
        f"chorus=0.6:0.9:50|60:{_f(mistura)}|{_f(mistura * 0.8)}"
        f":0.25|0.4:{_f(prof)}|{_f(prof * 0.65)}"
    )


def _flanger(v: Dict[str, float]) -> str:
    return (
        f"flanger=delay={_f(v['atraso'])}:depth={_f(v['profundidade'])}"
        f":regen={_f(v['regeneracao'])}:width=71:speed={_f(v['velocidade'])}"
    )


def _pitch_shift(v: Dict[str, float]) -> str:
    return f"rubberband=pitch={_f(semitonos_para_ratio(v['semitons']))}"


# ---------------------------------------------------------------------------
# Ambiencia
# ---------------------------------------------------------------------------


def _reverb(v: Dict[str, float]) -> str:
    """Eco multi-tap. NAO e convolucao -- ver o cabecalho do modulo."""
    tamanho = float(v["tamanho"])
    atrasos = "|".join(_f(tamanho * fator) for fator in (1.0, 2.0, 3.2))
    decaimentos = "|".join(_f(v["mistura"] * fator) for fator in (1.0, 0.75, 0.5))
    return f"aecho=0.8:0.9:{atrasos}:{decaimentos}"


def _delay(v: Dict[str, float]) -> str:
    return (
        f"aecho=0.8:{_f(v['volume'])}:{_f(v['atraso'])}:{_f(v['mistura'])}"
    )


# ---------------------------------------------------------------------------
# Restauracao / Loudness
# ---------------------------------------------------------------------------


def _normalize(v: Dict[str, float]) -> str:
    return f"dynaudnorm=p={_f(v['pico'])}:f={_f(v['janela'])}:g=15"


def _loudness(v: Dict[str, float]) -> str:
    return (
        f"loudnorm=I={_f(v['lufs'])}:TP={_f(v['teto'])}:LRA={_f(v['faixa'])}"
    )


# ---------------------------------------------------------------------------
# O catalogo
# ---------------------------------------------------------------------------


def _registro() -> Dict[str, AudioEffect]:
    itens = [
        AudioEffect(
            "parametric_eq", "EQ parametrico", "EQ",
            (
                _p("frequencia", "Frequencia", 20, 20000, 1000, "Hz"),
                _p("ganho", "Ganho", -24, 24, 0, "dB"),
                _p("q", "Largura (Q)", 0.1, 12, 1.0),
            ),
            _parametric_eq,
            "Um pico de ganho numa frequencia, com largura controlada.",
        ),
        AudioEffect(
            "graphic_eq", "EQ grafico", "EQ",
            (
                _p("grave", "100 Hz", -24, 24, 0, "dB"),
                _p("medio", "1 kHz", -24, 24, 0, "dB"),
                _p("agudo", "10 kHz", -24, 24, 0, "dB"),
            ),
            _graphic_eq,
            "Tres bandas fixas (100 Hz / 1 kHz / 10 kHz).",
        ),
        AudioEffect(
            "compressor", "Compressor", "Dinamica",
            (
                _p("limiar", "Limiar", -60, 0, -18, "dB"),
                _p("razao", "Razao", 1, 20, 3),
                _p("ataque", "Ataque", 0.01, 200, 20, "ms"),
                _p("solta", "Solta", 5, 2000, 250, "ms"),
                _p("ganho", "Ganho de compensacao", 0, 24, 0, "dB"),
            ),
            _compressor,
            "Abaixa o que passa do limiar e compensa o volume perdido.",
        ),
        AudioEffect(
            "multiband_compressor", "Compressor multibanda", "Dinamica",
            (
                _p("corte", "Frequencia de corte", 100, 8000, 500, "Hz"),
                _p("limiar_grave", "Limiar (grave)", -60, 0, -18, "dB"),
                _p("limiar_agudo", "Limiar (agudo)", -60, 0, -18, "dB"),
                _p("razao", "Razao", 1, 20, 3),
            ),
            _multiband_compressor,
            "Duas bandas (grave/agudo), cada uma com o seu limiar.",
        ),
        AudioEffect(
            "limiter", "Limitador", "Dinamica",
            (
                # `alimiter` recusa abaixo de 0.0625 (medido no FFmpeg):
                # o slider comeca em 0.07 para nunca mandar valor invalido.
                _p("teto", "Teto", 0.07, 1.0, 0.95),
                _p("ataque", "Ataque", 0.1, 50, 5, "ms"),
                _p("solta", "Solta", 1, 500, 50, "ms"),
            ),
            _limiter,
            "Nada passa do teto. Use por ultimo na cadeia.",
        ),
        AudioEffect(
            "noise_gate", "Portao de ruido", "Dinamica",
            (
                _p("limiar", "Limiar", -80, -10, -30, "dB"),
                _p("razao", "Razao", 1, 20, 2),
                _p("ataque", "Ataque", 0.01, 200, 20, "ms"),
                _p("solta", "Solta", 5, 2000, 250, "ms"),
            ),
            _noise_gate,
            "Cala o que esta abaixo do limiar (o ruido de fundo).",
        ),
        AudioEffect(
            "expander", "Expansor", "Dinamica",
            (
                _p("limiar", "Limiar", -60, -10, -35, "dB"),
                _p("razao", "Razao", 1, 6, 2),
                _p("ataque", "Ataque", 1, 200, 20, "ms"),
                _p("solta", "Solta", 5, 2000, 200, "ms"),
            ),
            _expander,
            "Empurra para baixo o que ja esta baixo. Mais suave que o portao.",
        ),
        AudioEffect(
            "de_esser", "De-esser", "Restauracao",
            (
                _p("intensidade", "Intensidade", 0, 1, 0.5),
                _p("maximo", "Reducao maxima", 0, 1, 0.5),
                _p("frequencia", "Banda", 0, 1, 0.5),
            ),
            _de_esser,
            "Acalma o 'sss' das vozes. Banda alta = pega mais o sibilo.",
        ),
        AudioEffect(
            "high_pass", "Passa-alta", "Filtro",
            (
                # Ate 20 kHz, como o Premiere. Prender em 2 kHz impedia o
                # efeito "telefone" (corte em 3-4 kHz), que e uso comum.
                _p("frequencia", "Frequencia", 20, 20000, 80, "Hz"),
                _p("polo", "Polos", 1, 2, 2, passo=1),
            ),
            _high_pass,
            "Corta o que esta abaixo. Tira o barulho de manuseio e o rumor.",
        ),
        AudioEffect(
            "low_pass", "Passa-baixa", "Filtro",
            (
                # Idem: com o minimo em 1000 Hz o usuario NAO conseguia pedir
                # um corte em 500 Hz -- o normalizador prendia em 1000 e o
                # slider parecia funcionar. Medido com um tom de 440 Hz:
                # f=100 derruba 25 dB, f=1000 derruba 0,7 dB.
                _p("frequencia", "Frequencia", 20, 20000, 12000, "Hz"),
                _p("polo", "Polos", 1, 2, 2, passo=1),
            ),
            _low_pass,
            "Corta o que esta acima. Tira o chiado e deixa o som abafado.",
        ),
        AudioEffect(
            "notch", "Notch (rejeita-banda)", "Filtro",
            (
                _p("frequencia", "Frequencia", 20, 20000, 60, "Hz"),
                _p("q", "Estreiteza (Q)", 0.1, 40, 8),
            ),
            _notch,
            "Remove uma frequencia estreita. 60 Hz tira o zumbido da rede.",
        ),
        AudioEffect(
            "chorus", "Chorus", "Modulacao",
            (
                _p("profundidade", "Profundidade", 0.1, 4, 2),
                _p("mistura", "Mistura", 0.02, 1, 0.4),
            ),
            _chorus,
            "Copia desafinadas em paralelo: engrossa a voz.",
        ),
        AudioEffect(
            "flanger", "Flanger", "Modulacao",
            (
                _p("atraso", "Atraso", 0, 10, 2, "ms"),
                _p("profundidade", "Profundidade", 0, 10, 2, "ms"),
                _p("regeneracao", "Regeneracao", -0.95, 0.95, 0.2),
                # `flanger` recusa abaixo de 0.1 Hz (medido): o slider
                # comeca em 0.1.
                _p("velocidade", "Velocidade", 0.1, 5, 0.5, "Hz"),
            ),
            _flanger,
            "Atraso curto com realimentacao: o 'jato' que varre o espectro.",
        ),
        AudioEffect(
            "pitch_shift", "Muda o tom", "Modulacao",
            (_p("semitons", "Semitons", -12, 12, 0, "st"),),
            _pitch_shift,
            "Sobe ou desce o tom SEM mudar a duracao (rubberband).",
        ),
        AudioEffect(
            "reverb", "Reverb", "Ambiencia",
            (
                _p("tamanho", "Tamanho", 10, 200, 60, "ms"),
                _p("mistura", "Mistura", 0.02, 1, 0.4),
            ),
            _reverb,
            "Eco de tres taps (espaco pequeno). Nao e convolucao.",
        ),
        AudioEffect(
            "delay", "Delay", "Ambiencia",
            (
                _p("atraso", "Atraso", 10, 2000, 250, "ms"),
                _p("mistura", "Mistura", 0.02, 1, 0.4),
                _p("volume", "Volume do eco", 0, 1, 0.6),
            ),
            _delay,
            "Repete o som uma vez, no intervalo escolhido.",
        ),
        AudioEffect(
            "normalize", "Normalizar", "Loudness",
            (
                _p("pico", "Pico alvo", 0.1, 1.0, 0.9),
                # `dynaudnorm` conta em QUADROS, nao em tempo: chamar de "ms"
                # seria mentir sobre o controle.
                _p("janela", "Janela", 50, 2000, 500, "quadros"),
            ),
            _normalize,
            "Nivela o volume dentro da propria faixa (dinamico).",
        ),
        AudioEffect(
            "loudness", "Loudness (EBU R128)", "Loudness",
            (
                _p("lufs", "Alvo", -36, -8, -16, "LUFS"),
                _p("teto", "Teto de pico", -6, 0, -1.5, "dBTP"),
                _p("faixa", "Faixa dinamica", 1, 30, 11, "LU"),
            ),
            _loudness,
            "O padrao de transmissao. -16 LUFS e o alvo de podcast.",
        ),
    ]
    return {item.id: item for item in itens}


AUDIO_EFFECTS: Dict[str, AudioEffect] = _registro()


def _verifica_catalogo() -> None:
    for nome in CATEGORIAS:
        if not any(e.categoria == nome for e in AUDIO_EFFECTS.values()):
            raise RuntimeError(f"Categoria de audio sem nenhum efeito: {nome}")
    for efeito in AUDIO_EFFECTS.values():
        if efeito.categoria not in CATEGORIAS:
            raise RuntimeError(f"{efeito.id}: categoria desconhecida {efeito.categoria}")
        if not efeito.params:
            raise RuntimeError(f"{efeito.id}: efeito sem parametro nenhum")
        for parametro in efeito.params:
            if parametro.minimo > parametro.maximo:
                raise RuntimeError(f"{efeito.id}.{parametro.key}: faixa invertida")
            if not (parametro.minimo <= parametro.padrao <= parametro.maximo):
                raise RuntimeError(
                    f"{efeito.id}.{parametro.key}: padrao {parametro.padrao} fora da faixa"
                )


_verifica_catalogo()


def normalize_audio_values(effect_id: Any, values: Any) -> Dict[str, float]:
    """Valores presos na faixa de cada parametro. Nunca levanta por valor.

    Um slider que manda 900 num parametro de 20..20000 nao pode virar filtro
    invalido: o efeito sai da faixa e o usuario perde o render inteiro.
    """
    efeito = AUDIO_EFFECTS.get(str(effect_id or ""))
    if efeito is None:
        raise ValueError(f"Efeito de audio desconhecido: {effect_id}")
    fonte = values if isinstance(values, dict) else {}
    saida: Dict[str, float] = {}
    for parametro in efeito.params:
        try:
            numero = float(fonte.get(parametro.key, parametro.padrao))
        except (TypeError, ValueError):
            numero = parametro.padrao
        clamped = max(parametro.minimo, min(parametro.maximo, numero))
        # Integer poles already used int() in the renderer. Keep model/UI
        # equal to that existing DSP behavior rather than displaying 1.9/2.
        saida[parametro.key] = float(int(clamped)) if parametro.passo >= 1 else clamped
    return saida


def build_audio_effect(effect_id: Any, values: Any = None) -> str:
    """Cadeia `-af` do efeito, com os valores ja normalizados."""
    efeito = AUDIO_EFFECTS.get(str(effect_id or ""))
    if efeito is None:
        raise ValueError(f"Efeito de audio desconhecido: {effect_id}")
    return efeito.build(normalize_audio_values(effect_id, values))


def normalize_audio_stack(pilha: Any) -> List[str]:
    """Uma pilha de efeitos de audio vira a cadeia, NA ORDEM.

    A ordem importa de verdade: um limitador antes do compressor limita o
    sinal cru e o compressor depois levanta tudo de novo, passando do teto.
    """
    if not isinstance(pilha, (list, tuple)):
        raise ValueError("A pilha de audio precisa ser uma lista.")
    saida: List[str] = []
    for indice, item in enumerate(pilha):
        if isinstance(item, str):
            efeito_id, valores = item, {}
        elif isinstance(item, dict):
            efeito_id = str(item.get("type") or item.get("id") or "")
            valores = item.get("params") if isinstance(item.get("params"), dict) else item
        else:
            raise ValueError(f"Item {indice} da pilha de audio invalido.")
        if efeito_id not in AUDIO_EFFECTS:
            raise ValueError(f"Efeito de audio desconhecido na pilha: {efeito_id}")
        saida.append(build_audio_effect(efeito_id, valores))
    return saida


def audio_effect_specs() -> List[Dict[str, Any]]:
    """Ficha serializavel de cada efeito (a funcao de build nao atravessa)."""
    return [
        {
            "id": efeito.id,
            "label": efeito.label,
            "category": efeito.categoria,
            "descricao": efeito.descricao,
            "params": [
                {
                    "key": parametro.key,
                    "label": parametro.label,
                    "min": parametro.minimo,
                    "max": parametro.maximo,
                    "default": parametro.padrao,
                    "unit": parametro.unidade,
                    "step": parametro.passo,
                }
                for parametro in efeito.params
            ],
        }
        for efeito in AUDIO_EFFECTS.values()
    ]


def audio_category_specs() -> List[Dict[str, Any]]:
    """`[{id, label, effectIds}]` -- LISTA, porque e isto que vai para o QML.

    Mesma armadilha ja paga duas vezes neste projeto: entregar um dict a uma
    propriedade `QVariantList` nao da erro visivel -- o Shiboken avisa no
    stderr, a conversao falha e o QML recebe lista vazia.
    """
    return [
        {
            "id": categoria,
            "label": categoria,
            "effectIds": [
                e.id for e in AUDIO_EFFECTS.values() if e.categoria == categoria
            ],
        }
        for categoria in CATEGORIAS
    ]


def _sequencia_de_teste() -> Sequence[str]:
    return tuple(AUDIO_EFFECTS)
