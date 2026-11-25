"""Buses de submixagem (item 60 do plano).

O plano pede tres caminhos:

    Voice -> Dialogue Bus
    Music -> Music Bus
    SFX   -> Effects Bus

A ideia de um submix e simples e a razao de ele existir e pratica: em vez de
regular o volume de cada clipe de voz um por um, voce regula **um** fader --
o do Dialogue Bus -- e tudo que esta roteado nele desce junto. E onde entram
os efeitos que valem para a categoria inteira (um compressor de voz, um
reverb de ambiente) sem repetir a cadeia em cada clipe.

Este modulo e **puro**: nao toca disco e nao chama FFmpeg. Ele so decide
*quem vai para onde* e devolve as faixas normalizadas. Quem monta o grafo e
`render_graph.build_submix_graph`; quem guarda no projeto e `tracks.py`.

Decisoes que valem registrar:

- O `master` nao e um bus como os outros: e o ponto de encontro. Nao pode ser
  apagado nem reencaminhado para outro bus. Todo caminho termina nele.
- Um bus pode alimentar outro (`output`), o que da sub-grupos de verdade
  (SFX -> "Passos" -> Effects Bus). Isso abre a porta para **ciclo**, e um
  ciclo aqui nao e um erro de digitacao bobo: e um grafo que nao termina
  nunca. `normalize_submixes` quebra o ciclo em vez de confiar no usuario.
- O audio da propria faixa de video vai para o `master` por padrao, que e o
  comportamento que ja existia antes deste item (o som da V1 ia direto para o
  mix). Assim nada muda para quem nunca criar um bus.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from .audio_registry import AUDIO_EFFECTS, MAX_AUDIO_EFFECTS

__all__ = [
    "BUS_POR_TIPO",
    "MASTER",
    "MAX_SUBMIXES",
    "SUBMIX_PADRAO",
    "normalize_submixes",
    "submix_padrao",
    "submix_ids",
    "submix_do_track",
    "ordem_de_mixagem",
    "buses_audiveis",
    "build_routing",
]

MASTER = "master"

# Um limite existe para o grafo nao virar um monstro: cada bus e um amix a
# mais no `filter_complex`, e o FFmpeg tem teto de tamanho de linha de comando
# no Windows (~32k). 16 e folgado para uso real e deixa o erro claro.
MAX_SUBMIXES = 16

# Os tres buses do plano, na ordem em que aparecem na mesa.
SUBMIX_PADRAO: Tuple[Dict[str, Any], ...] = (
    {"id": "dialogue", "name": "Dialogue Bus", "kind": "voice"},
    {"id": "music", "name": "Music Bus", "kind": "music"},
    {"id": "effects", "name": "Effects Bus", "kind": "sfx"},
)

# Tipo de faixa -> bus padrao. E o "Voice -> Dialogue Bus" do plano.
# Publico porque as faixas padrao do projeto tambem nascem roteadas.
BUS_POR_TIPO = {
    "voice": "dialogue",
    "music": "music",
    "sfx": "effects",
}

_KINDS_VALIDOS = (
    "voice",
    "music",
    "sfx",
    "video",
    "text",
    "overlay",
    "caption",
    "adjustment",
    "master",
)


def _texto(valor: Any, limite: int = 40) -> str:
    return str(valor or "").strip()[:limite]


def _slug(valor: Any) -> str:
    """Um id seguro para virar rotulo de filtro.

    O id entra em `[bus_dialogue]` no `filter_complex`: espaco, acento ou
    virgula ali quebrariam o grafo inteiro. Entao o id e reduzido a
    `[a-z0-9_]`.
    """
    bruto = _texto(valor, 40).lower()
    limpo = "".join(c if (c.isalnum() or c == "_") else "_" for c in bruto)
    limpo = limpo.strip("_")
    return limpo[:32]


def _num(valor: Any, padrao: float, minimo: float, maximo: float) -> float:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return padrao
    if numero != numero:  # NaN
        return padrao
    return round(max(minimo, min(maximo, numero)), 4)


def _bool(valor: Any) -> bool:
    return bool(valor)


def _efeitos(raw: Any) -> List[Dict[str, Any]]:
    """Normaliza a cadeia de audio do bus para o MESMO formato do clipe.

    Guardar a pilha (e nao a string de filtro) e deliberado: a string e
    derivada e nao pode envelhecer dentro do projeto. `render_graph` e quem
    transforma isto em filtro, com as mesmas regras do clipe.
    """
    if not isinstance(raw, (list, tuple)):
        return []
    saida: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        tipo = _texto(item.get("type"), 80).lower()
        if tipo not in AUDIO_EFFECTS:
            continue
        params = item.get("params")
        if not isinstance(params, dict):
            params = {}
        efeito = {
            "type": tipo,
            "params": {
                str(k): float(v)
                for k, v in params.items()
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            },
            "enabled": item.get("enabled", True) is not False,
        }
        identificador = _texto(item.get("id"), 80)
        if identificador:
            efeito["id"] = identificador
        saida.append(efeito)
        if len(saida) >= MAX_AUDIO_EFFECTS:
            break
    return saida


def submix_padrao() -> List[Dict[str, Any]]:
    """Os tres buses do plano mais o master, ja normalizados."""
    return normalize_submixes(
        [dict(bus) for bus in SUBMIX_PADRAO] + [{"id": MASTER, "name": "Master"}]
    )


def _normaliza_um(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    identificador = _slug(raw.get("id") or raw.get("name"))
    if not identificador:
        return None
    kind = _texto(raw.get("kind"), 24).lower()
    if kind not in _KINDS_VALIDOS:
        kind = "master" if identificador == MASTER else "voice"
    nome = _texto(raw.get("name"), 40) or identificador.replace("_", " ").title()
    if identificador == MASTER:
        nome = _texto(raw.get("name"), 40) or "Master"
    return {
        "id": identificador,
        "name": nome,
        "kind": kind,
        # Itens 58/59 aplicados ao BUS: o fader da mesa.
        "volume": _num(raw.get("volume"), 1.0, 0.0, 4.0),
        "pan": _num(raw.get("pan"), 0.0, -1.0, 1.0),
        "muted": _bool(raw.get("muted")),
        "solo": _bool(raw.get("solo")),
        # Para onde este bus manda o que recebeu.
        "output": _slug(raw.get("output")) or MASTER,
        # Item 61 aplicado ao bus: a cadeia da categoria inteira.
        "effects": _efeitos(raw.get("effects")),
    }


def _quebra_ciclos(buses: List[Dict[str, Any]]) -> None:
    """Reencaminha para o master todo bus que participe de um ciclo.

    Sem isto, `ordem_de_mixagem` nao acha ordem nenhuma e o grafo do FFmpeg
    referencia um rotulo que nunca e produzido -- o render inteiro cai, e com
    uma mensagem que nao aponta o bus culpado.
    """
    por_id = {bus["id"]: bus for bus in buses}
    for bus in buses:
        if bus["id"] == MASTER:
            bus["output"] = MASTER
            continue
        destino = bus["output"]
        if destino == bus["id"] or destino not in por_id:
            bus["output"] = MASTER
            continue
        # Segue a corrente: se voltar ao proprio bus, e ciclo. O master e o
        # FIM da corrente -- a saida dele e ele mesmo por definicao, e tratar
        # isso como ciclo reencaminharia todo bus direto para o master,
        # apagando o bus intermediario e o fader dele junto. Foi medido:
        # `passos -> effects` com o fader do `effects` a 0.5 nao abaixava nada.
        visto = {bus["id"]}
        atual = destino
        while atual and atual in por_id and atual != MASTER:
            if atual in visto:
                bus["output"] = MASTER
                break
            visto.add(atual)
            atual = por_id[atual]["output"]


def normalize_submixes(raw: Any) -> List[Dict[str, Any]]:
    """Devolve os buses normalizados. **Nunca levanta.**

    Um bus malformado nao pode derrubar a exportacao: ele e descartado e o
    resto continua. O `master` sempre existe, mesmo que o projeto seja antigo
    ou o arquivo tenha sido editado na mao.
    """
    if not isinstance(raw, (list, tuple)) or not raw:
        return submix_padrao()

    vistos: Dict[str, Dict[str, Any]] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        bus = _normaliza_um(item)
        if bus is None or bus["id"] in vistos:
            continue
        vistos[bus["id"]] = bus
        if len(vistos) >= MAX_SUBMIXES:
            break

    if MASTER not in vistos:
        vistos[MASTER] = _normaliza_um({"id": MASTER, "name": "Master", "kind": "master"})

    buses = list(vistos.values())
    # O master fica no FIM: e o ultimo a ser montado e o unico que ninguem
    # pode reencaminhar.
    buses.sort(key=lambda b: b["id"] == MASTER)
    _quebra_ciclos(buses)
    return buses


def submix_ids(buses: Sequence[Dict[str, Any]]) -> List[str]:
    return [str(bus.get("id") or "") for bus in buses]


def submix_do_track(
    track: Dict[str, Any], buses: Sequence[Dict[str, Any]]
) -> str:
    """O bus de uma faixa: o `submixId` dela, ou o padrao do tipo.

    Um `submixId` que aponta para um bus que nao existe cai no padrao em vez
    de sumir com o audio -- audio que desaparece sem aviso e o pior defeito
    possivel numa mesa.
    """
    existentes = set(submix_ids(buses))
    pedido = _slug(track.get("submixId"))
    if pedido and pedido in existentes:
        return pedido
    kind = _texto(track.get("kind"), 24).lower()
    padrao = BUS_POR_TIPO.get(kind, MASTER)
    return padrao if padrao in existentes else MASTER


def ordem_de_mixagem(buses: Sequence[Dict[str, Any]]) -> List[str]:
    """Ordem de construcao: todo bus ANTES de quem ele alimenta.

    Um bus que alimenta outro tem de ser montado antes, senao o rotulo de
    entrada ainda nao existe quando o amix seguinte o referencia -- e o FFmpeg
    recusa o grafo inteiro por causa de um rotulo so. O master sai por ultimo
    porque e o ponto de encontro de todos.
    """
    por_id = {str(b.get("id") or ""): b for b in buses}
    alimenta: Dict[str, List[str]] = {}
    for bus in buses:
        alimenta.setdefault(str(bus.get("output") or MASTER), []).append(
            str(bus.get("id") or "")
        )
    ordem: List[str] = []
    visto: set[str] = set()

    def visita(identificador: str) -> None:
        if identificador in visto or identificador not in por_id:
            return
        visto.add(identificador)
        for origem in sorted(alimenta.get(identificador, [])):
            if origem != identificador:
                visita(origem)
        ordem.append(identificador)

    # Da raiz (master) para as folhas: cada origem entra antes do destino.
    visita(MASTER)
    # Rede de seguranca: `_quebra_ciclos` manda tudo para o master, entao este
    # laco nao deveria achar nada -- mas se achar, o bus entra no grafo em vez
    # de desaparecer com o audio dele em silencio.
    for identificador in sorted(por_id):
        visita(identificador)
    return ordem


def solo_source_buses(buses: Sequence[Dict[str, Any]]) -> set[str]:
    """Direct inputs allowed by Solo, separate from buses carrying its output."""
    by_id = {str(b.get('id') or ''): b for b in buses}
    solos = {key for key,b in by_id.items() if key != MASTER and b.get('solo')}
    if not solos:return set(by_id)
    allowed = set()
    for source in by_id:
        current = source;seen = set()
        while current in by_id and current not in seen:
            if current in solos:
                allowed.add(source);break
            if current == MASTER:break
            seen.add(current);current = str(by_id[current].get('output') or MASTER)
    return allowed


def buses_audiveis(buses: Sequence[Dict[str, Any]]) -> set[str]:
    """Quais buses chegam ao master.

    `muted` tira o bus. `solo` em qualquer bus deixa passar SO os que estao em
    solo -- e o comportamento de mesa que o usuario espera ao apertar S num
    canal. O master nunca sai: ele e a soma.
    """
    by_id = {str(bus.get('id') or ''): bus for bus in buses}
    solos = {key for key,bus in by_id.items() if key != MASTER and bool(bus.get('solo'))}
    allowed = set(by_id) if not solos else set(solos)
    if solos:
        # Include sources feeding a solo bus and each output on the path to
        # Master. Do not include siblings merely sharing a solo's ancestor.
        for source in by_id:
            path = [];current = source
            while current in by_id and current not in path:
                path.append(current)
                if current == MASTER:break
                current = str(by_id[current].get('output') or MASTER)
            if any(item in solos for item in path):allowed.update(path)
        for solo in solos:
            current = solo;seen = set()
            while current in by_id and current not in seen:
                seen.add(current);allowed.add(current)
                if current == MASTER:break
                current = str(by_id[current].get('output') or MASTER)
    audiveis: set[str] = set()
    for bus in buses:
        identificador = str(bus.get("id") or "")
        if identificador == MASTER:
            if not bool(bus.get('muted')):audiveis.add(identificador)
            continue
        if bool(bus.get("muted")):
            continue
        if identificador not in allowed:
            continue
        audiveis.add(identificador)
    return audiveis


def build_routing(
    tracks: Sequence[Dict[str, Any]], buses: Sequence[Dict[str, Any]]
) -> Dict[str, str]:
    """Mapa ``trackId -> bus`` para todas as faixas."""
    return {
        str(track.get("trackId") or ""): submix_do_track(track, buses)
        for track in tracks
        if isinstance(track, dict)
    }
