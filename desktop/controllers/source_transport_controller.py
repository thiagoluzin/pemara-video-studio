"""Independent Source transport: native forward, muted reverse, observed frame steps."""
from __future__ import annotations

from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import math
from pathlib import Path
import threading

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer, QElapsedTimer, Qt
from PySide6.QtMultimedia import QMediaPlayer
from app.bootstrap import resolve_ffprobe
from editor_core.frame_index import BoundedFrameProbe, FrameProbeLimits, _fingerprint
from editor_core.source_navigation import observed_step


class SourceTransportController(QObject):
    changed=Signal()
    errorOccurred=Signal(str)
    frameConfirmed=Signal('QVariantMap')
    _completed=Signal(object)

    def __init__(self,parent=None):
        super().__init__(parent)
        self._player=None;self._sink=None
        self._asset='';self._kind='';self._fps=30.0
        self._direction=0;self._rate=1.0;self._raw=0.0
        self._saved_mute=None
        self._generation=0;self._task=None;self._cancel=None;self._executor=None
        self._closed=False;self._window=None;self._cue=None
        self._confirmed=None;self._observed=None;self._seek_ms=None
        self._pending_step=None;self._message='';self._unverified=False
        self._probe=BoundedFrameProbe(resolve_ffprobe(),FrameProbeLimits(window_seconds=8,frames=4096,
            bytes=2097152,packets=8192,cache_entries=4))
        self._timer=QTimer(self);self._timer.setInterval(25);self._timer.timeout.connect(self._tick)
        self._clock=QElapsedTimer()
        self._cue_timer=QTimer(self);self._cue_timer.setSingleShot(True);self._cue_timer.setInterval(6000)
        self._cue_timer.timeout.connect(self._cue_timeout)
        self._completed.connect(self._finish_query,Qt.QueuedConnection)

    @Property(str,notify=changed)
    def label(self):
        if not self._direction:return ''
        return ('−' if self._direction<0 else '')+f'{self._rate:g}×'+(' · sem áudio' if self._direction<0 else '')

    @Property(bool,notify=changed)
    def playing(self):
        return self._direction<0 or bool(self._player and self._player.playbackState()==QMediaPlayer.PlayingState)

    @Property(bool,notify=changed)
    def busy(self):return self._task is not None or self._cue is not None

    @Property(bool,notify=changed)
    def frameReady(self):return not self.busy and not self._unverified

    @Property(str,notify=changed)
    def message(self):return self._message

    @Property(float,notify=changed)
    def position(self):
        if not self._player:return 0.0
        if self._kind=='video' and self._player.position()>=self._player.duration():
            return self._player.duration()/1000
        if self._confirmed is not None and self._seek_ms is not None and abs(self._player.position()-self._seek_ms)<=1:
            return float(self._confirmed)
        if self._kind=='video' and self._player.playbackState()!=QMediaPlayer.PlayingState and self._observed is not None:
            return float(self._observed)
        return self._player.position()/1000

    @Slot(QObject)
    def attach(self,player):
        if self._player is player:return
        self.pause()
        if self._player:
            for signal,slot in [(self._player.sourceChanged,self._source_changed),
                                (self._player.positionChanged,self._position_changed),
                                (self._player.playbackStateChanged,self._state_changed),
                                (self._player.errorOccurred,self._player_error),
                                (self._player.destroyed,self._player_destroyed)]:
                try:signal.disconnect(slot)
                except (RuntimeError,TypeError):pass
        if self._sink:
            try:self._sink.videoFrameChanged.disconnect(self._frame)
            except (RuntimeError,TypeError):pass
        self._player=player;self._sink=player.videoSink() if player else None
        if player:
            player.sourceChanged.connect(self._source_changed)
            player.positionChanged.connect(self._position_changed)
            player.playbackStateChanged.connect(self._state_changed)
            player.errorOccurred.connect(self._player_error)
            player.destroyed.connect(self._player_destroyed)
        if self._sink:self._sink.videoFrameChanged.connect(self._frame)
        self._source_changed()

    @Slot(str,str,float)
    def configure(self,asset,kind,fps):
        if (asset,kind)!=(self._asset,self._kind):self._source_changed()
        self._asset,self._kind=str(asset),str(kind)
        self._fps=float(fps) if math.isfinite(fps) and fps>0 else 30.0
        self.changed.emit()

    def _available(self):
        return not self._closed and self._player is not None and self._player.duration()>0 and self._kind in ('video','audio')

    def _audio(self):return self._player.audioOutput() if self._player else None

    def _mute_reverse(self):
        audio=self._audio()
        if audio:
            if self._saved_mute is None:self._saved_mute=audio.isMuted()
            audio.setMuted(True)

    def _restore_audio(self):
        audio=self._audio()
        if audio and self._saved_mute is not None:audio.setMuted(self._saved_mute)
        self._saved_mute=None

    def _cancel_pending(self):
        self._generation+=1
        if self._cancel:self._cancel.set()
        self._task=None;self._cancel=None;self._pending_step=None
        self._cue=None;self._cue_timer.stop()

    def _source_changed(self,*_):
        self._pause(False);self._cancel_pending();self._window=None;self._confirmed=None;self._observed=None;self._seek_ms=None
        self._unverified=False;self._message='';self.changed.emit()

    def _player_destroyed(self,*_):
        self._player=None;self._sink=None;self._timer.stop();self._cancel_pending()
        self._direction=0;self._rate=1;self._saved_mute=None

    def _player_error(self,_error,message):self._fail(message)

    def _position_changed(self,*_):self.changed.emit()

    def _state_changed(self,state):
        if self._direction>0 and state==QMediaPlayer.StoppedState:
            self.pause()
        self.changed.emit()

    @Slot(result=bool)
    def pause(self):return self._pause(True)

    def _pause(self,freeze_reverse):
        self._timer.stop()
        cue=self._cue
        visible=self._confirmed if self._confirmed is not None else self._observed
        restore=freeze_reverse and self._direction<0 and cue and visible is not None
        self._cancel_pending()
        self._direction=0;self._rate=1.0
        if self._player:
            self._player.pause();self._player.setPlaybackRate(1)
        self._restore_audio()
        if restore:
            tb=self._window.time_base if self._window else Fraction(1,1000000)
            self._seek_frame(visible,None,tb)
        elif freeze_reverse and cue:
            self._cue=cue;self._cue_timer.start()
        self.changed.emit();return True

    @Slot(result=bool)
    def stop(self):
        self._pause(False);self._cancel_pending();self._confirmed=None;self._observed=None;self._seek_ms=None
        if self._player:self._player.stop()
        self.changed.emit();return True

    def _native_seek(self,seconds):
        self._cancel_pending();self._confirmed=None;self._observed=None;self._seek_ms=None;self._unverified=False
        self._raw=max(0,min(float(seconds),self._player.duration()/1000))
        self._confirmed=Fraction(str(self._raw));self._seek_ms=round(self._raw*1000)
        self._player.setPosition(self._seek_ms);self._clock.restart();self.changed.emit();return True

    @Slot(float,result=bool)
    def seek(self,seconds):
        if not self._available() or not math.isfinite(seconds):return False
        if self._kind=='video' and self._player.playbackState()!=QMediaPlayer.PlayingState:
            self._cancel_pending();self._confirmed=None;self._observed=None;self._seek_ms=None;self._unverified=False
            self._raw=max(0,min(float(seconds),self._player.duration()/1000))
            self._player.pause();self._query(self._raw,0,'seek');return True
        return self._native_seek(seconds)

    @Slot(bool,result=bool)
    def boundary(self,end):
        self._pause(False)
        if not self._available():return False
        return self._native_seek(self._player.duration()/1000) if end else self.seek(0)

    @Slot(result=bool)
    def toggle(self):
        if not self._available():return False
        if self.playing:return self.pause()
        self.pause();self._cancel_pending();self._unverified=False
        if self._player.position()>=self._player.duration() or self._player.mediaStatus()==QMediaPlayer.EndOfMedia:
            self._native_seek(0)
        self._player.play();self.changed.emit();return True

    @Slot(int,bool,result=bool)
    def jkl(self,direction,shuttle=False):
        if not self._available() or direction not in (-1,1):return False
        rate=min(4,self._rate*2) if self._direction==direction else (2 if shuttle else 1)
        point=self._raw if self._direction<0 and direction<0 else self.position
        self._pause(False);self._cancel_pending();self._direction=direction;self._rate=rate
        self._message='';self._unverified=False
        if direction>0:
            if self._player.position()>=self._player.duration():self._native_seek(0)
            self._player.setPlaybackRate(rate);self._player.play()
        else:
            self._mute_reverse();self._raw=point;self._clock.start();self._timer.start()
        self.changed.emit();return True

    @Slot(int,result=bool)
    def step(self,count):
        if not self._available() or abs(count)>100:return False
        if count==0:return self.pause()
        if self._pending_step:
            anchor,previous=self._pending_step
            count+=previous
        elif self._cue:
            anchor=float(self._cue['point'])
        elif self._kind=='video' and self._observed is not None:
            anchor=float(self._observed)
        else:anchor=self.position
        self._pause(False);self._cancel_pending()
        if self._kind=='audio':
            return self.seek(anchor+count/self._fps)
        self._pending_step=(anchor,count)
        self._query(anchor,count,'step')
        return True

    def _query(self,point,count,kind):
        if not self._available():return
        url=self._player.source()
        if not url.isLocalFile():self._fail('Quadros exigem uma fonte local.');return
        path=url.toLocalFile();self._generation+=1;generation=self._generation
        self._cancel=threading.Event();cancel=self._cancel
        self._task=(generation,path,kind);self._message='Consultando quadros da fonte…'
        if self._executor is None:self._executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='source-transport')
        duration=self._player.duration()/1000;fps=self._fps
        def work():
            try:result=observed_step(self._probe,path,point,count,duration,fps,cancelled=cancel);error=None
            except Exception as exc:result=None;error=str(exc)
            try:self._completed.emit((generation,path,kind,result,error))
            except RuntimeError:pass
        self._executor.submit(work);self.changed.emit()

    @Slot(object)
    def _finish_query(self,payload):
        generation,path,kind,result,error=payload
        if self._closed or not self._task or generation!=self._generation:return
        self._task=None;self._cancel=None;self._pending_step=None
        if not self._player or self._player.source().toLocalFile()!=path:return
        if error:self._fail(error);return
        window=result['window']
        try:
            if _fingerprint(Path(path).resolve(strict=True))!=window.source_fingerprint:
                raise ValueError('A fonte mudou durante a consulta.')
        except (ValueError,OSError) as exc:self._fail(str(exc));return
        self._window=window;self._message='';self._clock.restart()
        self._seek_frame(result['point'],result['next'],window.time_base)
        self.changed.emit()

    def _seek_frame(self,point,following,time_base):
        seek_ms=math.floor(point*1000)+1
        if following is not None and Fraction(seek_ms,1000)>=following:
            self._fail('O decoder em milissegundos não distingue esses quadros.');return
        self._cue={'point':point,'target':round(point*1000000),'tolerance':max(1,math.ceil(time_base*500000))}
        self._unverified=False;self._seek_ms=seek_ms
        self._player.setPosition(seek_ms);self._cue_timer.start()
        # Repeated seeks can leave the same decoded frame in the sink without
        # emitting videoFrameChanged. Confirm that actual frame, never a cached
        # timestamp from before forward playback or a previous seek.
        if self._sink:self._frame(self._sink.videoFrame())

    def _frame(self,frame):
        if not self._player or self._kind!='video' or not frame.isValid() or frame.startTime()<0:return
        self._observed=Fraction(frame.startTime(),1000000)
        cue=self._cue
        if cue is None and self._unverified:
            self._unverified=False;self._message=''
        if cue and abs(frame.startTime()-cue['target'])<=cue['tolerance']:
            self._cue=None;self._cue_timer.stop();self._confirmed=cue['point'];self._unverified=False
            self.frameConfirmed.emit({'assetId':self._asset,'position':float(cue['point']),
                'ptsUs':frame.startTime(),'verified':True})
            if self._direction<0 and self._raw<=0:self.pause()
        self.changed.emit()

    def _cue_timeout(self):self._fail('O decoder não confirmou o quadro da fonte.')

    def _fail(self,message):
        self._pause(False);self._cancel_pending();self._unverified=True;self._message=str(message)[:300]
        self.errorOccurred.emit(self._message);self.changed.emit()

    def _tick(self):
        if self._direction>=0 or not self._available():return
        elapsed=max(0,self._clock.restart()/1000)
        if self._task:return
        self._raw=max(0,self._raw-elapsed*self._rate)
        if self._cue:return
        if self._kind=='audio':
            self._confirmed=Fraction(str(self._raw));self._seek_ms=round(self._raw*1000)
            self._player.setPosition(self._seek_ms)
            if self._raw<=0:self.pause()
            self.changed.emit();return
        window=self._window
        if window and window.start<=Fraction(str(self._raw))<window.end:
            points=window.decoder_pts
            index=max(0,bisect_right(points,Fraction(str(self._raw))+Fraction(1,1000000))-1)
            following=points[index+1] if index+1<len(points) else None
            if following is not None or window.reached_eof:
                self._seek_frame(points[index],following,window.time_base)
                return
        self._query(self._raw,0,'reverse')

    @Slot()
    def shutdown(self):
        if self._closed:return
        self._pause(False);self._cancel_pending();self._closed=True
        if self._executor:self._executor.shutdown(wait=True,cancel_futures=True)
