"""Real sources, supported relinking and QML verify generation-aware audio provenance."""
import subprocess
from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from editor_suite import EditorSuite, ProjectCreate, ClipCreate, AssetRelink, EditorSuiteError
from editor_core.audio_streams import media_source_key
from tests.test_commands_desktop import stage as shared_stage

stage = shared_stage


def setup(suite, tmp_path):
    ff = resolve_ffmpeg()
    for hz in (440, 880):
        filt = f'sine=frequency={hz}:duration=3:sample_rate=48000'
        if hz == 440:
            filt += ",volume=0:enable='lt(t,1.2)'"
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', filt,
                       str(tmp_path / f'{hz}.wav')], check=True, timeout=30)
    pid = suite.create_project(ProjectCreate(name='Geração de áudio'))['projectId']
    aid = suite.add_local_file(pid, tmp_path / '440.wav')['assetId']
    cid = suite.add_clip(pid, ClipCreate(expectedRevision=suite.get_project(pid)['revision'],
        track='music', assetId=aid, audioStream=0, sourceStart=.5, sourceEnd=2.5,
        timelineStart=1, speed=2, volume=.25))['clips'][0]['clipId']
    return pid, aid, cid, tmp_path / '880.wav'


@pytest.fixture()
def core(tmp_path):
    suite = EditorSuite(tmp_path / 'studio', ffmpeg=resolve_ffmpeg(), ffprobe=resolve_ffprobe())
    try:
        yield suite, setup(suite, tmp_path)
    finally:
        shutdown_suite(suite)


def relink(suite, pid, aid, replacement):
    return suite.relink_media(pid, aid, AssetRelink(expectedRevision=suite.get_project(pid)['revision'],
                                                 path=str(replacement)))


@pytest.mark.parametrize('legacy', [False, True])
def test_old_variant_refused_after_relink_without_writing(core, legacy):
    suite, (pid, aid, cid, replacement) = core
    variant = suite.process_audio(pid, aid, [{'op': 'normalize'}])
    if legacy:
        with suite.lock:
            p = suite._load_project(pid)
            suite._asset(p, variant['assetId']).pop('sourceMediaKey')
            suite._save_project(p)
    new = relink(suite, pid, aid, replacement)
    assert new['mediaGeneration']
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    with pytest.raises(EditorSuiteError) as exc:
        suite.replace_clip_audio_variant(pid, cid, variant['assetId'], suite.get_project(pid)['revision'])
    assert exc.value.code == 'AUDIO_VARIANT_SOURCE_MISMATCH'
    assert path.read_bytes() == before


def test_new_variant_after_relink_preserves_clip_and_identity(core):
    suite, (pid, aid, cid, replacement) = core
    current = relink(suite, pid, aid, replacement)
    old = next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == cid)
    variant = suite.process_audio(pid, aid, [{'op': 'normalize'}])
    assert variant['sourceMediaKey'] == media_source_key(current)
    suite.replace_clip_audio_variant(pid, cid, variant['assetId'], suite.get_project(pid)['revision'])
    new = next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == cid)
    assert new == {**old, 'assetId': variant['assetId']}


def test_legacy_variant_allowed_only_before_any_relink(core):
    suite, (pid, aid, cid, replacement) = core
    variant = suite.process_audio(pid, aid, [{'op': 'normalize'}])
    with suite.lock:
        p = suite._load_project(pid)
        suite._asset(p, variant['assetId']).pop('sourceMediaKey')
        suite._save_project(p)
    suite.replace_clip_audio_variant(pid, cid, variant['assetId'], suite.get_project(pid)['revision'])
    assert next(c for c in suite.get_project(pid)['clips'] if c['clipId'] == cid)['assetId'] == variant['assetId']


def test_relink_during_processing_refuses_publication_and_removes_only_new_output(core, monkeypatch):
    from engines.audio import processor
    suite, (pid, aid, cid, replacement) = core
    original = processor.process_asset
    targets = []
    def wrapped(*args, **kwargs):
        target = original(*args, **kwargs)
        targets.append(target)
        relink(suite, pid, aid, replacement)
        return target
    monkeypatch.setattr(processor, 'process_asset', wrapped)
    with pytest.raises(EditorSuiteError) as exc:
        suite.process_audio(pid, aid, [{'op': 'normalize'}])
    assert exc.value.code == 'MEDIA_CHANGED'
    assert targets and not targets[0].exists()
    assert not any(a.get('source') == 'audio-process' for a in suite.get_project(pid)['assets'])
    assert replacement.exists() and suite.asset_path(pid, aid)[0].exists()


def test_cleanup_failure_retains_unpublished_file_and_source_changed_error(core, monkeypatch):
    from engines.audio import processor
    suite, (pid, aid, cid, replacement) = core
    original = processor.process_asset
    unlink = Path.unlink
    targets = []
    def wrapped(*args, **kwargs):
        target = original(*args, **kwargs)
        targets.append(target)
        relink(suite, pid, aid, replacement)
        return target
    def blocked(path, *args, **kwargs):
        if path in targets:
            raise PermissionError('Arquivo em leitura')
        return unlink(path, *args, **kwargs)
    monkeypatch.setattr(processor, 'process_asset', wrapped)
    monkeypatch.setattr(Path, 'unlink', blocked)
    with pytest.raises(EditorSuiteError) as exc:
        suite.process_audio(pid, aid, [{'op': 'normalize'}])
    assert exc.value.code == 'MEDIA_CHANGED'
    assert targets[0].is_file() and exc.value.details['retainedGeneratedPath'] == str(targets[0])
    assert not any(a.get('source') == 'audio-process' for a in suite.get_project(pid)['assets'])


def test_relinked_sidechain_refuses_stale_duck_publication(core, monkeypatch):
    from engines.audio import processor
    suite, (pid, aid, cid, replacement) = core
    key = suite.add_local_file(pid, replacement)['assetId']
    original = processor.process_asset
    targets = []
    def wrapped(*args, **kwargs):
        target = original(*args, **kwargs)
        targets.append(target)
        relink(suite, pid, key, replacement)
        return target
    monkeypatch.setattr(processor, 'process_asset', wrapped)
    with pytest.raises(EditorSuiteError) as exc:
        suite.process_audio(pid, aid, [{'op': 'duck'}], duck_asset_id=key)
    assert exc.value.code == 'MEDIA_CHANGED'
    assert targets and not targets[0].exists()
    assert not any(a.get('source') == 'audio-process' for a in suite.get_project(pid)['assets'])


@pytest.mark.parametrize('method', ['audio_analysis', 'detect_asset_silences'])
def test_relink_during_analysis_refuses_stale_result(core, monkeypatch, method):
    from engines.audio import processor
    suite, (pid, aid, cid, replacement) = core
    original = processor.detect_silence
    def wrapped(*args, **kwargs):
        result = original(*args, **kwargs)
        relink(suite, pid, aid, replacement)
        return result
    monkeypatch.setattr(processor, 'detect_silence', wrapped)
    with pytest.raises(EditorSuiteError) as exc:
        getattr(suite, method)(pid, aid)
    assert exc.value.code == 'MEDIA_CHANGED'


def test_inspector_hides_stale_analysis_and_variant_after_relink(stage, tmp_path):
    suite = stage['suite']
    pid, aid, cid, replacement = setup(suite, tmp_path)
    assert stage['projectController'].openProject(pid)
    stage['timelineController'].selectClip(cid)
    QTest.qWait(30)
    normalize = next(o for o in stage['win'].findChildren(QObject) if o.property('text') == 'Normalizar')
    results = []
    stage['audioController'].processFinished.connect(results.append)
    normalize.clicked.emit()
    for _ in range(500):
        if results:
            break
        QTest.qWait(20)
    assert results == [True]
    use = stage['win'].findChild(QObject, 'useLatestAudioVariant')
    assert use.property('enabled')
    variant = next(a for a in suite.get_project(pid)['assets'] if a.get('source') == 'audio-process')
    button = next(o for o in stage['win'].findChildren(QObject) if o.property('text') == 'Detectar silêncios')
    button.clicked.emit()
    for _ in range(500):
        if stage['audioController'].analysis:
            break
        QTest.qWait(20)
    assert len(stage['audioController'].analysis['silences']) == 1
    relink(suite, pid, aid, replacement)
    stage['mediaController'].refresh()
    stage['timelineController'].refresh()
    QTest.qWait(30)
    assert not use.property('enabled')
    inspector = next(o for o in stage['win'].findChildren(QObject)
                     if o.metaObject().indexOfMethod('silencios()') >= 0)
    expr = QQmlExpression(QQmlEngine.contextForObject(inspector), inspector, 'silencios().length')
    assert expr.evaluate()[0] == 0 and not expr.hasError()
    path = suite.projects_root / pid / 'project.json'
    before = path.read_bytes()
    assert not stage['audioController'].swapClipSource(pid, cid, variant['assetId'])
    QTest.qWait(20)
    assert path.read_bytes() == before
    assert 'fonte' in stage['win'].property('lastError').lower()
    assert not stage['timelineController'].canUndo()
    assert not stage['warnings']
