"""Focused offscreen QML & real-media tests for F05.06, P367, P371, P372, and P373."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / 'backend', ROOT / 'tests'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from PySide6.QtCore import QMetaObject, QObject, QRect, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from editor_core.common import ProjectCreate  # noqa: E402
from tests.test_commands_desktop import (  # noqa: E402
    _visual_item,
    evaluate,
    key,
    project,
    stage as shared_stage,
)

stage = shared_stage
pytestmark = pytest.mark.ffmpeg


class _FakeScreen:
    def __init__(self, name: str, rect: QRect) -> None:
        self._name = name
        self._rect = rect

    def name(self) -> str:
        return self._name

    def geometry(self) -> QRect:
        return self._rect


def _wait(predicate, seconds: float = 20.0) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        QTest.qWait(25)
    assert predicate(), 'A interface não chegou ao estado esperado.'


def _qml_prop_info(stage, object_name: str) -> dict:
    script = f"""(function() {{
        var seen = [];
        var queue = [contentItem];
        while (queue.length > 0) {{
            var node = queue.shift();
            if (!node || seen.indexOf(node) >= 0) continue;
            seen.push(node);
            if (node.objectName === {json.dumps(object_name)}) {{
                return {{
                    found: true,
                    visible: !!node.visible,
                    enabled: !!node.enabled,
                    text: String(node.text || ""),
                    tip: String((node.ToolTip && node.ToolTip.text) || ""),
                    accDesc: String((node.Accessible && node.Accessible.description) || "")
                }};
            }}
            if (node.children) {{
                for (var i = 0; i < node.children.length; i++) queue.push(node.children[i]);
            }}
            if (node.contentItem && node.contentItem !== node) queue.push(node.contentItem);
        }}
        return {{ found: false }};
    }})()"""
    val = evaluate(stage, script)
    return val.toVariant() if hasattr(val, 'toVariant') else dict(val)


def test_p367_f05_06_dropped_frames_measurement_period_reset_and_real_quality_display(stage):
    stage['win'].resize(1400, 960)
    QTest.qWait(40)
    project(stage)
    player = stage['playerController']
    player.preview._managed = True
    player.preview._state = 'ready'
    player._mode = 'sequence'
    player._composed_path = 'composed.mp4'

    player._composed_meta = {
        'width': 320, 'height': 240, 'fps': 25,
        'resolutionDivisor': 1, 'highQualityPlayback': True, 'regionOnly': False,
    }
    player.previewChanged.emit()
    player.preview.changed.emit()
    QTest.qWait(30)

    assert dict(player.composedQuality) == {
        'active': True, 'width': 320, 'height': 240, 'fps': 25.0,
        'divisor': 1, 'divisorLabel': 'Total', 'highQuality': True,
        'qualityLabel': 'Alta', 'regionOnly': False,
    }
    assert player.composedQualityLabel == '320×240 · Total · Alta'
    q_label = _qml_prop_info(stage, 'previewRealQuality')
    assert q_label['found'] and q_label['visible']
    assert q_label['text'] == 'Qualidade: 320×240 · Total · Alta'

    # Draft + 1/2 + region scope updates the real composed quality label immediately.
    player._seq_time = 0.5
    player._composed_meta = {
        'width': 160, 'height': 120, 'fps': 25,
        'resolutionDivisor': 2, 'highQualityPlayback': False,
        'regionOnly': True, 'outputStart': 0.0, 'outputEnd': 2.0,
    }
    player.previewChanged.emit()
    QTest.qWait(30)
    q_label = _qml_prop_info(stage, 'previewRealQuality')
    assert q_label['text'] == 'Qualidade: In/Out · 160×120 · 1/2 · Rascunho'

    # Simulate CFR playback with 1 missing timestamp out of 5 expected frames.
    player._seq_playing = True
    player.playingChanged.emit()
    img = QImage(16, 16, QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.blue)
    for ts in (0, 40_000, 120_000, 160_000):
        frame = QVideoFrame(img)
        frame.setStartTime(ts)
        player._on_preview_frame(frame)
    QTest.qWait(30)

    drop_info = _qml_prop_info(stage, 'droppedFrameIndicator')
    period_info = _qml_prop_info(stage, 'frameDropPeriodIndicator')
    reset_info = _qml_prop_info(stage, 'resetDroppedFrameIndicator')
    assert drop_info['found'] and drop_info['visible']
    assert drop_info['text'] == 'Omitidos: 1'
    assert '1 de 5 esperados' in drop_info['tip']
    assert '4 apresentados' in drop_info['tip']
    assert period_info['found'] and period_info['visible']
    assert period_info['text'].startswith('4/5 (') and period_info['text'].endswith(' s)')
    assert reset_info['found'] and reset_info['enabled']

    # Baseline reset preserves cumulative dropped count while resetting window frames.
    player._frame_drop_counter.reset_baseline()
    player.playbackMetricsChanged.emit()
    assert player.frameDropMetrics['measurementFrames'] == 0
    assert player.frameDropMetrics['dropped'] == 1

    # Clicking "Zerar" clears metrics, hides period indicator, and explains why disabled.
    reset_btn = stage['win'].findChild(QObject, 'resetDroppedFrameIndicator')
    assert QMetaObject.invokeMethod(reset_btn, 'clicked')
    QTest.qWait(30)
    assert dict(player.frameDropMetrics) == {
        'received': 0, 'expected': 0, 'dropped': 0, 'rate': 0.0,
        'measuredFps': 0.0, 'measurementFrames': 0, 'measurementSeconds': 0.0,
    }
    assert not _qml_prop_info(stage, 'frameDropPeriodIndicator')['visible']
    reset_after = _qml_prop_info(stage, 'resetDroppedFrameIndicator')
    assert not reset_after['enabled']
    assert 'Nenhuma medição' in reset_after['tip']
    assert not stage['warnings'], stage['warnings']


def test_p371_screen_selection_live_switch_and_disconnect_recovery(stage):
    stage['win'].resize(1400, 960)
    QTest.qWait(40)
    project(stage)
    player = stage['playerController']
    player._mode = 'sequence'
    player._composed_path = 'preview.mp4'
    player._seq_time = 2.5
    player.previewChanged.emit()

    po = player.programOutput
    screen_a = _FakeScreen('Screen-A', QRect(0, 0, 1920, 1080))
    screen_b = _FakeScreen('Screen-B', QRect(1920, 0, 1280, 720))
    errors: list[str] = []
    player.errorOccurred.connect(errors.append)

    try:
        po._screens = [screen_a, screen_b]
        po._selected_name = 'Screen-B'
        po.changed.emit()
        QTest.qWait(40)

        chooser = stage['win'].findChild(QObject, 'programOutputScreen')
        assert chooser is not None and chooser.property('count') == 2
        assert chooser.property('currentIndex') == 1

        img = QImage(32, 18, QImage.Format.Format_RGB32)
        img.fill(Qt.GlobalColor.red)
        frame = QVideoFrame(img)
        frame.setStartTime(360_000)
        player.videoSink.setVideoFrame(frame)
        QTest.qWait(30)

        assert po.toggleSelected()
        QTest.qWait(60)
        output = stage['win'].findChild(QObject, 'programOutputWindow')
        clean_video = output.findChild(QObject, 'cleanProgramVideoOutput')
        assert output is not None and output.isVisible()
        assert po.screenIndex == 1
        assert dict(po.screenGeometry) == {'x': 1920, 'y': 0, 'width': 1280, 'height': 720}
        assert clean_video.property('videoSink').videoFrame().startTime() == 360_000

        # Switch live from Screen-B to Screen-A while clean feed stays open.
        assert po.selectScreen(0)
        QTest.qWait(60)
        assert po.active and po.screenIndex == 0
        assert dict(po.screenGeometry) == {'x': 0, 'y': 0, 'width': 1920, 'height': 1080}
        assert output.isVisible()
        assert clean_video.property('videoSink').videoFrame().startTime() == 360_000

        # Simulate Screen-A disconnect: closes output, warns, selects remaining screen, preserves internal monitor.
        decoder = player._player
        audio_out = player._audio
        po._screen_removed(screen_a)
        QTest.qWait(50)
        assert not po.active and not po.focused
        assert not output.isVisible()
        assert errors and 'desconectada' in errors[-1]
        assert po.selectedIndex == 0
        assert po.screens[0]['name'] == 'Screen-B'
        assert player._player is decoder and player._audio is audio_out
        assert player.sequenceTime == pytest.approx(2.5)
        assert player.videoSink.videoFrame().isValid()
    finally:
        po.close()
        po.refreshScreens()
    assert not stage['warnings'], stage['warnings']


def test_p372_f05_06_clean_feed_no_guides_no_ui_and_no_duplicate_audio_with_real_preview(stage, tmp_path):
    stage['win'].resize(1400, 960)
    suite = stage['suite']
    player = stage['playerController']
    try:
        player._audio.setMuted(True)
    except Exception:
        pass

    vid = tmp_path / 'sample.mkv'
    subprocess.run(
        [
            suite.ffmpeg, '-v', 'error', '-y',
            '-f', 'lavfi', '-i', 'color=c=green:s=320x240:r=10:d=1',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
            '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(vid),
        ],
        check=True, capture_output=True, timeout=30,
    )
    pid = suite.create_project(ProjectCreate(name='CleanFeed Real', width=320, height=240, fps=10))['projectId']
    asset = suite.add_local_file(pid, vid)
    assert stage['projectController'].openProject(pid)
    _wait(lambda: not stage['mediaController']._backfill_pending)
    assert stage['timelineController'].addClipFromAsset('video', asset['assetId'], 0.0)
    _wait(lambda: player.preview.managed and player.preview.state == 'ready', seconds=40.0)
    QTest.qWait(60)

    q_label = _qml_prop_info(stage, 'previewRealQuality')
    assert q_label['found'] and q_label['visible']
    assert q_label['text'] == 'Qualidade: 320×240 · Total · Alta'

    # Turn on every internal monitor overlay / UI guide before opening Clean Feed.
    pane = _visual_item(stage, 'programMonitor')
    pane.setProperty('showSafeMargins', True)
    pane.setProperty('showGuides', True)
    pane.setProperty('showTransparency', True)
    pane.setProperty('comparisonMode', True)
    QTest.qWait(30)

    assert evaluate(stage, 'executeCommand("view.clean_feed")') is True
    QTest.qWait(60)
    output = stage['win'].findChild(QObject, 'programOutputWindow')
    clean_video = output.findChild(QObject, 'cleanProgramVideoOutput')
    assert output is not None and output.isVisible() and clean_video is not None

    # Clean feed window must contain zero UI chrome/buttons/guides/sliders/labels and zero extra audio players.
    tree_nodes = output.contentItem().childItems()
    child_names = [ch.objectName() for ch in tree_nodes]
    assert 'cleanProgramVideoOutput' in child_names
    for item in output.findChildren(QObject):
        cls = item.metaObject().className()
        assert 'Button' not in cls and 'Slider' not in cls and 'ComboBox' not in cls, cls
        assert 'Label' not in cls and 'CheckBox' not in cls, cls
    assert len(player.findChildren(QMediaPlayer)) == 1
    assert len(player.findChildren(QAudioOutput)) == 1
    assert len(output.findChildren(QMediaPlayer)) == 0
    assert len(output.findChildren(QAudioOutput)) == 0

    img = QImage(32, 18, QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.yellow)
    frame = QVideoFrame(img)
    frame.setStartTime(100_000)
    player.videoSink.setVideoFrame(frame)
    QTest.qWait(30)

    clean_frame = clean_video.property('videoSink').videoFrame()
    internal_frame = player.videoSink.videoFrame()
    assert clean_frame.isValid() and clean_frame.startTime() == internal_frame.startTime()
    assert clean_frame.toImage() == internal_frame.toImage()

    player.programOutput.close()
    QTest.qWait(40)
    assert not output.isVisible()
    assert not stage['warnings'], stage['warnings']


def test_p373_fullscreen_enter_exit_focus_restore_escape_and_context_shortcuts(stage):
    stage['win'].resize(1400, 960)
    QTest.qWait(40)
    ctl = project(stage)
    ctl.setPlayhead(2.0)
    player = stage['playerController']
    player._mode = 'sequence'
    player._composed_path = 'preview.mp4'
    player.previewChanged.emit()
    QTest.qWait(40)

    split_btn = stage['win'].findChild(QObject, 'toolbarSplitSelected')
    assert split_btn is not None
    split_btn.forceActiveFocus()
    QTest.qWait(30)
    assert stage['win'].activeFocusItem() is split_btn

    history_before = ctl.historyIndex
    assert evaluate(stage, 'executeCommand("view.fullscreen")') is True
    QTest.qWait(60)
    output = stage['win'].findChild(QObject, 'programOutputWindow')
    assert output is not None and output.isVisible()
    assert output.visibility() == output.Visibility.FullScreen
    assert player.programOutput.focused is True

    # Editing hotkeys (Delete, S) must NOT trigger while fullscreen output has focus.
    QTest.keyClick(output, Qt.Key_Delete)
    QTest.keyClick(output, Qt.Key_S)
    QTest.qWait(40)
    assert ctl.historyIndex == history_before
    assert len(stage['suite'].get_project(ctl.projectId)['clips']) == 1

    # Escape closes fullscreen, clears programOutput.focused, and restores exact previous focus.
    QTest.keyClick(output, Qt.Key_Escape)
    QTest.qWait(60)
    assert not output.isVisible()
    assert not player.programOutput.active and not player.programOutput.focused
    assert stage['win'].activeFocusItem() is split_btn

    # Back in the editor window, S executes timeline.split_selected normally.
    key(stage, Qt.Key_S)
    QTest.qWait(40)
    assert len(stage['suite'].get_project(ctl.projectId)['clips']) == 2
    assert not stage['warnings'], stage['warnings']
