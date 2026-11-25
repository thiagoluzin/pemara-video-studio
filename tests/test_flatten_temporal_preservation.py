"""Achatar publico com ajustes/congelamento preserva imagem, relogio e historico via grupo mapped."""
import copy
import pytest

from editor_suite import ClipPatch, SequenceFlatten
from editor_core.common import EditorSuiteError
from editor_core.composition_views import project_composition_members
from editor_core.edit_commands import EditCommandManager, FlattenSequenceCommand
from editor_core.group_composition import mapped_flatten_group, composition_context
from tests.test_sequences import suite as shared_suite, _dois_clipes_aninhados

suite = shared_suite


@pytest.mark.parametrize('adjustment', [
    {'freeze': True},
    {'effects': [{'type': 'brightness', 'value': .15}]},
    {'keyframes': {'volume': [{'t': 0, 'v': .2}, {'t': 1, 'v': .8}]}},
], ids=['freeze', 'post-composite-effect', 'automation'])
def test_public_flatten_creates_mapped_composition_preserving_adjustments_and_history(suite, adjustment):
    from copilot.task_groups import get_history

    pid, p = _dois_clipes_aninhados(suite)
    cid = p['clips'][0]['clipId']
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p['revision'],
        sourceStart=.5, sourceEnd=1.5, **adjustment))
    before = copy.deepcopy(suite._load_project(pid))
    manager = EditCommandManager(suite, get_history(suite))
    flattened = manager.execute(pid, FlattenSequenceCommand(clip_id=cid))

    assert flattened['compositionGroups'] and len(flattened['compositionGroups']) == 1
    group = flattened['compositionGroups'][0]
    assert group['windowMode'] == 'mapped'
    assert not any(c.get('sequenceId') for c in flattened['clips'])
    assert len(flattened['clips']) == 2  # contribuinte fora da janela permanece preservado
    for key, expected in adjustment.items():
        if key == 'keyframes':
            points = group['parent']['keyframes']['volume']
            assert [(pt['t'], pt['v']) for pt in points] == [(pt['t'], pt['v']) for pt in expected['volume']]
        else:
            assert group['parent'][key] == expected

    projection = project_composition_members(suite._load_project(pid), group['groupId'])
    assert projection.views
    if adjustment.get('freeze'):
        assert all(v.frozen_contributor for v in projection.views)

    manager.undo(pid)
    undone = suite._load_project(pid)
    assert undone.get('clips') == before.get('clips')
    assert not undone.get('compositionGroups')
    assert undone.get('activeSequenceId') == before.get('activeSequenceId')
    assert [s['sequenceId'] for s in undone.get('sequences') or []] == [
        s['sequenceId'] for s in before.get('sequences') or []
    ]
    assert undone['sequences'][1]['clips'] == before['sequences'][1]['clips']
    manager.redo(pid)
    assert suite._load_project(pid)['compositionGroups'][0]['windowMode'] == 'mapped'


@pytest.mark.parametrize('lock_target', ['clip', 'track'])
def test_public_flatten_refuses_locked_clip_and_track_without_mutation(suite, lock_target):
    pid, p = _dois_clipes_aninhados(suite)
    cid = p['clips'][0]['clipId']
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p['revision'],
        sourceStart=.5, sourceEnd=1.5, effects=[{'type': 'brightness', 'value': .15}]))
    raw = suite._load_project(pid)
    if lock_target == 'clip':
        raw['clips'][0]['locked'] = True
    else:
        tid = raw['clips'][0]['trackId']
        next(t for t in raw['tracks'] if t['trackId'] == tid)['locked'] = True
    suite._save_project(raw)
    before = suite._load_project(pid)
    history = copy.deepcopy(suite.list_history(pid))
    with pytest.raises(EditorSuiteError) as error:
        suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=before['revision'], clipId=cid))
    assert error.value.code in ('CLIP_LOCKED', 'TRACK_LOCKED')
    assert suite._load_project(pid) == before
    assert suite.list_history(pid) == history


def test_mapped_preparation_keeps_hidden_contributors_and_independent_ownership(suite):
    pid, p = _dois_clipes_aninhados(suite)
    cid = p['clips'][0]['clipId']
    suite.patch_clip(pid, cid, ClipPatch(expectedRevision=p['revision'],
        sourceStart=.5, sourceEnd=1.5, freeze=True,
        effects=[{'type': 'brightness', 'value': .15}]))
    raw = suite._load_project(pid)
    parent = raw['clips'][0]
    child = next(s for s in raw['sequences'] if s['sequenceId'] == parent['sequenceId'])
    before = copy.deepcopy((parent, child))
    group, members = mapped_flatten_group(child, parent)
    restored, effective = composition_context(group, members)
    assert restored['clips'] == child['clips']
    assert len(restored['clips']) == 2  # segundo contribuinte fora da janela retido
    assert effective['freeze'] is True and effective['effects'] == parent['effects']
    assert effective['sourceStart'] == .5 and effective['sourceEnd'] == 1.5
    members[0]['volume'] = .123
    group['parent']['effects'][0]['value'] = .3
    assert (parent, child) == before
