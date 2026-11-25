"""Concrete preset identity, parameter and structural ordering regressions."""
import copy
import pytest
from editor_core.presets import Preset,PRESETS,apply_preset,preset_from_stack
from desktop.controllers.timeline_controller import TimelineController
from editor_core.render_graph import normalize_effects

def test_applied_presets_get_independent_editable_effect_ids_without_aliases():
    preset=Preset('saved','Saved','effect',{'effects':[{'id':'same','type':'pixelate','params':{'size':12}}]},builtin=False)
    before=copy.deepcopy(preset.campos)
    first=apply_preset(preset)['effects'];second=apply_preset(preset,atual={'effects':first},modo='acrescentar')['effects']
    assert len({e['id'] for e in second})==2
    assert second[0]['id']==first[0]['id'] and second[1]['id']!=first[0]['id']
    second[1]['params']['size']=32
    assert dict(preset.campos)==before and first[0]['params']['size']==12
    assert apply_preset(PRESETS['pixelizar'])['effects'][0].get('id')

def test_legacy_effects_have_stable_distinct_ids_before_the_first_edit():
    clip={'clipId':'old','effects':[{'type':'brightness','value':.1},{'type':'brightness','value':.2},{'id':'duplicate','type':'blur','value':1},{'id':'duplicate','type':'blur','value':2}]}
    before=copy.deepcopy(clip)
    a=TimelineController._efeitos_do_clipe(clip);b=TimelineController._efeitos_do_clipe(clip)
    assert a==b and all(e.get('id') for e in a) and len({e['id'] for e in a})==4
    assert clip==before

@pytest.mark.parametrize('mode',['substituir','acrescentar'])
def test_preset_cannot_put_an_effect_after_a_structural_one(mode):
    if mode=='substituir':preset=Preset('bad','Bad','effect',{'effects':[{'type':'reverse'},{'type':'pixelate'}]})
    else:preset=PRESETS['pixelizar']
    with pytest.raises(ValueError,match='ultimo'):
        apply_preset(preset,atual={'effects':[{'type':'reverse'}]},modo=mode)

def test_saving_an_invalid_structural_stack_is_refused():
    with pytest.raises(ValueError,match='ultimo'):
        preset_from_stack([{'type':'reverse'},{'type':'pixelate'}],label='Invalid')

def test_registry_saturation_parameter_uses_the_same_value_as_legacy_storage():
    assert normalize_effects([{'type':'saturation','params':{'value':1.3}}])==[{'type':'saturation','value':1.3}]


@pytest.fixture
def master_project(tmp_path):
    from app.bootstrap import create_suite,shutdown_suite
    from editor_suite import ProjectCreate
    from editor_core.edit_commands import EditCommandManager
    from copilot.task_groups import TaskHistory
    from PySide6.QtGui import QImage
    suite=create_suite(tmp_path/'data');pid=suite.create_project(ProjectCreate(name='Master'))['projectId']
    path=tmp_path/'image.png';image=QImage(32,32,QImage.Format.Format_RGB32);image.fill(0xffff0000);assert image.save(str(path))
    aid=suite.add_local_file(pid,path)['assetId'];manager=EditCommandManager(suite,TaskHistory())
    try:yield suite,pid,aid,manager,path
    finally:shutdown_suite(suite)

def test_master_effect_history_coalesces_and_preserves_later_assets_and_edits(master_project):
    from editor_core.edit_commands import SetMasterEffectsCommand
    from editor_suite import AssetMetadataPatch,ClipCreate
    suite,pid,aid,manager,path=master_project
    def state():return next(a for a in suite.get_project(pid)['assets'] if a['assetId']==aid)
    def effects(value):return [{'id':'effect','type':'gaussian_blur','params':{'sigma':value}}]
    manager.execute(pid,SetMasterEffectsCommand(asset_id=aid,effects=effects(4)))
    for value in (1,2):manager.execute(pid,SetMasterEffectsCommand(asset_id=aid,effects=effects(value),coalesce_key='parameter',gesture_token='same-gesture'))
    assert len(manager.describe_stack(pid))==2
    suite.set_asset_metadata(pid,aid,AssetMetadataPatch(expectedRevision=suite.get_project(pid)['revision'],favorite=True))
    from PySide6.QtGui import QImage
    other=path.with_name('later.png');image=QImage(32,32,QImage.Format.Format_RGB32);image.fill(0xff0000ff);assert image.save(str(other))
    later=suite.add_local_file(pid,other)['assetId'];assert later!=aid
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='text',text='Later',duration=1))
    retained=copy.deepcopy(suite.get_project(pid)['clips'])
    manager.undo(pid);assert state()['masterEffects']==effects(4)
    manager.undo(pid);assert 'masterEffects' not in state()
    assert state()['favorite'] is True and any(a['assetId']==later for a in suite.get_project(pid)['assets']) and suite.get_project(pid)['clips']==retained
    manager.redo(pid);manager.redo(pid);assert state()['masterEffects']==effects(2)
    assert state()['favorite'] is True and suite.get_project(pid)['clips']==retained

def test_master_effect_undo_refuses_a_conflicting_later_change_without_losing_history(master_project):
    from editor_core.edit_commands import SetMasterEffectsCommand
    from editor_core.common import EditorSuiteError
    suite,pid,aid,manager,_path=master_project
    original=[{'id':'effect','type':'gaussian_blur','params':{'sigma':4}}]
    manager.execute(pid,SetMasterEffectsCommand(asset_id=aid,effects=original))
    suite.set_master_effects(pid,aid,suite.get_project(pid)['revision'],[{'type':'gaussian_blur','params':{'sigma':9}}])
    before=suite.get_project(pid)
    with pytest.raises(EditorSuiteError,match='mudaram'):manager.undo(pid)
    assert suite.get_project(pid)==before and manager.can_undo(pid)
    suite.set_master_effects(pid,aid,before['revision'],original)
    manager.undo(pid);manager.redo(pid)
    assert next(a for a in suite.get_project(pid)['assets'] if a['assetId']==aid)['masterEffects']==original


def test_importing_an_invalid_structural_order_has_a_clear_error():
    from editor_core.presets import validate_preset
    result=validate_preset({'pvsPreset':1,'id':'bad','label':'Bad','kind':'effect','campos':{'effects':[{'type':'reverse'},{'type':'pixelate'}]}})
    assert not result['ok'] and 'ultimo' in result['erros'][0]
