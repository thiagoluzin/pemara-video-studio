"""Religação real: falhas preservam mídia e referências; FFprobe não é simulado."""
from __future__ import annotations

import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Event
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'backend'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import (  # noqa: E402
    AssetRelink, ClipCreate, EditorSuiteError, ProjectCreate, RenderCreate,
    SequenceCreate, SequenceOpen, VersionRestore,
)

pytestmark = pytest.mark.ffmpeg
# `ROOT` ja e a raiz do repositorio: o ffmpeg de desenvolvimento fica em
# `ROOT/bin`. `parents[2]` estourava IndexError na importacao do modulo
# (e por isso quebrava a coleta da suíte rápida) quando não há ffmpeg no PATH.
FFMPEG = shutil.which('ffmpeg') or str(ROOT / 'bin/ffmpeg.exe')


@pytest.fixture(scope='module')
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp('midias-religacao')
    result = {}
    for name, color, duration, fps, audio_only in (
        ('original', 'red', 4, 10, False),
        ('replacement', 'blue', 4, 20, False),
        ('short', 'green', 1, 10, False),
        ('audio', '', 4, 10, True),
    ):
        target = folder / name / 'Mídia protegida.mkv'
        target.parent.mkdir()
        command = [FFMPEG, '-v', 'error', '-y']
        if not audio_only:
            command += ['-f', 'lavfi', '-i', f'color=c={color}:s=320x240:r={fps}:d={duration}']
        command += ['-f', 'lavfi', '-i', f'sine=frequency={880 if name == "replacement" else 440}:duration={duration}']
        if name == 'original':
            command += ['-f', 'lavfi', '-i', f'sine=frequency=660:duration={duration}',
                '-map', '0:v', '-map', '1:a', '-map', '2:a']
        if not audio_only:
            command += ['-c:v', 'ffv1']
        command += ['-c:a', 'pcm_s16le', str(target)]
        subprocess.run(command, check=True, capture_output=True)
        result[name] = target
    corrupt = folder / 'corrupt' / 'Mídia protegida.mkv'
    corrupt.parent.mkdir()
    corrupt.write_bytes(b'Arquivo corrompido privado; nao e video.')
    result['corrupt'] = corrupt
    silent = folder / 'silent.mkv'
    subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
        'color=c=blue:s=320x240:r=10:d=4', '-c:v', 'ffv1', str(silent)], check=True, capture_output=True)
    result['silent'] = silent
    return result


@pytest.fixture
def case(tmp_path, files):
    suite = create_suite(tmp_path / 'editor_suite')
    try:
        pid = suite.create_project(ProjectCreate(name='Religação segura', width=320, height=240, fps=10))['projectId']
        asset = suite.add_local_file(pid, files['original'])
        aid = asset['assetId']
        suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track='video', assetId=aid, sourceStart=1, sourceEnd=3, speed=1.25, volume=.4))
        document = suite._project_path(pid)
        media = suite._project_dir(pid) / asset['relativePath']
        yield suite, pid, aid, document, media, files
    finally:
        shutdown_suite(suite)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relink(case, source, **kwargs):
    suite, pid, aid, *_ = case
    return suite.relink_media(pid, aid, AssetRelink(
        expectedRevision=suite.get_project(pid)['revision'], path=str(source)), **kwargs)


def test_corrupt_same_name_preserves_registered_media_and_document(case):
    suite, pid, aid, document, media, files = case
    before_document, before_media = document.read_bytes(), digest(media)
    before_files = {p.name for p in media.parent.iterdir()}
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['corrupt'])
    assert error.value.code == 'INVALID_MEDIA'
    assert document.read_bytes() == before_document
    assert digest(media) == before_media
    assert {p.name for p in media.parent.iterdir()} == before_files


def test_same_registered_path_can_be_relinked_without_overwrite(case):
    suite, pid, aid, document, media, _ = case
    before = digest(media)
    updated = relink(case, media)
    assert digest(media) == before
    assert digest(suite._project_dir(pid) / updated['relativePath']) == before
    assert updated['relativePath'] != media.relative_to(suite._project_dir(pid)).as_posix()


def test_revision_conflict_after_probe_preserves_media_and_concurrent_edit(case, monkeypatch):
    suite, pid, aid, document, media, files = case
    original_probe = suite._probe
    before_media = digest(media)
    before_files = {p.name for p in media.parent.iterdir()}
    concurrent = []
    def probe(path):
        result = original_probe(path)
        with suite.lock:
            project = suite._load_project(pid)
            project['name'] = 'Edição concorrente preservada'
            suite._save_project(project)
            concurrent.append(document.read_bytes())
        return result
    monkeypatch.setattr(suite, '_probe', probe)
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['replacement'])
    assert error.value.code == 'REVISION_CONFLICT'
    assert document.read_bytes() == concurrent[0]
    assert digest(media) == before_media
    assert {p.name for p in media.parent.iterdir()} == before_files


def test_save_disk_failure_preserves_document_and_registered_media(case, monkeypatch):
    suite, pid, aid, document, media, files = case
    import editor_core.storage as storage
    before_document, before_media = document.read_bytes(), digest(media)
    before_files = {p.name for p in media.parent.iterdir()}
    original_atomic = storage._atomic_json
    def atomic(path, payload):
        if path == document:
            raise OSError(errno.ENOSPC, 'disco cheio simulado no commit')
        return original_atomic(path, payload)
    monkeypatch.setattr(storage, '_atomic_json', atomic)
    with pytest.raises((EditorSuiteError, OSError)):
        relink(case, files['replacement'])
    assert document.read_bytes() == before_document
    assert digest(media) == before_media
    assert {p.name for p in media.parent.iterdir()} == before_files


def test_copy_cancellation_leaves_no_partial_or_changed_media(case):
    suite, pid, aid, document, media, files = case
    before_document, before_media = document.read_bytes(), digest(media)
    before_files = {p.name for p in media.parent.iterdir()}
    event = Event()
    progress = []
    def cancel(copied, total):
        progress.append((copied, total))
        if copied:
            event.set()
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['replacement'], cancel_event=event, progress_callback=cancel)
    assert error.value.code == 'MEDIA_RELINK_CANCELED'
    assert progress and progress[-1][0] > 0
    assert document.read_bytes() == before_document
    assert digest(media) == before_media
    assert {p.name for p in media.parent.iterdir()} == before_files


@pytest.mark.parametrize('replacement,code', [('audio', 'MEDIA_KIND_MISMATCH'), ('short', 'MEDIA_TOO_SHORT')])
def test_incompatible_media_keeps_existing_cuts(case, replacement, code):
    suite, pid, aid, document, media, files = case
    before_document, before_media = document.read_bytes(), digest(media)
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files[replacement])
    assert error.value.code == code
    assert document.read_bytes() == before_document
    assert digest(media) == before_media


def test_source_changes_during_probe_abort_publication(case, monkeypatch, tmp_path):
    suite, pid, aid, document, media, files = case
    incoming = tmp_path / 'entrada.mkv'
    shutil.copy2(files['replacement'], incoming)
    original_probe = suite._probe
    def probe(path):
        result = original_probe(path)
        incoming.write_bytes(b'alterado durante sondagem')
        return result
    monkeypatch.setattr(suite, '_probe', probe)
    before_document, before_media = document.read_bytes(), digest(media)
    with pytest.raises(EditorSuiteError) as error:
        relink(case, incoming)
    assert error.value.code == 'MEDIA_CHANGED'
    assert document.read_bytes() == before_document
    assert digest(media) == before_media


def test_success_updates_metadata_and_previews_preserving_cuts_and_old_media(case):
    suite, pid, aid, document, media, files = case
    old = suite.ensure_asset_previews(pid, aid)
    old_thumb = suite.asset_preview_file(pid, aid, 'thumb')
    old_thumb_digest = digest(old_thumb)
    with suite.lock:
        project = suite._load_project(pid)
        asset = suite._asset(project, aid)
        asset.update(proxyPath='proxies/antigo.mp4', proxyPreset='720p', favorite=True, description='Nota preservada')
        suite._save_project(project)
    before = suite.get_project(pid)
    old_media = digest(media)
    updated = relink(case, files['replacement'])
    current = suite.get_project(pid)
    assert current['clips'] == before['clips']
    assert current['sequences'] == before['sequences']
    assert updated['assetId'] == aid and updated['favorite'] is True
    assert updated['description'] == 'Nota preservada'
    assert updated['fps'] == 20 and updated['frames'] == 80
    assert updated['audioStreams'][0]['codec'] == 'pcm_s16le'
    assert Path(updated['sourcePath']) == files['replacement'].resolve()
    assert not updated.get('proxyPath') and not updated.get('thumbPath') and not updated.get('wavePath')
    assert digest(media) == old_media
    assert digest(suite._project_dir(pid) / updated['relativePath']) == digest(files['replacement'])
    fresh = suite.ensure_asset_previews(pid, aid)
    new_thumb = suite.asset_preview_file(pid, aid, 'thumb')
    assert fresh['thumbPath'] != old['thumbPath']
    assert fresh['wavePath'] != old['wavePath']
    assert digest(new_thumb) != old_thumb_digest
    assert digest(old_thumb) == old_thumb_digest


def test_offline_asset_reconnects_to_valid_new_file(case):
    suite, pid, aid, document, media, files = case
    media.unlink()
    assert suite.offline_media(pid)['count'] == 1
    before = suite.get_project(pid)['clips']
    updated = relink(case, files['replacement'])
    assert suite.offline_media(pid)['count'] == 0
    assert suite.get_project(pid)['clips'] == before
    assert (suite._project_dir(pid) / updated['relativePath']).is_file()


def test_relink_rejects_missing_audio_used_by_video(case):
    suite, pid, aid, document, media, files = case
    before_document, before_media = document.read_bytes(), digest(media)
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['silent'])
    assert error.value.code == 'MEDIA_AUDIO_STREAM_MISSING'
    assert document.read_bytes() == before_document and digest(media) == before_media


def test_selected_audio_stream_must_exist_in_replacement(case):
    suite, pid, aid, document, media, files = case
    with suite.lock:
        project = suite._load_project(pid)
        assert len(suite._asset(project, aid)['audioStreams']) == 2
        project['clips'][0]['audioStream'] = 1
        suite._save_project(project)
    before_document, before_media = document.read_bytes(), digest(media)
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['replacement'])
    assert error.value.code == 'MEDIA_AUDIO_STREAM_MISSING'
    assert document.read_bytes() == before_document and digest(media) == before_media


def test_inactive_sequence_cuts_are_checked_even_with_empty_active_timeline(case):
    suite, pid, aid, document, media, files = case
    project = suite.create_sequence(pid, SequenceCreate(expectedRevision=suite.get_project(pid)['revision'], name='Vazia'))
    sid = next(s['sequenceId'] for s in project['sequences'] if s['name'] == 'Vazia')
    suite.open_sequence(pid, SequenceOpen(expectedRevision=project['revision'], sequenceId=sid))
    assert not suite.get_project(pid)['clips']
    before_document, before_media = document.read_bytes(), digest(media)
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['short'])
    assert error.value.code == 'MEDIA_TOO_SHORT'
    assert document.read_bytes() == before_document and digest(media) == before_media


def test_old_preview_worker_cannot_publish_after_relink(case, monkeypatch):
    suite, pid, aid, document, media, files = case
    from engines.media import thumbnails
    original_ensure = thumbnails.ensure_thumbnail
    switched = []
    def ensure(*args, **kwargs):
        result = original_ensure(*args, **kwargs)
        if not switched:
            switched.append(relink(case, files['replacement']))
        return result
    monkeypatch.setattr(thumbnails, 'ensure_thumbnail', ensure)
    result = suite.ensure_asset_previews(pid, aid)
    assert result['relativePath'] == switched[0]['relativePath']
    assert not result.get('thumbPath') and not result.get('wavePath')
    assert not suite._asset(suite.get_project(pid), aid).get('thumbPath')
    fresh = suite.ensure_asset_previews(pid, aid)
    assert fresh['thumbPath'] and fresh['wavePath']
    assert 'relink-' in fresh['thumbPath']


def test_cache_quota_tracks_relinked_generation_and_respects_worker_lock(case):
    suite, pid, aid, document, media, files = case
    from editor_core.cache_policy import (
        _asset_cache_entries, asset_cache_lock, prune_preview_cache, set_total_budget,
    )
    relink(case, files['replacement'])
    fresh = suite.ensure_asset_previews(pid, aid)
    thumb = suite.asset_preview_file(pid, aid, 'thumb')
    wave = suite.asset_preview_file(pid, aid, 'wave')
    entries = list(_asset_cache_entries(suite).values())
    own = [entry for entry in entries if any(path in (thumb, wave) for path, _ in entry['files'])]
    assert len(own) == 2 and all(pid in entry['projectIds'] for entry in own)
    set_total_budget(suite, 0)
    with asset_cache_lock(suite, 'relink-' + fresh['mediaGeneration']):
        prune_preview_cache(suite)
        assert thumb.is_file() and wave.is_file()
    prune_preview_cache(suite)
    assert not thumb.exists() and not wave.exists()
    assert media.is_file()


def test_saved_versions_restore_old_and_new_media_without_loss(case):
    suite, pid, aid, document, media, files = case
    before = suite.get_project(pid)
    old_digest = digest(media)
    updated = relink(case, files['replacement'])
    new_revision = suite.get_project(pid)['revision']
    new_file = suite._project_dir(pid) / updated['relativePath']
    restored = suite.restore_revision(pid, VersionRestore(
        expectedRevision=new_revision, revision=before['revision']))
    old = next(a for a in restored['assets'] if a['assetId'] == aid)
    assert digest(suite._project_dir(pid) / old['relativePath']) == old_digest
    assert restored['clips'] == before['clips']
    redo = suite.restore_revision(pid, VersionRestore(expectedRevision=restored['revision'], revision=new_revision))
    assert next(a for a in redo['assets'] if a['assetId'] == aid)['relativePath'] == updated['relativePath']
    assert new_file.is_file() and digest(media) == old_digest


def test_relinked_export_has_new_color_audio_and_preserved_cut_duration(case):
    suite, pid, aid, document, media, files = case
    relink(case, files['replacement'])
    job = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
        resolution='source', encoder='cpu', fps=10))
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        job = suite.get_job(job['jobId'])
        if job['status'] in ('completed', 'failed', 'canceled'):
            break
        time.sleep(.05)
    assert job['status'] == 'completed', job
    output = Path(job['result']['export']['absolutePath'])
    info = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames',
        '-show_entries', 'format=duration:stream=codec_type,width,height,nb_read_frames',
        '-of', 'json', str(output)], check=True, capture_output=True).stdout)
    assert abs(float(info['format']['duration']) - 1.6) < .12
    video = next(s for s in info['streams'] if s['codec_type'] == 'video')
    assert (video['width'], video['height'], int(video['nb_read_frames'])) == (320, 240, 16)
    subprocess.run([FFMPEG, '-v', 'error', '-i', str(output), '-f', 'null', '-'], check=True, capture_output=True)
    pixel = subprocess.run([FFMPEG, '-v', 'error', '-ss', '0.5', '-i', str(output),
        '-frames:v', '1', '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'],
        check=True, capture_output=True).stdout
    assert pixel[2] > 230 and pixel[0] < 15 and pixel[1] < 15
    import numpy as np
    pcm = subprocess.run([FFMPEG, '-v', 'error', '-i', str(output), '-vn', '-ac', '1',
        '-ar', '48000', '-f', 'f32le', '-'], check=True, capture_output=True).stdout
    samples = np.frombuffer(pcm, dtype='<f4')[8000:32000]
    spectrum = abs(np.fft.rfft(samples * np.hanning(len(samples))))
    frequency = np.fft.rfftfreq(len(samples), 1/48000)[spectrum.argmax()]
    assert abs(frequency - 880) < 5
    assert media.is_file()


def test_insufficient_space_before_copy_keeps_media_and_document(case, monkeypatch):
    suite, pid, aid, document, media, files = case
    from types import SimpleNamespace
    import editor_core.assets as assets
    before_document, before_media = document.read_bytes(), digest(media)
    before_files = {p.name for p in media.parent.iterdir()}
    monkeypatch.setattr(assets.shutil, 'disk_usage', lambda _path: SimpleNamespace(free=0))
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['replacement'])
    assert error.value.code == 'INSUFFICIENT_DISK_SPACE'
    assert document.read_bytes() == before_document and digest(media) == before_media
    assert {p.name for p in media.parent.iterdir()} == before_files


def test_cancel_after_probe_keeps_document_and_media(case, monkeypatch):
    suite, pid, aid, document, media, files = case
    event = Event()
    original_probe = suite._probe
    before_document, before_media = document.read_bytes(), digest(media)
    before_files = {p.name for p in media.parent.iterdir()}
    def probe(path):
        result = original_probe(path)
        event.set()
        return result
    monkeypatch.setattr(suite, '_probe', probe)
    with pytest.raises(EditorSuiteError) as error:
        relink(case, files['replacement'], cancel_event=event)
    assert error.value.code == 'MEDIA_RELINK_CANCELED'
    assert document.read_bytes() == before_document and digest(media) == before_media
    assert {p.name for p in media.parent.iterdir()} == before_files


def test_unexpected_exception_after_project_publication_does_not_delete_referenced_file(case, monkeypatch):
    suite, pid, aid, document, media, files = case
    original_save = suite._save_project
    before_media = digest(media)
    def save(project):
        original_save(project)
        raise RuntimeError('falha inesperada posterior ao commit')
    monkeypatch.setattr(suite, '_save_project', save)
    with pytest.raises(RuntimeError):
        relink(case, files['replacement'])
    asset = suite._asset(suite.get_project(pid), aid)
    current_file = suite._project_dir(pid) / asset['relativePath']
    assert current_file.is_file() and digest(current_file) == digest(files['replacement'])
    assert digest(media) == before_media
