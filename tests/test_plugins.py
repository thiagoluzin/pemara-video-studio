"""Item 379: gerenciador de plugins (nucleo, sem FFmpeg)."""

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
from editor_suite import PluginInstall, PluginPatch  # noqa: E402


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _fonte(tmp_path, texto="print('oi')"):
    arquivo = tmp_path / "meu.pyscript"
    arquivo.write_text(texto, encoding="utf-8")
    return arquivo


def test_instala_lista_liga_desliga_e_remove(suite, tmp_path):
    fonte = _fonte(tmp_path)
    instalado = suite.install_plugin(
        PluginInstall(source=str(fonte), name="Meu Plugin")
    )
    plugin = instalado["plugin"]
    assert plugin["id"] == "Meu Plugin"
    assert plugin["enabled"] is True
    assert Path(plugin["path"]).is_file()

    lista = suite.list_plugins()
    assert lista["count"] == 1
    assert lista["plugins"][0]["name"] == "Meu Plugin"

    desligado = suite.patch_plugin("Meu Plugin", PluginPatch(enabled=False))
    assert desligado["plugin"]["enabled"] is False
    assert suite.list_plugins()["plugins"][0]["enabled"] is False

    # Atualizar o conteudo troca o arquivo.
    nova = _fonte(tmp_path, "print('v2')")
    atualizado = suite.patch_plugin("Meu Plugin", PluginPatch(source=str(nova)))
    assert Path(atualizado["plugin"]["path"]).read_text(encoding="utf-8") == "print('v2')"

    suite.remove_plugin("Meu Plugin")
    assert suite.list_plugins()["plugins"] == []


def test_recusa_arquivo_inexistente_e_extensao_errada(suite, tmp_path):
    with pytest.raises(EditorSuiteError) as caught:
        suite.install_plugin(PluginInstall(source=str(tmp_path / "naoexiste.pyscript")))
    assert caught.value.code == "PLUGIN_SOURCE_NOT_FOUND"

    outro = tmp_path / "x.py"
    outro.write_text("x", encoding="utf-8")
    with pytest.raises(EditorSuiteError) as caught:
        suite.install_plugin(PluginInstall(source=str(outro)))
    assert caught.value.code == "INVALID_PLUGIN"


def test_remover_inexistente_e_recusado(suite):
    with pytest.raises(EditorSuiteError) as caught:
        suite.remove_plugin("naoexiste")
    assert caught.value.code == "PLUGIN_NOT_FOUND"
