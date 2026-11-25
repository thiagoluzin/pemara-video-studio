"""Bootstrap da Fase 0: nucleo instanciavel sem HTTP (plano, secoes 89/97).

Suite rapida por padrao (sem FFmpeg, sem rede): so storage + capabilities.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_path_environment(monkeypatch):
    # These cases exercise default/legacy precedence without leaking env
    # removals into the worker's private configuration used by later modules.
    for variable in ("PVS_DATA_DIR", "PEMARA_EDITOR_DATA", "PEMARA_EDITOR_CONFIG"):
        monkeypatch.delenv(variable, raising=False)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "app") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "app"))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))


def test_paths_default_repo(tmp_path):
    import app.paths as paths

    # Sem envs e sem freeze, o default e o repo (zero quebra p/ INICIAR.bat).
    for var in ("PVS_DATA_DIR", "PEMARA_EDITOR_DATA", "PEMARA_EDITOR_CONFIG"):
        os.environ.pop(var, None)
    assert paths.editor_data_root() == paths.REPO_SUITE_DIR
    assert paths.config_path() == paths.REPO_DADOS_DIR / "config.json"


def test_paths_canonical_wins(monkeypatch, tmp_path):
    import app.paths as paths

    monkeypatch.setenv("PVS_DATA_DIR", str(tmp_path / "PVS"))
    assert paths.editor_data_root() == tmp_path / "PVS" / "editor_suite"
    assert paths.config_path() == tmp_path / "PVS" / "config.json"


def test_legacy_env_both_senses(monkeypatch, tmp_path):
    import app.paths as paths

    # Sentido server.py: env ja e a editor_suite/.
    monkeypatch.setenv("PEMARA_EDITOR_DATA", str(tmp_path / "editor_suite"))
    assert paths.editor_data_root() == tmp_path / "editor_suite"
    # Sentido config.py: env e a dados/ -> desce.
    monkeypatch.setenv("PEMARA_EDITOR_DATA", str(tmp_path / "dados"))
    assert paths.editor_data_root() == tmp_path / "dados" / "editor_suite"


def test_config_do_editor_segue_o_canonico(monkeypatch, tmp_path):
    """O `config.json` tem de cair na raiz de dados do usuario, nao no modulo.

    Num onefile do PyInstaller o `backend/config.py` mora dentro de `_MEIxxxx`
    — pasta temporaria que o bootloader APAGA ao sair. Enquanto o caminho era
    `BASE_DIR/dados`, o usuario perdia a IA configurada a cada execucao e o
    assistente de instalacao reaparecia toda vez, mesmo ja configurado.
    """
    import config as config_module

    monkeypatch.setenv("PVS_DATA_DIR", str(tmp_path / "PVS"))
    monkeypatch.delenv("PEMARA_EDITOR_CONFIG", raising=False)
    assert config_module._default_config_path() == tmp_path / "PVS" / "config.json"

    # E o caminho funciona de verdade: grava e le de volta.
    monkeypatch.setattr(config_module, "CONFIG_PATH", config_module._default_config_path())
    config_module.save_config(config_module.AppConfig(initialized=True))
    assert (tmp_path / "PVS" / "config.json").is_file()
    assert config_module.load_config().initialized is True


def test_config_path_explicito_vence(monkeypatch, tmp_path):
    """`PEMARA_EDITOR_CONFIG` continua mandando (scripts e testes antigos)."""
    import config as config_module

    alvo = tmp_path / "outro" / "meu.json"
    monkeypatch.setenv("PVS_DATA_DIR", str(tmp_path / "PVS"))
    monkeypatch.setenv("PEMARA_EDITOR_CONFIG", str(alvo))
    assert config_module._default_config_path() == alvo


def test_create_suite_direct_no_http(tmp_path):
    from app.bootstrap import create_suite, shutdown_suite
    from editor_suite import ProjectCreate

    suite = create_suite(tmp_path / "editor_suite")
    try:
        created = suite.create_project(ProjectCreate(name="Fase 0"))
        fetched = suite.get_project(created["projectId"])
        assert fetched["name"] == "Fase 0"
        assert fetched["revision"] >= 1
        caps = suite.capabilities()
        assert isinstance(caps, dict)
        suite.delete_project(created["projectId"])
    finally:
        shutdown_suite(suite)


def test_main_smoke_entrypoint(tmp_path):
    from app.main import main

    assert main(["--smoke", "--data-dir", str(tmp_path / "suite")]) == 0


def test_fase1_default_eh_desktop_sem_servidor(monkeypatch):
    """FASE 1: `python app/main.py` puro roteia p/ janela (nunca API)."""
    import app.main as entry

    calls: list = []
    monkeypatch.setattr(entry, "_cmd_desktop", lambda args: calls.append("desktop") or 0)
    monkeypatch.setattr(
        entry, "_cmd_api", lambda args: (_ for _ in ()).throw(AssertionError("API nao e default"))
    )
    assert entry.main([]) == 0
    assert calls == ["desktop"]
    assert entry.build_parser().parse_args(["--api"]).api is True
