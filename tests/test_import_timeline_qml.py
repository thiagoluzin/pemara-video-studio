"""Importar com o projeto já aberto e usar o botão real da Biblioteca."""
import subprocess
import time
import wave

import pytest
from PySide6.QtCore import QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from tests.test_commands_desktop import evaluate, stage as command_stage

pytestmark = pytest.mark.ffmpeg


@pytest.fixture
def stage(tmp_path, monkeypatch):
    yield from command_stage.__wrapped__(tmp_path, monkeypatch)


def wait_for(condition, timeout=20):
    end = time.monotonic() + timeout
    while not condition() and time.monotonic() < end:
        QTest.qWait(20)
    assert condition(), 'A interface não concluiu a operação no prazo.'


def make_media(directory, kind):
    directory.mkdir(parents=True, exist_ok=True)
    image = directory / 'Imagem com acento ação.png'
    frame = QImage(320, 180, QImage.Format_RGB32)
    frame.fill(QColor('#ff0000'))
    assert frame.save(str(image))
    if kind == 'image':
        return image
    audio = directory / 'Som importado.wav'
    with wave.open(str(audio), 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(48000)
        output.writeframes(b'\x00\x00' * 96000)
    if kind == 'audio':
        return audio
    video = directory / 'Vídeo importado.mp4'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error',
                    '-loop', '1', '-i', str(image), '-i', str(audio), '-t', '2',
                    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(video)],
                   check=True, capture_output=True, timeout=30)
    return video


def import_async(ui, path):
    media = ui['mediaController']
    completed, errors = [], []
    media.importFinished.connect(lambda ok, failed: completed.append((ok, failed)))
    media.errorOccurred.connect(errors.append)
    media.importFiles([QUrl.fromLocalFile(str(path))])
    wait_for(lambda: bool(completed))
    assert completed == [(1, 0)] and not errors, (completed, errors)
    return next(a for a in media.assets if a['name'] == path.name)


def click_add(ui):
    pending = [ui['win'].contentItem()]
    while pending:
        item = pending.pop()
        if item.property('text') == '＋' and item.isVisible():
            point = item.mapToScene(QPoint(round(item.width()/2), round(item.height()/2))).toPoint()
            QTest.mouseClick(ui['win'], Qt.LeftButton, Qt.NoModifier, point)
            QTest.qWait(30)
            return
        pending.extend(item.childItems())
    raise AssertionError('Botão + da Biblioteca não apareceu.')


@pytest.mark.parametrize('kind,track', [('video', 'video'), ('image', 'video'), ('audio', 'voice')])
def test_import_in_open_project_then_click_add_without_reopen(stage, tmp_path, kind, track):
    projects, timeline = stage['projectController'], stage['timelineController']
    pid = projects.createProject('Importação em projeto aberto')
    assert projects.openProject(pid)
    assert not timeline._assets
    path = make_media(tmp_path / 'Mídia original', kind)
    asset = import_async(stage, path)
    # A timeline já existia antes de importar, como na janela de produção.
    assert asset['assetId'] in timeline._assets
    click_add(stage)
    project = stage['suite'].get_project(pid)
    assert len(project['clips']) == 1
    clip = project['clips'][0]
    assert (clip['assetId'], clip['track']) == (asset['assetId'], track)
    assert timeline.clipInfo(clip['clipId'])['label'] == path.name
    timeline.selectClip(clip['clipId'])
    ruler = stage['win'].findChild(QObject, 'timelineScroll')
    assert ruler is not None
    QTest.mouseClick(stage['win'], Qt.LeftButton, Qt.NoModifier,
                     ruler.mapToScene(QPoint(152, 12)).toPoint())
    QTest.qWait(30)
    assert timeline.playhead == pytest.approx(1.0)
    assert stage['playerController'].sequenceTime == pytest.approx(1.0)
    # Outra importação preserva seleção, posição e a edição já realizada.
    second = make_media(tmp_path / 'Outra imagem', 'image')
    imported = import_async(stage, second)
    assert imported['assetId'] in timeline._assets
    assert timeline.selectedClipId == clip['clipId']
    assert timeline.playhead == pytest.approx(1.0)
    assert len(stage['suite'].get_project(pid)['clips']) == 1
    assert timeline.undoLast()['ok']
    assert not stage['suite'].get_project(pid)['clips']
    assert timeline.redoLast()['ok']
    assert stage['suite'].get_project(pid)['clips'][0]['assetId'] == asset['assetId']
    assert not stage['warnings'], stage['warnings']


def test_timeline_failure_is_visible_in_main_window(stage):
    projects = stage['projectController']
    assert projects.openProject(projects.createProject('Erro visível'))
    assert not stage['timelineController'].addAssetToTrack('asset-inexistente', '', -1)
    assert 'biblioteca' in evaluate(stage, 'lastError').lower()
