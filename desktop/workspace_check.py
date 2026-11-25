"""One bounded offscreen L3 acceptance journey; never opens the user's desktop."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import traceback
import faulthandler


def run(data_dir,*,reopen=False):
    # This explicit diagnostic always stays offscreen, even without an env override.
    os.environ['QT_QPA_PLATFORM']='offscreen'
    os.environ['QT_QUICK_CONTROLS_STYLE']='Fusion'
    from PySide6.QtCore import QObject,QCoreApplication
    from PySide6.QtQml import QQmlEngine,QQmlExpression
    from app.bootstrap import resolve_ffmpeg,resolve_ffprobe
    from desktop.window import run_desktop
    from desktop.controllers.workspace_controller import WorkspaceController
    from editor_suite import ProjectCreate,RenderCreate

    if not data_dir:
        print(json.dumps({'ok':False,'error':'Use --data-dir com uma pasta privada nova.'}));return 1
    root=Path(data_dir).resolve()
    previous=None
    if reopen:
        if not (root/'result.json').is_file() or (root/'reopen-result.json').exists():
            print(json.dumps({'ok':False,'error':'Nenhuma jornada privada nova para reabrir.'}));return 1
        previous=json.loads((root/'result.json').read_bytes())
        if not previous.get('ok') or previous.get('mode')!='workspace':return 1
    elif root.exists() and any(root.iterdir()):
        print(json.dumps({'ok':False,'error':'O ensaio exige uma pasta privada nova.'}));return 1
    root.mkdir(parents=True,exist_ok=True)
    result={'ok':False,'mode':'workspace-reopen' if reopen else 'workspace','screenUsed':False,'microphoneUsed':False,'audioPlayed':False}
    started=time.monotonic();ff=resolve_ffmpeg();probe=resolve_ffprobe()
    trace=(root/('reopen-threads.log' if reopen else 'threads.log')).open('w',encoding='utf-8')
    faulthandler.dump_traceback_later(40,file=trace)

    def ready(suite,engine,app):
        window=engine.rootObjects()[0];warnings=[]
        engine.warnings.connect(lambda rows:warnings.extend(r.toString() for r in rows))
        def until(predicate,seconds=90):
            deadline=min(started+210,time.monotonic()+seconds)
            while time.monotonic()<deadline:
                if predicate():return
                QCoreApplication.processEvents();time.sleep(.01)
            assert predicate(),'A jornada L3 excedeu o limite de espera.'
        def evaluate(code):
            expression=QQmlExpression(QQmlEngine.contextForObject(window),window,code)
            value=expression.evaluate();assert not expression.hasError(),expression.error().toString()
            return value[0] if isinstance(value,tuple) else value
        def controller(name):return engine.rootContext().contextProperty(name+'Controller')
        projects=controller('project');timeline=controller('timeline');player=controller('player')
        workspace=projects.workspace
        def stage(name):
            (root/'progress.json').write_text(json.dumps({'stage':name,'elapsed':time.monotonic()-started}),encoding='utf-8')
        try:
            stage('create-real-media')
            evaluate('setupWizard.close()')
            player.setMuted(True)
            if reopen:
                assert projects.openProject(previous['projectId'])
                assert suite.get_project(previous['projectId'])['clips']==previous['projectClips']
                groups={'library':'libraryPane','monitors':'sourceMonitor','tools':'toolsPane','timeline':'timeline'}
                assert workspace.uiState=={'tools':8,'monitor':1}
                assert evaluate('abaFerramentas')==8 and evaluate('abaMonitor')==1
                for key,name in groups.items():
                    item=window.findChild(QObject,name);assert item is not None
                    until(lambda item=item:item.window()!=window and item.window().isVisible(),5)
                    assert workspace.panels[key]['detached']
                assert 'L3 completo' in workspace.layouts
                assert not warnings,warnings
                result.update(ok=True,newProcessRestored=True,restoredGroups=list(groups),tabsRestored=True,projectPreserved=True)
                return
            original=root/'source.mp4'
            subprocess.run([ff,'-v','error','-f','lavfi','-i','color=red:s=320x240:r=30:d=2',
                '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=2',
                '-c:v','libx264','-c:a','aac','-shortest',str(original)],check=True,capture_output=True,
                timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
            pid=suite.create_project(ProjectCreate(name='L3 privado'))['projectId']
            asset=suite.add_local_file(pid,original);assert projects.openProject(pid)
            assert timeline.addClipFromAsset('video',asset['assetId'],0)
            cid=suite.get_project(pid)['clips'][0]['clipId'];timeline.selectClip(cid);timeline.setPlayhead(.75)
            original_clips=suite.get_project(pid)['clips'];decoder=player._player
            assert evaluate('executeCommand("view.layouts")')
            until(lambda:evaluate('layoutDialog.opened'),5)
            groups={'library':'libraryPane','monitors':'sourceMonitor','tools':'toolsPane','timeline':'timeline'}
            items={k:window.findChild(QObject,n) for k,n in groups.items()};floating={}
            for key,item in items.items():
                stage('detach-'+key)
                assert item is not None
                before=item.window()
                # Popup delegates live under the overlay visual tree, not under
                # the main window's QObject ownership tree.
                clicked=evaluate('''(function() {
                    function find(node) {
                        if (node.objectName === %s) { node.clicked(); return true; }
                        var children = node.children || [];
                        for (var i=0;i<children.length;i++) if(find(children[i])) return true;
                        return false;
                    }
                    return find(layoutDialog.contentItem);
                })()''' % json.dumps('detach-'+key))
                assert clicked,'Botão de destaque não encontrado: '+key
                until(lambda item=item,before=before:item.window()!=before,5);floating[key]=item.window()
                assert floating[key].isVisible() and player._player is decoder
                assert suite.get_project(pid)['clips']==original_clips
            evaluate('layoutDialog.close()')
            stage('history')
            assert timeline.addTextClip('Estado compartilhado',0,.5)
            assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==original_clips
            assert timeline.redoLast()['ok'] and len(suite.get_project(pid)['clips'])==2
            assert timeline.undoLast()['ok'] and suite.get_project(pid)['clips']==original_clips
            evaluate('abaFerramentas=8; abaMonitor=1')
            assert workspace.saveLayout('L3 completo',{'tools':8,'monitor':1})
            saved=json.loads(workspace._path.read_bytes())
            for key in groups:
                stage('close-'+key)
                floating[key].close();until(lambda key=key:not workspace.panels[key]['detached'],5)
            assert workspace.applyLayout('L3 completo')
            stage('reload-layout')
            for key,item in items.items():until(lambda item=item,key=key:item.window()==floating[key] and floating[key].isVisible(),5)
            assert evaluate('abaFerramentas')==8 and evaluate('abaMonitor')==1
            restored=WorkspaceController(suite)
            assert restored.uiState=={'tools':8,'monitor':1}
            assert all(restored.panels[k]['detached'] for k in groups)
            assert all(restored.panels[k]['width']==saved['panels'][k]['width'] for k in groups)
            search=window.findChild(QObject,'mediaSearch');floating['library'].requestActivate();search.forceActiveFocus()
            until(lambda:workspace.textInputActive,5)
            # Exercise real render/preview while the same live panels are detached.
            def job_result(job):
                jid=job['jobId'];until(lambda:suite.get_job(jid)['status'] in ('completed','failed','canceled','interrupted'))
                value=suite.get_job(jid);assert value['status']=='completed',value;return value
            exported=job_result(suite.start_render(pid,RenderCreate(expectedRevision=suite.get_project(pid)['revision'],
                resolution='480p',encoder='cpu',outputDir=str(root/'out'))))
            player.refreshPreview()
            until(lambda:player.preview.state in ('ready','error','canceled'))
            assert player.preview.state=='ready',player.preview.message
            preview_path=Path(player.preview._path);assert preview_path.is_file()
            evaluate('abaMonitor=0')
            assert player.playSequence()
            until(lambda:player._player.videoSink().videoFrame().isValid(),15)
            player.pauseSequence()
            output=next((root/'out').glob('*.mp4'))
            info=json.loads(subprocess.run([probe,'-v','error','-show_streams','-show_format','-of','json',str(output)],
                check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW).stdout)
            video=next(s for s in info['streams'] if s['codec_type']=='video');audio=next(s for s in info['streams'] if s['codec_type']=='audio')
            assert (video['codec_name'],video['width'],video['height'],int(video['nb_frames']))==('h264',854,480,60)
            assert audio['codec_name']=='aac' and abs(float(info['format']['duration'])-2)<.05
            decoded=subprocess.run([ff,'-v','error','-i',str(output),'-f','null','-'],capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
            assert decoded.returncode==0 and not decoded.stderr
            assert player._player is decoder and suite.get_project(pid)['clips']==original_clips
            stage('reset-layout')
            assert evaluate('executeCommand("view.reset_layout")')
            until(lambda:all(not workspace.panels[k]['detached'] for k in groups),5)
            for item in items.values():assert item.window()==window
            assert not warnings,warnings
            result.update(ok=True,groups=list(groups),samePanelInstances=True,sameDecoder=True,sharedUndoRedo=True,
                layoutReloaded=True,sourceFocusGuard=True,fullReset=True,qmlWarnings=warnings,
                exportPath=str(output),exportSha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                frames=60,seconds=2,width=854,height=480,fullDecode=True,previewCompleted=player.preview.state=='ready',
                exportCompleted=exported['status']=='completed',previewPath=str(preview_path),liveFrameReceived=True)
            # Leave the actual last-session layout detached, then verify a cold
            # process restores it without invoking Apply or regenerating media.
            assert workspace.applyLayout('L3 completo')
            until(lambda:all(workspace.panels[k]['detached'] for k in groups),5)
            result.update(projectId=pid,projectClips=original_clips)
        except Exception as exc:
            result.update(error=str(exc)[:2000],traceback=traceback.format_exc(),qmlWarnings=warnings)
        finally:
            stage('close-main')
            (root/('reopen-before-close.json' if reopen else 'before-close.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
            window.close();app.quit()
    code=run_desktop(root/'data',on_ready=ready)
    faulthandler.cancel_dump_traceback_later();trace.close()
    result.update(exitCode=code,elapsedSeconds=round(time.monotonic()-started,3))
    (root/('reopen-result.json' if reopen else 'result.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(result,indent=2,ensure_ascii=True));return 0 if result['ok'] and code==0 else 1
