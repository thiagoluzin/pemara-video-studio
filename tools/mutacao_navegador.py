"""Mutacoes no navegador de efeitos (item 76) e na guarda de `@Slot`.

O que se defende aqui:

* **A estrela usa o TIPO do item.** Com "effect" fixo o preset cairia na
  gaveta errada e apareceria como efeito orfao -- a contagem da lista nao
  mudaria, so a gaveta. Por isso o teste afirma sobre a gaveta.
* **Favorito orfao aparece, riscado.** Some-lo seria pior: o usuario veria o
  favorito evaporar sem explicacao.
* **Aba vazia explica por que esta vazia.** Sem a nota, parece defeito.
* **A busca vale por rotulo E por id.** Tirar qualquer um dos dois deixa a
  busca pior sem quebrar nada visivel.
* **`@Slot` bate com a funcao.** Foi assim que `addRegistryEffect` ficou
  quebrado na interface com 1375 testes verdes: a chamada direta de Python
  nao passa pelo decorador, a do QML passa.

Regra da casa: substituicao EXATA de texto, TODAS as ocorrencias, e o script
aborta se o trecho nao existir. Teste que passa depois de quebrar o codigo nao
prova nada.
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
QML = RAIZ / "desktop" / "qml" / "EffectsBrowser.qml"
PONTE = RAIZ / "desktop" / "controllers" / "timeline_controller.py"
SCANNER = RAIZ / "tools" / "varre_slots.py"

Q = "tests/test_effects_browser_qml.py"
S = "tests/test_slots_declarados.py"

_FILTRO = (
    '            return (item.label || "").toLowerCase().indexOf(termo) >= 0\n'
    '                || (item.id || "").toLowerCase().indexOf(termo) >= 0\n'
    '                || (item.sub || "").toLowerCase().indexOf(termo) >= 0;'
)

_ORFAOS = (
    "                if item is None:\n"
    "                    favoritos_resolvidos.append({\n"
    '                        "kind": tipo, "id": alvo, "label": alvo, "sub": tipo,\n'
    '                        "aplicavel": False, "favorito": True,\n'
    '                        "motivo": "Nao existe mais nesta versao.",\n'
    "                    })\n"
    "                else:\n"
    '                    favoritos_resolvidos.append({**item, "favorito": True})'
)

# (rotulo, arquivo, de, para, teste)
MUTACOES = [
    # -- a biblioteca que chega -------------------------------------------
    (
        "aba de audio devolve os efeitos de video",
        PONTE,
        '            "audioEffects": [],',
        '            "audioEffects": efeitos,',
        f"{Q}::test_a_aba_de_audio_explica_que_esta_vazia",
    ),
    (
        "nota da aba de audio some",
        PONTE,
        '                "audioEffects": (\n'
        '                    "Nenhum efeito de audio ainda: EQ, compressor e ruido "\n'
        '                    "chegam com os itens 61-67 do plano."\n'
        "                ),",
        '                "audioEffects": "",',
        f"{Q}::test_a_aba_de_audio_explica_que_esta_vazia",
    ),
    (
        "aba de presets mostra os do usuario em vez dos de fabrica",
        PONTE,
        '            "presets": [p for p in presets if p["builtin"]],',
        '            "presets": [p for p in presets if not p["builtin"]],',
        f"{Q}::test_os_presets_de_fabrica_chegam_a_lista",
    ),
    (
        "transicao perde o proprio tipo e vira efeito",
        PONTE,
        '            marcar("transition", {\n                "kind": "transition",',
        '            marcar("transition", {\n                "kind": "effect",',
        f"{Q}::test_clicar_numa_transicao_aplica_no_clipe",
    ),
    # -- favoritos ---------------------------------------------------------
    (
        "favorito orfao e descartado em silencio",
        PONTE,
        _ORFAOS,
        "                if item is not None:\n"
        '                    favoritos_resolvidos.append({**item, "favorito": True})',
        f"{Q}::test_favorito_que_nao_existe_mais_aparece_riscado",
    ),
    (
        "marcar favorito nao avisa a interface",
        PONTE,
        '        self.timelineChanged.emit()\n        return bool(info["favorito"])',
        '        return bool(info["favorito"])',
        f"{Q}::test_a_aba_de_favoritos_mostra_o_que_foi_marcado",
    ),
    # -- o painel ----------------------------------------------------------
    (
        "favorito indisponivel aparece normal",
        QML,
        "            opacity: modelData.aplicavel === false ? 0.55 : 1.0",
        "            opacity: 1.0",
        f"{Q}::test_favorito_que_nao_existe_mais_aparece_riscado",
    ),
    (
        "estrela guarda tudo como efeito",
        QML,
        "        navegador.timeline.toggleFavorite(item.kind, item.id);",
        '        navegador.timeline.toggleFavorite("effect", item.id);',
        f"{Q}::test_a_estrela_de_um_preset_guarda_na_gaveta_de_preset",
    ),
    (
        "clicar sem clipe selecionado nao avisa",
        QML,
        "        if (!navegador.temClipes) {",
        "        if (false) {",
        f"{Q}::test_sem_clipe_selecionado_o_navegador_avisa",
    ),
    (
        "busca deixa de casar pelo rotulo",
        QML,
        _FILTRO,
        '            return (item.id || "").toLowerCase().indexOf(termo) >= 0\n'
        '                || (item.sub || "").toLowerCase().indexOf(termo) >= 0;',
        f"{Q}::test_a_busca_filtra_na_hora",
    ),
    (
        "busca deixa de casar pelo id",
        QML,
        _FILTRO,
        '            return (item.label || "").toLowerCase().indexOf(termo) >= 0\n'
        '                || (item.sub || "").toLowerCase().indexOf(termo) >= 0;',
        f"{Q}::test_a_busca_filtra_na_hora",
    ),
    (
        "preset de cor vai para o clipe em vez da camada",
        QML,
        '            if (item.gradePreset !== "" && item.gradePreset !== undefined) {',
        "            if (false) {",
        f"{Q}::test_preset_de_cor_vai_para_a_camada_de_cor",
    ),
    (
        "salvar a pilha nao leva para Meus",
        QML,
        '                    navegador.nomePreset = "";\n'
        '                    navegador.aba = "custom";',
        '                    navegador.nomePreset = "";',
        f"{Q}::test_salvar_a_pilha_como_preset_pelo_painel",
    ),
    # -- a guarda de @Slot -------------------------------------------------
    (
        "addRegistryEffect volta a declarar um parametro so",
        PONTE,
        "    @Slot(str, str, result=bool)\n"
        "    def addRegistryEffect(self, clip_id: str, effect_id: str) -> bool:",
        "    @Slot(str, result=bool)\n"
        "    def addRegistryEffect(self, clip_id: str, effect_id: str) -> bool:",
        f"{S}::test_nenhum_slot_dos_controladores_diverge_da_funcao",
    ),
    (
        "toggleFavoriteEffect passa a declarar dois",
        PONTE,
        "    @Slot(str, result=bool)\n"
        "    def toggleFavoriteEffect(self, effect_id: str) -> bool:",
        "    @Slot(str, str, result=bool)\n"
        "    def toggleFavoriteEffect(self, effect_id: str) -> bool:",
        f"{S}::test_nenhum_slot_dos_controladores_diverge_da_funcao",
    ),
    (
        "o QML tambem morde o @Slot errado",
        PONTE,
        "    @Slot(str, str, result=bool)\n"
        "    def addRegistryEffect(self, clip_id: str, effect_id: str) -> bool:",
        "    @Slot(str, result=bool)\n"
        "    def addRegistryEffect(self, clip_id: str, effect_id: str) -> bool:",
        f"{Q}::test_clicar_num_efeito_aplica_no_clipe",
    ),
    # -- o proprio detector ------------------------------------------------
    (
        "a varredura deixa de olhar a aridade",
        SCANNER,
        "                if len(tipos) < obrigatorios:",
        "                if False:",
        f"{S}::test_a_varredura_acha_um_controlador_sintetico_quebrado",
    ),
    (
        "a varredura deixa de olhar o tipo",
        SCANNER,
        "        if declarado != anotado:\n            achados.append((declarado, anotado))",
        "        if False:\n            achados.append((declarado, anotado))",
        f"{S}::test_o_detector_pega_tipo_trocado",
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
