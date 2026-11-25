"""Gravacao atomica: a espera no `os.replace` e o erro de verdade.

Por que isto existe: no Windows, `os.replace` sobre um arquivo que outro
processo abriu -- antivirus varrendo o temporario recem-escrito, indexador, ou
o proprio editor lendo o projeto -- falha com `WinError 5` (PermissionError).
E transitorio. Sem esperar, o usuario leva um erro na cara no meio de um
salvamento e o trabalho se perde.

A suite completa pegou isso: `test_nle.py` falhou com `WinError 5` no
`os.replace` e passou isolado logo depois. "Flake conhecido" num editor que o
usuario usa quer dizer "as vezes ele perde o salvamento" -- entao vale
consertar, nao so anotar.

A espera NAO pode entrar no caminho feliz: o `fsync` de cada gravacao ja custa
~127 ms de proposito (durabilidade), e somar espera a toda gravacao apareceria
no slider de volume.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core import common  # noqa: E402


@pytest.fixture()
def destino(tmp_path):
    return tmp_path / "estado.json"


def test_grava_e_le_de_volta(destino):
    common._atomic_json(destino, {"a": 1, "b": "dois"})
    assert json.loads(destino.read_text(encoding="utf-8")) == {"a": 1, "b": "dois"}
    assert not [p for p in destino.parent.iterdir() if p.name != destino.name], (
        "sobrou temporario"
    )


def test_o_caminho_feliz_tenta_uma_vez_so(destino, monkeypatch):
    """A espera nao pode custar nada quando nao ha erro."""
    original = common.os.replace
    tentativas = []

    def conta(origem, alvo):
        tentativas.append(1)
        return original(origem, alvo)

    dormiu = []
    monkeypatch.setattr(common.os, "replace", conta)
    monkeypatch.setattr(common.time, "sleep", lambda s: dormiu.append(s))
    common._atomic_json(destino, {"ok": True})
    assert len(tentativas) == 1
    assert dormiu == [], "esperou sem precisar"


def test_espera_e_consegue_quando_o_arquivo_esta_preso(destino, monkeypatch):
    """Duas falhas e a terceira passa: o salvamento tem de acontecer."""
    original = common.os.replace
    tentativas = []

    def falha_duas_vezes(origem, alvo):
        tentativas.append(1)
        if len(tentativas) <= 2:
            raise PermissionError(13, "Acesso negado")
        return original(origem, alvo)

    dormiu = []
    monkeypatch.setattr(common.os, "replace", falha_duas_vezes)
    monkeypatch.setattr(common.time, "sleep", lambda s: dormiu.append(s))
    common._atomic_json(destino, {"sobreviveu": True})
    assert len(tentativas) == 3
    assert len(dormiu) == 2, "nao esperou entre as tentativas"
    assert dormiu == sorted(dormiu), "a espera tem de crescer, nao encolher"
    assert json.loads(destino.read_text(encoding="utf-8")) == {"sobreviveu": True}


def test_arquivo_realmente_preso_levanta_e_limpa_o_temporario(destino, monkeypatch):
    """Nao engolir o erro: um arquivo preso de verdade tem de aparecer."""
    tentativas = []

    def nunca(origem, alvo):
        tentativas.append(1)
        raise PermissionError(13, "Acesso negado")

    monkeypatch.setattr(common.os, "replace", nunca)
    monkeypatch.setattr(common.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        common._atomic_json(destino, {"nao": "gravou"})
    assert len(tentativas) == common._REPLACE_TENTATIVAS
    assert not destino.exists()
    assert not [p for p in destino.parent.iterdir()], "o temporario ficou para tras"


def test_a_espera_e_curta_o_bastante_para_nao_travar_a_interface(destino, monkeypatch):
    """Soma das esperas: um estouro de orcamento, nao uma pausa perceptivel."""
    monkeypatch.setattr(
        common.os, "replace", lambda o, a: (_ for _ in ()).throw(PermissionError())
    )
    monkeypatch.setattr(common.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        common._atomic_json(destino, {})
    pior_caso = sum(
        common._REPLACE_ESPERA * (t + 1) for t in range(common._REPLACE_TENTATIVAS)
    )
    assert pior_caso <= 0.5, f"o pior caso de espera e {pior_caso}s"
