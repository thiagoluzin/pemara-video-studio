"""Mutacoes nos presets (itens 45/82) e no armazenamento deles.

O que se defende aqui:

* **Preset nao mente.** Ele nao carrega o que o render descartaria, e quando
  descarta algo de fora, AVISA. O defeito irmao ja custou caro neste projeto:
  o registro de 49 efeitos existia e nao chegava ao render, sem erro nenhum.
* **Importar guarda.** Sem isso o preset apareceria na tela e sumiria no
  proximo arranque -- o pior tipo de defeito, porque parece que funcionou.
* **Id estavel.** `hash()` de string muda a cada processo; o preset salvo
  deixaria de ser encontrado.

Regra da casa: substituicao EXATA de texto, TODAS as ocorrencias, e o script
aborta se o trecho nao existir. Teste que passa depois de quebrar o codigo nao
prova nada.
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NUCLEO = RAIZ / "backend" / "editor_core" / "presets.py"
LOJA = RAIZ / "backend" / "editor_core" / "presets_store.py"
PONTE = RAIZ / "desktop" / "controllers" / "timeline_controller.py"

T = "tests/test_presets.py"
PONTE_T = "tests/test_timeline_edicao.py"

# (rotulo, arquivo, de, para, teste)
MUTACOES = [
    (
        "documento de versao futura e aceito",
        NUCLEO,
        "if versao_num > PRESET_VERSION:",
        "if False:",
        f"{T}::test_documento_de_versao_futura_e_recusado",
    ),
    (
        "documento sem marca e aceito",
        NUCLEO,
        "    if versao is None:",
        "    if False:",
        f"{T}::test_json_sem_marca_e_recusado",
    ),
    (
        "campo desconhecido entra calado",
        NUCLEO,
        '            avisos.append(f"campo desconhecido em preset de {kind}: {nome}")\n'
        "            continue",
        "            saida[nome] = valor\n            continue",
        f"{T}::test_campo_desconhecido_no_preset_avisa",
    ),
    (
        "efeito do preset deixa de ser normalizado",
        NUCLEO,
        "            limpos = normalize_effects(original)",
        "            limpos = list(original)",
        f"{T}::test_preset_de_fora_avisa_quais_efeitos_nao_entraram",
    ),
    (
        "aviso de perda some",
        NUCLEO,
        "            if len(limpos) != len(original):",
        "            if False:",
        f"{T}::test_preset_de_fora_avisa_quais_efeitos_nao_entraram",
    ),
    (
        "valor fora da faixa nao e preso",
        NUCLEO,
        "            preso = clamp(numero, baixo, alto)",
        "            preso = numero",
        f"{T}::test_preset_de_fora_prende_na_faixa_e_avisa",
    ),
    (
        "preset de cor nao liga a camada",
        NUCLEO,
        '            patch["enabled"] = True',
        '            patch["enabled"] = False',
        f"{T}::test_preset_de_cor_liga_a_camada_de_cor",
    ),
    (
        "acrescentar aceito em preset que substitui",
        NUCLEO,
        '    if preset.kind != "effect" and modo == "acrescentar":',
        "    if False:",
        f"{T}::test_acrescentar_so_vale_para_preset_de_efeito",
    ),
    (
        "acrescentar deixa estourar o limite",
        NUCLEO,
        "    if len(existentes) + len(novos) > MAX_EFFECTS:",
        "    if False:",
        f"{T}::test_acrescentar_recusa_estourar_o_limite_de_efeitos",
    ),
    (
        "pilha vazia vira preset",
        NUCLEO,
        "    if not limpa:",
        "    if False:",
        f"{T}::test_pilha_vazia_nao_vira_preset",
    ),
    (
        "id do preset volta a ser instavel entre execucoes",
        NUCLEO,
        'f"usuario_{id_estavel(texto)}"',
        'f"usuario_{abs(hash(texto)) % 10**8:08d}"',
        f"{T}::test_o_id_do_preset_do_usuario_nao_muda_entre_execucoes",
    ),
    (
        "preset de fabrica pode ser sombreado",
        LOJA,
        "        if preset.id in PRESETS:",
        "        if False:",
        f"{PONTE_T}::test_nao_da_para_sombrear_um_preset_de_fabrica",
    ),
    (
        "importar le mas nao guarda",
        LOJA,
        '        salvo = self.save_preset(resultado["preset"])',
        '        salvo = {"preset": resultado["preset"].para_spec()}',
        f"{PONTE_T}::test_exportar_e_importar_preset_pela_ponte",
    ),
    (
        "arquivo invalido some sem aparecer em `invalidos`",
        LOJA,
        '                invalidos.append({"arquivo": caminho.name, "motivo": resultado["erros"][0]})',
        "                pass",
        f"{PONTE_T}::test_arquivo_de_preset_quebrado_nao_derruba_a_biblioteca",
    ),
    (
        "ponte aplica preset de cor no clipe",
        PONTE,
        '        if preset.kind == "color":',
        "        if False:",
        f"{PONTE_T}::test_aplicar_preset_de_cor_no_clipe_e_recusado_com_motivo",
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
