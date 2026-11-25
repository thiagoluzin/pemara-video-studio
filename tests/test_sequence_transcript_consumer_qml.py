"""Actual Main/CaptionDialog callbacks, no ASR or desktop input."""
import subprocess
from PySide6.QtCore import QObject
from tests.test_commands_desktop import stage as stage,evaluate
from tests.test_transcript_review_delivery import wait
from tests.test_sequence_transcript_review import publish
from editor_suite import ProjectCreate,ClipCreate
from editor_core.group_composition import sequence_source_clock
from editor_core.render_graph import to_output_time
import pytest


@pytest.mark.parametrize('start,end',[(2.4,2.6),(1.4,1.6)])
def test_program_transcript_qml_navigation_delete_and_stale_guard(stage,ensaio,start,end):
    suite=stage['suite'];source=ensaio/'source.mkv'
    subprocess.run([suite.ffmpeg,'-v','error','-f','lavfi','-i','color=black:s=160x90:r=30:d=2','-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','libx264','-c:a','pcm_s16le',str(source)],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    pid=suite.create_project(ProjectCreate(name='Program phrase callbacks'))['projectId'];aid=suite.add_local_file(pid,source)['assetId']
    for i in range(2):suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=2,timelineStart=i*2,transitionIn=dict(type='fade',duration=.5) if i else None))
    publish(suite,pid,[dict(start=start,end=end,text='Frase',words=[dict(start=start,end=end,text='Frase')])],3.5)
    assert stage['projectController'].openProject(pid);stage['playerController'].setMuted(True)
    wait(lambda:not stage['mediaController'].tasks.active)
    ctl=stage['captionController'];tl=stage['timelineController'];evaluate(stage,'captionDialog.open()')
    dialog=stage['win'].findChild(QObject,'captionDialog');dialog.setProperty('assetIndex',0)
    def button(name):
        pending=[stage['win'].contentItem()]
        while pending:
            node=pending.pop()
            if node.objectName()==name:return node
            pending.extend(node.childItems())
        raise AssertionError(name)
    button('loadSavedTranscript').clicked.emit();assert ctl._review_context['source']=='project'
    button('gotoTranscriptSegment_0').clicked.emit()
    assert to_output_time(tl.playhead,sequence_source_clock(suite._load_project(pid)).time_map)==pytest.approx(start)
    button('deleteTranscriptSegment_0').clicked.emit()
    assert sequence_source_clock(suite._load_project(pid)).duration==pytest.approx(3.3)
    assert not ctl._review_context
    before=suite._project_path(pid).read_bytes();button('deleteTranscriptSegment_0').clicked.emit();assert suite._project_path(pid).read_bytes()==before
    assert tl.undoLast()['ok'];assert sequence_source_clock(suite._load_project(pid)).duration==pytest.approx(3.5)
    assert tl.redoLast()['ok'];assert sequence_source_clock(suite._load_project(pid)).duration==pytest.approx(3.3)

