"""F15.04: migracao de preferencias entre versoes antigas e a atual.

Sem janela, FFmpeg, rede ou GPU: os dois arquivos de preferencia sao escritos
nos formatos historicos reais (o `config.json` da baseline, sem `ui`/`think`,
e o `desktop_layout.json` do release 16/10, so com geometria no topo), relidos
pelo codigo atual e gravados de volta no formato corrente. A prova inclui
valores legados em texto, secoes corrompidas e idempotencia da migracao.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import config as config_module
from desktop.controllers.workspace_controller import (
    DEFAULT_GEOMETRY,
    WorkspaceController,
)

BASELINE_CONFIG = {
    "schema_version": 1,
    "initialized": True,
    "ai": {
        "mode": "local",
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434",
        "api_key": "chave-antiga",
        "model": "llama3",
        "temperature": 0.4,
        "max_tokens": 800,
    },
    "media": {
        "default_container": "mov",
        "default_encoder": "nvenc",
        "default_resolution": "1280x720",
        "default_fps": 24.0,
        "audio_format": "wav",
        "audio_bitrate": "256k",
    },
}


def _escreve(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _config(monkeypatch, tmp_path, payload):
    path = tmp_path / "config.json"
    _escreve(path, payload)
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)
    return path


def _layout(tmp_path, payload, workspaces=None):
    root = tmp_path / "perfil"
    root.mkdir(exist_ok=True)
    path = _escreve(root / "desktop_layout.json", payload)
    itens = workspaces or {"items": [], "active": ""}
    suite = SimpleNamespace(root=root, list_workspaces=lambda: itens)
    return suite, path


# ---------------------------------------------------------------------------
# config.json
# ---------------------------------------------------------------------------


def test_config_da_baseline_ganha_ui_e_think_sem_perder_preferencias(monkeypatch, tmp_path):
    path = _config(monkeypatch, tmp_path, BASELINE_CONFIG)
    cfg = config_module.load_config()
    assert cfg.schema_version == 1 and cfg.initialized is True
    assert cfg.ai.mode == "local" and cfg.ai.api_key == "chave-antiga"
    assert cfg.ai.model == "llama3" and cfg.ai.temperature == pytest.approx(0.4)
    assert cfg.ai.think is None and cfg.ui.text_scale == 1.0
    assert cfg.media.default_container == "mov"
    assert cfg.media.default_encoder == "nvenc"
    assert cfg.media.default_fps == pytest.approx(24.0)

    salvo = config_module.save_config(cfg)
    bruto = json.loads(path.read_text(encoding="utf-8"))
    assert "ui" in bruto and "think" in bruto["ai"]
    assert config_module.load_config().to_dict() == salvo.to_dict()


@pytest.mark.parametrize(
    "versao,esperado",
    [("1.0", 1), (1.0, 1), (" 2 ", 2), (3, 3), (0, 1), ("abc", 1), (None, 1),
     (True, 1), ({}, 1), (float("nan"), 1)],
)
def test_schema_version_legado_e_normalizado(monkeypatch, tmp_path, versao, esperado):
    _config(monkeypatch, tmp_path, {**BASELINE_CONFIG, "schema_version": versao})
    cfg = config_module.load_config()
    assert isinstance(cfg.schema_version, int)
    assert cfg.schema_version == esperado
    assert cfg.ai.mode == "local"


@pytest.mark.parametrize(
    "chave,valor",
    [("ai", "antigo"), ("media", [1, 2]), ("ui", 7)],
)
def test_secao_com_tipo_errado_nao_impede_abertura(monkeypatch, tmp_path, chave, valor):
    _config(monkeypatch, tmp_path, {**BASELINE_CONFIG, chave: valor})
    cfg = config_module.load_config()
    assert cfg.initialized is True and cfg.schema_version == 1
    if chave == "ai":
        assert cfg.ai.mode == "" and cfg.ai.provider == "ollama"
    elif chave == "media":
        assert cfg.media.default_container == "mp4"
    else:
        assert cfg.ui.text_scale == 1.0


def test_numeros_legados_em_texto_sao_convertidos_e_limitados(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, {
        "ai": {"temperature": "0.35", "max_tokens": "777", "think": "sim"},
        "media": {"default_fps": "24"},
        "ui": {"text_scale": "9"},
    })
    cfg = config_module.load_config()
    assert cfg.ai.temperature == pytest.approx(0.35)
    assert isinstance(cfg.ai.temperature, float)
    assert cfg.ai.max_tokens == 777 and isinstance(cfg.ai.max_tokens, int)
    assert cfg.ai.think is None
    assert cfg.media.default_fps == pytest.approx(24.0)
    assert isinstance(cfg.media.default_fps, float)
    assert cfg.ui.text_scale == 1.5


def test_numeros_invalidos_voltam_ao_default(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, {
        "ai": {"temperature": "nan", "max_tokens": -4},
        "media": {"default_fps": "inf"},
        "ui": {"text_scale": float("nan")},
    })
    cfg = config_module.load_config()
    assert cfg.ai.temperature == pytest.approx(0.2)
    assert cfg.ai.max_tokens == 1024
    assert cfg.media.default_fps == pytest.approx(30.0)
    assert cfg.ui.text_scale == 1.0


@pytest.mark.parametrize("conteudo", ["{", "[]", "null", '""'])
def test_config_corrompido_volta_ao_default(monkeypatch, tmp_path, conteudo):
    path = tmp_path / "config.json"
    path.write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(config_module, "CONFIG_PATH", path)
    cfg = config_module.load_config()
    assert cfg.to_dict() == config_module.AppConfig().to_dict()


def test_chaves_de_outras_versoes_nao_apagam_as_conhecidas(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, {
        **BASELINE_CONFIG,
        "ai": {**BASELINE_CONFIG["ai"], "modo": "nuvem", "apiKey": "outra"},
        "versao": 9,
    })
    cfg = config_module.load_config()
    assert cfg.ai.mode == "local" and cfg.ai.api_key == "chave-antiga"
    bruto = cfg.to_dict()
    assert "versao" not in bruto
    assert "modo" not in bruto["ai"] and "apiKey" not in bruto["ai"]


def test_chave_do_ambiente_vence_preferencia_legada(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, BASELINE_CONFIG)
    monkeypatch.setenv("PEMARA_EDITOR_API_KEY", "chave-ambiente")
    cfg = config_module.load_config()
    assert cfg.ai.api_key == "chave-ambiente"
    assert config_module.is_configured(cfg) is True


def test_booleanos_em_campos_numericos_voltam_ao_default(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, {
        "ai": {"temperature": True, "max_tokens": True},
        "media": {"default_fps": True},
        "ui": {"text_scale": False},
    })
    cfg = config_module.load_config()
    assert cfg.ai.temperature == pytest.approx(0.2)
    assert cfg.ai.max_tokens == 1024 and isinstance(cfg.ai.max_tokens, int)
    assert cfg.media.default_fps == pytest.approx(30.0)
    assert cfg.ui.text_scale == pytest.approx(1.0)

    _config(monkeypatch, tmp_path, {"ai": {"max_tokens": "777.0"}})
    cfg2 = config_module.load_config()
    assert cfg2.ai.max_tokens == 777 and isinstance(cfg2.ai.max_tokens, int)


def test_campos_textuais_nao_string_nao_quebram_public_dict(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, {
        "initialized": True,
        "ai": {"mode": None, "provider": 42, "api_key": 12345, "base_url": ["x"], "model": False},
        "media": {"default_container": None, "audio_format": 9},
    })
    cfg = config_module.load_config()
    assert cfg.ai.mode == ""
    assert cfg.ai.provider == "ollama"
    assert cfg.ai.base_url == config_module.DEFAULT_LOCAL_URL
    assert cfg.ai.model == ""
    assert cfg.media.default_container == "mp4"
    assert cfg.media.audio_format == "mp3"
    pub = cfg.public_dict()
    assert pub["ai"]["api_key"] == ""
    assert pub["ai"]["has_api_key"] is False


def test_update_config_normaliza_tipos_invalidos(monkeypatch, tmp_path):
    _config(monkeypatch, tmp_path, BASELINE_CONFIG)
    cfg = config_module.update_config(
        schema_version="2.0",
        ai={"temperature": True, "max_tokens": "512.0", "api_key": 99},
        media={"default_fps": "nan"},
        ui={"text_scale": False},
    )
    assert cfg.schema_version == 2
    assert cfg.ai.temperature == pytest.approx(0.2)
    assert cfg.ai.max_tokens == 512 and isinstance(cfg.ai.max_tokens, int)
    assert cfg.ai.api_key == ""
    assert cfg.media.default_fps == pytest.approx(30.0)
    assert cfg.ui.text_scale == pytest.approx(1.0)
    assert cfg.public_dict()["ai"]["has_api_key"] is False


# ---------------------------------------------------------------------------
# desktop_layout.json
# ---------------------------------------------------------------------------


def test_layout_apenas_geometria_da_baseline_e_promovido(tmp_path):
    suite, path = _layout(tmp_path, {"library": 0.31, "inspector": 0.22, "timeline": 0.55})
    antigo = WorkspaceController(suite)
    esperado = {"library": 0.31, "inspector": 0.22, "timeline": 0.55}
    assert antigo.geometry == esperado
    assert set(antigo.panels) == {"library", "monitors", "tools", "timeline"}
    assert antigo.layouts == [] and antigo.uiState == {} and antigo.legacyPanels == {}

    assert antigo.saveGeometry(**esperado)
    bruto = json.loads(path.read_text(encoding="utf-8"))
    for chave in ("panels", "layouts", "ui", "flags", "screenGeometry"):
        assert chave in bruto
    atual = WorkspaceController(suite)
    assert atual.geometry == esperado and atual.panels == antigo.panels


def test_layout_paineis_booleanos_e_layout_antigo_sao_normalizados(tmp_path):
    suite, _path = _layout(tmp_path, {
        **DEFAULT_GEOMETRY,
        "panels": {"library": False, "timeline": True, "tools": "quebrado"},
        "ui": {"tools": "3", "monitor": "NaN"},
        "layouts": {
            "Antigo": {
                "geometry": {"library": 0.3, "inspector": 0.2, "timeline": 0.5},
                "panels": {"library": False},
                "ui": {"tools": 5, "monitor": 2},
                "flags": {"qc": False},
            },
            "Invalido": {"geometry": {"library": 9, "inspector": 9, "timeline": 9}},
        },
    })
    ctl = WorkspaceController(suite)
    assert ctl.panels["library"]["visible"] is False
    assert ctl.panels["timeline"]["visible"] is True
    assert ctl.panels["tools"]["visible"] is True  # default preservado
    assert ctl.uiState == {"tools": 3, "monitor": 0}
    assert ctl.layouts == ["Antigo"]
    assert ctl.applyLayout("Antigo")
    assert ctl.uiState == {"tools": 5, "monitor": 2}
    assert ctl.geometry == {"library": 0.3, "inspector": 0.2, "timeline": 0.5}
    assert ctl.panels["library"]["visible"] is False


def test_workspaces_booleanos_legados_geram_paineis_atuais(tmp_path):
    workspaces = {
        "items": [{
            "id": "legado-01",
            "name": "Legado",
            "layout": {"media": False, "timeline": False, "qc": True},
            "builtin": False,
        }],
        "active": "legado-01",
    }
    suite, _path = _layout(tmp_path, {}, workspaces)
    ctl = WorkspaceController(suite)
    assert ctl.panels["library"]["visible"] is False
    assert ctl.panels["timeline"]["visible"] is False
    assert ctl.panels["monitors"]["visible"] is True
    assert ctl.panels["tools"]["visible"] is True
    assert ctl.legacyVisible("qc") is True
    assert "Legado" in ctl.layouts


def test_layout_com_secoes_corrompidas_nao_impede_abertura(tmp_path):
    suite, _path = _layout(tmp_path, {
        "library": "NaN", "inspector": 0.27, "timeline": 0.42,
        "panels": "quebrado", "layouts": [1, 2], "ui": 7, "flags": "x",
        "screenGeometry": {
            "HDMI-1": {"x": "nan", "y": 0, "width": 99999, "height": -5},
            "ruim": 3,
        },
    })
    ctl = WorkspaceController(suite)
    assert ctl.geometry == DEFAULT_GEOMETRY
    assert ctl.panels == ctl._default_panels()
    # Secao `ui` com tipo invalido e ignorada: permanece vazia, nao vira zero.
    assert ctl.uiState == {}
    assert ctl.legacyPanels == {}
    assert ctl.layouts == []
    assert ctl.geometryForScreen("HDMI-1") == {}


def test_migracao_do_layout_e_idempotente(tmp_path):
    suite, path = _layout(tmp_path, {"library": 0.2, "inspector": 0.3, "timeline": 0.5})
    primeiro = WorkspaceController(suite)
    assert primeiro.saveGeometry(0.2, 0.3, 0.5)
    segundo = WorkspaceController(suite)
    assert segundo.saveLayout("Atual", {"tools": 2, "monitor": 1})
    terceiro = WorkspaceController(suite)
    assert terceiro.geometry == segundo.geometry
    assert terceiro.layouts == segundo.layouts == ["Atual"]
    # `saveLayout` grava o ui escolhido no estado corrente do workspace.
    assert terceiro.uiState == {"tools": 2, "monitor": 1}
    estado = json.loads(path.read_text(encoding="utf-8"))
    assert set(estado) == {
        "library", "inspector", "timeline", "panels", "layouts", "ui", "flags",
        "screenGeometry",
    }
    quarto = WorkspaceController(suite)
    assert quarto.geometry == terceiro.geometry
    assert quarto.layouts == terceiro.layouts
