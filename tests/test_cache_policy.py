"""Persistência, exclusão limitada e concorrência da manutenção de prévias."""
import os
import threading

import pytest

from app.bootstrap import create_suite, shutdown_suite
from editor_core.cache_policy import (
    asset_cache_lock, budget_mib, cache_lock, clear_segments, preview_cache_info,
    prune_preview_cache, render_work_lock, set_budget, set_total_budget,
    total_budget_mib,
)
from editor_suite import EditorSuiteError, ProjectCreate


@pytest.fixture()
def cache_project(tmp_path):
    suite = create_suite(tmp_path / "editor_suite")
    pid = suite.create_project(ProjectCreate(name="Cache"))["projectId"]
    directory = suite._preview_dir(pid) / "segments"
    directory.mkdir(parents=True)
    yield suite, pid, directory
    shutdown_suite(suite)


def test_budget_persists_and_recovers_bad_settings(cache_project):
    suite, _, _ = cache_project
    assert budget_mib(suite) == 2048
    for value in (0, 256, 65536):
        set_budget(suite, value)
        reopened = create_suite(suite.root)
        try:
            assert budget_mib(reopened) == value
        finally:
            shutdown_suite(reopened)
    for invalid in (-1, 65537, True, 2.5):
        with pytest.raises(ValueError):
            set_budget(suite, invalid)
    path = suite.root / "preview_cache_settings.json"
    for invalid in ('{', 'null', '[]', '{"budgetMiB": true}', '{"budgetMiB": -3}'):
        path.write_text(invalid)
        assert budget_mib(suite) == 2048


def test_total_budget_persists_and_recovers_bad_settings(cache_project):
    suite, _, _ = cache_project
    assert total_budget_mib(suite) == 8192
    for value in (0, 1024, 65536):
        set_total_budget(suite, value)
        reopened = create_suite(suite.root)
        try:
            assert total_budget_mib(reopened) == value
        finally:
            shutdown_suite(reopened)
    for invalid in (-1, 65537, True, 1.5):
        with pytest.raises(ValueError):
            set_total_budget(suite, invalid)
    path = suite.root / "preview_total_cache_settings.json"
    for invalid in ('{', 'null', '[]', '{"budgetMiB": true}', '{"budgetMiB": -3}'):
        path.write_text(invalid)
        assert total_budget_mib(suite) == 8192


def test_clear_preserves_preview_media_and_revision(cache_project):
    suite, pid, directory = cache_project
    for name in ("one.nut", "one.json", "audio.m4a", "orphan.json"):
        (directory / name).write_bytes(b"cache")
    preview = directory.parent / "preview-r1.mp4"
    preview.write_bytes(b"ready")
    unknown = directory / "keep.txt"
    unknown.write_text("keep")
    before = suite.get_project(pid)
    result = clear_segments(suite, pid)
    assert result == {"removed": 4, "failed": 0, "bytes": 0}
    assert preview.read_bytes() == b"ready"
    assert unknown.read_text() == "keep"
    assert suite.get_project(pid) == before


def test_clear_refuses_active_render_and_releases_after_error(cache_project):
    suite, pid, directory = cache_project
    entered, release = threading.Event(), threading.Event()

    def render():
        with cache_lock(suite, pid):
            entered.set()
            release.wait(5)

    worker = threading.Thread(target=render)
    worker.start()
    try:
        assert entered.wait(2)
        with pytest.raises(EditorSuiteError, match="composição"):
            clear_segments(suite, pid)
    finally:
        release.set()
        worker.join(5)
    assert clear_segments(suite, pid)["removed"] == 0


def test_clear_reports_locked_file(cache_project, monkeypatch):
    suite, pid, directory = cache_project
    path = directory / "locked.nut"
    path.write_bytes(b"123")
    original = type(path).unlink

    def locked(self, *args, **kwargs):
        if self == path:
            raise PermissionError("in use")
        return original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(type(path), "unlink", locked)
        assert clear_segments(suite, pid) == {"removed": 0, "failed": 1, "bytes": 3}
    assert clear_segments(suite, pid)["removed"] == 1


def test_clear_rejects_directory_escape(cache_project, monkeypatch, tmp_path):
    suite, pid, directory = cache_project
    original = type(directory).resolve

    def resolve(self, *args, **kwargs):
        if self == directory:
            return tmp_path / "outside"
        return original(self, *args, **kwargs)

    monkeypatch.setattr(type(directory), "resolve", resolve)
    with pytest.raises(EditorSuiteError, match="fora do projeto"):
        clear_segments(suite, pid)


def test_global_budget_evicts_old_segments_and_previews_but_keeps_current(cache_project):
    suite, old_pid, segments = cache_project
    current_pid = suite.create_project(ProjectCreate(name="Atual"))["projectId"]
    old_preview_dir = suite._preview_dir(old_pid)
    current_preview_dir = suite._preview_dir(current_pid)
    old_preview_dir.mkdir(parents=True, exist_ok=True)
    current_preview_dir.mkdir(parents=True, exist_ok=True)

    old_segment = segments / "old.nut"
    old_segment.write_bytes(b"s" * (550 * 1024))
    (segments / "old.json").write_text("{}")
    old_composition = old_preview_dir / "preview-r1.mp4"
    old_composition.write_bytes(b"o" * (550 * 1024))
    old_composition.with_suffix(".json").write_text("{}")
    current_composition = current_preview_dir / "preview-r2.mp4"
    current_composition.write_bytes(b"c" * (700 * 1024))
    current_composition.with_suffix(".json").write_text("{}")
    now = 1_800_000_000_000_000_000
    os.utime(old_segment, ns=(now, now))
    os.utime(old_segment.with_suffix(".json"), ns=(now, now))
    os.utime(old_composition, ns=(now + 1, now + 1))
    os.utime(old_composition.with_suffix(".json"), ns=(now + 1, now + 1))
    os.utime(current_composition, ns=(now + 2, now + 2))
    os.utime(current_composition.with_suffix(".json"), ns=(now + 2, now + 2))

    media = suite._project_dir(old_pid) / "media" / "original.mp4"
    export = suite._project_dir(old_pid) / "exports" / "final.mp4"
    media.parent.mkdir(parents=True, exist_ok=True)
    export.parent.mkdir(parents=True, exist_ok=True)
    media.write_bytes(b"original")
    export.write_bytes(b"export")

    set_total_budget(suite, 1)
    assert preview_cache_info(suite)["totalBytes"] > 1024**2
    result = prune_preview_cache(suite, protected_paths=(current_composition,),
                                 protected_project_id=current_pid)

    assert not old_segment.exists()
    assert not old_composition.exists()
    assert current_composition.read_bytes() == b"c" * (700 * 1024)
    assert media.read_bytes() == b"original"
    assert export.read_bytes() == b"export"
    assert result["totalBytes"] <= 1024**2
    assert result["removed"] >= 3
    assert result["overBudgetBytes"] == 0


def test_global_budget_counts_hardlinked_preview_once(cache_project):
    suite, first_pid, _ = cache_project
    second_pid = suite.create_project(ProjectCreate(name="Link"))["projectId"]
    first = suite._preview_dir(first_pid) / "preview-r1.mp4"
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_bytes(b"same media payload")
    first.with_suffix(".json").write_bytes(b"first sidecar")
    second = suite._preview_dir(second_pid) / "preview-r1.mp4"
    second.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(first, second)
    except OSError as exc:
        pytest.skip(f"filesystem does not support hard links: {exc}")
    second.with_suffix(".json").write_bytes(b"other sidecar")

    info = preview_cache_info(suite)
    assert info["previewBytes"] == (first.stat().st_size
                                    + first.with_suffix(".json").stat().st_size
                                    + second.with_suffix(".json").stat().st_size)


def test_global_budget_skips_segment_cache_held_by_active_composition(cache_project):
    suite, pid, segments = cache_project
    path = segments / "active.nut"
    path.write_bytes(b"x" * (1024**2 + 10))
    set_total_budget(suite, 1)
    with cache_lock(suite, pid):
        result = prune_preview_cache(suite)
        assert path.exists()
        assert result["overBudgetBytes"] > 0
        assert result["failed"] > 0


def _register_cached_asset(suite, project_id, asset_id):
    project = suite._load_project(project_id)
    project.setdefault("assets", []).append({
        "assetId": asset_id,
        "kind": "video",
        "hasAudio": True,
        "thumbPath": f"cache/thumbnails/{asset_id}.jpg",
        "wavePath": f"cache/waveforms/{asset_id}.json",
    })
    suite._save_project(project)


def test_global_budget_counts_evicts_media_caches_and_preserves_open_project(cache_project):
    suite, old_pid, _segments = cache_project
    current_pid = suite.create_project(ProjectCreate(name="Atual"))["projectId"]
    old_id, current_id = "a" * 32, "b" * 32
    _register_cached_asset(suite, old_pid, old_id)
    _register_cached_asset(suite, current_pid, current_id)
    cache_root = suite.root.parent / "cache"
    thumbs = cache_root / "thumbnails"
    waves = cache_root / "waveforms"
    thumbs.mkdir(parents=True)
    waves.mkdir(parents=True)
    old_thumb = thumbs / f"{old_id}.jpg"
    old_wave = waves / f"{old_id}.json"
    current_thumb = thumbs / f"{current_id}.jpg"
    current_wave = waves / f"{current_id}.json"
    old_thumb.write_bytes(b"t" * (600 * 1024))
    old_wave.write_bytes(b"w" * (600 * 1024))
    current_thumb.write_bytes(b"t" * (100 * 1024))
    current_wave.write_bytes(b"w" * (100 * 1024))
    now = 1_800_000_000_000_000_000
    for path in (old_thumb, old_wave):
        os.utime(path, ns=(now, now))
    for path in (current_thumb, current_wave):
        os.utime(path, ns=(now + 1, now + 1))

    set_total_budget(suite, 0)
    info = preview_cache_info(suite)
    assert info["thumbnailBytes"] == 700 * 1024
    assert info["waveformBytes"] == 700 * 1024
    result = prune_preview_cache(suite, protected_project_id=current_pid)

    assert not old_thumb.exists() and not old_wave.exists()
    assert current_thumb.is_file() and current_wave.is_file()
    assert result["thumbnailBytes"] == 100 * 1024
    assert result["waveformBytes"] == 100 * 1024
    assert result["totalBytes"] == 200 * 1024
    assert result["overBudgetBytes"] == 200 * 1024


def test_global_budget_skips_media_cache_held_by_regenerator(cache_project):
    suite, pid, _segments = cache_project
    asset_id = "c" * 32
    _register_cached_asset(suite, pid, asset_id)
    path = suite.root.parent / "cache" / "thumbnails" / f"{asset_id}.jpg"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x" * (1024**2 + 10))
    set_total_budget(suite, 1)
    with asset_cache_lock(suite, asset_id):
        result = prune_preview_cache(suite)
        assert path.exists()
        assert result["overBudgetBytes"] > 0
        assert result["failed"] > 0
    assert prune_preview_cache(suite)["totalBytes"] == 0


def test_global_budget_counts_active_work_and_prunes_only_terminal_work(cache_project):
    suite, pid, _segments = cache_project
    active = suite._create_job(pid, "render", "Ativo")
    suite._update_job(active["jobId"], status="running")
    active_dir = suite._project_dir(pid) / "work" / active["jobId"]
    active_dir.mkdir(parents=True)
    active_file = active_dir / "working.nut"
    active_file.write_bytes(b"a" * (600 * 1024))

    stale = suite._create_job(pid, "render", "Interrompido")
    suite._update_job(stale["jobId"], status="interrupted")
    stale_dir = suite._project_dir(pid) / "work" / stale["jobId"]
    stale_dir.mkdir(parents=True)
    stale_file = stale_dir / "working.nut"
    stale_file.write_bytes(b"s" * (600 * 1024))
    preview_dir = suite._preview_dir(pid)
    preview_dir.mkdir(parents=True, exist_ok=True)
    partial = preview_dir / f".preview-r1-{stale['jobId']}.partial.mp4"
    partial.write_bytes(b"p" * (600 * 1024))
    set_total_budget(suite, 0)

    info = preview_cache_info(suite)
    assert info["workingBytes"] == 1800 * 1024
    assert info["protectedWorkingBytes"] == 600 * 1024
    with render_work_lock(suite, pid, active["jobId"]):
        result = prune_preview_cache(suite)
        assert active_file.is_file()
        assert not stale_dir.exists()
        assert not partial.exists()
        assert result["overBudgetBytes"] > 0


def test_global_budget_skips_terminal_work_while_worker_cleanup_holds_lock(cache_project):
    suite, pid, _segments = cache_project
    job = suite._create_job(pid, "render", "Encerrando")
    suite._update_job(job["jobId"], status="completed")
    work_dir = suite._project_dir(pid) / "work" / job["jobId"]
    work_dir.mkdir(parents=True)
    payload = work_dir / "working.nut"
    payload.write_bytes(b"x" * (1024**2 + 1))
    set_total_budget(suite, 1)

    with render_work_lock(suite, pid, job["jobId"]):
        result = prune_preview_cache(suite)
        assert payload.is_file()
        assert result["overBudgetBytes"] > 0
    result = prune_preview_cache(suite)
    assert not work_dir.exists()
    assert result["workingBytes"] == 0
