"""Represented PQ/HLG luminance, metadata identity and owned probe lifecycle."""
from pathlib import Path
import subprocess
import threading
import time

import numpy as np
import pytest
from PySide6.QtCore import QObject,Signal,QUrl,QCoreApplication,QSize,QEvent
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QVideoFrame,QVideoFrameFormat,QMediaPlayer,QVideoSink
from PySide6.QtQuick import QQuickWindow,QQuickItem
from PySide6.QtQml import QQmlEngine,QQmlComponent

from desktop.controllers.hdr_luminance import represented_luminance,verified_primaries
from desktop.controllers.program_video_scopes import ProgramVideoScopes,measure_frame


def pq_code(nits):
    m=(np.asarray(nits,dtype=float)/10000)**(2610/16384)
    return ((3424/4096+(2413/128)*m)/(1+(2392/128)*m))**(2523/32)


@pytest.fixture(scope='module')
def app():return QGuiApplication.instance() or QGuiApplication([])


def spin(predicate):
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        if predicate():return
        QCoreApplication.processEvents();time.sleep(.003)
    assert predicate(),'Condition timed out'


def profile(primaries='bt2020',transfer='smpte2084',matrix='bt2020nc'):
    return dict(color_primaries=primaries,color_transfer=transfer,color_space=matrix,color_range='tv')


def frame(transfer='ST2084'):
    fmt=QVideoFrameFormat(QSize(8,4),QVideoFrameFormat.Format_P010)
    fmt.setColorSpace(QVideoFrameFormat.ColorSpace_BT2020);fmt.setColorRange(QVideoFrameFormat.ColorRange_Video)
    fmt.setColorTransfer(getattr(QVideoFrameFormat,'ColorTransfer_'+transfer))
    f=QVideoFrame(fmt);f.setStartTime(500000);assert f.map(QVideoFrame.MapMode.WriteOnly)
    for plane in range(f.planeCount()):
        values=np.frombuffer(f.bits(plane),'<u2',count=f.mappedBytes(plane)//2);values[:]=512*64
        if plane==0:
            for row in range(4):
                start=row*f.bytesPerLine(0)//2
                values[start:start+8]=np.array([64,128,256,384,512,640,768,940])*64
    f.unmap();return f


def test_pq_neutral_known_nits_and_log_axis_are_independent_of_code_percent():
    levels=np.array([[0,1,100,1000,10000]],dtype=float)
    result=represented_luminance(np.repeat(pq_code(levels)[None,:,:],3,axis=0),'ST2084','bt2020')
    assert result['available'] and result['maximum']==pytest.approx(10000,rel=1e-9)
    assert result['minimum']==pytest.approx(0,abs=1e-10)
    assert result['mean']==pytest.approx(levels.mean(),rel=1e-9)
    assert result['axisTicks']==[0,1,10,100,1000,10000]
    assert not result['physicalMeasurement'] and not result['referenceAssumed']


def test_pq_red_uses_linear_primary_weights_not_eotf_of_encoded_y():
    red=pq_code(1000);signals=np.array([[[red]],[[0]],[[0]]])
    a=represented_luminance(signals,'ST2084','bt2020');b=represented_luminance(signals,'ST2084','bt709')
    assert a['maximum']==pytest.approx(262.7,rel=1e-9)
    assert b['maximum']==pytest.approx(212.6,rel=1e-9)
    assert a['channelMaximum']==pytest.approx([1000,0,0],rel=1e-9)


def test_hlg_uses_shared_luminance_ootf_and_explicit_reference():
    result=represented_luminance(np.array([[[1]],[[0]],[[0]]]),'STD_B67','bt2020')
    assert result['available'] and result['referenceAssumed'] and result['referencePeakNits']==1000
    assert result['maximum']==pytest.approx(1000*.2627**1.2,rel=1e-6)
    assert result['channelMaximum'][0]==pytest.approx(1000*.2627**.2,rel=1e-6)
    assert result['channelMaximum'][0]<1000


def test_out_of_domain_components_are_counted_and_never_called_physical():
    result=represented_luminance(np.array([[[-.1,1.1]],[[0,0]],[[0,0]]]),'ST2084','bt2020')
    assert result['outOfDomainSamples']==2 and result['maximum']==pytest.approx(2627)
    assert not result['physicalMeasurement']
    with pytest.raises(ValueError,match='inválidos'):represented_luminance(np.full((3,1,1),float('nan')),'ST2084','bt2020')


@pytest.mark.parametrize('change',[{'color_primaries':''},{'color_space':'bt2020c'},{'color_range':'pc'},{'color_transfer':'arib-std-b67'},{'dynamicHdr':['DOVI configuration record']}])
def test_unconfirmed_metadata_cannot_supply_nits(change):
    primaries,message=verified_primaries({**profile(),**change},matrix='BT2020',transfer='ST2084',limited=True)
    assert primaries is None and message


def test_primaries_are_not_guessed_from_the_yuv_matrix_and_native_frame_keeps_pts(app):
    chosen,message=verified_primaries(profile('bt2020',matrix='bt709'),matrix='BT709',transfer='ST2084',limited=True)
    assert chosen=='bt2020' and not message
    result=measure_frame(frame(),profile())
    assert result['hdrLuminance']['available'] and result['hdrLuminance']['maximum']==pytest.approx(10000)
    assert result['ptsUs']==500000 and result['bits']==10 and result['unit']=='% do sinal codificado'
    assert not measure_frame(frame())['hdrLuminance']['available']


@pytest.fixture(scope='module')
def sources(tmp_path_factory):
    from app.bootstrap import resolve_ffmpeg
    folder=tmp_path_factory.mktemp('hdr-nits');ff=str(resolve_ffmpeg());files={}
    y=np.tile(np.repeat(np.array([64,256,512,940],dtype='<u2'),32),(64,1));c=np.full((32,64),512,dtype='<u2')
    raw=folder/'levels.yuv';raw.write_bytes(y.tobytes()+c.tobytes()*2)
    for key,primaries,transfer in [('pq','bt2020','smpte2084'),('hlg','bt2020','arib-std-b67'),('709','bt709','smpte2084')]:
        path=folder/(key+'.mkv')
        subprocess.run([ff,'-v','error','-stream_loop','-1','-f','rawvideo','-pixel_format','yuv420p10le','-video_size','128x64','-framerate','10',
                        '-color_primaries',primaries,'-color_trc',transfer,'-colorspace','bt2020nc','-color_range','tv','-i',str(raw),'-t','1','-c:v','ffv1',str(path)],
                       check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
        files[key]=path
    return files


@pytest.mark.parametrize('key,peak',[('pq',10000),('hlg',1000)])
def test_real_decoder_and_async_header_probe_agree_without_audio(app,sources,key,peak):
    player=QMediaPlayer();sink=QVideoSink();player.setVideoSink(sink)
    scope=ProgramVideoScopes(player=player);sink.videoFrameChanged.connect(scope.observe)
    scope.setEnabled(True);player.setSource(QUrl.fromLocalFile(str(sources[key])));player.play()
    try:
        spin(lambda:scope.state['hdrLuminance']['available']);player.pause();scope.refresh()
        assert scope.state['hdrLuminance']['maximum']==pytest.approx(peak,rel=1e-6)
        assert scope.state['hdrLuminance']['primaries']=='bt2020' and player.audioOutput() is None
        player.setSource(QUrl());assert not scope.state['hdrLuminance']['available']
    except AssertionError as exc:
        raise AssertionError(dict(active=scope.state['active'],message=scope.state.get('message'),nits=scope.state['hdrLuminance'],profile=scope._profile,track=scope._loaded_track,actualTrack=player.activeVideoTrack(),source=str(scope._loaded_path),probeError=scope._probe_error,pending=bool(scope._request))) from exc
    finally:scope.shutdown();player.stop();player.setSource(QUrl());QCoreApplication.processEvents()


class Source(QObject):
    sourceChanged=Signal();activeTracksChanged=Signal();tracksChanged=Signal()
    def __init__(self,path):super().__init__();self.path=path;self.track=0
    def source(self):return QUrl.fromLocalFile(str(self.path))
    def activeVideoTrack(self):return self.track


def test_delayed_old_source_result_cannot_relabel_current_frame(app,sources,monkeypatch):
    from engines.media import process
    original=process.run_media_process;entered=threading.Event();release=threading.Event()
    def delayed(command,**kwargs):
        if command[-1]==str(sources['pq'].resolve()):
            entered.set()
            while not release.wait(.01):process.check_cancelled(kwargs.get('cancel_event'))
        return original(command,**kwargs)
    monkeypatch.setattr(process,'run_media_process',delayed)
    source=Source(sources['pq']);scope=ProgramVideoScopes(player=source);scope.setEnabled(True);scope.observe(frame())
    try:
        spin(entered.is_set);source.path=sources['709'];source.sourceChanged.emit();scope.observe(frame());release.set()
        spin(lambda:scope.state['hdrLuminance']['available'])
        assert scope.state['hdrLuminance']['primaries']=='bt709'
    finally:release.set();scope.shutdown()


def test_disable_and_destroy_cancel_owned_probe(app,sources,monkeypatch):
    from engines.media import process
    entered=threading.Event()
    def delayed(command,**kwargs):
        entered.set()
        while True:process.check_cancelled(kwargs['cancel_event']);time.sleep(.01)
    monkeypatch.setattr(process,'run_media_process',delayed)
    source=Source(sources['pq']);scope=ProgramVideoScopes(player=source);scope.setEnabled(True);scope.observe(frame())
    spin(entered.is_set);threads=tuple(scope._threads);scope.setEnabled(False);scope.shutdown()
    assert all(not t.is_alive() for t in threads) and not scope.state['hdrLuminance']['available']
    scope.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)


def test_changed_source_requires_reload_and_video_track_change_invalidates(app,sources,tmp_path):
    import shutil
    path=tmp_path/'source.mkv';shutil.copy2(sources['pq'],path);source=Source(path)
    scope=ProgramVideoScopes(player=source);scope.setEnabled(True);scope.observe(frame())
    try:
        spin(lambda:scope.state['hdrLuminance']['available'])
        path.write_bytes(path.read_bytes()+b'changed');scope.refresh()
        assert not scope.state['hdrLuminance']['available'] and 'recarregue' in scope.state['hdrLuminance']['message']
        source.track=1;source.activeTracksChanged.emit()
        assert scope._loaded_track==1 and not scope.state['active']
    finally:scope.shutdown()


def test_qml_six_views_paint_and_hdr_to_sdr_clears_nits(app):
    scope=ProgramVideoScopes();scope._profile=profile();scope.observe(frame());scope.setEnabled(True)
    path=Path(__file__).resolve().parents[1]/'desktop/qml/VideoScopesPanel.qml';engine=QQmlEngine();warnings=[]
    engine.warnings.connect(lambda rows:warnings.extend(e.toString() for e in rows));component=QQmlComponent(engine,QUrl.fromLocalFile(str(path)))
    obj=component.create();assert isinstance(obj,QQuickItem),[e.toString() for e in component.errors()]
    obj.setProperty('controller',scope);window=QQuickWindow();window.resize(480,620);obj.setParentItem(window.contentItem());obj.setWidth(480);obj.setHeight(620);window.show()
    selector=obj.findChild(QObject,'programScopesKind');graph=obj.findChild(QObject,'programScopesGraph')
    for index in range(6):
        selector.setProperty('currentIndex',index);deadline=time.monotonic()+.08
        while time.monotonic()<deadline:QCoreApplication.processEvents();time.sleep(.002)
        assert graph.property('available') and graph.property('visible')
    scope.observe(frame('BT709'));scope.refresh();QCoreApplication.processEvents()
    assert scope.state['active'] and not scope.state['hdrLuminance']['available'] and not graph.property('visible')
    scope.reset();QCoreApplication.processEvents();assert not graph.property('visible')
    obj.setProperty('controller',None);QCoreApplication.processEvents();assert not warnings,warnings
    window.close();scope.shutdown();obj.deleteLater();QCoreApplication.processEvents()


def test_destroy_while_probing_collects_the_owned_worker(app,sources,monkeypatch):
    from engines.media import process
    entered=threading.Event()
    def delayed(command,**kwargs):
        entered.set()
        while True:process.check_cancelled(kwargs['cancel_event']);time.sleep(.01)
    monkeypatch.setattr(process,'run_media_process',delayed)
    source=Source(sources['pq']);scope=ProgramVideoScopes(player=source);scope.setEnabled(True);scope.observe(frame())
    spin(entered.is_set);threads=tuple(scope._threads);scope.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
    assert all(not t.is_alive() for t in threads)


def test_probe_follows_the_actual_selected_video_stream(app,sources,tmp_path):
    from app.bootstrap import resolve_ffmpeg
    path=tmp_path/'two-video-streams.mkv'
    subprocess.run([str(resolve_ffmpeg()),'-v','error','-i',str(sources['pq']),'-i',str(sources['709']),'-map','0:v:0','-map','1:v:0','-c','copy',str(path)],
                   check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    source=Source(path);scope=ProgramVideoScopes(player=source);scope.setEnabled(True);scope.observe(frame())
    try:
        spin(lambda:scope.state['hdrLuminance']['available']);assert scope.state['hdrLuminance']['primaries']=='bt2020'
        source.track=1;source.activeTracksChanged.emit();scope.observe(frame())
        spin(lambda:scope.state['hdrLuminance']['available']);assert scope.state['hdrLuminance']['primaries']=='bt709'
    finally:scope.shutdown()


def test_manual_refresh_retries_transient_probe_failure_without_reloading(app,sources,monkeypatch):
    from engines.media import process
    original=process.run_media_process;calls=[]
    def once(command,**kwargs):
        calls.append(command)
        if len(calls)==1:return subprocess.CompletedProcess(command,1,b'',b'busy')
        return original(command,**kwargs)
    monkeypatch.setattr(process,'run_media_process',once)
    source=Source(sources['pq']);scope=ProgramVideoScopes(player=source);scope.setEnabled(True);scope.observe(frame())
    try:
        spin(lambda:bool(scope._probe_error));assert len(calls)==1 and not scope.state['hdrLuminance']['available']
        scope.refreshNow();spin(lambda:scope.state['hdrLuminance']['available']);assert len(calls)==2
    finally:scope.shutdown()
