"""One owned, cancellable preview/proxy task with explicit retry and Qt delivery."""
import threading
from copy import deepcopy
from PySide6.QtCore import QObject,Property,Signal,Slot,Qt


class MediaTasksController(QObject):
    changed=Signal()
    _event=Signal(object)

    def __init__(self,media):
        super().__init__(media)
        self.media=media;self._cancel=None;self._thread=None;self._context=None
        self._closed=False;self._status='idle';self._progress=0;self._message='';self._generation=0
        self._event.connect(self._receive,Qt.QueuedConnection)
        media.projectChanged.connect(self.changed)

    @Property(bool,notify=changed)
    def active(self):return self._cancel is not None
    @Property(int,notify=changed)
    def progress(self):return self._progress
    @Property(str,notify=changed)
    def status(self):return self._status
    @Property(str,notify=changed)
    def message(self):return self._message
    @Property(bool,notify=changed)
    def canRetry(self):return bool(not self.active and not self._closed and self._context and self._context['pid']==self.media.projectId and self._status in ('failed','canceled'))

    @Slot(str,str,result=bool)
    def startProxy(self,asset_id,preset):
        ok=self._start('proxy',[asset_id],preset)
        if not ok:self.media.errorOccurred.emit('Abra um projeto e aguarde o processamento ou a religação em andamento.')
        return ok
    @Slot(str,result=bool)
    def startPreviews(self,asset_id):
        ok=self._start('previews',[asset_id],'')
        if not ok:self.media.errorOccurred.emit('Abra um projeto e aguarde o processamento ou a importação em andamento.')
        return ok

    def startBatch(self,ids):return self._start('previews',ids,'')

    def _start(self,kind,ids,preset):
        m=self.media;pid=m.projectId
        if self._closed or self.active or not pid or m._relink.busy or m._active_import_cancel is not None:
            return False
        self._generation+=1;token=self._generation;cancel=threading.Event()
        self._context={'pid':pid,'kind':kind,'ids':list(ids),'preset':preset}
        context=deepcopy(self._context);self._cancel=cancel
        self._status='running';self._message='Preparando processamento…';self._progress=0
        with m._backfill_guard:
            m._backfill_attempted.update((pid,aid) for aid in ids)
            if kind=='previews':m._backfill_pending.add(pid)
        self.changed.emit()
        if kind=='proxy':m.proxyStarted.emit()
        self._thread=threading.Thread(target=self._work,args=(token,context,cancel),name='pvs-media-task',daemon=True)
        self._thread.start();return True

    def _work(self,token,context,cancel):
        from engines.media.process import check_cancelled
        try:
            pid=context['pid'];ids=context['ids'];kind=context['kind']
            rows={a['assetId']:a for a in self.media._suite.get_project(pid)['assets']}
            failures=[]
            for index,aid in enumerate(ids):
                check_cancelled(cancel);asset=rows[aid]
                def progress(pct,phase,asset=asset,index=index,aid=aid):
                    if kind=='proxy' and phase=='proxy':fraction=.9*pct/100
                    else:
                        thumb=asset.get('kind') in ('video','image');wave=bool(asset.get('hasAudio'))
                        count=max(1,int(thumb)+int(wave))
                        fraction=((int(thumb) if phase=='waveform' else 0)+pct/100)/count
                        if kind=='proxy':fraction=.9+.1*fraction
                    value=min(99,int((index+fraction)/max(1,len(ids))*100))
                    label={'thumbnail':'Miniatura','waveform':'Forma de onda','proxy':'Proxy'}.get(phase,phase)
                    self._event.emit((token,'progress',(value,f"{label}: {asset.get('name',aid)}")))
                try:
                    if kind=='proxy':self.media._suite.create_proxy(pid,aid,context['preset'],cancel_event=cancel,
                        progress_callback=lambda pct,report=progress:report(pct,'proxy'))
                    self.media._suite.ensure_asset_previews(pid,aid,cancel_event=cancel,progress_callback=progress)
                except Exception as exc:
                    if cancel.is_set() or getattr(exc,'code','')=='MEDIA_TASK_CANCELLED':raise
                    failures.append((aid,f"Processamento [{getattr(exc,'code','ERRO')}]: {exc}"[:300]))
            check_cancelled(cancel)
            if failures:
                context['ids']=[aid for aid,_ in failures];status='failed'
                message=failures[0][1] if len(failures)==1 else f'{len(failures)} arquivos falharam. '+failures[0][1]
            else:status='completed';message='Processamento concluído.'
        except Exception as exc:
            status='canceled' if cancel.is_set() or getattr(exc,'code','')=='MEDIA_TASK_CANCELLED' else 'failed'
            message='Processamento cancelado; etapas concluídas foram mantidas.' if status=='canceled' else f"Processamento [{getattr(exc,'code','ERRO')}]: {exc}"[:300]
        try:self._event.emit((token,'done',(status,message,context)))
        except RuntimeError:pass

    @Slot(object)
    def _receive(self,payload):
        token,kind,data=payload
        if self._closed or token!=self._generation:return
        if kind=='progress':
            if self._cancel is None or self._status=='canceling':return
            self._progress=max(self._progress,data[0]);self._message=data[1];self.changed.emit();return
        status,message,context=data;self._context=deepcopy(context);self._cancel=None;self._status=status;self._message=message
        if status=='completed':self._progress=100
        with self.media._backfill_guard:self.media._backfill_pending.discard(context['pid'])
        self.changed.emit()
        if status=='failed':self.media.errorOccurred.emit(message)
        if context['kind']=='proxy':self.media.proxyFinished.emit(status=='completed')
        if context['pid']==self.media.projectId:self.media.previewCachesRestored.emit()
        else:self.media.refresh()

    @Slot(result=bool)
    def cancel(self):
        if self._cancel is None or self._cancel.is_set():return False
        self._cancel.set();self._status='canceling';self._message='Cancelando processamento…';self.changed.emit();return True

    @Slot(result=bool)
    def retry(self):
        if not self.canRetry:return False
        c=self._context;return self._start(c['kind'],c['ids'],c['preset'])

    @Slot()
    def shutdown(self):
        if self._closed:return
        self._closed=True;self.cancel()
        if self._thread is not None and self._thread is not threading.current_thread():self._thread.join(timeout=3)
        if self._thread is None or not self._thread.is_alive():
            self._cancel=None
            if self._context:
                with self.media._backfill_guard:self.media._backfill_pending.discard(self._context['pid'])
