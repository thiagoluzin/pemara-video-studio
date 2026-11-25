"""Source audio choices through real Qt controls, assembly, history and rendering."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QObject, Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtMultimedia import QAudioBufferOutput, QAudioFormat
from PySide6.QtGui import QImage, QColor

from editor_core.common import ClipInsert, ClipOverwrite, EditorSuiteError, ProjectCreate
from tests.test_commands_desktop import evaluate, key
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from tests.test_media_library_qml import choose, click
from tests.test_media_remove_qml import wait
from tests.test_source_assembly_qml import stage as shared_stage

bilingual, stage = shared_bilingual, shared_stage
pytestmark = pytest.mark.ffmpeg


def open_bilingual(stage, bilingual, proxy=True):
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='Fonte áudio', width=1280, height=720, fps=10))['projectId']
    asset = suite.add_local_file(pid, bilingual[3])
    if proxy:
        suite.create_proxy(pid, asset['assetId'], '540p')
    assert stage['projectController'].openProject(pid)
    wait(lambda: not stage['mediaController']._backfill_pending)
    evaluate(stage, 'abaMonitor = 1')
    QTest.qWait(160)
    evaluate(stage, 'sourceMonitor.openAsset("' + asset['assetId'] + '")')
    source = stage['win'].findChild(QObject, 'sourceMonitor')
    mp = source.findChild(QObject, 'sourceMediaPlayer')
    wait(lambda: source.property('canMark'))
    return suite, pid, asset, source, mp


@pytest.mark.parametrize('overwrite', [False, True])
def test_source_audio_chooser_transfers_original_ordinal_and_history(stage, bilingual, overwrite):
    suite, pid, asset, source, mp = open_bilingual(stage, bilingual)
    if overwrite:
        stage['win'].resize(1000, 720)
        QTest.qWait(100)
    chooser = source.findChild(QObject, 'sourceAudioTrack')
    assert chooser is not None and chooser.property('enabled')
    before = suite._project_path(pid).read_bytes()
    choose(stage, 'sourceAudioTrack', 1)
    wait(lambda: mp.property('activeAudioTrack') == 1)
    assert 'Português' in chooser.property('currentText')
    for pos, button in ((.3, 'sourceMarkIn'), (1.5, 'sourceMarkOut')):
        evaluate(stage, f'sourceMonitor.irPara({pos})')
        wait(lambda pos=pos: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(pos))
        click(stage, button)
    evaluate(stage, 'abaMonitor = 0')
    evaluate(stage, 'abaMonitor = 1')
    QTest.qWait(160)
    assert source.property('selectedAudioStream') == 1
    assert source.property('sourceIn') == .3 and source.property('sourceOut') == 1.5
    assert stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(1.5)
    assert suite._project_path(pid).read_bytes() == before
    errors = []
    stage['timelineController'].errorOccurred.connect(errors.append)
    button = source.findChild(QObject, 'sourceOverwrite' if overwrite else 'sourceInsert')
    clicked = []
    button.clicked.connect(lambda: clicked.append(True))
    click(stage, 'sourceOverwrite' if overwrite else 'sourceInsert')
    clips = suite.get_project(pid)['clips']
    assert len(clips) == 1 and clips[0]['audioStream'] == 1, (
        source.property('lastError'), errors, stage['warnings'], clicked,
        button.mapToScene(button.position()), source.height(), source.width(), mp.property('activeAudioTrack'))
    assert (clips[0]['sourceStart'], clips[0]['sourceEnd']) == (.3, 1.5)
    ctl = stage['timelineController']
    assert ctl.undoLast()['ok'] and suite.get_project(pid)['clips'] == []
    assert ctl.redoLast()['ok'] and suite.get_project(pid)['clips'] == clips
    assert stage['projectController'].openProject(pid)
    assert suite.get_project(pid)['clips'] == clips
    assert not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('model,method', [(ClipInsert, 'insert_clip'), (ClipOverwrite, 'overwrite_clip')])
def test_source_assembly_rejects_missing_audio_without_mutation(bilingual, model, method):
    suite, pid, asset, _ = bilingual
    before = suite._project_path(pid).read_bytes()
    spec = model(expectedRevision=suite.get_project(pid)['revision'], track='video',
                 assetId=asset['assetId'], sourceStart=.3, sourceEnd=1.5, audioStream=2)
    with pytest.raises(EditorSuiteError) as exc:
        getattr(suite, method)(pid, spec)
    assert exc.value.code == 'INVALID_AUDIO_STREAM'
    assert suite._project_path(pid).read_bytes() == before


def test_source_audio_popup_guards_shortcuts_and_project_switch(stage, bilingual):
    suite, _, _, source, mp = open_bilingual(stage, bilingual)
    choose(stage, 'sourceAudioTrack', 1)
    evaluate(stage, 'sourceMonitor.irPara(.5)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5))
    click(stage, 'sourceAudioTrack')
    assert evaluate(stage, 'dialogoAberto')
    key(stage, Qt.Key_I)
    assert source.property('sourceIn') == -1
    key(stage, Qt.Key_Escape)
    pid = suite.create_project(ProjectCreate(name='Outro áudio'))['projectId']
    assert stage['projectController'].openProject(pid)
    assert source.property('selectedAudioStream') == -1 and source.property('assetId') == ''
    assert not stage['warnings'], stage['warnings']


def peak(samples, rate):
    samples = samples[:rate]
    assert len(samples) >= rate // 4
    return np.fft.rfftfreq(len(samples), 1 / rate)[np.argmax(abs(np.fft.rfft(samples)))]


def test_source_decoder_outputs_the_language_selected_by_the_user(stage, bilingual, record_property):
    _, _, _, source, mp = open_bilingual(stage, bilingual)
    output = QAudioBufferOutput(mp)
    assert mp.setProperty('audioBufferOutput', output)
    buffers = []
    def receive(buffer):
        if buffer.isValid():
            fmt = buffer.format()
            dtype = {QAudioFormat.Int16: '<i2', QAudioFormat.Int32: '<i4',
                     QAudioFormat.Float: '<f4', QAudioFormat.UInt8: 'u1'}[fmt.sampleFormat()]
            data = np.frombuffer(bytes(buffer.constData()), dtype=dtype)
            buffers.append((data.reshape(-1, fmt.channelCount())[:, 0].copy(), fmt.sampleRate()))
    output.audioBufferReceived.connect(receive)
    for ordinal, hz in ((1, 660), (0, 440)):
        mp.setProperty('audioBufferOutput', None)
        mp.setProperty('audioBufferOutput', output)
        choose(stage, 'sourceAudioTrack', ordinal)
        wait(lambda ordinal=ordinal: mp.property('activeAudioTrack') == ordinal)
        evaluate(stage, 'sourceMonitor.irPara(0)')
        QTest.qWait(120)
        buffers.clear()
        evaluate(stage, 'sourceMonitor.togglePlayback()')
        wait(lambda: sum(len(row[0]) for row in buffers) >= 16000)
        evaluate(stage, 'sourceMonitor.pausePlayback()')
        rate = buffers[0][1]
        actual = peak(np.concatenate([row[0] for row in buffers]), rate)
        record_property(f'qt_decoded_audio_{ordinal}_hz', float(actual))
        assert abs(actual - hz) < 4
    mp.setProperty('audioBufferOutput', None)
    assert source.property('selectedAudioStream') == 0
    assert not stage['warnings'], stage['warnings']


def test_incompatible_and_legacy_proxies_fall_back_without_changing_audio_or_marks(stage, bilingual, tmp_path):
    suite, pid, asset, source, mp = open_bilingual(stage, bilingual)
    aid = asset['assetId']
    original = suite.asset_path(pid, aid)[0]
    assert Path(QUrl(mp.property('source')).toLocalFile()) == suite.proxy_path(pid, aid)[0]
    choose(stage, 'sourceAudioTrack', 1)
    evaluate(stage, 'sourceMonitor.irPara(.5)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(.5))
    evaluate(stage, 'sourceMonitor.marcarIn(); sourceMonitor.irPara(1.5)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(1.5))
    evaluate(stage, 'sourceMonitor.marcarOut()')
    incompatible = tmp_path / 'proxy apenas inglês.mp4'
    subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-i', str(original), '-map', '0:v:0',
        '-map', '0:a:0', '-vf', 'scale=-2:360', '-c:v', 'libx264', '-c:a', 'aac', str(incompatible)],
        check=True, capture_output=True, timeout=30)
    suite.attach_proxy(pid, aid, incompatible)
    stage['mediaController'].refresh()
    wait(lambda: source.property('pendingReload') is None and stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(1.5))
    assert Path(QUrl(mp.property('source')).toLocalFile()) == original
    assert mp.property('activeAudioTrack') == 1
    assert source.property('sourceIn') == .5 and source.property('sourceOut') == 1.5
    # A legacy proxy with unknown audio metadata is not trusted either.
    with suite.lock:
        project = suite._load_project(pid)
        suite._asset(project, aid).pop('proxyAudioStreams', None)
        suite._save_project(project)
    stage['mediaController'].refresh()
    assert Path(QUrl(mp.property('source')).toLocalFile()) == original
    assert mp.property('activeAudioTrack') == 1
    suite.create_proxy(pid, aid, '540p')
    stage['mediaController'].refresh()
    wait(lambda: source.property('pendingReload') is None and stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(1.5))
    assert Path(QUrl(mp.property('source')).toLocalFile()) == suite.proxy_path(pid, aid)[0]
    assert mp.property('activeAudioTrack') == 1
    assert source.property('sourceIn') == .5 and source.property('sourceOut') == 1.5
    assert not stage['warnings'], stage['warnings']


def test_source_selected_audio_matches_preview_and_export_after_history(stage, bilingual, tmp_path, record_property):
    suite, pid, _, _, _ = open_bilingual(stage, bilingual)
    choose(stage, 'sourceAudioTrack', 1)
    evaluate(stage, 'sourceMonitor.irPara(.3)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(.3))
    evaluate(stage, 'sourceMonitor.marcarIn(); sourceMonitor.irPara(1.5)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(1.5))
    evaluate(stage, 'sourceMonitor.marcarOut()')
    click(stage, 'sourceInsert')
    ctl = stage['timelineController']
    assert ctl.undoLast()['ok'] and ctl.redoLast()['ok']
    project = suite.get_project(pid)
    assert len(project['clips']) == 1 and project['clips'][0]['audioStream'] == 1
    for preview in (True, False):
        out = tmp_path / f'source-selected-{preview}.mp4'
        command, _ = suite._render_command(project, out, profile='quality', encoder='cpu',
            work_dir=tmp_path, preview=preview, spec={'resolutionDivisor': 2} if preview else {'resolution': '480p'})
        subprocess.run(command, check=True, capture_output=True, timeout=60)
        raw = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(out), '-map', '0:a:0',
            '-ar', '16000', '-ac', '1', '-f', 'f32le', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
        actual = peak(np.frombuffer(raw, dtype='<f4'), 16000)
        record_property(f'{"preview" if preview else "export"}_audio_hz', float(actual))
        record_property(f'{"preview" if preview else "export"}_path', str(out))
        assert abs(actual - 660) < 4
        streams = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-show_streams',
            '-of', 'json', str(out)], check=True, capture_output=True, timeout=30).stdout)['streams']
        assert len([s for s in streams if s['codec_type'] == 'audio']) == 1
        video = next(s for s in streams if s['codec_type'] == 'video')
        record_property(f'{"preview" if preview else "export"}_ffprobe', json.dumps(streams))
        if not preview:
            assert video['height'] == 480 and video['codec_name'] == 'h264' and video['pix_fmt'] == 'yuv420p'
        assert abs(float(video['duration']) - 1.2) < .05
        subprocess.run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(out), '-f', 'null', '-'],
            check=True, capture_output=True, timeout=30)
    assert not stage['warnings'], stage['warnings']


def test_partial_proxy_is_used_only_for_the_matching_selected_track(stage, bilingual, tmp_path, monkeypatch):
    suite, pid, asset, source, mp = open_bilingual(stage, bilingual)
    aid = asset['assetId']
    full = suite.proxy_path(pid, aid)[0]
    partial = tmp_path / 'English only.mp4'
    subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-i', str(full), '-map', '0:v:0',
        '-map', '0:a:0', '-c', 'copy', str(partial)], check=True, capture_output=True, timeout=30)
    suite.attach_proxy(pid, aid, partial)
    stage['mediaController'].refresh()
    wait(lambda: source.property('pendingReload') is None)
    proxy = suite.proxy_path(pid, aid)[0]
    original = suite.asset_path(pid, aid)[0]
    assert Path(QUrl(mp.property('source')).toLocalFile()) == proxy
    evaluate(stage, 'sourceMonitor.irPara(.5)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5))
    choose(stage, 'sourceAudioTrack', 1)
    wait(lambda: source.property('pendingReload') is None and stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5))
    assert Path(QUrl(mp.property('source')).toLocalFile()) == original
    assert mp.property('activeAudioTrack') == 1
    choose(stage, 'sourceAudioTrack', 0)
    wait(lambda: source.property('pendingReload') is None and stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5))
    assert Path(QUrl(mp.property('source')).toLocalFile()) == proxy
    assert mp.property('activeAudioTrack') == 0
    def forbidden_probe(*args):
        raise AssertionError('A escolha de áudio não pode sondar na thread Qt')
    monkeypatch.setattr(suite, '_probe', forbidden_probe)
    assert stage['mediaController'].sourcePlayableUrl(aid, 1) == QUrl.fromLocalFile(str(original)).toString(QUrl.FullyEncoded)
    assert not stage['warnings'], stage['warnings']


def test_remembered_audio_and_relink_with_fewer_tracks_require_a_new_choice(stage, bilingual, tmp_path, record_property):
    suite, pid, asset, source, mp = open_bilingual(stage, bilingual)
    aid = asset['assetId']
    choose(stage, 'sourceAudioTrack', 1)
    evaluate(stage, 'sourceMonitor.openAsset("")')
    evaluate(stage, 'sourceMonitor.openAsset("' + aid + '")')
    # canMark means video marks are ready; Qt applies the remembered audio in
    # a queued callback. Wait for the decoder itself, without forcing its state.
    record_property('remembered_audio_initial_decoder', mp.property('activeAudioTrack'))
    wait(lambda: source.property('canMark') and mp.property('activeAudioTrack') == 1)
    record_property('remembered_audio_settled_decoder', mp.property('activeAudioTrack'))
    assert source.property('selectedAudioStream') == 1 and mp.property('activeAudioTrack') == 1
    evaluate(stage, 'sourceMonitor.irPara(.5)')
    wait(lambda: stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5))
    evaluate(stage, 'sourceMonitor.marcarIn()')
    smaller = tmp_path / 'Origem com inglês.mkv'
    subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-i', str(bilingual[3]), '-map', '0:v:0',
        '-map', '0:a:0', '-c', 'copy', str(smaller)], check=True, capture_output=True, timeout=30)
    ctl = stage['mediaController']
    assert ctl.relink.start(aid, QUrl.fromLocalFile(str(smaller)).toString())
    wait(lambda: ctl.relink.progress == 100 and not ctl.relink.busy)
    wait(lambda: source.property('canMark') and source.property('pendingReload') is None
                and mp.property('activeAudioTrack') == 0)
    assert source.property('selectedAudioStream') == 0 and mp.property('activeAudioTrack') == 0
    assert stage['mediaController'].sourceTransport.frameReady and stage['mediaController'].sourceTransport.position == pytest.approx(0.5) and source.property('sourceIn') == .5
    assert 'Revise a escolha' in source.property('lastError')
    assert not suite.get_project(pid)['clips'] and not stage['warnings'], stage['warnings']


@pytest.mark.parametrize('kind', ['audio', 'silent', 'image'])
def test_source_audio_only_silent_video_and_image_keep_the_correct_assembly_contract(stage, bilingual, tmp_path, kind):
    suite = stage['suite']
    path = tmp_path / ('origem.png' if kind == 'image' else 'origem.m4a' if kind == 'audio' else 'origem.mkv')
    if kind == 'image':
        image = QImage(80, 60, QImage.Format_RGB32)
        image.fill(QColor('blue'))
        assert image.save(str(path))
    else:
        maps = ['-map', '0:a'] if kind == 'audio' else ['-map', '0:v:0', '-an']
        codec = ['-c:a', 'aac'] if kind == 'audio' else ['-c', 'copy']
        subprocess.run([suite.ffmpeg, '-v', 'error', '-y', '-i', str(bilingual[3]), *maps,
            *codec, str(path)], check=True, capture_output=True, timeout=30)
    pid = suite.create_project(ProjectCreate(name='Fonte ' + kind))['projectId']
    asset = suite.add_local_file(pid, path)
    if kind == 'silent':
        suite.attach_proxy(pid, asset['assetId'], bilingual[3])
    assert stage['projectController'].openProject(pid)
    wait(lambda: not stage['mediaController']._backfill_pending)
    evaluate(stage, 'abaMonitor = 1; sourceMonitor.openAsset("' + asset['assetId'] + '")')
    source = stage['win'].findChild(QObject, 'sourceMonitor')
    if kind != 'image':
        wait(lambda: source.property('canMark'))
    chooser = source.findChild(QObject, 'sourceAudioTrack')
    if kind == 'audio':
        choose(stage, 'sourceAudioTrack', 1)
        assert source.property('selectedAudioStream') == 1
    else:
        assert not chooser.property('enabled') and source.property('selectedAudioStream') == -1
        if kind == 'silent':
            mp = source.findChild(QObject, 'sourceMediaPlayer')
            wait(lambda: mp.property('activeAudioTrack') == -1)
    QTest.qWait(120)
    click(stage, 'sourceInsert')
    clips = suite.get_project(pid)['clips']
    assert len(clips) == 1, (source.property('lastError'), stage['warnings'])
    assert clips[0].get('audioStream') == (1 if kind == 'audio' else None)
    assert clips[0]['track'] == ('voice' if kind == 'audio' else 'video')
    assert not stage['warnings'], stage['warnings']
