"""Linked operations preserve two lanes, one transaction and original media."""
import json
import subprocess
import numpy as np
import pytest
from copilot.task_groups import get_history
from editor_core.common import (ClipSplit, SourceAVAssembly, ClipPatch, ClipEdgeTrim, ClipRipple,
                               ClipRippleTrim, TrackPatch, EditorSuiteError)
from editor_core.edit_commands import EditCommandManager, MoveClipCommand, SplitClipCommand, DeleteClipCommand
from tests.test_source_audio_selection import peak
from tests.test_generated_proxy_audio import bilingual as shared_bilingual

bilingual = shared_bilingual
pytestmark = pytest.mark.ffmpeg


def pair(bilingual, **updates):
    suite, pid, asset, _ = bilingual
    request = SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'], audioTrackId='voice', audioStream=1,
        sourceStart=.3, sourceEnd=1.5, **updates)
    return suite, pid, suite.assemble_source_av(pid, request)


def test_split_either_member_creates_two_distinct_coherent_pairs(bilingual):
    suite, pid, before = pair(bilingual)
    result = suite.split_clip(pid, before['clips'][1]['clipId'],
        ClipSplit(expectedRevision=before['revision'], atSeconds=.6))
    assert len(result['clips']) == 4
    links = {c['avLinkId'] for c in result['clips']}
    assert len(links) == 2
    for link in links:
        members = [c for c in result['clips'] if c['avLinkId'] == link]
        assert len(members) == 2 and {c['avLinkRole'] for c in members} == {'video', 'audio'}
        assert members[0]['sourceStart'] == members[1]['sourceStart']
        assert members[0]['sourceEnd'] == members[1]['sourceEnd']
        assert members[0]['timelineStart'] == members[1]['timelineStart']
    assert result['revision'] == before['revision'] + 1


@pytest.mark.parametrize('member', [0, 1])
@pytest.mark.parametrize('edge,at,window', [('start', .2, (.2, .5, 1.5)), ('end', .8, (0, .3, 1.1))])
def test_normal_trim_of_either_member_preserves_same_source_and_clock(bilingual, member, edge, at, window):
    suite, pid, before = pair(bilingual)
    result = suite.trim_clip_edge(pid, before['clips'][member]['clipId'],
        ClipEdgeTrim(expectedRevision=before['revision'], edge=edge, atSeconds=at))
    assert result['revision'] == before['revision'] + 1
    for c in result['clips']:
        assert (c['timelineStart'], c['sourceStart'], c['sourceEnd']) == pytest.approx(window)


@pytest.mark.parametrize('member', [0, 1])
def test_move_split_delete_are_one_action_each_with_complete_undo_redo(bilingual, member):
    suite, pid, before = pair(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    cid = before['clips'][member]['clipId']
    manager.execute(pid, MoveClipCommand(clip_id=cid, timeline_start=1))
    moved = suite.get_project(pid)['clips']
    assert {c['timelineStart'] for c in moved} == {1}
    manager.execute(pid, SplitClipCommand(clip_id=cid, at_seconds=1.6))
    split = suite.get_project(pid)['clips']
    assert len(split) == 4
    manager.execute(pid, DeleteClipCommand(clip_id=cid))
    assert len(suite.get_project(pid)['clips']) == 2 and len(manager.describe_stack(pid)) == 3
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == split
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == moved
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    for _ in range(3):
        manager.redo(pid)
    assert len(suite.get_project(pid)['clips']) == 2


@pytest.mark.parametrize('operation', ['move', 'split', 'trim', 'delete', 'ripple_trim', 'ripple_delete'])
@pytest.mark.parametrize('lock', ['clip', 'track'])
def test_locked_partner_refuses_entire_edit_without_writing(bilingual, operation, lock):
    suite, pid, before = pair(bilingual)
    video, audio = before['clips']
    if lock == 'clip':
        suite.patch_clip(pid, audio['clipId'], ClipPatch(expectedRevision=before['revision'], locked=True))
    else:
        suite.patch_track(pid, 'voice', TrackPatch(expectedRevision=before['revision'], locked=True))
    revision = suite.get_project(pid)['revision']
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        if operation == 'move':
            suite.patch_clip(pid, video['clipId'], ClipPatch(expectedRevision=revision, timelineStart=1))
        elif operation == 'split':
            suite.split_clip(pid, video['clipId'], ClipSplit(expectedRevision=revision, atSeconds=.6))
        elif operation == 'trim':
            suite.trim_clip_edge(pid, video['clipId'], ClipEdgeTrim(expectedRevision=revision, edge='end', atSeconds=.8))
        elif operation == 'delete':
            suite.delete_clip(pid, video['clipId'], revision)
        elif operation == 'ripple_trim':
            suite.ripple_trim(pid, video['clipId'], ClipRippleTrim(expectedRevision=revision, edge='end', atSeconds=.8))
        else:
            suite.ripple_delete(pid, video['clipId'], ClipRipple(expectedRevision=revision))
    assert error.value.code in {'CLIP_LOCKED', 'TRACK_LOCKED'}
    assert suite._project_path(pid).read_bytes() == data


@pytest.mark.parametrize('mode', ['insert', 'overwrite'])
def test_assembly_over_existing_pair_creates_valid_head_tail_relations(bilingual, mode):
    suite, pid, before = pair(bilingual)
    _, _, asset, _ = bilingual
    result = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=before['revision'],
        assetId=asset['assetId'], audioStream=1, audioTrackId='voice', sourceStart=.4, sourceEnd=.8,
        atSeconds=.4, mode=mode))
    assert len(result['clips']) == 6
    for link in {c['avLinkId'] for c in result['clips']}:
        group = [c for c in result['clips'] if c['avLinkId'] == link]
        assert len(group) == 2
        assert group[0]['timelineStart'] == group[1]['timelineStart']
        assert group[0]['sourceStart'] == group[1]['sourceStart']
        assert group[0]['sourceEnd'] == group[1]['sourceEnd']


def test_unlink_preserves_both_clips_audio_and_allows_independent_edit(bilingual):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=before['clips'][0]['clipId']))
    unlinked = suite.get_project(pid)
    assert len(unlinked['clips']) == 2
    assert all('avLinkId' not in c and 'avLinkRole' not in c for c in unlinked['clips'])
    assert not unlinked['clips'][0]['audioLinked']
    for a, b in zip(before['clips'], unlinked['clips'], strict=True):
        assert {k:v for k,v in a.items() if k not in ('avLinkId', 'avLinkRole')} == b
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    manager.redo(pid)
    revision = suite.get_project(pid)['revision']
    suite.patch_clip(pid, unlinked['clips'][0]['clipId'], ClipPatch(expectedRevision=revision, timelineStart=1))
    assert suite.get_project(pid)['clips'][1]['timelineStart'] == 0


def test_ripple_delete_closes_both_lanes_once_and_preserves_later_pair(bilingual):
    suite, pid, first = pair(bilingual)
    suite, pid, two = pair(bilingual, atSeconds=1.2)
    assert len(two['clips']) == 4
    result = suite.ripple_delete(pid, first['clips'][1]['clipId'], ClipRipple(expectedRevision=two['revision']))
    assert len(result['clips']) == 2 and {c['timelineStart'] for c in result['clips']} == {0}


def test_ripple_trim_moves_later_pair_once_and_preserves_offsets(bilingual):
    suite, pid, first = pair(bilingual)
    _, _, two = pair(bilingual, atSeconds=1.2)
    result = suite.ripple_trim(pid, first['clips'][1]['clipId'],
        ClipRippleTrim(expectedRevision=two['revision'], edge='end', atSeconds=.8, useSyncLock=True))
    assert sorted(c['timelineStart'] for c in result['clips']) == pytest.approx([0, 0, .8, .8])
    assert sorted(c['duration'] for c in result['clips']) == pytest.approx([.8, .8, 1.2, 1.2])


@pytest.mark.parametrize('corruption', ['missing', 'extra', 'clock', 'role', 'list_link', 'list_role', 'empty_link'])
def test_invalid_relation_never_silently_moves_or_repairs_media(bilingual, corruption):
    suite, pid, before = pair(bilingual)
    raw = json.loads(suite._project_path(pid).read_bytes())
    if corruption == 'missing':
        raw['clips'].pop()
    elif corruption == 'extra':
        extra = dict(raw['clips'][1], clipId='f'*32)
        raw['clips'].append(extra)
    elif corruption == 'clock':
        raw['clips'][1]['timelineStart'] = .1
    elif corruption == 'role':
        raw['clips'][1]['avLinkRole'] = 'video'
    elif corruption == 'list_link':
        raw['clips'][0]['avLinkId'] = ['invalid']
    elif corruption == 'list_role':
        raw['clips'][1]['avLinkRole'] = ['audio']
    else:
        raw['clips'][0]['avLinkId'] = ''
    suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.patch_clip(pid, before['clips'][0]['clipId'], ClipPatch(expectedRevision=before['revision'], timelineStart=1))
    assert error.value.code == 'INVALID_AV_LINK' and suite._project_path(pid).read_bytes() == data


@pytest.mark.parametrize('mode', ['insert', 'overwrite'])
def test_single_component_assembly_over_pair_keeps_both_existing_relations_coherent(bilingual, mode):
    from editor_core.common import ClipInsert, ClipOverwrite
    from editor_core.av_links import validate_project
    suite, pid, before = pair(bilingual)
    _, _, asset, _ = bilingual
    spec = (ClipInsert if mode == 'insert' else ClipOverwrite)(expectedRevision=before['revision'],
        track='voice', mediaComponent='audio', assetId=asset['assetId'], audioStream=1,
        atSeconds=.4, sourceStart=.4, sourceEnd=.8)
    # The collision in one member's lane must include its linked partner.
    result = (suite.insert_clip if mode == 'insert' else suite.overwrite_clip)(pid, spec)
    validate_project(result)
    assert len(result['clips']) == 5
    assert result['revision'] == before['revision'] + 1


@pytest.mark.parametrize('edge,at', [('start', .6), ('end', 3)])
def test_ripple_extension_beyond_source_fails_without_clamping_or_writing(bilingual, edge, at):
    suite, pid, before = pair(bilingual, atSeconds=1)
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.ripple_trim(pid, before['clips'][1]['clipId'],
            ClipRippleTrim(expectedRevision=before['revision'], edge=edge, atSeconds=at))
    assert error.value.code == 'TRIM_SOURCE_LIMIT'
    assert suite._project_path(pid).read_bytes() == data


def test_nudge_expands_pair_and_deduplicates_selected_members(bilingual):
    from editor_core.common import ClipNudge
    suite, pid, before = pair(bilingual)
    result = suite.nudge_clips(pid, ClipNudge(expectedRevision=before['revision'],
        clipIds=[c['clipId'] for c in before['clips']], delta=.1))['project']
    assert {c['timelineStart'] for c in result['clips']} == {.1}
    assert result['revision'] == before['revision'] + 1


def test_pair_copy_preserves_exact_source_ordinal_effects_and_distinct_link_in_one_history_entry(bilingual):
    from editor_core.edit_commands import CopySourceClipsCommand
    from editor_core.av_links import validate_project
    suite, pid, before = pair(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, CopySourceClipsCommand(snapshots=before['clips'], at_seconds=2))
    copied = suite.get_project(pid)
    assert len(copied['clips']) == 4 and len(manager.describe_stack(pid)) == 1
    validate_project(copied)
    assert len({c['avLinkId'] for c in copied['clips']}) == 2
    originals = {c['clipId'] for c in before['clips']}
    new = {c['avLinkRole']: c for c in copied['clips'] if c['clipId'] not in originals}
    for a in before['clips']:
        b = new[a['avLinkRole']]
        ignored = {'clipId', 'avLinkId', 'createdAt', 'timelineStart', 'order'}
        assert {k:v for k,v in a.items() if k not in ignored} == {k:v for k,v in b.items() if k not in ignored}
        assert b['timelineStart'] == 2
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == copied['clips']


def test_unlink_one_bad_relation_does_not_require_repairing_unrelated_bad_relation_first(bilingual):
    suite, pid, first = pair(bilingual)
    _, _, second = pair(bilingual, atSeconds=1.2)
    raw = json.loads(suite._project_path(pid).read_bytes())
    first_ids = {c['clipId'] for c in first['clips']}
    second_audio = next(c['clipId'] for c in second['clips'] if c['clipId'] not in first_ids and c['avLinkRole'] == 'audio')
    for c in raw['clips']:
        if c['clipId'] == first['clips'][1]['clipId']:
            c['avLinkId'] = 'a'*32
        elif c['clipId'] == second_audio:
            c['avLinkId'] = 'b'*32
    suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    selected = first['clips'][0]['clipId']
    result = suite.unlink_source_av(pid, selected, second['revision'])
    assert len(result['clips']) == 4
    assert not next(c for c in result['clips'] if c['clipId'] == selected).get('avLinkId')
    unrelated = [c for c in raw['clips'] if c['clipId'] != selected]
    assert [c for c in result['clips'] if c['clipId'] != selected] == unrelated


@pytest.mark.parametrize('damage', ['orphan', 'wrong_role', 'empty_link', 'structured_link', 'structured_role'])
def test_repairing_damaged_link_is_one_undoable_redoable_action(bilingual, damage):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    raw = json.loads(suite._project_path(pid).read_bytes())
    if damage == 'orphan':
        raw['clips'][1]['avLinkId'] = 'e' * 32
    elif damage == 'wrong_role':
        raw['clips'][1]['avLinkRole'] = 'video'
    elif damage == 'structured_role':
        raw['clips'][1]['avLinkRole'] = ['audio']
    else:
        for clip in raw['clips']:
            clip['avLinkId'] = '' if damage == 'empty_link' else ['invalid-link']
    suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    damaged = suite.get_project(pid)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=before['clips'][0]['clipId']))
    repaired = suite.get_project(pid)
    assert len(manager.describe_stack(pid)) == 1
    assert len(repaired['clips']) == 2
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == damaged['clips']
    assert manager.can_redo(pid) and not manager.can_undo(pid)
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == repaired['clips']
    assert manager.can_undo(pid) and not manager.can_redo(pid)


def test_unlink_history_preserves_independent_members_effects_and_new_assembly(bilingual):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    selected = before['clips'][0]['clipId']
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=selected))
    suite.patch_clip(pid, selected, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], volume=.3))
    _, _, later = pair(bilingual, atSeconds=3)
    original_ids = {c['clipId'] for c in before['clips']}
    later_clips = [c for c in later['clips'] if c['clipId'] not in original_ids]
    for action in (manager.undo, manager.redo):
        action(pid)
        current = suite.get_project(pid)
        assert [c for c in current['clips'] if c['clipId'] not in original_ids] == later_clips
        assert next(c for c in current['clips'] if c['clipId'] == selected)['volume'] == .3
    assert all('avLinkId' not in c for c in current['clips'] if c['clipId'] in original_ids)


@pytest.mark.parametrize('change', ['move', 'new_member', 'relation_field'])
def test_unlink_history_conflict_preserves_project_bytes_and_stacks(bilingual, change):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    _, _, with_neighbor = pair(bilingual, atSeconds=3)
    manager = EditCommandManager(suite, get_history(suite))
    selected = before['clips'][0]['clipId']
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=selected))
    if change == 'move':
        suite.patch_clip(pid, selected, ClipPatch(expectedRevision=suite.get_project(pid)['revision'], timelineStart=.5))
    else:
        raw = json.loads(suite._project_path(pid).read_bytes())
        if change == 'new_member':
            original_ids = {c['clipId'] for c in before['clips']}
            other = next(c for c in raw['clips'] if c['clipId'] not in original_ids)
            other['avLinkId'] = before['clips'][0]['avLinkId']
        else:
            next(c for c in raw['clips'] if c['clipId'] == selected)['avLinkRole'] = 'audio'
        suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        manager.undo(pid)
    assert error.value.code in {'HISTORY_CONFLICT', 'INVALID_AV_LINK'}
    assert suite._project_path(pid).read_bytes() == data
    assert manager.can_undo(pid) and not manager.can_redo(pid)
    assert len(manager.describe_stack(pid)) == 1
    assert len(with_neighbor['clips']) == 4


@pytest.mark.parametrize('lock', ['clip', 'track'])
def test_unlink_history_respects_current_locks_and_can_retry_after_unlock(bilingual, lock):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    selected = before['clips'][0]['clipId']
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=selected))
    def set_locked(value):
        revision = suite.get_project(pid)['revision']
        if lock == 'clip':
            suite.patch_clip(pid, selected, ClipPatch(expectedRevision=revision, locked=value))
        else:
            suite.patch_track(pid, 'video', TrackPatch(expectedRevision=revision, locked=value))
    set_locked(True)
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        manager.undo(pid)
    assert error.value.code in {'CLIP_LOCKED', 'TRACK_LOCKED'}
    assert suite._project_path(pid).read_bytes() == data
    assert manager.can_undo(pid) and not manager.can_redo(pid)
    set_locked(False)
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    manager.redo(pid)
    assert all('avLinkId' not in c for c in suite.get_project(pid)['clips'])


@pytest.mark.parametrize('direction', ['undo', 'redo'])
def test_unlink_history_disk_failure_keeps_action_available(bilingual, monkeypatch, direction):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    from editor_core import storage
    suite, pid, before = pair(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=before['clips'][0]['clipId']))
    if direction == 'redo':
        manager.undo(pid)
    data = suite._project_path(pid).read_bytes()
    def fail_write(*args, **kwargs):
        raise OSError('Falha de disco controlada no histórico A/V')
    with monkeypatch.context() as patch:
        patch.setattr(storage, '_atomic_json', fail_write)
        with pytest.raises(OSError, match='Falha de disco'):
            getattr(manager, direction)(pid)
    assert suite._project_path(pid).read_bytes() == data
    assert manager.can_undo(pid) == (direction == 'undo')
    assert manager.can_redo(pid) == (direction == 'redo')
    getattr(manager, direction)(pid)
    assert manager.can_redo(pid) == (direction == 'undo')


def test_public_restore_cannot_reintroduce_damaged_links_using_history_exception(bilingual):
    from editor_core.common import ProjectRestore
    suite, pid, _ = pair(bilingual)
    damaged = suite._load_project(pid)
    damaged['clips'][1]['avLinkRole'] = 'video'
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite.restore_project(pid, ProjectRestore(expectedRevision=damaged['revision'], project=damaged))
    assert error.value.code == 'INVALID_AV_LINK'
    assert suite._project_path(pid).read_bytes() == data


@pytest.mark.parametrize('tamper', ['extra_field', 'missing_member', 'mismatched_reference'])
def test_unlink_history_rejects_malformed_changes_atomically(bilingual, tamper):
    from copy import deepcopy
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    history = get_history(suite)
    manager = EditCommandManager(suite, history)
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=before['clips'][0]['clipId']))
    change = deepcopy(history._undo[pid][-1]['before']['avUnlinkChange'])
    if tamper == 'extra_field':
        change['clips'][0]['value']['volume'] = 0
    elif tamper == 'missing_member':
        change['clips'].pop()
    else:
        change['reference']['clips'][0]['avLinkId'] = 'e' * 32
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        suite._restore_av_unlink_history(pid, suite.get_project(pid)['revision'], change)
    assert error.value.code == 'INVALID_PROJECT'
    assert suite._project_path(pid).read_bytes() == data
    assert manager.can_undo(pid) and not manager.can_redo(pid)


def test_repair_history_with_other_damaged_groups_keeps_every_unrelated_member(bilingual):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    _, _, later = pair(bilingual, atSeconds=3)
    raw = json.loads(suite._project_path(pid).read_bytes())
    original_ids = {c['clipId'] for c in before['clips']}
    for c in raw['clips']:
        if c['avLinkRole'] == 'audio':
            c['avLinkId'] = ('a' if c['clipId'] in original_ids else 'b') * 32
    suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    selected = before['clips'][0]['clipId']
    original = suite.get_project(pid)['clips']
    unrelated = [c for c in original if c['clipId'] != selected]
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=selected))
    repaired = suite.get_project(pid)['clips']
    for action, expected in ((manager.undo, original), (manager.redo, repaired)):
        action(pid)
        current = suite.get_project(pid)['clips']
        assert current == expected
        assert [c for c in current if c['clipId'] != selected] == unrelated
    assert len(later['clips']) == 4


def test_unlink_history_refuses_wrong_sequence_and_retries_in_original(bilingual):
    from editor_core.common import SequenceCreate, SequenceOpen
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    original_sequence = before['activeSequenceId']
    manager = EditCommandManager(suite, get_history(suite))
    manager.execute(pid, UnlinkSourceAVCommand(clip_id=before['clips'][0]['clipId']))
    created = suite.create_sequence(pid, SequenceCreate(expectedRevision=suite.get_project(pid)['revision'], name='Outra'))
    other = next(s['sequenceId'] for s in created['sequences'] if s['sequenceId'] != original_sequence)
    suite.open_sequence(pid, SequenceOpen(expectedRevision=created['revision'], sequenceId=other))
    data = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError) as error:
        manager.undo(pid)
    assert error.value.code == 'HISTORY_CONFLICT'
    assert suite._project_path(pid).read_bytes() == data
    assert manager.can_undo(pid) and not manager.can_redo(pid)
    suite.open_sequence(pid, SequenceOpen(expectedRevision=suite.get_project(pid)['revision'], sequenceId=original_sequence))
    manager.undo(pid)
    current = suite.get_project(pid)
    assert current['clips'] == before['clips']
    assert len(current['sequences']) == 2 and current['activeSequenceId'] == original_sequence


@pytest.mark.parametrize('change', ['member', 'new_group', 'track_context'])
def test_explicit_unlink_exception_never_allows_changed_or_new_damaged_groups(bilingual, change):
    from copy import deepcopy
    suite, pid, _ = pair(bilingual)
    raw = json.loads(suite._project_path(pid).read_bytes())
    raw['clips'][1]['avLinkRole'] = 'video'
    suite._project_path(pid).write_text(json.dumps(raw), encoding='utf-8')
    data = suite._project_path(pid).read_bytes()
    before = suite._load_project(pid)
    candidate = deepcopy(before)
    if change == 'member':
        candidate['clips'][0]['volume'] = .5
    elif change == 'new_group':
        candidate['clips'][1]['avLinkId'] = 'f'*32
    else:
        candidate['tracks'][0]['name'] = 'Mudou o contexto da faixa'
    with pytest.raises(EditorSuiteError) as error:
        suite._save_project(candidate, av_unlink_before=before)
    assert error.value.code == 'INVALID_AV_LINK'
    assert suite._project_path(pid).read_bytes() == data


def test_relation_validation_and_expansion_scan_large_clip_list_only_linearly(bilingual):
    from copy import deepcopy
    from editor_core.av_links import validate_project, expand_ids
    suite, pid, _ = pair(bilingual)
    project = suite._load_project(pid)
    templates = project['clips']
    class CountedClips(list):
        scans = 0
        def __iter__(self):
            self.scans += 1
            return super().__iter__()
    clips = CountedClips()
    selected = []
    for n in range(1000):
        for member, original in enumerate(templates):
            c = deepcopy(original)
            c.update(clipId=f'{2*n+member:032x}', avLinkId=f'{n:032x}', timelineStart=n*2)
            clips.append(c)
            selected.append(c['clipId'])
    project['clips'] = clips
    validate_project(project)
    assert clips.scans <= 3
    clips.scans = 0
    assert set(expand_ids(project, selected)) == set(selected)
    assert clips.scans <= 3


@pytest.mark.parametrize('preview', [False, True])
@pytest.mark.parametrize('operation', ['split', 'unlink'])
def test_split_history_reopen_and_real_output_preserve_picture_and_audio_once(bilingual, tmp_path, record_property, preview, operation):
    from editor_core.edit_commands import UnlinkSourceAVCommand
    suite, pid, before = pair(bilingual)
    manager = EditCommandManager(suite, get_history(suite))
    command = (SplitClipCommand(clip_id=before['clips'][0]['clipId'], at_seconds=.6) if operation == 'split'
               else UnlinkSourceAVCommand(clip_id=before['clips'][0]['clipId']))
    manager.execute(pid, command)
    manager.undo(pid)
    assert suite.get_project(pid)['clips'] == before['clips']
    manager.redo(pid)
    project = suite.get_project(pid)
    out = tmp_path / ('linked-split-preview.mp4' if preview else 'linked-split-480p.mp4')
    command, _ = suite._render_command(project, out, profile='quality', encoder='cpu', work_dir=tmp_path,
        preview=preview, spec={'resolutionDivisor':2} if preview else {'resolution': '480p', 'compatibilityPreset':'tvbox480', 'fps':10})
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    probe = json.loads(subprocess.run([suite.ffprobe, '-v','error','-count_frames','-show_streams','-show_format',
        '-of','json',str(out)], check=True, capture_output=True, timeout=30).stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    assert (video['height'], int(video['nb_read_frames'])) == (360 if preview else 480, 12)
    assert len([s for s in probe['streams'] if s['codec_type'] == 'audio']) == 1
    pcm = subprocess.run([suite.ffmpeg,'-v','error','-i',str(out),'-map','0:a:0','-ar','16000','-ac','1',
        '-f','f32le','pipe:1'], check=True, capture_output=True, timeout=30).stdout
    samples = np.frombuffer(pcm, dtype='<f4')
    assert abs(peak(samples,16000)-660) < 4
    assert .075 < np.sqrt(np.mean(samples[4000:12000] ** 2)) < .105
    for at in (.2, .8):
        rgb = subprocess.run([suite.ffmpeg, '-v', 'error', '-ss', str(at), '-i', str(out),
            '-frames:v', '1', '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'],
            check=True, capture_output=True, timeout=30).stdout
        assert len(rgb) == 3 and rgb[0] > 180 and rgb[1] < 30 and rgb[2] < 30
        chunk = samples[round((at-.15)*16000):round((at+.15)*16000)]
        assert abs(peak(chunk, 16000)-660) < 5
    subprocess.run([suite.ffmpeg,'-v','error','-xerror','-i',str(out),'-f','null','-'],check=True,capture_output=True,timeout=30)
    record_property('linked_output', str(out))
    record_property('linked_ffprobe', json.dumps(probe))


@pytest.mark.parametrize('temporal', [{'speed':2}, {'reverse':True}, {'freeze':True},
    {'speedRamp':[{'t':0, 'speed':1}, {'t':.4, 'speed':2}]}])
def test_split_and_trim_temporal_maps_keep_both_members_and_original_source(temporal, bilingual):
    from editor_core.temporal_map import ClipTimeMap
    from editor_core.av_links import validate_project
    suite, pid, p = pair(bilingual)
    p = suite.patch_clip(pid, p['clips'][1]['clipId'], ClipPatch(expectedRevision=p['revision'], **temporal))
    original = ClipTimeMap.from_clip(p['clips'][0])
    at = original.output_duration / 2
    p = suite.split_clip(pid, p['clips'][0]['clipId'], ClipSplit(expectedRevision=p['revision'], atSeconds=at))
    validate_project(p)
    for c in p['clips']:
        mapping = ClipTimeMap.from_clip(c)
        for ratio in (.1, .5, .9):
            t = mapping.output_duration * ratio
            assert mapping.source_at(t) == pytest.approx(original.source_at(c['timelineStart'] + t), abs=2e-6)
    head = next(c for c in p['clips'] if c['timelineStart'] == 0)
    p = suite.trim_clip_edge(pid, head['clipId'], ClipEdgeTrim(expectedRevision=p['revision'], edge='start', atSeconds=.1))
    validate_project(p)
    for c in p['clips']:
        mapping = ClipTimeMap.from_clip(c)
        for ratio in (.1, .5, .9):
            t = mapping.output_duration * ratio
            assert mapping.source_at(t) == pytest.approx(original.source_at(c['timelineStart'] + t), abs=2e-6)


def test_vfr_2997_pair_trim_history_cached_preview_and_export_keep_picture_audio_and_gap(bilingual, tmp_path, record_property):
    from PySide6.QtGui import QGuiApplication
    from editor_core.common import ProjectCreate, PreviewCreate
    from editor_core.edit_commands import EdgeTrimCommand
    from tests.test_sync_lock_render import wait_job
    app = QGuiApplication.instance() or QGuiApplication([])
    suite, _, _, _ = bilingual
    origin = tmp_path / 'VFR dual 29,97.mkv'
    inputs = []
    for color in ('red', 'blue'):
        inputs += ['-f', 'lavfi', '-i', f'color=c={color}:s=320x240:r=30000/1001:d=1']
    inputs += ['-f', 'lavfi', '-i', 'sine=frequency=440:duration=2']
    for hz in (660, 880):
        inputs += ['-f', 'lavfi', '-i', f'sine=frequency={hz}:duration=1']
    def run(args):
        return subprocess.run(args, check=True, capture_output=True, timeout=60).stdout
    run([suite.ffmpeg, '-v', 'error', '-y', *inputs, '-filter_complex',
        '[0:v][1:v]concat=n=2:v=1:a=0,select=not(mod(n\\,3))+not(mod(n\\,7))[v];[3:a][4:a]concat=n=2:v=0:a=1[a]',
        '-map', '[v]', '-map', '2:a', '-map', '[a]', '-fps_mode', 'vfr', '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(origin)])
    pts = json.loads(run([suite.ffprobe, '-v', 'error', '-select_streams', 'v', '-show_frames',
        '-show_entries', 'frame=best_effort_timestamp_time', '-of', 'json', str(origin)]))
    times = [float(f['best_effort_timestamp_time']) for f in pts['frames']]
    assert len({round(b-a, 3) for a,b in zip(times, times[1:], strict=False)}) >= 3
    pid = suite.create_project(ProjectCreate(name='VFR vinculado', width=320, height=240, fps=30000/1001))['projectId']
    asset = suite.add_local_file(pid, origin)
    p = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'], audioTrackId='voice', audioStream=1, sourceStart=.2, sourceEnd=1.8))
    manager = EditCommandManager(suite, get_history(suite))
    cid = p['clips'][0]['clipId']
    manager.execute(pid, SplitClipCommand(clip_id=cid, at_seconds=.8))
    manager.execute(pid, EdgeTrimCommand(clip_id=cid, edge='end', at_seconds=.6))
    expected = suite.get_project(pid)['clips']
    manager.undo(pid)
    manager.redo(pid)
    assert suite.get_project(pid)['clips'] == expected
    preview = suite.start_preview(pid, PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],
        resolutionDivisor=1, segmentCache=True, sourceKey='a'*32))
    meta = wait_job(suite, preview['jobId'])['result']['preview']
    preview_path = suite._preview_dir(pid) / meta['filename']
    output = tmp_path / 'vfr-linked-480p.mp4'
    command, _ = suite._render_command(suite.get_project(pid), output, profile='quality', encoder='cpu',
        work_dir=tmp_path, spec={'resolution':'480p', 'compatibilityPreset':'tvbox480', 'fps':30})
    run(command)
    for name, path in (('preview', preview_path), ('export', output)):
        probe = json.loads(run([suite.ffprobe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))
        assert len([s for s in probe['streams'] if s['codec_type'] == 'audio']) == 1
        assert float(probe['format']['duration']) == pytest.approx(1.6, abs=1/30)
        pcm = np.frombuffer(run([suite.ffmpeg, '-v', 'error', '-i', str(path), '-map', '0:a:0',
            '-ar', '16000', '-ac', '1', '-f', 'f32le', 'pipe:1']), dtype='<f4')
        for at, color, hz in ((.25, 0, 660), (.7, None, 0), (1.15, 2, 880)):
            pixels = run([suite.ffmpeg, '-v', 'error', '-ss', str(at), '-i', str(path), '-frames:v', '1',
                '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'])
            assert len(pixels) == 3
            if color is None:
                assert max(pixels) < 8
                assert np.max(np.abs(pcm[round(.65*16000):round(.75*16000)])) < .01
            else:
                assert pixels[color] > 180 and sum(pixels) - pixels[color] < 60
                chunk = pcm[round((at-.15)*16000):round((at+.15)*16000)]
                assert abs(peak(chunk, 16000)-hz) < 5
                assert .075 < np.sqrt(np.mean(chunk**2)) < .105
        run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'])
        record_property(f'vfr_{name}', str(path))
        record_property(f'vfr_{name}_probe', json.dumps(probe))
    record_property('vfr_origin_pts', json.dumps(times))
    assert app is not None
