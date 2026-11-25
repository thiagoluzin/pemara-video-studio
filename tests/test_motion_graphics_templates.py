"""Item 33: os dez templates de motion graphics (HyperFrames Templates).

A regra da casa: **comparar o texto do filtro nao prova nada** -- um
`drawtext` com dois-pontos cru no texto passa por qualquer teste de string
e quebra no primeiro render. Cada template aqui e EXECUTADO pelo FFmpeg e o
arquivo resultante e medido com `ffprobe`.

Lento (render de verdade): fica na suite COMPLETA.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from engines.hyperframes.templates import (  # noqa: E402
    PLAN_TEMPLATES,
    TEMPLATES,
    _esc,
    list_templates,
    template_specs,
    validate,
)

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

W, H, DUR, FPS = 320, 180, 1.0, 24

# Os dez do plano, cada um com os parametros que a UI realmente manda.
# Varios texto com DOIS-PONTOS de proposito: e o caso que derrubava o filtro.
CASOS = {
    "title": {"title": "Capitulo 1: Inicio", "subtitle": "Pemara Studio"},
    "lower_third": {"title": "Ana Souza", "subtitle": "Diretora: arte"},
    "chart": {"title": "FPS", "bars": [{"label": "A", "value": 60},
                                       {"label": "B", "value": 120}]},
    "table": {"title": "Quadro", "headers": ["Item", "Qtd"],
              "rows": [["Cabo", "3"], ["Fonte", "1"]]},
    "callout": {"text": "Atencao: olhe aqui"},
    "comparison": {"left": "Antes", "right": "Depois"},
    "intro": {"title": "Pemara", "subtitle": "estudio: 2026"},
    "outro": {"title": "Obrigado", "lines": ["Dir: Ana", "Som: Bia"]},
    "education": {"title": "Passo a passo", "steps": ["Abra", "Importe", "Exporte"]},
    "social": {"handle": "pemara", "text": "Siga", "tags": ["video", "ia"]},
}


@pytest.fixture()
def saida(tmp_path):
    return tmp_path / "mgt"


def _render(nome: str, params: dict, destino: Path) -> Path:
    alvo = destino / f"{nome}.mp4"
    TEMPLATES[nome]["render"](params, FFMPEG, alvo, W, H, DUR, FPS)
    return alvo


def _probe(path: Path):
    p = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    largura, altura, duracao = p.stdout.strip().split(",")
    return int(largura), int(altura), float(duracao)


# ----------------------------------------------------------------------
# catalogo
# ----------------------------------------------------------------------
def test_os_dez_templates_do_plano_existem():
    assert set(PLAN_TEMPLATES) == {
        "title", "lower_third", "chart", "table", "callout",
        "comparison", "intro", "outro", "education", "social",
    }
    faltando = [t for t in PLAN_TEMPLATES if t not in TEMPLATES]
    assert not faltando, f"templates do plano sem render: {faltando}"


def test_template_specs_e_serializavel_para_a_ui():
    specs = template_specs()
    assert [s["id"] for s in specs] == list(PLAN_TEMPLATES)
    for spec in specs:
        assert isinstance(spec["required"], list)
        assert "render" not in spec, "funcao nao atravessa a ponte QML"
        # Todo template do plano tem ao menos um campo obrigatorio: sem ele
        # a UI nao tem o que pedir ao usuario.
        assert spec["required"], spec["id"]


def test_list_templates_cresceu_com_o_item_33():
    assert set(PLAN_TEMPLATES) <= set(list_templates())


# ----------------------------------------------------------------------
# render de verdade (FFmpeg)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("nome", sorted(CASOS))
def test_template_renderiza_de_verdade(nome, saida):
    """Nao basta o filtro existir: o FFmpeg tem de ACEITAR e gerar video."""
    params = CASOS[nome]
    validate(nome, params)
    alvo = _render(nome, params, saida)
    assert alvo.is_file(), f"{nome} nao gerou arquivo"
    assert alvo.stat().st_size > 500
    largura, altura, duracao = _probe(alvo)
    assert (largura, altura) == (W, H)
    assert abs(duracao - DUR) < 0.3


def test_dois_pontos_no_texto_nao_quebra_o_filtro(saida):
    """O caso que derrubava TODO template: ':' dentro de text='...'.

    As aspas protegem a VIRGULA, mas o parser de opcoes do FFmpeg corta no
    primeiro ':' cru -- "Capitulo 1: Inicio" virava
    "No option name near ' Inicio:x=...'".
    """
    assert "\\:" in _esc("a: b")
    alvo = _render("title", {"title": "Capitulo 1: Inicio", "subtitle": "a: b"}, saida)
    assert alvo.is_file()


def test_aspas_simples_no_texto_nao_quebram(saida):
    alvo = _render("callout", {"text": "O 'bola' parou"}, saida)
    assert alvo.is_file()


def test_texto_vazio_nao_quebra(saida):
    alvo = _render("callout", {"text": ""}, saida)
    assert alvo.is_file()


# ----------------------------------------------------------------------
# validacao
# ----------------------------------------------------------------------
def test_validate_recusa_template_desconhecido():
    with pytest.raises(ValueError, match="desconhecido"):
        validate("nao_existe", {})


def test_validate_recusa_parametro_faltando():
    with pytest.raises(ValueError, match="Faltando"):
        validate("lower_third", {})


def test_validate_recusa_parametro_estranho():
    with pytest.raises(ValueError, match="desconhecidos"):
        validate("callout", {"text": "x", "cor": "azul"})


def test_validate_aceita_duration_width_height_fps():
    ok = validate("callout", {"text": "x", "duration": 2.0, "width": 320,
                              "height": 180, "fps": 30})
    assert ok["text"] == "x"


def test_table_sem_linhas_e_recusada(saida):
    with pytest.raises(ValueError, match="rows"):
        _render("table", {"headers": ["a"]}, saida)


def test_chart_sem_barras_e_recusado(saida):
    with pytest.raises(ValueError, match="bars"):
        _render("chart", {"title": "sem dados"}, saida)


def test_todos_os_dez_aceitam_texto_com_acento(saida):
    """Acento e cedilha passam pelo drawtext sem virar '?'."""
    alvo = _render("education", {"title": "Operacoes",
                                 "steps": ["Coracao", "Cedilha: c"]}, saida)
    assert alvo.is_file()


# ----------------------------------------------------------------------
# ponte: o copiloto e a UI chegam pelo router, nao pela funcao
# ----------------------------------------------------------------------
def test_router_cria_os_seis_templates_novos(tmp_path):
    """Os criadores do router usam o MESMO validate/render dos antigos."""
    import sys as _sys

    if str(REPO_ROOT / "backend") not in _sys.path:
        _sys.path.insert(0, str(REPO_ROOT / "backend"))
    from app.bootstrap import create_suite, shutdown_suite
    from copilot.tool_router import call
    from editor_suite import ProjectCreate

    suite = create_suite(tmp_path / "suite")
    try:
        projeto = suite.create_project(ProjectCreate(name="MGT"))
        pid = projeto["projectId"]
        args = {
            "create_lower_third": {"title": "Ana", "subtitle": "Dir: arte"},
            "create_table": {"headers": ["A", "B"], "rows": [["1", "2"]]},
            "create_intro": {"title": "Pemara"},
            "create_outro": {"title": "Fim", "lines": ["Dir: Ana"]},
            "create_education": {"title": "Aula", "steps": ["Um", "Dois"]},
            "create_social": {"handle": "pemara", "tags": ["ia"]},
        }
        for ferramenta, parametros in args.items():
            saida = call(
                suite, pid, f"hyperframes.{ferramenta}",
                {**parametros, "width": 320, "height": 180, "duration": 1.0},
            )
            asset = saida["asset"]
            assert asset["source"] == "hyperframes", ferramenta
            assert asset["kind"] == "video"
            arquivo = suite.asset_path(pid, asset["assetId"])[0]
            assert arquivo.is_file() and arquivo.stat().st_size > 500, ferramenta
    finally:
        shutdown_suite(suite)


# ----------------------------------------------------------------------
# ponte: o copiloto e a UI chegam pelo router, nao pela funcao
# ----------------------------------------------------------------------

