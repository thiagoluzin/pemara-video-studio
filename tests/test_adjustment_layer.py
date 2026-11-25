"""Item 14/81: Adjustment Layer.

Uma adjustment layer NAO TEM MIDIA: ela aplica cor, blur, LUT, grao,
vinheta... a tudo que estiver ABAIXO dela. O defeito que este modulo tranca
e o de aplicar o efeito na camada errada -- se o efeito entrar na propria
camada da adjustment (que e vazia), o usuario ve a tela igual e conclui que
o efeito "nao funciona".

O caminho correto, e o que e testado aqui: composicao primeiro, efeitos da
adjustment DEPOIS, sobre o resultado.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtGui")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.render_graph import (  # noqa: E402
    apply_adjustment_layers,
    effects_filter,
    normalize_effects,
)
from editor_suite import ProjectCreate, TrackCreate, TrackPatch  # noqa: E402

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"


@pytest.fixture()
def suite(tmp_path):
    QtGui = pytest.importorskip("PySide6.QtGui")
    QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    s = create_suite(tmp_path / "editor_suite")
    project = s.create_project(ProjectCreate(name="ADJ"))
    yield s, project["projectId"]
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _tracks(suite, pid):
    return suite.get_project(pid)["tracks"]


def _cria_ajuste(suite, pid) -> str:
    """Cria a faixa de ajuste e devolve o trackId real (ex.: 'adjustment:1')."""
    saida = suite.add_track(
        pid, TrackCreate(expectedRevision=_rev(suite, pid), kind="adjustment")
    )
    return next(
        t["trackId"] for t in saida["tracks"] if t["kind"] == "adjustment"
    )


def _cria_ajuste(suite, pid) -> str:
    """Cria a faixa de ajuste e devolve o trackId real (ex.: 'adjustment:1')."""
    saida = suite.add_track(
        pid, TrackCreate(expectedRevision=_rev(suite, pid), kind="adjustment")
    )
    return next(
        t["trackId"] for t in saida["tracks"] if t["kind"] == "adjustment"
    )


def _adjustment(suite, pid):
    return next(
        (t for t in _tracks(suite, pid) if t["kind"] == "adjustment"), None
    )


class ApplyAdjustmentTest(unittest.TestCase):
    def test_cadeia_vazia_nao_cria_filtro(self):
        filters: list = []
        self.assertEqual(apply_adjustment_layers(filters, "v", []), "v")
        self.assertEqual(apply_adjustment_layers(filters, "v", ["", "  "]), "v")
        self.assertEqual(filters, [])

    def test_aplica_depois_da_composicao_nao_dentro_da_camada(self):
        """O rotulo de entrada de cada cadeia e o de saida da anterior:
        prova que os efeitos agem sobre o RESULTADO, empilhados."""
        filters: list = []
        saida = apply_adjustment_layers(filters, "vstack", ["eq=brightness=0.2", "boxblur=2"])
        self.assertEqual(saida, "vadj1")
        self.assertEqual(
            filters,
            [
                "[vstack]eq=brightness=0.2[vadj0]",
                "[vadj0]boxblur=2[vadj1]",
            ],
        )


def test_faixa_de_ajuste_e_criada_com_o_tipo_certo(suite):
    s, pid = suite
    tid = _cria_ajuste(s, pid)
    faixa = _adjustment(s, pid)
    assert faixa is not None
    assert faixa["kind"] == "adjustment"
    assert faixa["name"].startswith("ADJ")
    # Nao e faixa de video nem de audio: nao entra na pilha de camadas.
    assert faixa["trackId"] == tid


def test_efeitos_da_faixa_persistem_com_id_e_enabled(suite):
    s, pid = suite
    tid = _cria_ajuste(s, pid)
    s.patch_track(
        pid,
        tid,
        TrackPatch(
            expectedRevision=_rev(s, pid),
            effects=[
                {"type": "brightness", "value": 0.25, "id": "e1"},
                {"type": "blur", "value": 2.0, "id": "e2", "enabled": False},
            ],
        ),
    )
    efeitos = _adjustment(s, pid)["effects"]
    assert [e["type"] for e in efeitos] == ["brightness", "blur"]
    assert efeitos[0]["id"] == "e1"
    assert efeitos[1].get("enabled") is False


def test_efeito_desabilitado_nao_entra_no_filtro(suite):
    s, pid = suite
    tid = _cria_ajuste(s, pid)
    s.patch_track(
        pid,
        tid,
        TrackPatch(
            expectedRevision=_rev(s, pid),
            effects=[{"type": "blur", "value": 3.0, "id": "x", "enabled": False}],
        ),
    )
    assert effects_filter(_adjustment(s, pid)["effects"]) == ""


def test_efeito_habilitado_entra_no_filtro(suite):
    s, pid = suite
    tid = _cria_ajuste(s, pid)
    s.patch_track(
        pid,
        tid,
        TrackPatch(
            expectedRevision=_rev(s, pid),
            effects=[{"type": "brightness", "value": 0.3}],
        ),
    )
    cadeia = effects_filter(_adjustment(s, pid)["effects"])
    assert "brightness" in cadeia


@unittest.skipIf(shutil.which("ffmpeg") is None, "ffmpeg ausente")
def test_ffmpeg_aceita_a_cadeia_da_adjustment(suite):
    """A cadeia produzida pela faixa de ajuste roda no binario de verdade."""
    s, pid = suite
    tid = _cria_ajuste(s, pid)
    s.patch_track(
        pid,
        tid,
        TrackPatch(
            expectedRevision=_rev(s, pid),
            effects=[
                {"type": "brightness", "value": 0.2},
                {"type": "saturation", "value": 1.4},
                {"type": "blur", "value": 1.5},
                {"type": "vignette", "value": 0.5},
            ],
        ),
    )
    cadeia = effects_filter(_adjustment(s, pid)["effects"])
    assert cadeia
    filters: list = []
    saida = apply_adjustment_layers(filters, "0:v", [cadeia])
    fc = ";".join(filters)
    proc = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-v", "error",
            "-f", "lavfi", "-i", "color=c=gray:s=64x64:r=10:d=1",
            "-filter_complex", fc, "-map", f"[{saida}]", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr[-800:]


def test_projeto_antigo_sem_adjustment_segue_valido(suite):
    """Retrocompativel: nenhuma faixa de ajuste = grafo sem filtro extra."""
    s, pid = suite
    assert _adjustment(s, pid) is None
    # `normalize_effects(None)` -> {} (nunca levanta), e cadeia vazia e ignorada.
    assert effects_filter(normalize_effects(None)) == ""
    assert apply_adjustment_layers([], "v", [""]) == "v"


def _midia_falsa(suite, pid, apelido="clipadj1"):
    """Injeta um asset de video sem arquivo real (o grafo so precisa existir)."""
    project_dir = Path(suite.projects_root) / pid
    media = project_dir / "media"
    media.mkdir(parents=True, exist_ok=True)
    (media / f"{apelido}.mp4").write_bytes(b"PVS" * 32)
    caminho = project_dir / "project.json"
    projeto = json.loads(caminho.read_text(encoding="utf-8"))
    projeto.setdefault("assets", []).append(
        {
            "assetId": apelido,
            "kind": "video",
            "duration": 2.0,
            "name": f"{apelido}.mp4",
            "relativePath": f"media/{apelido}.mp4",
            "hasAudio": True,
        }
    )
    caminho.write_text(json.dumps(projeto), encoding="utf-8")
    return apelido


def test_grafo_do_projeto_aplica_a_ajuste_depois_da_composicao(suite):
    """Integracao: o grafo REAL do projeto (`_render_command`) tem de aplicar
    os efeitos da adjustment DEPOIS de empilhar as faixas de video -- se
    aplicar antes, o efeito age sobre a camada vazia e nao aparece.
    """
    from editor_suite import ClipCreate  # noqa: E402

    s, pid = suite
    asset = _midia_falsa(s, pid)
    # DUAS faixas de video: so assim o grafo composita (overlay) de verdade,
    # que e o caso em que aplicar o efeito antes da composicao erraria.
    s.add_track(pid, TrackCreate(expectedRevision=_rev(s, pid), kind="video"))
    s.add_clip(pid, ClipCreate(
        expectedRevision=_rev(s, pid), track="video",
        assetId=asset, timelineStart=0.0, duration=2.0,
    ))
    s.add_clip(pid, ClipCreate(
        expectedRevision=_rev(s, pid), track="video", trackId="video:2",
        assetId=asset, timelineStart=0.0, duration=2.0,
    ))
    tid = _cria_ajuste(s, pid)
    s.patch_track(pid, tid, TrackPatch(
        expectedRevision=_rev(s, pid),
        effects=[{"type": "brightness", "value": 0.3}],
    ))

    cmd, _dur = s._render_command(
        s.get_project(pid), Path(s.projects_root) / pid / "out.mp4",
        profile="balanced", encoder="cpu",
        work_dir=Path(s.projects_root) / pid,
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "brightness" in fc
    # O efeito vem DEPOIS do ultimo overlay da pilha de faixas: se viesse
    # antes, estaria agindo sobre uma camada que nao tem midia.
    assert fc.index("brightness") > fc.rindex("overlay")
