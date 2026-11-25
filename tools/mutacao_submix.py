"""Teste de mutacao do item 60 (Audio Submix).

Cada mutacao quebra o nucleo ou o grafo de proposito; a suite de testes
deve morder (falhar) em cada uma. Se nao morde, o teste nao prova o que
deveria.

Regra da casa: substituicao EXATA de texto, TODAS as ocorrencias, e o
script aborta se o trecho nao existir. Teste que passa depois de quebrar
o codigo nao prova nada.
"""

import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "backend"))

# Mutacoes: (rotulo, caminho_relativo, texto_original, texto_mutante, alvo_pytest)
MUTACOES = [
    # -- submix.py: nucleo puro --
    ("falta o bus dialogue do padrao",
     RAIZ / "backend" / "editor_core" / "submix.py",
     '{"id": "dialogue", "name": "Dialogue Bus", "kind": "voice"},',
     '# REMOVIDO: dialogue',
     "tests/test_submix.py::test_o_padrao_tem_os_tres_buses_do_plano_mais_master"),

    ("falta o bus music do padrao",
     RAIZ / "backend" / "editor_core" / "submix.py",
     '{"id": "music", "name": "Music Bus", "kind": "music"},',
     '# REMOVIDO: music',
     "tests/test_submix.py::test_o_padrao_tem_os_tres_buses_do_plano_mais_master"),

    ("falta o bus effects do padrao",
     RAIZ / "backend" / "editor_core" / "submix.py",
     '{"id": "effects", "name": "Effects Bus", "kind": "sfx"},',
     '# REMOVIDO: effects',
     "tests/test_submix.py::test_o_padrao_tem_os_tres_buses_do_plano_mais_master"),

    ("master nao fica no fim",
     RAIZ / "backend" / "editor_core" / "submix.py",
     'buses.sort(key=lambda b: b["id"] == MASTER)',
     'buses.sort()',
     "tests/test_submix.py::test_o_master_fica_no_fim"),

    ("ciclo nao e quebrado",
     RAIZ / "backend" / "editor_core" / "submix.py",
     '            if atual in visto:\n                bus["output"] = MASTER\n                break',
     '            if atual in visto:\n                pass  # nao quebra ciclo',
     "tests/test_submix.py::test_ciclo_entre_dois_buses_e_quebrado"),

    ("master e reencaminhado para outro bus",
     RAIZ / "backend" / "editor_core" / "submix.py",
     'if bus["id"] == MASTER:\n            bus["output"] = MASTER\n            continue',
     'if bus["id"] == MASTER:\n            continue',
     "tests/test_submix.py::test_o_master_nao_pode_ser_reencaminhado"),

    ("ordem poe master primeiro em vez de ultimo",
     RAIZ / "backend" / "editor_core" / "submix.py",
     '    visita(MASTER)\n    # Rede de seguranca',
     '    ordem.insert(0, MASTER); visto.add(MASTER)\n    # Rede de seguranca',
     "tests/test_submix.py::test_a_ordem_poem_o_master_por_ultimo"),

    ("bus mudo passa como audivel",
     RAIZ / "backend" / "editor_core" / "submix.py",
     'if bool(bus.get("muted")):\n            continue',
     'pass  # mudo passa',
     "tests/test_submix.py::test_bus_mudo_nao_e_audivel"),

    ("solo nao filtra",
     RAIZ / "backend" / "editor_core" / "submix.py",
     'if solo_ligado and not bool(bus.get("solo")):\n            continue',
     'pass  # solo nao filtra',
     "tests/test_submix.py::test_solo_deixa_passar_so_os_solados"),

    ("roteamento por tipo ignorado (voice vai para master)",
     RAIZ / "backend" / "editor_core" / "submix.py",
     '"voice": "dialogue",',
     '"voice": "master",',
     "tests/test_submix.py::test_o_bus_por_tipo_rodeia_voice_para_dialogue"),

    ("rota inexistente some em vez de cair no master",
     RAIZ / "backend" / "editor_core" / "submix.py",
     '    return padrao if padrao in existentes else MASTER',
     '    return MASTER  # MUTANTE: ignora o padrao do tipo',
     "tests/test_submix.py::test_submix_do_track_cai_no_padrao_se_o_bus_nao_existe"),

    ("volume nao e clampado",
     RAIZ / "backend" / "editor_core" / "submix.py",
     'return round(max(minimo, min(maximo, numero)), 4)',
     'return numero',
     "tests/test_submix.py::test_volume_fora_da_faixa_e_clampado"),

    ("max submixes nao e respeitado",
     RAIZ / "backend" / "editor_core" / "submix.py",
     'if len(vistos) >= MAX_SUBMIXES:\n            break',
     'pass  # sem limite',
     "tests/test_submix.py::test_max_submixes_e_respeitado"),

    ("bus sem id nao e descartado",
     RAIZ / "backend" / "editor_core" / "submix.py",
     'identificador = _slug(raw.get("id") or raw.get("name"))\n    if not identificador:\n        return None',
     'identificador = _slug(raw.get("id") or raw.get("name")) or "aux"\n    if not identificador:\n        return None',
     "tests/test_submix.py::test_bus_sem_id_e_descartado"),

    # -- render_graph.py: grafo de buses --
    ("fader do bus nao vale (volume sempre 1.0)",
     RAIZ / "backend" / "editor_core" / "render_graph.py",
     'volume = clamp(num(bus.get("volume"), 1.0), 0.0, 4.0)',
     'volume = 1.0',
     "tests/test_submix_graph.py::test_o_fader_do_bus_a_meio_abaixa_seis_db"),

    ("bus mudo nao e silenciado",
     RAIZ / "backend" / "editor_core" / "render_graph.py",
     'if identificador not in audiveis:\n            # Mudo ou fora do solo: o fader zera em vez de sumir com o bus.\n            volume = 0.0',
     'if identificador not in audiveis:\n            pass',
     "tests/test_submix_graph.py::test_o_bus_mudo_e_silencio"),

    ("bus nao alimenta o destino",
     RAIZ / "backend" / "editor_core" / "render_graph.py",
     'entradas.setdefault(destino, []).append(rotulo_saida)',
     'pass  # nao alimenta destino',
     "tests/test_submix_graph.py::test_o_fader_do_bus_pai_vale_para_o_bus_filho"),

    ("rotulos_do_grafo nao detecta orfaos (nada e produzido)",
     RAIZ / "backend" / "editor_core" / "render_graph.py",
     '                    (produzidos if viu_filtro else consumidos).add(pedaco[1:-1])',
     '                    consumidos.add(pedaco[1:-1])  # MUTANTE: nada e produzido',
     "tests/test_submix_graph.py::test_o_grafo_e_fechado_sem_rotulos_orfaos"),
]


def roda_teste(alvo: str) -> bool:
    """True = passou (mutante sobreviveu)."""
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-x", "--no-header", alvo],
            cwd=RAIZ, capture_output=True, text=True,
            env={**os.environ, "TESTES_COMPLETOS": "1"},
            timeout=90,
        )
        return r.returncode == 0
    except subprocess.TimeoutExpired:
        # Tempo esgotado: o teste travou. Considerar como mordido (nao passou).
        return False


def main() -> int:
    originais = {
        caminho: caminho.read_text(encoding="utf-8")
        for caminho in {m[1] for m in MUTACOES}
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
                falhas.append(f"{rotulo}: o teste {teste.split('::')[-1]} NAO mordeu")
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
