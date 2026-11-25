"""Análise/revisão do enquadramento; jobs não escrevem a timeline."""
from __future__ import annotations
import copy
from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer
from editor_core.edit_commands import AutoReframeCommand


class AutoReframeController(QObject):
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

    @Property('QVariantList', notify=changed)
    def points(self):return self._data.get('points', [])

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

    @Slot(float,float,float,float,str,result=bool)
    def start(self,x,y,w,h,aspect):
        self.cancel();self._data={};self._context=None
        self._pid=self.timeline._project_id;self._cid=self.timeline.selectedClipId
        try:
            p=self.suite.get_project(self._pid)
            self._context={'revision':p['revision'],'sequence':p.get('activeSequenceId'),'clipId':self._cid}
            job=self.suite.start_auto_reframe(self._pid,self._cid,[x,y,w,h],aspect)
            self._jid=job['jobId'];self._busy=True;self._progress=0;self._message='Analisando o alvo…'
            self._timer.start();self.changed.emit();return True
        except Exception as exc:self._message=str(exc);self.changed.emit();return False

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

    @Slot(int,float,float,result=bool)
    def editPoint(self,index,x,y):
        if self._busy or not 0<=index<len(self.points) or not 0<=x<=1 or not 0<=y<=1:return False
        self._data['points'][index].update(x=float(x),y=float(y));self.changed.emit();return True

    @Slot(result=bool)
    def apply(self):
        self.validateContext()
        if not self.ready:return False
        data=copy.deepcopy(self._data);context=self._context;pid=self._pid;cid=self._cid
        self._pid=''  # A própria aplicação muda a revisão; não cancelar o comando.
        ok=self.timeline._execute(AutoReframeCommand(clip_id=cid,trajectory=data,context=context))
        self._data={};self._context=None;self._pid=pid if not ok else ''
        self._message='Enquadramento aplicado; keyframes continuam editáveis.' if ok else 'Aplicação recusada. Refaça a análise.'
        self.changed.emit();return ok

    @Slot(result=bool)
    def loadApplied(self):
        self.cancel()
        try:
            pid=self.timeline._project_id;cid=self.timeline.selectedClipId
            p=self.suite.get_project(pid);clip=next(c for c in p['clips'] if c['clipId']==cid)
            self._data=copy.deepcopy(clip.get('autoReframe') or {})
            self._pid=pid;self._cid=cid
            self._context={'revision':p['revision'],'sequence':p.get('activeSequenceId'),'clipId':cid}
            self.changed.emit();return bool(self._data)
        except Exception:return False

    @Slot(result=bool)
    def remove(self):
        self.cancel();self._pid='';self._data={}
        return self.timeline._execute(AutoReframeCommand(clip_id=self.timeline.selectedClipId,trajectory={}))
