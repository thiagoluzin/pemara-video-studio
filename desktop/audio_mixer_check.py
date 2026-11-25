"""Silent mixer UI/history/composition proof with explicit independent DSP."""
from __future__ import annotations
import hashlib,json,os,shutil,subprocess,time,traceback
from pathlib import Path


def run(data_dir,reopening=False):
    try:return _run(data_dir,reopening)
    except Exception as exc:
        traceback.print_exc();print(json.dumps(dict(ok=False,error=str(exc))));return 1


def _run(data_dir,reopening):
    os.environ['QT_QPA_PLATFORM']='offscreen';os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    root=Path(data_dir).resolve()
    if not reopening:
        assert not root.exists() or not any(root.iterdir());root.mkdir(parents=True,exist_ok=True)
        (root/'config.json').write_text(json.dumps(dict(initialized=True,ai=dict(mode='none'))),encoding='utf-8')
    os.environ['PEMARA_EDITOR_CONFIG']=str(root/'config.json')
    from app.bootstrap import ensure_backend_on_path,resolve_ffmpeg,resolve_ffprobe
    ensure_backend_on_path()
    from PySide6.QtCore import QCoreApplication,QObject,QMetaObject,Q_ARG
    from PySide6.QtMultimedia import QAudioOutput
    from PySide6.QtQml import QQmlExpression,QQmlEngine
    from desktop.window import run_desktop
    from editor_suite import ProjectCreate,ClipCreate,RenderCreate,SequenceCreate,SequenceOpen
    import numpy as np
    original=QAudioOutput.setVolume;QAudioOutput.setVolume=lambda output,_value:original(output,0)
    started=time.monotonic();ff,probe=resolve_ffmpeg(),resolve_ffprobe()
    result=dict(ok=False,screenInputsUsed=False,microphoneUsed=False,audioPlayed=False)
    def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    def cmd(args):return subprocess.run(args,check=True,capture_output=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    def ready(suite,engine,app):
        window=engine.rootObjects()[0];ctx=engine.rootContext();timeline=ctx.contextProperty('timelineController');player=ctx.contextProperty('playerController');projects=ctx.contextProperty('projectController');media=ctx.contextProperty('mediaController')
        warnings=[];engine.warnings.connect(lambda rows:warnings.extend(r.toString() for r in rows))
        def until(predicate,seconds=35):
            end=min(started+240,time.monotonic()+seconds)
            while time.monotonic()<end:
                if predicate():return
                QCoreApplication.processEvents();time.sleep(.004)
            assert predicate(),'Condition timed out'
        def evaluate(obj,code):
            expression=QQmlExpression(QQmlEngine.contextForObject(obj),obj,code);value=expression.evaluate()
            assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def find(name):
            direct=window.findChild(QObject,name)
            if direct is not None:return direct
            def walk(node):
                if node.objectName()==name:return node
                for child in getattr(node,'childItems',lambda:[])():
                    found=walk(child)
                    if found is not None:return found
                return None
            return walk(window.contentItem())
        def item(name):until(lambda:find(name) is not None);return find(name)
        def click(name,checked=None):
            obj=item(name);assert obj.property('enabled')
            if checked is not None:obj.setProperty('checked',checked)
            assert QMetaObject.invokeMethod(obj,'clicked')
        def slide(name,key,value):
            token=timeline.beginParameterGesture(key)
            for current in (value-.01,value):
                obj=item(name);obj.setProperty('value',current);assert QMetaObject.invokeMethod(obj,'moved')
            timeline.endParameterGesture(token)
        def choose(name,bus_id):
            index=next(i for i,b in enumerate(timeline.mixBuses) if b['id']==bus_id)
            obj=item(name);obj.setProperty('currentIndex',index);assert QMetaObject.invokeMethod(obj,'activated',Q_ARG(int,index))
        def bus(bus_id):return next(b for b in timeline.mixBuses if b['id']==bus_id)
        def progress(stage):(root/'progress.json').write_text(json.dumps(dict(stage=stage,seconds=time.monotonic()-started)),encoding='utf-8')
        try:
            from desktop.controllers import decoder_acceleration
            for output_player in decoder_acceleration._PLAYERS.values():
                audio=output_player.audioOutput()
                if audio is not None:audio.setVolume(0);audio.setMuted(True)
            evaluate(window,'setupWizard.close()')
            if reopening:
                expected=json.loads((root/'result.json').read_bytes());assert expected['ok']
                assert window.property('abaFerramentas')==9,window.property('abaFerramentas')
                assert projects.openProject(expected['projectId']);timeline.refresh()
                assert suite.get_project(expected['projectId'])['submixes']==expected['expectedBuses']
                state=suite.get_edit_state(expected['projectId'])
                assert state['sequenceState']==expected['expectedSequenceState']
                assert item('audioMixPanel') is not None
                result.update(ok=True,persistenceVerified=True,layoutTabRestored=True)
            else:
                evaluate(window,'abaMonitor=0;abaFerramentas=9')
                progress('sources');voice=root/'Voz á.mkv';music=root/'Música.wav'
                cmd([ff,'-v','error','-f','lavfi','-i','color=red:s=854x480:r=30:d=2','-f','lavfi','-i',"aevalsrc=exprs='0.4*sin(2*PI*440*t)|0.4*sin(2*PI*440*t)':s=48000:d=2",'-c:v','ffv1','-c:a','pcm_f32le',str(voice)])
                cmd([ff,'-v','error','-f','lavfi','-i',"aevalsrc=exprs='0.2*sin(2*PI*880*t)|0.2*sin(2*PI*880*t)':s=48000:d=2",'-c:a','pcm_f32le',str(music)])
                voice_audio=root/'Voz.wav';cmd([ff,'-v','error','-i',str(voice),'-vn','-c:a','pcm_f32le',str(voice_audio)])
                original_hashes={str(p):sha(p) for p in (voice,voice_audio,music)}
                pid=suite.create_project(ProjectCreate(name='Mesa real',width=854,height=480,fps=30))['projectId'];aid=suite.add_local_file(pid,voice)['assetId'];mid=suite.add_local_file(pid,music)['assetId'];vid=suite.add_local_file(pid,voice_audio)['assetId']
                p=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=aid,sourceStart=0,sourceEnd=2));video_id=p['clips'][0]['clipId']
                p=suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='voice',assetId=vid,sourceStart=0,sourceEnd=2));voice_id=next(c['clipId'] for c in p['clips'] if c['track']=='voice')
                suite.add_clip(pid,ClipCreate(expectedRevision=p['revision'],track='music',assetId=mid,sourceStart=0,sourceEnd=2))
                assert projects.openProject(pid);until(lambda:not media._backfill_pending and not media.tasks.active);timeline.refresh();timeline.selectClip(voice_id)
                # Picture-only copy: its source audio must not double the voice.
                assert timeline.toggleClipMuted(video_id) and timeline.setClipVolume(voice_id,.5)
                preview=player.preview;preview._debounce.setInterval(1000)
                progress('ui-history')
                item('mixBusName').setProperty('text','Subgrupo voz');click('mixBusCreate')
                new_id=next(b['id'] for b in timeline.mixBuses if b['name']=='Subgrupo voz')
                choose('mixTrackRoute_voice',new_id);choose('mixBusOutput_'+new_id,'dialogue')
                assert next(t for t in timeline.mixTracks if t['trackId']=='voice')['mixDestination']==new_id
                assert item('mixTrackRoute_voice').property('currentIndex')==next(i for i,b in enumerate(timeline.mixBuses) if b['id']==new_id)
                for name,key,value in [('mixTrackVolume_voice','track-volume:voice',.5),('mixTrackPan_voice','track-pan:voice',.5),('mixTrackVolume_music','track-volume:music',.5),('mixBusVolume_'+new_id,'mix:'+new_id+':volume',.5),('mixBusPan_'+new_id,'mix:'+new_id+':pan',-.5),('mixBusVolume_dialogue','mix:dialogue:volume',.5),('mixBusPan_dialogue','mix:dialogue:pan',.25),('mixBusVolume_music','mix:music:volume',.5),('mixBusVolume_master','mix:master:volume',.5)]:slide(name,key,value)
                choose('mixBusOutput_dialogue',new_id)
                assert 'ciclo' in str(window.property('lastError')) and bus('dialogue')['output']=='master'
                assert not item('mixBusRemove_master').property('enabled') and not item('mixBusOutput_master').property('enabled')
                # Registry parameters/order/enable/delete are real bus edits.
                kinds=['']+[e['id'] for e in timeline.audioEffectCatalog]
                def add_effect(kind):
                    obj=item('mixFxAdd_'+new_id);index=kinds.index(kind);obj.setProperty('currentIndex',index);assert QMetaObject.invokeMethod(obj,'activated',Q_ARG(int,index))
                    return bus(new_id)['effects'][-1]
                low=add_effect('low_pass');slide('mixFxParam_'+new_id+'_'+low['id']+'_frequencia','mix-fx:'+new_id+':'+low['id']+':frequencia',700)
                limiter=add_effect('limiter');click('mixFxUp_'+new_id+'_'+limiter['id']);assert bus(new_id)['effects'][0]['id']==limiter['id']
                click('mixFxEnable_'+new_id+'_'+limiter['id'],False);assert bus(new_id)['effects'][0]['enabled'] is False
                click('mixFxRemove_'+new_id+'_'+limiter['id']);assert len(bus(new_id)['effects'])==1
                assert timeline.undoLast()['ok'] and timeline.undoLast()['ok'] and timeline.undoLast()['ok']
                assert [e['id'] for e in bus(new_id)['effects']]==[low['id'],limiter['id']]
                click('mixFxRemove_'+new_id+'_'+limiter['id'])
                # Removal/undo repairs both open and closed sequence routes.
                main_id=suite.get_project(pid)['activeSequenceId'];p=suite.create_sequence(pid,SequenceCreate(expectedRevision=timeline.revision,name='Fechada'))
                other_id=next(s['sequenceId'] for s in p['sequences'] if s['sequenceId']!=main_id)
                timeline.refresh();click('mixBusRemove_'+new_id)
                assert all(next(t for t in s['tracks'] if t['trackId']=='voice')['submixId']=='dialogue' for s in suite.get_edit_state(pid)['sequenceState']['sequences'])
                assert timeline.undoLast()['ok']
                assert all(next(t for t in s['tracks'] if t['trackId']=='voice')['submixId']==new_id for s in suite.get_edit_state(pid)['sequenceState']['sequences'])
                # Open the other sequence and return, retaining global buses.
                suite.open_sequence(pid,SequenceOpen(expectedRevision=timeline.revision,sequenceId=other_id));timeline.refresh()
                assert next(t for t in timeline.mixTracks if t['trackId']=='voice')['mixDestination']==new_id
                suite.open_sequence(pid,SequenceOpen(expectedRevision=timeline.revision,sequenceId=main_id));timeline.refresh();timeline.selectClip(voice_id)
                # Existing track mute and solo controls share the same history.
                click('mixTrackMute_voice');assert next(t for t in timeline.mixTracks if t['trackId']=='voice')['muted']
                assert timeline.undoLast()['ok']
                files={};states=[];preview._debounce.setInterval(20)
                def samples(path):return np.frombuffer(cmd([ff,'-v','error','-i',str(path),'-vn','-ac','2','-ar','48000','-f','f32le','-']),dtype='<f4').reshape(-1,2)
                def capture(label,voice_enabled=True,music_enabled=True,master_enabled=True):
                    progress(label);player.refreshPreview();until(lambda:preview.state in ('ready','error'));assert preview.state=='ready',preview.message
                    until(lambda:player.composedActive and not player._preroll and player._composed_meta.get('sourceKey')==preview._identity)
                    player.seekSequence(.5);sink=player._player.videoSink();until(lambda:not player._preroll and sink.videoFrame().isValid() and abs(sink.videoFrame().startTime()-500000)<1000)
                    assert sink.videoFrame().toImage().pixelColor(10,10).red()>220
                    pre=root/(label+'-preview.mp4');shutil.copy2(preview._path,pre)
                    job=suite.start_render(pid,RenderCreate(expectedRevision=timeline.revision,encoder='cpu',resolution='480p',outputDir=str(root/(label+'-export'))))
                    until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled'));assert suite.get_job(job['jobId'])['status']=='completed',suite.get_job(job['jobId'])
                    exported=next((root/(label+'-export')).glob('*.mp4'));reference=root/(label+'-reference.wav')
                    graph=(f'[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume={.25 if voice_enabled else 0},pan=stereo|c0=0.5*c0|c1=c1,volume=0.5,lowpass=f=700:poles=2,pan=stereo|c0=c0|c1=0.5*c1,volume=0.5,pan=stereo|c0=0.75*c0|c1=c1[v];'
                        f'[1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume={.25 if music_enabled else 0}[m];'
                        f'[v][m]amix=inputs=2:normalize=0,volume={.5 if master_enabled else 0},alimiter=limit=0.95:latency=1:level=0,atrim=duration=2[out]')
                    cmd([ff,'-v','error','-i',str(voice),'-i',str(music),'-filter_complex',graph,'-map','[out]','-c:a','pcm_f32le',str(reference)])
                    expected=samples(reference);measurements=[]
                    files[label+'-reference']=dict(path=str(reference),sha256=sha(reference),fullDecode=True)
                    for kind,path in [('preview',pre),('export',exported)]:
                        info=json.loads(cmd([probe,'-v','error','-show_streams','-of','json',str(path)]));v=next(s for s in info['streams'] if s['codec_type']=='video');a=next(s for s in info['streams'] if s['codec_type']=='audio')
                        assert (v['width'],v['height'],int(v['nb_frames']))==(854,480,60) and a['channels']==2 and a['sample_rate']=='48000'
                        cmd([ff,'-v','error','-xerror','-i',str(path),'-f','null','-']);actual=samples(path);n=min(len(actual),len(expected));pad=4800
                        target=expected[pad:n-pad].astype(float);observed=actual[pad:n-pad].astype(float)
                        rms=float(np.sqrt(np.mean(target**2)));error=float(np.sqrt(np.mean((observed-target)**2)))
                        measurement=dict(rmsError=error,normalizedRmsError=error/rms if rms else None,peak=float(np.max(abs(actual))))
                        assert error<.0005 and (error/rms<.05 if rms else measurement['peak']<.000001),measurement
                        files[label+'-'+kind]=dict(path=str(path),sha256=sha(path),ffprobe=info,fullDecode=True,measurement=measurement);measurements.append(measurement)
                    states.append(dict(name=label,sourceKey=preview._identity,measurements=measurements))
                capture('full-mix')
                player.setMuted(True);player.playSequence();until(lambda:player.audioLevels['active']);player.pauseSequence();assert not player.audioLevels['active']
                click('mixBusMute_'+new_id,True);capture('bus-muted',voice_enabled=False);assert timeline.undoLast()['ok']
                click('mixBusSolo_dialogue',True);capture('bus-solo',music_enabled=False);assert timeline.undoLast()['ok']
                click('mixTrackSolo_voice');capture('track-solo',music_enabled=False);assert timeline.undoLast()['ok']
                click('mixBusMute_master',True);capture('master-muted',master_enabled=False);assert timeline.undoLast()['ok']
                assert not warnings,warnings
                for number,(path,digest) in enumerate(original_hashes.items()):
                    assert sha(path)==digest
                    cmd([ff,'-v','error','-xerror','-i',path,'-f','null','-'])
                    files['source-'+str(number)]=dict(path=path,sha256=digest,fullDecode=True)
                state=suite.get_edit_state(pid)
                result.update(ok=True,mixerUiVerified=True,sharedHistoryVerified=True,closedSequenceRoutesVerified=True,invalidGraphRefused=True,
                    busEffectsVerified=True,masterMuteVerified=True,hierarchicalSoloVerified=True,trackSoloVerified=True,pcmMeterStillWorks=True,
                    projectId=pid,expectedBuses=suite.get_project(pid)['submixes'],expectedSequenceState=state['sequenceState'],files=files,states=states,qmlWarnings=warnings)
        except Exception as exc:result.update(error=str(exc),traceback=traceback.format_exc(),qmlWarnings=warnings,appError=str(window.property('lastError')))
        finally:media.shutdown();ctx.contextProperty('multicamController').shutdown();player.pauseSequence();window.close();app.quit()
    try:code=run_desktop(root/'data',on_ready=ready)
    finally:QAudioOutput.setVolume=original
    result.update(exitCode=code,seconds=time.monotonic()-started);(root/('reopen-result.json' if reopening else 'result.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8');print(json.dumps(result));return 0 if result['ok'] else 1
