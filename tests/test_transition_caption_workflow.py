"""Edit boundaries and real shared history for transitions and caption styles."""
import subprocess
import pytest
from PySide6.QtGui import QGuiApplication
from editor_suite import (EditorSuite,ProjectCreate,ClipCreate,ClipPatch,TrackCreate,TrackPatch,
                          EditorSuiteError,CaptionImport,CaptionExport)
from desktop.controllers.timeline_controller import TimelineController
from desktop.controllers.caption_controller import CaptionController
from copilot.task_groups import get_history
from editor_core.transition_edit import transition_status
from editor_core.caption_edit import capture_default

@pytest.fixture(scope='module')
def source(tmp_path_factory):
    from app.bootstrap import resolve_ffmpeg
    path=tmp_path_factory.mktemp('transition-source')/'Á fonte.mkv'
    subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','lavfi','-i','color=red:s=160x90:r=30:d=2','-f','lavfi','-i','sine=frequency=660:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(path)],check=True,capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    return path

@pytest.fixture
def scene(tmp_path,source):
    QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'editor');pid=suite.create_project(ProjectCreate(name='Workflow'))['projectId'];aid=suite.add_local_file(pid,source)['assetId']
    yield suite,pid,aid
    suite.shutdown()

def rev(s,p):return s.get_project(p)['revision']
def videos(scene,at=1):
    s,p,aid=scene
    for start in (0,at):out=s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='video',assetId=aid,sourceStart=0,sourceEnd=1,timelineStart=start))
    return out['clips'][0]['clipId'],out['clips'][1]['clipId']
def ctl(scene):
    s,p,_=scene;c=TimelineController(s);c.setProjectId(p);return c
def caption(scene):
    s,p,_=scene;out=s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='caption',text='Ação\nsegunda linha',duration=1,timelineStart=.2))
    c=CaptionController(s);c.setProjectId(p);return c,next(x['clipId'] for x in out['clips'] if x['track']=='caption')

@pytest.mark.parametrize('reason',['first','gap','oversize'])
def test_new_invalid_transition_refuses_disk_and_history(scene,reason):
    s,p,_=scene;a,b=videos(scene,2 if reason=='gap' else 1);c=ctl(scene);target=a if reason=='first' else b
    raw=s._project_path(p).read_bytes();errors=[];c.errorOccurred.connect(errors.append)
    assert not c.setClipTransition(target,'cross_dissolve',4 if reason=='oversize' else .4,'','end','linear')
    assert errors and s._project_path(p).read_bytes()==raw and not get_history(s).can_undo(p)
    with pytest.raises(EditorSuiteError):s.patch_clip(p,target,ClipPatch(expectedRevision=rev(s,p),transitionIn=dict(type='fade',duration=4 if reason=='oversize' else .4)))
    assert s._project_path(p).read_bytes()==raw


def test_clip_creation_uses_the_same_transition_guard(scene):
    s,p,aid=scene;raw=s._project_path(p).read_bytes()
    def create(at,duration):
        return s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='video',assetId=aid,
            sourceStart=0,sourceEnd=1,timelineStart=at,transitionIn=dict(type='fade',duration=duration)))
    with pytest.raises(EditorSuiteError):create(0,.4)
    assert s._project_path(p).read_bytes()==raw
    s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='video',assetId=aid,sourceStart=0,sourceEnd=1))
    raw=s._project_path(p).read_bytes()
    for at,duration in [(2,.4),(1,4)]:
        with pytest.raises(EditorSuiteError):create(at,duration)
        assert s._project_path(p).read_bytes()==raw
    after=create(1,.4);assert after['clips'][1]['transitionIn']['duration']==.4

def test_transition_limit_uses_output_speed_and_concrete_lane(scene):
    s,p,aid=scene;a,b=videos(scene);s.patch_clip(p,b,ClipPatch(expectedRevision=rev(s,p),speed=2))
    out=s.add_track(p,TrackCreate(expectedRevision=rev(s,p),kind='video'));other=next(t['trackId'] for t in out['tracks'] if t['kind']=='video' and t['trackId']!='video')
    s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='video',trackId=other,assetId=aid,sourceStart=0,sourceEnd=2,timelineStart=.5))
    assert transition_status(s.get_project(p),b)['maximumDuration']==pytest.approx(.45)
    c=ctl(scene);assert c.setClipTransition(b,'fade',.4,'','center','linear')
    assert c.clipTransitionStatus(b)['effectiveDuration']==pytest.approx(.4)
    get_history(s).undo(s,p);assert not s.get_project(p)['clips'][1].get('transitionIn')

def test_legacy_transition_kept_but_effective_duration_is_truthful(scene):
    s,p,_=scene;_,b=videos(scene);project=s._load_project(p)
    next(c for c in project['clips'] if c['clipId']==b)['transitionIn']=dict(type='fade',duration=4)
    s._save_project(project);raw=s._project_path(p).read_bytes();c=ctl(scene)
    assert c.clipTransition(b)['duration']==4
    state=c.clipTransitionStatus(b)
    assert state['effectiveDuration']==pytest.approx(.95) and '0.950' in state['reason']
    assert s._project_path(p).read_bytes()==raw

def test_default_style_history_preserves_later_independent_clip(scene):
    s,p,_=scene;c,_=caption(scene);history=get_history(s);before=capture_default(s.get_project(p))
    assert c.setDefaultCaptionStyle(dict(fontSize=.08,position='top')) and history.can_undo(p)
    after=capture_default(s.get_project(p))
    added=s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='text',text='Independente',duration=1))['clips']
    history.undo(s,p);assert capture_default(s.get_project(p))==before and s.get_project(p)['clips']==added
    history.redo(s,p);assert capture_default(s.get_project(p))==after and s.get_project(p)['clips']==added

def test_default_style_conflict_refuses_without_advancing_history(scene):
    s,p,_=scene;c,_=caption(scene);history=get_history(s)
    assert c.setDefaultCaptionStyle(dict(fontSize=.08))
    s.set_default_caption_style(p,dict(fontSize=.09),rev(s,p));raw=s._project_path(p).read_bytes()
    with pytest.raises(EditorSuiteError) as exc:history.undo(s,p)
    assert exc.value.code=='CAPTION_STYLE_CONFLICT' and s._project_path(p).read_bytes()==raw and history.can_undo(p)

@pytest.mark.parametrize('blocked',['clip','track','missing','malformed'])
def test_caption_style_targets_validate_atomically(scene,blocked):
    s,p,_=scene;c,cid=caption(scene)
    if blocked=='clip':s.patch_clip(p,cid,ClipPatch(expectedRevision=rev(s,p),locked=True))
    if blocked=='track':s.patch_track(p,'caption',TrackPatch(expectedRevision=rev(s,p),locked=True))
    ids=[cid,'missing'] if blocked=='missing' else 'broken json' if blocked=='malformed' else [cid]
    raw=s._project_path(p).read_bytes()
    with pytest.raises(EditorSuiteError):s.set_caption_style(p,ids,dict(fontSize=.1),rev(s,p))
    assert s._project_path(p).read_bytes()==raw and not get_history(s).can_undo(p)
    if blocked in ('clip','track'):
        assert not c.setCaptionStyle([cid],dict(fontSize=.1)) and s._project_path(p).read_bytes()==raw

def test_clip_caption_style_is_one_history_step_and_reversible(scene):
    s,p,_=scene;c,cid=caption(scene);before=s.get_project(p)['clips'];history=get_history(s)
    assert c.setCaptionStyle([cid],dict(fontSize=.08,alignment='left',position='top',safeArea=True))
    after=s.get_project(p)['clips'];assert len(history._undo[p])==1 and after!=before
    history.undo(s,p);assert s.get_project(p)['clips']==before
    history.redo(s,p);assert s.get_project(p)['clips']==after


def test_caption_style_normalization_and_hard_line_breaks_are_stable():
    from editor_core.caption_style import normalize_caption_style,_fit_text
    style=normalize_caption_style(dict(fontSize=.08,position='top'))
    assert normalize_caption_style(style)==style
    fitted,_=_fit_text('Ação, café\nSão Paulo',dict(fontsize='h*0.08'),854,480)
    assert fitted=='Ação, café\nSão Paulo'


def test_apply_all_style_is_atomic_with_default_and_one_undo(scene):
    s,p,_=scene;c,_=caption(scene);history=get_history(s);before=s.get_project(p)
    assert c.applyCaptionStyle(dict(fontSize=.08,position='top'))
    after=s.get_project(p);assert len(history._undo[p])==1 and after['revision']==before['revision']+1
    history.undo(s,p);restored=s.get_project(p)
    assert restored['clips']==before['clips'] and capture_default(restored)==capture_default(before)
    history.redo(s,p);redone=s.get_project(p)
    assert redone['clips']==after['clips'] and capture_default(redone)==capture_default(after)


def test_apply_all_locked_caption_does_not_change_default(scene):
    s,p,_=scene;c,cid=caption(scene);s.patch_clip(p,cid,ClipPatch(expectedRevision=rev(s,p),locked=True))
    raw=s._project_path(p).read_bytes();assert not c.applyCaptionStyle(dict(fontSize=.1))
    assert s._project_path(p).read_bytes()==raw and not get_history(s).can_undo(p)


def test_render_caption_hard_lines_font_and_safe_block_match_files(scene,tmp_path):
    s,p,aid=scene;s.add_clip(p,ClipCreate(expectedRevision=rev(s,p),track='video',assetId=aid,sourceStart=0,sourceEnd=2))
    c,cid=caption(scene);assert c.setCaptionStyle([cid],dict(font='verdana',fontSize=.08,position='bottom',safeArea=True))
    args,_=s._render_command(s.get_project(p),tmp_path/'out.mp4',profile='480p',encoder='cpu',work_dir=tmp_path)
    paths=sorted(tmp_path.glob('text_*.txt'))
    assert [path.read_text(encoding='utf-8') for path in paths]==['Ação','segunda linha']
    graph=' '.join(str(x) for x in args)
    assert 'verdana.ttf' in graph.lower() and graph.count('drawtext=')==2

@pytest.mark.parametrize('fmt',['srt','vtt','ass','ssa'])
def test_fractional_multiline_caption_exports_at_format_precision(scene,tmp_path,fmt):
    s,p,_=scene
    text='1\n00:00:00,230 --> 00:00:01,470\nAção, café\nSão Paulo\n'
    s.import_captions(p,CaptionImport(expectedRevision=rev(s,p),filename='Á.srt',content=text))
    target=tmp_path/f'Saída á.{fmt}';s.export_captions(p,CaptionExport(filename=target.name,destination=str(target)))
    data=target.read_text(encoding='utf-8-sig')
    assert 'Ação, café' in data and 'São Paulo' in data
    if fmt=='srt':assert '00:00:00,230 --> 00:00:01,470' in data
    elif fmt=='vtt':assert '00:00:00.230 --> 00:00:01.470' in data
    else:assert '0:00:00.23,0:00:01.47' in data and r'Ação, café\NSão Paulo' in data
