"""Bounded, opt-in scopes of accepted Program frames, before presentation.

Read native decoder planes; never use QImage/toImage or a second decoder.
HDR luminance is derived only with source metadata matched to the frame.
"""
from __future__ import annotations

import time
import json
import threading
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Property, Signal, Slot, Qt, QCoreApplication
from PySide6.QtMultimedia import QVideoFrame
from .hdr_luminance import represented_luminance,verified_primaries,unavailable


def signal_scopes(y, cb, cr, *, bits, limited, matrix, transfer, pts_us, source_profile=None):
    """Measure co-sited sampled native code values with explicit interpretation."""
    if bits not in (8, 10, 16) or matrix not in ('BT601', 'BT709', 'BT2020'):
        raise ValueError('Formato ou matriz de cor não suportado para scopes.')
    y, cb, cr = (np.asarray(a, dtype=np.float64) for a in (y, cb, cr))
    if y.ndim != 2 or y.size == 0 or y.shape != cb.shape or y.shape != cr.shape:
        raise ValueError('Planos de vídeo incompletos.')
    maximum = (1 << bits) - 1
    if any(not np.isfinite(a).all() or np.any(a < 0) or np.any(a > maximum) for a in (y, cb, cr)):
        raise ValueError('Amostras de vídeo inválidas.')
    scale = 1 << (bits - 8)
    black, white, chroma_span = (16*scale, 235*scale, 224*scale) if limited else (0, maximum, maximum)
    luma = (y-black)/(white-black)
    u, v = (cb-128*scale)/chroma_span, (cr-128*scale)/chroma_span
    kr, kb = {'BT601': (.299, .114), 'BT709': (.2126, .0722), 'BT2020': (.2627, .0593)}[matrix]
    r, b = luma+2*(1-kr)*v, luma+2*(1-kb)*u
    g = (luma-kr*r-kb*b)/(1-kr-kb)
    # Every graph uses the same bounded samples. No invented pixel averaging.
    columns = np.broadcast_to(np.linspace(0, 63, y.shape[1]).astype(int), y.shape)
    def density(values, x):
        vertical = np.clip(np.rint((1.1-values)/1.2*63), 0, 63).astype(int)
        counts = np.bincount((vertical*64+x).ravel(), minlength=4096)
        return np.sqrt(counts/max(1, counts.max())).round(4).tolist()
    vector_x = np.clip(np.rint((u+.6)/1.2*63), 0, 63).astype(int)
    vector_y = np.clip(np.rint((.6-v)/1.2*63), 0, 63).astype(int)
    counts = np.bincount((vector_y*64+vector_x).ravel(), minlength=4096)
    vector = np.sqrt(counts/max(1, counts.max())).round(4).tolist()
    def histogram(values):
        # Histogram is full code range, independent of nominal video black/white.
        indices = np.clip(np.rint(values*63), 0, 63).astype(int)
        counts = np.bincount(indices.ravel(), minlength=64)
        return (counts/y.size).round(6).tolist()
    hdr = transfer in ('ST2084', 'STD_B67')
    primaries,reason=verified_primaries(source_profile,matrix=matrix,transfer=transfer,limited=limited)
    hdr_levels=represented_luminance([r,g,b],transfer,primaries) if primaries else unavailable(reason)
    return dict(active=True, message='', ptsUs=int(pts_us), samples=int(y.size),
                sampledWidth=int(y.shape[1]), sampledHeight=int(y.shape[0]), bits=bits,
                matrix=matrix, transfer=transfer, range='limitada' if limited else 'completa',
                unit='% do sinal codificado' if hdr or transfer == 'Unknown' else 'IRE nominal',
                hdr=hdr, absoluteLuminanceMeasured=False,hdrLuminance=hdr_levels,
                minimum=float(luma.min()*100), maximum=float(luma.max()*100),
                belowBlack=int(np.count_nonzero(y < black)), aboveWhite=int(np.count_nonzero(y > white)),
                waveform=density(luma, columns), parade=[density(c, columns) for c in (r,g,b)],
                vectorscope=vector, histogram=[histogram(y/maximum),histogram(r),histogram(g),histogram(b)])


def measure_frame(frame,source_profile=None):
    """Subsample native 4:2:0/4:2:2 planes at most 192×108; keep code depth."""
    if not frame.isValid():
        raise ValueError('Nenhum quadro de vídeo disponível.')
    copy = QVideoFrame(frame)
    fmt = copy.surfaceFormat()
    pixel = fmt.pixelFormat().name.removeprefix('Format_')
    matrix = fmt.colorSpace().name.removeprefix('ColorSpace_')
    transfer = fmt.colorTransfer().name.removeprefix('ColorTransfer_')
    range_name = fmt.colorRange().name.removeprefix('ColorRange_')
    if range_name not in ('Video', 'Full'):
        raise ValueError('Faixa de código não identificada no quadro; scopes indisponíveis.')
    planar = pixel in ('YUV420P', 'YUV422P', 'YV12', 'YUV420P10')
    semiplanar = pixel in ('NV12', 'NV21', 'P010', 'P016')
    if not planar and not semiplanar:
        raise ValueError(f'Scopes não suportam o formato nativo {pixel}.')
    if not copy.map(QVideoFrame.MapMode.ReadOnly):
        raise ValueError('O decoder não disponibilizou os planos para leitura dos scopes.')
    try:
        w, h = copy.width(), copy.height()
        xs, ys = np.arange(0,w,max(1,(w+191)//192)), np.arange(0,h,max(1,(h+107)//108))
        depth = 10 if pixel in ('P010','YUV420P10') else 16 if pixel == 'P016' else 8
        dtype = np.dtype('<u2') if depth > 8 else np.dtype('u1')
        def sample(index, rows, cols):
            stride = copy.bytesPerLine(index)
            # Explicit buffer bound prevents reading past a truncated mapped plane.
            view = np.frombuffer(copy.bits(index),dtype=dtype,count=copy.mappedBytes(index)//dtype.itemsize)
            required = (int(rows.max())*stride//dtype.itemsize)+int(cols.max())+1
            if required > view.size:
                raise ValueError('Plano de vídeo truncado.')
            return view[rows[:,None]*(stride//dtype.itemsize)+cols[None,:]].astype(np.float64)
        y = sample(0,ys,xs)
        cy = ys if pixel == 'YUV422P' else ys//2
        if planar:
            cb, cr = sample(1,cy,xs//2),sample(2,cy,xs//2)
            if pixel == 'YV12':cb,cr = cr,cb
        else:
            cb, cr = sample(1,cy,(xs//2)*2),sample(1,cy,(xs//2)*2+1)
            if pixel == 'NV21':cb,cr = cr,cb
        if pixel == 'P010':y,cb,cr = (a/64 for a in (y,cb,cr))
        state = signal_scopes(y,cb,cr,bits=depth,limited=range_name=='Video',
                              matrix=matrix,transfer=transfer,pts_us=copy.startTime(),source_profile=source_profile)
        state.update(pixelFormat=pixel, width=w, height=h)
        return state
    finally:
        copy.unmap()


class ProgramVideoScopes(QObject):
    changed = Signal()
    enabledChanged = Signal()
    _probeFinished = Signal(object,object,object)

    def __init__(self, parent=None, *, player=None):
        super().__init__(parent)
        self._enabled = False
        self._state = self._empty()
        self._frame = QVideoFrame()
        self._last = 0.0
        self._player=player
        self._loaded_path=None;self._loaded_stamp=None;self._profile=None;self._request=None;self._probe_error=''
        self._threads=set();self._closed=False
        self._loaded_track=-1
        self._probeFinished.connect(self._finish_probe,Qt.ConnectionType.QueuedConnection)
        self.destroyed.connect(lambda:self.shutdown())
        if player is not None:
            player.sourceChanged.connect(self._source_changed)
            player.activeTracksChanged.connect(self._tracks_changed)
            player.tracksChanged.connect(self._tracks_changed)
            self._source_changed()
        app=QCoreApplication.instance()
        if app is not None:app.aboutToQuit.connect(self.shutdown)

    @staticmethod
    def _empty(message='Ative e reproduza ou busque um quadro do Programa.'):
        return dict(active=False,message=message,waveform=[],parade=[],vectorscope=[],histogram=[],ptsUs=-1,hdrLuminance=unavailable(message))

    @Property('QVariantMap', notify=changed)
    def state(self):
        return self._state

    @Property(bool, notify=enabledChanged)
    def enabled(self):
        return self._enabled

    @Slot(bool)
    def setEnabled(self, value):
        if self._enabled == bool(value):return
        self._enabled = bool(value)
        self.enabledChanged.emit()
        if self._enabled:self.refreshNow()
        else:
            self._cancel_probe()
            self._state = self._empty('Scopes desligados.');self.changed.emit()

    @staticmethod
    def _stamp(path):
        stat=path.stat();return stat.st_size,stat.st_mtime_ns,stat.st_ino

    def _cancel_probe(self):
        if self._request:self._request['cancel'].set()
        self._request=None

    def _source_changed(self,*_):
        self._cancel_probe();self._profile=None;self._probe_error='';self._loaded_path=None;self._loaded_stamp=None
        if self._player is not None:
            self._loaded_track=self._player.activeVideoTrack()
            url=self._player.source()
            if url.isLocalFile():
                try:
                    self._loaded_path=Path(url.toLocalFile()).resolve();self._loaded_stamp=self._stamp(self._loaded_path)
                except OSError:self._loaded_path=None
            elif not url.isEmpty():self._probe_error='Nits exigem metadados confirmados de um arquivo local.'
        self.reset()

    def _tracks_changed(self):
        track=self._player.activeVideoTrack()
        if track!=self._loaded_track:
            self._cancel_probe();self._profile=None;self._probe_error='';self._loaded_track=track
            self.reset()

    def _ensure_probe(self):
        if self._closed or not self._enabled or not self._frame.isValid():return
        if self._frame.surfaceFormat().colorTransfer().name not in ('ColorTransfer_ST2084','ColorTransfer_STD_B67'):return
        if self._profile is not None or self._request or self._probe_error or self._loaded_path is None or self._loaded_track<0:return
        self._threads={t for t in self._threads if t.is_alive()}
        if self._threads:return
        request=dict(path=self._loaded_path,stamp=self._loaded_stamp,track=self._loaded_track,cancel=threading.Event())
        self._request=request
        def worker():
            value=None;error=None
            try:
                from app.bootstrap import resolve_ffprobe
                from engines.media.process import run_media_process
                if self._stamp(request['path'])!=request['stamp']:raise ValueError('A fonte mudou; recarregue a mídia para calcular nits.')
                command=[str(resolve_ffprobe()),'-v','error','-select_streams',f"v:{request['track']}",'-show_entries','stream=color_primaries,color_transfer,color_space,color_range:stream_side_data=side_data_type','-of','json',str(request['path'])]
                result=run_media_process(command,timeout=10,cancel_event=request['cancel'])
                if result.returncode:raise ValueError('Não foi possível confirmar os metadados HDR; nits indisponíveis.')
                stream=json.loads(result.stdout).get('streams',[{}])[0]
                value={key:str(stream.get(key) or '') for key in ('color_primaries','color_transfer','color_space','color_range')}
                value['dynamicHdr']=[s.get('side_data_type','') for s in stream.get('side_data_list',[]) if 'dovi' in s.get('side_data_type','').lower() or 'dolby' in s.get('side_data_type','').lower()]
            except Exception as exc:error=str(exc)[:300]
            if not self._closed:self._probeFinished.emit(request,value,error)
        thread=threading.Thread(target=worker,daemon=True);request['thread']=thread;self._threads.add(thread);thread.start()

    @Slot(object,object,object)
    def _finish_probe(self,request,value,error):
        self._threads.discard(request.get('thread'))
        if request is not self._request or request['cancel'].is_set() or self._closed:
            self._ensure_probe();return
        self._request=None
        try:unchanged=self._stamp(request['path'])==request['stamp']==self._loaded_stamp and request['path']==self._loaded_path and request['track']==self._loaded_track
        except OSError:unchanged=False
        if not unchanged:self._probe_error='A fonte mudou; recarregue a mídia para calcular nits.'
        elif error:self._probe_error=error
        else:self._profile=value
        self.refresh()

    @Slot()
    def shutdown(self):
        self._closed=True;self._cancel_probe()
        for thread in tuple(self._threads):thread.join(timeout=2)

    @Slot()
    def reset(self):
        self._frame = QVideoFrame()
        self._last = 0
        self._state = self._empty()
        if self._enabled:self.changed.emit()

    @Slot(QVideoFrame)
    def observe(self, frame):
        # Qt's initial automatic video selection need not emit activeTracksChanged.
        # Poll the actual selection on delivery as well as listening to signals.
        if self._player is not None:self._tracks_changed()
        had_frame = self._frame.isValid()
        self._frame = QVideoFrame(frame)
        if not self._enabled:return
        if had_frame and frame.isValid() and time.monotonic()-self._last < .25:return
        self.refresh()

    @Slot()
    def refreshNow(self):
        if self._probe_error and self._loaded_path is not None:
            try:unchanged=self._stamp(self._loaded_path)==self._loaded_stamp
            except OSError:unchanged=False
            if unchanged:self._probe_error=''
        self.refresh()

    @Slot()
    def refresh(self):
        if not self._enabled:return
        self._last = time.monotonic()
        try:
            if self._profile is not None and self._loaded_path is not None:
                try:unchanged=self._stamp(self._loaded_path)==self._loaded_stamp
                except OSError:unchanged=False
                if not unchanged:self._profile=None;self._probe_error='A fonte mudou; recarregue a mídia para calcular nits.'
            self._ensure_probe()
            self._state = measure_frame(self._frame,self._profile)
            if not self._state['hdrLuminance']['available'] and self._probe_error:
                self._state['hdrLuminance']['message']=self._probe_error
        except ValueError as exc:self._state = self._empty(str(exc))
        self.changed.emit()
