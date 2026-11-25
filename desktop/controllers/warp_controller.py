"""Draft mesh edits with one explicit, context-checked history commit."""
import copy
from PySide6.QtCore import QObject,Property,Signal,Slot
from editor_core.mesh_warp import identity,normalize
from editor_core.edit_commands import SetClipFieldsCommand


class WarpController(QObject):
    changed=Signal()

    def __init__(self,timeline):
        super().__init__(timeline);self.timeline=timeline;self.suite=timeline._suite
        self._data={};self._context=None;self._message='';self._committing=False
        timeline.selectionChanged.connect(self.validateContext);timeline.timelineChanged.connect(self.validateContext)

    @Property(bool,notify=changed)
    def ready(self):return bool(self._data and self._context)

    @Property('QVariantList',notify=changed)
    def points(self):return copy.deepcopy(self._data.get('points',[]))

    @Property(bool,notify=changed)
    def enabled(self):return self._data.get('enabled',True)

    @Property(str,notify=changed)
    def message(self):return self._message

    def _current(self):
        pid=self.timeline._project_id;cid=self.timeline.selectedClipId
        p=self.suite.get_project(pid);clip=next((c for c in p['clips'] if c['clipId']==cid),None)
        if not clip or clip.get('track') not in ('video','overlay'):raise ValueError('Selecione vídeo ou sobreposição para deformar.')
        track=next((t for t in p['tracks'] if t['trackId']==clip.get('trackId')), {})
        if clip.get('locked') or track.get('locked'):raise ValueError('Destrave o clipe e a faixa antes de deformar.')
        source=None
        if clip.get('assetId'):
            path=self.suite._asset_local_path(p,clip['assetId'])
            try:stat=path.stat();source=(str(path),stat.st_size,stat.st_mtime_ns)
            except OSError:source=(str(path),None,None)
        return p,clip,dict(projectId=pid,clipId=cid,revision=p['revision'],sequence=p.get('activeSequenceId'),
                          clip=copy.deepcopy(clip),geometry=[p['settings']['width'],p['settings']['height']],source=source)

    def _matches(self,current):
        if not self._context:return False
        if self._context['clip'].get('sequenceId'):return current==self._context
        # Cache/export/library metadata may advance the project revision while
        # a mesh is being drafted. The actual target/source/frame must match.
        return {k:v for k,v in current.items() if k!='revision'}=={k:v for k,v in self._context.items() if k!='revision'}

    @Slot()
    def validateContext(self):
        if self._committing:return
        if self._context:
            try:valid=self._matches(self._current()[2])
            except Exception:valid=False
            if not valid:
                self._data={};self._context=None;self._message='O contexto mudou. Abra novamente a malha.'
        self.changed.emit()

    @Slot(result=bool)
    def begin(self):
        try:
            _,clip,context=self._current();self._data=normalize(clip.get('warp')) or identity();self._context=context
            self._message='Ajuste os nove pontos e aplique para comparar no Programa.';self.changed.emit();return True
        except Exception as exc:self._data={};self._context=None;self._message=str(exc);self.changed.emit();return False

    @Slot(int,float,float,result=bool)
    def setPoint(self,index,x,y):
        self.validateContext()
        if not self.ready or not 0<=index<9:return False
        candidate=copy.deepcopy(self._data);candidate['points'][index]=dict(x=x,y=y)
        try:self._data=normalize(candidate)
        except ValueError as exc:self._message=str(exc);self.changed.emit();return False
        self._message='Malha pronta para aplicar.';self.changed.emit();return True

    @Slot(bool)
    def setEnabled(self,enabled):
        self.validateContext()
        if self.ready:self._data=dict(self._data,enabled=enabled);self.changed.emit()

    @Slot()
    def reset(self):
        self.validateContext()
        if self.ready:self._data=identity();self._message='Malha redefinida; aplique para salvar.';self.changed.emit()

    @Slot(result=bool)
    def apply(self):
        with self.suite.lock:
            self.validateContext()
            if not self.ready:return False
            self._committing=True
            try:ok=self.timeline._execute(SetClipFieldsCommand(clip_id=self._context['clipId'],fields=dict(warp=normalize(self._data)),label='Deformar malha Warp'))
            finally:self._committing=False
        self._data={};self._context=None;self._message='Malha aplicada.' if ok else 'Aplicação recusada; abra a malha novamente.'
        self.changed.emit();return ok

    @Slot(result=bool)
    def remove(self):
        with self.suite.lock:
            try:_,clip,_=self._current()
            except Exception as exc:self._message=str(exc);self.changed.emit();return False
            self._committing=True
            try:ok=self.timeline._execute(SetClipFieldsCommand(clip_id=clip['clipId'],fields=dict(clearWarp=True),label='Remover malha Warp'))
            finally:self._committing=False
        self._data={};self._context=None;self._message='Malha removida.' if ok else 'Remoção recusada.';self.changed.emit();return ok
