"""Real encoded CPU motion, cancellation, cache, history and silent QML controls."""
import copy
import hashlib
import json
import subprocess
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QObject,QMetaObject,Qt
from PySide6.QtTest import QTest
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg
from editor_suite import ProjectCreate,ClipCreate,ClipPatch,RenderCreate,PreviewCreate
from editor_core.edit_commands import MotionAnalysisCommand
from editor_core.motion_analysis import correction,source_identity,normalize,track_frames
from desktop.controllers.timeline_controller import TimelineController
from tests.test_commands_desktop import stage as stage
from tests.test_nested_render import wait_job,run


@pytest.fixture()
def source(tmp_path):
    rng=np.random.default_rng(537);base=rng.integers(20,235,(180,320,3),dtype=np.uint8)
    base=cv2.GaussianBlur(base,(3,3),.7)
    cv2.rectangle(base,(120,65),(200,115),(20,200,250),-1)
    cv2.putText(base,'PVS',(125,96),cv2.FONT_HERSHEY_SIMPLEX,.6,(220,20,25),2)
    frames=[];matrices=[]
    for n in range(60):
        angle=1.2*np.sin(n*.55);scale=1+.009*np.sin(n*.4)
        m=cv2.getRotationMatrix2D((160,90),angle,scale)
        m[:,2]+=np.array([5*np.sin(n*1.4),3*np.sin(n*1.1)])
        frames.append(cv2.warpAffine(base,m,(320,180),borderMode=cv2.BORDER_REFLECT));matrices.append(m)
    path=tmp_path/'shaky.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','320x180','-r','30','-i','pipe:0',
        '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(path)],input=np.stack(frames).tobytes(),capture_output=True,check=True,timeout=30)
    return path,base,matrices


def setup(suite,source):
    pid=suite.create_project(ProjectCreate(name='Movimento CPU',width=854,height=480,fps=30))['projectId']
    a=suite.add_local_file(pid,source[0]);p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=a['assetId']))
    return pid,p['clips'][0]['clipId']


def analyze(suite,pid,cid):
    return wait_job(suite,suite.start_motion_analysis(pid,cid,[.1,.1,.8,.8])['jobId'])['result']


def wait(predicate):
    for _ in range(1500):
        if predicate():return
        QTest.qWait(20)
    assert predicate()


def test_real_similarity_cache_fixed_smooth_and_crop_budget(tmp_path,source):
    suite=create_suite(tmp_path/'suite')
    try:
        pid,cid=setup(suite,source);r=analyze(suite,pid,cid);data=r['trajectory']
        assert len(data['points'])==60 and data['confidence']>.9
        for point,expected in zip(data['points'],source[2],strict=True):
            assert abs(point['x']-expected[0,2])<.7
            assert abs(point['y']-expected[1,2])<.7
            assert abs(point['a']-expected[0,0])<.006
        assert analyze(suite,pid,cid)['reused']
        assert not suite.get_project(pid)['clips'][0].get('motionStabilization')
        fixed=dict(data,mode='fixed',maxZoom=1.5)
        _,full=correction(fixed);_,limited=correction(dict(fixed,maxZoom=1.01))
        assert 1.02<full['zoom']<1.5 and not full['borderRisk']
        assert limited['zoom']==1.01 and limited['borderRisk']
        maps0,s0=correction(dict(data,smoothing=0));maps1,s1=correction(dict(data,smoothing=1))
        assert s0['zoom']<1.03<s1['zoom']
        assert np.max(np.abs(np.array(maps0[0]['m'])-[1,0,0,0,1,0]))<.02
        cache=next((suite._project_dir(pid)/'motion-cache').glob('*.json'))
        record=json.loads(cache.read_text());record['analysis']['points'][3]['x']+=9;cache.write_text(json.dumps(record))
        assert not analyze(suite,pid,cid)['reused']
        cache.write_text('{broken')
        assert not analyze(suite,pid,cid)['reused']
    finally:shutdown_suite(suite)


def test_stale_locked_source_and_range_refuse_without_writing(tmp_path,source):
    suite=create_suite(tmp_path/'suite')
    try:
        pid,cid=setup(suite,source);r=analyze(suite,pid,cid)
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],volume=.25))
        with pytest.raises(ValueError,match='revisão'):suite.apply_motion_analysis(pid,cid,r['trajectory'],suite.get_project(pid)['revision'],r['context'])
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],locked=True))
        before=suite.get_project(pid)
        with pytest.raises(ValueError,match='Destrave'):suite.apply_motion_analysis(pid,cid,r['trajectory'],before['revision'])
        assert suite.get_project(pid)==before
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=before['revision'],locked=False))
        r=analyze(suite,pid,cid);path=suite._asset_local_path(suite.get_project(pid),r['trajectory']['assetId']);path.touch()
        before=suite.get_project(pid)
        with pytest.raises(ValueError,match='mídia mudou'):suite.apply_motion_analysis(pid,cid,r['trajectory'],before['revision'])
        assert suite.get_project(pid)==before
        data=copy.deepcopy(r['trajectory']);data['points'][2]['a']=float('nan')
        with pytest.raises(ValueError):normalize(data)
    finally:shutdown_suite(suite)


def test_cancel_during_hash_does_not_publish(tmp_path,source,monkeypatch):
    import editor_core.motion_analysis as motion
    suite=create_suite(tmp_path/'suite');entered=threading.Event();resume=threading.Event();original=motion.source_identity
    def delayed(path,check=lambda:None):
        entered.set();assert resume.wait(5);check();return original(path,check)
    try:
        pid,cid=setup(suite,source);monkeypatch.setattr(motion,'source_identity',delayed)
        job=suite.start_motion_analysis(pid,cid,[.1,.1,.8,.8]);assert entered.wait(5)
        suite.cancel_job(job['jobId']);resume.set()
        wait(lambda:suite.get_job(job['jobId'])['status']=='canceled')
        wait(lambda:not suite.job_service.processes)
        assert not suite.get_project(pid)['clips'][0].get('motionStabilization')
        assert not list((suite._project_dir(pid)/'motion-cache').glob('*.json'))
    finally:resume.set();shutdown_suite(suite)


def test_tracking_loss_refuses_instead_of_inventing_path():
    rng=np.random.default_rng(4);first=rng.integers(0,255,(90,160),dtype=np.uint8)
    with pytest.raises(ValueError,match='perdido|ambíguo'):
        track_frames([first,np.zeros_like(first)],160,90,0,[0,0,1,1],lambda:None,lambda n:None)


def test_full_hash_detects_middle_change_with_same_metadata(tmp_path):
    import os
    path=tmp_path/'source.bin';path.write_bytes(b'x'*300000);stat=path.stat();before=source_identity(path)
    with path.open('r+b') as f:f.seek(150000);f.write(b'y')
    os.utime(path,ns=(stat.st_atime_ns,stat.st_mtime_ns));after=source_identity(path)
    assert before['sample']==after['sample'] and before['sha256']!=after['sha256']


def render(suite,pid,folder):
    wait_job(suite,suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',profile='quality',compatibilityPreset='tvbox480',outputDir=str(folder)))['jobId'])
    return next(folder.glob('*.mp4'))


def frames(path):
    return np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(path),'-an','-vf','scale=320:180','-pix_fmt','bgr24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,180,320,3)


def jitter(images):
    ref=cv2.cvtColor(images[0],cv2.COLOR_BGR2GRAY);mask=np.zeros_like(ref);mask[25:155,40:280]=255
    points=cv2.goodFeaturesToTrack(ref,200,.01,5,mask=mask);distance=[]
    for image in images:
        gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);new,st,_=cv2.calcOpticalFlowPyrLK(ref,gray,points,None)
        valid=st.ravel()>0;m,_=cv2.estimateAffinePartial2D(points[valid],new[valid])
        distance.append(np.linalg.norm(m@np.array([160,90,1.])-[160,90]))
    return float(np.sqrt(np.mean(np.square(distance))))


def test_media_history_undo_redo_preview_trim_and_reopen(tmp_path,source,monkeypatch):
    suite=create_suite(tmp_path/'suite');ctl=TimelineController(suite)
    original_command=suite._render_command;commands=[]
    def captured(*args,**kwargs):
        result=original_command(*args,**kwargs);cmd=result[0]
        entry=dict(project=args[0],command=cmd)
        for flag in ('-filter_complex_script','-/filter_complex'):
            if flag in cmd:entry['graph']=Path(cmd[cmd.index(flag)+1]).read_text()
        commands.append(entry);(tmp_path/'commands.json').write_text(json.dumps(commands,indent=2))
        return result
    monkeypatch.setattr(suite,'_render_command',captured)
    try:
        pid,cid=setup(suite,source);ctl.setProjectId(pid);ctl.selectClip(cid)
        before=render(suite,pid,tmp_path/'before');r=analyze(suite,pid,cid);data=dict(r['trajectory'],mode='fixed',maxZoom=1.5)
        assert ctl._execute(MotionAnalysisCommand(clip_id=cid,trajectory=data,context=r['context']))
        fixed=render(suite,pid,tmp_path/'fixed');after=suite.get_project(pid)
        assert ctl.undoLast()['ok'];undo=render(suite,pid,tmp_path/'undo')
        assert not suite.get_project(pid)['clips'][0].get('motionStabilization')
        assert ctl.redoLast()['ok'];redo=render(suite,pid,tmp_path/'redo')
        preview=wait_job(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1))['jobId'])['result']['preview']
        preview=suite._preview_dir(pid)/preview['filename'];retained=tmp_path/'preview-retained.mp4';retained.write_bytes(preview.read_bytes())
        images=frames(fixed);original=frames(before);pre=frames(retained)
        assert len(images)==len(pre)==len(original)==60
        raw_jitter=jitter(original);fixed_jitter=jitter(images)
        assert raw_jitter>2 and fixed_jitter<.65 and fixed_jitter<raw_jitter*.2,(raw_jitter,fixed_jitter)
        assert float(np.mean(np.abs(images.astype(float)-pre.astype(float))))<8
        for file in [before,fixed,undo,redo,retained]:
            pcm=np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')
            freq=np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(np.abs(np.fft.rfft(pcm)))]
            assert abs(freq-660)<1
            run([resolve_ffmpeg(),'-v','error','-i',str(file),'-f','null','-'])
        # The recorded negative produced different lossy decodes from identical
        # product commands. Do not assert a diagnosed encoder cause or bitwise
        # identity; check exact commands/graphs/model and actual encoded motion.
        assert commands[0]['command'][:-1]==commands[2]['command'][:-1]
        assert commands[1]['graph']==commands[3]['graph']
        assert abs(jitter(frames(undo))-raw_jitter)<.5
        assert jitter(frames(redo))<.65
        assert suite.get_project(pid)['clips'][0]['motionStabilization']==data
        reopened=create_suite(suite.root)
        try:assert reopened.get_project(pid)['clips'][0]['motionStabilization']==after['clips'][0]['motionStabilization']
        finally:shutdown_suite(reopened)
        # Source-time correction survives trim and retiming; external preview seeks are disabled.
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],sourceStart=.4,sourceEnd=1.6,speed=2))
        trimmed=render(suite,pid,tmp_path/'trimmed');assert 17<=len(frames(trimmed))<=19
        report=dict(rawJitterPx=raw_jitter,stabilizedJitterPx=fixed_jitter,summary=correction(data)[1],retained=[dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in [before,fixed,undo,redo,retained,trimmed]])
        (tmp_path/'motion-media-proof.json').write_text(json.dumps(report,indent=2))
    finally:ctl.motion.cancel();ctl.autoReframe.cancel();ctl.sourceFrames.shutdown();shutdown_suite(suite)


def test_panel_analyze_review_apply_remove_and_undo(stage,source):
    suite=stage['suite'];pid,cid=setup(suite,source);ctl=stage['timelineController'];ctl.setProjectId(pid);ctl.selectClip(cid)
    button=stage['win'].findChild(QObject,'motionAnalyze');assert button
    assert QMetaObject.invokeMethod(button,'clicked',Qt.DirectConnection)
    wait(lambda:not ctl.motion.busy);assert ctl.motion.ready,ctl.motion.message
    assert ctl.motion.configure('fixed',.7,True,1.5);assert not ctl.motion.summary['borderRisk']
    assert ctl.motion.apply();assert suite.get_project(pid)['clips'][0]['motionStabilization']['mode']=='fixed'
    assert ctl.motion.loadApplied();assert ctl.motion.remove();assert ctl.undoLast()['ok']
    assert suite.get_project(pid)['clips'][0]['motionStabilization']
    assert not [w for w in stage['warnings'] if 'MotionPanel' in w or 'motion_controller' in w],stage['warnings']
    ctl.motion.cancel();ctl.sourceFrames.shutdown()
