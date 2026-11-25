"""Silent packaged journey for interpolation reuse and lossless smart export."""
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
    os.environ.update(QT_QPA_PLATFORM='offscreen', QT_QUICK_CONTROLS_STYLE='Fusion')
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from editor_suite import ClipCreate, ClipPatch, ProjectCreate, RegionPatch
    from desktop.window import run_desktop
    import numpy as np
    root=Path(data_dir).resolve()
    if root.exists() and any(root.iterdir()):raise ValueError('Use um perfil privado novo.')
    root.mkdir(parents=True)
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    (root/'config.json').write_text(json.dumps({'initialized':True,'ai':{'mode':'none'}}),encoding='utf-8')
    ff,probe=str(resolve_ffmpeg()),str(resolve_ffprobe());started=time.monotonic()
    result=dict(ok=False,screenInputsUsed=False,microphoneUsed=False,audioPlayed=False,physicalUiApproved=False)
    volume=QAudioOutput.setVolume
    QAudioOutput.setVolume=lambda output,value:volume(output,0)
    sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    def cmd(argv):
        p=subprocess.run(argv,capture_output=True,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        assert not p.returncode and not p.stderr.strip(),p.stderr.decode(errors='replace')[-1500:]
        return p.stdout
    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext()
        projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        timeline=ctx.contextProperty('timelineController');player=ctx.contextProperty('playerController');export=ctx.contextProperty('exportController')
        warnings=[];engine.warnings.connect(lambda rows:warnings.extend(row.toString() for row in rows));files=[]
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code);value=expression.evaluate()
            assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def until(check):
            end=min(started+360,time.monotonic()+75)
            while time.monotonic()<end:
                if check():return
                QCoreApplication.processEvents();time.sleep(.005)
            assert check(),'Prazo excedido na jornada de caches.'
        def progress(label):
            (root/'progress.json').write_text(json.dumps(dict(stage=label,seconds=time.monotonic()-started)),encoding='utf-8')
        def retain(path,label,metadata=None):
            target=root/(label+'.mp4')
            if Path(path)!=target:shutil.copy2(path,target)
            info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(target)]))
            cmd([ff,'-v','error','-xerror','-i',str(target),'-f','null','-'])
            row=dict(name=label,path=str(target),sha256=sha(target),ffprobe=info,fullDecode=True)
            if metadata is not None:row['metadata']=json.loads(json.dumps(metadata))
            files.append(row);return target,row
        def image(path):
            info=json.loads(cmd([probe,'-v','error','-select_streams','v:0','-show_streams','-of','json',str(path)]))['streams'][0]
            return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1']),dtype=np.uint8).reshape(-1,int(info['height']),int(info['width']),3)
        def preview(label):
            progress(label);player.refreshPreview();until(lambda:player.preview.state in ('ready','error'))
            assert player.preview.state=='ready',player.preview.message
            assert player._composed_meta['sourceKey']==player.preview._identity
            metadata=player._composed_meta;assert metadata['interpolationCache']['sourceHashesVerified']
            return retain(player.preview._path,label,metadata)
        try:
            evaluate('setupWizard.close();abaMonitor=0')
            for name,filters in (('source',[]),('changed',['-vf','hflip'])):
                cmd([ff,'-v','error','-f','lavfi','-i','testsrc2=s=320x240:r=30:d=4',
                    '-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=4',*filters,
                    '-c:v','rawvideo','-pix_fmt','bgr24','-c:a','pcm_s16le','-shortest',str(root/(name+'.avi'))])
            originals={str(p):sha(p) for p in (root/'source.avi',root/'changed.avi')}
            pid=suite.create_project(ProjectCreate(name='Caches verificados',width=320,height=240,fps=30))['projectId']
            asset=suite.add_local_file(pid,root/'source.avi')
            p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId'],speed=.5,timeInterpolation='optical_flow'))
            cid=p['clips'][0]['clipId']
            p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='caption',timelineStart=1,duration=1,text='ANTES'))
            cue=next(c['clipId'] for c in p['clips'] if c['track']=='caption')
            assert projects.openProject(pid)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            player.setMuted(True);player.preview._debounce.setInterval(20)
            cold,cold_row=preview('interpolation-cold');assert not cold_row['metadata']['interpolationCache']['wholeReused']
            assert cold_row['metadata']['segmentCache']['rendered']==2
            suite.set_region(pid,RegionPatch(expectedRevision=suite.get_project(pid)['revision'],regionIn=1,regionOut=3));timeline.refresh()
            warm,warm_row=preview('interpolation-warm');assert warm_row['metadata']['interpolationCache']['wholeReused']
            assert sha(cold)==sha(warm)
            suite.patch_clip(pid,cue,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],text='DEPOIS'));timeline.refresh()
            local,local_row=preview('interpolation-local-text');local_stats=local_row['metadata']['segmentCache']
            assert local_stats['reused']==1 and local_stats['rendered']==1 and local_stats['textFromCache']==1 and local_stats['baseRendered']==0,local_stats
            suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],speed=.4));timeline.refresh()
            _,speed_row=preview('interpolation-speed');assert speed_row['metadata']['segmentCache']['reused']==0
            assert not speed_row['metadata']['interpolationCache']['wholeReused']
            suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],speed=.5));timeline.refresh()
            optical,_=preview('interpolation-speed-restored')
            suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],timeInterpolation='blending'));timeline.refresh()
            blended,blended_row=preview('interpolation-blending');assert not blended_row['metadata']['interpolationCache']['wholeReused']
            assert blended_row['metadata']['segmentCache']['reused']==0
            optical_frames=image(optical);blended_frames=image(blended)
            assert optical_frames.shape==blended_frames.shape==(240,240,320,3)
            assert float(np.abs(optical_frames.astype('int16')-blended_frames.astype('int16')).mean())>.05
            del blended_frames
            suite.patch_clip(pid,cid,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],timeInterpolation='optical_flow'));timeline.refresh()
            source_before,_=preview('interpolation-before-source-change')
            managed=suite._asset_local_path(suite.get_project(pid),asset['assetId']);stat=managed.stat();before=sha(managed)
            assert (root/'changed.avi').stat().st_size==stat.st_size
            managed.write_bytes((root/'changed.avi').read_bytes());os.utime(managed,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            assert managed.stat().st_size==stat.st_size and managed.stat().st_mtime_ns==stat.st_mtime_ns
            after=sha(managed);assert after!=before
            suite.set_region(pid,RegionPatch(expectedRevision=suite.get_project(pid)['revision'],regionIn=1.1,regionOut=3.1));timeline.refresh()
            changed,changed_row=preview('interpolation-source-changed');assert not changed_row['metadata']['interpolationCache']['wholeReused']
            assert changed_row['metadata']['segmentCache']['reused']==0
            changed_frames=image(changed)
            before_source_frames=image(source_before)
            source_difference=float(np.abs(before_source_frames.astype('int16')-changed_frames.astype('int16')).mean())
            assert source_difference>10,source_difference
            # The authored replacement is hflip. Screen-space captions stay
            # unflipped, so compare the fixed top-two-thirds picture ROI.
            mirror_errors=[float(np.abs(a[:160,::-1].astype('int16')-b[:160].astype('int16')).mean())
                for a,b in zip(before_source_frames,changed_frames,strict=True)]
            assert max(mirror_errors)<6,max(mirror_errors)
            del optical_frames,changed_frames,before_source_frames
            # Source/rate/method invalidation is now proven. Freeze preview
            # requests while exercising the separate final-export cache.
            player.preview.cancel();progress('smart-cold')
            evaluate('exportDialog.open()')
            assert evaluate("exportDialog.resIndex=exportDialog.opts.resolutions.findIndex(function(r){return r.id==='480p'})")>=0
            def export_file(label,smart):
                progress(label);control=window.findChild(QObject,'exportSmartRendering');assert control is not None
                control.setProperty('checked',smart);assert QMetaObject.invokeMethod(control,'toggled')
                out=window.findChild(QObject,'exportOutputDirectory');out.setProperty('text',str(root/label))
                QCoreApplication.processEvents()
                button=window.findChild(QObject,'startExportButton');assert button.property('enabled')
                assert QMetaObject.invokeMethod(button,'clicked')
                until(lambda:export.state in ('done','failed','canceled'))
                assert export.state=='done',export.message
                assert export._last_spec.smartRendering==smart and export._last_spec.resolution=='480p'
                job=suite.get_job(export._job_id);assert job['status']=='completed',job
                row=job['result']['export'];path,record=retain(row['absolutePath'],label)
                record['smartRendering']=row.get('smartRendering');return path,record
            smart_cold,smart_cold_row=export_file('smart-cold',True)
            full,full_row=export_file('smart-full-reference',False)
            smart_warm,smart_warm_row=export_file('smart-warm',True)
            assert smart_cold_row['smartRendering']['used'] and smart_cold_row['smartRendering']['rendered']==2
            assert smart_warm_row['smartRendering']['reused']==2 and smart_warm_row['smartRendering']['rendered']==0
            def compare(actual,reference):
                a,b=image(actual),image(reference);assert a.shape==b.shape==(240,480,854,3),(a.shape,b.shape)
                maximum=0.0;minimum_psnr=100.0
                for x,y in zip(a,b,strict=True):
                    delta=x.astype('float32')-y.astype('float32');maximum=max(maximum,float(np.abs(delta).mean()))
                    minimum_psnr=min(minimum_psnr,float(10*np.log10(255**2/max(1e-8,np.mean(delta**2)))))
                assert maximum<4 and minimum_psnr>32,(maximum,minimum_psnr)
                def audio(path):return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','pipe:1']),dtype='<f4')
                x,y=audio(actual),audio(reference);assert len(x)==len(y)
                assert np.max(abs(x-y))<1e-6
                center=x[4800:96000];frequency=float(np.fft.rfftfreq(len(center),1/48000)[np.argmax(abs(np.fft.rfft(center)))])
                assert abs(frequency-660)<2 and .08<float(np.sqrt(np.mean(center**2)))<.10
                return dict(maximumMeanRgbError=maximum,minimumPsnrDb=minimum_psnr,pcmIdentical=True,frequency=frequency)
            comparisons=[compare(smart_cold,full),compare(smart_warm,full)]
            suite.patch_clip(pid,cue,ClipPatch(expectedRevision=suite.get_project(pid)['revision'],text='EDIÇÃO LOCAL'));timeline.refresh()
            edited,edited_row=export_file('smart-local-edit',True)
            edited_full,edited_full_row=export_file('smart-local-full-reference',False)
            assert edited_row['smartRendering']['reused']==1 and edited_row['smartRendering']['rendered']==1 and edited_row['smartRendering']['audioReused']
            comparisons.append(compare(edited,edited_full))
            # Check stream timing, geometry, tags and exact frame count for
            # every smart/full pair, beyond decoded pixel/sample comparisons.
            for left,right in ((smart_cold_row,full_row),(smart_warm_row,full_row),(edited_row,edited_full_row)):
                for kind in ('video','audio'):
                    a=next(s for s in left['ffprobe']['streams'] if s['codec_type']==kind)
                    b=next(s for s in right['ffprobe']['streams'] if s['codec_type']==kind)
                    for key in ('codec_name','width','height','r_frame_rate','duration','start_time','sample_rate','channels','color_space','color_range','color_transfer','color_primaries'):
                        assert a.get(key)==b.get(key),(key,a.get(key),b.get(key))
            assert all(sha(path)==digest for path,digest in originals.items()) and not warnings,warnings
            result.update(ok=True,files=files,originals=originals,wholeInterpolationReuseVerified=True,
                interpolatedBaseReusedForLocalText=True,rateAndMethodInvalidationVerified=True,
                sameSizeMtimeSourceInvalidationVerified=True,sourceBefore=before,sourceAfter=after,sourceRgbDifference=source_difference,
                sourceMirrorReferenceVerified=True,maximumMeanMirrorRgbError=max(mirror_errors),sourceReferenceRoi=[0,0,320,160],
                qmlSmartExportVerified=True,smartColdWarmLocalVerified=True,smartFullMediaCompatibilityVerified=True,
                smartComparisons=comparisons,qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,files=files,
                previewState=player.preview.state,previewMessage=player.preview.message,exportState=export.state,exportMessage=export.message)
        finally:
            media.shutdown();ctx.contextProperty('multicamController').shutdown()
            player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1
