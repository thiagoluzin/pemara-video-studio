"""F12.03, P127 e P129: estado de indexacao, origem, incerteza e avaliacao em corpus rotulado."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "backend"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import ProjectCreate  # noqa: E402
from editor_core.content_index import (  # noqa: E402
    enrich_content_row,
    fingerprint,
    uncertainty_metadata,
)
from editor_core.content_search_eval import (  # noqa: E402
    evaluate_retrieval_corpus,
    evaluate_sound_events,
)
from tests.test_commands_desktop import stage as stage  # noqa: E402, F401
from tests.test_transcript_review_delivery import wait  # noqa: E402


def _add_dummy_asset(suite, pid: str, name: str, content: bytes, *, duration: float = 40.0) -> dict:
    folder = suite._project_dir(pid)
    (folder / "media").mkdir(parents=True, exist_ok=True)
    media_path = folder / "media" / name
    media_path.write_bytes(content)
    project = suite.get_project(pid)
    aid = f"{len(project['assets']) + 1:032x}"
    asset = {
        "assetId": aid,
        "name": name,
        "kind": "video",
        "relativePath": f"media/{name}",
        "duration": duration,
        "hasAudio": True,
    }
    project["assets"].append(asset)
    (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")
    return asset


def _write_index(suite, pid: str, asset: dict, rows: list[dict], *, complete: bool = True) -> None:
    source, _ = suite.asset_path(pid, asset["assetId"])
    payload = {
        "key": {
            "source": fingerprint(source, asset),
            "settings": {"audioStream": 0, "visionModel": "gemma4-balanced:12b"},
            "schema": 1,
        },
        "assetId": asset["assetId"],
        "complete": complete,
        "rows": rows,
        "completedChunks": 1 if complete else 0,
        "centroids": [],
    }
    suite._index_path(pid, asset["assetId"]).write_text(json.dumps(payload), encoding="utf-8")


def _build_multimodal_corpus(suite, pid: str) -> tuple[dict, dict, dict]:
    entrevista = _add_dummy_asset(suite, pid, "entrevista.mp4", b"ENTREVISTA_V1", duration=60.0)
    rua = _add_dummy_asset(suite, pid, "rua.mp4", b"RUA_V1", duration=60.0)
    estudio = _add_dummy_asset(suite, pid, "estudio.mp4", b"ESTUDIO_V1", duration=60.0)

    _write_index(
        suite,
        pid,
        entrevista,
        [
            {
                "id": "e_speech_1",
                "kind": "speech",
                "start": 4.0,
                "end": 10.0,
                "text": "Bem-vindos ao documentário sobre economia circular.",
                "confidence": 0.94,
                "words": [
                    {"text": "economia", "start": 7.2, "end": 7.8},
                    {"text": "circular.", "start": 7.9, "end": 8.6},
                ],
            },
            {
                "id": "e_speech_2",
                "kind": "speech",
                "start": 20.0,
                "end": 28.0,
                "text": "Amanhã vamos gravar o episódio final no auditório.",
                "confidence": 0.89,
                "words": [{"text": "auditório.", "start": 26.0, "end": 27.1}],
            },
            {
                "id": "e_scene_1",
                "kind": "scene",
                "start": 10.0,
                "end": 18.0,
                "text": "Apresentadora sentada em poltrona azul com microfone lapela.",
                "engine": "gemma4-balanced:12b",
                "feature": [0.2, 0.4, 0.8],
                "hash": "1010" * 16,
            },
            {
                "id": "e_ocr_1",
                "kind": "ocr",
                "start": 12.0,
                "end": 16.0,
                "text": "CAPITULO 03 - RECICLAGEM",
                "engine": "Windows.Media.Ocr",
            },
            {
                "id": "e_speaker_1",
                "kind": "speaker",
                "start": 4.0,
                "end": 10.0,
                "text": "Dra. Helena",
                "confidence": 0.86,
            },
        ],
    )
    _write_index(
        suite,
        pid,
        rua,
        [
            {
                "id": "r_sound_siren",
                "kind": "sound",
                "start": 5.0,
                "end": 15.0,
                "text": "Siren; Emergency vehicle sirene",
                "confidence": 0.84,
                "labels": [
                    {"text": "Siren", "score": 0.84},
                    {"text": "Emergency vehicle", "score": 0.61},
                    {"text": "Car horn", "score": 0.25},
                ],
            },
            {
                "id": "r_sound_rain",
                "kind": "sound",
                "start": 20.0,
                "end": 30.0,
                "text": "Rain; Water chuva água",
                "confidence": 0.56,
                "labels": [
                    {"text": "Rain", "score": 0.56},
                    {"text": "Water", "score": 0.42},
                    {"text": "Wind", "score": 0.31},
                ],
            },
            {
                "id": "r_sound_dog_low",
                "kind": "sound",
                "start": 35.0,
                "end": 42.0,
                "text": "Dog; Bark cachorro latido",
                "confidence": 0.31,
                "labels": [
                    {"text": "Dog", "score": 0.31},
                    {"text": "Speech", "score": 0.28},
                    {"text": "Wind", "score": 0.19},
                ],
            },
            {
                "id": "r_sound_vehicle",
                "kind": "sound",
                "start": 44.0,
                "end": 52.0,
                "text": "Vehicle; Engine veículo carro motor",
                "confidence": 0.78,
                "labels": [
                    {"text": "Vehicle", "score": 0.78},
                    {"text": "Engine", "score": 0.53},
                ],
            },
            {
                "id": "r_scene_1",
                "kind": "scene",
                "start": 22.0,
                "end": 30.0,
                "text": "Cruzamento molhado com semáforo refletido no asfalto.",
                "engine": "gemma4-balanced:12b",
                "feature": [0.1, 0.3, 0.5],
                "hash": "1100" * 16,
            },
        ],
    )
    _write_index(
        suite,
        pid,
        estudio,
        [
            {
                "id": "s_sound_music",
                "kind": "sound",
                "start": 2.0,
                "end": 12.0,
                "text": "Music música instrumental",
                "confidence": 0.91,
                "labels": [
                    {"text": "Music", "score": 0.91},
                    {"text": "Guitar", "score": 0.68},
                ],
            },
            {
                "id": "s_sound_applause",
                "kind": "sound",
                "start": 16.0,
                "end": 22.0,
                "text": "Applause aplausos palmas",
                "confidence": 0.62,
                "labels": [
                    {"text": "Applause", "score": 0.62},
                    {"text": "Cheering", "score": 0.44},
                ],
            },
            {
                "id": "s_sound_laughter_low",
                "kind": "sound",
                "start": 28.0,
                "end": 34.0,
                "text": "Laughter risada riso",
                "confidence": 0.36,
                "labels": [
                    {"text": "Laughter", "score": 0.36},
                    {"text": "Speech", "score": 0.34},
                ],
            },
            {
                "id": "s_sound_speech",
                "kind": "sound",
                "start": 38.0,
                "end": 46.0,
                "text": "Speech fala voz conversa",
                "confidence": 0.88,
                "labels": [
                    {"text": "Speech", "score": 0.88},
                    {"text": "Narration", "score": 0.52},
                ],
            },
            {
                "id": "s_ocr_1",
                "kind": "ocr",
                "start": 10.0,
                "end": 14.0,
                "text": "CREDITOS FINAIS PEMARA",
                "engine": "Windows.Media.Ocr",
            },
            {
                "id": "s_scene_1",
                "kind": "scene",
                "start": 11.0,
                "end": 17.0,
                "text": "Apresentadora em estúdio com fundo roxo iluminado.",
                "engine": "gemma4-balanced:12b",
                "feature": [0.22, 0.38, 0.78],
                "hash": "1010" * 16,
            },
        ],
    )
    return entrevista, rua, estudio


def test_content_index_status_lifecycle_and_stale_detection(tmp_path):
    suite = create_suite(tmp_path / "suite")
    try:
        pid = suite.create_project(ProjectCreate(name="Status", width=320, height=240, fps=24))["projectId"]
        empty = suite.content_index_status(pid)
        assert empty["state"] == "empty"
        assert empty["totalAssets"] == 0

        a1 = _add_dummy_asset(suite, pid, "um.mp4", b"A1")
        a2 = _add_dummy_asset(suite, pid, "dois.mp4", b"A2")
        unindexed = suite.content_index_status(pid)
        assert unindexed["state"] == "unindexed"
        assert unindexed["unindexedAssets"] == 2

        pending_path = suite._index_path(pid, a1["assetId"], "pending.json")
        pending_path.write_text(json.dumps({"complete": False, "rows": []}), encoding="utf-8")
        partial_pending = suite.content_index_status(pid)
        assert partial_pending["state"] == "partial"
        assert partial_pending["pendingAssets"] == 1
        assert partial_pending["unindexedAssets"] == 1

        _write_index(suite, pid, a1, [{"id": "r1", "kind": "speech", "start": 0.0, "end": 2.0, "text": "ola"}])
        _write_index(suite, pid, a2, [{"id": "r2", "kind": "ocr", "start": 1.0, "end": 3.0, "text": "FIM"}])
        ready = suite.content_index_status(pid)
        assert ready["state"] == "ready"
        assert ready["indexedAssets"] == 2
        assert ready["totalRows"] == 2
        assert ready["modalities"] == ["ocr", "speech"]
        assert "2/2" in ready["summary"]

        # Alterar bytes da midia torna o indice desatualizado (stale).
        src1, _ = suite.asset_path(pid, a1["assetId"])
        src1.write_bytes(b"A1_MODIFICADO_PARA_TESTE")
        stale = suite.content_index_status(pid)
        assert stale["state"] == "partial"
        assert stale["staleAssets"] == 1
        assert stale["indexedAssets"] == 1
        assert "desatualizada" in stale["summary"]
    finally:
        shutdown_suite(suite)


def test_result_origin_and_uncertainty_enrichment_rules():
    assert uncertainty_metadata({"kind": "ocr", "text": "SEM SCORE"}) == {}
    assert uncertainty_metadata({"kind": "sound", "confidence": True}) == {}

    high = enrich_content_row({
        "kind": "sound",
        "confidence": 0.84,
        "labels": [{"text": "Siren", "score": 0.84}, {"text": "Horn", "score": 0.25}],
    })
    assert high["originKind"] == "sound"
    assert "Som" in high["origin"]
    assert high["uncertainty"] == 0.16
    assert high["uncertaintyLevel"] == "baixa"
    assert "84%" in high["uncertaintyLabel"]
    assert high["alternatives"] == ["Horn (25%)"]

    low = enrich_content_row(
        {"kind": "scene", "engine": "gemma4-balanced:12b", "confidence": 0.31},
        match="semantica",
    )
    assert "gemma4-balanced:12b" in low["origin"]
    assert "paráfrase" in low["origin"]
    assert low["uncertaintyLevel"] == "alta"


def test_f12_03_p127_labeled_retrieval_corpus_accuracy(tmp_path, monkeypatch):
    suite = create_suite(tmp_path / "suite")
    try:
        pid = suite.create_project(ProjectCreate(name="Corpus", width=320, height=240, fps=24))["projectId"]
        entrevista, rua, estudio = _build_multimodal_corpus(suite, pid)

        synonym_map = {
            "sustentabilidade": ["economia", "circular", "reciclagem"],
            "encerramento": ["final", "auditorio", "creditos"],
        }
        monkeypatch.setattr(
            suite,
            "_semantic_terms",
            lambda _m, q, limite=12: next(
                (v for k, v in synonym_map.items() if k in q.lower()),
                [],
            ),
        )

        corpus_queries = [
            {"query": "economia", "kind": "speech", "expected": [{"assetId": entrevista["assetId"], "kind": "speech", "start": 7.2, "end": 10.0}]},
            {"query": "auditório", "kind": "speech", "expected": [{"assetId": entrevista["assetId"], "kind": "speech", "start": 26.0, "end": 28.0}]},
            {"query": "poltrona azul", "kind": "scene", "expected": [{"assetId": entrevista["assetId"], "kind": "scene", "start": 10.0, "end": 18.0}]},
            {"query": "RECICLAGEM", "kind": "ocr", "expected": [{"assetId": entrevista["assetId"], "kind": "ocr", "start": 12.0, "end": 16.0}]},
            {"query": "Helena", "kind": "speaker", "expected": [{"assetId": entrevista["assetId"], "kind": "speaker", "start": 4.0, "end": 10.0}]},
            {"query": "semáforo asfalto", "kind": "scene", "expected": [{"assetId": rua["assetId"], "kind": "scene", "start": 22.0, "end": 30.0}]},
            {"query": "sirene", "kind": "sound", "expected": [{"assetId": rua["assetId"], "kind": "sound", "start": 5.0, "end": 15.0}]},
            {"query": "CREDITOS", "kind": "ocr", "expected": [{"assetId": estudio["assetId"], "kind": "ocr", "start": 10.0, "end": 14.0}]},
            {"query": "sustentabilidade", "kind": "speech", "semantic": True, "expected": [{"assetId": entrevista["assetId"], "kind": "speech", "start": 4.0, "end": 10.0}]},
            {"query": "encerramento", "kind": "ocr", "semantic": True, "expected": [{"assetId": estudio["assetId"], "kind": "ocr", "start": 10.0, "end": 14.0}]},
            # Negativas fora do corpus
            {"query": "dinossauro submarino", "kind": "all", "expected": []},
            {"query": "helicóptero espacial", "kind": "scene", "expected": []},
        ]

        report = evaluate_retrieval_corpus(
            lambda q, knd, sem, lim: suite.content_search(pid, q, kind=knd, limit=lim, semantic=sem),
            corpus_queries,
            k=5,
            tolerance_s=2.0,
        )
        assert report["hitAt1"] >= 0.90, report
        assert report["hitAtK"] == 1.0, report
        assert report["mrr"] >= 0.95, report
        assert report["assetAccuracy"] == 1.0, report
        assert report["timeAccuracy"] == 1.0, report
        assert report["originExposedRate"] == 1.0, report
        assert report["falsePositiveRate"] == 0.0, report

        sim = suite.similar_content(pid, entrevista["assetId"], 11.0)
        assert sim and sim[0]["assetId"] == estudio["assetId"]
        assert "Cena" in sim[0]["origin"]
    finally:
        shutdown_suite(suite)


def test_p129_sound_event_corpus_and_uncertainty_calibration(tmp_path):
    suite = create_suite(tmp_path / "suite")
    try:
        pid = suite.create_project(ProjectCreate(name="SoundEval", width=320, height=240, fps=24))["projectId"]
        _, rua, estudio = _build_multimodal_corpus(suite, pid)

        sound_queries = [
            {"query": "sirene", "expected": [{"assetId": rua["assetId"], "start": 5.0, "end": 15.0}]},
            {"query": "chuva", "expected": [{"assetId": rua["assetId"], "start": 20.0, "end": 30.0}]},
            {"query": "latido", "expected": [{"assetId": rua["assetId"], "start": 35.0, "end": 42.0}]},
            {"query": "carro", "expected": [{"assetId": rua["assetId"], "start": 44.0, "end": 52.0}]},
            {"query": "música", "expected": [{"assetId": estudio["assetId"], "start": 2.0, "end": 12.0}]},
            {"query": "aplausos", "expected": [{"assetId": estudio["assetId"], "start": 16.0, "end": 22.0}]},
            {"query": "risada", "expected": [{"assetId": estudio["assetId"], "start": 28.0, "end": 34.0}]},
            {"query": "fala", "expected": [{"assetId": estudio["assetId"], "start": 38.0, "end": 46.0}]},
            {"query": "trovão", "expected": []},
        ]
        metrics = evaluate_sound_events(
            lambda q, knd, sem, lim: suite.content_search(pid, q, kind=knd, limit=lim, semantic=sem),
            sound_queries,
            k=5,
            tolerance_s=2.0,
            low_confidence_threshold=0.5,
        )
        assert metrics["precision"] >= 0.85, metrics
        assert metrics["recall"] == 1.0, metrics
        assert metrics["f1"] >= 0.90, metrics
        assert metrics["uncertaintyExposedRate"] == 1.0, metrics
        assert metrics["lowConfidenceCount"] == 2, metrics
        assert metrics["lowConfidenceFlaggedRate"] == 1.0, metrics
        assert metrics["brierScore"] <= 0.25, metrics
        assert metrics["expectedCalibrationError"] <= 0.35, metrics
    finally:
        shutdown_suite(suite)


def test_content_search_panel_qml_shows_index_status_origin_and_uncertainty(stage):
    suite = stage["suite"]
    pid = suite.create_project(ProjectCreate(name="QMLSearch", width=320, height=240, fps=24))["projectId"]
    _, rua, _ = _build_multimodal_corpus(suite, pid)
    assert stage["projectController"].openProject(pid)
    stage["playerController"].setMuted(True)

    media = stage["mediaController"]
    wait(lambda: not media.tasks.active, 10)
    ctl = media.contentSearch

    def nodes(root):
        todo = [root]
        while todo:
            item = todo.pop()
            yield item
            if hasattr(item, "childItems"):
                todo.extend(item.childItems())

    def named(obj_name: str) -> QObject:
        return next(n for n in nodes(stage["win"].contentItem()) if n.objectName() == obj_name)

    toggle = stage["win"].findChild(QObject, "contentSearchToggle")
    assert toggle is not None
    toggle.clicked.emit()

    status_label = named("contentIndexStatus")
    assert "3/3 mídias indexadas" in status_label.property("text")

    assert ctl.search("sirene", "sound")
    wait(lambda: len(ctl.results) == 1, 5)
    origin_label = named("contentResultOrigin_0")
    alt_label = named("contentResultAlternatives_0")
    origin_text = origin_label.property("text")
    alt_text = alt_label.property("text")
    assert "Som (classificação acústica)" in origin_text
    assert "confiança 84%" in origin_text
    assert "incerteza baixa" in origin_text
    assert "Alternativas: Emergency vehicle (61%), Car horn (25%)" in alt_text

    # Alterar midia deve refletir stale imediatamente no status da UI.
    src, _ = suite.asset_path(pid, rua["assetId"])
    src.write_bytes(b"RUA_MODIFICADA")
    ctl.refreshStatus()
    assert "desatualizada" in status_label.property("text")

    qml_warnings = [w for w in stage["warnings"] if "ContentSearchPanel" in w]
    assert not qml_warnings, qml_warnings
