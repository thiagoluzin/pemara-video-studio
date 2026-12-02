"""Content search UI bridge. Expensive indexing stays in a local worker."""
import threading

from PySide6.QtCore import QObject,Property,QTimer,Signal,Slot,Qt


class ContentSearchController(QObject):
    _searchFinished=Signal(object,object,str)
    changed=Signal()
    thumbnailChanged=Signal()
    openRequested=Signal('QVariantMap')

    def __init__(self,media):
        super().__init__(media);self.media=media;self.suite=media._suite
        self._rows=[];self._job='';self._status='idle';self._message='';self._progress=0;self._query='';self._kind='all';self._limit=100;self._semantic=False
        self._index_status={'state':'empty','totalAssets':0,'indexedAssets':0,'staleAssets':0,'pendingAssets':0,'unindexedAssets':0,'missingAssets':0,'totalRows':0,'modalities':[],'summary':'Nenhuma mídia no projeto.','assets':[]}
        self._owned=set();self._timer=QTimer(self);self._timer.setInterval(300);self._timer.timeout.connect(self.poll)
        self._generation=0;self._searching=False;self._worker_active=False
        self._pending_search=None;self._closed=False
        from .content_thumbnail_controller import ContentThumbnails
        self._thumbnails=ContentThumbnails(self);self._thumbnails.changed.connect(self.thumbnailChanged)
        self._searchFinished.connect(self._finish_search, Qt.ConnectionType.QueuedConnection)
        media.projectChanged.connect(self.contextChanged)

    @Property('QVariantList',notify=changed)
    def results(self):return self._rows

    @Property(int,notify=thumbnailChanged)
    def thumbnailRevision(self):return self._thumbnails.revision

    @Slot(int,result='QVariantMap')
    def thumbnailForResult(self,index):return self._thumbnails.snapshot(index)

    @Slot(int,result=bool)
    def requestThumbnail(self,index):return self._thumbnails.request(index)

    @Property(str,notify=changed)
    def status(self):return self._status

    @Property(str,notify=changed)
    def message(self):return self._message

    @Property(int,notify=changed)
    def progress(self):return self._progress

    @Property(bool,notify=changed)
    def busy(self):return self._status in ('queued','running','paused','canceling')

    @Property(str,notify=changed)
    def query(self):return self._query

    @Property(str,notify=changed)
    def kind(self):return self._kind

    @Property('QVariantMap',notify=changed)
    def indexStatus(self):return self._index_status

    @Property(str,notify=changed)
    def indexSummary(self):return self._index_status.get('summary','')

    @Slot()
    def refreshStatus(self):
        self._refresh_index_status()
        self.changed.emit()

    def _refresh_index_status(self):
        pid=getattr(self.media,'_project_id','')
        fn=getattr(self.suite,'content_index_status',None)
        if self._closed or not pid or not callable(fn):
            self._index_status={'state':'empty','totalAssets':0,'indexedAssets':0,'staleAssets':0,'pendingAssets':0,'unindexedAssets':0,'missingAssets':0,'totalRows':0,'modalities':[],'summary':'Nenhuma mídia no projeto.','assets':[]}
            return
        try:
            self._index_status=fn(pid)
        except Exception:
            pass

    @Property(str,notify=changed)
    def emptyState(self):
        """Estado proprio da consulta vazia e da consulta sem resultado."""
        if self._rows:return ''
        if self._query.strip():return 'Nenhum resultado para esta consulta.'
        if self._kind!='all':return 'Nada indexado nesta modalidade.'
        return 'Nada indexado ainda. Use "Indexar / retomar" para analisar a biblioteca.'

    def contextChanged(self):
        self._invalidate_search()
        self._job='';self._status='idle';self._message='';self._rows=[];self._timer.stop()
        for job in self.suite.list_jobs(self.media._project_id):
            if job['kind']=='content-index' and job['status'] in ('queued','running','paused','canceling'):
                self._job=job['jobId'];self._timer.start();break
        self._refresh_index_status()
        self.changed.emit()

    @Slot('QVariantList','QVariantMap',bool,result=bool)
    def startIndex(self,asset_ids,options,rebuild=False):
        if not self.media._project_id:return False
        try:
            job=self.suite.start_content_index(self.media._project_id,asset_ids,options,rebuild)
            self._job=job['jobId'];self._owned.add(self._job);self._timer.start();self.poll();return True
        except Exception as exc:self._message=str(exc)[:1000];self.changed.emit();return False

    @Slot(bool)
    def pause(self,value):
        try:self.suite.pause_content_index(self._job,value)
        except Exception as exc:self._message=str(exc);self.changed.emit()

    @Slot()
    def cancel(self):
        if self._job:self.suite.cancel_job(self._job);self.poll()

    @Slot()
    def poll(self):
        if not self._job:return
        try:
            job=self.suite.get_job(self._job);self._status=job['status'];self._progress=job['progress']
            self._message=(job.get('error') or {}).get('message') or job['message']
            if self._status in ('completed','failed','canceled','interrupted'):
                self._timer.stop();self._run_search()
            self._refresh_index_status()
        except Exception as exc:self._status='failed';self._message=str(exc);self._timer.stop()
        self.changed.emit()

    @Slot(str,str,result=bool)
    def search(self,query,kind='all'):
        self._query=str(query);self._kind=str(kind);self._limit=100;self._semantic=False
        return self._run_search()

    @Slot(str,str,bool,result=bool)
    def searchSemantic(self,query,kind,semantic):
        """Busca com parafrases: a literal continua, a semantica complementa."""
        self._query=str(query);self._kind=str(kind);self._limit=100
        self._semantic=bool(semantic)
        return self._run_search()

    @Slot(result=bool)
    def more(self):
        """Mostra mais linhas: um projeto pode ter mais cenas que a listagem."""
        self._limit+=500
        return self._run_search()

    @Property(int,notify=changed)
    def limit(self):return self._limit

    @Property(bool,notify=changed)
    def semantic(self):return self._semantic

    @Property(bool,notify=changed)
    def searching(self):return self._searching

    def _invalidate_search(self):
        self._generation+=1
        self._pending_search=None
        self._searching=False
        self._thumbnails.invalidate()

    @Slot()
    def cancelSearch(self):
        # A chamada HTTP em curso é limitada por timeout; seu retorno é descartado.
        self._invalidate_search()
        self.changed.emit()

    def _run_search(self):
        self._invalidate_search()
        self._refresh_index_status()
        pid=self.media._project_id
        if self._closed or not pid:self._rows=[];self.changed.emit();return False
        try:
            revision=self.suite.get_project(pid).get('revision')
            self._rows=self.suite.content_search(pid,self._query,self._kind,self._limit,False)
            self._message=''
        except Exception as exc:self._rows=[];self._message=str(exc);self.changed.emit();return False
        if self._semantic and self._query.strip():
            self._searching=True
            self._message='Resultados literais disponíveis. Consultando o modelo local…'
            self._pending_search=(self._generation,pid,revision,self._query,self._kind,self._limit)
            self._launch_search()
        self.changed.emit();return True

    def _launch_search(self):
        # Um único worker; durante a espera, apenas a consulta mais recente fica na fila.
        if self._worker_active or self._pending_search is None or self._closed:return
        request=self._pending_search;self._pending_search=None;self._worker_active=True
        suite=self.suite
        def work():
            _,pid,_,query,kind,limit=request
            rows=[];error=''
            try:
                rows=suite.content_search(pid,query,kind,limit,True)
                if getattr(suite,'_semantic_error',''):
                    error='Busca por significado indisponível. Resultados literais mantidos.'
            except Exception as exc:error=str(exc)[:1000]
            try:self._searchFinished.emit(request,rows,error)
            except RuntimeError:pass  # QObject já destruído durante encerramento.
        threading.Thread(target=work,name='pvs-semantic-search',daemon=True).start()

    @Slot(object,object,str)
    def _finish_search(self,request,rows,error):
        self._worker_active=False
        generation,pid,revision,_,_,_=request
        if not self._closed and generation==self._generation and pid==self.media._project_id:
            self._searching=False
            try:
                if self.suite.get_project(pid).get('revision')!=revision:
                    self._message='O projeto mudou. Refaça a busca.'
                elif error:self._message=error
                else:self._rows=rows;self._message=''
            except Exception as exc:self._message=str(exc)[:1000]
            self.changed.emit()
        self._launch_search()

    @Slot(str,float,result=bool)
    def similar(self,asset_id,seconds):
        self._invalidate_search()
        try:self._rows=self.suite.similar_content(self.media._project_id,asset_id,seconds)
        except Exception as exc:self._message=str(exc);self.changed.emit();return False
        self.changed.emit();return True

    @Slot(int,str,result=bool)
    def correctSpeaker(self,index,label):
        try:
            row=self._rows[index]
            self.suite.correct_content_speaker(self.media._project_id,row['assetId'],row['id'],label)
            self._run_search();return True
        except Exception as exc:self._message=str(exc);self.changed.emit();return False

    @Slot(int,result=bool)
    def openResult(self,index):
        try:
            row=self._rows[index]
            fresh=self.suite.content_row(self.media._project_id,row['assetId'],row['id'])
            if not fresh:
                raise ValueError('A mídia mudou ou foi removida. Refaça a busca.')
            # Abre o trecho como a busca o devolveu (palavra ajustada quando
            # a consulta casa dentro de uma fala), depois de confirmar que o
            # registro continua no indice valido da midia.
            self.openRequested.emit({**row,'projectId':self.media._project_id});return True
        except Exception as exc:self._message=str(exc);self.changed.emit();return False

    @Slot(result=int)
    def cleanOrphans(self):
        try:count=self.suite.clean_content_orphans(self.media._project_id)
        except Exception as exc:self._message=str(exc);self.changed.emit();return 0
        self._refresh_index_status()
        self._message=f'{count} registro(s) órfão(s) removido(s). Mídias preservadas.';self.changed.emit();return count

    def shutdown(self):
        self._closed=True
        self._invalidate_search()
        self._timer.stop()
        self._thumbnails.shutdown()
        for jid in self._owned:
            try:self.suite.cancel_job(jid)
            except Exception:pass

