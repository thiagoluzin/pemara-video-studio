"""Native code-depth/range/PTS and opt-in Program scope lifecycle."""
from pathlib import Path
import time
import subprocess

import numpy as np
import pytest
from PySide6.QtCore import QSize, QUrl, QCoreApplication, QObject
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QVideoFrame, QVideoFrameFormat, QMediaPlayer, QVideoSink
from PySide6.QtQml import QQmlEngine, QQmlComponent
from PySide6.QtQuick import QQuickWindow

from desktop.controllers.program_video_scopes import ProgramVideoScopes, measure_frame, signal_scopes


@pytest.fixture(scope='module')
def app():
    return QGuiApplication.instance() or QGuiApplication([])


def native_frame(pixel='YUV420P', *, bits=8, limited=True, transfer='BT709'):
    fmt = QVideoFrameFormat(QSize(8,4), getattr(QVideoFrameFormat.PixelFormat,'Format_'+pixel))
    fmt.setColorSpace(QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
    fmt.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Video if limited else QVideoFrameFormat.ColorRange.ColorRange_Full)
    fmt.setColorTransfer(getattr(QVideoFrameFormat.ColorTransfer,'ColorTransfer_'+transfer))
    frame = QVideoFrame(fmt);frame.setStartTime(1234567)
    assert frame.map(QVideoFrame.MapMode.WriteOnly)
    scale = 1 << (bits-8)
    black,white = (16*scale,235*scale) if limited else (0,(1<<bits)-1)
    factor = 64 if pixel == 'P010' else 1
    dtype = '<u2' if bits>8 else 'u1'
    for plane in range(frame.planeCount()):
        a=np.frombuffer(frame.bits(plane),dtype=dtype,count=frame.mappedBytes(plane)//np.dtype(dtype).itemsize)
        a[:]=128*scale*factor
        if plane==0:
            for row in range(4):
                offset=row*frame.bytesPerLine(0)//np.dtype(dtype).itemsize
                a[offset:offset+8]=[black*factor]*4+[white*factor]*4
    frame.unmap()
    return frame


@pytest.mark.parametrize('pixel,bits',[('YUV420P',8),('YUV422P',8),('YV12',8),('NV12',8),('NV21',8),('YUV420P10',10),('P010',10),('P016',16)])
def test_native_black_white_depth_and_pts_are_not_converted_by_qimage(app,pixel,bits):
    frame=native_frame(pixel,bits=bits)
    result=measure_frame(frame)
    assert result['minimum']==0 and result['maximum']==100 and result['samples']==32
    assert result['belowBlack']==result['aboveWhite']==0
    assert result['ptsUs']==1234567 and result['bits']==bits and result['pixelFormat']==pixel
    assert result['parade'][0]==result['parade'][1]==result['parade'][2]
    assert result['unit']=='IRE nominal' and not result['absoluteLuminanceMeasured']
    assert sum(1 for v in result['waveform'] if v)>0


@pytest.mark.parametrize('bits',[8,10,16])
def test_full_range_endpoints_and_extended_video_range_are_not_silently_clamped(bits):
    maximum=(1<<bits)-1;scale=1<<(bits-8)
    y=np.array([[0,16*scale,235*scale,maximum]])
    c=np.full_like(y,128*scale)
    limited=signal_scopes(y,c,c,bits=bits,limited=True,matrix='BT709',transfer='BT709',pts_us=0)
    full=signal_scopes(y,c,c,bits=bits,limited=False,matrix='BT709',transfer='BT709',pts_us=0)
    assert limited['minimum']<0 and limited['maximum']>100
    assert limited['belowBlack']==limited['aboveWhite']==1
    assert full['minimum']==0 and full['maximum']==100 and full['belowBlack']==full['aboveWhite']==0
    assert sum(full['histogram'][0])==pytest.approx(1)


@pytest.mark.parametrize('transfer',['ST2084','STD_B67','Unknown'])
def test_hdr_or_unknown_transfer_is_encoded_percent_never_ire_or_nits(app,transfer):
    result=measure_frame(native_frame('P010',bits=10,transfer=transfer))
    assert result['transfer']==transfer and result['unit']=='% do sinal codificado'
    assert not result['absoluteLuminanceMeasured']


def test_known_bt709_red_has_independent_parade_and_positive_cr():
    # Limited-range red code values: Y=63, Cb=102, Cr=240.
    result=signal_scopes([[63]],[[102]],[[240]],bits=8,limited=True,matrix='BT709',transfer='BT709',pts_us=0)
    assert result['parade'][0]!=result['parade'][1]
    assert int(np.argmax(result['parade'][0]))//64 < 8
    assert int(np.argmax(result['parade'][1]))//64 > 55
    vector=int(np.argmax(result['vectorscope']))
    assert vector//64 < 10 and vector%64 < 32


def test_unknown_matrix_or_range_refuses_instead_of_inventing_709(app):
    frame=native_frame();fmt=QVideoFrameFormat(QSize(8,4),QVideoFrameFormat.Format_YUV420P)
    unsupported=QVideoFrame(fmt)
    with pytest.raises(ValueError,match='Faixa'):measure_frame(unsupported)
    with pytest.raises(ValueError,match='matriz'):
        signal_scopes([[16]],[[128]],[[128]],bits=8,limited=True,matrix='Undefined',transfer='BT709',pts_us=0)
    assert measure_frame(frame)['active']


def test_opt_in_retained_paused_frame_throttle_reset_and_invalid_frame(app):
    scopes=ProgramVideoScopes();frame=native_frame()
    scopes.observe(frame);assert not scopes.state['active']
    scopes.setEnabled(True);assert scopes.state['active'] and scopes.state['ptsUs']==1234567
    next_frame=native_frame();next_frame.setStartTime(2000000)
    scopes.observe(next_frame);assert scopes.state['ptsUs']==1234567
    scopes.refresh();assert scopes.state['ptsUs']==2000000
    scopes.reset();assert not scopes.state['active']
    scopes.refresh();assert not scopes.state['active']
    scopes.observe(QVideoFrame());assert not scopes.state['active']
    scopes.setEnabled(False);assert not scopes.state['active']


def test_player_only_feeds_accepted_frame_and_seek_clears_sample(app):
    from desktop.controllers.player_controller import PlayerController
    player=PlayerController();scopes=player.videoScopes;scopes.setEnabled(True)
    player._source_cue=dict(target_us=2000000,tolerance_us=100,generation=1)
    player._on_preview_frame(native_frame());assert not scopes.state['active']
    player._source_cue=None;player._on_preview_frame(native_frame());assert scopes.state['active']
    player.seek(0);assert not scopes.state['active']
    scopes.observe(native_frame());scopes.refresh();assert scopes.state['active']
    player._invalidate_preview();assert not scopes.state['active']


def test_qml_four_scope_views_and_null_controller_without_native_inputs(app):
    path=Path(__file__).resolve().parents[1]/'desktop/qml/VideoScopesPanel.qml'
    engine=QQmlEngine();component=QQmlComponent(engine,QUrl.fromLocalFile(str(path)))
    warnings=[];engine.warnings.connect(lambda rows:warnings.extend(e.toString() for e in rows))
    assert not component.isError(),[e.toString() for e in component.errors()]
    obj=component.create();assert obj is not None
    scopes=ProgramVideoScopes();scopes.observe(native_frame());scopes.setEnabled(True)
    assert obj.setProperty('controller',scopes);obj.setProperty('width',420)
    window=QQuickWindow();window.resize(420,600);obj.setParentItem(window.contentItem());obj.setHeight(600)
    window.show()
    selector=obj.findChild(QObject,'programScopesKind')
    graph=obj.findChild(QObject,'programScopesGraph')
    for index in range(4):
        selector.setProperty('currentIndex',index)
        deadline=time.monotonic()+.15
        while time.monotonic()<deadline:QCoreApplication.processEvents();time.sleep(.002)
        assert graph.property('available')
        assert obj.property('state')['active']
    assert not warnings,warnings
    assert obj.setProperty('controller',None)
    window.close();obj.deleteLater();QCoreApplication.processEvents()


@pytest.mark.parametrize('transfer,matrix,pixel,bits,qt_transfer',[
    ('bt709','bt709','yuv420p',8,'BT709'),
    ('smpte2084','bt2020nc','yuv420p10le',10,'ST2084'),
    ('arib-std-b67','bt2020nc','yuv420p10le',10,'STD_B67'),
])
def test_real_decoder_frame_matches_independent_raw_codes_and_has_no_audio(app,tmp_path,transfer,matrix,pixel,bits,qt_transfer):
    from app.bootstrap import resolve_ffmpeg
    ff=str(resolve_ffmpeg());source=tmp_path/'tagged-bars.mkv'
    command=[ff,'-v','error','-f','lavfi','-i','smptebars=s=256x128:r=10:d=1',
             '-vf',f'format={pixel},setparams=range=limited:colorspace={matrix}:color_trc={transfer}:color_primaries={"bt709" if bits==8 else "bt2020"}',
             '-c:v','ffv1',str(source)]
    subprocess.run(command,check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    raw=subprocess.run([ff,'-v','error','-i',str(source),'-frames:v','1','-pix_fmt',pixel,'-f','rawvideo','-'],
                       check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    y=np.frombuffer(raw[:256*128*(bits//8 if bits==8 else 2)],dtype='u1' if bits==8 else '<u2').reshape(128,256)[::2,::2]
    player=QMediaPlayer();sink=QVideoSink();player.setVideoSink(sink)
    frames=[];sink.videoFrameChanged.connect(lambda f:frames.append(QVideoFrame(f)) if f.isValid() else None)
    player.setSource(QUrl.fromLocalFile(str(source)));player.play()
    deadline=time.monotonic()+8
    while not frames and time.monotonic()<deadline:QCoreApplication.processEvents();time.sleep(.005)
    player.pause();assert frames,player.errorString()
    state=measure_frame(frames[0])
    assert state['matrix']==('BT709' if bits==8 else 'BT2020') and state['transfer']==qt_transfer and state['samples']==y.size
    scale=1<<(bits-8)
    assert state['bits']==bits
    assert state['minimum']==pytest.approx((int(y.min())-16*scale)/(219*scale)*100)
    assert state['maximum']==pytest.approx((int(y.max())-16*scale)/(219*scale)*100)
    observed=np.array(state['histogram'][0])
    expected=np.bincount(np.rint(y/((1<<bits)-1)*63).astype(int).ravel(),minlength=64)/y.size
    assert np.max(np.abs(observed-expected))<.000001
    assert player.audioOutput() is None
    player.stop();player.setSource(QUrl());QCoreApplication.processEvents()
