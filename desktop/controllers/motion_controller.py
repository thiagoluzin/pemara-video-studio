"""Review only; applying motion is one ordinary timeline history command."""
import copy
from PySide6.QtCore import QObject, Property, Slot, Signal, QTimer
from editor_core.edit_commands import MotionAnalysisCommand
from editor_core.motion_analysis import correction


class MotionController(QObject):
    changed = Signal()

    def __init__(self, timeline):
        super().__init__(timeline)
        self.timeline = timeline
        self.suite = timeline._suite
        self._jid = ''; self._pid = ''; self._cid = ''; self._context = None
        self._data = {}; self._busy = False; self._message = ''; self._progress = 0
        self._timer = QTimer(self); self._timer.setInterval(150); self._timer.timeout.connect(self.poll)
        timeline.selectionChanged.connect(self.validateContext)
        timeline.timelineChanged.connect(self.validateContext)

    @Property(bool, notify=changed)
    def busy(self):return self._busy

    @Property(str, notify=changed)
    def message(self):return self._message

    @Property(int, notify=changed)
    def progress(self):return self._progress

    @Property(bool, notify=changed)
    def ready(self):return bool(self._data) and not self._busy

    @Property('QVariantMap', notify=changed)
    def target(self):
        pid = self.timeline._project_id
        cid = self.timeline.selectedClipId
        if not pid or not cid:return {}
        try:
            p,c,a,path = self.suite._reframe_context(pid,cid)
            from PySide6.QtCore import QUrl
            return {'clipId':cid,'assetId':a['assetId'],'source':QUrl.fromLocalFile(str(path)).toString(),
                    'sourceStart':c['sourceStart'],'width':a.get('width',1920),'height':a.get('height',1080)}
        except Exception:return {}

    @Slot()
    def validateContext(self):
        if not self._pid:self.changed.emit();return
        try:
            p=self.suite.get_project(self._pid)
            valid=(self.timeline._project_id==self._pid and self.timeline.selectedClipId==self._cid
                and (self._context is None or p['revision']==self._context['revision']))
        except Exception:valid=False
        if not valid:
            self.cancel()
            self._data={}; self._context=None; self._pid=''
            self._message='O contexto mudou. Refaça a análise.'
            self.changed.emit()

    @Slot()
    def poll(self):
        self.validateContext()
        if not self._jid:return
        try:
            job=self.suite.get_job(self._jid);self._progress=job['progress'];self._message=job['message']
            if job['status'] in ('completed','failed','canceled','interrupted'):
                self._timer.stop();self._busy=False
                if job['status']=='completed':
                    self._data=copy.deepcopy(job['result']['trajectory']);self._context=job['result']['context']
                self._jid=''
        except Exception as exc:self._message=str(exc);self._timer.stop();self._busy=False;self._jid=''
        self.changed.emit()

    @Slot()
    def cancel(self):
        self._timer.stop()
        if self._jid:
            try:self.suite.cancel_job(self._jid)
            except Exception:pass
        self._jid='';self._busy=False;self.changed.emit()


    @Property('QVariantMap',notify=changed)
    def summary(self):
        if not self._data:return {}
        if getattr(self,'_summary_data',None) is self._data:return self._summary_cache
        try:value=correction(self._data)[1]
        except Exception as exc:value=dict(error=str(exc))
        self._summary_data=self._data;self._summary_cache=value
        return value

    @Slot(float,float,float,float,result=bool)
    def analyze(self,x,y,w,h):
        self.cancel();self._data={};self._context=None
        self._pid=self.timeline._project_id;self._cid=self.timeline.selectedClipId
        try:
            p=self.suite.get_project(self._pid)
            self._context=dict(revision=p['revision'],sequence=p.get('activeSequenceId'),clipId=self._cid)
            job=self.suite.start_motion_analysis(self._pid,self._cid,[x,y,w,h])
            self._jid=job['jobId'];self._busy=True;self._progress=0;self._message='Analisando movimento em CPU…'
            self._timer.start();self.changed.emit();return True
        except Exception as exc:self._message=str(exc);self.changed.emit();return False

    @Slot(str,float,bool,float,result=bool)
    def configure(self,mode,smoothing,auto_scale,max_zoom):
        if not self.ready:return False
        candidate=dict(self._data,mode=mode,smoothing=smoothing,autoScale=auto_scale,maxZoom=max_zoom)
        try:correction(candidate)
        except Exception as exc:self._message=str(exc);self.changed.emit();return False
        self._data=candidate;self._message='Ajustes prontos para aplicar.';self.changed.emit();return True

    @Slot(bool,float,str,result=bool)
    def configureRolling(self,enabled,readout_ms,direction):
        if not self.ready:return False
        candidate=dict(self._data,rollingShutter=dict(enabled=enabled,readoutMs=readout_ms,direction=direction))
        try:correction(candidate)
        except Exception as exc:self._message=str(exc);self.changed.emit();return False
        self._data=candidate;self._message='Leitura do sensor ajustada; revise as linhas e bordas na prévia.'
        self.changed.emit();return True

    @Slot(result=bool)
    def apply(self):
        self.validateContext()
        if not self.ready:return False
        data=copy.deepcopy(self._data);context=self._context;cid=self._cid
        self._pid=''
        ok=self.timeline._execute(MotionAnalysisCommand(clip_id=cid,trajectory=data,context=context))
        self._data={};self._context=None
        self._message='Estabilização aplicada. Revise as bordas na prévia.' if ok else 'Aplicação recusada; analise novamente.'
        self.changed.emit();return ok

    @Slot(result=bool)
    def loadApplied(self):
        self.cancel()
        try:
            pid=self.timeline._project_id;cid=self.timeline.selectedClipId;p=self.suite.get_project(pid)
            clip=next(c for c in p['clips'] if c['clipId']==cid)
            self._data=copy.deepcopy(clip.get('motionStabilization') or {});self._pid=pid;self._cid=cid
            self._context=dict(revision=p['revision'],sequence=p.get('activeSequenceId'),clipId=cid)
            self.changed.emit();return bool(self._data)
        except Exception:return False

    @Slot(result=bool)
    def remove(self):
        self.cancel();self._pid='';self._data={}
        return self.timeline._execute(MotionAnalysisCommand(clip_id=self.timeline.selectedClipId,trajectory={}))
