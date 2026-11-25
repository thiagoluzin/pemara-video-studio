"""ROOT fade context remains private while selected source members stay live."""
import copy
import uuid
import pytest
from tests.test_composition_view_edits import suite as shared_suite,fixture
from editor_core.group_composition import mapped_flatten_group,composition_context
from editor_core.composition_views import composition_view_model
from editor_core.render_graph import normalize_transition
from editor_core.composition_support import support_records

suite=shared_suite


def seed(suite,previous_group=False):
    pid,t,_=fixture(suite);p=suite._load_project(pid);g=p['compositionGroups'][0]
    g['timelineOrigin']=2;g['parent'].update(timelineStart=2,transitionIn=normalize_transition(dict(type='fade',duration=.3)))
    for c in p['clips']:c['timelineStart']+=2
    bg=copy.deepcopy(p['clips'][0]);bg.update(clipId=uuid.uuid4().hex,timelineStart=0);bg.pop('compositionGroupIds')
    if previous_group:
        child=dict(clips=[bg],tracks=copy.deepcopy(p['tracks']),settings=copy.deepcopy(p['settings']))
        parent=copy.deepcopy(g['parent']);parent.update(timelineStart=0,sourceStart=0,sourceEnd=2,duration=2,transitionIn=None)
        other,members=mapped_flatten_group(child,parent);p['clips'].extend(members);p['compositionGroups'].append(other)
    else:p['clips'].append(bg)
    suite._save_project(p);t.refresh();cid=min((c for c in p['clips'] if (c.get('compositionGroupIds') or [None])[-1]==g['groupId']),key=lambda c:c['timelineStart'])['clipId']
    return pid,t,cid,g['groupId']


@pytest.mark.parametrize('previous_group',[False,True])
def test_live_member_cut_and_private_neighbor_snapshot(suite,previous_group):
    pid,t,cid,gid=seed(suite,previous_group)
    try:
        p=suite._load_project(pid);t.selectClip(cid);messages=[];t.infoOccurred.connect(messages.append)
        assert t.copySelected() and 'contexto de transição' in messages[-1]
        assert t.pasteAt(6)
        q=suite._load_project(pid);new=next(g for g in q['compositionGroups'] if g['groupId'] not in {x['groupId'] for x in p['compositionGroups']})
        copies=[c for c in q['clips'] if (c.get('compositionGroupIds') or [None])[-1]==new['groupId']]
        assert len(copies)==1 and len(copies[0]['compositionGroupIds'])==2
        model=composition_view_model(q,new['groupId']);assert len(model['views'])==1
        assert {v['clipId'] for v in model['views']}=={copies[0]['clipId']}
        assert (model['timelineStart'],model['timelineEnd'])==pytest.approx((6,7.5))
        assert list(support_records({'compositionGroups':[new]}))
        assert '_clipboardWindow' not in str(new)
        child,parent=composition_context(new,copies)
        inner=child['compositionGroups'][-1]
        assert inner['parent']['transitionIn'] and not parent['transitionIn']
        assert all(l['volume']==1 and not l.get('trackMatte') for l in child['tracks'])
        # The physical member remains editable through the ordinary mapped path.
        row=model['views'][0];assert t.splitCompositionView(copies[0]['clipId'],row['viewId'],6.5,model['contextToken'])
        changed=suite._load_project(pid)
        assert len([c for c in changed['clips'] if (c.get('compositionGroupIds') or [None])[-1]==new['groupId']])==2
        assert [c for c in changed['clips'] if c['clipId'] in {x['clipId'] for x in p['clips']}]==p['clips']
        assert t.undoLast().get('ok') and suite._load_project(pid)['clips']==q['clips']
        assert t.redoLast().get('ok') and suite._load_project(pid)['clips']==changed['clips']
    finally:t.deleteLater()


def test_paste_uses_captured_root_neighbor_even_after_source_edit(suite):
    pid,t,cid,gid=seed(suite)
    try:
        t.selectClip(cid);assert t.copySelected();captured=copy.deepcopy(t._clipboard_compositions)
        p=suite._load_project(pid)
        bg=next(c for c in p['clips'] if not c.get('compositionGroupIds'));bg['volume']=.123
        suite._save_project(p);t.refresh();assert t.pasteAt(6)
        q=suite._load_project(pid);new=next(g for g in q['compositionGroups'] if g['groupId']!=gid)
        assert new['renderSupportClips'][0]['volume']==captured[0]['_clipboardWindow']['rootEnvelope']['support'][0]['volume']
        assert new['renderSupportClips'][0]['volume']!=.123
        assert t._clipboard_compositions==captured
    finally:t.deleteLater()
