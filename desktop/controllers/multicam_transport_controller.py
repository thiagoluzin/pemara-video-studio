"""Multicam monitor clock: synchronized angle changes and one audible player."""
from __future__ import annotations
import math
from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer, QElapsedTimer, QUrl
from PySide6.QtMultimedia import QMediaPlayer
from desktop.controllers.source_transport_controller import SourceTransportController


class MulticamTransportController(QObject):
    changed=Signal()
    errorOccurred=Signal(str)
    frameConfirmed=Signal('QVariantMap')
    configurationChanging=Signal('QVariantMap')
    commandRequested=Signal(str)

    def __init__(self,parent=None):
        super().__init__(parent)
        self._native=SourceTransportController(self)
        self._native.changed.connect(self.changed)
        self._native.errorOccurred.connect(self._fail)
        self._native.frameConfirmed.connect(self._frame_ready)
        self._player=None;self._spec={};self._duration=0.0
        self._offset=0.0;self._in=0.0;self._out=0.0;self._fps=30.0
        self._anchor=0.0;self._mode=0;self._rate=1;self._gap=True
        self._loading=False;self._seeking=False;self._visible=False;self._closed=False;self._failed=False
        self._clock=QElapsedTimer();self._load_clock=QElapsedTimer();self._timer=QTimer(self);self._timer.setInterval(25)
        self._timer.timeout.connect(self._tick)

    @Property(float,notify=changed)
    def position(self):
        if not self._spec:return 0.0
        if self._loading or self._seeking:return self._anchor
        if self._gap:
            delta=self._clock.elapsed()/1000*self._mode*self._rate if self._mode and self._clock.isValid() else 0
            return max(0,min(self._duration,self._anchor+delta))
        return max(0,min(self._duration,self._native.position+self._offset-self._in))

    @Property(float,notify=changed)
    def duration(self):return self._duration
    @Property(bool,notify=changed)
    def playing(self):return self._mode!=0
    @Property(bool,notify=changed)
    def busy(self):return self._loading or self._seeking or self._native.busy
    @Property(bool,notify=changed)
    def available(self):return bool(self._spec) and not self._closed and not self._loading and not self._failed
    @Property(bool,notify=changed)
    def frameVisible(self):return self.available and not self._gap and not self._seeking
    @Property(str,notify=changed)
    def label(self):
        return ('−' if self._mode<0 else '')+f'{self._rate:g}×'+(' · sem áudio' if self._mode<0 else '') if self._mode else ''
    @Property(int,notify=changed)
    def selectedAudioStream(self):return int(self._spec.get('audioStream',-1))
    @Property(str,notify=changed)
    def angleId(self):return self._spec.get('angleId','')

    @Property(float,notify=changed)
    def framePosition(self):
        observed=self._native._observed
        if not self.frameVisible or observed is None:return -1.0
        return float(observed)+self._offset-self._in

    @Slot(QObject)
    def attach(self,player):
        if self._player is player:return
        if self._player:
            self._player.mediaStatusChanged.disconnect(self._schedule_load)
            self._player.durationChanged.disconnect(self._schedule_load)
            self._player.tracksChanged.disconnect(self._schedule_load)
            self._player.sourceChanged.disconnect(self._source_ready)
        self._player=player;self._native.attach(player)
        if player:
            player.mediaStatusChanged.connect(self._schedule_load)
            player.durationChanged.connect(self._schedule_load)
            player.tracksChanged.connect(self._schedule_load)
            player.sourceChanged.connect(self._source_ready)

    @Slot('QVariantMap',result=bool)
    def configure(self,spec):
        if not spec:return self.clear()
        try:
            spec=dict(spec)
            for name in ('offset','inPoint','outPoint','fps','duration'):
                spec[name]=float(spec.get(name,0))
                if not math.isfinite(spec[name]):raise ValueError('Tempo multicam inválido.')
            if spec['inPoint']<0 or spec['outPoint']<=spec['inPoint'] or spec['duration']<=0:
                raise ValueError('Intervalo multicam inválido.')
            url=QUrl(str(spec['url']))
            if not url.isLocalFile():raise ValueError('Arquivo multicam local indisponível.')
        except (KeyError,TypeError,ValueError) as exc:self._fail(str(exc));return False
        if self._closed or self._player is None:return False
        if spec==self._spec and not self._failed:return True
        self.configurationChanging.emit(spec)
        point=self.position
        same_source=spec.get('sourceId')==self._spec.get('sourceId')
        if not same_source:point=0;self._mode=0;self._rate=1
        self._native.stop();self._spec=spec;self._failed=False;self._load_clock.start()
        self._duration=spec['duration'];self._offset=spec['offset'];self._in=spec['inPoint'];self._out=spec['outPoint']
        self._fps=spec['fps'] if spec['fps']>0 else 30
        self._anchor=max(0,min(self._duration,point));self._gap=True;self._loading=True;self._seeking=False
        self._native.configure(str(spec['assetId']),'video',self._fps)
        self._player.setProperty("source",url)
        self._sync_timer();self._schedule_load();self.changed.emit();return True

    @Slot(result=bool)
    def clear(self):
        self.commandRequested.emit('clear')
        self._timer.stop();self._mode=0;self._rate=1;self._spec={};self._duration=0;self._anchor=0
        self._loading=False;self._seeking=False;self._gap=True;self._failed=False
        self._native.stop()
        if self._player:self._player.setProperty("source",QUrl())
        self.changed.emit();return True

    def _sync_timer(self):
        if self._mode or self._loading or self._seeking:self._timer.start()
        else:self._timer.stop()

    def _contains(self,point):return self._offset<=point<self._offset+self._out-self._in

    def _schedule_load(self,*_):
        if self._loading and not self._closed:QTimer.singleShot(0,self._try_load)

    def _source_ready(self,*_):
        if not self._spec or self._closed:return
        self._loading=True;self._seeking=False;self._load_clock.start();self._schedule_load()

    def _try_load(self,*_):
        if self._closed or not self._loading or not self._player or self._player.duration()<=0:return
        if self._player.mediaStatus() not in (QMediaPlayer.LoadedMedia,QMediaPlayer.BufferedMedia,QMediaPlayer.EndOfMedia):return
        if self._player.source()!=QUrl(str(self._spec['url'])):return
        stream=int(self._spec.get('audioStream',-1))
        if stream>=len(self._player.audioTracks()):return
        self._player.setActiveAudioTrack(stream)
        self._out=min(self._out,self._player.duration()/1000)
        self._loading=False;self._seek_at(self._anchor)

    def _seek_at(self,point):
        self._anchor=max(0,min(self._duration,float(point)))
        self._native.pause();self._seeking=False
        if self._loading:self._sync_timer();return True
        self._gap=not self._contains(self._anchor)
        self._clock.restart()
        if not self._gap:
            self._seeking=True
            if not self._native.seek(self._anchor-self._offset+self._in):
                self._seeking=False;self._fail('Não foi possível buscar o ângulo.');return False
        self._sync_timer();self.changed.emit();return True

    @Slot('QVariantMap')
    def _frame_ready(self,frame):
        if not self._seeking or not self._spec:return
        self._seeking=False
        self._anchor=max(0,min(self._duration,float(frame['position'])+self._offset-self._in))
        self._gap=not self._contains(self._anchor)
        self._clock.restart()
        if self._mode and self._visible and not self._gap:
            self._native.jkl(self._mode,False)
            for _ in range({1:0,2:1,4:2}[self._rate]):self._native.jkl(self._mode,False)
        self.frameConfirmed.emit(dict(frame,position=self._anchor,angleId=self.angleId))
        self._sync_timer();self.changed.emit()

    @Slot(bool)
    def setVisible(self,visible):
        self._visible=bool(visible)
        if not self._visible:self.pause()

    @Slot(result=bool)
    def pause(self):
        self.commandRequested.emit('pause')
        point=self.position;self._mode=0;self._rate=1
        if not self._seeking:self._native.pause()
        elif self._player:self._player.pause()
        self._anchor=point;self._clock.restart();self._sync_timer();self.changed.emit();return True

    @Slot(result=bool)
    def toggle(self):
        if self.playing:return self.pause()
        if not self.available or not self._visible:return False
        point=0 if self.position>=self.duration else self.position
        self._mode=1;self._rate=1
        return self._seek_at(point)

    @Slot(int,bool,result=bool)
    def jkl(self,direction,shuttle=False):
        if direction<0:self.commandRequested.emit('reverse')
        if not self.available or not self._visible or direction not in (-1,1):return False
        point=self.position
        self._rate=min(4,self._rate*2) if self._mode==direction else (2 if shuttle else 1)
        self._mode=direction
        if direction>0 and point>=self.duration:point=0
        return self._seek_at(point)

    @Slot(float,result=bool)
    def seek(self,point):
        self.commandRequested.emit('seek')
        if not self._spec or not math.isfinite(point):return False
        return self._seek_at(point)

    @Slot(bool,result=bool)
    def boundary(self,end):
        self.pause()
        return self.seek(self._duration if end else 0)

    @Slot(int,result=bool)
    def step(self,count):
        self.commandRequested.emit('step')
        if not self.available or abs(count)>100:return False
        if not count:return self.pause()
        self.pause()
        if self._gap:return self.seek(self.position+count/self._fps)
        self._seeking=True
        if not self._native.step(count):self._seeking=False;return False
        self._sync_timer();self.changed.emit();return True

    @Slot(result=bool)
    def stop(self):
        self.pause();return self.seek(0) if self._spec else True

    def _tick(self):
        if self._loading:
            if self._load_clock.isValid() and self._load_clock.elapsed()>8000:self._fail('A câmera não terminou de carregar. Verifique o arquivo e o áudio escolhido.')
            else:self._try_load()
            return
        if self._seeking:return
        if not self._mode:self._sync_timer();return
        point=self.position
        if (self._mode<0 and point<=0) or (self._mode>0 and point>=self._duration):
            self._anchor=0 if self._mode<0 else self._duration
            self._native.pause();self._mode=0;self._rate=1;self._gap=not self._contains(self._anchor)
            self._sync_timer();self.changed.emit();return
        start=self._offset;end=start+self._out-self._in
        if not self._gap and ((self._mode>0 and point>=end-.000001) or (self._mode<0 and point<=start+.000001)):
            self._native.pause();self._anchor=end if self._mode>0 else start;self._clock.restart();self._gap=True
        elif self._gap and self._contains(point):self._seek_at(point)
        self.changed.emit()

    def _fail(self,message):
        self._mode=0;self._rate=1;self._loading=False;self._seeking=False;self._gap=True;self._failed=True
        self._timer.stop();self._native.pause();self.errorOccurred.emit(str(message));self.changed.emit()

    @Slot()
    def shutdown(self):
        if self._closed:return
        self.commandRequested.emit('shutdown')
        self._timer.stop();self._mode=0;self._closed=True;self._spec={}
        self._loading=False;self._seeking=False
        self._native.shutdown()
        if self._player:
            self._player.stop();self._player.setProperty('source',QUrl())
