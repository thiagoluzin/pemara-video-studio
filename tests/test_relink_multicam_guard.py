"""Relinking preserves intervals and audio used only by a saved multicam source."""
import pytest
from tests.test_media_relink import files as files
from app.bootstrap import create_suite,shutdown_suite
from editor_suite import ProjectCreate,MulticamCreate,MulticamPatch,AssetRelink,EditorSuiteError


@pytest.mark.ffmpeg
def test_relink_checks_multicam_out_before_any_clip_is_applied(tmp_path,files):
    suite=create_suite(tmp_path/'suite')
    try:
        pid=suite.create_project(ProjectCreate(name='Saved multicam'))['projectId']
        a=suite.add_local_file(pid,files['original'])['assetId'];b=suite.add_local_file(pid,files['replacement'])['assetId']
        suite.create_multicam(pid,MulticamCreate(expectedRevision=suite.get_project(pid)['revision'],assetIds=[a,b]))
        assert not suite.get_project(pid)['clips']
        document=suite._project_path(pid);before=document.read_bytes()
        with pytest.raises(EditorSuiteError) as error:
            suite.relink_media(pid,a,AssetRelink(expectedRevision=suite.get_project(pid)['revision'],path=str(files['short'])))
        assert error.value.code=='MEDIA_TOO_SHORT'
        assert document.read_bytes()==before
    finally:shutdown_suite(suite)


@pytest.mark.ffmpeg
def test_shutdown_forwards_cancel_to_probe_and_reaps_owned_process(tmp_path,files,monkeypatch):
    from desktop.controllers.media_controller import MediaController
    from engines.media.process import run_media_process
    from PySide6.QtGui import QGuiApplication
    from tests.test_media_remove_qml import wait
    app=QGuiApplication.instance() or QGuiApplication([])
    suite=create_suite(tmp_path/'suite');controller=None;owned=[]
    try:
        pid=suite.create_project(ProjectCreate(name='Relink cancellation'))['projectId']
        aid=suite.add_local_file(pid,files['original'])['assetId'];suite.ensure_asset_previews(pid,aid)
        controller=MediaController(suite);controller.setProjectId(pid)
        wait(lambda:not controller._backfill_pending)
        document=suite._project_path(pid);before=document.read_bytes()
        def blocked_probe(path,*,cancel_event=None):
            assert cancel_event is not None,'Relink must forward its cancellation token into probe IO.'
            return run_media_process(['ffmpeg','-v','error','-re','-f','lavfi','-i','sine=duration=60','-f','null','-'],
                timeout=5,cancel_event=cancel_event,process_started=owned.append)
        monkeypatch.setattr(suite,'_probe',blocked_probe)
        assert controller.relink.start(aid,str(files['replacement']))
        wait(lambda:bool(owned));controller.shutdown()
        assert not controller.relink._thread.is_alive() and not controller.relink.busy
        assert owned[0].poll() is not None and document.read_bytes()==before
        assert app is not None
    finally:
        if controller is not None:controller.shutdown()
        for process in owned:
            if process.poll() is None:process.kill();process.communicate()
        shutdown_suite(suite)


@pytest.mark.ffmpeg
@pytest.mark.parametrize('selection',['angle','master','none'])
def test_relink_preserves_multicam_audio_choices_or_explicit_silence(tmp_path,files,selection):
    from editor_core.multicam_edit import validated_source
    suite=create_suite(tmp_path/'suite')
    try:
        pid=suite.create_project(ProjectCreate(name='Multicam audio identity'))['projectId']
        a=suite.add_local_file(pid,files['original'])['assetId'];b=suite.add_local_file(pid,files['replacement'])['assetId']
        source=suite.create_multicam(pid,MulticamCreate(expectedRevision=suite.get_project(pid)['revision'],assetIds=[a,b]))['multicam']
        angle=source['angles'][0]['angleId']
        patch={'audioMode':'none','angles':[{'angleId':angle,'audioStream':1 if selection=='angle' else (-1 if selection=='none' else 0)}]}
        if selection=='master':patch.update(audioMode='master',masterAngleId=angle,masterAudioStream=1)
        suite.patch_multicam(pid,source['multicamId'],MulticamPatch(expectedRevision=suite.get_project(pid)['revision'],**patch))
        before=suite._project_path(pid).read_bytes()
        request=AssetRelink(expectedRevision=suite.get_project(pid)['revision'],path=str(files['silent'] if selection=='none' else files['replacement']))
        if selection=='none':
            suite.relink_media(pid,a,request)
            project=suite._load_project(pid)
            assert validated_source(suite,project,project['multicam'][0])['audioMode']=='none'
        else:
            with pytest.raises(EditorSuiteError) as error:suite.relink_media(pid,a,request)
            assert error.value.code=='MEDIA_AUDIO_STREAM_MISSING'
            assert suite._project_path(pid).read_bytes()==before
    finally:shutdown_suite(suite)
