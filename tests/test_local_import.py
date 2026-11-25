"""Local imports must support large media and fail cleanly on full disks."""
import errno
import threading
import wave
from types import SimpleNamespace

import pytest

from app.bootstrap import create_suite, shutdown_suite
from editor_core import assets
from editor_suite import EditorSuite, EditorSuiteError, ProjectCreate


def test_local_import_exceeds_upload_limit_with_real_media(tmp_path):
    source = tmp_path / "large.wav"
    with wave.open(str(source), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\0" * (48000 * 4 * 8))
    suite = EditorSuite(tmp_path / "suite", max_upload_bytes=1024**2)
    try:
        pid = suite.create_project(ProjectCreate(name="Large local file"))["projectId"]
        assert source.stat().st_size > suite.max_upload_bytes
        imported = suite.add_local_file(pid, source)
        copied = suite.asset_path(pid, imported["assetId"])[0]
        assert imported["size"] == source.stat().st_size
        assert imported["duration"] == pytest.approx(8, abs=.05)
        assert copied.read_bytes() == source.read_bytes()
    finally:
        suite.shutdown()


def test_default_import_limit_supports_60_gib(tmp_path):
    suite = EditorSuite(tmp_path / "suite")
    try:
        assert suite.max_upload_bytes == 64 * 1024**3
        assert suite.max_upload_bytes >= 60 * 1024**3
    finally:
        suite.shutdown()

    desktop_suite = create_suite(tmp_path / "desktop-suite")
    try:
        assert desktop_suite.max_upload_bytes == 64 * 1024**3
    finally:
        shutdown_suite(desktop_suite)


def test_no_space_rejects_before_copy_and_preserves_original(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"original")
    target = tmp_path / "media" / "copy.mp4"
    monkeypatch.setattr(assets.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    with pytest.raises(EditorSuiteError, match="Espaco insuficiente") as exc:
        assets._copy_local_file(source, target)
    assert exc.value.code == "INSUFFICIENT_DISK_SPACE"
    assert source.read_bytes() == b"original"
    assert list(target.parent.iterdir()) == []


def test_space_check_handles_60_gib_without_integer_overflow(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    original_stat = type(source).stat

    def stat(path, *args, **kwargs):
        if path == source:
            return SimpleNamespace(st_size=60 * 1024**3)
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(type(source), "stat", stat)
    monkeypatch.setattr(assets.shutil, "disk_usage", lambda _: SimpleNamespace(free=59 * 1024**3))
    target = tmp_path / "media" / "copy.mp4"
    with pytest.raises(EditorSuiteError, match="60.00 GiB"):
        assets._copy_local_file(source, target)
    assert list(target.parent.iterdir()) == []


def test_disk_fills_during_copy_removes_partial_file(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source" * 1000)
    target = tmp_path / "media" / "copy.mp4"

    def full(_):
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(assets.os, "fsync", full)
    with pytest.raises(EditorSuiteError, match="ficou sem espaco") as exc:
        assets._copy_local_file(source, target)
    assert exc.value.code == "INSUFFICIENT_DISK_SPACE"
    assert source.read_bytes() == b"source" * 1000
    assert list(target.parent.iterdir()) == []


def test_cancelled_copy_discards_partial_and_preserves_original(tmp_path):
    source = tmp_path / "source.mp4"
    original = b"x" * (2 * 1024 * 1024)
    source.write_bytes(original)
    target = tmp_path / "media" / "copy.mp4"
    cancel_event = threading.Event()
    progress = []

    def cancel_after_first_chunk(copied: int, total: int) -> None:
        progress.append((copied, total))
        if copied >= 1024 * 1024:
            cancel_event.set()

    with pytest.raises(EditorSuiteError) as exc:
        assets._copy_local_file(
            source,
            target,
            progress_callback=cancel_after_first_chunk,
            cancel_event=cancel_event,
        )

    assert exc.value.code == "IMPORT_CANCELLED"
    assert progress[0] == (0, len(original))
    assert progress[-1] == (1024 * 1024, len(original))
    assert source.read_bytes() == original
    assert list(target.parent.iterdir()) == []
