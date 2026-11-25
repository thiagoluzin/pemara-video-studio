"""Opening legacy data must not turn malformed sequences into a blank timeline."""
import json
from copy import deepcopy
import pytest
from tests.test_project_legacy_open import saved as saved,write
from editor_suite import EditorSuiteError,ProjectPatch


@pytest.mark.parametrize('mutation',[
    {'sequences':{'lost':'sequence payload'}},
    {'activeSequenceId':'missing-child'},
    {'sequences':[{'sequenceId':'main'},{'sequenceId':'main','clips':[]}]},
    {'sequences':[{'clips':[]}]},
    {'sequences':[{'sequenceId':'main','clips':{'lost':'clip payload'}}]},
    {'revision':True},
])
def test_malformed_project_rejects_open_and_edit_without_normalizing_disk(saved,mutation):
    suite,pid,path=saved
    before=write(path,lambda doc:doc.update(deepcopy(mutation)))
    with pytest.raises(EditorSuiteError):suite.get_project(pid)
    with pytest.raises(EditorSuiteError):suite.patch_project(pid,ProjectPatch(expectedRevision=1,name='Must not overwrite'))
    assert path.read_bytes()==before


def test_recovery_does_not_offer_sanitized_malformed_newer_snapshot(saved):
    suite,pid,path=saved
    suite.patch_project(pid,ProjectPatch(expectedRevision=1,name='Valid snapshot'))
    good=json.loads(path.read_bytes());bad=deepcopy(good)
    bad['revision']=3;bad['sequences']={'lost':'legacy sequence'}
    backup=path.parent/'history/r000003.json';backup.write_text(json.dumps(bad),encoding='utf-8')
    before=backup.read_bytes();path.write_bytes(b'{broken')
    recovery=suite.project_recovery_info(pid)
    assert recovery['available'] and recovery['revision']==2
    assert backup.read_bytes()==before and path.read_bytes()==b'{broken'
