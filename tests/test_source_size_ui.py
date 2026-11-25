"""Extra UI evidence against immutable 410-source assembly, not a source change."""
import json
from pathlib import Path
import subprocess
import sys
from PySide6.QtCore import QObject, QPointF
from PySide6.QtTest import QTest

TREE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TREE), str(TREE / 'backend'), str(TREE / 'tests')]

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from tests.test_source_audio_selection import open_bilingual, peak, stage as shared_stage, bilingual as shared_bilingual  # noqa: E402
from tests.test_commands_desktop import evaluate  # noqa: E402
from tests.test_media_library_qml import choose, click, text  # noqa: E402
from tests.test_media_remove_qml import wait  # noqa: E402

stage, bilingual = shared_stage, shared_bilingual
pytestmark = pytest.mark.ffmpeg


@pytest.mark.parametrize('compact', [False, True])
def test_source_portuguese_survives_real_export_dialog_size_and_tvbox(stage, bilingual, record_property, compact):
    suite, _, _, source, mp = open_bilingual(stage, bilingual)
    choose(stage, 'sourceAudioTrack', 1)
    evaluate(stage, 'sourceMonitor.irPara(.3)')
    wait(lambda: mp.property('position') == 300)
    click(stage, 'sourceMarkIn')
    evaluate(stage, 'sourceMonitor.irPara(1.5)')
    wait(lambda: mp.property('position') == 1500)
    click(stage, 'sourceMarkOut')
    click(stage, 'sourceInsert')
    assert not source.property('lastError')
    if compact:
        stage['win'].resize(1000, 720)
        QTest.qWait(100)
    evaluate(stage, 'exportDialog.open()')
    click(stage, 'tvBoxPresetCheck')
    click(stage, 'exportLimitSize')
    text(stage, 'exportSizeMb', '0,2')
    button = stage['win'].findChild(QObject, 'startExportButton')
    scroll = stage['win'].findChild(QObject, 'exportContentScroll')
    flickable = scroll.property('contentItem')
    flickable.setProperty('contentY', max(0, float(flickable.property('contentHeight')) - flickable.height()))
    QTest.qWait(100)
    left = scroll.mapToScene(QPointF()).x()
    for name in ('exportFps', 'exportEncoder', 'exportOutputDirectory', 'exportChooseDirectory', 'startExportButton'):
        control = stage['win'].findChild(QObject, name)
        x = control.mapToScene(QPointF()).x()
        assert left - 1 <= x and x + control.width() <= left + scroll.width() + 1, name
    clicked = []
    button.clicked.connect(lambda: clicked.append(True))
    click(stage, 'startExportButton')
    ctl = stage['exportController']
    assert clicked, (button.mapToScene(QPointF()), ctl.state, ctl.message)
    wait(lambda: ctl.state in ('done', 'failed'))
    assert ctl.state == 'done', ctl.message
    out = Path(ctl.outputPath)
    assert 0 < out.stat().st_size <= 200_000
    probe = json.loads(subprocess.run([suite.ffprobe, '-v', 'error', '-count_frames', '-show_streams',
        '-show_format', '-of', 'json', str(out)], check=True, capture_output=True, timeout=30).stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    audio = next(s for s in probe['streams'] if s['codec_type'] == 'audio')
    assert (video['width'], video['height'], video['codec_name'], video['pix_fmt']) == (854, 480, 'h264', 'yuv420p')
    assert 'Baseline' in video['profile'] and int(video['nb_read_frames']) == 12
    assert audio['codec_name'] == 'aac' and audio['channels'] == 2 and audio['sample_rate'] == '48000'
    assert abs(float(probe['format']['duration']) - 1.2) < .05
    raw = subprocess.run([suite.ffmpeg, '-v', 'error', '-i', str(out), '-map', '0:a:0', '-ar', '16000',
        '-ac', '1', '-f', 'f32le', 'pipe:1'], check=True, capture_output=True, timeout=30).stdout
    actual = peak(np.frombuffer(raw, dtype='<f4'), 16000)
    assert abs(actual - 660) < 4
    subprocess.run([suite.ffmpeg, '-v', 'error', '-xerror', '-i', str(out), '-f', 'null', '-'],
                   check=True, capture_output=True, timeout=30)
    record_property('tvbox_size_output', str(out))
    record_property('tvbox_size_output_bytes', out.stat().st_size)
    record_property('tvbox_selected_audio_hz', float(actual))
    record_property('tvbox_ffprobe', json.dumps(probe))
    assert not stage['warnings'], stage['warnings']
