"""R1: private browser pixels, missing SAPI, explicit gestures and child timeouts."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest

from copilot.task_groups import get_history
from editor_core.common import EditorSuiteError, VoiceCreate
from engines.hyperframes import sandbox
from tests.test_commands_desktop import stage as shared_stage, project, _visual_item, _reveal_timeline_item
from tests.test_timeline_edicao import ctl as shared_ctl, _video, _add

stage = shared_stage
ctl = shared_ctl


@pytest.mark.parametrize('kind', ['track', 'effect'])
def test_explicit_gesture_is_one_history_step_across_long_pauses(ctl, kind):
    suite, controller, pid = ctl
    clock = [100.0]
    get_history(suite)._clock = lambda: clock[0]
    if kind == 'effect':
        cid = _add(controller, 'video', _video(suite, pid, 'longgesture', 6), 0)
        assert controller.addEffect(cid, 'brightness', .1)
        eid = controller.effectStack(cid)[0]['id']
        gesture_key = f'effect:{cid}:{eid}'
        change = lambda value: controller.setEffectValue(cid, eid, value)
        read = lambda: controller.effectStack(cid)[0]['value']
        original = .1
    else:
        gesture_key = 'track-volume:voice'
        change = lambda value: controller.setTrackVolume('voice', value)
        read = lambda: next(t['volume'] for t in controller.tracks if t['trackId'] == 'voice')
        original = 1.0
    index = controller.historyIndex
    token = controller.beginParameterGesture(gesture_key)
    assert token
    for value in (.2, .3, .4):
        clock[0] += 5.0  # well beyond the fallback's 0.9 seconds
        assert change(value)
    controller.endParameterGesture(token)
    assert controller.historyIndex == index+1 and read() == .4
    assert controller.undoLast()['ok'] and read() == original
    assert controller.redoLast()['ok'] and read() == .4
    token = controller.beginParameterGesture(gesture_key)
    assert change(.5)
    controller.endParameterGesture(token)
    assert controller.historyIndex == index+2  # separate pointer presses never merge
    assert controller.undoLast()['ok'] and read() == .4


def test_gesture_does_not_absorb_an_independent_durable_change(ctl):
    suite, controller, pid = ctl
    token = controller.beginParameterGesture('track-volume:voice')
    assert controller.setTrackVolume('voice', .8)
    index = controller.historyIndex
    from editor_core.common import TrackPatch
    suite.patch_track(pid, 'music', TrackPatch(expectedRevision=suite.get_project(pid)['revision'], volume=.3))
    assert controller.setTrackVolume('voice', .7)
    controller.endParameterGesture(token)
    assert controller.historyIndex == index+1
    assert controller.undoLast()['ok']
    assert next(t['volume'] for t in controller.tracks if t['trackId'] == 'music') == .3
    assert next(t['volume'] for t in controller.tracks if t['trackId'] == 'voice') == .8


def test_qml_fader_slow_pointer_is_one_step_and_release_ends_gesture(stage):
    controller = project(stage)
    slider = _visual_item(stage, 'trackFader_voice')
    _reveal_timeline_item(stage, slider)
    start = slider.mapToScene(QPoint(round(slider.width()/2), round(slider.height()/2))).toPoint()
    index = controller.historyIndex
    QTest.mousePress(stage['win'], Qt.LeftButton, Qt.NoModifier, start)
    assert controller._parameter_gesture
    QTest.mouseMove(stage['win'], start+QPoint(5, 0), 30)
    QTest.qWait(1100)
    QTest.mouseMove(stage['win'], start+QPoint(10, 0), 30)
    QTest.mouseRelease(stage['win'], Qt.LeftButton, Qt.NoModifier, start+QPoint(10, 0))
    QTest.qWait(40)
    assert controller.historyIndex == index+1 and not controller._parameter_gesture
    assert controller.undoLast()['ok']
    assert next(t['volume'] for t in controller.tracks if t['trackId'] == 'voice') == 1
    assert not stage['warnings'], stage['warnings']


def test_unavailable_system_voice_refuses_before_creating_job_or_asset(stage, monkeypatch):
    controller = project(stage)
    suite = stage['suite']
    pid = controller.projectId
    data = suite._project_path(pid).read_bytes()
    monkeypatch.setattr(suite, '_system_voices', lambda **kwargs: [])
    with pytest.raises(EditorSuiteError) as error:
        suite.start_voice(pid, VoiceCreate(expectedRevision=suite.get_project(pid)['revision'],
            text='Narração brasileira indisponível.', engine='system', addToTimeline=True))
    assert error.value.code == 'SYSTEM_TTS_UNAVAILABLE'
    assert suite._project_path(pid).read_bytes() == data
    assert suite.get_project(pid)['assets'] == []
    stage['voiceController'].refresh()
    from tests.test_voice_desktop import open_voice, wait_for
    open_voice(stage)
    wait_for(lambda: not stage['voiceController'].busy)
    stage['win'].findChild(QObject, 'voiceScript').setProperty('text', 'Narração brasileira.')
    assert stage['voiceController'].systemVoices == []
    assert not stage['win'].findChild(QObject, 'voiceGenerateSystem').property('enabled')
    assert 'disponível' in stage['win'].findChild(QObject, 'voiceSystemChoice').property('displayText')


@pytest.mark.ffmpeg
@pytest.mark.parametrize('browser', ['chrome', 'edge'])
def test_browser_uses_private_profile_and_renders_real_pixels(tmp_path, monkeypatch, browser, record_property):
    paths = [Path('C:/Program Files/Google/Chrome/Application/chrome.exe'),
             Path('C:/Program Files (x86)/Google/Chrome/Application/chrome.exe')] if browser == 'chrome' else [
             Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'),
             Path('C:/Program Files/Microsoft/Edge/Application/msedge.exe')]
    executable = next((p for p in paths if p.is_file()), None)
    if executable is None:
        pytest.skip(browser+' ausente: pixels desse navegador não validados')
    calls = []
    popen = sandbox.subprocess.Popen

    def observed(args, **kwargs):
        if args[0] == str(executable):
            profile = Path(next(a.split('=', 1)[1] for a in args if a.startswith('--user-data-dir=')))
            assert profile.is_absolute() and profile.is_dir() and profile.name == 'browser-profile'
            calls.append(str(profile))
        return popen(args, **kwargs)

    monkeypatch.setattr(sandbox.subprocess, 'Popen', observed)
    from app.bootstrap import resolve_ffmpeg, resolve_ffprobe
    ffmpeg = resolve_ffmpeg()
    output = tmp_path/(browser+'.mp4')
    sandbox.render_web_source(ffmpeg, 'svg', '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="red"/><rect x="100" y="50" width="120" height="80" fill="blue"/></svg>',
                              output, width=320, height=180, fps=24, frames=1, duration=1, navegador=str(executable))
    probe = subprocess.run([resolve_ffprobe(), '-v', 'error', '-count_frames', '-show_streams', '-of', 'json', str(output)],
                           capture_output=True, check=True, timeout=30)
    video = json.loads(probe.stdout)['streams'][0]
    assert video['width'] == 320 and video['height'] == 180 and int(video['nb_read_frames']) == 24
    image = subprocess.run([ffmpeg, '-v', 'error', '-i', str(output), '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1'],
                           capture_output=True, check=True, timeout=30)
    pixels = np.frombuffer(image.stdout, dtype=np.uint8).reshape(180, 320, 3)
    assert pixels[90, 160, 2] > 180 and pixels[90, 160, 0] < 30
    assert pixels[10, 10, 0] > 180 and pixels[10, 10, 2] < 30
    assert len(calls) == 1 and not Path(calls[0]).exists()  # private render work ended
    decode = subprocess.run([ffmpeg, '-v', 'error', '-xerror', '-i', str(output), '-f', 'null', '-'],
                            capture_output=True, check=True, timeout=30)
    assert not probe.stderr.strip() and not image.stderr.strip() and not decode.stderr.strip()
    record_property('private_browser_pixel_proof', json.dumps({'browser': browser, 'profile': calls[0],
        'blue': pixels[90, 160].tolist(), 'red': pixels[10, 10].tolist(), 'ffprobe': video}))
    if os.environ.get('PVS_RELEASE_EVIDENCE_DIR'):
        import shutil
        shutil.copy2(output, Path(os.environ['PVS_RELEASE_EVIDENCE_DIR'])/(browser+'.mp4'))


def test_runner_timeout_terminates_only_its_own_child_tree(tmp_path, monkeypatch):
    from tools import testes_afetados as runner
    monkeypatch.setattr(runner, 'REPO_ROOT', tmp_path)
    monkeypatch.setenv('PVS_TEST_TIMEOUT_SECONDS', '1.2')
    marker = tmp_path/'grandchild.pid'
    source = ("import subprocess,sys,time,pathlib; "
              "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
              "pathlib.Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(60)")
    code = runner._executar_limitado([sys.executable, '-c', source, str(marker)], env=dict(os.environ))
    assert code == 124 and marker.is_file()
    pid = int(marker.read_text())
    if os.name == 'nt':
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if handle:
            try:
                assert kernel.WaitForSingleObject(handle, 0) == 0
            finally:
                kernel.CloseHandle(handle)
    else:
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)


@pytest.mark.parametrize('invalid', ['0', '-1', 'nan', 'inf', 'bad'])
def test_runner_refuses_invalid_limit_before_launch(monkeypatch, invalid):
    from tools import testes_afetados as runner
    monkeypatch.setenv('PVS_TEST_TIMEOUT_SECONDS', invalid)
    with pytest.raises(ValueError):
        runner._limite_segundos()


def test_hidden_runner_preserves_stdout_and_stderr(tmp_path):
    launcher = tmp_path / 'launcher.py'
    root = Path(__file__).resolve().parents[1]
    child = "import sys; print('OUT_PROOF'); print('ERR_PROOF',file=sys.stderr)"
    launcher.write_text(
        'import sys,os\n'
        f'sys.path.insert(0, {str(root)!r})\n'
        'from tools import testes_afetados as runner\n'
        f'child={child!r}\n'
        'raise SystemExit(runner._executar_limitado([sys.executable,"-c",child],env=dict(os.environ)))\n',
        encoding='utf-8')
    env = {**os.environ, 'PVS_TEST_TIMEOUT_SECONDS': '15'}
    result = subprocess.run([sys.executable, str(launcher)], cwd=tmp_path, env=env,
        capture_output=True, text=True, timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    assert result.returncode == 0
    assert 'OUT_PROOF' in result.stdout
    assert 'ERR_PROOF' in result.stderr
