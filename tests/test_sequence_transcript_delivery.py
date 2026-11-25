"""Real Program ASR on a nested, faded and retimed sequence; QML review and media."""
import copy,hashlib,json,shutil,subprocess
from pathlib import Path
import pytest
from PySide6.QtCore import QObject
from tests.test_commands_desktop import stage as stage,evaluate
from tests.test_transcript_review_delivery import wait,SOURCE
from app.bootstrap import resolve_ffmpeg,resolve_ffprobe
from editor_suite import ProjectCreate,ClipCreate,SequenceNest,ClipPatch,RenderCreate
from editor_core.sequence_transcript import capture
from editor_core.render_graph import to_output_time
from editor_core.group_composition import sequence_source_clock

pytestmark=pytest.mark.skipif(not SOURCE.exists(),reason='Retained authorized speech fixture missing')

def test_real_nested_program_asr_review_history_export(stage,ensaio):
    suite=stage['suite'];ctl=stage['captionController'];tl=stage['timelineController'];source=ensaio/'source.mp4';ff=resolve_ffmpeg();original_hash=hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    subprocess.run([ff,'-v','error','-f','lavfi','-i','color=black:s=320x240:r=30:d=7.43','-i',str(SOURCE),'-c:v','libx264','-c:a','aac','-shortest',str(source)],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    pid=suite.create_project(ProjectCreate(name='ASR do Programa aninhado',width=320,height=240,fps=30))['projectId'];aid=suite.add_local_file(pid,source)['assetId']
    for start,end,position,speed,transition in [(0,3.6,0,1,None),(3.6,7.43,3.6,1.25,dict(type='fade',duration=.4))]:
        suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=start,sourceEnd=end,timelineStart=position,speed=speed,transitionIn=transition))
    p=suite.get_project(pid);p=suite.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[c['clipId'] for c in p['clips']],name='Fala com transição'))
    parent=p['clips'][0]['clipId'];suite.patch_clip(pid,parent,ClipPatch(expectedRevision=p['revision'],speed=1.1,timelineStart=.5,volume=.7))
    assert stage['projectController'].openProject(pid);stage['playerController'].setMuted(True);media=stage['mediaController'];media.refresh();wait(lambda:not media.tasks.active);tl.refresh()
    original_transcribe=suite._transcribe_cpu;retained=[]
    def retain(model_path,audio_path,**kwargs):
        target=ensaio/('program-source.wav' if not retained else 'program-source-'+str(len(retained)+1)+'.wav');assert not target.exists();shutil.copy2(audio_path,target);retained.append(target);return original_transcribe(model_path,audio_path,**kwargs)
    suite._transcribe_cpu=retain
    errors=[];ctl.errorOccurred.connect(errors.append)
    assert ctl.startTranscription(''),errors;job_id=ctl._job_id;editing_status=suite.get_job(job_id)['status'];assert editing_status in ('queued','running')
    assert tl.addTextClip('Edição durante ASR',0,.3)
    wait(lambda:ctl.state in ('done','failed'),120);assert ctl.state=='done',ctl.message
    job=suite.get_job(job_id);assert job['status']=='completed' and job['device']=='cpu'
    stored=copy.deepcopy(capture(suite,pid)['transcript']);words=[w for s in stored['segments'] for w in s['words']];assert len(words)>=10 and 'editor' in ' '.join(s['text'] for s in stored['segments']).lower()
    evaluate(stage,'captionDialog.open()');dialog=stage['win'].findChild(QObject,'captionDialog');dialog.setProperty('assetIndex',0)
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
    control('loadSavedTranscript').clicked.emit();assert ctl._review_context['source']=='project';control('reviewTranscriptSegment_0').clicked.emit()
    first=stored['segments'][0]['words'][0];start=round(first['start']+.01,3);end=round(first['end']-.01,3);assert end-start>.01
    control('reviewedWordText').setProperty('text','Olá!');control('reviewedWordStart').setProperty('text',str(start));control('reviewedWordEnd').setProperty('text',str(end));control('saveReviewedWord').clicked.emit()
    corrected=copy.deepcopy(capture(suite,pid)['transcript']);assert corrected['segments'][0]['words'][0]['text']=='Olá!'
    assert tl.undoLast()['ok'];assert capture(suite,pid)['transcript']==stored
    assert tl.redoLast()['ok'];assert capture(suite,pid)['transcript']==corrected
    control('loadSavedTranscript').clicked.emit();ctl.setGranularity('word');control('reviewedCaptionOffset').setProperty('text','0');control('applyReviewedTranscript').clicked.emit()
    p=suite.get_project(pid);captions=[c for c in p['clips'] if c['track']=='caption'];assert len(captions)==len(words);points=sequence_source_clock(suite._load_project(pid)).time_map
    assert captions[0]['text']=='Olá!' and to_output_time(captions[0]['timelineStart'],points)==pytest.approx(start)
    assert tl.undoLast()['ok'] and not [c for c in suite.get_project(pid)['clips'] if c['track']=='caption']
    assert tl.redoLast()['ok'] and suite.get_project(pid)['clips']==p['clips']
    job_render=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],resolution='480p',encoder='cpu',outputDir=str(ensaio/'export')));wait(lambda:suite.get_job(job_render['jobId'])['status'] in ('completed','failed'),90);assert suite.get_job(job_render['jobId'])['status']=='completed',suite.get_job(job_render['jobId'])
    output=next((ensaio/'export').glob('*.mp4'));info=json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams','-show_format','-of','json',str(output)],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout);v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio');assert(v['codec_name'],v['width'],v['height'],a['codec_name'])==('h264',854,480,'aac')
    result=subprocess.run([ff,'-v','error','-xerror','-i',str(output),'-f','null','-'],capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW);assert result.returncode==0 and not result.stderr
    frame=subprocess.run([ff,'-v','error','-ss',str((start+end)/2),'-i',str(output),'-frames:v','1','-pix_fmt','gray','-f','rawvideo','-'],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout;pixels=sum(x>180 for x in frame);assert pixels>20
    old_caption_ids={c['clipId'] for c in suite.get_project(pid)['clips'] if c['track']=='caption'}
    assert ctl.createCaptions('');direct_id=ctl._job_id;assert tl.addTextClip('Durante criação direta',0,.2)
    wait(lambda:ctl.state in ('done','failed'),120);assert ctl.state=='done',ctl.message
    direct=suite.get_job(direct_id);assert direct['status']=='completed';new_ids=set(direct['result']['captionClipIds']);assert len(new_ids)>=10 and not new_ids&old_caption_ids
    after_direct=copy.deepcopy(suite.get_project(pid)['clips']);assert old_caption_ids<={c['clipId'] for c in after_direct}
    assert tl.undoLast()['ok'];assert not new_ids&{c['clipId'] for c in suite.get_project(pid)['clips']}
    assert any(c.get('text')=='Durante criação direta' for c in suite.get_project(pid)['clips'])
    assert tl.redoLast()['ok'] and suite.get_project(pid)['clips']==after_direct
    assert len(retained)==2 and hashlib.sha256(retained[0].read_bytes()).hexdigest()==hashlib.sha256(retained[1].read_bytes()).hexdigest()
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==original_hash
    assert capture(suite,pid)['transcript']==corrected
    saved=copy.deepcopy(suite._load_project(pid)['sequenceTranscripts']);assert saved[p['activeSequenceId']]['transcript']['segments'][0]['words'][0]['text']=='Olá!'
    (ensaio/'result.json').write_text(json.dumps(dict(status='real_nested_program_review_export_passed',projectId=pid,jobId=job_id,cpu=True,int8=True,editedDuringStatus=editing_status,words=len(words),clock='program',nested=True,innerFade=True,childRate=1.25,parentRate=1.1,retainedPcm=str(ensaio/'program-source.wav'),retainedPcmSha256=hashlib.sha256((ensaio/'program-source.wav').read_bytes()).hexdigest(),sourceSha256=original_hash,correctedFirstWord=corrected['segments'][0]['words'][0],wordAndApplyUndoRedo=True,oneClickVerified=True,oneClickUndoRedo=True,editedDuringOneClick=True,neuralPasses=2,output=str(output),outputSha256=hashlib.sha256(output.read_bytes()).hexdigest(),ffprobe=info,whiteCaptionPixels=pixels,fullDecode=True,noScreen=True,noMicrophone=True,noAudibleSound=True),ensure_ascii=False,indent=2),encoding='utf-8')
    assert not [w for w in stage['warnings'] if 'CaptionDialog' in w]
