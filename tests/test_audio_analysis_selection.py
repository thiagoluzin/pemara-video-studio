"""Real dual audio and delayed jobs exercise analysis identity through QML."""
import json
import subprocess
import threading
import time

import numpy as np
import pytest
from PySide6.QtCore import QObject, QThread
from PySide6.QtQml import QQmlExpression, QQmlEngine
from PySide6.QtTest import QTest

from app.bootstrap import resolve_ffmpeg
from editor_suite import ClipCreate, ProjectCreate
from tests.test_commands_desktop import stage as shared_stage

stage = shared_stage


def wait_for(predicate, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not predicate():
        QTest.qWait(20)
    assert predicate()


def prepare(stage, tmp_path, ordinal=1):
    ff = resolve_ffmpeg()
    source = tmp_path / 'silêncios distintos.mkv'
    subprocess.run([ff, '-v', 'error', '-y',
        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=3:sample_rate=48000',
        '-f', 'lavfi', '-i', "sine=frequency=880:duration=3:sample_rate=48000,volume=0.2,volume=0:enable='lt(t,1.2)'",
        '-f', 'lavfi', '-i', 'color=red:s=64x64:r=10:d=3',
        '-map', '2:v', '-map', '0:a', '-map', '1:a', '-c:v', 'libx264',
        '-c:a', 'pcm_s16le', str(source)], check=True, timeout=30)
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Silêncios por idioma'))['projectId']
    aid = suite.add_local_file(pid, source)['assetId']
    cid = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='music', assetId=aid, mediaComponent='audio', sourceStart=0, sourceEnd=3,
        audioStream=ordinal))['clips'][0]['clipId']
    assert stage['projectController'].openProject(pid)
    stage['timelineController'].selectClip(cid)
    QTest.qWait(30)
    return suite, pid, aid, cid, ff


@pytest.mark.parametrize('ordinal', [0, 1])
def test_inspector_analyzes_chosen_stream_and_hides_other_stream(stage, tmp_path, ordinal):
    suite, pid, aid, cid, ff = prepare(stage, tmp_path, ordinal)
    project_path = suite.projects_root / pid / 'project.json'
    before = project_path.read_bytes()
    source = suite.asset_path(pid, aid)[0]
    # Independent decode verifies the fixture's early silence and actual channels.
    raw = subprocess.run([ff, '-v', 'error', '-i', str(source), '-map', f'0:a:{ordinal}',
        '-ar', '48000', '-ac', '1', '-f', 'f32le', 'pipe:1'],
        check=True, capture_output=True, timeout=30).stdout
    pcm = np.frombuffer(raw, dtype='<f4')
    early = float(np.sqrt(np.mean(pcm[4800:48000] ** 2)))
    late = float(np.sqrt(np.mean(pcm[76800:120000] ** 2)))
    assert early < 1e-7 if ordinal else early > .05
    assert late > .01
    button = next(obj for obj in stage['win'].findChildren(QObject)
                  if obj.property('text') == 'Detectar silêncios')
    button.clicked.emit()
    ctl = stage['audioController']
    wait_for(lambda: bool(ctl.analysis))
    result = ctl.analysis
    assert len(result['silences']) == ordinal, result
    assert result['assetId'] == aid and result['audioStream'] == ordinal
    assert result['projectId'] == pid
    if ordinal:
        assert abs(result['silences'][0]['start']) < .05
        assert abs(result['silences'][0]['end'] - 1.2) < .05
    # Loudness is independently measured after decoding only this selected stream.
    measured = subprocess.run([ff, '-hide_banner', '-nostats', '-i', str(source),
        '-map', f'0:a:{ordinal}', '-vn', '-sn', '-dn', '-af', 'loudnorm=print_format=json',
        '-f', 'null', '-'], check=True, capture_output=True, text=True, timeout=30).stderr
    oracle = json.loads(measured[measured.find('{'):measured.rfind('}') + 1])
    assert abs(float(result['loudness']['input_i']) - float(oracle['input_i'])) < .05
    assert project_path.read_bytes() == before
    stage['timelineController'].setClipAudioStream(cid, 1 - ordinal)
    QTest.qWait(20)
    # Inspector must not show results for the other selected language.
    inspector = next(obj for obj in stage['win'].findChildren(QObject)
                     if obj.metaObject().indexOfMethod('silencios()') >= 0)
    expr = QQmlExpression(QQmlEngine.contextForObject(inspector), inspector, 'silencios().length')
    assert expr.evaluate()[0] == 0
    assert not expr.hasError(), expr.error().toString()
    assert not stage['warnings']


@pytest.mark.parametrize('invalid', [2, True, -1, '1'])
def test_invalid_analysis_stream_never_changes_project(stage, tmp_path, invalid):
    from editor_suite import EditorSuiteError
    suite, pid, aid, cid, ff = prepare(stage, tmp_path)
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    with pytest.raises(EditorSuiteError) as exc:
        suite.audio_analysis(pid, aid, audio_stream=invalid)
    assert exc.value.code == 'INVALID_AUDIO_STREAM'
    assert path.read_bytes() == before


def test_analysis_jobs_publish_only_latest_result_on_qt_thread(stage):
    from desktop.controllers.audio_controller import AudioController
    first_started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    class DelayedSuite:
        def audio_analysis(self, pid, aid, audio_stream=0):
            if aid == 'old':
                first_started.set()
                assert release.wait(5)
                finished.set()
            return {'projectId': pid, 'assetId': aid, 'audioStream': audio_stream,
                    'silences': [], 'loudness': {}}

    ctl = AudioController(DelayedSuite())
    threads = []
    ctl.analysisChanged.connect(lambda: threads.append(QThread.currentThread()))
    try:
        assert ctl.analyzeAsset('p', 'old', 0)
        wait_for(first_started.is_set)
        assert ctl.analyzeAsset('p', 'new', 1)
        wait_for(lambda: ctl.analysis.get('assetId') == 'new')
        release.set()
        wait_for(finished.is_set)
        QTest.qWait(100)
        assert ctl.analysis['assetId'] == 'new'
        assert all(thread == ctl.thread() for thread in threads)
    finally:
        release.set()


def test_failed_ffmpeg_analysis_is_error_not_empty_silence(tmp_path):
    from engines.audio.processor import detect_silence, measure_loudness
    invalid = tmp_path / 'arquivo corrompido.wav'
    invalid.write_bytes(b'not a WAV')
    for fn in (detect_silence, measure_loudness):
        with pytest.raises(RuntimeError):
            fn(resolve_ffmpeg(), invalid)


def test_superseded_analysis_error_does_not_replace_current_result(stage):
    from desktop.controllers.audio_controller import AudioController
    release = threading.Event()
    started = threading.Event()
    done = threading.Event()

    class FailingSuite:
        def audio_analysis(self, pid, aid, audio_stream=0):
            if aid == 'old':
                started.set()
                assert release.wait(5)
                done.set()
                raise RuntimeError('Erro da seleção anterior')
            return {'projectId': pid, 'assetId': aid, 'audioStream': audio_stream,
                    'silences': [], 'loudness': {}}

    ctl = AudioController(FailingSuite())
    errors = []
    ctl.errorOccurred.connect(errors.append)
    try:
        assert ctl.analyzeAsset('p', 'old')
        wait_for(started.is_set)
        assert ctl.analyzeAsset('p', 'new')
        wait_for(lambda: ctl.analysis.get('assetId') == 'new')
        release.set()
        wait_for(done.is_set)
        QTest.qWait(100)
        assert ctl.analysis['assetId'] == 'new' and errors == []
        assert not ctl.analyzeAsset('p', 'new', True)
        assert ctl.analysis == {} and errors == ['Faixa de áudio inválida.']
    finally:
        release.set()


def test_direct_silence_detection_honors_ordinal_and_legacy_default(stage, tmp_path):
    suite, pid, aid, cid, ff = prepare(stage, tmp_path)
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    assert suite.detect_asset_silences(pid, aid)['count'] == 0
    selected = suite.detect_asset_silences(pid, aid, audio_stream=1)
    assert selected['count'] == 1 and selected['audioStream'] == 1
    assert abs(selected['silences'][0]['end'] - 1.2) < .05
    assert path.read_bytes() == before
