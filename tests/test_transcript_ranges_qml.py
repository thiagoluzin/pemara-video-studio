"""Asset phrase callbacks in actual offscreen Main/CaptionDialog, without ASR."""
import copy,subprocess
import pytest
from PySide6.QtCore import QObject
from tests.test_commands_desktop import stage as stage,evaluate
from tests.test_transcript_review_delivery import wait
from editor_suite import ProjectCreate,ClipCreate
from editor_core.group_composition import sequence_source_clock


def test_asset_phrase_qml_reverse_multiple_atomic_history(stage,ensaio):
    suite=stage['suite'];source=ensaio/'source.mkv'
    subprocess.run([suite.ffmpeg,'-v','error','-f','lavfi','-i','testsrc2=s=160x90:r=30:d=2','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','libx264','-c:a','pcm_s16le',str(source)],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    pid=suite.create_project(ProjectCreate(name='Asset phrase callbacks'))['projectId'];aid=suite.add_local_file(pid,source)['assetId']
    for position,reverse,speed in [(1,True,2),(3,False,1)]:suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=2,timelineStart=position,reverse=reverse,speed=speed))
    p=suite._load_project(pid);suite._asset(p,aid)['transcript']=dict(language='pt',engine='fixture',model='authored',segments=[dict(start=.4,end=.6,text='Frase',words=[dict(start=.4,end=.6,text='Frase')])]);suite._save_project(p)
    assert stage['projectController'].openProject(pid);stage['playerController'].setMuted(True);wait(lambda:not stage['mediaController'].tasks.active)
    ctl=stage['captionController'];tl=stage['timelineController'];evaluate(stage,'captionDialog.open()');dialog=stage['win'].findChild(QObject,'captionDialog');dialog.setProperty('assetIndex',1)
    def button(name):
        nodes=[stage['win'].contentItem()]
        while nodes:
            node=nodes.pop()
            if node.objectName()==name:return node
            nodes.extend(node.childItems())
        raise AssertionError(name)
    button('loadSavedTranscript').clicked.emit();assert ctl._review_context['assetId']==aid
    button('gotoTranscriptSegment_0').clicked.emit();assert tl.playhead==pytest.approx(1.8)
    before=copy.deepcopy(suite.get_project(pid)['clips']);button('deleteTranscriptSegment_0').clicked.emit()
    after=copy.deepcopy(suite.get_project(pid)['clips']);assert len(after)==4 and sequence_source_clock(suite._load_project(pid)).duration==pytest.approx(4.7)
    assert tl.undoLast()['ok'] and suite.get_project(pid)['clips']==before
    assert tl.redoLast()['ok'] and suite.get_project(pid)['clips']==after
    p=suite._project_path(pid).read_bytes();button('deleteTranscriptSegment_0').clicked.emit();assert suite._project_path(pid).read_bytes()==p
