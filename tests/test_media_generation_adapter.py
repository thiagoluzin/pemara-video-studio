"""P396: adaptador opcional, capacidades declaradas e importação sem clipe vazio."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from media_generation_adapter import (
    CAPABILITIES,
    GenerationRequest,
    MediaGenerationAdapter,
)
from providers import CATALOG


def new_request(tmp_path, capability="voiceGeneration"):
    return GenerationRequest(capability=capability, prompt="gerar algo",
                             output_path=tmp_path / "out" / "media.bin")


def test_disabled_by_default_never_offers_or_generates(tmp_path):
    adapter = MediaGenerationAdapter()
    assert all(not value for value in adapter.capabilities().values())
    assert adapter.availability()["state"] == "disabled"
    assert adapter.availability()["offered"] == []
    called = []
    result = adapter.generate(new_request(tmp_path),
                              producer=lambda path, cancelled: called.append(path))
    assert result.state == "disabled" and not result.ok
    assert called == [] and not (tmp_path / "out").exists()


def test_capabilities_come_from_provider_and_are_never_inferred(tmp_path):
    adapter = MediaGenerationAdapter.from_provider("dsh", enabled=True)
    caps = adapter.capabilities()
    assert caps["voiceGeneration"] is True
    assert caps["imageGeneration"] is False and caps["videoGeneration"] is False
    assert adapter.availability(reachable=True)["state"] == "available"
    assert adapter.availability(reachable=False)["state"] == "unavailable"
    assert adapter.availability()["state"] == "unknown"
    unknown = MediaGenerationAdapter.from_provider("custom", enabled=True)
    assert unknown.availability(reachable=True)["state"] == "unsupported"
    assert set(CAPABILITIES) == set(unknown.capabilities())
    assert CATALOG["custom"].voiceGeneration is False


def test_generation_publishes_real_file_with_provenance(tmp_path):
    adapter = MediaGenerationAdapter.from_provider("dsh", enabled=True)

    def producer(path, cancelled):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"RIFFfake-but-real-bytes")

    result = adapter.generate(new_request(tmp_path), producer=producer)
    assert result.ok and result.state == "published"
    assert result.bytes == len(b"RIFFfake-but-real-bytes")
    assert len(result.sha256) == 64
    assert Path(result.path).is_file()
    assert result.as_dict()["source"] == "dsh"


def test_failure_and_cancellation_never_publish_partial_media(tmp_path):
    adapter = MediaGenerationAdapter.from_provider("dsh", enabled=True)
    request = new_request(tmp_path)

    def failing(path, cancelled):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"partial")
        raise RuntimeError("provedor falhou")

    failed = adapter.generate(request, producer=failing)
    assert not failed.ok and failed.state == "failed"
    assert not request.output_path.exists()

    event = threading.Event()
    event.set()
    cancelled = adapter.generate(request, producer=failing, cancel_event=event.is_set)
    assert cancelled.cancelled and cancelled.state == "cancelled"
    assert not request.output_path.exists()


def test_empty_file_is_not_imported(tmp_path):
    adapter = MediaGenerationAdapter.from_provider("dsh", enabled=True)
    request = new_request(tmp_path)
    path = request.output_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    result = adapter.publish(request, path)
    assert not result.ok and result.state == "no_media"


def test_unsupported_capability_and_empty_prompt_are_refused(tmp_path):
    adapter = MediaGenerationAdapter.from_provider("dsh", enabled=True)
    image = adapter.generate(new_request(tmp_path, "imageGeneration"),
                             producer=lambda path, cancelled: pytest.fail("nao deve ser chamado"))
    assert not image.ok and image.state == "unsupported"
    empty = new_request(tmp_path)
    empty.prompt = "   "
    assert adapter.generate(empty, producer=lambda path, cancelled: pytest.fail()) .state == "invalid_request"


def _write_wav(path: Path, *, duration_s: float = 0.25, rate: int = 16000) -> None:
    import math
    import struct
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    total = int(duration_s * rate)
    samples = bytearray()
    for n in range(total):
        val = int(12000 * math.sin(2.0 * math.pi * 440.0 * n / rate))
        samples.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(samples))


def test_import_into_project_creates_real_asset_and_never_creates_clip_on_failure(tmp_path):
    from app.bootstrap import create_suite, shutdown_suite
    from editor_suite import ProjectCreate

    suite = create_suite(tmp_path / "suite")
    try:
        project = suite.create_project(ProjectCreate(name="P396 Import"))
        pid = project["projectId"]
        adapter = MediaGenerationAdapter.from_provider("dsh", enabled=True)

        bad_req = GenerationRequest(
            capability="voiceGeneration",
            prompt="falha",
            output_path=tmp_path / "gen" / "fail.wav",
        )
        failed = adapter.import_into_project(
            suite, pid, bad_req,
            producer=lambda path, _c: path.write_bytes(b"corrupt-non-wav-bytes"),
        )
        assert not failed.ok and failed.state == "import_failed"
        assert suite.get_project(pid)["assets"] == []
        assert suite.get_project(pid)["clips"] == []

        event = threading.Event()
        event.set()
        cancel_req = GenerationRequest(
            capability="voiceGeneration",
            prompt="cancelado",
            output_path=tmp_path / "gen" / "cancel.wav",
        )
        cancelled = adapter.import_into_project(
            suite, pid, cancel_req,
            producer=lambda path, _c: _write_wav(path),
            cancel_event=event.is_set,
        )
        assert cancelled.cancelled and not cancel_req.output_path.exists()
        assert suite.get_project(pid)["assets"] == []

        ok_req = GenerationRequest(
            capability="voiceGeneration",
            prompt="voz valida",
            output_path=tmp_path / "gen" / "ok.wav",
        )
        published = adapter.import_into_project(
            suite, pid, ok_req,
            producer=lambda path, _c: _write_wav(path),
        )
        assert published.ok and published.state == "published"
        assert published.asset_id
        loaded = suite.get_project(pid)
        assert len(loaded["assets"]) == 1
        assert loaded["assets"][0]["assetId"] == published.asset_id
        assert loaded["assets"][0]["kind"] == "audio"
        assert loaded["clips"] == []
    finally:
        shutdown_suite(suite)
