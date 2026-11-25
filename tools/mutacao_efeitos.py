"""Roda mutacoes na fiacao do registro de efeitos (item 43) e confere se o teste MORDE.

O que esta em jogo aqui e uma classe de defeito, nao um caso: o registro de
49 efeitos existia, tinha teste e **nao chegava ao render**. `ClipEffect.type`
era um `Literal` de seis nomes e `normalize_effects` filtrava pelos mesmos
seis -- aplicar `pixelate` num clipe era descartado em silencio. Sem erro, sem
aviso, sem teste vermelho.

Regra da casa: teste que passa depois de quebrar o codigo nao prova nada.
Cada mutacao e aplicada por substituicao EXATA de texto (o script aborta se o
trecho nao existir) e TODAS as ocorrencias sao trocadas -- trocar so a
primeira deixa ramos vivos e faz a mutacao "sobreviver" por artefato.
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
GRAFO = RAIZ / "backend" / "editor_core" / "render_graph.py"
MODELO = RAIZ / "backend" / "editor_core" / "common.py"
REGISTRO = RAIZ / "backend" / "editor_core" / "effects_registry.py"
PONTE = RAIZ / "desktop" / "controllers" / "timeline_controller.py"

FIX = "tests/test_effect_stack_render.py"
PONTE_T = "tests/test_timeline_edicao.py"
CAT = "tests/test_effects_registry.py"

# (rotulo, arquivo, de, para, teste)
MUTACOES = [
    (
        "registro de efeitos descartado na normalizacao",
        GRAFO,
        "if kind not in EFFECTS:",
        "if True:",
        f"{FIX}::test_efeito_do_registro_sobrevive_a_normalizacao",
    ),
    (
        "ordem da pilha invertida no filtro",
        GRAFO,
        "            pedacos.append(filtro)",
        "            pedacos.insert(0, filtro)",
        f"{FIX}::test_ordem_muda_o_pixel_de_verdade",
    ),
    (
        "eq some da pilha",
        GRAFO,
        'if kind in ("brightness", "contrast", "saturation"):',
        'if kind in ("brightness", "contrast", "saturation") and False:',
        f"{FIX}::test_effects_filter_preserva_a_ordem",
    ),
    (
        "parametro do registro deixa de ser preso na faixa",
        GRAFO,
        '"params": normalize_effect_values(kind, item.get("params")),',
        '"params": dict(item.get("params") or {}),',
        f"{FIX}::test_parametro_fora_da_faixa_e_preso_no_limite_do_registro",
    ),
    (
        "modelo do projeto aceita tipo inventado",
        MODELO,
        "if texto in EFFECT_RANGES or texto in EFFECTS:",
        "if True:",
        f"{FIX}::test_o_modelo_nao_deixa_entrar_tipo_inventado",
    ),
    (
        "ponte aceita efeito desconhecido em silencio",
        PONTE,
        "        if tipo not in EFFECT_RANGES and tipo not in REGISTRO_EFEITOS:",
        "        if False:",
        f"{PONTE_T}::test_efeito_desconhecido_e_recusado_com_mensagem",
    ),
    (
        "guarda do efeito estrutural desligada",
        PONTE,
        "            if topo is not None and topo.estrutural:",
        "            if False:",
        f"{PONTE_T}::test_nada_entra_depois_de_um_efeito_estrutural",
    ),
    (
        "efeito do registro entra sem os padroes preenchidos",
        PONTE,
        '            entrada["params"] = normalize_effect_values(tipo, None)',
        '            entrada["params"] = {}',
        f"{PONTE_T}::test_efeito_do_registro_entra_na_pilha_com_os_parametros_padrao",
    ),
    (
        "parametro gravado no lugar errado",
        PONTE,
        '        alvo["params"] = parametros',
        '        alvo["value"] = valor',
        f"{PONTE_T}::test_parametro_do_efeito_do_registro_muda_e_fica_no_limite",
    ),
    (
        "parametro aceito em efeito de valor unico",
        PONTE,
        "        if tipo not in REGISTRO_EFEITOS:",
        "        if False:",
        f"{PONTE_T}::test_parametro_em_efeito_de_valor_unico_avisa",
    ),
    (
        "categorias voltam a atravessar como dict",
        PONTE,
        "        return effect_category_specs()",
        '        return {c["id"]: c["effectIds"] for c in effect_category_specs()}',
        f"{PONTE_T}::test_toda_propriedade_de_lista_do_controlador_devolve_lista",
    ),
    (
        "categoria perde a lista de efeitos",
        REGISTRO,
        '            "effectIds": [',
        '            "effectIds_errado": [',
        f"{CAT}::test_o_catalogo_que_atravessa_e_lista_e_cobre_tudo",
    ),
]


def roda_teste(alvo: str) -> bool:
    """True = passou."""
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "--no-header", alvo],
        cwd=RAIZ, capture_output=True, text=True,
        env={**os.environ, "TESTES_COMPLETOS": "1"},
    )
    return r.returncode == 0


def main() -> int:
    originais = {
        caminho: caminho.read_text(encoding="utf-8") for caminho in {m[1] for m in MUTACOES}
    }
    falhas = []
    try:
        for rotulo, caminho, de, para, teste in MUTACOES:
            original = originais[caminho]
            ocorrencias = original.count(de)
            if ocorrencias == 0:
                falhas.append(f"{rotulo}: TRECHO NAO ENCONTRADO (mutacao invalida)")
                continue
            caminho.write_text(original.replace(de, para), encoding="utf-8")
            passou = roda_teste(teste)
            caminho.write_text(original, encoding="utf-8")
            if passou:
                falhas.append(f"{rotulo}: o teste {teste} NAO mordeu")
            else:
                print(f"ok   {rotulo} ({ocorrencias}x) -> {teste.split('::')[-1]} mordeu")
    finally:
        for caminho, texto in originais.items():
            caminho.write_text(texto, encoding="utf-8")

    print()
    if falhas:
        for item in falhas:
            print("FALHA:", item)
        return 1
    print(f"{len(MUTACOES)} mutacoes, todas mortas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
