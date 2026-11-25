"""Scoped library history over real imported files and durable projects."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
import time

import pytest

from editor_core.common import AssetMetadataPatch, AssetRelink, BinCreate, BinPatch, EditorSuiteError, ProjectPatch, SequenceCreate
from editor_core.edit_commands import AddClipCommand, ChangeBinCommand, EditCommandManager, SetAssetOrganizationCommand
from copilot.task_groups import get_history
from tests.test_media_remove import case as shared_case, files as shared_files

case, files = shared_case, shared_files

pytestmark = pytest.mark.ffmpeg


def commands(case):
    suite, pid, *_ = case
    return EditCommandManager(suite, get_history(suite)), suite, pid


def revision(suite, pid):
    return suite.get_project(pid)['revision']


def create_folder(suite, pid, name='Pasta externa'):
    return suite.create_bin(pid, BinCreate(expectedRevision=revision(suite, pid), name=name))['bin']['binId']


def metadata(suite, pid, aid, **fields):
    return suite.set_asset_metadata(pid, aid, AssetMetadataPatch(expectedRevision=revision(suite, pid), **fields))


def fingerprint(case):
    suite, pid, _, media, sources = case
    return suite._project_path(pid).read_bytes(), media.read_bytes(), sources['original'].read_bytes()


def test_favorite_undo_keeps_later_import_name_sequence_and_clip(case):
    manager, suite, pid = commands(case)
    aid = case[2]
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=aid, fields={'favorite': True}, label='Alterar favorito'))
    imported = suite.add_local_file(pid, case[4]['replacement'])
    suite.patch_project(pid, ProjectPatch(expectedRevision=revision(suite, pid), name='Nome posterior'))
    suite.create_sequence(pid, SequenceCreate(expectedRevision=revision(suite, pid), name='Sequência posterior'))
    # Add through the core: this represents work outside this history group.
    from editor_core.common import ClipCreate
    suite.add_clip(pid, ClipCreate(expectedRevision=revision(suite, pid), track='video', assetId=imported['assetId']))
    metadata(suite, pid, aid, description='Anotação posterior', tags=['preservar'])
    before = suite.get_edit_state(pid)
    media = hashlib.sha256(case[3].read_bytes()).hexdigest()
    manager.undo(pid)
    undone = suite.get_edit_state(pid)
    assert not undone['assets'][0].get('favorite', False)
    for key in ('name', 'clips', 'sequenceState', 'tracks', 'settings', 'markers', 'region'):
        assert undone.get(key) == before.get(key)
    assert undone['assets'][0]['description'] == 'Anotação posterior'
    assert undone['assets'][0]['tags'] == ['preservar']
    assert undone['assets'][1] == before['assets'][1]
    manager.redo(pid)
    assert suite.get_project(pid)['assets'][0]['favorite'] is True
    assert hashlib.sha256(case[3].read_bytes()).hexdigest() == media
    assert manager.describe_stack(pid)[-1]['label'] == 'Alterar favorito'
    group = get_history(suite)._undo[pid][-1]
    assert set(group['before']) == set(group['after']) == {'revision', 'libraryChange'}


def test_folder_create_undo_keeps_later_folder_and_uses_same_id_on_redo(case):
    manager, suite, pid = commands(case)
    result = manager.execute(pid, ChangeBinCommand(name='Primeira', label='Criar pasta'))
    bid = result['bin']['binId']
    later = create_folder(suite, pid, 'Segunda')
    manager.undo(pid)
    assert [b['binId'] for b in suite.list_bins(pid)['bins']] == [later]
    manager.redo(pid)
    assert [b['binId'] for b in suite.list_bins(pid)['bins']] == [bid, later]


def test_undo_folder_creation_refuses_new_members_without_writes_or_stack_loss(case):
    manager, suite, pid = commands(case)
    bid = manager.execute(pid, ChangeBinCommand(name='Criada'))['bin']['binId']
    metadata(suite, pid, case[2], binId=bid)
    before = fingerprint(case)
    with pytest.raises(EditorSuiteError, match='recebeu outra mídia') as error:
        manager.undo(pid)
    assert error.value.code == 'HISTORY_CONFLICT'
    assert fingerprint(case) == before
    assert manager.can_undo(pid) and not manager.can_redo(pid)
    metadata(suite, pid, case[2], binId='')
    manager.undo(pid)
    assert suite.list_bins(pid)['bins'] == []


def test_folder_rename_undo_preserves_other_folder_and_asset_metadata(case):
    manager, suite, pid = commands(case)
    bid, later = create_folder(suite, pid, 'Antes'), create_folder(suite, pid, 'Outra')
    manager.execute(pid, ChangeBinCommand(action='rename', bin_id=bid, name='Depois'))
    suite.rename_bin(pid, later, BinPatch(expectedRevision=revision(suite, pid), name='Outra posterior'))
    metadata(suite, pid, case[2], favorite=True, binId=later)
    assets = suite.get_project(pid)['assets']
    manager.undo(pid)
    assert [b['name'] for b in suite.list_bins(pid)['bins']] == ['Antes', 'Outra posterior']
    assert suite.get_project(pid)['assets'] == assets
    manager.redo(pid)
    assert [b['name'] for b in suite.list_bins(pid)['bins']] == ['Depois', 'Outra posterior']


def test_folder_delete_round_trip_restores_members_including_retired_assets(case):
    manager, suite, pid = commands(case)
    first, bid, third = [create_folder(suite, pid, name) for name in ('Primeira', 'Meio', 'Terceira')]
    metadata(suite, pid, case[2], binId=bid)
    retired = suite.add_local_file(pid, case[4]['replacement'])
    metadata(suite, pid, retired['assetId'], binId=bid)
    suite.remove_asset(pid, retired['assetId'])
    manager.execute(pid, ChangeBinCommand(action='delete', bin_id=bid))
    imported = suite.add_local_file(pid, case[4]['original'])
    before = suite.get_project(pid)
    assert before['assets'][0]['binId'] == before['retiredAssets'][0]['binId'] == ''
    manager.undo(pid)
    restored = suite.get_project(pid)
    assert [b['binId'] for b in restored['bins']] == [first, bid, third]
    assert restored['assets'][0]['binId'] == restored['retiredAssets'][0]['binId'] == bid
    assert next(a for a in restored['assets'] if a['assetId'] == imported['assetId']) == before['assets'][-1]
    assert len(restored['assets']) == 2 and len(restored['retiredAssets']) == 1
    manager.redo(pid)
    assert suite.get_project(pid)['retiredAssets'][0]['binId'] == ''


def test_redo_folder_delete_refuses_later_members_then_can_retry(case):
    manager, suite, pid = commands(case)
    bid = create_folder(suite, pid)
    manager.execute(pid, ChangeBinCommand(action='delete', bin_id=bid))
    manager.undo(pid)
    metadata(suite, pid, case[2], binId=bid)
    before = fingerprint(case)
    with pytest.raises(EditorSuiteError) as error:
        manager.redo(pid)
    assert error.value.code == 'HISTORY_CONFLICT'
    assert fingerprint(case) == before and manager.can_redo(pid)
    metadata(suite, pid, case[2], binId='')
    manager.redo(pid)
    assert suite.list_bins(pid)['bins'] == []


def test_move_undo_refuses_vanished_original_folder_and_keeps_history(case):
    manager, suite, pid = commands(case)
    old, new = create_folder(suite, pid, 'Origem'), create_folder(suite, pid, 'Destino')
    metadata(suite, pid, case[2], binId=old)
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=case[2], fields={'binId': new}))
    suite.delete_bin(pid, old, revision(suite, pid))
    before = fingerprint(case)
    with pytest.raises(EditorSuiteError) as error:
        manager.undo(pid)
    assert error.value.code == 'BIN_NOT_FOUND'
    assert fingerprint(case) == before and manager.can_undo(pid)


def test_organization_history_and_clip_history_share_order(case):
    manager, suite, pid = commands(case)
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=case[2], fields={'favorite': True}))
    manager.execute(pid, AddClipCommand(asset_id=case[2]))
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == []
    assert suite.get_project(pid)['assets'][0]['favorite'] is True
    manager.undo(pid)
    assert not suite.get_project(pid)['assets'][0]['favorite']
    manager.redo(pid)
    manager.redo(pid)
    assert len(suite.get_project(pid)['clips']) == 1
    assert suite.get_project(pid)['assets'][0]['favorite'] is True


@pytest.mark.parametrize('action', ['undo', 'redo'])
def test_disk_failure_preserves_project_and_history_for_retry(case, monkeypatch, action):
    manager, suite, pid = commands(case)
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=case[2], fields={'favorite': True}))
    if action == 'redo':
        manager.undo(pid)
    before = fingerprint(case)
    stacks = copy.deepcopy((get_history(suite)._undo, get_history(suite)._redo))
    with monkeypatch.context() as fault:
        def fail(*args, **kwargs):
            raise OSError('Disco indisponível no teste')
        fault.setattr(suite, '_save_project', fail)
        with pytest.raises(OSError, match='Disco indisponível'):
            getattr(manager, action)(pid)
    assert fingerprint(case) == before
    assert (get_history(suite)._undo, get_history(suite)._redo) == stacks
    getattr(manager, action)(pid)
    assert suite.get_project(pid)['assets'][0]['favorite'] is (action == 'redo')


def test_stale_folder_command_does_not_register_history(case):
    manager, suite, pid = commands(case)
    old = revision(suite, pid)
    suite.patch_project(pid, ProjectPatch(expectedRevision=old, name='Posterior'))
    before = fingerprint(case)
    with pytest.raises(EditorSuiteError) as error:
        manager.execute(pid, ChangeBinCommand(name='Não gravar'), revision=old)
    assert error.value.code == 'REVISION_CONFLICT'
    assert fingerprint(case) == before and not manager.can_undo(pid)


def test_favorite_on_retired_asset_undo_does_not_reimport_or_replace_generation(case):
    manager, suite, pid = commands(case)
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=case[2], fields={'favorite': True}))
    suite.remove_asset(pid, case[2])
    retired = suite.get_project(pid)['retiredAssets'][0]
    manager.undo(pid)
    actual = suite.get_project(pid)
    assert actual['assets'] == []
    assert {k: v for k, v in actual['retiredAssets'][0].items() if k != 'favorite'} == {
        k: v for k, v in retired.items() if k != 'favorite'}
    assert actual['retiredAssets'][0]['favorite'] is False


def test_favorite_undo_preserves_later_relink_generation_and_new_file(case):
    manager, suite, pid = commands(case)
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=case[2], fields={'favorite': True}))
    suite.relink_media(pid, case[2], AssetRelink(expectedRevision=revision(suite, pid), path=str(case[4]['replacement'])))
    before = suite.get_project(pid)['assets'][0]
    media = suite._project_dir(pid) / before['relativePath']
    digest = hashlib.sha256(media.read_bytes()).hexdigest()
    manager.undo(pid)
    actual = suite.get_project(pid)['assets'][0]
    assert actual['favorite'] is False
    assert {k: v for k, v in actual.items() if k != 'favorite'} == {k: v for k, v in before.items() if k != 'favorite'}
    manager.redo(pid)
    assert hashlib.sha256(media.read_bytes()).hexdigest() == digest
    assert suite.get_project(pid)['assets'][0]['mediaGeneration'] == before['mediaGeneration']


def test_history_jump_classifies_library_ranges_and_preserves_later_import(case):
    manager, suite, pid = commands(case)
    manager.execute(pid, ChangeBinCommand(name='Uma pasta'))
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=case[2], fields={'favorite': True}))
    imported = suite.add_local_file(pid, case[4]['replacement'])
    assert manager.library_only_between(pid, 0)
    manager.jump_to(pid, 0)
    assert suite.list_bins(pid)['bins'] == []
    assert not suite.get_project(pid)['assets'][0]['favorite']
    assert len(suite.get_project(pid)['assets']) == 2
    manager.jump_to(pid, 2)
    assert suite.get_project(pid)['assets'][1]['assetId'] == imported['assetId']
    manager.execute(pid, AddClipCommand(asset_id=case[2]))
    assert not manager.library_only_between(pid, 0)
    assert not manager.library_only_between(pid, 3)


def test_later_rename_conflict_keeps_current_name_and_undo_stack(case):
    manager, suite, pid = commands(case)
    bid = create_folder(suite, pid, 'Inicial')
    manager.execute(pid, ChangeBinCommand(action='rename', bin_id=bid, name='Ação registrada'))
    suite.rename_bin(pid, bid, BinPatch(expectedRevision=revision(suite, pid), name='Nome posterior'))
    before = fingerprint(case)
    with pytest.raises(EditorSuiteError) as error:
        manager.undo(pid)
    assert error.value.code == 'HISTORY_CONFLICT'
    assert fingerprint(case) == before and manager.can_undo(pid)


def test_organization_history_preserves_real_480p_export_frames_and_audio(case, tmp_path, record_property):
    import numpy as np
    from editor_core.common import RenderCreate

    manager, suite, pid = commands(case)
    manager.execute(pid, AddClipCommand(asset_id=case[2]))
    bid = manager.execute(pid, ChangeBinCommand(name='Material'))['bin']['binId']
    manager.execute(pid, SetAssetOrganizationCommand(asset_id=case[2], fields={'binId': bid, 'favorite': True}))
    manager.undo(pid)
    manager.undo(pid)
    manager.redo(pid)
    manager.redo(pid)
    folder = tmp_path / 'export'
    job = suite.start_render(pid, RenderCreate(expectedRevision=revision(suite, pid), outputDir=str(folder),
                                               profile='quality', encoder='cpu', resolution='480p', container='mp4'))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        final = suite.get_job(job['jobId'])
        if final.get('status') in ('completed', 'failed', 'canceled', 'interrupted'):
            break
        time.sleep(.05)
    assert final['status'] == 'completed', final
    outputs = list(folder.glob('*.mp4'))
    assert len(outputs) == 1
    ffprobe, ffmpeg = shutil.which('ffprobe'), shutil.which('ffmpeg')
    assert ffprobe and ffmpeg
    result = subprocess.run([ffprobe, '-v', 'error', '-count_frames', '-show_streams', '-show_format',
                             '-of', 'json', str(outputs[0])], capture_output=True, check=True)
    info = json.loads(result.stdout)
    video = next(s for s in info['streams'] if s['codec_type'] == 'video')
    audio = next(s for s in info['streams'] if s['codec_type'] == 'audio')
    assert video['height'] == 480 and video['codec_name'] == 'h264' and video['pix_fmt'] == 'yuv420p'
    assert video['avg_frame_rate'] == '10/1' and int(video['nb_read_frames']) == 40
    assert abs(float(info['format']['duration']) - 4) < .1 and audio['codec_name'] == 'aac'
    result = subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(outputs[0]), '-f', 'null', '-'],
                             capture_output=True, check=True)
    assert not result.stderr.strip()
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
    assert abs(frequency - 440) < 3
    record_property('export_path', str(outputs[0]))
    record_property('ffprobe', json.dumps(info))
    record_property('audio_peak_hz', float(frequency))


@pytest.mark.parametrize('bad', ['wrong_project', 'invalid_favorite', 'unknown_field', 'duplicate_asset'])
def test_invalid_library_snapshot_is_rejected_atomically(case, bad):
    _, suite, pid = commands(case)
    item = {'assetId': case[2], 'fields': {'favorite': {'expected': False, 'value': True}}}
    change = {'projectId': pid, 'bins': [], 'assets': [item]}
    if bad == 'wrong_project':
        change['projectId'] = 'other'
    elif bad == 'invalid_favorite':
        item['fields']['favorite']['value'] = 'true'
    elif bad == 'unknown_field':
        item['fields']['relativePath'] = {'expected': '', 'value': '../wrong'}
    else:
        change['assets'].append(copy.deepcopy(item))
    before = fingerprint(case)
    with pytest.raises(EditorSuiteError) as error:
        suite.restore_library_organization(pid, revision(suite, pid), change)
    assert error.value.code == 'INVALID_PROJECT'
    assert fingerprint(case) == before
