"""Diagnostico de contrato dos comandos temporais vinculados (roteiro U01/U02).

A leitura de codigo levantou o risco; este modulo **reproduz** antes de
classificar. Ele NAO e um gate aprovado: e a linha de base negativa, com os
bytes e as relacoes conservados em `record_property`.

Risco sob teste: `roll_clip`, `slide_clip`, `extend_clip` e `rate_stretch` nao
resolvem a relacao A/V nem chamam `_recusa_travado`, ao contrario de
`slip_clip` (reparado) e de `join_clips`.

Cenarios por comando:
  unlocked      controle positivo: clipe legado destravado tem de funcionar;
  locked_clip   trava de clipe: tem de recusar SEM alterar bytes;
  locked_track  trava de faixa concreta: idem;
  linked        membro de par A/V: nao pode deixar o projeto inconsistente.
"""
import hashlib
import json

import pytest

from editor_core.av_links import validate_project
from editor_core.common import (
    ClipCreate,
    ClipExtend,
    ClipJoin,
    ClipPatch,
    ClipRateStretch,
    ClipRoll,
    ClipSlide,
    EditorSuiteError,
    SourceAVAssembly,
    TrackPatch,
)
from tests.test_generated_proxy_audio import bilingual as shared_bilingual

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg

SOURCE_START = 0.3
SOURCE_END = 1.5
OUT = SOURCE_END - SOURCE_START  # 1.2 s


def _ids(suite, pid):
    return {c["clipId"] for c in suite.get_project(pid)["clips"]}


def _add(suite, pid, asset, track, timeline_start, source_start=SOURCE_START,
         source_end=SOURCE_END):
    before = _ids(suite, pid)
    project = suite.add_clip(pid, ClipCreate(
        expectedRevision=suite.get_project(pid)["revision"], track=track,
        assetId=asset["assetId"], sourceStart=source_start, sourceEnd=source_end,
        timelineStart=timeline_start))
    new = [c for c in project["clips"] if c["clipId"] not in before]
    assert len(new) == 1, "add_clip nao devolveu exatamente um clipe novo"
    return new[0]


def _link(suite, pid, asset, at=0.0, source_start=SOURCE_START, source_end=SOURCE_END):
    before = _ids(suite, pid)
    project = suite.assemble_source_av(pid, SourceAVAssembly(
        expectedRevision=suite.get_project(pid)["revision"], assetId=asset["assetId"],
        audioTrackId="voice", audioStream=1, sourceStart=source_start,
        sourceEnd=source_end, atSeconds=at))
    new = [c for c in project["clips"] if c["clipId"] not in before]
    assert len(new) == 2, "assemble_source_av nao devolveu um par"
    return new


def build(suite, pid, asset, command, linked):
    """Monta o cenario minimo e devolve (alvo, acao)."""
    if command == "roll":
        if linked:
            pair = _link(suite, pid, asset)
            alvo = next(c for c in pair if c["avLinkRole"] == "video")
            _add(suite, pid, asset, "video", OUT)
        else:
            alvo = _add(suite, pid, asset, "video", 0.0)
            _add(suite, pid, asset, "video", OUT)
        return alvo, lambda rev: suite.roll_clip(
            pid, alvo["clipId"], ClipRoll(expectedRevision=rev, delta=0.2))
    if command == "slide":
        if linked:
            _add(suite, pid, asset, "video", 0.0)
            pair = _link(suite, pid, asset, at=OUT)
            alvo = next(c for c in pair if c["avLinkRole"] == "video")
            _add(suite, pid, asset, "video", 2 * OUT)
        else:
            _add(suite, pid, asset, "video", 0.0)
            alvo = _add(suite, pid, asset, "video", OUT)
            _add(suite, pid, asset, "video", 2 * OUT)
        return alvo, lambda rev: suite.slide_clip(
            pid, alvo["clipId"], ClipSlide(expectedRevision=rev, delta=0.2))
    if command == "extend":
        if linked:
            pair = _link(suite, pid, asset)
            alvo = next(c for c in pair if c["avLinkRole"] == "video")
        else:
            alvo = _add(suite, pid, asset, "video", 0.0)
        return alvo, lambda rev: suite.extend_clip(
            pid, alvo["clipId"],
            ClipExtend(expectedRevision=rev, toSeconds=OUT + 0.3, edge="end"))
    if command == "rate_stretch":
        if linked:
            pair = _link(suite, pid, asset)
            alvo = next(c for c in pair if c["avLinkRole"] == "video")
        else:
            alvo = _add(suite, pid, asset, "video", 0.0)
        return alvo, lambda rev: suite.rate_stretch(
            pid, alvo["clipId"],
            ClipRateStretch(expectedRevision=rev, targetDuration=OUT * 2))
    raise AssertionError(command)


def observe(suite, pid, action, record_property, scenario, command):
    path = suite._project_path(pid)
    before_bytes = path.read_bytes()
    before = suite.get_project(pid)
    error = None
    try:
        action(before["revision"])
    except EditorSuiteError as exc:
        error = exc.code
    except Exception as exc:  # noqa: BLE001 - o diagnostico registra o que vier
        error = type(exc).__name__
    after = suite.get_project(pid)
    after_bytes = path.read_bytes()
    try:
        validate_project(after)
        validation = "valid"
    except EditorSuiteError as exc:
        validation = exc.code
    observation = {
        "command": command, "scenario": scenario, "error_code": error,
        "bytes_changed": after_bytes != before_bytes,
        "before_sha256": hashlib.sha256(before_bytes).hexdigest(),
        "after_sha256": hashlib.sha256(after_bytes).hexdigest(),
        "before_revision": before["revision"], "after_revision": after["revision"],
        "project_validation": validation,
        "before_clips": before["clips"], "after_clips": after["clips"],
    }
    record_property("linked_command_observation",
                    json.dumps(observation, ensure_ascii=False))
    return before, after, before_bytes, after_bytes, error, validation


@pytest.mark.parametrize("command", ["roll", "slide", "extend", "rate_stretch"])
@pytest.mark.parametrize("scenario", ["unlocked", "locked_clip", "locked_track", "linked"])
def test_temporal_command_lock_and_av_scenarios(
    bilingual, record_property, command, scenario,
):
    suite, pid, asset, _ = bilingual
    linked = scenario == "linked"
    alvo, action = build(suite, pid, asset, command, linked)
    if scenario == "locked_clip":
        suite.patch_clip(pid, alvo["clipId"], ClipPatch(
            expectedRevision=suite.get_project(pid)["revision"], locked=True))
    elif scenario == "locked_track":
        suite.patch_track(pid, alvo["trackId"], TrackPatch(
            expectedRevision=suite.get_project(pid)["revision"], locked=True))

    before, after, before_bytes, after_bytes, error, validation = observe(
        suite, pid, action, record_property, scenario, command)

    # Controle positivo: o cenario tem de ser valido de verdade.
    if scenario == "unlocked":
        assert error is None, (command, error)
        assert after["revision"] == before["revision"] + 1

    # Trava: nenhum comando pode gravar em clipe/faixa travados.
    if scenario in ("locked_clip", "locked_track"):
        expected = "CLIP_LOCKED" if scenario == "locked_clip" else "TRACK_LOCKED"
        assert error == expected, (command, scenario, error)
        assert after_bytes == before_bytes, (command, scenario, "bytes mudaram")

    # Invariante global: nenhuma gravacao pode deixar o projeto inconsistente.
    assert validation == "valid", (command, scenario, validation)
    # E a recusa tem de ser integral: sem erro, grava uma vez; com erro, zero.
    delta = after["revision"] - before["revision"]
    assert delta == (0 if error else 1), (command, scenario, error, delta)


def test_join_two_linked_pairs_keeps_relations_or_refuses(bilingual, record_property):
    suite, pid, asset, _ = bilingual
    first = _link(suite, pid, asset, at=0.0, source_start=0.3, source_end=0.9)
    second = _link(suite, pid, asset, at=0.6, source_start=0.9, source_end=1.5)
    ids = [next(c for c in pair if c["avLinkRole"] == "video")["clipId"]
           for pair in (first, second)]
    path = suite._project_path(pid)
    before_bytes = path.read_bytes()
    before = suite.get_project(pid)
    error = None
    try:
        suite.join_clips(pid, ClipJoin(expectedRevision=before["revision"], clipIds=ids))
    except EditorSuiteError as exc:
        error = exc.code
    after = suite.get_project(pid)
    try:
        validate_project(after)
        validation = "valid"
    except EditorSuiteError as exc:
        validation = exc.code
    record_property("linked_command_observation", json.dumps({
        "command": "join", "scenario": "linked_pairs", "error_code": error,
        "bytes_changed": path.read_bytes() != before_bytes,
        "before_sha256": hashlib.sha256(before_bytes).hexdigest(),
        "after_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "before_revision": before["revision"], "after_revision": after["revision"],
        "project_validation": validation,
        "before_clips": before["clips"], "after_clips": after["clips"],
    }, ensure_ascii=False))
    assert validation == "valid", validation
    if error is None:
        assert all(c.get("avLinkId") for c in after["clips"]), "juncao perdeu vinculos"
    else:
        assert path.read_bytes() == before_bytes, (error, "recusa alterou bytes")
