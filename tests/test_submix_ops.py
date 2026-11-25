"""Testes das operacoes de submixagem na suite (item 60).

Criar, remover, ajustar e rotear buses; a persistencia no projeto; o
roteamento padrao das faixas por tipo; e que o master e protegido.
"""

from __future__ import annotations

import pytest

from app.bootstrap import create_suite, shutdown_suite
from editor_core.common import ProjectCreate, SubmixCreate, SubmixPatch, TrackRouteSubmix
from editor_core.submix import MASTER


def _codigo(exc):
    """O `EditorSuiteError` guarda o codigo em `.code`, mas `str(exc)` e so
    a mensagem. Os testes verificam o codigo, nao a mensagem."""
    return getattr(exc, "code", str(exc))


@pytest.fixture()
def suite_proj(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    p = s.create_project(ProjectCreate(name="submix-ops"))
    yield s, s.get_project(p["projectId"])
    shutdown_suite(s)


def test_o_projeto_nasce_com_os_tres_buses_do_plano(suite_proj):
    _, projeto = suite_proj
    buses = projeto["submixes"]
    ids = [b["id"] for b in buses]
    assert "dialogue" in ids
    assert "music" in ids
    assert "effects" in ids
    assert MASTER in ids


def test_as_faixas_padrao_nascem_rodeadas_por_tipo(suite_proj):
    _, projeto = suite_proj
    for faixa in projeto["tracks"]:
        kind = faixa["kind"]
        submix_id = faixa.get("submixId")
        if kind == "voice":
            assert submix_id == "dialogue"
        elif kind == "music":
            assert submix_id == "music"
        elif kind == "sfx":
            assert submix_id == "effects"
        else:
            assert submix_id == MASTER


def test_criar_um_bus_novo(suite_proj):
    suite, projeto = suite_proj
    result = suite.add_submix(
        projeto["projectId"],
        SubmixCreate(id="ambient", name="Ambient Bus", kind="sfx",
                     expectedRevision=projeto["revision"]),
    )
    buses = result["submixes"]
    assert any(b["id"] == "ambient" for b in buses)


def test_criar_o_master_e_recusado(suite_proj):
    suite, projeto = suite_proj
    with pytest.raises(Exception) as excinfo:
        suite.add_submix(
            projeto["projectId"],
            SubmixCreate(id=MASTER, name="Master", kind="voice",
                         expectedRevision=projeto["revision"]),
        )
    assert _codigo(excinfo.value) == "SUBMIX_EXISTS"


def test_criar_bus_duplicado_e_recusado(suite_proj):
    suite, projeto = suite_proj
    with pytest.raises(Exception) as excinfo:
        suite.add_submix(
            projeto["projectId"],
            SubmixCreate(id="dialogue", name="Dup", kind="voice",
                         expectedRevision=projeto["revision"]),
        )
    assert _codigo(excinfo.value) == "SUBMIX_EXISTS"


def test_ajustar_o_fader_do_bus(suite_proj):
    suite, projeto = suite_proj
    result = suite.patch_submix(
        projeto["projectId"], "dialogue",
        SubmixPatch(volume=0.5, expectedRevision=projeto["revision"]),
    )
    dialogue = next(b for b in result["submixes"] if b["id"] == "dialogue")
    assert dialogue["volume"] == 0.5


def test_ajustar_o_pan_do_bus(suite_proj):
    suite, projeto = suite_proj
    result = suite.patch_submix(
        projeto["projectId"], "music",
        SubmixPatch(pan=-0.5, expectedRevision=projeto["revision"]),
    )
    music = next(b for b in result["submixes"] if b["id"] == "music")
    assert music["pan"] == -0.5


def test_mutar_um_bus(suite_proj):
    suite, projeto = suite_proj
    result = suite.patch_submix(
        projeto["projectId"], "effects",
        SubmixPatch(muted=True, expectedRevision=projeto["revision"]),
    )
    effects = next(b for b in result["submixes"] if b["id"] == "effects")
    assert effects["muted"] is True


def test_solot_um_bus(suite_proj):
    suite, projeto = suite_proj
    result = suite.patch_submix(
        projeto["projectId"], "music",
        SubmixPatch(solo=True, expectedRevision=projeto["revision"]),
    )
    music = next(b for b in result["submixes"] if b["id"] == "music")
    assert music["solo"] is True


def test_o_master_nao_pode_ser_reencaminhado(suite_proj):
    """Mudar o `output` do master e ignorado, nao recusado."""
    suite, projeto = suite_proj
    result = suite.patch_submix(
        projeto["projectId"], MASTER,
        SubmixPatch(output="dialogue", expectedRevision=projeto["revision"]),
    )
    master = next(b for b in result["submixes"] if b["id"] == MASTER)
    assert master["output"] == MASTER


def test_remover_um_bus(suite_proj):
    suite, projeto = suite_proj
    result = suite.remove_submix(
        projeto["projectId"], "effects", projeto["revision"]
    )
    buses = result["submixes"]
    assert not any(b["id"] == "effects" for b in buses)


def test_remover_o_master_e_recusado(suite_proj):
    suite, projeto = suite_proj
    with pytest.raises(Exception) as excinfo:
        suite.remove_submix(
            projeto["projectId"], MASTER, projeto["revision"]
        )
    assert _codigo(excinfo.value) == "SUBMIX_PROTECTED"


def test_remover_um_bus_inexistente_e_recusado(suite_proj):
    suite, projeto = suite_proj
    with pytest.raises(Exception) as excinfo:
        suite.remove_submix(
            projeto["projectId"], "fantasma", projeto["revision"]
        )
    assert _codigo(excinfo.value) == "SUBMIX_NOT_FOUND"


def test_rotear_uma_faixa_para_outro_bus(suite_proj):
    suite, projeto = suite_proj
    voice_track = next(t for t in projeto["tracks"] if t["kind"] == "voice")
    result = suite.route_track_submix(
        projeto["projectId"],
        TrackRouteSubmix(
            trackId=voice_track["trackId"],
            submixId="music",
            expectedRevision=projeto["revision"],
        ),
    )
    voice_atualizado = next(
        t for t in result["tracks"] if t["trackId"] == voice_track["trackId"]
    )
    assert voice_atualizado["submixId"] == "music"


def test_rotear_para_um_bus_inexistente_e_recusado(suite_proj):
    suite, projeto = suite_proj
    voice_track = next(t for t in projeto["tracks"] if t["kind"] == "voice")
    with pytest.raises(Exception) as excinfo:
        suite.route_track_submix(
            projeto["projectId"],
            TrackRouteSubmix(
                trackId=voice_track["trackId"],
                submixId="fantasma",
                expectedRevision=projeto["revision"],
            ),
        )
    assert _codigo(excinfo.value) == "SUBMIX_NOT_FOUND"


def test_remover_um_bus_reencaminha_quem_apontava_para_ele(suite_proj):
    """Apos remover o `effects`, a faixa sfx ainda tem `submixId="effects"`
    guardado (a intencao), mas o bus nao existe mais. O `submix_do_track`
    resolve para o master -- e isso e o que chega ao render."""
    from editor_core.submix import submix_do_track
    suite, projeto = suite_proj
    result = suite.remove_submix(
        projeto["projectId"], "effects", projeto["revision"]
    )
    sfx_track = next(t for t in result["tracks"] if t["kind"] == "sfx")
    # O `submixId` guardado ainda diz "effects" (a intencao), mas o bus
    # foi removido, entao o roteamento cai no master.
    bus_resolvido = submix_do_track(sfx_track, result["submixes"])
    assert bus_resolvido == MASTER


def test_a_revisao_sobe_ao_criar_um_bus(suite_proj):
    suite, projeto = suite_proj
    result = suite.add_submix(
        projeto["projectId"],
        SubmixCreate(id="aux1", name="Aux 1", kind="voice",
                     expectedRevision=projeto["revision"]),
    )
    assert result["revision"] > projeto["revision"]


def test_a_revisao_sobe_ao_ajustar_um_bus(suite_proj):
    suite, projeto = suite_proj
    result = suite.patch_submix(
        projeto["projectId"], "dialogue",
        SubmixPatch(volume=0.8, expectedRevision=projeto["revision"]),
    )
    assert result["revision"] > projeto["revision"]
