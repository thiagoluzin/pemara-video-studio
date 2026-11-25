"""Testes do nucleo puro de submixagem (item 60).

Cada assercao aqui e sobre a LOGICA: normalizacao, ordem de mixagem,
audibilidade e roteamento. O grafo de FFmpeg e provado em
`tests/test_submix_graph.py`; as operacoes da suite em
`tests/test_submix_ops.py`.
"""

from __future__ import annotations

import pytest

from editor_core.submix import (
    BUS_POR_TIPO,
    MASTER,
    MAX_SUBMIXES,
    SUBMIX_PADRAO,
    buses_audiveis,
    build_routing,
    normalize_submixes,
    ordem_de_mixagem,
    submix_do_track,
    submix_ids,
    submix_padrao,
)


# -- o padrao ---------------------------------------------------------------

def test_o_padrao_tem_os_tres_buses_do_plano_mais_master():
    buses = submix_padrao()
    ids = submix_ids(buses)
    assert "dialogue" in ids
    assert "music" in ids
    assert "effects" in ids
    assert MASTER in ids


def test_o_master_fica_no_fim():
    buses = submix_padrao()
    assert submix_ids(buses)[-1] == MASTER


def test_os_buses_do_plano_tem_nome_e_kind():
    buses = {b["id"]: b for b in submix_padrao()}
    assert buses["dialogue"]["name"] == "Dialogue Bus"
    assert buses["dialogue"]["kind"] == "voice"
    assert buses["music"]["kind"] == "music"
    assert buses["effects"]["kind"] == "sfx"


def test_o_master_nao_pode_ser_reencaminhado():
    buses = normalize_submixes([
        {"id": "aux", "output": "aux2"},
        {"id": "aux2", "output": MASTER},
        {"id": MASTER, "output": "aux"},  # tentativa de ciclar o master
    ])
    master = next(b for b in buses if b["id"] == MASTER)
    assert master["output"] == MASTER


# -- normalizacao -----------------------------------------------------------

def test_projetos_antigos_sem_submixes_ganham_o_padrao():
    buses = normalize_submixes([])
    ids = submix_ids(buses)
    assert "dialogue" in ids
    assert MASTER in ids


def test_projetos_antigos_com_lista_vazia_ganham_o_padrao():
    buses = normalize_submixes([])
    assert len(buses) >= 4  # 3 do plano + master


def test_bus_sem_id_e_descartado():
    """Um bus cujo `id` e vazio mas cujo `name` existe gera um slug do
    nome -- e valido, entao entra. So um bus literalmente sem nada e
    descartado."""
    buses = normalize_submixes([{"name": ""}, {"id": MASTER}])
    assert len(buses) == 1  # so o master: o outro nao tinha id nem name


def test_bus_com_id_duplicado_e_descartado():
    buses = normalize_submixes([
        {"id": "dialogue"},
        {"id": "dialogue"},  # duplicado
        {"id": MASTER},
    ])
    ids = submix_ids(buses)
    assert ids.count("dialogue") == 1


def test_volume_fora_da_faixa_e_clampado():
    buses = normalize_submixes([
        {"id": "aux", "volume": 10.0},
        {"id": MASTER},
    ])
    aux = next(b for b in buses if b["id"] == "aux")
    assert aux["volume"] == 4.0


def test_pan_fora_da_faixa_e_clampado():
    buses = normalize_submixes([
        {"id": "aux", "pan": -5.0},
        {"id": MASTER},
    ])
    aux = next(b for b in buses if b["id"] == "aux")
    assert aux["pan"] == -1.0


def test_volume_negativo_vira_zero():
    buses = normalize_submixes([
        {"id": "aux", "volume": -3.0},
        {"id": MASTER},
    ])
    aux = next(b for b in buses if b["id"] == "aux")
    assert aux["volume"] == 0.0


def test_bus_com_id_sujado_e_limpo_para_slug():
    """O id entra em `[bus_dialogue]` no filter_complex: espaco e acento
    quebrariam o grafo inteiro. `&` e `!` viram `_`, entao os espacos
    adjacentes somam: `Passos & Ecos!` -> `passos___ecos`."""
    buses = normalize_submixes([
        {"id": "Passos & Ecos!"},
        {"id": MASTER},
    ])
    ids = submix_ids(buses)
    assert "passos___ecos" in ids


def test_max_submixes_e_respeitado():
    """O master e sempre adicionado apos o cap, entao o total e MAX+1."""
    buses = normalize_submixes(
        [{"id": f"bus{i}"} for i in range(MAX_SUBMIXES + 5)] + [{"id": MASTER}]
    )
    assert len(buses) == MAX_SUBMIXES + 1  # cap + master


def test_efeito_de_tipo_desconhecido_e_descartado():
    buses = normalize_submixes([
        {"id": "aux", "effects": [{"type": "nao_existe"}, {"type": "compressor", "params": {}}]},
        {"id": MASTER},
    ])
    aux = next(b for b in buses if b["id"] == "aux")
    assert len(aux["effects"]) == 1
    assert aux["effects"][0]["type"] == "compressor"


def test_efeito_com_enabled_false_e_preservado():
    buses = normalize_submixes([
        {"id": "aux", "effects": [{"type": "compressor", "enabled": False}]},
        {"id": MASTER},
    ])
    aux = next(b for b in buses if b["id"] == "aux")
    assert aux["effects"][0]["enabled"] is False


def test_param_nao_numerico_e_descartado():
    buses = normalize_submixes([
        {"id": "aux", "effects": [{"type": "compressor", "params": {"razao": "forte", "limiar": -20}}]},
        {"id": MASTER},
    ])
    aux = next(b for b in buses if b["id"] == "aux")
    assert "razao" not in aux["effects"][0]["params"]
    assert "limiar" in aux["effects"][0]["params"]


# -- quebra de ciclos -------------------------------------------------------

def test_ciclo_entre_dois_buses_e_quebrado():
    buses = normalize_submixes([
        {"id": "a", "output": "b"},
        {"id": "b", "output": "a"},
        {"id": MASTER},
    ])
    a = next(b for b in buses if b["id"] == "a")
    b = next(b for b in buses if b["id"] == "b")
    # Um dos dois foi reencaminhado para o master.
    assert a["output"] == MASTER or b["output"] == MASTER


def test_bus_que_aponta_para_si_mesmo_e_reencaminhado():
    buses = normalize_submixes([
        {"id": "loop", "output": "loop"},
        {"id": MASTER},
    ])
    loop = next(b for b in buses if b["id"] == "loop")
    assert loop["output"] == MASTER


def test_bus_que_aponta_para_inexistente_cai_no_master():
    buses = normalize_submixes([
        {"id": "aux", "output": "fantasma"},
        {"id": MASTER},
    ])
    aux = next(b for b in buses if b["id"] == "aux")
    assert aux["output"] == MASTER


def test_cadeia_de_tres_buses_nao_e_ciclo():
    """passos -> effects -> master e valido, nao ciclo."""
    buses = normalize_submixes([
        {"id": "passos", "output": "effects"},
        {"id": "effects", "output": MASTER},
        {"id": MASTER},
    ])
    passos = next(b for b in buses if b["id"] == "passos")
    effects = next(b for b in buses if b["id"] == "effects")
    assert passos["output"] == "effects"
    assert effects["output"] == MASTER


# -- ordem de mixagem -------------------------------------------------------

def test_a_ordem_poem_o_master_por_ultimo():
    buses = submix_padrao()
    assert ordem_de_mixagem(buses)[-1] == MASTER


def test_a_ordem_poem_o_bus_antes_do_destino():
    buses = normalize_submixes([
        {"id": "passos", "output": "effects"},
        {"id": "effects", "output": MASTER},
        {"id": MASTER},
    ])
    ordem = ordem_de_mixagem(buses)
    assert ordem.index("passos") < ordem.index("effects")
    assert ordem.index("effects") < ordem.index(MASTER)


def test_a_ordem_e_completa():
    buses = submix_padrao()
    ordem = ordem_de_mixagem(buses)
    assert set(ordem) == set(submix_ids(buses))


# -- audibilidade -----------------------------------------------------------

def test_bus_mudo_nao_e_audivel():
    buses = normalize_submixes([
        {"id": "dialogue", "muted": True},
        {"id": MASTER},
    ])
    audiveis = buses_audiveis(buses)
    assert "dialogue" not in audiveis
    assert MASTER in audiveis


def test_solo_deixa_passar_so_os_solados():
    buses = normalize_submixes([
        {"id": "dialogue"},
        {"id": "music", "solo": True},
        {"id": "effects"},
        {"id": MASTER},
    ])
    audiveis = buses_audiveis(buses)
    assert "music" in audiveis
    assert "dialogue" not in audiveis
    assert "effects" not in audiveis
    assert MASTER in audiveis


def test_master_e_sempre_audivel():
    buses = normalize_submixes([
        {"id": "dialogue", "muted": True},
        {"id": "music", "muted": True},
        {"id": MASTER},
    ])
    audiveis = buses_audiveis(buses)
    assert MASTER in audiveis


def test_sem_solo_todos_nao_mudos_passam():
    buses = normalize_submixes([
        {"id": "dialogue"},
        {"id": "music"},
        {"id": MASTER},
    ])
    audiveis = buses_audiveis(buses)
    assert "dialogue" in audiveis
    assert "music" in audiveis


# -- roteamento -------------------------------------------------------------

def test_o_bus_por_tipo_rodeia_voice_para_dialogue():
    assert BUS_POR_TIPO["voice"] == "dialogue"
    assert BUS_POR_TIPO["music"] == "music"
    assert BUS_POR_TIPO["sfx"] == "effects"


def test_submix_do_track_usa_o_id_da_faixa_se_valido():
    buses = submix_padrao()
    faixa = {"submixId": "music", "kind": "voice"}
    assert submix_do_track(faixa, buses) == "music"


def test_submix_do_track_cai_no_padrao_se_o_bus_nao_existe():
    buses = submix_padrao()
    faixa = {"submixId": "fantasma", "kind": "voice"}
    assert submix_do_track(faixa, buses) == "dialogue"


def test_submix_do_track_cai_no_master_se_nem_o_padrao_existe():
    buses = normalize_submixes([{"id": MASTER}])
    faixa = {"submixId": "", "kind": "voice"}
    assert submix_do_track(faixa, buses) == MASTER


def test_build_routing_mapeia_todas_as_faixas():
    buses = submix_padrao()
    tracks = [
        {"trackId": "t1", "kind": "voice"},
        {"trackId": "t2", "kind": "music"},
        {"trackId": "t3", "kind": "sfx"},
        {"trackId": "t4", "kind": "video"},
    ]
    routing = build_routing(tracks, buses)
    assert routing == {
        "t1": "dialogue",
        "t2": "music",
        "t3": "effects",
        "t4": "master",
    }
