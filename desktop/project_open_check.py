"""Legacy project opening/refusal/recovery with original bytes retained and real media."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import traceback


def run(data_dir):
    try:return _run(data_dir)
    except Exception as exc:
        traceback.print_exc()
        print(json.dumps({'ok':False,'mode':'project-open-check','error':str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate, ProjectPatch
    root=Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result={'ok':False,'mode':'project-open-check','screenInputsUsed':False,'microphoneUsed':False,'audioPlayed':False}
    original_volume=QAudioOutput.setVolume
    def silent(output,_value):original_volume(output,0)
    QAudioOutput.setVolume=silent
    def command(args):
        return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        import numpy as np
        window=engine.rootObjects()[0];ctx=engine.rootContext()
        player=ctx.contextProperty('playerController')
        projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        multicam=ctx.contextProperty('multicamController');transport=multicam.transport
        checks=[];warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            value=expression.evaluate();assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def pump():QCoreApplication.processEvents();time.sleep(.004)
        def until(predicate):
            deadline=min(started+180,time.monotonic()+30)
            while time.monotonic()<deadline:
                if predicate():return
                pump()
            raise TimeoutError({'position':transport.position,'busy':transport.busy,'error':multicam.lastError,'preview':player.preview.state,'checks':checks})
        def seek(point):
            assert transport.seek(point)
            until(lambda:not transport.busy and abs(transport.position-point)<.002)
        def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
        try:
            evaluate('setupWizard.close();abaMonitor=2')
            for name in ['sourceMediaPlayer','multicamMediaPlayer']:
                audio=window.findChild(QObject,name).property('audioOutput')
                audio.setProperty('volume',0.0);audio.setProperty('muted',True)
                assert audio.property('volume')==0
            pid=suite.create_project(ProjectCreate(name='Legado com mídia e acentos',width=854,height=480,fps=30))['projectId']
            path=root/'Vídeo legado.mkv'
            command([ff,'-v','error','-f','lavfi','-i','color=red:s=320x240:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2',
                '-c:v','ffv1','-c:a','pcm_s16le',str(path)])
            aid=suite.add_local_file(pid,path)['assetId']
            suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=.2,sourceEnd=1.8,volume=.25))
            assert projects.openProject(pid);until(lambda:not media._backfill_pending)
            projects.closeProject()
            saved_path=suite._project_path(pid);doc=json.loads(saved_path.read_bytes())
            for field in ['schemaVersion','sequences','activeSequenceId','tracks','submixes']:doc.pop(field,None)
            doc['legacyNote']='Metadado com acentos preservado'
            saved_path.write_text(json.dumps(doc,ensure_ascii=False),encoding='utf-8');legacy_bytes=saved_path.read_bytes()
            assert projects.openProject(pid)
            assert saved_path.read_bytes()==legacy_bytes
            opened=suite.get_project(pid)
            assert opened['clips'][0]['sourceStart']==.2 and opened['clips'][0]['sourceEnd']==1.8 and opened['clips'][0]['volume']==.25
            assert opened['settings']['fps']==30 and opened['legacyNote']==doc['legacyNote']
            assert projects.renameProject(pid,'Legado editado',opened['revision'])
            assert projects.openProject(pid)
            opened=suite.get_project(pid)
            assert opened['legacyNote']==doc['legacyNote'] and opened['clips'][0]['volume']==.25
            errors=[];projects.errorOccurred.connect(errors.append)
            bad=suite.create_project(ProjectCreate(name='Estrutura inválida'))['projectId']
            suite.patch_project(bad,ProjectPatch(expectedRevision=1,name='Backup íntegro'))
            damaged_path=suite._project_path(bad);bad_doc=json.loads(damaged_path.read_bytes())
            bad_doc['sequences']={'do_not_erase':'dados antigos que não podem ser interpretados'}
            damaged_path.write_text(json.dumps(bad_doc,ensure_ascii=False),encoding='utf-8');damaged_bytes=damaged_path.read_bytes()
            assert not projects.openProject(bad) and projects.currentProjectId==pid
            assert damaged_path.read_bytes()==damaged_bytes and errors and 'original' in errors[-1].lower()
            dialog=window.findChild(QObject,'projectRepairDialog');assert dialog.property('visible')
            assert QMetaObject.invokeMethod(window.findChild(QObject,'cancelProjectRepair'),'clicked')
            assert damaged_path.read_bytes()==damaged_bytes and projects.currentProjectId==pid
            assert not projects.openProject(bad)
            assert QMetaObject.invokeMethod(window.findChild(QObject,'restoreProjectBackup'),'clicked')
            assert projects.currentProjectId==bad and suite.get_project(bad)['name']=='Backup íntegro'
            originals=list((damaged_path.parent/'recovery').glob('*.json'))
            assert len(originals)==1 and originals[0].read_bytes()==damaged_bytes
            future=suite.create_project(ProjectCreate(name='Versão futura'))['projectId']
            future_path=suite._project_path(future);future_doc=json.loads(future_path.read_bytes());future_doc['schemaVersion']=999
            future_path.write_text(json.dumps(future_doc),encoding='utf-8');future_bytes=future_path.read_bytes()
            assert projects.openProject(pid)
            assert not projects.openProject(future) and projects.currentProjectId==pid
            assert future_path.read_bytes()==future_bytes and not dialog.property('visible')
            assert 'versão' in errors[-1].lower()
            checks.append({'legacyOpenedWithoutRewrite':True,'legacySavedReopened':True,'cutRange':[.2,1.8],
                'volume':.25,'metadataPreserved':True,'invalidStructureRefused':True,'currentProjectPreserved':True,
                'cancelPreservedOriginal':True,'explicitRecoveryPreservedOriginal':True,'futureVersionRefusedWithoutRepair':True,
                'preservedOriginal':str(originals[0]),'preservedOriginalSha256':digest(originals[0]),'errors':errors})
            evaluate('abaMonitor=0');player.preview._debounce.setInterval(20);player.refreshPreview()
            until(lambda:player.preview.state=='ready' and player.composedActive)
            preview=root/'preview-retained.mp4';shutil.copy2(player.preview._path,preview)
            job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/'out')))
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(job['jobId'])['status']=='completed'
            output=next((root/'out').glob('*.mp4'));files={}
            reference=np.frombuffer(command([ff,'-v','error','-i',str(path),'-map','0:a:0','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
            reference_rms=float(np.sqrt(np.mean(reference[12000:72000]**2)))
            for label,file in [('preview',preview),('export',output)]:
                info=json.loads(command([probe,'-v','error','-show_streams','-show_format','-of','json',str(file)]))
                v=next(s for s in info['streams'] if s['codec_type']=='video')
                assert v['codec_name']=='h264' and int(v['nb_frames'])==48 and abs(float(v['duration'])-1.6)<.01
                if label=='export':assert (v['width'],v['height'])==(854,480)
                rgb=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vf','scale=1:1:flags=area,format=rgb24','-f','rawvideo','-']),dtype=np.uint8).reshape(-1,3)
                red=(rgb[:,0]>200)&(rgb[:,2]<30);blue=(rgb[:,2]>200)&(rgb[:,0]<30)
                assert len(rgb)==48 and np.all(red) and not np.any(blue)
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(file),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')
                middle=pcm[12000:60000];freq=np.fft.rfftfreq(len(middle),1/48000);spectrum=abs(np.fft.rfft(middle))
                hz=float(freq[np.argmax(spectrum)]);ratio=float(np.sqrt(np.mean(middle**2)))/reference_rms
                assert abs(hz-440)<2 and abs(ratio-.25)<.02,(label,hz,ratio)
                command([ff,'-v','error','-xerror','-i',str(file),'-f','null','-'])
                files[label]={'path':str(file),'sha256':digest(file),'frames':48,'duration':1.6,'redFrames':int(red.sum()),'blueFrames':int(blue.sum()),'audioHz':hz,'gain':ratio,'fullDecode':True,'ffprobe':info}
            assert not warnings,warnings
            result.update(legacyOpened=True,invalidRefused=True,recoveryPreserved=True,ok=True,checks=checks,files=files,qmlWarnings=warnings,settingsPersisted=True,sourceAudioHz=440,physicalApproved=False)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),checks=checks,qmlWarnings=warnings)
        finally:
            multicam.shutdown();media.sourceTransport.shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
