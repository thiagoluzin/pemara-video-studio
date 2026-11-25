"""One real offline ASR -> QML word review -> shared history -> caption export."""
import hashlib,json,subprocess,time,os,shutil
from pathlib import Path
import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest
from app.bootstrap import resolve_ffmpeg,resolve_ffprobe
from editor_suite import ProjectCreate,ClipCreate,RenderCreate
from tests.test_commands_desktop import stage as stage,evaluate

SOURCE=Path('D:/Pemara_editor/artifacts/final_delivery_20261016/conversion-real-r1/input.wav')
pytestmark=pytest.mark.skipif(not SOURCE.exists(),reason='Retained authorized speech fixture unavailable')

def wait(fn,seconds=90):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if fn():return
        QTest.qWait(20)
    assert fn(),'Focused caption route exceeded its deadline'

def test_real_asr_word_review_apply_undo_export(stage,ensaio):
    suite=stage['suite'];ctl=stage['captionController'];tl=stage['timelineController'];source=ensaio/'speech-video.mp4';original_sha=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    ff=resolve_ffmpeg();retained=os.environ.get('PVS_TRANSCRIPT_RETAINED_PROJECT')
    if retained:
        previous=Path(retained);pid=previous.name;shutil.copytree(previous,suite.projects_root/pid)
        p=suite.get_project(pid);aid=next(a['assetId'] for a in p['assets'] if a['kind']=='video')
        assert stage['projectController'].openProject(pid);stage['playerController'].setMuted(True)
        media=stage['mediaController'];media.refresh();wait(lambda:not media.tasks.active);tl.refresh()
        old_job=Path(os.environ['PVS_TRANSCRIPT_RETAINED_JOB']);job=json.loads(old_job.read_text(encoding='utf-8-sig'));job_id=job['jobId']
        assert job['status']=='completed' and job['device']=='cpu' and job['computeType']=='int8'
        assert any(c.get('text')=='Edição durante transcrição' and c['createdAt']<=job['updatedAt'] for c in p['clips'])
        assert ctl.loadTranscript(aid)
    else:
        subprocess.run([ff,'-v','error','-f','lavfi','-i','color=black:s=320x240:r=30:d=7.43','-i',str(SOURCE),'-c:v','libx264','-c:a','aac','-shortest',str(source)],check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        pid=suite.create_project(ProjectCreate(name='Revisão de palavras real'))['projectId'];aid=suite.add_local_file(pid,source)['assetId'];suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceEnd=7.43))
        assert stage['projectController'].openProject(pid);stage['playerController'].setMuted(True)
        media=stage['mediaController'];media.refresh();wait(lambda:not media.tasks.active);tl.refresh()
        assert ctl.startTranscription(aid);job_id=ctl._job_id
        assert tl.addTextClip('Edição durante transcrição',0,.5),'Timeline must remain editable during ASR'
        wait(lambda:ctl.state in ('done','failed'),120);assert ctl.state=='done',ctl.message
        job=suite.get_job(job_id);assert job['status']=='completed' and job['device']=='cpu' and job['computeType']=='int8'
    stored=suite.get_transcript(pid,aid);words=[w for seg in stored['segments'] for w in seg['words']];assert len(words)>=15 and 'editor' in ' '.join(s['text'] for s in stored['segments']).lower()
    evaluate(stage,'captionDialog.open()');dialog=stage['win'].findChild(QObject,'captionDialog');assets=dialog.property('assets');assets=assets.toVariant() if hasattr(assets,'toVariant') else assets;index=next(i for i,a in enumerate(assets) if a['assetId']==aid);dialog.setProperty('assetIndex',index)
    def control(name):
        item=stage['win'].findChild(QObject,name)
        if item is None:
            pending=[stage['win'].contentItem()]
            while pending:
                node=pending.pop()
                if node.objectName()==name:return node
                pending.extend(node.childItems())
        assert item is not None,name
        return item
    control('loadSavedTranscript').clicked.emit();QTest.qWait(30)
    assert ctl._review_context
    control('reviewTranscriptSegment_0').clicked.emit();QTest.qWait(20)
    first=stored['segments'][0]['words'][0];start=.1;end=.11;assert end<stored['segments'][0]['words'][1]['start']
    control('reviewedWordText').setProperty('text','Olá!');control('reviewedWordStart').setProperty('text',str(start));control('reviewedWordEnd').setProperty('text',str(end));control('saveReviewedWord').clicked.emit();QTest.qWait(20)
    corrected=suite.get_transcript(pid,aid);assert corrected['segments'][0]['words'][0]['text']=='Olá!'
    assert corrected['segments'][0]['words'][0]['start']==start and corrected['segments'][0]['words'][0]['end']==end
    assert tl.undoLast()['ok'];assert suite.get_transcript(pid,aid)==stored
    assert tl.redoLast()['ok'];assert suite.get_transcript(pid,aid)==corrected
    control('loadSavedTranscript').clicked.emit();ctl.setGranularity('word');control('reviewedCaptionOffset').setProperty('text','1');control('applyReviewedTranscript').clicked.emit();QTest.qWait(30)
    p=suite.get_project(pid);captions=[c for c in p['clips'] if c['track']=='caption'];assert len(captions)==len(words);assert captions[0]['text']=='Olá!' and captions[0]['timelineStart']==pytest.approx(1+start)
    assert tl.undoLast()['ok'];assert not [c for c in suite.get_project(pid)['clips'] if c['track']=='caption'];assert suite.get_transcript(pid,aid)==corrected
    assert tl.redoLast()['ok'];assert suite.get_project(pid)['clips']==p['clips']
    job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],resolution='480p',encoder='cpu',outputDir=str(ensaio/'export')));wait(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed'),90);assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
    output=next((ensaio/'export').glob('*.mp4'));info=json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams','-show_format','-of','json',str(output)],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout)
    v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio');assert (v['codec_name'],v['width'],v['height'],a['codec_name'])==('h264',854,480,'aac');assert float(info['format']['duration'])>=max(c['timelineStart']+c['duration'] for c in captions)-1/30
    result=subprocess.run([ff,'-v','error','-xerror','-i',str(output),'-f','null','-'],capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW);assert result.returncode==0 and not result.stderr
    frame=subprocess.run([ff,'-v','error','-ss',str(1+start),'-i',str(output),'-frames:v','1','-pix_fmt','gray','-f','rawvideo','-'],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    assert sum(px>180 for px in frame)>20,'Reviewed caption must be burned into the black source image'
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==original_sha
    (ensaio/'result.json').write_text(json.dumps(dict(status='real_asr_review_apply_export_passed',cpu=True,int8=True,offline=True,retainedAsrJob=retained is not None,jobId=job_id,words=len(words),editedWhileAsr=True,wordBefore=first,wordAfter=corrected['segments'][0]['words'][0],wordAndApplyUndoRedo=True,sourceSha256=original_sha,output=str(output),outputSha256=hashlib.sha256(output.read_bytes()).hexdigest(),ffprobe=info,fullDecode=True,whiteCaptionPixels=sum(px>180 for px in frame),nativeInput=False,microphone=False,audibleSound=False),ensure_ascii=False,indent=2),encoding='utf-8')
    assert not [w for w in stage['warnings'] if 'CaptionDialog' in w]
