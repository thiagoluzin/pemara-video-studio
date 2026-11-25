"""Auto Reframe: arquivo real, alvo móvel, revisão, cache e publicação atômica."""
import json
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtTest import QTest
from editor_suite import ProjectCreate, ClipCreate, ClipPatch, RenderCreate, PreviewCreate
from app.bootstrap import create_suite, shutdown_suite, resolve_ffmpeg, resolve_ffprobe
from desktop.controllers.timeline_controller import TimelineController
from tests.test_nested_render import wait_job, run
from tests.test_commands_desktop import stage as stage, evaluate
from editor_core.auto_reframe import normalize


def wait(predicate, seconds=30):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if predicate():return
        QTest.qWait(20)
    assert predicate()


@pytest.fixture()
def source(tmp_path):
    ff=resolve_ffmpeg();path=tmp_path/'moving.mkv'
    rng=np.random.default_rng(42)
    patch=rng.integers(30,256,(40,40,1),dtype=np.uint8)
    patch=np.repeat(patch,3,axis=2)
    images=[]
    for n in range(20):
        frame=np.zeros((180,320,3),dtype=np.uint8)
        x=40+round(n*7)
        frame[70:110,x:x+40]=patch
        images.append(frame)
    subprocess.run([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','320x180','-r','10',
        '-i','pipe:0','-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(path)],input=np.stack(images).tobytes(),capture_output=True,check=True,timeout=30)
    return path


def setup(suite,source):
    pid=suite.create_project(ProjectCreate(name='Reframe',width=320,height=240,fps=10))['projectId']
    asset=suite.add_local_file(pid,source)
    p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId']))
    return pid,p['clips'][0]['clipId']


def analyze(suite,pid,cid,aspect='9:16'):
    job=suite.start_auto_reframe(pid,cid,[40/320,70/180,40/320,40/180],aspect)
    return wait_job(suite,job['jobId'])['result']


def test_moving_target_render_preview_history_cache_and_source_clock(tmp_path,source):
    suite=create_suite(tmp_path/'suite')
    ctl=TimelineController(suite)
    try:
        pid,cid=setup(suite,source)
        result=analyze(suite,pid,cid)
        trajectory=result['trajectory']
        assert trajectory['points'][-1]['x']-trajectory['points'][0]['x']>.3
        assert analyze(suite,pid,cid)['reused']
        # Exercitar também o limite de keyframes e o transporte do grafo por arquivo no Windows.
        times=np.linspace(trajectory['points'][0]['t'],trajectory['points'][-1]['t'],64)
        original=trajectory['points']
        trajectory['points']=[{'t':float(t),
            'x':float(np.interp(t,[p['t'] for p in original],[p['x'] for p in original])),
            'y':float(np.interp(t,[p['t'] for p in original],[p['y'] for p in original]))} for t in times]
        ctl.setProjectId(pid);ctl.selectClip(cid)
        from editor_core.edit_commands import AutoReframeCommand
        before=suite.get_project(pid)
        assert ctl._execute(AutoReframeCommand(clip_id=cid,trajectory=trajectory,context=result['context']))
        after=suite.get_project(pid)
        assert after['settings']['width']*16==after['settings']['height']*9
        assert ctl.undoLast()['ok']
        assert suite.get_project(pid)['settings']==before['settings']
        assert not suite.get_project(pid)['clips'][0].get('autoReframe')
        assert ctl.redoLast()['ok']
        # Editar centro persistente e salvar/reabrir sem perder pontos.
        reopened=create_suite(suite.root)
        assert reopened.get_project(pid)['clips'][0]['autoReframe']==trajectory
        shutdown_suite(reopened)
        checked=[]
        for name,patch in [('normal',None),('reverse',{'reverse':True}),('trim-speed',{'reverse':False,'sourceStart':.4,'sourceEnd':1.6,'speed':2}),('freeze',{'freeze':True,'sourceStart':.6,'sourceEnd':1.6,'speed':1}),('split',{'freeze':False,'sourceStart':0,'sourceEnd':2,'speed':1})]:
            if patch:
                suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],**patch))
            if name=='split':
                from editor_suite import ClipSplit
                suite.split_clip(pid,cid,ClipSplit(expectedRevision=suite.get_project(pid)['revision'],atSeconds=1))
            out=tmp_path/name
            wait_job(suite,suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',profile='quality',outputDir=str(out)))['jobId'])
            preview=wait_job(suite,suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1))['jobId'])['result']['preview']
            paths=[next(out.glob('*.mp4')),suite._preview_dir(pid)/preview['filename']]
            centers=[]
            for path in paths:
                probe=json.loads(run([resolve_ffprobe(),'-v','error','-show_streams','-of','json',str(path)]))
                v=next(x for x in probe['streams'] if x['codec_type']=='video')
                w,h=v['width'],v['height']
                if name=='normal':
                    audio=next(x for x in probe['streams'] if x['codec_type']=='audio')
                    assert abs(float(audio['duration'])-float(v['duration']))<.11
                    pcm=np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')
                    freq=np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(np.abs(np.fft.rfft(pcm)))]
                    assert abs(freq-440)<2
                frames=np.frombuffer(run([resolve_ffmpeg(),'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,h,w,3)
                positions=[]
                for frame in frames:
                    yy,xx=np.nonzero(frame.mean(axis=2)>25)
                    assert len(xx)>100
                    positions.append(float(xx.mean()/w))
                # O alvo se desloca na fonte, mas fica próximo ao centro após reenquadrar.
                assert max(abs(x-.5) for x in positions)<.17,(name,positions)
                centers.append(positions)
            assert len(centers[0])==len(centers[1])
            assert np.max(np.abs(np.array(centers[0])-np.array(centers[1])))<.03
            checked.append({'stage':name,'frames':len(centers[0]),'centers':centers[0]})
        (tmp_path/'reframe-result.json').write_text(json.dumps(checked,indent=2))
    finally:
        ctl.autoReframe.cancel();ctl.sourceFrames.shutdown();shutdown_suite(suite)


def test_refuses_stale_revision_track_lock_and_cancellation(tmp_path,source):
    suite=create_suite(tmp_path/'suite')
    try:
        pid,cid=setup(suite,source)
        result=analyze(suite,pid,cid,'16:9')
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],volume=.7))
        with pytest.raises(ValueError,match='revisão'):
            suite.apply_auto_reframe(pid,cid,result['trajectory'],suite.get_project(pid)['revision'],result['context'])
        p=suite.get_project(pid)
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=p['revision'],locked=True))
        with pytest.raises(ValueError,match='Destrave'):
            analyze(suite,pid,cid)
        suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],locked=False))
        job=suite.start_auto_reframe(pid,cid,[.125,.388,.125,.222],'9:16')
        suite.cancel_job(job['jobId'])
        wait(lambda:suite.get_job(job['jobId'])['status'] in ('canceled','completed'))
        assert suite.get_job(job['jobId'])['status']=='canceled'
        assert not suite.get_project(pid)['clips'][0].get('autoReframe')
    finally:shutdown_suite(suite)


def test_panel_analyzes_edits_applies_and_undo(stage,source):
    suite=stage['suite'];pid,cid=setup(suite,source)
    assert stage['projectController'].openProject(pid)
    ctl=stage['timelineController'];ctl.refresh();ctl.selectClip(cid)
    panel=stage['win'].findChild(__import__('PySide6.QtCore',fromlist=['QObject']).QObject,'autoReframeToggle')
    assert panel
    auto=ctl.autoReframe
    assert auto.start(.125,70/180,.125,40/180,'9:16')
    wait(lambda:not auto.busy)
    assert auto.ready,auto.message
    assert auto.editPoint(0,.3,.5)
    assert auto.apply(),auto.message
    assert suite.get_project(pid)['clips'][0]['autoReframe']['points'][0]['x']==.3
    assert ctl.undoLast()['ok']
    assert not suite.get_project(pid)['clips'][0].get('autoReframe')
    # Uma revisão nova invalida a análise pronta.
    assert auto.start(.125,70/180,.125,40/180,'16:9')
    wait(lambda:not auto.busy)
    assert auto.ready
    ctl.setClipVolume(cid,.5)
    assert not auto.ready
    assert not [w for w in stage['warnings'] if 'AutoReframe' in w],stage['warnings']


def test_trajectory_validation():
    with pytest.raises(ValueError):normalize({'aspect':'9:16','points':[{'t':0,'x':float('nan'),'y':.5}]})


def test_lost_target_and_media_change_do_not_publish(tmp_path,source):
    suite=create_suite(tmp_path/'suite')
    try:
        pid,cid=setup(suite,source)
        # O alvo desaparece depois do primeiro segundo; os frames seguintes são pretos.
        clip=suite.get_project(pid)['clips'][0]
        path=suite._asset_local_path(suite.get_project(pid),clip['assetId'])
        alternate=tmp_path/'lost.mkv'
        run([resolve_ffmpeg(),'-v','error','-y','-i',str(source),'-vf',"drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='gte(t,1)'",'-c:v','ffv1',str(alternate)])
        path.write_bytes(alternate.read_bytes())
        job=suite.start_auto_reframe(pid,cid,[.125,70/180,.125,40/180],'9:16')
        wait(lambda:suite.get_job(job['jobId'])['status'] in ('failed','completed'))
        result=suite.get_job(job['jobId'])
        assert result['status']=='failed' and 'perdido' in result['message']
        assert not suite.get_project(pid)['clips'][0].get('autoReframe')
        path.write_bytes(source.read_bytes())
        data=analyze(suite,pid,cid)['trajectory']
        # Identidade da mídia muda: aplicação e exportação não devem reutilizar trajetória antiga.
        path.touch()
        with pytest.raises(ValueError,match='outra mídia'):
            suite.apply_auto_reframe(pid,cid,data,suite.get_project(pid)['revision'])
    finally:shutdown_suite(suite)


def test_media_identity_accepts_copy_but_rejects_replacement(tmp_path,source):
    import shutil
    from editor_core.auto_reframe import identity, same_source
    copied=tmp_path/'copied.mkv'
    shutil.copy2(source,copied)
    assert same_source(identity(source),identity(copied))
    before=identity(copied)
    raw=copied.read_bytes()
    copied.write_bytes(bytes([raw[0]^1])+raw[1:])
    import os
    os.utime(copied,ns=(source.stat().st_atime_ns,source.stat().st_mtime_ns))
    assert not same_source(before,identity(copied))
