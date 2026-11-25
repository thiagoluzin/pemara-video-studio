"""Measured mask draft with explicit source-time corrections and one commit."""
import copy
from PySide6.QtCore import QObject,Property,Signal,Slot,QTimer
from editor_core.mask_tracking import normalize,create
from editor_core.edit_commands import MaskTrackingCommand


class MaskTrackingController(QObject):
    changed=Signal()

    def __init__(self,timeline):
        super().__init__(timeline);self.timeline=timeline;self.suite=timeline._suite
        self._pid='';self._cid='';self._jid='';self._context=None;self._data={};self._message='';self._progress=0
        self._timer=QTimer(self);self._timer.setInterval(150);self._timer.timeout.connect(self.poll)
        timeline.selectionChanged.connect(self.validateContext);timeline.timelineChanged.connect(self.validateContext)

    @Property(bool,notify=changed)
    def busy(self):return bool(self._jid)

    @Property(bool,notify=changed)
    def ready(self):return bool(self._data and self._context and not self._jid)

    @Property(str,notify=changed)
    def message(self):return self._message

    @Property(int,notify=changed)
    def progress(self):return self._progress

    @Property('QVariantMap',notify=changed)
    def state(self):
        if not self._data:return {}
        motion=self._data['trajectory']
        return dict(mask=copy.deepcopy(self._data['mask']),corrections=copy.deepcopy(self._data['corrections']),enabled=self._data['enabled'],
                    begin=motion['points'][0]['t'],end=motion['points'][-1]['t'],frames=len(motion['points']),confidence=motion.get('confidence',0),reference=motion['geometry'],
                    anchorTime=motion.get('anchorTime',motion['points'][0]['t']),directions=motion.get('trackingDirections','forward'))

    @Slot()
    def cancel(self):
        self._timer.stop()
        if self._jid:
            try:self.suite.cancel_job(self._jid)
            except Exception:pass
        self._jid='';self.changed.emit()

    @Slot()
    def validateContext(self):
        if not self._pid:return
        try:
            p=self.suite.get_project(self._pid)
            valid=(self.timeline._project_id==self._pid and self.timeline.selectedClipId==self._cid
                   and (self._context is None or p['revision']==self._context['revision'])
                   and (self._context is None or p.get('activeSequenceId')==self._context['sequence']))
        except Exception:valid=False
        if not valid:
            self.cancel();self._pid='';self._context=None;self._data={};self._message='O contexto mudou; carregue ou analise a máscara novamente.';self.changed.emit()

    @Slot(float,float,float,float,result=bool)
    def analyze(self,x,y,w,h):
        return self._analyze(x,y,w,h)

    @Slot(float,float,float,float,result=bool)
    def analyzeFromPlayhead(self,x,y,w,h):
        try:
            from editor_core.mask_tracking import playhead_source_time
            _,clip,_,_=self.suite._reframe_context(self.timeline._project_id,self.timeline.selectedClipId)
            anchor=playhead_source_time(clip,self.timeline.playhead)
        except Exception as exc:self._message=str(exc);self.changed.emit();return False
        return self._analyze(x,y,w,h,anchor=anchor)

    def _analyze(self,x,y,w,h,anchor=None):
        self.cancel();self._data={};self._pid=self.timeline._project_id;self._cid=self.timeline.selectedClipId
        try:
            p=self.suite.get_project(self._pid);self._context=dict(revision=p['revision'],sequence=p.get('activeSequenceId'),clipId=self._cid)
            job=self.suite.start_motion_analysis(self._pid,self._cid,[x,y,w,h],**({'anchor':anchor} if anchor is not None else {}));self._jid=job['jobId'];self._progress=0
            self._message='Seguindo o alvo em CPU; a edição continua disponível.';self._timer.start();self.changed.emit();return True
        except Exception as exc:self._context=None;self._message=str(exc);self.changed.emit();return False

    @Slot()
    def poll(self):
        self.validateContext()
        if not self._jid:return
        try:
            job=self.suite.get_job(self._jid);self._message=job['message'];self._progress=job['progress']
            if job['status'] in ('completed','failed','canceled','interrupted'):
                self._timer.stop();self._jid=''
                if job['status']=='completed':
                    self._data=create(job['result']['trajectory']);self._context=job['result']['context'];self._message='Movimento pronto. Ajuste a forma/correções e aplique.'
        except Exception as exc:self._message=str(exc);self._timer.stop();self._jid=''
        self.changed.emit()

    @Slot(str,'QVariant',result=bool)
    def setMask(self,key,value):
        if not self.ready:return False
        try:
            if key not in ('x','y','w','h','opacity','roundness','feather','expansion','shape','invert','points'):raise ValueError('Parâmetro de máscara inválido.')
            candidate=copy.deepcopy(self._data)
            if key=='points':
                value=[[float(n.strip())/100 for n in pair.split(',')] for pair in str(value).split(';') if pair.strip()]
            if key=='shape' and value in ('pen','freehand') and len(candidate['mask'].get('points') or [])<3:
                m=candidate['mask'];candidate['mask']['points']=[[m['x'],m['y']],[m['x']+m['w'],m['y']],[m['x']+m['w']/2,m['y']+m['h']]]
            candidate['mask'][key]=value;self._data=normalize(candidate);self.changed.emit();return True
        except Exception as exc:self._message=str(exc);self.changed.emit();return False

    @Slot(bool,result=bool)
    def setEnabled(self,value):
        if not self.ready:return False
        self._data['enabled']=bool(value);self.changed.emit();return True

    @Slot(float,float,float,result=bool)
    def correct(self,source_time,dx,dy):
        if not self.ready:return False
        try:
            data=copy.deepcopy(self._data);points=[p for p in data['corrections'] if abs(p['t']-source_time)>1e-8]
            points.append(dict(t=source_time,dx=dx,dy=dy));data['corrections']=sorted(points,key=lambda p:p['t']);self._data=normalize(data);self.changed.emit();return True
        except Exception as exc:self._message=str(exc);self.changed.emit();return False

    @Slot(float,result=bool)
    def removeCorrection(self,source_time):
        if not self.ready:return False
        self._data['corrections']=[p for p in self._data['corrections'] if abs(p['t']-source_time)>1e-8];self.changed.emit();return True

    @Slot(result=bool)
    def loadApplied(self):
        self.cancel()
        try:
            pid=self.timeline._project_id;cid=self.timeline.selectedClipId;p,c,_,_=self.suite._reframe_context(pid,cid)
            self._data=normalize(c.get('maskTracking'));self._pid=pid;self._cid=cid;self._context=dict(revision=p['revision'],sequence=p.get('activeSequenceId'),clipId=cid)
            self._message='Máscara carregada para revisar.' if self._data else 'Este clipe não tem máscara rastreada.';self.changed.emit();return bool(self._data)
        except Exception as exc:self._data={};self._message=str(exc);self.changed.emit();return False

    @Slot(result=bool)
    def apply(self):
        self.validateContext()
        if not self.ready:return False
        cid=self._cid;context=self._context;data=copy.deepcopy(self._data);self._pid=''
        ok=self.timeline._execute(MaskTrackingCommand(clip_id=cid,tracking=data,context=context))
        self._data={};self._context=None;self._message='Máscara aplicada; revise o alvo na prévia.' if ok else 'Aplicação recusada; carregue ou analise novamente.';self.changed.emit();return ok

    @Slot(result=bool)
    def remove(self):
        self.cancel();self._pid='';self._context=None;self._data={}
        return self.timeline._execute(MaskTrackingCommand(clip_id=self.timeline.selectedClipId,tracking={},label='Remover máscara rastreada'))
