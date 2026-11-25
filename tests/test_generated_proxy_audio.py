"""Generated proxies must preserve the audio catalog of bilingual sources."""
from pathlib import Path
import sys
import subprocess
import hashlib
import os

TREE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TREE), str(TREE / 'backend'), str(TREE / 'tests')]
import pytest  # noqa: E402
from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import ProjectCreate  # noqa: E402
from test_source_assembly_qml import stage as shared_stage  # noqa: E402
from test_commands_desktop import evaluate  # noqa: E402
from test_media_remove_qml import wait  # noqa: E402
from tests.test_media_library_qml import choose  # noqa: E402

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


@pytest.fixture
def bilingual(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, 'CONFIG_PATH', tmp_path / 'config.json')
    config.CONFIG_PATH.write_text('{"ai":{"mode":"none"}}', encoding='utf-8')
    suite = create_suite(tmp_path / 'editor_suite')
    try:
        source = tmp_path / 'Fonte dual # Português.mkv'
        subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i',
            'color=c=red:s=1280x720:r=10:d=2', '-f', 'lavfi', '-i',
            'sine=frequency=440:duration=2', '-f', 'lavfi', '-i',
            'sine=frequency=660:duration=2', '-map', '0:v:0', '-map', '1:a:0', '-map', '2:a:0',
            '-metadata:s:a:0', 'language=eng', '-metadata:s:a:0', 'title=English',
            '-metadata:s:a:1', 'language=por', '-metadata:s:a:1', 'title=Português',
            '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(source)], check=True, capture_output=True, timeout=30)
        pid = suite.create_project(ProjectCreate(name='Proxy bilíngue', width=1280, height=720, fps=10))['projectId']
        asset = suite.add_local_file(pid, source)
        assert len(asset['audioStreams']) == 2
        yield suite, pid, asset, source
    finally:
        shutdown_suite(suite)


def test_generated_proxy_preserves_every_audio_stream_language_and_title(bilingual):
    suite, pid, asset, _ = bilingual
    proxy = suite.create_proxy(pid, asset['assetId'], '540p')
    path = suite._project_dir(pid) / proxy['proxyPath']
    actual = suite._probe(path)
    assert actual['height'] == 540
    expected = [(s['ordinal'], s['language'], s['title']) for s in asset['audioStreams']]
    assert [(s['ordinal'], s['language'], s['title']) for s in actual['audioStreams']] == expected
    import numpy as np
    for ordinal, hz in [(0, 440), (1, 660)]:
        pcm = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(path), '-map', f'0:a:{ordinal}',
            '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'],
            check=True, capture_output=True, timeout=30).stdout
        samples = np.frombuffer(pcm, dtype='<i2').astype(float)[4000:20000]
        frequencies = np.fft.rfftfreq(len(samples), 1 / 16000)
        peak = frequencies[np.argmax(abs(np.fft.rfft(samples)))]
        assert abs(peak - hz) < 3, (ordinal, peak)


def test_legacy_single_audio_proxy_regenerates_then_reuses_the_valid_catalog(bilingual):
    suite, pid, asset, _ = bilingual
    aid = asset['assetId']
    source, _ = suite.asset_path(pid, aid)
    legacy = suite._project_dir(pid) / 'proxies' / f'{aid}_540p.mp4'
    legacy.parent.mkdir()
    subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-i', str(source),
        '-vf', 'scale=-2:540', '-c:v', 'libx264', '-c:a', 'aac', str(legacy)],
        check=True, capture_output=True, timeout=30)
    with suite.lock:
        project = suite._load_project(pid)
        suite._store_proxy(project, suite._asset(project, aid), legacy.relative_to(suite._project_dir(pid)).as_posix(), '540p')
    digest = hashlib.sha256(legacy.read_bytes()).hexdigest()
    new = suite.create_proxy(pid, aid, '540p')
    path = suite._project_dir(pid) / new['proxyPath']
    assert path != legacy and len(suite._probe(path)['audioStreams']) == 2
    assert hashlib.sha256(legacy.read_bytes()).hexdigest() == digest
    before = path.stat().st_mtime_ns
    assert suite.create_proxy(pid, aid, '540p')['proxyPath'] == new['proxyPath']
    assert path.stat().st_mtime_ns == before


def test_relink_during_generation_cannot_publish_an_old_source_proxy(bilingual, monkeypatch):
    import editor_core.assets as module
    from editor_core.common import AssetRelink, EditorSuiteError
    suite, pid, asset, origin = bilingual
    execute = module.subprocess.run
    def run(command, *args, **kwargs):
        result = execute(command, *args, **kwargs)
        if 'scale=-2:540' in command:
            suite.relink_media(pid, asset['assetId'], AssetRelink(
                expectedRevision=suite.get_project(pid)['revision'], path=str(origin)))
        return result
    monkeypatch.setattr(module.subprocess, 'run', run)
    with pytest.raises(EditorSuiteError) as error:
        suite.create_proxy(pid, asset['assetId'], '540p')
    assert error.value.code == 'MEDIA_CHANGED'
    current = suite._asset(suite.get_project(pid), asset['assetId'])
    assert current.get('mediaGeneration') and not current.get('proxyPath')
    assert not list((suite._project_dir(pid) / 'proxies').iterdir())


def stale_cached_source(suite, pid, aid):
    source, _ = suite.asset_path(pid, aid)
    stamp = source.stat()
    proxy, _ = suite.proxy_path(pid, aid)
    latest = max(stamp.st_mtime_ns, proxy.stat().st_mtime_ns)
    os.utime(source, ns=(stamp.st_atime_ns, latest + 1_000_000_000))


def test_generated_proxy_save_failure_keeps_the_old_file_and_project(bilingual, monkeypatch):
    from editor_core.common import EditorSuiteError
    suite, pid, asset, _ = bilingual
    aid = asset['assetId']
    suite.create_proxy(pid, aid, '540p')
    old, _ = suite.proxy_path(pid, aid)
    document = suite._project_path(pid).read_bytes()
    digest = hashlib.sha256(old.read_bytes()).hexdigest()
    stale_cached_source(suite, pid, aid)
    def fail(project):
        raise OSError('disco cheio privado')
    monkeypatch.setattr(suite, '_save_project', fail)
    with pytest.raises(EditorSuiteError):
        suite.create_proxy(pid, aid, '540p')
    assert suite._project_path(pid).read_bytes() == document
    assert hashlib.sha256(old.read_bytes()).hexdigest() == digest
    assert list(old.parent.iterdir()) == [old]


def test_generated_proxy_exception_after_commit_preserves_its_referenced_file(bilingual, monkeypatch):
    suite, pid, asset, _ = bilingual
    aid = asset['assetId']
    suite.create_proxy(pid, aid, '540p')
    old, _ = suite.proxy_path(pid, aid)
    stale_cached_source(suite, pid, aid)
    original = suite._save_project
    def save(project):
        original(project)
        raise RuntimeError('falha privada após commit')
    monkeypatch.setattr(suite, '_save_project', save)
    with pytest.raises(RuntimeError):
        suite.create_proxy(pid, aid, '540p')
    current, _ = suite.proxy_path(pid, aid)
    assert current != old and current.is_file() and old.is_file()


def test_generated_proxy_is_decoded_with_two_audio_tracks_in_the_real_source(stage, bilingual):
    from PySide6.QtCore import QObject
    from PySide6.QtQml import QQmlEngine, QQmlExpression
    suite = stage['suite']
    origin = bilingual[3]
    pid = suite.create_project(ProjectCreate(name='Fonte bilíngue QML', width=1280, height=720, fps=10))['projectId']
    asset = suite.add_local_file(pid, origin)
    suite.create_proxy(pid, asset['assetId'], '540p')
    assert stage['projectController'].openProject(pid)
    evaluate(stage, 'abaMonitor = 1')
    evaluate(stage, 'sourceMonitor.openAsset("' + asset['assetId'] + '")')
    source = stage['win'].findChild(QObject, 'sourceMonitor')
    mp = source.findChild(QObject, 'sourceMediaPlayer')
    wait(lambda: source.property('canMark'))
    expression = QQmlExpression(QQmlEngine.contextForObject(mp), mp, 'audioTracks.length')
    tracks = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    assert (tracks[0] if isinstance(tracks, tuple) else tracks) == 2
    choose(stage, 'sourceAudioTrack', 1)
    wait(lambda: mp.property('activeAudioTrack') == 1)
    evaluate(stage, 'sourceMonitor.irPara(100000)')
    wait(lambda: mp.property('position') == mp.property('duration') and source.property('canMark'))
    assert evaluate(stage, 'sourceMonitor.marcarOut()')
    assert source.property('sourceOut') <= asset['duration'], (mp.property('duration'), asset['duration'])
    evaluate(stage, 'sourceMonitor.inserir(false)')
    assert len(suite.get_project(pid)['clips']) == 1
    assert suite.get_project(pid)['clips'][0]['audioStream'] == 1
    assert not stage['warnings'], stage['warnings']


def test_proxy_worker_keeps_the_project_captured_before_started_signal(stage, bilingual):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Origem do worker', width=1280, height=720, fps=10))['projectId']
    asset = suite.add_local_file(pid, bilingual[3])
    other = suite.create_project(ProjectCreate(name='Projeto seguinte'))['projectId']
    assert stage['projectController'].openProject(pid)
    ctl = stage['mediaController']
    complete, errors = [], []
    ctl.proxyFinished.connect(complete.append)
    ctl.errorOccurred.connect(errors.append)
    ctl.proxyStarted.connect(lambda: stage['projectController'].openProject(other))
    assert ctl.createProxyWithPreset(asset['assetId'], '540p')
    wait(lambda: bool(complete))
    assert complete == [True] and not errors, errors
    assert stage['mediaController'].projectId == other and not ctl.assets
    assert suite.proxy_path(pid, asset['assetId'])[0].is_file()
    assert not stage['warnings'], stage['warnings']
