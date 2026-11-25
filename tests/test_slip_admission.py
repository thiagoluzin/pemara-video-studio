"""Frozen Slip prepares on a worker and revalidates before a GUI-thread commit."""
import os
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication, QTimer

from tests.test_frozen_slip_bounds import suite as shared_suite, frozen as shared_frozen
from desktop.controllers.timeline_controller import TimelineController
from copilot.task_groups import get_history

suite=shared_suite
frozen=shared_frozen


def until(predicate):
    end=time.monotonic()+6
    while time.monotonic()<end:
        QCoreApplication.processEvents()
        if predicate():return
        time.sleep(.005)
    assert predicate(),'Bounded admission did not settle'


@pytest.mark.parametrize('action',['apply','cancel','revision','source','shutdown'])
def test_async_prepare_revalidates_and_never_commits_late(frozen,monkeypatch,action):
    import desktop.controllers.slip_admission_controller as module
    from editor_core.common import ProjectCreate
    suite,pid,cid,source=frozen
    timeline=TimelineController(suite);timeline.setProjectId(pid);timeline.selectClip(cid)
    ctrl=timeline.slipAdmission
    ready=threading.Event();release=threading.Event();threads=[]
    prepare=module.prepare_frozen_slip
    from editor_core.frame_index import BoundedFrameProbe
    read=BoundedFrameProbe.read;probe_threads=[]
    def observed_read(*args,**kwargs):
        probe_threads.append(threading.get_ident())
        return read(*args,**kwargs)
    monkeypatch.setattr(BoundedFrameProbe,'read',observed_read)
    def blocked(*args):
        result=prepare(*args)
        threads.append(threading.get_ident());ready.set()
        while not release.wait(.01):
            if args[-1].is_set():break
        return result
    monkeypatch.setattr(module,'prepare_frozen_slip',blocked)
    timer=QTimer();timer.setInterval(1);ticks=[];timer.timeout.connect(lambda:ticks.append(1))
    errors=[];timeline.errorOccurred.connect(errors.append)
    done=[];ctrl.finished.connect(lambda token,ok:done.append((token,ok,threading.get_ident())))
    stat=source.stat()
    try:
        token=timeline.beginSlipDialog();before=suite._load_project(pid)
        timer.start();started=time.monotonic()
        assert ctrl.request(8.5,cid,token)
        assert time.monotonic()-started<.5 and ctrl.busy
        assert not ctrl.request(8.5,cid,token),'No duplicate worker'
        until(ready.is_set)
        until(lambda:len(ticks)>=2)
        assert threads==[ctrl._thread.ident] and threads[0]!=threading.get_ident()
        # This mutation also proves the project lock is free while probing.
        other=suite.create_project(ProjectCreate(name='while source is read'))
        assert other['projectId']!=pid
        if action=='cancel':timeline.endSlipDialog(token)
        elif action=='revision':
            p=suite._load_project(pid);p['name']='newer user edit';suite._save_project(p)
        elif action=='source':os.utime(source,ns=(stat.st_atime_ns,stat.st_mtime_ns+1000000))
        elif action=='shutdown':ctrl.shutdown()
        state_before_finish=suite._load_project(pid)
        release.set();until(lambda:not ctrl.busy)
        assert done and done[-1][2]==threading.get_ident()
        after=suite._load_project(pid)
        assert probe_threads==threads,'The GUI commit must not repeat the physical-frame probe'
        if action=='apply':
            assert done[-1][1] and after['clips'][0]['sourceStart']==8.5
            assert after['clips'][0]['duration']==2 and after['revision']==before['revision']+1
            assert get_history(suite).states(pid)['index']==1 and not errors
            assert timeline.undoLast().get('ok') and suite._load_project(pid)['clips']==before['clips']
            assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
        else:
            assert not done[-1][1] and after==state_before_finish
            assert get_history(suite).states(pid)['index']==0
            if action=='source':assert errors and 'mudou' in errors[-1]
    finally:
        release.set();ctrl.shutdown();timer.stop()
        os.utime(source,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        timeline.deleteLater()


def test_selection_change_abandons_prepared_member(frozen,monkeypatch):
    import desktop.controllers.slip_admission_controller as module
    suite,pid,cid,_=frozen
    timeline=TimelineController(suite);timeline.setProjectId(pid);timeline.selectClip(cid)
    ctrl=timeline.slipAdmission;ready=threading.Event();release=threading.Event()
    prepare=module.prepare_frozen_slip
    def blocked(*args):
        result=prepare(*args);ready.set();release.wait(3);return result
    monkeypatch.setattr(module,'prepare_frozen_slip',blocked)
    try:
        before=suite._load_project(pid);token=timeline.beginSlipDialog()
        assert ctrl.request(8.5,cid,token);until(ready.is_set)
        timeline.selectClip('');release.set();until(lambda:not ctrl.busy)
        assert suite._load_project(pid)==before and get_history(suite).states(pid)['index']==0
    finally:
        release.set();ctrl.shutdown();timeline.deleteLater()


def test_mapped_linked_audio_view_prepares_its_clicked_member(frozen):
    import copy
    import subprocess
    import uuid
    from tests.test_composition_view_edits import fixture
    from editor_core.av_links import validate_project
    suite,_,_,source=frozen
    pid,timeline,cid=fixture(suite,'child-freeze')
    ctrl=timeline.slipAdmission;errors=[];timeline.errorOccurred.connect(errors.append)
    try:
        project=suite._load_project(pid)
        subprocess.run([suite.ffmpeg,'-v','error','-i',str(source),'-f','lavfi','-i',
            'sine=frequency=660:sample_rate=48000:duration=10','-c:v','copy','-c:a','pcm_s16le',
            '-t','10',str(suite._project_dir(pid)/'actual.mkv')],check=True,capture_output=True,
            timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        project['assets'][0]['relativePath']='actual.mkv'
        project['assets'][0]['hasAudio']=True
        video=next(c for c in project['clips'] if c['clipId']==cid)
        audio=copy.deepcopy(video)
        link=uuid.uuid4().hex;aid=uuid.uuid4().hex
        video.update(avLinkId=link,avLinkRole='video',audioLinked=False)
        audio.update(clipId=aid,track='voice',trackId='voice',avLinkId=link,avLinkRole='audio',mediaComponent='audio')
        project['clips'].append(audio)
        validate_project(project);suite._save_project(project);timeline.refresh();timeline.selectClip(aid)
        views=timeline.compositionMemberViews(aid);assert views['ok'],views
        view=next(v for v in views['views'] if v['clipId']==aid)
        capture=timeline.beginCompositionSlipDialog(aid,view['viewId'],views['contextToken']);assert capture['ok']
        before=suite._load_project(pid);done=[];ctrl.finished.connect(lambda _,ok:done.append(ok))
        assert ctrl.request(8.5,capture['targetId'],capture['token'])
        until(lambda:not ctrl.busy)
        assert done==[True]
        after=suite._load_project(pid);validate_project(after)
        for clip in after['clips']:
            if clip['clipId'] in (cid,aid):assert (clip['sourceStart'],clip['sourceEnd'],clip['duration'])==(8.5,10.5,2)
        assert after['revision']==before['revision']+1 and get_history(suite).states(pid)['index']==1
        assert timeline.undoLast().get('ok'),errors
        assert suite._load_project(pid)['clips']==before['clips']
        assert timeline.redoLast().get('ok') and suite._load_project(pid)['clips']==after['clips']
    finally:
        ctrl.shutdown();timeline.deleteLater()
