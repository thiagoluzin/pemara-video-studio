"""Prepare frozen-frame queries off the GUI thread, commit on its owner thread."""
import copy
import threading

from PySide6.QtCore import QCoreApplication, QObject, Property, Signal, Slot

from editor_core.frozen_slip import prepare_frozen_slip


class SlipAdmissionController(QObject):
    changed = Signal()
    finished = Signal(str,bool)
    _prepared = Signal(object)

    def __init__(self,timeline):
        super().__init__(timeline)
        self.timeline=timeline
        self._active=None
        self._thread=None
        self._cancelled=threading.Event()
        self._closed=False
        self._prepared.connect(self._finish)
        self.destroyed.connect(self._cancelled.set)
        app=QCoreApplication.instance()
        if app:app.aboutToQuit.connect(self.shutdown)
        timeline.selectionChanged.connect(self._validate)
        timeline.timelineChanged.connect(self._validate)
        timeline.sequenceContextChanging.connect(self._cancel_current)

    @Property(bool,notify=changed)
    def busy(self):return self._active is not None

    @Slot()
    def _cancel_current(self):
        if self._active:self._cancelled.set()

    @Slot()
    def _validate(self):
        if not self._active:return
        try:
            valid=(self.timeline._slip_context==self._active['captured']
                and self.timeline._current_slip_context()==self._active['captured']['context'])
        except Exception:valid=False
        if not valid:self._cancelled.set()

    def cancel(self,token):
        if self._active and self._active['token']==token:self._cancelled.set()

    @Slot()
    def shutdown(self):
        self._closed=True
        self._cancelled.set()
        if self._thread and self._thread.is_alive():self._thread.join(timeout=16)

    @Slot(float,str,str,result=bool)
    def request(self,delta,target,token):
        if self._closed or self.busy:return False
        request=self.timeline._slip_request(delta,target,token)
        if not request or not token:return False
        delta,target,_,view_context=request
        suite=self.timeline._suite
        try:
            with suite.lock:
                project=copy.deepcopy(suite._load_project(self.timeline.projectId))
                member=target
                if view_context:
                    from editor_core.composition_views import editable_composition_view
                    member=editable_composition_view(suite,project,view_context['group_id'],
                        view_context['view_id'],view_context['context_token']).member_id
                clip=next(c for c in project['clips'] if c['clipId']==member)
                asset=next((a for a in project['assets'] if a['assetId']==clip.get('assetId')), {})
                frozen=clip.get('freeze') and asset.get('kind')=='video' and not clip.get('sequenceId')
            if not frozen:
                ok=self.timeline.slipSelected(delta,target,token)
                self.finished.emit(token,ok)
                return ok
        except Exception as exc:
            self.timeline.errorOccurred.emit(str(exc)[:300]);return False
        self._cancelled.clear()
        active=dict(delta=delta,target=target,token=token,captured=copy.deepcopy(self.timeline._slip_context))
        self._active=active
        self.changed.emit()
        cancelled=self._cancelled
        def work():
            admission=None;error=''
            try:admission=prepare_frozen_slip(suite,project,clip,delta,cancelled)
            except Exception as exc:error=str(exc)[:300]
            try:self._prepared.emit(dict(active=active,admission=admission,error=error))
            except RuntimeError:pass
        self._thread=threading.Thread(target=work,name='frozen-slip-probe',daemon=True)
        self._thread.start()
        return True

    @Slot(object)
    def _finish(self,result):
        if self._active is not result['active']:return
        active=self._active
        self._validate()
        valid=not self._closed and not self._cancelled.is_set()
        self._active=None
        self.changed.emit()
        if not valid:
            self.finished.emit(active['token'],False)
            return
        if result['error']:
            self.timeline.errorOccurred.emit(result['error'])
            self.finished.emit(active['token'],False)
            return
        ok=self.timeline.slipSelected(active['delta'],active['target'],active['token'],
            frozen_admission=result['admission'])
        self.finished.emit(active['token'],ok)
