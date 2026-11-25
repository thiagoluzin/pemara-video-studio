"""Item 290: editor de atalhos (nucleo, sem FFmpeg)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_core.shortcuts_store import normalize_keys  # noqa: E402
from editor_suite import ShortcutPatch  # noqa: E402


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def test_normaliza_combinacoes():
    assert normalize_keys("shift+ctrl+k") == "Ctrl+Shift+K"
    assert normalize_keys("space") == "Space"
    assert normalize_keys("f5") == "F5"
    assert normalize_keys("ctrl+") == ""
    assert normalize_keys("ctrl+naoexiste") == ""
    assert normalize_keys("Ctrl++K") == ""
    assert normalize_keys("A+B") == ""


def test_lista_padroes_sem_conflito(suite):
    info = suite.list_shortcuts()
    assert len(info["actions"]) >= 10
    assert info["conflicts"] == []
    assert all(item["custom"] is False for item in info["actions"])


def test_sobrepoe_e_reseta(suite):
    info = suite.set_shortcut(ShortcutPatch(action="timeline.split", keys="ctrl+alt+x"))
    acao = next(a for a in info["actions"] if a["action"] == "timeline.split")
    assert acao["shortcut"] == "Ctrl+Alt+X"
    assert acao["custom"] is True
    assert info["customCount"] == 1

    # Persistiu no arquivo do app.
    assert suite.list_shortcuts()["customCount"] == 1

    # keys vazio limpa a sobreposicao (volta ao padrao).
    voltou = suite.set_shortcut(ShortcutPatch(action="timeline.split", keys=""))
    acao = next(a for a in voltou["actions"] if a["action"] == "timeline.split")
    assert acao["shortcut"] == acao["default"]
    assert acao["custom"] is False

    suite.set_shortcut(ShortcutPatch(action="timeline.delete", keys="ctrl+d"))
    zerado = suite.reset_shortcuts()
    assert zerado["customCount"] == 0
    assert zerado["conflicts"] == []


def test_acao_desconhecida_e_recusada(suite):
    with pytest.raises(EditorSuiteError) as caught:
        suite.set_shortcut(ShortcutPatch(action="nao.existe", keys="ctrl+p"))
    assert caught.value.code == "SHORTCUT_UNKNOWN"


def test_conflito_detectado(suite):
    info = suite.set_shortcut(ShortcutPatch(action="timeline.delete", keys="ctrl+k"))
    assert "timeline.delete" in info["conflicts"]
    assert "timeline.split" in info["conflicts"]


def test_atalho_invalido_nao_apaga_personalizacao(suite):
    suite.set_shortcut(ShortcutPatch(action="timeline.delete", keys="F8"))
    before = suite.list_shortcuts()
    with pytest.raises(EditorSuiteError) as caught:
        suite.set_shortcut(ShortcutPatch(action="timeline.delete", keys="Ctrl++K"))
    assert caught.value.code == "SHORTCUT_INVALID"
    assert suite.list_shortcuts() == before


def test_carrega_atalho_antigo_com_formato_normalizado(suite):
    (suite.root / "shortcuts.json").write_text('{"timeline.delete":"shift+ctrl+k"}', encoding="utf-8")
    row = next(a for a in suite.list_shortcuts()["actions"] if a["action"] == "timeline.delete")
    assert row["shortcut"] == "Ctrl+Shift+K"
