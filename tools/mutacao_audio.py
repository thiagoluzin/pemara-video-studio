"""Mutacoes no registro e na cadeia de AUDIO (item 61).

O que se defende aqui:

* **Cada efeito executa de verdade.** `ffmpeg -h filter=X` responder OK nao
  prova que o filtro roda. A sonda pegou QUATRO defeitos reais que uma
  comparacao de string jamais pegaria: o `chorus` montava a cadeia com um
  `TypeError`, o `limiter` pedia um teto que o `alimiter` recusa, o `flanger`
  pedia uma velocidade fora da faixa e o `aecho` recebia decaimento zero.
* **O multibanda nao pode abaixar o audio.** `amix` sem `normalize=0` divide a
  soma pelo numero de entradas: o usuario comprime e o som ABAIXA 6 dB.
* **O expansor com razao 1 e transparente.** A primeira versao punha o joelho
  no primeiro ponto da curva e deixava a saida plana -- aquilo e um portao.
* **O grafo tem de ser ACEITO pelo FFmpeg.** O multibanda e um grafo com
  rotulos; tratá-lo como filtro simples, ou nao tornar os rotulos unicos,
  quebra o render inteiro por causa de um efeito.
* **A cadeia tem de atravessar a ponte.** O `_snapshot` projeta o clipe numa
  lista explicita de campos; sem `audioEffects` o nucleo guardava e a
  interface lia vazio, sem erro nenhum.

Regra da casa: substituicao EXATA de texto, TODAS as ocorrencias, e o script
aborta se o trecho nao existir. Teste que passa depois de quebrar o codigo nao
prova nada.
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
REGISTRO = RAIZ / "backend" / "editor_core" / "audio_registry.py"
GRAFO = RAIZ / "backend" / "editor_core" / "render_graph.py"
FAVORITOS = RAIZ / "backend" / "editor_core" / "favorites_store.py"
PONTE = RAIZ / "desktop" / "controllers" / "timeline_controller.py"
QML = RAIZ / "desktop" / "qml" / "EffectsBrowser.qml"

R = "tests/test_audio_registry.py"
C = "tests/test_audio_chain.py"
P = "tests/test_timeline_edicao.py"
Q = "tests/test_effects_browser_qml.py"

_EXPANSOR = (
    "    piso = max(-90.0, limiar - 40.0)\n"
    "    saida_no_piso = max(-90.0, limiar - 40.0 * razao)\n"
)

#: A versao ORIGINAL, que era um portao: o joelho no primeiro ponto deixava a
#: saida PLANA entre os dois extremos. Medido: derrubava o tom em ~29 dB.
_EXPANSOR_PORTAO = (
    "    piso = max(-90.0, limiar - 40.0)\n"
    "    saida_no_piso = max(-90.0, limiar - 40.0 * razao)\n"
    "    return (\n"
    '        f"compand=attacks={_f(v[\'ataque\'] / 1000.0)}"\n'
    '        f":decays={_f(v[\'solta\'] / 1000.0)}"\n'
    '        f":points={_f(piso)}/{_f(piso)}|{_f(limiar)}/{_f(saida_no_piso)}|0/0"\n'
    "    )\n"
)

_EXPANSOR_PLANO = (
    "    piso = max(-90.0, limiar - 40.0)\n"
    "    saida_no_piso = max(-90.0, limiar - 40.0)\n"
)

# (rotulo, arquivo, de, para, teste)
MUTACOES = [
    # -- o amix que abaixa o audio ----------------------------------------
    (
        "amix volta a normalizar (o audio abaixa 6 dB)",
        REGISTRO,
        '[c][d]amix=inputs=2:normalize=0"',
        '"[c][d]amix=inputs=2"',
        f"{R}::test_o_multibanda_nao_abaixa_seis_db",
    ),
    # -- o expansor que virou portao --------------------------------------
    (
        "expansor volta a ser um portao (joelho no primeiro ponto)",
        REGISTRO,
        _EXPANSOR,
        _EXPANSOR_PORTAO,
        f"{R}::test_o_expansor_com_razao_um_e_transparente",
    ),
    (
        # NOTA: com `razao=1` as duas formulas COINCIDEM (`limiar - 40*1` e
        # `limiar - 40`), entao este mutante e equivalente para o teste de
        # transparencia -- ele so morde no teste de razao alta. Foi assim que
        # ele apareceu como "sobrevivente" na primeira rodada, e o certo era
        # trocar a mutacao, nao enfraquecer o teste.
        "expansor deixa de reagir a razao (saida plana abaixo do limiar)",
        REGISTRO,
        _EXPANSOR,
        _EXPANSOR_PLANO,
        f"{R}::test_o_expansor_com_razao_alta_derruba_o_sinal_baixo",
    ),
    # -- defeitos de faixa que a sonda pegou ------------------------------
    (
        "chorus volta a formatar a profundidade cedo (TypeError)",
        REGISTRO,
        '    prof = float(v["profundidade"])\n'
        '    mistura = float(v["mistura"])\n'
        '    return (\n'
        '        f"chorus=0.6:0.9:50|60:{_f(mistura)}|{_f(mistura * 0.8)}"\n'
        '        f":0.25|0.4:{_f(prof)}|{_f(prof * 0.65)}"\n'
        "    )",
        '    prof = _f(v["profundidade"])\n'
        '    mistura = float(v["mistura"])\n'
        '    return (\n'
        '        f"chorus=0.6:0.9:50|60:{_f(mistura)}|{_f(mistura * 0.8)}"\n'
        '        f":0.25|0.4:{prof}|{_f(prof * 0.65)}"\n'
        "    )",
        f"{R}::test_cada_efeito_executa_no_ffmpeg[padrao-chorus]",
    ),
    (
        "limiter aceita teto que o alimiter recusa",
        REGISTRO,
        '_p("teto", "Teto", 0.07, 1.0, 0.95),',
        '_p("teto", "Teto", 0.05, 1.0, 0.95),',
        f"{R}::test_cada_efeito_executa_no_ffmpeg[minimo-limiter]",
    ),
    (
        "flanger aceita velocidade que o filtro recusa",
        REGISTRO,
        '_p("velocidade", "Velocidade", 0.1, 5, 0.5, "Hz"),',
        '_p("velocidade", "Velocidade", 0.05, 5, 0.5, "Hz"),',
        f"{R}::test_cada_efeito_executa_no_ffmpeg[minimo-flanger]",
    ),
    (
        "reverb aceita decaimento zero que o aecho recusa",
        REGISTRO,
        '_p("mistura", "Mistura", 0.02, 1, 0.4),',
        '_p("mistura", "Mistura", 0, 1, 0.4),',
        f"{R}::test_cada_efeito_executa_no_ffmpeg[minimo-reverb]",
    ),
    (
        "passa-baixa volta a prender em 1 kHz",
        REGISTRO,
        '_p("frequencia", "Frequencia", 20, 20000, 12000, "Hz"),',
        '_p("frequencia", "Frequencia", 1000, 20000, 12000, "Hz"),',
        f"{R}::test_passa_baixa_derruba_o_que_esta_acima_do_corte",
    ),
    (
        "valor fora da faixa nao e preso",
        REGISTRO,
        "        saida[parametro.key] = max(parametro.minimo, min(parametro.maximo, numero))",
        "        saida[parametro.key] = numero",
        f"{R}::test_valor_fora_da_faixa_e_preso",
    ),
    # -- o grafo -----------------------------------------------------------
    (
        "o multibanda e tratado como filtro simples",
        GRAFO,
        '    return ";" in cadeia or "[" in cadeia',
        "    return False",
        f"{C}::test_o_grafo_de_audio_e_aceito_pelo_ffmpeg[um multibanda]",
    ),
    (
        "os rotulos internos deixam de ser unicos",
        GRAFO,
        '    return re.sub(r"\\[([A-Za-z0-9_]+)\\]", lambda m: f"[{prefixo}{m.group(1)}]", cadeia)',
        "    return cadeia",
        f"{C}::test_o_grafo_de_audio_e_aceito_pelo_ffmpeg[DOIS multibandas]",
    ),
    (
        "efeito desconhecido entra na cadeia",
        GRAFO,
        "        if kind not in AUDIO_EFFECTS:\n            continue",
        "        if False:\n            continue",
        f"{C}::test_efeito_desconhecido_sai_da_cadeia_sem_derrubar_nada",
    ),
    (
        "desligar deixa de tirar o efeito do render",
        GRAFO,
        '        if item.get("enabled", True)',
        "        if True",
        f"{C}::test_desligado_fica_no_projeto_mas_sai_do_render",
    ),
    (
        "o teto da cadeia deixa de valer",
        GRAFO,
        "        if len(resultado) >= MAX_AUDIO_EFFECTS:\n            break",
        "        if False:\n            break",
        f"{C}::test_a_cadeia_respeita_o_teto",
    ),
    (
        "o pan da faixa vem antes da cadeia do clipe",
        GRAFO,
        "    pendente.extend(pos_effects)",
        "    pendente[:0] = list(pos_effects)",
        f"{C}::test_o_pan_da_faixa_vem_depois_da_cadeia_do_clipe",
    ),
    # -- a ponte -----------------------------------------------------------
    (
        "a projecao do clipe descarta a cadeia de audio",
        PONTE,
        '                    "audioEffects": [\n'
        "                        dict(e)\n"
        '                        for e in (clip.get("audioEffects") or [])\n'
        "                        if isinstance(e, dict)\n"
        "                    ],\n",
        "",
        f"{P}::test_a_cadeia_de_audio_atravessa_o_projeto",
    ),
    (
        "o catalogo de audio nao chega ao navegador",
        PONTE,
        '            "audioEffects": audio,',
        '            "audioEffects": [],',
        f"{P}::test_o_navegador_traz_os_efeitos_de_audio",
    ),
    (
        "adicionar efeito de audio deixa de validar o tipo",
        PONTE,
        '        if tipo not in REGISTRO_AUDIO:\n            self.errorOccurred.emit(f"Efeito de audio desconhecido: {effect_id}")\n            return False',
        "        if False:\n            return False",
        f"{P}::test_efeito_de_audio_desconhecido_e_recusado_com_mensagem",
    ),
    (
        "clearAudioEffects deixa de esvaziar a cadeia",
        PONTE,
        "    def clearAudioEffects(self, clip_id: str) -> bool:\n"
        "        if self._find_clip(clip_id) is None:\n"
        '            self.errorOccurred.emit("Clipe nao encontrado.")\n'
        "            return False\n"
        "        return self._execute(\n"
        "            SetClipFieldsCommand(\n"
        "                clip_id=clip_id,\n"
        '                fields={"audioEffects": []},',
        "    def clearAudioEffects(self, clip_id: str) -> bool:\n"
        "        if self._find_clip(clip_id) is None:\n"
        '            self.errorOccurred.emit("Clipe nao encontrado.")\n'
        "            return False\n"
        "        return self._execute(\n"
        "            SetClipFieldsCommand(\n"
        "                clip_id=clip_id,\n"
        "                fields={},",
        f"{P}::test_remover_e_limpar_a_cadeia_de_audio",
    ),
    (
        "o resolvedor de favorito perde o ramo do audio",
        PONTE,
        '        if kind == "audioEffect":\n'
        "            efeito_audio = REGISTRO_AUDIO.get(item_id)\n"
        "            if efeito_audio is None:\n"
        "                return None\n"
        "            return {\n"
        '                "kind": kind, "id": item_id, "label": efeito_audio.label,\n'
        '                "sub": efeito_audio.categoria, "aplicavel": True,\n'
        '                "descricao": efeito_audio.descricao,\n'
        "            }\n",
        "",
        f"{P}::test_favorito_de_audio_que_sumiu_aparece_riscado",
    ),
    # -- favoritos ---------------------------------------------------------
    (
        "o tipo de favorito volta a comparar em minusculas",
        FAVORITOS,
        "    return _CANONICOS.get(str(kind or \"\").strip().lower())",
        "    texto = str(kind or \"\").strip().lower()\n"
        "    return texto if texto in FAVORITOS_VALIDOS else None",
        f"{P}::test_o_tipo_de_favorito_aceita_qualquer_caixa",
    ),
    (
        "a estrela do audio cai na gaveta do video",
        QML,
        '        navegador.timeline.toggleFavorite(item.kind, item.id);',
        '        navegador.timeline.toggleFavorite("effect", item.id);',
        f"{Q}::test_a_estrela_de_um_efeito_de_audio_guarda_na_gaveta_certa",
    ),
    (
        "o navegador deixa de aplicar efeito de audio",
        QML,
        '        if (item.kind === "audioEffect") {\n'
        "            navegador.timeline.addAudioEffect(navegador.alvo, item.id);\n"
        "            return;\n"
        "        }",
        "",
        f"{Q}::test_clicar_num_efeito_de_audio_poe_na_cadeia_do_clipe",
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
