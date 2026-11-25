"""Flattened copies own their parent clock and captured attributes."""
import copy
from pathlib import Path
import pytest
from tests.test_timeline_edicao import ctl as shared_ctl, _video
from editor_suite import ClipCreate, ClipPatch, SequenceNest, SequenceFlatten
from editor_core.group_composition import composition_context

ctl = shared_ctl


def seed(ctl):
    suite, controller, pid = ctl
    aid = _video(suite, pid, 'composedcopy', 8)
    p = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video', assetId=aid, sourceStart=0, sourceEnd=2))
    p = suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video',
        assetId=aid, sourceStart=2, sourceEnd=4, timelineStart=2))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p['revision'], clipIds=[c['clipId'] for c in p['clips']]))
    p = suite.patch_clip(pid, p['clips'][0]['clipId'], ClipPatch(expectedRevision=p['revision'], volume=.25,
        keyframes={'volume': [{'t': 0, 'v': .2}, {'t': 4, 'v': .8}]}))
    p = suite.flatten_sequence(pid, SequenceFlatten(expectedRevision=p['revision'], clipId=p['clips'][0]['clipId']))
    controller.refresh()
    return suite, controller, pid, p


@pytest.mark.parametrize('fragment', [False, True])
def test_copy_owns_composition_and_preserves_the_inherited_clock(ctl, fragment):
    suite, controller, pid, p = seed(ctl)
    original = copy.deepcopy(p['compositionGroups'][0])
    members = p['clips'][1:] if fragment else p['clips']
    expected_child, expected_parent = composition_context(original, members)
    controller.selectClip(members[0]['clipId'])
    for c in members[1:]:
        controller.addToSelection(c['clipId'])
    assert controller.copySelected()
    before = suite.get_project(pid)
    index = controller.historyIndex
    assert controller.pasteAt(10)
    after = suite.get_project(pid)
    assert after['revision'] == before['revision']+1 and controller.historyIndex == index+1
    assert len(after['compositionGroups']) == 2
    assert next(g for g in after['compositionGroups'] if g['groupId'] == original['groupId']) == original
    copies = [c for c in after['clips'] if c['clipId'] not in {x['clipId'] for x in before['clips']}]
    copied_gid = copies[0]['compositionGroupIds'][-1]
    assert copied_gid != original['groupId'] and all(c['compositionGroupIds'][-1] == copied_gid for c in copies)
    child, parent = composition_context(next(g for g in after['compositionGroups'] if g['groupId'] == copied_gid), copies)
    assert parent['timelineStart'] == 10
    assert parent['volume']==expected_parent['volume']
    if fragment:
        assert (parent['sourceStart'],parent['sourceEnd'],parent['duration'])==(2,4,2)
        assert [p['t'] for p in parent['keyframes']['volume']]==[0,2]
        assert [p['v'] for p in parent['keyframes']['volume']]==pytest.approx([.5,.8])
    else:
        for key in ('keyframes','sourceStart','sourceEnd','duration'):assert parent[key]==expected_parent[key]
    assert [c['timelineStart'] for c in child['clips']] == [c['timelineStart'] for c in expected_child['clips']]
    assert controller.undoLast()['ok'] and suite.get_project(pid)['clips'] == before['clips']
    assert suite.get_project(pid)['compositionGroups'] == before['compositionGroups']
    assert controller.redoLast()['ok'] and suite.get_project(pid)['clips'] == after['clips']
    assert suite.get_project(pid)['compositionGroups'] == after['compositionGroups']


def test_paste_keeps_the_parent_snapshot_from_copy_time(ctl):
    suite, controller, pid, p = seed(ctl)
    for i, c in enumerate(p['clips']):
        (controller.selectClip if i == 0 else controller.addToSelection)(c['clipId'])
    assert controller.copySelected()
    gid = p['compositionGroups'][0]['groupId']
    suite.patch_composition_group(pid, gid, ClipPatch(expectedRevision=p['revision'], volume=.75))
    controller.refresh()
    assert controller.pasteAt(10)
    groups = suite.get_project(pid)['compositionGroups']
    assert len(groups) == 2
    assert next(g for g in groups if g['groupId'] == gid)['parent']['volume'] == .75
    assert next(g for g in groups if g['groupId'] != gid)['parent']['volume'] == .25


def test_duplicate_creates_an_independent_owner(ctl):
    suite, controller, pid, p = seed(ctl)
    for i, c in enumerate(p['clips']):
        (controller.selectClip if i == 0 else controller.addToSelection)(c['clipId'])
    assert controller.duplicateSelected()
    after = suite.get_project(pid)
    copies = [c for c in after['clips'] if c['clipId'] in controller.selectedClipIds]
    assert len(copies) == len(p['clips'])
    assert copies[0]['compositionGroupIds'][-1] != p['clips'][0]['compositionGroupIds'][-1]
    assert len(after['compositionGroups']) == 2
    from editor_core.composition_views import composition_view_model
    model=composition_view_model(suite._load_project(pid),copies[0]['compositionGroupIds'][-1])
    assert [v['timelineStart'] for v in model['views']]==[4,6]
    assert [c['timelineStart'] for c in copies]==[0,2]


def test_hierarchical_composition_reads_and_retains_long_filter_scripts(tmp_path):
    from editor_core.group_composition import command_graph, merge
    graph = '[0:v]'+','.join(['null']*1800)+'[child]'
    script = tmp_path/'filha com acento ç.ffgraph'
    script.write_text(graph, encoding='utf-8')
    child = ['ffmpeg', '-hide_banner', '-y', '-i', 'real.mkv', '-filter_complex_script', str(script), '-map', '[child]', 'unused.mp4']
    parent = ['ffmpeg', '-hide_banner', '-y', '-i', 'virtual.mkv', '-filter_complex', '[0:v]null[parent]', '-map', '[parent]', 'out.mp4']
    assert command_graph(child).filters == graph
    command = merge(parent, {'virtual.mkv': child}, work_dir=tmp_path)
    assert '-filter_complex_script' in command
    merged = command_graph(command)
    assert merged.inputs == [['-i', 'real.mkv']] and merged.outputs == {'v': 'parent'}
    assert '[group0_child]null[parent]' in merged.filters and len(merged.filters) > 8000


def test_preview_cache_keeps_long_graphs_off_the_command_line_without_overwriting(tmp_path):
    from editor_core.preview_cache import cache_command
    graph = '[0:v]'+','.join(['null']*1800)+'[v];[0:a]anull[a]'
    script = tmp_path/'original.ffgraph'
    script.write_text(graph, encoding='utf-8')
    command = ['ffmpeg', '-hide_banner', '-y', '-i', 'real.mkv', '-filter_complex_script', str(script),
        '-map', '[v]', '-map', '[a]', '-c:a', 'aac', '-f', 'mp4', 'unused.mp4']
    cached = cache_command(command, 30, tmp_path/'cache.nut', split=False)
    new_script = Path(cached[cached.index('-filter_complex_script')+1])
    assert new_script != script and script.read_text(encoding='utf-8') == graph
    assert '[a]aformat=' in new_script.read_text(encoding='utf-8')
    assert cached[cached.index('-c:a')+1] == 'pcm_s16le' and len(' '.join(cached)) < 2000
