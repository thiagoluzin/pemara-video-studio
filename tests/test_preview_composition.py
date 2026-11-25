"""Reuso íntegro de MP4, fallback e histórico sem executar FFmpeg."""
import hashlib
import json
import os
from types import SimpleNamespace

import pytest

from editor_core.preview_cache import PreviewCanceled, _reuse_composition
from editor_core.render import RenderMixin


def test_desktop_preview_preserves_audio_quality_and_legacy_draft_stays_light():
    assert RenderMixin._encoder_settings("preview", {"resolutionDivisor": 1})["audioKbps"] == 192
    assert RenderMixin._encoder_settings("preview", {"resolutionDivisor": 8})["audioKbps"] == 192
    assert RenderMixin._encoder_settings("preview", {})["audioKbps"] == 128


def setup_cache(tmp_path):
    source = tmp_path / "preview-r1.mp4"
    source.write_bytes(b"cached bytes" * 100)
    cached = {"key": "composition", "size": source.stat().st_size,
              "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    source.with_suffix(".json").write_text(json.dumps({"compositionCache": cached}), encoding="utf-8")
    suite = SimpleNamespace(job_service=SimpleNamespace(is_canceled=lambda _: False),
                            _update_job=lambda *a, **kw: None,
                            _preview_dir=lambda _: tmp_path)
    return suite, source, cached, tmp_path / ".new.partial.mp4"


def test_complete_reuse_links_verified_bytes_and_survives_prune(tmp_path):
    suite, source, cached, output = setup_cache(tmp_path)
    other = tmp_path / "preview-r2.mp4"
    other.write_bytes(b"other composition")
    other.with_suffix(".json").write_text("{}")
    os.utime(source.with_suffix(".json"), ns=(1_000_000_000, 1_000_000_000))
    os.utime(other.with_suffix(".json"), ns=(2_000_000_000, 2_000_000_000))
    assert _reuse_composition(suite, "job", tmp_path, output, "composition") == cached
    assert os.path.samefile(source, output)
    final = tmp_path / "preview-r3.mp4"
    output.replace(final)
    final.with_suffix(".json").write_text(json.dumps({"compositionCache": cached}))
    RenderMixin._prune_previews(suite, "project")
    assert not source.exists()
    assert final.read_bytes() == b"cached bytes" * 100
    assert other.exists()
    # O link mantém o mtime antigo; a publicação da revisão é mais nova.
    os.utime(final, ns=(1_000_000_000, 1_000_000_000))
    assert RenderMixin.preview_state(suite, "project")["filename"] == final.name


@pytest.mark.parametrize("damage", ["same-size", "truncated", "missing", "bad-json", "bad-shape", "wrong-key"])
def test_invalid_composition_falls_back(tmp_path, damage):
    suite, source, _, output = setup_cache(tmp_path)
    if damage == "same-size":
        source.write_bytes(b"x" * source.stat().st_size)
    elif damage == "truncated":
        source.write_bytes(b"x")
    elif damage == "missing":
        source.unlink()
    elif damage == "bad-json":
        source.with_suffix(".json").write_text("{broken")
    elif damage == "bad-shape":
        source.with_suffix(".json").write_text("[]")
    key = "another" if damage == "wrong-key" else "composition"
    assert _reuse_composition(suite, "job", tmp_path, output, key) is None
    assert not output.exists()


def test_copy_fallback_when_hard_links_unavailable(tmp_path, monkeypatch):
    suite, source, cached, output = setup_cache(tmp_path)
    def unsupported(*args):
        raise OSError("hard links unavailable")
    monkeypatch.setattr(os, "link", unsupported)
    assert _reuse_composition(suite, "job", tmp_path, output, "composition") == cached
    assert source.read_bytes() == output.read_bytes()
    assert not os.path.samefile(source, output)


def test_repeated_revision_does_not_evict_other_composition(tmp_path):
    suite, source, cached, output = setup_cache(tmp_path)
    older = tmp_path / "preview-r0.mp4"
    older.write_bytes(b"other")
    older.with_suffix(".json").write_text("{}")
    os.utime(older.with_suffix(".json"), ns=(1_000_000_000, 1_000_000_000))
    for number in range(2, 5):
        assert _reuse_composition(suite, "job", tmp_path, output, "composition")
        final = tmp_path / f"preview-r{number}.mp4"
        output.replace(final)
        final.with_suffix(".json").write_text(json.dumps({"compositionCache": cached}))
        RenderMixin._prune_previews(suite, "project")
        assert older.exists()
        assert final.exists()
        assert len(list(tmp_path.glob("preview-r*.mp4"))) == 2


def test_cancellation_during_integrity_check_does_not_publish(tmp_path):
    suite, source, _, output = setup_cache(tmp_path)
    checks = []
    def canceled(_):
        checks.append(True)
        return len(checks) >= 2
    suite.job_service.is_canceled = canceled
    with pytest.raises(PreviewCanceled):
        _reuse_composition(suite, "job", tmp_path, output, "composition")
    assert source.exists()
    assert not output.exists()


def test_changed_during_digest_falls_back(tmp_path, monkeypatch):
    suite, source, cached, output = setup_cache(tmp_path)
    def change(*args):
        source.write_bytes(b"changed")
        return cached["sha256"]
    monkeypatch.setattr("editor_core.preview_cache._checked_digest", change)
    assert _reuse_composition(suite, "job", tmp_path, output, "composition") is None
    assert not output.exists()
