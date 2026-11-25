"""Explicit live takes, timestamped by displayed source frames, never wall time."""
from PySide6.QtCore import QObject,Property,Signal,Slot,QTimer
from desktop.controllers.multicam_live_take import LiveTake


class MulticamRecordingSession(QObject):
    changed=Signal()

    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner;self.transport=owner.transport
        self._take=None;self._pending=False;self._internal=False;self._switching=False
        self._last=0.;self._rate=1;self._ticks=0
        self._timer=QTimer(self);self._timer.setInterval(25);self._timer.timeout.connect(self._poll)
        self.transport.commandRequested.connect(self._command)
        self.transport.configurationChanging.connect(self._configuration)
        self.transport.errorOccurred.connect(self._error)

    @Property(bool,notify=changed)
    def active(self):return self._take is not None

    @Property(bool,notify=changed)
    def busy(self):return self._pending

    @Property('QVariantList',notify=changed)
    def preview(self):
        if not self._take:return []
        return self._take.preview(self._last)

    def _run(self,fn):
        self._internal=True
        try:return fn()
        finally:self._internal=False

    @Slot(result=bool)
    def start(self):
        t=self.transport;o=self.owner
        if self.active:return True
        if t.busy or not t.frameVisible or t.framePosition<0 or o.busy or not o.sourceId:
            o._fail('Aguarde um quadro visível da câmera para iniciar a tomada.');return False
        try:
            o._check_queue_context()
            self._last=t.framePosition
            self._take=LiveTake(o.angles,o.cuts,self._last,o.activeAngleId,t.selectedAudioStream)
            o._queue_context=o._context()
            self._rate=t._rate if t._mode>0 else 1
            self._pending=False;self._ticks=0
            self._timer.start();self.changed.emit()
            self._resume()
            return True
        except Exception as exc:
            self._take=None;self._timer.stop();o._fail(str(exc));self.changed.emit();return False

    def _resume(self):
        def play():
            self.transport.pause()
            self.transport.jkl(1,False)
            for _ in range({1:0,2:1,4:2}[self._rate]):self.transport.jkl(1,False)
        self._run(play)

    def changeAngle(self,angle):
        if not self.active:return False
        if angle==self.owner.activeAngleId:return True
        if not self._pending and self.transport.framePosition>=0:self._last=self.transport.framePosition
        self._pending=True;self.changed.emit()
        self._run(self.transport.pause)
        self._switching=True
        try:
            self.owner._active_angle_id=angle;self.owner.activeAngleChanged.emit()
        finally:self._switching=False
        return True

    def _poll(self):
        if not self.active or self._internal:return
        t=self.transport
        if t.busy:return
        try:
            if self._pending:
                if not t.frameVisible or t.framePosition<0:
                    self.stop();self.owner._fail('Tomada encerrada: a câmera escolhida não tem quadro neste tempo.');return
                self._take.change(t.framePosition,t.angleId,t.selectedAudioStream)
                self._last=max(self._take.current['start'],t.framePosition)
                self._pending=False;self.changed.emit();self._resume();return
            if t.framePosition>=0:self._last=max(self._last,t.framePosition)
            if not t.playing or not t.frameVisible:self.stop();return
            self._ticks+=1
            if self._ticks%40==0:
                if len(self.preview)>500:raise ValueError('Limite de 500 cortes: tomada encerrada; divida a fila.')
                self.owner._save_draft(self.preview)
                self.changed.emit()
        except Exception as exc:
            self.stop();self.owner._fail(str(exc))

    @Slot(result=bool)
    def stop(self):
        if not self.active:return True
        if not self._pending and self.transport.framePosition>=0:
            self._last=max(self._last,self.transport.framePosition)
        take=self._take;self._take=None;self._pending=False;self._timer.stop()
        self._run(self.transport.pause)
        try:self.owner._cuts=take.preview(self._last)
        except Exception as exc:
            # Keep completed segments even when the final camera becomes invalid.
            from desktop.controllers.multicam_live_take import overlay
            self.owner._cuts=overlay(take.original,take.segments)
            self.owner._fail(str(exc))
        self.changed.emit();self.owner.cutsChanged.emit();return True

    def _command(self,_command):
        if self.active and not self._internal:self.stop()

    def _configuration(self,_spec):
        if self.active and not self._switching:self.stop()

    def _error(self,_message):
        if self.active:self.stop()
