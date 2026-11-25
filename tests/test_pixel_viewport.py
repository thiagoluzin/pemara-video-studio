"""Presentation-pixel geometry; no native desktop or physical DPI approval."""
from pathlib import Path
import pytest
from PySide6.QtCore import QObject, QUrl, QPoint, Qt
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtMultimedia import QVideoFrame, QtVideo
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest
from tests.test_commands_desktop import stage as stage, project


@pytest.fixture()
def viewport():
    app=QGuiApplication.instance() or QGuiApplication([])
    engine=QQmlApplicationEngine();warnings=[]
    engine.warnings.connect(lambda rows:warnings.extend(x.toString() for x in rows))
    base=Path(__file__).resolve().parents[1]/'desktop/qml'
    engine.loadData(b'import QtQuick; Window { width: 260; height: 150; visible: true; PixelViewport { anchors.fill: parent } }',QUrl.fromLocalFile(str(base/'PixelTest.qml')))
    assert engine.rootObjects(),warnings
    win=engine.rootObjects()[0];pane=win.findChild(QObject,'programPixelViewport');video=win.findChild(QObject,'programVideoOutput');sink=video.property('videoSink')
    image=QImage(640,360,QImage.Format_RGB32);image.fill('red');frame=QVideoFrame(image);frame.setStartTime(1200000)
    sink.setVideoFrame(frame);QTest.qWait(40)
    def evaluate(code):
        expr=QQmlExpression(QQmlEngine.contextForObject(pane),pane,code);value=expr.evaluate();assert not expr.hasError(),expr.error().toString()
        return value[0] if isinstance(value,tuple) else value
    yield dict(app=app,win=win,pane=pane,video=video,sink=sink,frame=frame,evaluate=evaluate,warnings=warnings)
    assert not warnings,warnings
    win.close();engine.deleteLater();QTest.qWait(10)


def test_percent_uses_frame_pixels_and_device_scale_not_panel_size(viewport):
    x=viewport;p=x['pane'];dpr=p.property('deviceScale')
    for mode,multiple in [('100%',1),('200%',2)]:
        p.setProperty('zoomMode',mode);QTest.qWait(20)
        assert p.property('displayWidth')*dpr==pytest.approx(640*multiple)
        assert p.property('displayHeight')*dpr==pytest.approx(360*multiple)
    assert x['sink'].videoFrame().startTime()==1200000
    assert x['sink'].videoFrame().toImage()==x['frame'].toImage()


def test_fit_mapping_excludes_bars_and_reports_actual_display_pixels(viewport):
    x=viewport;e=x['evaluate'];p=x['pane']
    assert p.property('displayWidth')==pytest.approx(260)
    assert p.property('displayHeight')==pytest.approx(146.25)
    assert not e('pixelAt(130, 0)').toVariant()
    value=e('pixelAt(130,75)').toVariant();assert (value['x'],value['y'])==(320,180)
    for point in [(-1,75),(260,75),(130,150)]:assert not e(f'pixelAt({point[0]},{point[1]})').toVariant()


def test_pan_zoom_preserves_observed_center_and_clamps_edges(viewport):
    x=viewport;p=x['pane'];e=x['evaluate'];p.setProperty('zoomMode','100%');QTest.qWait(20)
    e('panTo(70,40)');before=e('pixelAt(width/2,height/2)').toVariant()
    p.setProperty('zoomMode','200%');QTest.qWait(20);after=e('pixelAt(width/2,height/2)').toVariant()
    assert abs(after['x']-before['x'])<=1 and abs(after['y']-before['y'])<=1
    e('panTo(1e9,1e9)');assert p.property('offsetX')==pytest.approx(p.property('displayWidth')-p.property('width'))
    assert p.property('offsetY')==pytest.approx(p.property('displayHeight')-p.property('height'))
    e('panTo(-100,-100)');assert p.property('offsetX')==p.property('offsetY')==0
    e('centerImage()');QTest.qWait(20)
    x['win'].setWidth(300);QTest.qWait(20);center=e('pixelAt(width/2,height/2)').toVariant()
    assert abs(center['x']-320)<=1 and abs(center['y']-180)<=1


def test_rotation_frame_change_and_clear_reset_native_geometry(viewport):
    x=viewport;p=x['pane'];p.setProperty('zoomMode','100%');frame=QVideoFrame(QImage(640,360,QImage.Format_RGB32));frame.setRotation(QtVideo.Rotation.Clockwise90)
    x['sink'].setVideoFrame(frame);QTest.qWait(20)
    assert p.property('imageWidth')==360 and p.property('imageHeight')==640
    assert p.property('displayWidth')*p.property('deviceScale')==pytest.approx(360)
    x['sink'].setVideoFrame(QVideoFrame());QTest.qWait(20)
    assert not x['evaluate']('pixelAt(width/2,height/2)').toVariant()


def test_mouse_pan_moves_viewport_without_replacing_sink_frame(viewport):
    x=viewport;p=x['pane'];p.setProperty('zoomMode','200%');QTest.qWait(20)
    before=(p.property('offsetX'),p.property('offsetY'))
    QTest.mousePress(x['win'],Qt.LeftButton,Qt.NoModifier,QPoint(180,100))
    for pos in [QPoint(165,90),QPoint(145,75),QPoint(120,60)]:QTest.mouseMove(x['win'],pos,20)
    QTest.mouseRelease(x['win'],Qt.LeftButton,Qt.NoModifier,QPoint(120,60));QTest.qWait(20)
    assert p.property('offsetX')>before[0] and p.property('offsetY')>before[1]
    assert x['sink'].videoFrame().startTime()==1200000


def test_toolbar_keyboard_focus_scrolls_into_view_and_keeps_project(stage):
    from PySide6.QtQuick import QQuickItem
    stage['win'].setWidth(1360);stage['win'].setHeight(880)
    ctl=project(stage);pid=stage['projectController'].currentProjectId
    before=stage['suite']._project_path(pid).read_bytes();history=ctl.historyIndex
    QTest.qWait(50)
    pane=stage['win'].findChild(QQuickItem,'programPixelViewport')
    scroll=stage['win'].findChild(QQuickItem,'programToolbarScroll')
    target=stage['win'].findChild(QQuickItem,'programOutputScreen')
    target.forceActiveFocus();QTest.qWait(20)
    point=target.mapToItem(scroll,QPoint(0,0))
    assert point.y()>=-1 and point.y()+target.height()<=scroll.height()+1
    assert pane.height()>100
    assert stage['suite']._project_path(pid).read_bytes()==before and ctl.historyIndex==history
    assert not stage['warnings']
