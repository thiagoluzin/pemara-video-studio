"""Item 43: registry de efeitos por categoria (Effects Browser).

A regra da casa vale dobrada aqui, porque o plano pede "mais de 100
efeitos": **catalogo grande que nao renderiza e pior que catalogo pequeno
que renderiza** -- o usuario descobre a diferenca no primeiro export. Entao
cada efeito deste registry e EXECUTADO pelo FFmpeg, um a um.

Quatro bugs reais apareceram assim, todos invisiveis para um teste de
string:

* `noise=...:seed=` -- a opcao se chama `all_seed` ("Option not found");
* `convolution` com a matriz em nove opcoes soltas -- ela vai como UMA
  string entre aspas por plano (`0m='...'`);
* `perspective` com `iw`/`ih` -- as variaveis sao `W`/`H`, e com as
  erradas o filtro nao produz pacote nenhum;
* `tblend=all_mode=blend` -- `blend` nao e modo valido.

Lento (render real): fica na suite COMPLETA.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from editor_core.effects_registry import (  # noqa: E402
    CATEGORIAS,
    EFFECTS,
    build_effect,
    category_specs,
    effect_specs,
    list_by_category,
    normalize_effect_values,
    normalize_stack,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


@pytest.fixture(scope="module")
def saida(tmp_path_factory):
    return tmp_path_factory.mktemp("efeitos")


def _renderiza(efeito_id: str, destino: Path) -> None:
    """Aplica o efeito de verdade. Levanta com o motivo se o FFmpeg recusar."""
    p = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=320x180:rate=24:duration=0.5",
         "-vf", build_effect(efeito_id), "-pix_fmt", "yuv420p",
         str(destino / f"{efeito_id}.mp4")],
        capture_output=True, text=True,
    )
    assert p.returncode == 0, (
        f"{efeito_id}: o FFmpeg recusou {build_effect(efeito_id)!r}\n"
        f"{p.stderr[-300:]}"
    )


# ----------------------------------------------------------------------
# catalogo
# ----------------------------------------------------------------------
def test_as_treze_categorias_do_plano_tem_efeito():
    por_categoria = list_by_category()
    vazias = [c for c in CATEGORIAS if not por_categoria[c]]
    assert not vazias, f"categorias sem efeito: {vazias}"


def test_o_catalogo_que_atravessa_e_lista_e_cobre_tudo():
    """O QML precisa de LISTA; o dict nao atravessa.

    O defeito que isto tranca: a ponte entregava o dict de `list_by_category`
    a uma propriedade `QVariantList`. O Shiboken avisa no stderr, a conversao
    falha e o QML recebe lista VAZIA -- o navegador de efeitos ficava sem
    nenhuma categoria, sem erro nenhum aparecer na tela.
    """
    catalogo = category_specs()
    assert isinstance(catalogo, list), f"veio {type(catalogo).__name__}, nao lista"
    assert len(catalogo) == len(CATEGORIAS)
    por_categoria = list_by_category()
    for item in catalogo:
        assert isinstance(item, dict)
        assert item["id"] == item["label"], "a categoria nao tem id e rotulo proprios"
        assert item["effectIds"] == por_categoria[item["id"]], (
            f"{item['id']}: a lista que atravessa divergiu da consulta em Python"
        )
    # Nenhum efeito pode ficar de fora: um efeito invisivel na arvore nao
    # existe para o usuario, mesmo estando no registro.
    do_catalogo = [i for item in catalogo for i in item["effectIds"]]
    assert sorted(do_catalogo) == sorted(EFFECTS), (
        "ha efeito no registro que nao aparece em categoria nenhuma"
    )


def test_o_catalogo_nao_e_inflado():
    """Piso e teto declarados: o numero tem de ser honesto.

    Nao copiamos os "100+" do Premiere. Se este teste quebrar por cima, o
    registry ganhou efeitos -- confirme que cada um RENDERIZA antes de
    subir o teto.
    """
    assert 40 <= len(EFFECTS) <= 70, len(EFFECTS)


def test_ids_unicos_e_sem_espaco():
    for efeito_id in EFFECTS:
        assert efeito_id == efeito_id.strip()
        assert " " not in efeito_id


def test_effect_specs_e_serializavel():
    specs = effect_specs()
    assert len(specs) == len(EFFECTS)
    for spec in specs:
        assert "build" not in spec, "a funcao nao atravessa a ponte QML"
        assert spec["category"] in CATEGORIAS
        for parametro in spec["params"]:
            assert parametro["min"] <= parametro["default"] <= parametro["max"]


def test_todo_parametro_tem_faixa_valida():
    for efeito in EFFECTS.values():
        for parametro in efeito.params:
            assert parametro.minimo < parametro.maximo, (efeito.id, parametro.key)
            assert parametro.minimo <= parametro.padrao <= parametro.maximo


# ----------------------------------------------------------------------
# render de verdade, um a um
# ----------------------------------------------------------------------
@pytest.mark.parametrize("efeito_id", sorted(EFFECTS))
def test_efeito_renderiza(efeito_id, saida):
    _renderiza(efeito_id, saida)


def test_todos_os_efeitos_juntos_nao_quebram_o_grafo(saida):
    """Cinquenta efeitos numa cadeia so: nenhum pode derrubar o render."""
    simples = [e.id for e in EFFECTS.values() if not e.estrutural]
    cadeia = ",".join(build_effect(e) for e in simples)
    p = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=320x180:rate=24:duration=0.5",
         "-vf", cadeia, "-pix_fmt", "yuv420p", str(saida / "pilha.mp4")],
        capture_output=True, text=True,
    )
    assert p.returncode == 0, p.stderr[-400:]


# ----------------------------------------------------------------------
# valores
# ----------------------------------------------------------------------
def test_valor_fora_da_faixa_e_trazido_para_dentro():
    valores = normalize_effect_values("gaussian_blur", {"sigma": 9999.0})
    assert valores["sigma"] == 40.0
    valores = normalize_effect_values("gaussian_blur", {"sigma": -5.0})
    assert valores["sigma"] == 0.1


def test_valor_nao_numerico_cai_no_padrao():
    valores = normalize_effect_values("gaussian_blur", {"sigma": "muito"})
    assert valores["sigma"] == 4.0
    assert normalize_effect_values("gaussian_blur", None)["sigma"] == 4.0


def test_efeito_sem_parametro_aceita_qualquer_coisa():
    assert normalize_effect_values("flip_horizontal", {"lixo": 1}) == {}
    assert build_effect("flip_horizontal") == "hflip"


def test_efeito_desconhecido_e_recusado():
    with pytest.raises(ValueError, match="desconhecido"):
        build_effect("holograma")
    with pytest.raises(ValueError, match="desconhecido"):
        normalize_effect_values("holograma", {})


# ----------------------------------------------------------------------
# pilha
# ----------------------------------------------------------------------
def test_pilha_aceita_id_solto_e_dicionario():
    assert normalize_stack(["flip_horizontal", "flip_vertical"]) == ["hflip", "vflip"]
    assert normalize_stack([{"id": "flip_horizontal"}, {"type": "flip_vertical"}]) == [
        "hflip", "vflip"
    ]


def test_pilha_com_dicionario_de_valores():
    pilha = [{"id": "gaussian_blur", "value": {"sigma": 2.0}}]
    assert normalize_stack(pilha) == ["gblur=sigma=2"]


def test_efeito_estrutural_tem_de_ser_o_ultimo():
    """`reverse` muda a ordem dos quadros: nada depois dele faz sentido."""
    with pytest.raises(ValueError, match="ultimo"):
        normalize_stack(["reverse", "flip_horizontal"])
    # Como ultimo, vale.
    assert normalize_stack(["flip_horizontal", "reverse"]) == ["hflip", "reverse"]


def test_pilha_precisa_ser_lista():
    with pytest.raises(ValueError, match="lista"):
        normalize_stack("flip_horizontal")


def test_pilha_com_item_invalido_avisa():
    with pytest.raises(ValueError, match="invalido"):
        normalize_stack([42])


def test_pilha_com_efeito_desconhecido_avisa():
    with pytest.raises(ValueError, match="desconhecido"):
        normalize_stack(["flip_horizontal", "holograma"])


def test_os_quatro_estruturais_estao_marcados():
    estruturais = {e.id for e in EFFECTS.values() if e.estrutural}
    assert estruturais == {"speed", "reverse", "frame_blend", "interpolate"}


# ----------------------------------------------------------------------
# detalhes que ja quebraram
# ----------------------------------------------------------------------
def test_granulado_usa_all_seed():
    """`seed` nao existe no `noise`: da "Option not found"."""
    assert "all_seed=" in build_effect("film_grain")


def test_relevo_usa_matriz_entre_aspas_por_plano():
    cadeia = build_effect("emboss")
    assert "0m='" in cadeia and "1m='" in cadeia and "2m='" in cadeia


def test_perspectiva_usa_W_e_H():
    """`iw`/`ih` nao existem no `perspective` -- e o filtro nao produz nada."""
    for efeito_id in ("perspective", "corner_pin"):
        cadeia = build_effect(efeito_id)
        assert "x1=W" in cadeia and "y2=H" in cadeia
        assert "iw" not in cadeia and "ih" not in cadeia


def test_mistura_de_quadros_usa_modo_valido():
    """`blend` nao e modo do `tblend`."""
    for modo in range(4):
        cadeia = build_effect("frame_blend", {"mode": modo})
        assert "all_mode=blend" not in cadeia


def test_color_wheels_usa_colorbalance_por_faixa():
    """Item 51: sombras/meios-tons/altas-luzes viram colorbalance."""
    filtro = build_effect("color_wheels")
    assert filtro.startswith("colorbalance=")
    assert "rs=" in filtro and "rm=" in filtro and "rh=" in filtro
    assert "pl=1" in filtro
