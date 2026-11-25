"""Revisão muda por cache de mídia antes/durante o despacho real da prévia."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

TREE = Path(os.environ.get('PVS_REVISION_TREE', Path(__file__).resolve().parents[1])).resolve()
sys.path[:0] = [str(TREE),str(TREE/'backend')]
from app.bootstrap import create_suite, shutdown_suite, resolve_ffmpeg, resolve_ffprobe
from desktop.controllers.preview_controller import PreviewController
from editor_suite import ProjectCreate, ClipCreate, EditorSuiteError
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

@pytest.mark.ffmpeg
@pytest.mark.parametrize('when',['before_dispatch','during_dispatch','genuine_error'])
def test_preview_revision_race_recovers_without_hiding_real_errors(tmp_path,when):
    app = QGuiApplication.instance() or QGuiApplication([])
    source = tmp_path/'blue.mkv'
    subprocess.run([resolve_ffmpeg(),'-v','error','-f','lavfi','-i',
        'color=c=blue:s=320x240:r=20:d=0.4','-c:v','ffv1',str(source)],check=True,capture_output=True,timeout=30)
    suite = create_suite(tmp_path/'suite')
    controller = PreviewController(suite)
    states = []
    controller.changed.connect(lambda:states.append(controller.state))
    try:
        pid = suite.create_project(ProjectCreate(name='Revision race',width=320,height=240,fps=20))['projectId']
        aid = suite.add_local_file(pid,source)['assetId']
        suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
            track='video',assetId=aid,sourceStart=0,sourceEnd=.4))
        controller.setProjectId(pid)
        controller._timer.stop()
        controller._debounce.stop()
        original = suite.start_preview
        def publish_cache_metadata():
            # Mesmo commit de assets.py: somente thumb/wave, com revisão nova.
            with suite.lock:
                p = suite._load_project(pid)
                p['assets'][0]['thumbPath'] = 'cache/thumbnails/test.jpg'
                p['assets'][0]['wavePath'] = 'cache/waveforms/test.json'
                suite._save_project(p)
        if when == 'before_dispatch':
            publish_cache_metadata()
        elif when == 'during_dispatch':
            def raced_start(project_id,spec):
                suite.start_preview = original
                publish_cache_metadata()
                return original(project_id,spec)
            suite.start_preview = raced_start
        else:
            def broken_start(*args):
                raise EditorSuiteError('DISK_FULL','Sem espaço para prévia.',500)
            suite.start_preview = broken_start
        controller._start()
        if when == 'genuine_error':
            assert controller.state == 'error'
            assert 'Sem espaço' in controller.message
            assert not controller._job
            assert not controller._debounce.isActive()
            return
        assert controller.state != 'error', controller.message
        controller._timer.setInterval(20)
        controller._timer.start()
        deadline = time.monotonic()+30
        while controller.state != 'ready' and time.monotonic()<deadline:
            QTest.qWait(20)
        assert controller.state == 'ready',controller.message
        assert 'error' not in states,states
        assert controller._revision == suite.get_project(pid)['revision']
        metadata = json.loads(subprocess.run([resolve_ffprobe(),'-v','error','-show_streams',
            '-of','json',controller._path],check=True,capture_output=True,timeout=30).stdout)
        assert metadata['streams'][0]['width'] == 320
        assert metadata['streams'][0]['height'] == 240
        assert metadata['streams'][0]['color_space'] == 'bt709'
        assert Path(controller._path).is_file()
        assert app is not None
    finally:
        controller.shutdown()
        shutdown_suite(suite)
