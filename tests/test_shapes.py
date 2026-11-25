"""Item 104: formas graficas (normalizacao e montagem do geq, puro)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from editor_core.shapes import SHAPE_KINDS, normalize_shape, shape_filter  # noqa: E402


def test_normaliza_forma_padrao():
    shape = normalize_shape({})
    assert shape["shape"] == "rectangle"
    assert 0.0 <= shape["x"] <= 1.0
    assert shape["opacity"] == 1.0


def test_forma_desconhecida_cai_em_retangulo():
    assert normalize_shape({"shape": "estrela"})["shape"] == "rectangle"


def test_poligono_sem_pontos_suficientes_cai_em_retangulo():
    assert normalize_shape({"shape": "polygon", "points": [[0.1, 0.1]]})["shape"] == "rectangle"
    ok = normalize_shape({"shape": "polygon", "points": [[0, 0], [1, 0], [0.5, 1]]})
    assert ok["shape"] == "polygon"


def test_geometria_prendida_no_quadro():
    shape = normalize_shape({"x": 5.0, "y": -3.0, "w": 9.0, "opacity": 4.0})
    assert shape["x"] == 1.0
    assert shape["y"] == 0.0
    assert shape["w"] == 1.0
    assert shape["opacity"] == 1.0


def test_filtro_usa_geq_rgba():
    filtro = shape_filter({"shape": "rectangle", "color": "0x3366FF"}, 320, 180)
    assert filtro.startswith("format=rgba,geq=")
    assert "r='51'" in filtro and "g='102'" in filtro and "b='255'" in filtro
    assert "between(X," in filtro


def test_elipse_e_poligono_geram_expressoes_diferentes():
    ret = shape_filter({"shape": "rectangle"}, 320, 180)
    eli = shape_filter({"shape": "ellipse"}, 320, 180)
    pol = shape_filter(
        {"shape": "polygon", "points": [[0.2, 0.2], [0.8, 0.2], [0.5, 0.8]]}, 320, 180
    )
    assert ret != eli != pol
    assert "lte(" in eli
    assert "mod(" in pol


def test_todas_as_formas_do_plano_existem():
    assert set(SHAPE_KINDS) == {"rectangle", "ellipse", "polygon", "line", "arrow"}
    for forma in SHAPE_KINDS:
        filtro = shape_filter({"shape": forma}, 320, 180)
        assert "geq=" in filtro
