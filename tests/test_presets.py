"""Presets (itens 45 e 82): uma pilha vira nome, e o nome volta a ser pilha.

O que este modulo tranca:

1. **Preset nao mente.** Todo preset de fabrica tem de gerar um patch que o
   MODELO aceita (validado pelo proprio pydantic) e, quando e de efeito, tem de
   mudar o pixel de verdade -- medido, nao comparado como string.
2. **Importar de fora avisa.** Um preset compartilhado pode citar um efeito que
   esta versao nao tem. O usuario tem de saber que aplicou 3 dos 5.
3. **Um numero, uma verdade.** As faixas saem de `GRADE_RANGES`,
   `OVERLAY_RANGES` e do modelo. Ha teste amarrando os tres: uma faixa nova que
   divirja aparece aqui, nao num render estranho seis meses depois.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from editor_core.common import ClipPatch, GradePatch  # noqa: E402
from editor_core.grade_graph import GRADE_PRESET_LABELS, GRADE_PRESETS, GRADE_RANGES  # noqa: E402
from editor_core.overlay_graph import OVERLAY_ANIMATIONS, OVERLAY_RANGES  # noqa: E402
from editor_core.presets import (  # noqa: E402
    CAMPOS_POR_TIPO,
    DECLARADOS,
    FAIXAS,
    MARCA,
    MODOS,
    PRESETS,
    PRESET_KINDS,
    PRESET_VERSION,
    Preset,
    apply_preset,
    faixa_do_modelo,
    kind_specs,
    list_by_kind,
    preset_from_json,
    preset_from_stack,
    preset_specs,
    preset_to_json,
    validate_preset,
)
from editor_core.render_graph import build_video_graph  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
LARGURA = ALTURA = 48
FPS = 10.0
DURACAO = 0.5
MIN_DIFERENCA = 32

#: Divergencias CONHECIDAS entre a faixa do modelo e a do render. Nao e um
#: "tanto faz": e uma promessa que o render nao cumpre, e esta aqui para nao
#: passar despercebida nem virar surpresa. Fechar isso e trabalho do motor de
#: cor (itens 46/49) -- o modelo aceita 3.0 e `normalize_grade` prende em 2.0.
DIVERGENCIAS_CONHECIDAS = {("color", "saturation"): (3.0, 2.0)}

FONTE = (
    f"color=c=0x203040:s={LARGURA}x{ALTURA}:d={DURACAO}:r={int(FPS)},"
    "drawbox=x=0:y=0:w=7:h=7:c=0xE0C040:t=fill,"
    "drawbox=x=9:y=3:w=5:h=11:c=0x40A0E0:t=fill,"
    "drawbox=x=30:y=20:w=13:h=9:c=0xA04060:t=fill"
)


def _render(efeitos, tmp_path) -> bytes:
    spec = {
        "input": 0, "kind": "video", "sourceStart": 0.0,
        "duration": DURACAO, "speed": 1.0, "effects": efeitos,
    }
    filtros, saida, _dur = build_video_graph([spec], LARGURA, ALTURA, FPS)
    destino = tmp_path / "preset.raw"
    p = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", FONTE,
         "-filter_complex", ";".join(filtros), "-map", f"[{saida}]",
         "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", str(destino)],
        capture_output=True, text=True,
    )
    assert p.returncode == 0, f"o FFmpeg recusou o grafo do preset: {p.stderr[-400:]}"
    dados = destino.read_bytes()
    assert len(dados) == LARGURA * ALTURA * 3, len(dados)
    return dados


# ---------------------------------------------------------------------------
# Estrutura do catalogo
# ---------------------------------------------------------------------------


def test_os_quatro_tipos_do_item_82_existem():
    assert set(PRESET_KINDS) == {"effect", "animation", "color", "audio"}


def test_todo_tipo_tem_pelo_menos_um_preset():
    por_tipo = list_by_kind()
    vazios = [k for k in PRESET_KINDS if not por_tipo[k]]
    assert not vazios, f"tipos sem preset nenhum: {vazios}"


def test_ids_de_preset_sao_unicos():
    ids = [item.id for item in DECLARADOS]
    assert len(ids) == len(set(ids)), "id repetido: o dict guardaria so o ultimo"


def test_o_catalogo_que_atravessa_e_lista_e_cobre_tudo():
    """`QVariantList` alimentada por dict = lista VAZIA na interface."""
    tipos = kind_specs()
    assert isinstance(tipos, list)
    assert len(tipos) == len(PRESET_KINDS)
    por_tipo = list_by_kind()
    for item in tipos:
        assert item["id"] and item["label"]
        assert item["presetIds"] == por_tipo[item["id"]]
    do_catalogo = [i for item in tipos for i in item["presetIds"]]
    assert sorted(do_catalogo) == sorted(PRESETS), (
        "ha preset no catalogo que nao aparece em tipo nenhum"
    )
    fichas = preset_specs()
    assert isinstance(fichas, list) and len(fichas) == len(DECLARADOS)
    for ficha in fichas:
        assert ficha["id"] and ficha["label"] and ficha["kind"] in PRESET_KINDS
        assert isinstance(ficha["builtin"], bool)


def test_os_looks_de_cor_saem_do_grade_presets():
    """Duas listas de looks de cor seria uma delas envelhecendo sozinha."""
    daqui = {i.id for i in DECLARADOS if i.kind == "color"}
    esperado = {f"cor_{chave}" for chave in GRADE_PRESETS}
    assert daqui == esperado, "os presets de cor divergiram de GRADE_PRESETS"
    for item in DECLARADOS:
        if item.kind != "color":
            continue
        chave = item.id[len("cor_"):]
        assert dict(item.campos) == GRADE_PRESETS[chave]
        assert item.label == GRADE_PRESET_LABELS[chave]


def test_as_faixas_do_preset_sao_as_do_render_nao_as_do_modelo():
    """A faixa do preset e a do RENDER. Divergir aqui quer dizer:

    o modelo aceita um valor que o render vai truncar em silencio -- o usuario
    guarda 3.0, ve 2.0 na tela e nao entende. So `saturation` esta nessa
    situacao hoje; o teste aponta qualquer faixa NOVA que apareca, em vez de
    deixar o defeito esperar por um render estranho seis meses depois.
    """
    divergentes = {}
    for kind, campos in FAIXAS.items():
        if kind == "effect":
            continue
        modelo = GradePatch if kind == "color" else ClipPatch
        for campo, faixa in campos.items():
            if campo == "overlayAnimation":
                continue
            do_modelo = faixa_do_modelo(campo, modelo)
            if faixa != do_modelo:
                divergentes[(kind, campo)] = (do_modelo[1], faixa[1])
    assert divergentes == DIVERGENCIAS_CONHECIDAS, (
        "as faixas do preset divergiram do modelo: "
        f"{divergentes} (conhecidas: {DIVERGENCIAS_CONHECIDAS})"
    )


def test_a_faixa_do_volume_sai_do_modelo_do_clipe():
    info = ClipPatch.model_fields["volume"]
    baixo = next(m.ge for m in info.metadata if getattr(m, "ge", None) is not None)
    alto = next(m.le for m in info.metadata if getattr(m, "le", None) is not None)
    assert FAIXAS["audio"]["volume"] == (baixo, alto)
    assert faixa_do_modelo("volume") == (baixo, alto)


def test_o_campo_de_animacao_aceita_so_o_que_o_grafo_conhece():
    assert set(CAMPOS_POR_TIPO["animation"]) == {*OVERLAY_RANGES, "overlayAnimation"}
    assert "overlayAnimation" in CAMPOS_POR_TIPO["animation"]
    assert OVERLAY_ANIMATIONS == ("none", "fade", "slide")


# ---------------------------------------------------------------------------
# Todo preset de fabrica gera um patch que o modelo aceita
# ---------------------------------------------------------------------------


def test_cada_preset_de_fabrica_gera_um_patch_que_o_modelo_aceita():
    """A prova barata e a que pega: quem valida e o proprio modelo."""
    for item in DECLARADOS:
        patch = apply_preset(item)
        if item.kind == "color":
            GradePatch(expectedRevision=1, **patch)
        else:
            ClipPatch(expectedRevision=1, **patch)


def test_preset_de_cor_liga_a_camada_de_cor():
    """Um look que chega com a camada desligada nao muda nada e parece defeito."""
    quente = PRESETS["cor_quente"]
    patch = apply_preset(quente)
    assert patch["enabled"] is True
    assert patch["temperature"] == pytest.approx(GRADE_PRESETS["quente"]["temperature"])


def test_preset_de_animacao_so_traz_campos_de_sobreposicao():
    patch = apply_preset(PRESETS["fantasma"])
    assert set(patch) <= set(CAMPOS_POR_TIPO["animation"])
    assert patch["overlayAnimation"] in OVERLAY_ANIMATIONS


def test_preset_de_audio_so_traz_volume():
    patch = apply_preset(PRESETS["audio_fundo"])
    assert set(patch) == {"volume"}


# ---------------------------------------------------------------------------
# Execucao de verdade: o preset de efeito muda o pixel
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("preset_id", [i.id for i in DECLARADOS if i.kind == "effect"])
def test_cada_preset_de_efeito_muda_o_pixel(preset_id, tmp_path):
    """Medido pelo grafo real de exportacao. String igual nao prova nada."""
    preset = PRESETS[preset_id]
    sem = _render([], tmp_path)
    com = _render(apply_preset(preset)["effects"], tmp_path)
    diferentes = sum(1 for a, b in zip(sem, com, strict=False) if a != b)
    assert diferentes >= MIN_DIFERENCA, (
        f"{preset_id} nao mudou o quadro (diferenca={diferentes})"
    )


def test_preset_acrescentado_tambem_muda_o_pixel(tmp_path):
    """`acrescentar` soma a pilha; o resultado tem de chegar ao render."""
    ja_no_clipe = [{"type": "brightness", "value": 0.05}]
    patch = apply_preset(PRESETS["pixelizar"], atual={"effects": ja_no_clipe}, modo="acrescentar")
    assert [e["type"] for e in patch["effects"]] == ["brightness", "pixelate"]
    sem = _render(ja_no_clipe, tmp_path)
    com = _render(patch["effects"], tmp_path)
    assert sum(1 for a, b in zip(sem, com, strict=False) if a != b) >= MIN_DIFERENCA


# ---------------------------------------------------------------------------
# Da pilha para o preset (item 45)
# ---------------------------------------------------------------------------


def test_uma_pilha_do_clipe_vira_preset():
    preset = preset_from_stack(
        [{"type": "pixelate", "params": {"size": 20.0}},
         {"type": "brightness", "value": 0.1}],
        label="Meu look",
    )
    assert preset.kind == "effect"
    assert preset.builtin is False, "preset do usuario nao e de fabrica"
    assert [e["type"] for e in preset.efeitos] == ["pixelate", "brightness"]
    assert preset.id.startswith("usuario_")


def test_a_pilha_salva_ja_sai_normalizada():
    """Um preset que carrega o que o render descartaria mente duas vezes."""
    preset = preset_from_stack(
        [{"type": "pixelate", "params": {"size": 9999.0}}, {"type": "nao_existe"}],
        label="Meio look",
    )
    assert len(preset.efeitos) == 1
    assert preset.efeitos[0]["params"]["size"] == pytest.approx(64.0), "nao prendeu na faixa"


def test_pilha_vazia_nao_vira_preset():
    with pytest.raises(ValueError, match="nada a salvar"):
        preset_from_stack([], label="Nada")


def test_pilha_so_com_lixo_nao_vira_preset():
    with pytest.raises(ValueError, match="nada a salvar"):
        preset_from_stack([{"type": "inventado"}], label="Nada")


def test_preset_sem_nome_e_recusado():
    with pytest.raises(ValueError, match="precisa de um nome"):
        preset_from_stack([{"type": "pixelate"}], label="   ")


def test_pilha_so_vira_preset_de_efeito():
    with pytest.raises(ValueError, match="preset de efeito"):
        preset_from_stack([{"type": "pixelate"}], label="X", kind="color")


def test_o_id_do_preset_do_usuario_nao_muda_entre_execucoes():
    """`hash()` de string e embaralhado por processo: o id tem de ser estavel."""
    codigo = (
        "import sys; sys.path.insert(0, 'backend');"
        "from editor_core.presets import preset_from_stack;"
        "print(preset_from_stack([{'type': 'pixelate'}], label='Meu look').id)"
    )
    saidas = set()
    for semente in ("0", "1", "424242"):
        p = subprocess.run(
            [sys.executable, "-c", codigo], cwd=REPO_ROOT, capture_output=True, text=True,
            env={**os.environ, "PYTHONHASHSEED": semente},
        )
        assert p.returncode == 0, p.stderr[-300:]
        saidas.add(p.stdout.strip())
    assert len(saidas) == 1, f"o mesmo preset ganhou ids diferentes: {saidas}"
    assert saidas.pop().startswith("usuario_")


# ---------------------------------------------------------------------------
# Compartilhar: o documento sai e volta
# ---------------------------------------------------------------------------


def test_ida_e_volta_pelo_json():
    original = preset_from_stack(
        [{"type": "pixelate", "params": {"size": 18.0}}], label="Compartilhavel"
    )
    volta = preset_from_json(preset_to_json(original))
    assert volta["ok"] is True, volta["erros"]
    assert volta["avisos"] == []
    novo = volta["preset"]
    assert novo.id == original.id
    assert novo.label == original.label
    assert novo.kind == original.kind
    assert dict(novo.campos) == dict(original.campos)


def test_o_documento_tem_marca_e_versao():
    dados = json.loads(preset_to_json(PRESETS["pixelizar"]))
    assert dados[MARCA] == PRESET_VERSION
    assert dados["kind"] == "effect"


def test_json_sem_marca_e_recusado():
    """Importar um JSON qualquer nao pode virar um preset vazio em silencio."""
    resultado = preset_from_json('{"nome": "outra coisa"}')
    assert resultado["ok"] is False
    assert resultado["preset"] is None
    assert MARCA in resultado["erros"][0]


def test_documento_de_versao_futura_e_recusado():
    """Adivinhar o formato de uma versao nova e pior que recusar."""
    dados = json.loads(preset_to_json(PRESETS["pixelizar"]))
    dados[MARCA] = PRESET_VERSION + 1
    resultado = validate_preset(dados)
    assert resultado["ok"] is False
    assert "atualize" in resultado["erros"][0]


def test_json_quebrado_nao_estoura():
    resultado = preset_from_json("{isso nao e json")
    assert resultado["ok"] is False
    assert "JSON" in resultado["erros"][0]


def test_preset_que_nao_e_objeto_e_recusado():
    assert validate_preset(["nao", "e", "preset"])["ok"] is False
    assert validate_preset(None)["ok"] is False


def test_tipo_de_preset_desconhecido_e_recusado():
    resultado = validate_preset({MARCA: 1, "label": "X", "kind": "holograma", "campos": {}})
    assert resultado["ok"] is False
    assert "desconhecido" in resultado["erros"][0]


def test_preset_sem_nome_e_recusado_na_importacao():
    resultado = validate_preset({MARCA: 1, "label": "  ", "kind": "audio", "campos": {"volume": 1.0}})
    assert resultado["ok"] is False
    assert "nome" in resultado["erros"][0]


# ---------------------------------------------------------------------------
# O que vem de fora: avisar, nunca descartar calado
# ---------------------------------------------------------------------------


def test_preset_de_fora_avisa_quais_efeitos_nao_entraram():
    """O usuario tem de saber que aplicou 2 dos 3 efeitos."""
    documento = {
        MARCA: PRESET_VERSION,
        "id": "de_um_colega",
        "label": "Look do colega",
        "kind": "effect",
        "campos": {"effects": [
            {"type": "pixelate", "params": {"size": 20.0}},
            {"type": "efeito_do_futuro"},
            {"type": "brightness", "value": 0.1},
        ]},
    }
    resultado = validate_preset(documento)
    assert resultado["ok"] is True
    assert len(resultado["preset"].efeitos) == 2
    assert resultado["avisos"], "perdeu um efeito e nao avisou"
    assert "efeito_do_futuro" in resultado["avisos"][0]


def test_preset_de_fora_prende_na_faixa_e_avisa():
    documento = {
        MARCA: PRESET_VERSION,
        "id": "forte_demais",
        "label": "Forte demais",
        "kind": "color",
        "campos": {"saturation": 5.0, "contrast": 1.2},
    }
    resultado = validate_preset(documento)
    assert resultado["ok"] is True
    assert resultado["preset"].campos["saturation"] == pytest.approx(GRADE_RANGES["saturation"][1])
    assert resultado["avisos"], "prendeu o valor e nao avisou"
    assert "saturation" in resultado["avisos"][0]


def test_campo_desconhecido_no_preset_avisa():
    documento = {
        MARCA: PRESET_VERSION, "id": "x", "label": "X", "kind": "audio",
        "campos": {"volume": 1.0, "reverb": 0.5},
    }
    resultado = validate_preset(documento)
    assert resultado["ok"] is True
    assert "reverb" not in resultado["preset"].campos
    assert any("reverb" in a for a in resultado["avisos"]), resultado["avisos"]


def test_animacao_desconhecida_nao_entra():
    documento = {
        MARCA: PRESET_VERSION, "id": "x", "label": "X", "kind": "animation",
        "campos": {"overlayX": 0.5, "overlayAnimation": "explodir"},
    }
    resultado = validate_preset(documento)
    assert resultado["ok"] is True
    assert "overlayAnimation" not in resultado["preset"].campos
    assert any("explodir" in a for a in resultado["avisos"]), resultado["avisos"]


def test_preset_de_efeito_sem_efeito_aproveitavel_e_recusado():
    documento = {
        MARCA: PRESET_VERSION, "id": "x", "label": "X", "kind": "effect",
        "campos": {"effects": [{"type": "inventado"}]},
    }
    resultado = validate_preset(documento)
    assert resultado["ok"] is False
    assert "nenhum efeito" in resultado["erros"][0]
    assert resultado["avisos"], "os avisos nao podem sumir quando ha erro"


def test_preset_de_cor_sem_campo_aproveitavel_e_recusado():
    documento = {
        MARCA: PRESET_VERSION, "id": "x", "label": "X", "kind": "color",
        "campos": {"campo_que_nao_existe": 1.0},
    }
    resultado = validate_preset(documento)
    assert resultado["ok"] is False
    assert "nenhum campo" in resultado["erros"][0]


# ---------------------------------------------------------------------------
# Modos de aplicacao
# ---------------------------------------------------------------------------


def test_acrescentar_so_vale_para_preset_de_efeito():
    """Preset de cor nao tem pilha para somar; ignorar o modo seria mentir."""
    for chave in ("cor_quente", "fantasma", "audio_fundo"):
        with pytest.raises(ValueError, match="substitui, nao acrescenta"):
            apply_preset(PRESETS[chave], modo="acrescentar")


def test_modo_desconhecido_levanta():
    with pytest.raises(ValueError, match="modo desconhecido"):
        apply_preset(PRESETS["pixelizar"], modo="misturar")
    assert set(MODOS) == {"substituir", "acrescentar"}


def test_acrescentar_soma_a_pilha_existente():
    patch = apply_preset(
        PRESETS["pixelizar"],
        atual={"effects": [{"type": "brightness", "value": 0.1}]},
        modo="acrescentar",
    )
    assert [e["type"] for e in patch["effects"]] == ["brightness", "pixelate"]


def test_acrescentar_recusa_estourar_o_limite_de_efeitos():
    from editor_core.common import MAX_EFFECTS

    cheio = [{"type": "brightness", "value": 0.01 * (i + 1)} for i in range(MAX_EFFECTS)]
    with pytest.raises(ValueError, match="limite"):
        apply_preset(PRESETS["pixelizar"], atual={"effects": cheio}, modo="acrescentar")


def test_substituir_nao_olha_para_o_que_ja_existe():
    patch = apply_preset(
        PRESETS["pixelizar"],
        atual={"effects": [{"type": "brightness", "value": 0.1}]},
        modo="substituir",
    )
    assert [e["type"] for e in patch["effects"]] == ["pixelate"]


def test_aplicar_exige_um_preset():
    with pytest.raises(ValueError, match="Preset"):
        apply_preset({"kind": "effect"})
