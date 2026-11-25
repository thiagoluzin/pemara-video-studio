"""Private preview quality, resolution, pause-clock and cache journey."""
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
    try:
        return _run(data_dir)
    except Exception as exc:
        traceback.print_exc()
        print(json.dumps({'ok': False, 'mode': 'preview-quality-check', 'error': str(exc)}))
        return 1


def _run(data_dir):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE'] = 'Fusion'
    from PySide6.QtCore import QCoreApplication, QObject, QMetaObject, Q_ARG
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression, QQmlEngine
    from app.bootstrap import ensure_backend_on_path, resolve_ffmpeg, resolve_ffprobe
    ensure_backend_on_path()
    from editor_suite import ProjectCreate, ClipCreate, PreviewCreate, RenderCreate, AssetRelink
    root = Path(data_dir).resolve() if data_dir else None
    if root is None or (root.exists() and any(root.iterdir())):
        raise ValueError('Use uma pasta privada nova.')
    root.mkdir(parents=True, exist_ok=True)
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    (root/'config.json').write_text(json.dumps({'initialized':True,'ai':{'mode':'none'}}),encoding='utf-8')
    from desktop.window import run_desktop
    started = time.monotonic()
    ff, probe = resolve_ffmpeg(), resolve_ffprobe()
    result = dict(ok=False, mode='preview-quality-check', screenInputsUsed=False,
                  microphoneUsed=False, audioPlayed=False, physicalDragApproved=False)
    original_volume = QAudioOutput.setVolume

    def silent(output, _value):
        original_volume(output, 0)
    QAudioOutput.setVolume = silent

    def command(args):
        return subprocess.run(args, check=True, capture_output=True, timeout=40,
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout

    def ready(suite, engine, app):
        import numpy as np
        window = engine.rootObjects()[0]
        ctx = engine.rootContext()
        projects = ctx.contextProperty('projectController')
        media = ctx.contextProperty('mediaController')
        timeline = ctx.contextProperty('timelineController')
        player = ctx.contextProperty('playerController')
        warnings = []
        engine.warnings.connect(lambda rows: warnings.extend(row.toString() for row in rows))

        def evaluate(code):
            expression = QQmlExpression(QQmlEngine.contextForObject(window), window, code)
            value = expression.evaluate()
            assert not expression.hasError(), expression.error().toString()
            return value[0] if isinstance(value, tuple) else value

        def until(predicate):
            deadline = min(started + 360, time.monotonic() + 45)
            while time.monotonic() < deadline:
                if predicate():
                    return
                QCoreApplication.processEvents()
                time.sleep(.004)
            assert predicate(), 'Condição não chegou no prazo'

        def item(name):
            direct = window.findChild(QObject, name)
            if direct is not None:
                return direct
            def walk(node):
                if node.objectName() == name:
                    return node
                for child in getattr(node, 'childItems', lambda: [])():
                    found = walk(child)
                    if found is not None:
                        return found
                return None
            found = walk(window.contentItem())
            assert found is not None, name
            return found

        def digest(path):
            return hashlib.sha256(path.read_bytes()).hexdigest()

        def checkpoint(name):
            (root/'progress.json').write_text(json.dumps(dict(stage=name,seconds=time.monotonic()-started)),encoding='utf-8')

        def activate(name,index):
            box=item(name)
            box.setProperty('currentIndex',index)
            assert QMetaObject.invokeMethod(box,'activated',Q_ARG(int,index))

        try:
            evaluate('setupWizard.close();abaMonitor=0')
            for name in ['sourceMediaPlayer','multicamMediaPlayer']:
                audio=window.findChild(QObject,name).property('audioOutput')
                audio.setProperty('volume',0.0);audio.setProperty('muted',True)
                assert audio.property('volume')==0
            from editor_core.edit_commands import SetClipFieldsCommand
            from editor_core.cache_policy import cache_size, budget_mib, total_budget_mib
            import re
            files={};observed=[]
            checkpoint('source')
            def make_source(path,flip=False):
                filters=['hflip'] if flip else []
                for i,color in enumerate(['red','green','blue','yellow','cyan','magenta','orange','gray']):
                    filters.append(f"drawbox=x=0:y=0:w=iw/4:h=ih/4:color={color}:t=fill:enable='gte(t,{i})*lt(t,{i+1})'")
                command([ff,'-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=30:d=8',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=8','-vf',','.join(filters),
                    '-c:v','ffv1','-pix_fmt','yuv420p','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709',
                    '-c:a','pcm_s16le',str(path)])
            video=root/'Padrão detalhado á.mkv';make_source(video)
            originals={str(video):digest(video)}
            pid=suite.create_project(ProjectCreate(name='Prévia e cache',width=640,height=360,fps=30))['projectId']
            aid=suite.add_local_file(pid,video)['assetId']
            p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=8))
            video_id=p['clips'][0]['clipId'];root_sequence=p['activeSequenceId']
            original_media=suite._asset_local_path(p,aid);originals[str(original_media)]=digest(original_media)
            revision=p['revision'];key='e'*32
            a=suite.start_preview(pid,PreviewCreate(expectedRevision=revision,resolutionDivisor=1,sourceKey=key,segmentCache=True))
            same=suite.start_preview(pid,PreviewCreate(expectedRevision=revision,resolutionDivisor=1,sourceKey=key,segmentCache=True))
            assert same['jobId']==a['jobId']
            b=suite.start_preview(pid,PreviewCreate(expectedRevision=revision,resolutionDivisor=1,sourceKey=key,segmentCache=True,highQualityPlayback=False))
            assert b['jobId']!=a['jobId']
            until(lambda:suite.get_job(b['jobId'])['status'] in ('completed','failed','canceled'))
            assert suite.get_job(b['jobId'])['status']=='completed',suite.get_job(b['jobId'])
            api_meta=suite.get_job(b['jobId'])['result']['preview']
            assert api_meta['highQualityPlayback'] is False and api_meta['encoding']['crf']==28
            assert projects.openProject(pid)
            until(lambda:not media._backfill_pending and not media.tasks.active)
            preview=player.preview;preview._debounce.setInterval(20)
            sink=item('programVideoOutput').property('videoSink')
            assert player._player.videoSink()==sink
            frame_debug_clock=[0.0]
            def ready_at(target=.4):
                player.refreshPreview()
                until(lambda:preview.state in ('ready','error'))
                assert preview.state=='ready',preview.message
                until(lambda:player.composedActive and player._composed_meta.get('sourceKey')==preview._identity
                    and preview._revision==suite.get_project(pid)['revision'])
                stream=json.loads(command([probe,'-v','error','-select_streams','v:0','-show_streams','-of','json',str(preview._path)]))['streams'][0]
                sar=stream.get('sample_aspect_ratio','1:1').split(':')
                ratio=int(sar[0])/int(sar[1])
                display_width=int(stream['width']);display_height=round(int(stream['height'])/ratio)
                player.seekSequence(target)
                def matches():
                    frame=sink.videoFrame()
                    _,pts,tolerance=player._paused_preview_target(target)
                    if time.monotonic()-frame_debug_clock[0]>1:
                        frame_debug_clock[0]=time.monotonic()
                        (root/'last-frame.json').write_text(json.dumps(dict(target=target,expectedPts=pts,tolerance=tolerance,width=frame.width(),height=frame.height(),pts=frame.startTime(),valid=frame.isValid(),viewport=str(frame.surfaceFormat().viewport()),preroll=player._preroll,pending=str(player._pending),playerPosition=player._player.position(),mediaStatus=str(player._player.mediaStatus()),playerError=player._player.errorString(),metadata=player._composed_meta,decoderState=player.decoderAccelerationState)),encoding='utf-8')
                    return (frame.isValid() and abs(frame.startTime()-pts)<=tolerance and not player._preroll
                        and frame.width()==display_width and frame.height()==display_height)
                until(matches)
            def retain(label):
                path=root/(label+'.mp4');shutil.copy2(preview._path,path)
                metadata=json.loads(json.dumps(player._composed_meta))
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                info=json.loads(command([probe,'-v','error','-show_streams','-of','json',str(path)]))
                v=next(r for r in info['streams'] if r['codec_type']=='video')
                assert int(v['nb_frames'])==round(metadata['duration']*30)
                files[label]=dict(path=str(path),sha256=digest(path),metadata=metadata,ffprobe=info,fullDecode=True)
                return path,metadata
            def render(label):
                job=suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],encoder='cpu',resolution='480p',outputDir=str(root/label)))
                until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'))
                assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
                path=next((root/label).glob('*.mp4'))
                command([ff,'-v','error','-xerror','-i',str(path),'-f','null','-'])
                files[label]=dict(path=str(path),sha256=digest(path),fullDecode=True)
                return path
            preview.retry();ready_at()
            before_export=render('export-before')
            model=suite.get_project(pid)
            stable_fields={k:model.get(k) for k in ('clips','assets','tracks','settings','sequences','activeSequenceId','grade','submixes')}
            dimensions={1:(640,360),2:(320,180),4:(160,90),8:(80,44)}
            for index,divisor in enumerate((1,2,4,8)):
                checkpoint('resolution-'+str(divisor))
                activate('previewResolution',index);activate('pausedPreviewResolution',index)
                preview.retry();ready_at()
                assert (player._composed_meta['width'],player._composed_meta['height'])==dimensions[divisor]
                assert preview.compositionDurationMs>=0 and not preview.compositionCacheHit
                path,metadata=retain('high-d'+str(divisor))
                assert metadata['encoding']['crf']==18 and metadata['highQualityPlayback']
                player.playSequence()
                until(lambda:player.sequencePlaying and player.frameDropMetrics['measurementFrames']>=6)
                metrics=dict(player.frameDropMetrics)
                assert metrics['measuredFps']>0 and str(item('previewFrameRate').property('text')).startswith('FPS:')
                player.pauseSequence()
                observed.append(dict(divisor=divisor,width=dimensions[divisor][0],height=dimensions[divisor][1],
                    frames=int(files['high-d'+str(divisor)]['ffprobe']['streams'][0]['nb_frames']),
                    compositionDurationMs=preview.compositionDurationMs,metrics=metrics,
                    decoderState=player.decoderAccelerationState,decoderDetail=player.decoderAccelerationDetail,displayWidth=sink.videoFrame().width(),displayHeight=sink.videoFrame().height()))
            checkpoint('independent-pause')
            activate('previewResolution',2);activate('pausedPreviewResolution',0);ready_at(2.4)
            player.playSequence()
            until(lambda:player.sequencePlaying and player._composed_meta.get('width')==160)
            until(lambda:player.frameDropMetrics['measurementFrames']>=3)
            paused_at=player.sequenceTime;player.pauseSequence()
            assert player.sequenceTime==paused_at and preview.playbackDivisor==4 and preview.pausedDivisor==1
            ready_at(paused_at)
            assert player.sequenceTime==paused_at and sink.videoFrame().width()==640
            pause_pts=sink.videoFrame().startTime()/1e6
            checkpoint('draft')
            quality=item('highQualityPlayback');quality.setProperty('checked',False)
            assert QMetaObject.invokeMethod(quality,'toggled')
            ready_at(paused_at)
            draft,draft_metadata=retain('draft-full')
            assert not preview.highQualityPlayback and draft_metadata['encoding']['crf']==28
            assert draft_metadata['encoding']['audioKbps']==192
            assert preview.playbackDivisor==4 and preview.pausedDivisor==1
            assert b'crf=28.0' in draft.read_bytes() and b'crf=18.0' in (root/'high-d1.mp4').read_bytes()
            reference=root/'compression-reference.mp4';work=root/'reference-work';work.mkdir()
            ref_command,_=suite._render_command(suite.get_project(pid),reference,profile='preview',encoder='cpu',
                preview=True,work_dir=work,spec={'resolutionDivisor':1,'crf':0,'preset':'veryfast'},metadata={})
            command(ref_command)
            def psnr(path,label):
                measured=subprocess.run([ff,'-v','info','-i',str(path),'-i',str(reference),'-lavfi','psnr','-an','-f','null','-'],capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)
                assert measured.returncode==0,measured.stderr[-1000:]
                log=measured.stderr.decode('utf-8',errors='replace');(root/(label+'-psnr.log')).write_text(log,encoding='utf-8')
                return float(re.findall(r'average:([0-9.]+)',log)[-1])
            high_psnr=psnr(root/'high-d1.mp4','high');draft_psnr=psnr(draft,'draft')
            assert high_psnr>draft_psnr,(high_psnr,draft_psnr)
            unchanged=suite.get_project(pid)
            assert all(unchanged.get(k)==v for k,v in stable_fields.items())
            after_export=render('export-after')
            assert digest(before_export)==digest(after_export)
            checkpoint('local-text-cache')
            p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='caption',text='CACHE A',timelineStart=.5,duration=1))
            caption_id=next(c['clipId'] for c in p['clips'] if c['track']=='caption')
            timeline.refresh();ready_at()
            _,caption_a=retain('caption-a')
            # Creating the caption track can change global track/style defaults;
            # local reuse is asserted for the subsequent text edit on stable tracks.
            assert caption_a['segmentCache']['total']==2 and caption_a['segmentCache']['rendered']>=1,caption_a['segmentCache']
            assert timeline._execute(SetClipFieldsCommand(clip_id=caption_id,fields={'text':'CACHE B'}))
            ready_at();_,caption_b=retain('caption-b')
            assert caption_b['segmentCache']['reused']==1 and caption_b['segmentCache']['textFromCache']==1,caption_b['segmentCache']
            assert digest(root/'caption-a.mp4')!=digest(root/'caption-b.mp4')
            checkpoint('grade-effect-source')
            grade=ctx.contextProperty('gradeController')
            assert grade.setEnabled(True) and grade.setField('brightness',10)
            ready_at();_,graded=retain('graded')
            assert graded['segmentCache']['reused']==0
            assert timeline.addEffect(video_id,'brightness',.1)
            ready_at();_,effected=retain('effected')
            assert effected['segmentCache']['reused']==0
            other=root/'Outra fonte á.mkv';make_source(other,True);originals[str(other)]=digest(other)
            suite.relink_media(pid,aid,AssetRelink(expectedRevision=suite.get_project(pid)['revision'],path=str(other)))
            media.refresh();timeline.refresh()
            until(lambda:not media._backfill_pending and not media.tasks.active)
            ready_at();relinked_path,relinked=retain('relinked')
            assert relinked['segmentCache']['reused']==0
            new_media=suite._asset_local_path(suite.get_project(pid),aid);originals[str(new_media)]=digest(new_media)
            checkpoint('trim-and-undo')
            assert timeline.commitTrim(video_id,'end',7.5)
            ready_at();_,trimmed=retain('trimmed')
            assert abs(trimmed['duration']-7.5)<.001
            assert timeline.undoLast()['ok']
            ready_at();restored,_=retain('trim-undo')
            assert digest(restored)==digest(relinked_path)
            checkpoint('child-invalidation')
            timeline.selectClip(video_id);timeline.addToSelection(caption_id)
            assert timeline.nestSelected()
            nested=suite.get_project(pid);child=nested['clips'][0]['sequenceId']
            ready_at();_,nested_before=retain('nested-before')
            assert projects.openSequence(child)
            child_video=next(c['clipId'] for c in suite.get_project(pid)['clips'] if c['track']=='video')
            assert timeline.setClipVolume(child_video,.5)
            assert projects.openSequence(root_sequence)
            ready_at();_,nested_after=retain('nested-after')
            assert nested_after['segmentCache']['reused']==0
            checkpoint('cache-controls')
            evaluate('settingsDialog.open()')
            assert 'Total global:' in str(item('cacheUsage').property('text'))
            item('cacheBudget').setProperty('value',0)
            assert QMetaObject.invokeMethod(item('saveCacheBudget'),'clicked') and budget_mib(suite)==0
            kept=Path(preview._path)
            assert QMetaObject.invokeMethod(item('clearPreviewCache'),'clicked')
            assert cache_size(suite,pid)==0 and kept.is_file()
            item('totalCacheBudget').setProperty('value',0)
            assert QMetaObject.invokeMethod(item('saveTotalCacheBudget'),'clicked') and total_budget_mib(suite)==0
            assert 'preservado' in str(item('cacheMessage').property('text'))
            evaluate('settingsDialog.close()')
            preview.retry();ready_at();_,zero_cache=retain('zero-cache')
            assert zero_cache['segmentCache']['bytes']==0 and cache_size(suite,pid)==0
            quality.setProperty('checked',True);assert QMetaObject.invokeMethod(quality,'toggled')
            ready_at();final_preview,final_metadata=retain('final-preview')
            final_export=render('final-export')
            def roi(path):
                return np.frombuffer(command([ff,'-v','error','-i',str(path),'-vf','crop=iw/8:ih/8:iw/16:ih/16,scale=1:1:flags=area,format=rgb24','-f','rawvideo','-']),dtype=np.uint8).reshape(-1,3)
            a_rgb,b_rgb=roi(final_preview),roi(final_export)
            assert len(a_rgb)==len(b_rgb)==240
            rgb_error=float(np.abs(a_rgb.astype(float)-b_rgb.astype(float)).max())
            assert rgb_error<=6,rgb_error
            gains=[]
            for path in (final_preview,final_export):
                pcm=np.frombuffer(command([ff,'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','f32le','-']),dtype='<f4')[24000:72000]
                hz=float(np.fft.rfftfreq(len(pcm),1/48000)[np.argmax(abs(np.fft.rfft(pcm)))])
                gain=float(np.sqrt(np.mean(pcm**2))/(.125/2**.5))
                assert abs(hz-440)<2 and abs(gain-.5)<.02,(hz,gain)
                gains.append(gain)
            assert not warnings,warnings
            assert all(digest(Path(p))==value for p,value in originals.items())
            result.update(ok=True,previewQualityVerified=True,resolutionsVerified=True,pausedClockVerified=True,
                cacheControlsAndInvalidationVerified=True,observed=observed,pauseTime=paused_at,pausePts=pause_pts,
                qualityComparison=dict(highPsnr=high_psnr,draftPsnr=draft_psnr,reference=str(reference),referenceSha256=digest(reference),
                    referenceScope='Same native pre-encode graph at CRF 0; compression comparison, not an independent effects/HDR oracle.'),
                exportUnchanged=True,queueQualityDedupVerified=True,apiDraftMetadata=api_meta,
                cacheCases=dict(captionA=caption_a,captionB=caption_b,grade=graded,effect=effected,source=relinked,
                    trim=trimmed,nestedBefore=nested_before,nestedAfter=nested_after,zeroBudget=zero_cache),
                finalRgbError=rgb_error,finalAudioGains=gains,files=files,sourceOriginalsUnchanged=originals,qmlWarnings=warnings)
        except Exception as exc:
            result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,appError=evaluate('lastError'),
                previewState=player.preview.state,previewMessage=player.preview.message)
        finally:
            media.shutdown();ctx.contextProperty('multicamController').shutdown()
            player.pauseSequence();window.close();app.quit()
    try:
        code=run_desktop(root/'data',on_ready=ready)
    finally:
        QAudioOutput.setVolume=original_volume
    result.update(exitCode=code,seconds=time.monotonic()-started)
    (root/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
    return 0 if result['ok'] else 1

