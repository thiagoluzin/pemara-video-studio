"""Silent packaged copy of a nested sequence with explicit local state."""
from __future__ import annotations
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import traceback


def run(data_dir):
    os.environ.update(QT_QPA_PLATFORM='offscreen',QT_QUICK_CONTROLS_STYLE='Fusion')
    from PySide6.QtCore import QObject,QMetaObject,QCoreApplication
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlEngine,QQmlExpression
    from app.bootstrap import ensure_backend_on_path,resolve_ffmpeg,resolve_ffprobe
    ensure_backend_on_path()
    from editor_suite import ClipCreate,ClipPatch,ProjectCreate,SequenceCreate,SequenceOpen,SequenceNest,RenderCreate,PreviewCreate
    root=Path(data_dir).resolve()
    if root.exists() and any(root.iterdir()):raise ValueError('Use um perfil privado novo.')
    root.mkdir(parents=True);started=time.monotonic()
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    (root/'config.json').write_text(json.dumps({'initialized':True,'ai':{'mode':'none'}}),encoding='utf-8')
    from desktop.window import run_desktop
    import numpy as np
    ff,probe=str(resolve_ffmpeg()),str(resolve_ffprobe());files=[];warnings=[]
    result=dict(ok=False,screenInputsUsed=False,microphoneUsed=False,audioPlayed=False,physicalUiApproved=False)
    volume=QAudioOutput.setVolume;QAudioOutput.setVolume=lambda output,value:volume(output,0)
    sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    def command(argv):
        p=subprocess.run(argv,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        assert not p.returncode and not p.stderr.strip(),p.stderr.decode(errors='replace')[-2000:]
        return p.stdout
    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext();projects=ctx.contextProperty('projectController')
        media=ctx.contextProperty('mediaController');player=ctx.contextProperty('playerController');timeline=ctx.contextProperty('timelineController')
        preview_outputs={}
        engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows))
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code);value=expression.evaluate()
            assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def until(check):
            end=min(started+180,time.monotonic()+45)
            while time.monotonic()<end:
                if check():return
                QCoreApplication.processEvents();time.sleep(.005)
            assert check(),'Prazo da cópia de sequência excedido.'
        def revision():return suite.get_project(pid)['revision']
        def job(row):
            until(lambda:suite.get_job(row['jobId'])['status'] in ('completed','failed','canceled'))
            state=suite.get_job(row['jobId']);assert state['status']=='completed',state
            return state['result']
        def sequence(sid):return next(s for s in suite._load_project(pid)['sequences'] if s['sequenceId']==sid)
        def media_file(path,label):
            target=root/(label+'.mp4');shutil.copy2(path,target)
            info=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(target)]))
            video=next(s for s in info['streams'] if s['codec_type']=='video')
            assert int(video['nb_frames'])==60 and abs(float(video['duration'])-2)<.001
            command([ff,'-v','error','-xerror','-i',str(target),'-f','null','-'])
            images=np.frombuffer(command([ff,'-v','error','-i',str(target),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(60,int(video['height']),int(video['width']),3)
            pcm=np.frombuffer(command([ff,'-v','error','-i',str(target),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')
            segment=pcm[4800:72000];rms=float(np.sqrt(np.mean(segment**2)))
            hz=float(np.fft.rfftfreq(len(segment),1/48000)[np.argmax(abs(np.fft.rfft(segment)))])
            assert abs(hz-660)<2
            row=dict(name=label,path=str(target),sha256=sha(target),ffprobe=info,fullDecode=True,rms=rms,frequency=hz)
            files.append(row);return images,pcm,row
        def render(label):
            exported=job(suite.start_render(pid,RenderCreate(expectedRevision=revision(),resolution='480p',outputDir=str(root/label))))['export']
            images,pcm,row=media_file(exported['absolutePath'],label)
            preview=job(suite.start_preview(pid,PreviewCreate(expectedRevision=revision(),resolutionDivisor=2,sourceKey=hashlib.sha256(label.encode()).hexdigest()[:32])))['preview']
            preview_images,preview_pcm,preview_row=media_file(suite._preview_dir(pid)/preview['filename'],label+'-preview')
            preview_outputs[label]=(preview_images,preview_pcm,preview_row)
            assert next(s for s in preview_row['ffprobe']['streams'] if s['codec_type']=='video')['height']==240
            return images,pcm,row
        try:
            evaluate('setupWizard.close();abaMonitor=0')
            source=root/'source.mkv'
            command([ff,'-v','error','-f','lavfi','-i','testsrc2=s=320x240:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=2','-c:v','ffv1','-c:a','pcm_s16le',str(source)])
            original_sha=sha(source)
            p=suite.create_project(ProjectCreate(name='Cópia com estado local',width=854,height=480,fps=30));pid=p['projectId'];root_sid=p['activeSequenceId']
            asset=suite.add_local_file(pid,source)
            suite.add_clip(pid,ClipCreate(expectedRevision=revision(),track='video',assetId=asset['assetId']))
            p=suite.add_clip(pid,ClipCreate(expectedRevision=revision(),track='caption',timelineStart=.3,duration=1.2,text='LOCAL'))
            p=suite.nest_clips(pid,SequenceNest(expectedRevision=p['revision'],clipIds=[c['clipId'] for c in p['clips']],name='Conteúdo compartilhado'))
            parent=p['clips'][0]['clipId'];leaf=p['clips'][0]['sequenceId']
            p=suite.create_sequence(pid,SequenceCreate(expectedRevision=revision(),name='Composição local'))
            middle=next(s['sequenceId'] for s in p['sequences'] if s['sequenceId'] not in (root_sid,leaf))
            suite.open_sequence(pid,SequenceOpen(expectedRevision=revision(),sequenceId=middle))
            suite.add_clip(pid,ClipCreate(expectedRevision=revision(),track='video',sequenceId=leaf,sourceEnd=2))
            suite.open_sequence(pid,SequenceOpen(expectedRevision=revision(),sequenceId=root_sid))
            suite.patch_clip(pid,parent,ClipPatch(expectedRevision=revision(),sequenceId=middle))
            # These are persisted/imported sequence-local fields already read
            # by the hierarchical renderer; ordinary UI grade stays project-global.
            raw=suite._load_project(pid);local=next(s for s in raw['sequences'] if s['sequenceId']==middle)
            local.update(grade={'enabled':True,'brightness':.12},captionStyle={'font':'Arial','fontSize':.09,'background':True,'fontColor':'cyan'},
                timecode={'enabled':True,'position':'top-left','fontSize':.06,'color':'yellow','box':True},
                submixes=[{'id':'fx','name':'Local','volume':.5,'pan':0,'output':'master','effects':[]},
                          {'id':'master','name':'Master','volume':.5,'pan':0,'effects':[]}],
                editorNotes={'tag':'preservar descritor completo','nested':[{'value':3}]})
            for track in local['tracks']:track['submixId']='fx'
            suite._save_project(raw)
            original=copy.deepcopy(sequence(middle));leaf_before=copy.deepcopy(sequence(leaf))
            assert projects.openProject(pid);until(lambda:not media._backfill_pending and not media.tasks.active)
            player.setMuted(True);player.preview.cancel()
            # Refusa a antiga projecao destrutiva pelo mesmo slot QML usado
            # pelo menu. Esta prova nao habilita as vistas mapped internas.
            guard_original=copy.deepcopy(suite._load_project(pid))
            suite.patch_clip(pid,parent,ClipPatch(expectedRevision=revision(),
                sourceStart=.5,sourceEnd=1.5,freeze=True,
                effects=[{'type':'brightness','value':.15}]))
            timeline._snapshot();timeline.selectClip(parent)
            guard_before=copy.deepcopy(suite._load_project(pid))
            guard_history=copy.deepcopy(suite.list_history(pid));guard_errors=[]
            guard_handler=guard_errors.append
            timeline.errorOccurred.connect(guard_handler)
            assert evaluate('timelineController.flattenSelected()') is False
            timeline.errorOccurred.disconnect(guard_handler)
            assert suite._load_project(pid)==guard_before and suite.list_history(pid)==guard_history
            assert any('achatar agora perderia' in message for message in guard_errors),guard_errors
            guard_restored=suite._load_project(pid)
            guard_restored['clips']=guard_original['clips']
            suite._save_project(guard_restored)
            timeline._snapshot();player.preview.cancel()
            before,before_pcm,before_row=render('original')
            assert projects.openSequence(middle)
            panel=window.findChild(QObject,'painelSequencias');assert panel is not None
            button=panel.findChild(QObject,'duplicateSequenceButton');assert button is not None and button.property('enabled')
            ids={s['sequenceId'] for s in suite._load_project(pid)['sequences']};old_revision=revision()
            assert QMetaObject.invokeMethod(button,'clicked')
            after=suite._load_project(pid);assert after['revision']==old_revision+1
            duplicate=next(s for s in after['sequences'] if s['sequenceId'] not in ids);duplicate_id=duplicate['sequenceId']
            for key,value in original.items():
                if key not in ('sequenceId','name','clips'):assert duplicate[key]==value,key
            assert {c['clipId'] for c in duplicate['clips']}.isdisjoint(c['clipId'] for c in original['clips'])
            assert duplicate['clips'][0]['sequenceId']==leaf
            assert sequence(middle)==original and sequence(leaf)==leaf_before
            assert projects.openSequence(root_sid)
            suite.patch_clip(pid,parent,ClipPatch(expectedRevision=revision(),sequenceId=duplicate_id))
            copied,copied_pcm,copied_row=render('duplicate')
            maximum=float(np.abs(before.astype('int16')-copied.astype('int16')).mean(axis=(1,2,3)).max())
            assert maximum<2 and len(before_pcm)==len(copied_pcm) and np.max(abs(before_pcm-copied_pcm))<1e-6,maximum
            a,b=preview_outputs['original'],preview_outputs['duplicate']
            preview_maximum=float(np.abs(a[0].astype('int16')-b[0].astype('int16')).mean(axis=(1,2,3)).max())
            assert preview_maximum<2 and len(a[1])==len(b[1]) and np.max(abs(a[1]-b[1]))<1e-6
            assert projects.openSequence(duplicate_id)
            child_id=sequence(duplicate_id)['clips'][0]['clipId']
            assert timeline.addEffect(child_id,'brightness',.12)
            suite.patch_clip(pid,child_id,ClipPatch(expectedRevision=revision(),volume=.6))
            assert projects.openSequence(root_sid)
            edited,_,edited_row=render('edited-duplicate')
            visual_delta=float(np.abs(before.astype('int16')-edited.astype('int16')).mean())
            gain_ratio=edited_row['rms']/copied_row['rms']
            preview_delta=float(np.abs(preview_outputs['duplicate'][0].astype('int16')-preview_outputs['edited-duplicate'][0].astype('int16')).mean())
            preview_gain_ratio=preview_outputs['edited-duplicate'][2]['rms']/preview_outputs['duplicate'][2]['rms']
            assert visual_delta>8 and abs(gain_ratio-.6)<.02,(visual_delta,gain_ratio)
            assert preview_delta>8 and abs(preview_gain_ratio-.6)<.02,(preview_delta,preview_gain_ratio)
            assert sequence(middle)==original and sequence(leaf)==leaf_before
            player.preview.setPausedDivisor(2);player.preview.retry()
            until(lambda:player.preview.state in ('ready','error'))
            assert player.preview.state=='ready',player.preview.message
            assert player._composed_meta['revision']==revision() and player._composed_meta['sourceKey']==player.preview._identity
            player.seekSequence(1)
            until(lambda:player.composedActive and not player._preroll and player._player.videoSink().videoFrame().isValid()
                and abs(player._player.videoSink().videoFrame().startTime()-1000000)<100)
            assert Path(player._player.source().toLocalFile()).resolve()==Path(player.preview._path).resolve() and player.sequenceTime==1
            program_images,_,_=media_file(player.preview._path,'program-latest')
            assert np.abs(program_images.astype('int16')-preview_outputs['edited-duplicate'][0].astype('int16')).mean()<2
            persisted=suite._project_path(pid);expected=suite._load_project(pid)
            assert suite.get_project(pid)['activeSequenceId']==root_sid
            assert sha(source)==original_sha and not warnings,warnings
            result.update(ok=True,projectId=pid,projectPath=str(persisted),projectSha256=sha(persisted),
                originalSequenceId=middle,duplicatedSequenceId=duplicate_id,sharedLeafSequenceId=leaf,
                qmlDuplicateVerified=True,completeLocalStateVerified=True,ownedClipIdsRenewed=True,
                unsafeFlattenQmlRefusedWithoutWrites=True,unsafeFlattenMessages=guard_errors,
                sharedNestedReferencesPreserved=True,sourceAndLeafUnchanged=True,independentDuplicateEditVerified=True,
                createNestSwitchOpenCoreVerified=True,childPublicEditPropagatesVerified=True,programLatestSourceAndPtsVerified=True,
                persistedDescriptorVerified=True,expectedLocalState=copy.deepcopy(next(s for s in expected['sequences'] if s['sequenceId']==duplicate_id)),
                maximumDuplicateRgbError=maximum,maximumDuplicatePreviewRgbError=preview_maximum,pcmIdentical=True,
                editedPictureDifference=visual_delta,editedGainRatio=gain_ratio,editedPreviewDifference=preview_delta,editedPreviewGainRatio=preview_gain_ratio,
                originalSequence=original,sharedLeafSequence=leaf_before,files=files,originals={str(source):original_sha},qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),files=files,qmlWarnings=warnings,
            programSource=player._player.source().toLocalFile(),previewPath=player.preview._path,sequenceTime=player.sequenceTime)
        finally:
            media.shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
