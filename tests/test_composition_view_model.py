"""Identidade, tempo visivel e contexto da leitura QML de composicoes."""
import copy
import json
import pytest

from editor_core.common import EditorSuiteError
from editor_core.composition_views import composition_view_model, composition_view_point
from tests.test_composition_views import project
from tests.test_sequences import suite as shared_suite, _dois_clipes_aninhados

suite = shared_suite


def test_ramp_fragments_keep_one_member_identity_and_distinct_visible_clocks():
    p = project({'sourceStart': .5, 'sourceEnd': 3, 'duration': 2.5,
                 'speedRamp': [{'t': 0, 'speed': 1}, {'t': .5, 'speed': 2}]})
    before = copy.deepcopy(p)
    model = composition_view_model(p, 'g')
    rows = [v for v in model['views'] if v['clipId'] == 'a']
    assert len(rows) == 2 and len({v['viewId'] for v in rows}) == 2
    first = composition_view_point(p, 'g', rows[0]['viewId'], 10.25, model['contextToken'])
    second = composition_view_point(p, 'g', rows[1]['viewId'], 10.75, model['contextToken'])
    assert (first['memberOutputTime'], first['memberTimelineTime'], first['sourceTime']) == (.75, 10.75, 5.75)
    assert (second['memberOutputTime'], second['memberTimelineTime'], second['sourceTime']) == (1.5, 11.5, 6.5)
    rows[0]['label'] = 'UI may mutate its own copy'
    assert p == before


def test_reverse_points_use_the_contributor_clock():
    p = project({'reverse': True})
    model = composition_view_model(p, 'g')
    row = next(v for v in model['views'] if v['clipId'] == 'b')
    point = composition_view_point(p, 'g', row['viewId'], 10.5, model['contextToken'])
    assert point['memberOutputTime'] == 1
    assert point['memberTimelineTime'] == 12.5 and point['sourceTime'] == 21
    assert row['memberOutputEnd'] < row['memberOutputStart']


def test_freeze_can_be_displayed_but_has_no_invented_temporal_inverse():
    p = project({'sourceStart': 1.75, 'sourceEnd': 5.75, 'duration': 4, 'freeze': True})
    model = composition_view_model(p, 'g')
    assert len(model['views']) == 2 and model['timelineEnd'] == 14
    for row in model['views']:
        assert row['frozenContributor'] and not row['temporalInverseAvailable']
        with pytest.raises(EditorSuiteError) as error:
            composition_view_point(p, 'g', row['viewId'], 12, model['contextToken'])
        assert error.value.code == 'COMPOSITION_FROZEN_VIEW'


@pytest.mark.parametrize('change', ['revision', 'sequence', 'hidden-same-revision'])
def test_context_refuses_old_view_even_when_stable_view_id_is_reused(change):
    p = project();p.update(projectId='owner', activeSequenceId='root', revision=7)
    model = composition_view_model(p, 'g');row = model['views'][0]
    if change == 'revision':
        p['revision'] += 1
    elif change == 'sequence':
        p['activeSequenceId'] = 'another'
    else:
        p['clips'][0]['effects'] = [{'type': 'brightness', 'value': .2}]
    with pytest.raises(EditorSuiteError) as error:
        composition_view_point(p, 'g', row['viewId'], row['timelineStart'], model['contextToken'])
    assert error.value.code == 'COMPOSITION_VIEW_STALE'


def test_outside_members_remain_named_without_fake_visible_rows():
    p = project({'sourceStart': 2.5, 'sourceEnd': 3.5, 'duration': 1})
    p['clips'][0]['label'] = 'Handle outside'
    model = composition_view_model(p, 'g')
    assert [r['clipId'] for r in model['views']] == ['b']
    assert [(r['clipId'], r['label']) for r in model['outsideMembers']] == [('a', 'Handle outside')]
    assert len(p['clips']) == 2


def test_qml_read_and_reveal_do_not_write_or_add_history(suite):
    from PySide6.QtQml import QQmlEngine, QQmlExpression
    from desktop.controllers.timeline_controller import TimelineController
    from editor_core.group_composition import mapped_flatten_group
    from editor_suite import ClipPatch
    pid, p = _dois_clipes_aninhados(suite)
    parent = p['clips'][0]
    suite.patch_clip(pid, parent['clipId'], ClipPatch(expectedRevision=p['revision'], sourceStart=.5, sourceEnd=3, reverse=True))
    raw = suite._load_project(pid);parent = raw['clips'][0]
    child = next(s for s in raw['sequences'] if s['sequenceId'] == parent['sequenceId'])
    group, members = mapped_flatten_group(child, parent)
    raw['clips'] = members;raw['compositionGroups'] = [group]
    suite._save_project(raw)
    timeline = TimelineController(suite);timeline.setProjectId(pid)
    engine = QQmlEngine();engine.rootContext().setContextProperty('timeline', timeline)
    seeks = [];timeline.compositionViewSeekRequested.connect(seeks.append)
    try:
        before = suite._load_project(pid);history = copy.deepcopy(suite.list_history(pid))
        cid = members[0]['clipId']
        expression = QQmlExpression(engine.rootContext(), None, 'timeline.compositionMemberViews('+json.dumps(cid)+')')
        returned = expression.evaluate();assert not expression.hasError(), expression.error().toString()
        model = returned[0] if isinstance(returned, tuple) else returned
        if hasattr(model, 'toVariant'):
            model = model.toVariant()
        assert model['ok'] and len(model['views']) == 2
        row = next(v for v in model['views'] if v['clipId'] == members[1]['clipId'])
        assert timeline.revealCompositionView(cid, row['viewId'], model['contextToken'])
        assert timeline.selectedClipId == row['clipId'] and timeline.playhead == row['timelineStart']
        assert seeks == [row['timelineStart']]
        assert suite._load_project(pid) == before and suite.list_history(pid) == history
        suite.patch_clip(pid, members[0]['clipId'], ClipPatch(expectedRevision=before['revision'], volume=.4))
        old_cursor = timeline.playhead
        assert not timeline.revealCompositionView(cid, row['viewId'], model['contextToken'])
        assert timeline.playhead == old_cursor
        assert seeks == [row['timelineStart']]
        timeline.refresh()
        fresh = timeline.compositionMemberViews(cid)
        assert fresh['ok'] and fresh['contextToken'] != model['contextToken']
    finally:
        timeline.deleteLater()
        engine.deleteLater()
