"""Visible-result thumbnails: one cancellable decoder, bounded in-memory images."""
import base64
import collections
import math
from pathlib import Path
import tempfile
import threading

from PySide6.QtCore import QObject,Signal,Qt
from editor_core.content_index import fingerprint
from engines.media.thumbnails import ensure_thumbnail


class ContentThumbnails(QObject):
    changed=Signal()
    _completed=Signal(object,object)

    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.suite=owner.suite
        self.revision=0;self._epoch=0;self._closed=False;self._event=threading.Event()
        self._condition=threading.Condition();self._pending=collections.OrderedDict()
        self._states=collections.OrderedDict();self._thread=None
        self._completed.connect(self._finish,Qt.ConnectionType.QueuedConnection)

    def _key(self,row):
        return (self._epoch,self.owner.media._project_id,str(row.get('assetId') or ''),str(row.get('id') or ''),str(row.get('start')),str(row.get('end')))

    def _notify(self):self.revision+=1;self.changed.emit()

    def _put(self,key,value):
        self._states[key]=value;self._states.move_to_end(key)
        while len(self._states)>128 or sum(len(v.get('url','')) for v in self._states.values())>16*1024*1024:
            self._states.popitem(last=False)

    def invalidate(self):
        with self._condition:
            self._event.set();self._event=threading.Event();self._epoch+=1
            self._pending.clear();self._states.clear();self._condition.notify_all()
        self._notify()

    def snapshot(self,index):
        if not 0<=index<len(self.owner._rows):return {}
        key=self._key(self.owner._rows[index]);value=self._states.get(key)
        if value is None:return dict(state='idle',url='')
        self._states.move_to_end(key)
        return {k:v for k,v in value.items() if k in ('state','url','seconds','message')}

    def _capture(self,row):
        pid=self.owner.media._project_id;aid=str(row['assetId'])
        fresh=self.suite.content_row(pid,aid,row['id'])
        if not fresh:raise ValueError('O registro ou a mídia mudou. Refaça a busca.')
        seconds=float(row.get('start') or 0);end=float(row.get('end') or seconds)
        if not math.isfinite(seconds) or not math.isfinite(end) or seconds<0 or end<seconds or seconds<float(fresh['start'])-1e-8 or end>float(fresh['end'])+1e-8:
            raise ValueError('O intervalo da busca mudou.')
        with self.suite.lock:
            project=self.suite._load_project(pid);asset=self.suite._asset(project,aid)
            if asset.get('kind') not in ('video','image'):return None
            if asset.get('kind')=='video' and seconds>=float(asset.get('duration') or 0):raise ValueError('Quadro fora da duração da mídia.')
            source=self.suite._asset_local_path(project,aid)
            return dict(source=source,identity=fingerprint(source,asset),seconds=seconds,still=asset.get('kind')=='image')

    def request(self,index):
        if self._closed or not 0<=index<len(self.owner._rows):return False
        row=dict(self.owner._rows[index]);key=self._key(row)
        if key in self._states:
            value=self._states[key]
            if value['state']=='ready':
                try:
                    if self._capture(row)!=value.get('captured'):raise ValueError('A mídia mudou. Refaça a busca.')
                except Exception as exc:
                    self._put(key,dict(state='error',url='',message=str(exc)[:200]));self._notify();return False
            return value['state'] not in ('error','unavailable')
        try:captured=self._capture(row)
        except Exception as exc:
            self._put(key,dict(state='error',url='',message=str(exc)[:200]));self._notify();return False
        if captured is None:
            self._put(key,dict(state='unavailable',url=''));self._notify();return False
        self._put(key,dict(state='loading',url='',seconds=captured['seconds']))
        request=dict(key=key,row=row,captured=captured,event=self._event)
        with self._condition:
            if len(self._pending)>=32:
                old,_=self._pending.popitem(last=False);self._states.pop(old,None)
            self._pending[key]=request
            if self._thread is None:
                self._thread=threading.Thread(target=self._work,name='PVS search thumbnails',daemon=True);self._thread.start()
            self._condition.notify_all()
        self._notify();return True

    def _work(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda:self._closed or bool(self._pending))
                if self._closed:return
                _,request=self._pending.popitem(last=False)
            value=dict(state='error',url='',message='Miniatura indisponível.')
            try:
                c=request['captured'];root=(self.suite.runtime_root/'content-thumbnails').resolve();root.mkdir(parents=True,exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='pvs-search-',dir=root) as folder:
                    work=Path(folder).resolve();assert work.is_relative_to(root)
                    path=ensure_thumbnail(self.suite.ffmpeg,c['source'],work/'frame.jpg',width=160,height=96,seconds=c['seconds'],still_image=c['still'],timeout=15,cancel_event=request['event'])
                    if path is None:raise ValueError('Não foi possível decodificar este quadro.')
                    data=path.read_bytes()
                    if len(data)>256*1024:raise ValueError('Miniatura excedeu o limite de tamanho.')
                    value=dict(state='ready',url='data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii'),seconds=c['seconds'])
            except Exception as exc:value['message']=str(exc)[:200]
            try:self._completed.emit(request,value)
            except RuntimeError:return

    def _finish(self,request,value):
        key=request['key']
        if self._closed or request['event'].is_set() or key[0]!=self._epoch or key[1]!=self.owner.media._project_id:return
        try:
            fresh=self._capture(request['row'])
            if fresh!=request['captured']:raise ValueError('A mídia mudou durante a miniatura.')
        except Exception as exc:value=dict(state='error',url='',message=str(exc)[:200])
        if value['state']=='ready':value['captured']=request['captured']
        self._put(key,value)
        self._notify()

    def shutdown(self):
        self._closed=True;self.invalidate()
        if self._thread is not None:self._thread.join(timeout=2)
