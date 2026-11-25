"""Advanced color controls, optional-field history and cancellable reference edits."""
import hashlib
import subprocess
import threading
import time
from pathlib import Path
import pytest
from PySide6.QtCore import QCoreApplication,QThread
from PySide6.QtGui import QGuiApplication
from editor_suite import EditorSuite,ProjectCreate,GradePatch,ClipCreate,ClipPatch,ClipColorMatch,EditorSuiteError
from desktop.controllers.grade_controller import GradeController
from copilot.task_groups import get_history
from editor_core.grade_edit import capture_grade
from editor_core.grade_graph import grade_is_neutral

@pytest.fixture
def scene(tmp_path):
    QGuiApplication.instance() or QGuiApplication([])
    s=EditorSuite(tmp_path/'editor');pid=s.create_project(ProjectCreate(name='Cor',width=854,height=480,fps=30))['projectId'];c=GradeController(s);c.setProjectId(pid)
    yield s,pid,c
    c.shutdown();s.shutdown()

def rev(s,p):return s.get_project(p)['revision']
def spin(predicate):
    end=time.monotonic()+8
    while not predicate() and time.monotonic()<end:QCoreApplication.processEvents();time.sleep(.005)
    assert predicate()
def cube(path,rows=True):
    path.write_text('LUT_3D_SIZE 2\n'+('\n'.join(f'{r} {g} {b}' for b in (0,1) for g in (0,1) for r in (0,1)) if rows else '0 0 0')+'\n',encoding='utf-8');return path

@pytest.mark.parametrize('block',['curves','wheels','hslSecondary'])
def test_optional_blocks_add_remove_and_replay_without_losing_independent_fields(scene,block):
    s,p,c=scene;history=get_history(s);before=capture_grade(s.get_project(p))
    if block=='curves':assert c.setCurve('master',[[0,0],[.5,.7],[1,1]])
    elif block=='wheels':assert c.setWheel('lift','r',.2)
    else:assert c.setHsl('red','saturation',.2)
    after=capture_grade(s.get_project(p));assert block in after and len(history._undo[p])==1
    history.undo(s,p);assert capture_grade(s.get_project(p))==before
    history.redo(s,p);assert capture_grade(s.get_project(p))==after
    assert c.clearColorBlock(block) and block not in s.get_project(p)['grade']
    history.undo(s,p);assert capture_grade(s.get_project(p))==after
    history.redo(s,p);assert block not in s.get_project(p)['grade']

def test_reset_clears_all_color_blocks_and_exposure_but_not_clip_keyframes(scene,tmp_path):
    s,p,c=scene;p1=s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='text',text='Keep',duration=2))
    cid=p1['clips'][0]['clipId'];s.patch_clip(p,cid,ClipPatch(expectedRevision=rev(s,p),keyframes=dict(opacity=[dict(t=0,v=.2),dict(t=1,v=.8)])))
    assert c.setField('exposure',1) and c.setCurve('master',[[0,0],[.5,.7],[1,1]]) and c.setLut(str(cube(tmp_path/'Look.cube')))
    before=capture_grade(s.get_project(p));clips=s.get_project(p)['clips'];assert c.reset() and grade_is_neutral(s.get_project(p)['grade']) and s.get_project(p)['clips']==clips
    get_history(s).undo(s,p);assert capture_grade(s.get_project(p))==before and s.get_project(p)['clips']==clips
    get_history(s).redo(s,p);assert grade_is_neutral(s.get_project(p)['grade'])

@pytest.mark.parametrize('points',[[[0,0],[.5,.7],[.5,.2],[1,1]],[[0,0],[1,float('nan')]],[[1,1],[0,0]],[[0,0],[1,2]]])
def test_invalid_curve_has_no_write_or_history(scene,points):
    s,p,c=scene;raw=s._project_path(p).read_bytes();assert not c.setCurve('master',points)
    assert s._project_path(p).read_bytes()==raw and not get_history(s).can_undo(p)

def test_curve_gesture_refuses_project_switch(scene):
    s,p,c=scene;assert c.beginGesture('curves');other=s.create_project(ProjectCreate(name='Other'))['projectId'];c.setProjectId(other)
    raw=s._project_path(other).read_bytes();assert not c.setCurve('master',[[0,0],[.5,.7],[1,1]])
    assert s._project_path(other).read_bytes()==raw and not get_history(s).can_undo(p)

def test_exposure_has_real_ev_units_and_neutral_preset_clears_it(scene):
    s,p,c=scene;field=next(x for x in s.grade_options()['fields'] if x['key']=='exposure')
    assert field['unit']=='EV' and field['step']==.1 and (field['min'],field['max'])==(-3,3)
    assert c.setField('exposure',1) and s.get_project(p)['grade']['exposure']==1
    assert c.applyPreset('neutro') and s.get_project(p)['grade']['exposure']==0

def test_copy_paste_owns_lut_in_destination_and_undo_preserves_clips(scene,tmp_path):
    s,p,c=scene;src=cube(tmp_path/"LUT d'água [#,%];.cube");digest=hashlib.sha256(src.read_bytes()).hexdigest()
    assert c.setLut(src.as_uri()) and c.setLutIntensity(.4) and c.copyCorrection()
    original=s.get_project(p)['grade']['lut']['path'];other=s.create_project(ProjectCreate(name='Destination'))['projectId'];c.setProjectId(other)
    assert c.pasteCorrection();lut=s.get_project(other)['grade']['lut'];assert lut['path']!=original and lut['intensity']==.4 and lut['sha256']==digest
    assert hashlib.sha256(Path(lut['path']).read_bytes()).hexdigest()==digest and src.exists()
    get_history(s).undo(s,other);assert 'lut' not in s.get_project(other)['grade']
    get_history(s).redo(s,other);assert s.get_project(other)['grade']['lut']==lut

def test_copy_preserves_disabled_advanced_correction(scene):
    s,p,c=scene;assert c.setCurve('master',[[0,0],[.5,.7],[1,1]]) and c.setEnabled(False) and c.copyCorrection()
    other=s.create_project(ProjectCreate(name='Disabled copy'))['projectId'];c.setProjectId(other);assert c.pasteCorrection()
    grade=s.get_project(other)['grade'];assert not grade['enabled'] and 'curves' in grade

def test_creative_copy_and_reset_keep_sequence_conversion(scene):
    s,p,c=scene;assert c.setToneMap('wide_to_sdr') and c.setCurve('master',[[0,0],[.5,.7],[1,1]]) and c.copyCorrection()
    other=s.create_project(ProjectCreate(name='Other conversion'))['projectId'];s.set_grade(other,GradePatch(expectedRevision=1,enabled=True,toneMap='hdr_to_sdr'));c.setProjectId(other)
    assert c.pasteCorrection() and s.get_project(other)['grade']['toneMap']=='hdr_to_sdr'
    assert c.reset();grade=s.get_project(other)['grade'];assert grade['toneMap']=='hdr_to_sdr' and 'curves' not in grade

@pytest.mark.parametrize('kind',['missing','incomplete','one-dimensional'])
def test_bad_lut_refuses_without_project_write(scene,tmp_path,kind):
    s,p,c=scene;path=tmp_path/'Bad.cube'
    if kind=='incomplete':cube(path,False)
    if kind=='one-dimensional':path.write_text('LUT_1D_SIZE 2\n0 0 0\n1 1 1',encoding='utf-8')
    raw=s._project_path(p).read_bytes();assert not c.setLut(str(path))
    assert s._project_path(p).read_bytes()==raw and not get_history(s).can_undo(p)

def test_legacy_lut_filter_handles_apostrophe_brackets_comma_semicolon_and_space(tmp_path):
    from app.bootstrap import resolve_ffmpeg
    from editor_core.color_graph import lut_filters
    path=cube(tmp_path/"LUT d'água [#,%];.cube")
    graph=';'.join(lut_filters(path,video_label='[0:v]',out_label='[out]'))
    result=subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i','color=red:s=16x16:r=1:d=1','-filter_complex',graph,'-map','[out]','-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode==0,result.stderr
    assert len(result.stdout)==16*16*3 and result.stdout[0]>245 and result.stdout[1]<5

@pytest.mark.parametrize('intensity',[0,.25,.75])
def test_lut_intensity_weights_the_transformed_image(tmp_path,intensity):
    from app.bootstrap import resolve_ffmpeg
    from editor_core.color_graph import lut_filters
    path=tmp_path/'swap.cube';path.write_text('LUT_3D_SIZE 2\n'+'\n'.join(f'{b} {g} {r}' for b in (0,1) for g in (0,1) for r in (0,1))+'\n',encoding='utf-8')
    graph=';'.join(lut_filters(path,intensity=intensity,video_label='[0:v]',out_label='[out]'))
    v=subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i','color=red:s=16x16:r=1:d=1','-filter_complex',graph,'-map','[out]','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    assert v.returncode==0,v.stderr
    assert max(abs(a-b) for a,b in zip(v.stdout[:3],[255*(1-intensity),0,255*intensity],strict=True))<6

def test_curve_pointer_commits_one_guarded_history_step(scene):
    from PySide6.QtCore import QUrl,QPoint,QPointF,Qt,QObject
    from PySide6.QtQml import QQmlComponent
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest
    s,p,c=scene;assert c.setEnabled(True);history=get_history(s);history.clear_project(p)
    view=QQuickView();view.engine().rootContext().setContextProperty('colorController',c)
    component=QQmlComponent(view.engine());url=QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'desktop/qml/ColorCurveTest.qml'))
    component.setData(b'''import QtQuick
import QtQuick.Controls
Rectangle { width:400;height:260
ColorCurveEditor { anchors.fill:parent;points:colorController.colorBlocks.curves.master
onBegan:colorController.beginGesture("curves")
onCommitted:function(points){colorController.setCurve("master",points)}
onEnded:colorController.endGesture() }
}''',url)
    root=component.create();assert root is not None,[e.toString() for e in component.errors()]
    view.setContent(url,component,root);view.show();QCoreApplication.processEvents()
    try:
        pointer=root.findChild(QObject,'gradeCurvePointer');point=pointer.mapToScene(QPointF(pointer.width()*.5,pointer.height()*.4))
        QTest.mouseClick(view,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,QPoint(round(point.x()),round(point.y())))
        QCoreApplication.processEvents();curve=s.get_project(p)['grade']['curves']['master']
        assert len(curve)==3 and curve[1][0]==pytest.approx(.5,abs=.01) and curve[1][1]==pytest.approx(.6,abs=.01)
        assert len(history._undo[p])==1;history.undo(s,p);assert 'curves' not in s.get_project(p)['grade']
    finally:view.close();view.deleteLater();QCoreApplication.processEvents()

def test_external_lut_change_invalidates_preview_identity_without_revision(scene,tmp_path):
    from desktop.controllers.preview_controller import PreviewController
    from editor_core.grade_controls import lut_resource_state
    s,p,_=scene;path=cube(tmp_path/'Legacy.cube');s.set_grade(p,GradePatch(expectedRevision=rev(s,p),enabled=True,lut=dict(path=str(path))))
    project=s.get_project(p);ctl=PreviewController(s);before=ctl._fingerprint(project);resource=lut_resource_state(project)
    path.write_text(path.read_text(encoding='utf-8')+'# changed\n',encoding='utf-8')
    assert ctl._fingerprint(project)!=before and lut_resource_state(project)!=resource and rev(s,p)==project['revision']

def test_managed_lut_tampering_is_refused_but_disabled_grade_can_render(scene,tmp_path):
    from editor_core.grade_controls import validate_lut_resource
    s,p,c=scene;source=cube(tmp_path/'Original.cube');assert c.setLut(str(source))
    project=s.get_project(p);path=Path(project['grade']['lut']['path']);path.write_bytes(path.read_bytes()+b'# changed\n')
    with pytest.raises(EditorSuiteError) as exc:validate_lut_resource(s.get_project(p))
    assert exc.value.code=='LUT_RESOURCE_CHANGED' and source.exists()
    assert c.setEnabled(False);validate_lut_resource(s.get_project(p))

@pytest.fixture(scope='module')
def reference_source(tmp_path_factory):
    from app.bootstrap import resolve_ffmpeg
    path=tmp_path_factory.mktemp('color-reference')/'Reference.mkv'
    subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i',"color=0x78503c:s=160x90:r=30:d=2,drawbox=w=iw:h=ih:color=0x3c6478:t=fill:enable='gte(t,1)'",'-c:v','ffv1',str(path)],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    return path

def clips(scene,path):
    s,p,_=scene;aid=s.add_local_file(p,path)['assetId']
    for start in (0,1):project=s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='video',assetId=aid,sourceStart=start,sourceEnd=start+1,timelineStart=start,audioLinked=False))
    return [c['clipId'] for c in project['clips']]

def test_reference_uses_owned_worker_and_one_shared_history_step(scene,reference_source):
    s,p,c=scene;a,b=clips(scene,reference_source)
    s.patch_clip(p,a,ClipPatch(expectedRevision=rev(s,p),keyframes=dict(volume=[dict(t=0,v=.3),dict(t=1,v=.8)])))
    before=s.get_project(p)['clips'];threads=[]
    c.referenceStateChanged.connect(lambda:threads.append(QThread.currentThread()==QGuiApplication.instance().thread()))
    assert c.matchReference(a,b,1);spin(lambda:not c.referenceBusy)
    after=s.get_project(p)['clips'];effect=next(e for e in after[0]['effects'] if e['type']=='color_match')
    assert effect['params']['red']<1 and effect['params']['blue']>1 and all(threads)
    h=get_history(s);assert len(h._undo[p])==1;h.undo(s,p);assert s.get_project(p)['clips']==before
    h.redo(s,p);assert s.get_project(p)['clips']==after

@pytest.mark.parametrize('mode',['cancel','independent-edit','switch-project'])
def test_reference_wait_does_not_lock_editor_and_preserves_new_context(scene,reference_source,monkeypatch,mode):
    import editor_core.color_reference as reference
    from editor_core.edit_commands import EditCommandManager,AddTextClipCommand
    from engines.media.process import check_cancelled
    s,p,c=scene;a,b=clips(scene,reference_source);entered=threading.Event();release=threading.Event();original=reference.average_rgb
    def delayed(*args,**kwargs):
        entered.set()
        while not release.wait(.01):check_cancelled(kwargs.get('cancel_event'))
        return original(*args,**kwargs)
    monkeypatch.setattr(reference,'average_rgb',delayed)
    before=s.get_project(p)['clips'];assert c.matchReference(a,b,1) and entered.wait(2)
    if mode=='independent-edit':EditCommandManager(s,get_history(s)).execute(p,AddTextClipCommand(text='Independent',start=2,duration=1))
    elif mode=='switch-project':c.setProjectId(s.create_project(ProjectCreate(name='New context'))['projectId'])
    else:c.cancelReference()
    release.set();spin(lambda:all(not thread.is_alive() for thread in c._threads));QCoreApplication.processEvents()
    assert s.get_project(p)['clips'][:2]==before
    if mode=='independent-edit':assert s.get_project(p)['clips'][-1]['text']=='Independent'
    else:assert s.get_project(p)['clips']==before and not get_history(s).can_undo(p)

def test_reference_refuses_locked_target_before_measurement(scene,reference_source):
    s,p,_=scene;a,b=clips(scene,reference_source);s.patch_clip(p,a,ClipPatch(expectedRevision=rev(s,p),locked=True));raw=s._project_path(p).read_bytes()
    with pytest.raises(EditorSuiteError):s.color_match_clip(p,a,ClipColorMatch(expectedRevision=rev(s,p),referenceClipId=b))
    assert s._project_path(p).read_bytes()==raw

def test_reference_measurement_averages_decoded_rgb_before_reduction(reference_source):
    from app.bootstrap import resolve_ffmpeg
    from editor_core.color_graph import average_rgb
    v=subprocess.run([str(resolve_ffmpeg()),'-v','error','-i',str(reference_source),'-vf','format=rgb24','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,check=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    assert average_rgb(str(resolve_ffmpeg()),reference_source)==tuple(float(x) for x in v.stdout[:3])

def test_reference_ratios_apply_to_real_rgb_pixels():
    from app.bootstrap import resolve_ffmpeg
    from editor_core.effects_registry import _color_match_build
    graph=_color_match_build(dict(red=.5,green=1.25,blue=2))
    v=subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i','color=0x78503c:s=16x16:r=1:d=1','-vf',graph,'-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    assert v.returncode==0,v.stderr
    assert max(abs(a-b) for a,b in zip(v.stdout[:3],[60,100,120],strict=True))<5
