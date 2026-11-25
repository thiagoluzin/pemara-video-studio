"""Real media removal must not corrupt inactive sequences or saved versions."""
from __future__ import annotations

import hashlib
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'backend'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import (  # noqa: E402
    ClipCreate, EditorSuiteError, ProjectCreate, ProjectPatch, ProjectRestore, RenderCreate, SequenceCreate, SequenceNest,
    SequenceOpen, VersionRestore,
)
from editor_core.edit_commands import (  # noqa: E402
    AddClipCommand, DeleteClipCommand, EditCommandManager, RemoveAssetCommand,
)
from copilot.task_groups import get_history  # noqa: E402
from tests.test_media_relink import files as shared_files  # noqa: E402

files = shared_files
pytestmark = pytest.mark.ffmpeg


@pytest.fixture
def case(tmp_path, files):
    suite = create_suite(tmp_path / 'editor_suite')
    try:
        pid = suite.create_project(ProjectCreate(name='Remoção privada', width=320, height=240, fps=10))['projectId']
        asset = suite.add_local_file(pid, files['original'])
        media = suite._project_dir(pid) / asset['relativePath']
        yield suite, pid, asset['assetId'], media, files
    finally:
        shutdown_suite(suite)


def add_clip(case):
    suite, pid, aid, *_ = case
    return suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=aid, sourceStart=1, sourceEnd=3))


def snapshot(case):
    suite, pid, _, media, _ = case
    folder = suite._project_dir(pid)
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob('*') if p.is_file()}, hashlib.sha256(media.read_bytes()).hexdigest()


def test_inactive_sequence_prevents_removal_without_any_write(case):
    suite, pid, aid, *_ = case
    p = suite.get_project(pid)
    main = p['activeSequenceId']
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p['revision'], name='Entrevista guardada'))
    child = next(s['sequenceId'] for s in p['sequences'] if s['sequenceId'] != main)
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=child))
    p = add_clip(case)
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=main))
    assert p['clips'] == []
    before = snapshot(case)
    with pytest.raises(EditorSuiteError) as error:
        suite.remove_asset(pid, aid)
    assert error.value.code == 'ASSET_IN_USE'
    assert 'Entrevista guardada' in str(error.value)
    assert snapshot(case) == before


def test_nested_sequence_prevents_removal_without_any_write(case):
    suite, pid, aid, *_ = case
    p = add_clip(case)
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p['revision'],
        clipIds=[p['clips'][0]['clipId']], name='Corte aninhado'))
    assert not p['clips'][0].get('assetId')
    before = snapshot(case)
    with pytest.raises(EditorSuiteError) as error:
        suite.remove_asset(pid, aid)
    assert error.value.code == 'ASSET_IN_USE'
    assert snapshot(case) == before


def test_unused_asset_removed_from_library_keeps_media_for_saved_version(case):
    suite, pid, aid, media, files = case
    p = add_clip(case)
    version = p['revision']
    before_media = hashlib.sha256(media.read_bytes()).hexdigest()
    original = hashlib.sha256(files['original'].read_bytes()).hexdigest()
    suite.delete_clip(pid, p['clips'][0]['clipId'], p['revision'])
    result = suite.remove_asset(pid, aid)
    assert result['ok'] and suite.get_project(pid)['assets'] == []
    assert media.is_file() and hashlib.sha256(media.read_bytes()).hexdigest() == before_media
    restored = suite.restore_revision(pid, VersionRestore(expectedRevision=suite.get_project(pid)['revision'], revision=version))
    assert restored['assets'][0]['assetId'] == aid
    assert suite.asset_path(pid, aid)[0] == media
    assert hashlib.sha256(files['original'].read_bytes()).hexdigest() == original


def test_active_sequence_still_blocks_removal(case):
    suite, pid, aid, *_ = case
    add_clip(case)
    before = snapshot(case)
    with pytest.raises(EditorSuiteError) as error:
        suite.remove_asset(pid, aid)
    assert error.value.code == 'ASSET_IN_USE'
    assert snapshot(case) == before


def test_usage_lists_each_clip_once_and_all_sequence_names(case):
    suite, pid, aid, *_ = case
    p = add_clip(case)
    main = p['activeSequenceId']
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p['revision'], name='B-roll guardado'))
    child = next(s['sequenceId'] for s in p['sequences'] if s['sequenceId'] != main)
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=child))
    add_clip(case)
    before = snapshot(case)
    info = suite.asset_usage(pid, aid)
    assert info['inUse'] and info['clipCount'] == 2 and info['sequenceCount'] == 2
    assert {ref['sequenceId'] for ref in info['references']} == {main, child}
    assert len({ref['clipId'] for ref in info['references']}) == 2
    assert sum(ref['active'] for ref in info['references']) == 1
    assert snapshot(case) == before


def test_stale_removal_revision_preserves_project_media_and_history(case):
    suite, pid, aid, *_ = case
    revision = suite.get_project(pid)['revision']
    add_clip(case)
    before = snapshot(case)
    with pytest.raises(EditorSuiteError) as error:
        suite.remove_asset(pid, aid, expected_revision=revision)
    assert error.value.code == 'REVISION_CONFLICT'
    assert snapshot(case) == before


def test_failed_project_write_preserves_library_media_and_proxy(case, monkeypatch):
    suite, pid, aid, media, _ = case
    suite.create_proxy(pid, aid, '540p')
    before = snapshot(case)
    import editor_core.storage as storage
    atomic = storage._atomic_json
    def fail(path, payload):
        if Path(path) == suite._project_path(pid):
            raise OSError(errno.ENOSPC, 'Disco cheio no teste privado')
        return atomic(path, payload)
    monkeypatch.setattr(storage, '_atomic_json', fail)
    with pytest.raises(OSError):
        suite.remove_asset(pid, aid)
    assert snapshot(case) == before
    assert suite.get_project(pid)['assets'][0]['assetId'] == aid


def test_undo_deleted_clip_recovers_removed_asset_and_redo_keeps_valid_media(case):
    suite, pid, aid, media, _ = case
    manager = EditCommandManager(suite, get_history(suite))
    p = manager.execute(pid, AddClipCommand(asset_id=aid))
    cid = p['clips'][0]['clipId']
    manager.execute(pid, DeleteClipCommand(clip_id=cid))
    suite.remove_asset(pid, aid)
    assert suite.get_project(pid)['assets'] == []
    manager.undo(pid)
    restored = suite.get_project(pid)
    assert restored['clips'][0]['clipId'] == cid and restored['assets'][0]['assetId'] == aid
    assert restored.get('retiredAssets') == [] and suite.asset_path(pid, aid)[0] == media
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == [] and media.is_file()


def test_library_remove_is_one_undo_step_and_does_not_discard_later_import(case):
    suite, pid, aid, media, files = case
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, RemoveAssetCommand(asset_id=aid))
    assert len(manager.describe_stack(pid)) == 1
    assert manager.describe_stack(pid)[0]['label'] == 'Remover mídia da biblioteca'
    other = suite.add_local_file(pid, files['short'])
    manager.undo(pid)
    assert {asset['assetId'] for asset in suite.get_project(pid)['assets']} == {aid, other['assetId']}
    assert media.is_file()
    manager.redo(pid)
    assert [asset['assetId'] for asset in suite.get_project(pid)['assets']] == [other['assetId']]
    assert media.is_file()


def test_failed_library_undo_keeps_action_registry_and_files_for_retry(case, monkeypatch):
    suite, pid, aid, *_ = case
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, RemoveAssetCommand(asset_id=aid))
    before = snapshot(case)
    import editor_core.storage as storage
    atomic = storage._atomic_json
    def fail(path, payload):
        if Path(path) == suite._project_path(pid):
            raise OSError(errno.ENOSPC, 'Disco cheio no desfazer privado')
        return atomic(path, payload)
    monkeypatch.setattr(storage, '_atomic_json', fail)
    with pytest.raises(OSError):
        manager.undo(pid)
    assert snapshot(case) == before and manager.can_undo(pid) and not manager.can_redo(pid)
    monkeypatch.setattr(storage, '_atomic_json', atomic)
    manager.undo(pid)
    assert suite.get_project(pid)['assets'][0]['assetId'] == aid


def test_legacy_restore_cannot_remove_asset_used_by_inactive_sequence(case):
    suite, pid, aid, *_ = case
    p = suite.get_project(pid)
    main = p['activeSequenceId']
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p['revision'], name='Filha protegida'))
    child = next(seq['sequenceId'] for seq in p['sequences'] if seq['sequenceId'] != main)
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=child))
    p = add_clip(case)
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=main))
    p['mediaChange'] = {'assetId': aid, 'present': False}
    before = snapshot(case)
    with pytest.raises(EditorSuiteError) as error:
        suite.restore_project(pid, ProjectRestore(expectedRevision=p['revision'], project=p))
    assert error.value.code == 'ASSET_IN_USE'
    assert snapshot(case) == before


def test_invalid_library_presence_is_rejected_without_a_write(case):
    suite, pid, aid, *_ = case
    p = suite.get_project(pid)
    p['mediaChange'] = {'assetId': aid, 'present': 'true'}
    before = snapshot(case)
    with pytest.raises(EditorSuiteError) as error:
        suite.restore_project(pid, ProjectRestore(expectedRevision=p['revision'], project=p))
    assert error.value.code == 'INVALID_PROJECT' and snapshot(case) == before


def test_library_undo_redo_preserves_later_name_sequences_and_clips(case):
    suite, pid, aid, _, files = case
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, RemoveAssetCommand(asset_id=aid))
    other = suite.add_local_file(pid, files['replacement'])
    p = suite.patch_project(pid, ProjectPatch(expectedRevision=suite.get_project(pid)['revision'], name='Nome posterior'))
    p = suite.create_sequence(pid, SequenceCreate(expectedRevision=p['revision'], name='Sequência posterior'))
    child = next(seq['sequenceId'] for seq in p['sequences'] if seq['name'] == 'Sequência posterior')
    p = suite.open_sequence(pid, SequenceOpen(expectedRevision=p['revision'], sequenceId=child))
    suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video', assetId=other['assetId'], sourceEnd=2))
    before = suite.get_edit_state(pid)
    for operation in (manager.undo, manager.redo):
        operation(pid)
        after = suite.get_edit_state(pid)
        assert after['name'] == before['name'] and after['activeSequenceId'] == child
        assert after['sequenceState'] == before['sequenceState'] and after['clips'] == before['clips']
        assert after['settings'] == before['settings'] and after['tracks'] == before['tracks']


def test_library_redo_refuses_if_new_clips_now_require_the_restored_asset(case):
    suite, pid, aid, *_ = case
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, RemoveAssetCommand(asset_id=aid))
    manager.undo(pid)
    add_clip(case)  # An external core edit does not consume this session's redo stack.
    before = snapshot(case)
    with pytest.raises(EditorSuiteError) as error:
        manager.redo(pid)
    assert error.value.code == 'ASSET_IN_USE'
    assert snapshot(case) == before and manager.can_redo(pid)


def test_export_after_undo_media_removal_preserves_frames_color_and_audio(case, tmp_path):
    import numpy as np
    suite, pid, aid, media, _ = case
    manager = EditCommandManager(suite, get_history(suite))
    p = manager.execute(pid, AddClipCommand(asset_id=aid))
    manager.execute(pid, DeleteClipCommand(clip_id=p['clips'][0]['clipId']))
    suite.remove_asset(pid, aid)
    manager.undo(pid)
    folder = tmp_path / 'export'
    job = suite.start_render(pid, RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
        outputDir=str(folder), profile='quality', encoder='cpu', resolution='480p', container='mp4'))
    end = time.monotonic() + 60
    while time.monotonic() < end:
        final = suite.get_job(job['jobId'])
        if final.get('status') in ('completed', 'failed', 'canceled', 'interrupted'):
            break
        time.sleep(.05)
    assert final['status'] == 'completed', final
    outputs = list(folder.glob('*.mp4'))
    assert len(outputs) == 1
    ffprobe, ffmpeg = shutil.which('ffprobe'), shutil.which('ffmpeg')
    assert ffprobe and ffmpeg
    probe = subprocess.run([ffprobe, '-v', 'error', '-count_frames', '-show_streams', '-show_format',
                            '-of', 'json', str(outputs[0])], capture_output=True, check=True)
    info = json.loads(probe.stdout)
    video = next(stream for stream in info['streams'] if stream['codec_type'] == 'video')
    audio = next(stream for stream in info['streams'] if stream['codec_type'] == 'audio')
    assert video['height'] == 480 and video['codec_name'] == 'h264' and video['pix_fmt'] == 'yuv420p'
    assert video['avg_frame_rate'] == '10/1' and int(video['nb_read_frames']) == 40
    assert abs(float(info['format']['duration']) - 4) <= .1
    assert audio['codec_name'] == 'aac'
    decoded = subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(outputs[0]), '-f', 'null', '-'],
                             capture_output=True, check=True)
    assert not decoded.stderr.strip()
    frame = subprocess.run([ffmpeg, '-v', 'error', '-ss', '1', '-i', str(outputs[0]), '-vf',
        'crop=2:2:(iw-2)/2:(ih-2)/2,scale=1:1', '-frames:v', '1', '-pix_fmt', 'rgb24',
        '-f', 'rawvideo', 'pipe:1'], capture_output=True, check=True).stdout
    assert len(frame) == 3 and frame[0] > 200 and frame[1] < 60 and frame[2] < 60
    pcm = subprocess.run([ffmpeg, '-v', 'error', '-i', str(outputs[0]), '-map', '0:a:0', '-ac', '1',
                          '-ar', '16000', '-f', 's16le', 'pipe:1'], capture_output=True, check=True).stdout
    samples = np.frombuffer(pcm, dtype=np.int16).astype(float)
    assert len(samples) >= 60000
    spectrum = np.abs(np.fft.rfft(samples))
    frequency = np.fft.rfftfreq(len(samples), 1 / 16000)[np.argmax(spectrum)]
    assert abs(frequency - 440) < 3 and media.is_file()
