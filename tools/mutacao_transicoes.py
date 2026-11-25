"""Roda mutacoes no registro de transicoes e confere se o teste MORDE.

Regra da casa: teste que passa depois de quebrar o codigo nao prova nada.
Cada mutacao e aplicada por substituicao EXATA de texto (e o script aborta se
o trecho nao existir -- foi assim que uma mutacao "verde" passou batido no
passado, porque o heredoc do shell comeu as barras invertidas e o replace nao
achou nada).
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
REGISTRO = RAIZ / "backend" / "editor_core" / "transitions_registry.py"
PONTE = RAIZ / "desktop" / "controllers" / "timeline_controller.py"

# (rotulo, arquivo, de, para, teste)
MUTACOES = [
    (
        "easing ignorado (sempre linear)",
        REGISTRO,
        'return EASING_EXPR.get(str(easing or "").strip().lower(), EASING_EXPR["linear"])',
        'return EASING_EXPR["linear"]',
        "tests/test_transitions_registry.py::test_easing_muda_o_pixel_no_meio_da_transicao",
    ),
    (
        "alinhamento ignorado (sempre 'end')",
        REGISTRO,
        "return max(0.0, float(cut) - float(duration) * antes)",
        "return max(0.0, float(cut) - float(duration))",
        "tests/test_transitions_registry.py::test_alignment_offset_quanto_da_transicao_fica_antes_do_corte",
    ),
    (
        "nunca clona no inicio do corte",
        REGISTRO,
        '"precisa_clone": normalizado["alignment"] == "start",',
        '"precisa_clone": False,',
        "tests/test_transitions_registry.py::test_so_inicio_no_corte_precisa_de_clone",
    ),
    (
        "nome nativo invalido",
        REGISTRO,
        '"wipeleft", "wiperight", "wipeup", "wipedown"',
        '"wipeleftx", "wiperight", "wipeup", "wipedown"',
        "tests/test_transitions_registry.py::test_todo_nativo_usado_existe_no_binario",
    ),
    (
        "parametro proprio descartado",
        REGISTRO,
        "if tem_expr and (quer_curva or params_mudados or nome is None):",
        "if tem_expr and (quer_curva or nome is None):",
        "tests/test_transitions_registry.py::test_borda_do_wipe_e_um_parametro_de_verdade",
    ),
    (
        "direcao do nome legado trocada",
        REGISTRO,
        '"wiperight": "right",',
        '"wiperight": "left",',
        "tests/test_transitions_registry.py::test_nome_legado_vira_familia_preservando_a_direcao",
    ),
    (
        "curva preferida ao nativo sem necessidade",
        REGISTRO,
        "if tem_expr and (quer_curva or params_mudados or nome is None):",
        "if tem_expr:",
        "tests/test_transitions_registry.py::test_com_curva_linear_o_nativo_e_preferido",
    ),
    (
        "squeezev de volta ao catalogo",
        REGISTRO,
        '_t("squeeze_horizontal", "Squeeze Horizontal", "3d", nativo="squeezeh")',
        '_t("squeeze_horizontal", "Squeeze Horizontal", "3d", nativo="squeezev")',
        "tests/test_transitions_registry.py::test_nenhuma_transicao_usa_nativa_que_derruba_o_processo",
    ),
    (
        "guarda de id repetido desligada",
        REGISTRO,
        "    if repetidos:\n        raise RuntimeError(",
        "    if False:\n        raise RuntimeError(",
        "tests/test_transitions_registry.py::test_guarda_recusa_id_repetido",
    ),
    (
        "remover transicao manda None em vez do sinalizador",
        PONTE,
        'fields={"clearTransition": True},',
        'fields={"transitionIn": None},',
        "tests/test_timeline_edicao.py::test_remover_transicao_e_um_passo_proprio",
    ),
    (
        "ponte aceita tipo desconhecido em silencio",
        PONTE,
        "        if tipo not in TRANSITION_LEGADOS and get_transition(tipo) is None:",
        "        if False:",
        "tests/test_timeline_edicao.py::test_transicao_de_nome_desconhecido_e_recusada",
    ),
    (
        "ponte deixa passar o primeiro clipe",
        PONTE,
        'if primeiro is not None and primeiro["clipId"] == clip_id:',
        "if False:",
        "tests/test_timeline_edicao.py::test_transicao_no_primeiro_clipe_e_recusada_com_motivo",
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
    originais = {caminho: caminho.read_text(encoding="utf-8") for caminho in {m[1] for m in MUTACOES}}
    falhas = []
    try:
        for rotulo, caminho, de, para, teste in MUTACOES:
            original = originais[caminho]
            ocorrencias = original.count(de)
            if ocorrencias == 0:
                falhas.append(f"{rotulo}: TRECHO NAO ENCONTRADO (mutacao invalida)")
                continue
            # TODAS as ocorrencias: trocar so a primeira deixa ramos vivos e
            # faz a mutacao "sobreviver" por artefato, nao por teste fraco.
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
