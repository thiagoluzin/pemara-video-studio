"""Single minimal end-to-end local conversion route, QML, history and real export."""
import hashlib
import json
from pathlib import Path
import subprocess
import time

import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest
from starlette.datastructures import UploadFile

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe
from editor_suite import ProjectCreate, ClipCreate, TrackPatch, VoiceConvert
from editor_core.av_links import relation
from tests.test_commands_desktop import stage as stage


BASE=Path('D:/Pemara_editor/artifacts/final_delivery_20261016')
# Ensaio de aceite: le os recibos da entrega de 16/10 (entrada real e
# referencia) e grava o recibo da rodada em uma pasta nova (fixture `ensaio`).
# Sem os artefatos no disco, o ensaio e ignorado em vez de reprovar.
pytestmark=pytest.mark.skipif(not (BASE/'conversion-real-r1/input.wav').exists(),
    reason='Recibos da entrega de 16/10 ausentes no disco (artifacts/ nao e versionado).')


def wait(predicate,seconds=180):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if predicate():return
        QTest.qWait(20)
    assert predicate(),'The minimal conversion route did not finish'


def test_conversion_qml_job_apply_undo_redo_export_and_cancel(stage,tmp_path,ensaio):
    suite=stage['suite'];ctl=stage['voiceController'];timeline=stage['timelineController']
    folder=ensaio
    ff=resolve_ffmpeg()
    original=folder/'source.mp4'
    subprocess.run([ff,'-v','error','-f','lavfi','-i','color=red:s=320x240:r=30:d=7.43',
        '-i',str(BASE/'conversion-real-r1/input.wav'),'-map','0:v','-map','1:a','-c:v','libx264',
        '-c:a','aac','-shortest',str(original)],check=True,capture_output=True,timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW)
    pid=suite.create_project(ProjectCreate(name='Voz convertida e vídeo preservado'))['projectId']
    asset=suite.add_local_file(pid,original)
    result=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='video',assetId=asset['assetId'],sourceStart=.5,sourceEnd=6.5,timelineStart=1,speed=1.25,volume=.25))
    cid=result['clips'][0]['clipId']
    reference=Path('D:/Pemara_editor/artifacts/composicao_herdada_20261001/native_voice_v5_source_manual_20261010_r1/editor_suite/voices/55becba4a7a343ab858ff9802302c591/reference.wav')
    with reference.open('rb') as stream:
        profile=suite.create_voice_profile('Pessoa brasileira autorizada',True,UploadFile(stream,filename='reference.wav'),locale='pt-BR')
    assert stage['projectController'].openProject(pid)
    timeline.selectClip(cid);ctl.refresh();wait(lambda:not ctl.busy and not ctl._state.get('deviceChecking'),30)
    assert ctl.conversionReady,ctl.conversionMessage
    def control(name):
        item=stage['win'].findChild(QObject,name)
        assert item is not None,name
        return item
    control('voiceConversionSingleSpeaker').setProperty('checked',True)
    button=control('voiceConvertSelected')
    assert button.property('enabled')
    before=suite.get_project(pid)['clips'];original_hash=hashlib.sha256(original.read_bytes()).hexdigest()
    button.clicked.emit();wait(lambda:not ctl.busy,240)
    assert ctl.resultKind=='voice-conversion',ctl.message
    converted_id=ctl.resultAssetId
    assert converted_id and ctl.resultPreviewAssetId!=converted_id
    assert suite.get_project(pid)['clips']==before,'Generating must not change the timeline'
    track_id=before[0].get('trackId') or before[0]['track']
    suite.patch_track(pid,track_id,TrackPatch(expectedRevision=suite.get_project(pid)['revision'],locked=True))
    timeline.refresh()
    protected=suite._project_path(pid).read_bytes()
    assert not timeline.applyConvertedVoice(converted_id,cid)
    assert suite._project_path(pid).read_bytes()==protected
    suite.patch_track(pid,track_id,TrackPatch(expectedRevision=suite.get_project(pid)['revision'],locked=False))
    timeline.refresh();timeline.selectClip(cid)
    apply=control('voiceApplyConversion');assert apply.property('enabled');apply.clicked.emit()
    current=suite.get_project(pid)
    assert len(current['clips'])==2
    pair=relation(current,cid);audio=next(c for c in pair if c['avLinkRole']=='audio')
    video=next(c for c in pair if c['avLinkRole']=='video')
    assert video['assetId']==asset['assetId'] and audio['assetId']==converted_id
    for key in ['timelineStart','sourceStart','sourceEnd','speed','volume']:
        assert audio[key]==before[0][key],key
    assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==before
    assert timeline.redoLast()['ok']
    assert len(relation(suite.get_project(pid),cid))==2
    from editor_suite import RenderCreate
    job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
        profile='quality',encoder='cpu',resolution='480p',container='mp4',outputDir=str(folder/'export')))
    wait(lambda:suite.get_job(job['jobId'])['status'] in {'completed','failed','canceled'},180)
    assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
    output=next((folder/'export').glob('*.mp4'))
    info=json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams','-show_format','-of','json',str(output)],
        check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout)
    v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio')
    assert (v['codec_name'],v['width'],v['height'],int(v['nb_frames']))==('h264',854,480,174)
    assert a['codec_name']=='aac' and abs(float(info['format']['duration'])-5.8)<.08
    decode=subprocess.run([ff,'-v','error','-i',str(output),'-f','null','-'],capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    assert decode.returncode==0 and not decode.stderr
    pixel=subprocess.run([ff,'-v','error','-ss','2','-i',str(output),'-frames:v','1','-vf','scale=1:1',
        '-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,check=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    assert len(pixel)==3 and pixel[0]>200 and pixel[1]<40 and pixel[2]<40
    clips=suite.get_project(pid)['clips'];assets=suite.get_project(pid)['assets']
    cancel=suite.start_voice_conversion(pid,VoiceConvert(expectedRevision=suite.get_project(pid)['revision'],
        clipId=cid,voiceProfileId=profile['voiceProfileId'],singleSpeakerConfirmed=True))
    suite.cancel_job(cancel['jobId'])
    wait(lambda:suite.get_job(cancel['jobId'])['status'] in {'canceled','failed','completed'},30)
    assert suite.get_job(cancel['jobId'])['status']=='canceled'
    assert suite.get_project(pid)['clips']==clips and suite.get_project(pid)['assets']==assets
    assert hashlib.sha256(original.read_bytes()).hexdigest()==original_hash
    record={'status':'real_job_qml_history_export_passed','output':str(output),'output_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
        'video_frames':174,'seconds':5.8,'codec':'h264','audio':'aac','decode_complete':True,'video_pixel':list(pixel),
        'locked_track_refused':True,'undo_redo':True,'av_relation_preserved':True,'early_cancel_no_publication':True,
        'native_input':False,'human_listening_approved':False}
    (folder/'result.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    assert not [w for w in stage['warnings'] if 'VoicePanel' in w]
