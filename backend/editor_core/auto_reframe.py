"""Enquadramento por alvo: análise local limitada e trajetória em tempo da fonte."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import threading
import time

from .common import _atomic_json, _read_json
from .owned_process import TreeProcess

MAX_POINTS = 64
MAX_SECONDS = 600


def normalize(raw):
    if not raw:
        return {}
    if not isinstance(raw, dict) or raw.get('aspect') not in ('9:16', '16:9'):
        raise ValueError('Proporção de Auto Reframe inválida.')
    points = raw.get('points')
    if not isinstance(points, list) or not 1 <= len(points) <= MAX_POINTS:
        raise ValueError('Use de 1 a 64 keyframes de enquadramento.')
    output = []
    for point in points:
        t, x, y = (float(point[k]) for k in ('t', 'x', 'y'))
        if not all(math.isfinite(v) for v in (t, x, y)) or t < 0 or not 0 <= x <= 1 or not 0 <= y <= 1:
            raise ValueError('Keyframe de enquadramento inválido.')
        if output and t <= output[-1]['t']:
            raise ValueError('Tempos de enquadramento devem ser crescentes.')
        output.append({'t': t, 'x': x, 'y': y})
    return {**raw, 'points': output}


def expression(points, axis, offset=0):
    # Tempos absolutos de fonte: o recorte vem antes de trim/reverse/retiming.
    clock = f'(t+{float(offset):.6f})'
    expr = f"{points[-1][axis]:.6f}"
    for a, b in reversed(list(zip(points, points[1:], strict=False))):
        line = f"({a[axis]:.6f}+({b[axis]-a[axis]:.6f})*({clock}-{a['t']:.6f})/{b['t']-a['t']:.6f})"
        expr = f"if(lt({clock},{b['t']:.6f}),{line},{expr})"
    return f"if(lt({clock},{points[0]['t']:.6f}),{points[0][axis]:.6f},{expr})"


def crop_filter(raw, offset=0):
    data = normalize(raw)
    ratio = 9/16 if data['aspect'] == '9:16' else 16/9
    x, y = expression(data['points'], 'x', offset), expression(data['points'], 'y', offset)
    return (f"crop=w='min(iw,ih*{ratio:.9f})':h='min(ih,iw/{ratio:.9f})':"
            f"x='max(0,min(iw-ow,iw*({x})-ow/2))':y='max(0,min(ih-oh,ih*({y})-oh/2))'")


def identity(path):
    path = Path(path)
    stat = path.stat()
    # A assinatura curta preserva projetos copiados sem ler vídeos inteiros na UI.
    with path.open('rb') as source:
        head = source.read(65536)
        source.seek(max(0, stat.st_size-65536))
        tail = source.read(65536)
    return {'path': str(path.resolve()), 'bytes': stat.st_size, 'mtimeNs': stat.st_mtime_ns,
            'signature': hashlib.sha256(head+tail).hexdigest()}


def same_source(saved, current):
    return isinstance(saved, dict) and all(saved.get(k)==current.get(k) for k in ('bytes','mtimeNs','signature'))


class AutoReframeMixin:
    def _reframe_context(self, pid, cid):
        project = self._load_project(pid)
        clip = next((c for c in project['clips'] if c['clipId'] == cid), None)
        if not clip or clip.get('track') != 'video' or clip.get('sequenceId'):
            raise ValueError('Selecione um trecho de vídeo de arquivo na sequência atual.')
        track = next((t for t in project['tracks'] if t['trackId'] == clip.get('trackId')), {})
        if clip.get('locked') or track.get('locked'):
            raise ValueError('Destrave o trecho e a faixa antes de reenquadrar.')
        asset = self._asset(project, clip['assetId'])
        if asset.get('kind') != 'video':
            raise ValueError('Auto Reframe exige vídeo.')
        path = self._asset_local_path(project, asset['assetId'])
        return project, clip, asset, path

    def start_auto_reframe(self, pid, cid, roi, aspect):
        if aspect not in ('9:16', '16:9') or len(roi) != 4:
            raise ValueError('Informe proporção e região do alvo.')
        x, y, w, h = map(float, roi)
        if not all(math.isfinite(v) for v in (x,y,w,h)) or min(x,y)<0 or min(w,h)<.02 or x+w>1 or y+h>1:
            raise ValueError('A região do alvo deve ficar dentro do quadro.')
        with self.lock:
            p, clip, asset, path = self._reframe_context(pid, cid)
            begin = float(clip['sourceStart'])
            end = min(float(clip['sourceEnd']), float(asset['duration']))
            if not 0 < end-begin <= MAX_SECONDS:
                raise ValueError('Analise um trecho de até dez minutos por vez.')
            captured = {'revision': p['revision'], 'sequence': p.get('activeSequenceId'),
                        'clipId': cid, 'assetId': asset['assetId'], 'source': identity(path)}
            key = hashlib.sha256(json.dumps([captured['source'], begin, end, roi, aspect, 1], sort_keys=True).encode()).hexdigest()
            job = self._create_job(pid, 'auto-reframe', 'Preparando enquadramento local.')
            job = self._capture_job_request(job,p,{'clipId':cid,'roi':[x,y,w,h],'aspect':aspect})
        threading.Thread(target=self._auto_reframe_worker,
            args=(job['jobId'], pid, captured, begin, end, [x,y,w,h], aspect, key),
            name='pvs-auto-reframe', daemon=True).start()
        return job

    def _auto_reframe_worker(self, jid, pid, captured, begin, end, roi, aspect, key):
        process = None
        frames = None
        work = self.runtime_root / jid
        work.mkdir(exist_ok=True)
        raw = work / 'frames.gray'
        def check():
            if self.job_service.is_canceled(jid):
                raise InterruptedError('Análise cancelada.')
        try:
            import cv2
            import numpy as np
            cache = self._project_dir(pid) / 'auto-reframe-cache' / f'{key}.json'
            check()
            if cache.is_file():
                data = normalize(_read_json(cache))
                reused = True
            else:
                reused = False
                width, height, fps = 480, 270, min(5.0, max(.1, 63/(end-begin)))
                command = [self.ffmpeg, '-v', 'error', '-y', '-ss', str(begin), '-i', captured['source']['path'],
                    '-t', str(end-begin), '-an', '-vf', f'fps={fps},scale={width}:{height},format=gray',
                    '-frames:v', '64', '-f', 'rawvideo', str(raw)]
                with (work/'decode.log').open('wb') as log:
                    process = self.start_process(jid, TreeProcess,command, stdout=log, stderr=log,
                        creationflags=(subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name=='nt' else 0)
                    start = time.monotonic()
                    self._update_job(jid, status='running', progress=5, message='Decodificando amostras do alvo.')
                    while process.poll() is None:
                        check()
                        if time.monotonic()-start > 180:
                            raise TimeoutError('A decodificação excedeu três minutos.')
                        time.sleep(.05)
                    if process.returncode:
                        raise ValueError('Falha ao decodificar o trecho para análise.')
                check()
                count = raw.stat().st_size // (width*height)
                if not count:
                    raise ValueError('Nenhum quadro disponível no intervalo.')
                frames = np.memmap(raw, dtype='uint8', mode='r', shape=(count,height,width))
                x,y,w,h = roi
                bw,bh = max(8,int(w*width)), max(8,int(h*height))
                xx,yy = min(width-bw,int(x*width)),min(height-bh,int(y*height))
                template = frames[0,yy:yy+bh,xx:xx+bw].copy()
                if float(template.std()) < 2:
                    raise ValueError('Escolha um alvo com textura; a região é uniforme demais.')
                points=[]
                for i in range(count):
                    check()
                    match = cv2.matchTemplate(np.asarray(frames[i]),template,cv2.TM_CCOEFF_NORMED)
                    _,score,_,pos = cv2.minMaxLoc(match)
                    if score < .55:
                        raise ValueError(f'Alvo perdido em {begin+i/fps:.2f} s. Reduza o trecho ou escolha outra região.')
                    px,py = (pos[0]+bw/2)/width,(pos[1]+bh/2)/height
                    points.append({'t':round(begin+i/fps,6),'x':round(px,6),'y':round(py,6)})
                    self._update_job(jid,progress=10+int(85*(i+1)/count),message='Seguindo o alvo no trecho.')
                frames._mmap.close()
                frames = None
                data=normalize({'aspect':aspect,'points':points,'source':captured['source'], 'assetId':captured['assetId'],
                                'roi':roi,'interval':[begin,end], 'algorithm':'template-v1'})
                check()
                if identity(captured['source']['path']) != captured['source']:
                    raise ValueError('A mídia mudou durante a análise.')
                cache.parent.mkdir(exist_ok=True)
                _atomic_json(cache,data)
            check()
            with self.lock:
                p,_,_,path=self._reframe_context(pid,captured['clipId'])
                if p['revision']!=captured['revision'] or p.get('activeSequenceId')!=captured['sequence'] or identity(path)!=captured['source']:
                    raise ValueError('O projeto ou a mídia mudou. Refaça a análise.')
                self._update_job(jid,status='completed',progress=100,message='Trajetória pronta para revisar e aplicar.',
                    result={'trajectory':data,'context':captured,'reused':reused})
        except InterruptedError:
            self._update_job(jid,status='canceled',progress=100)
        except Exception as exc:
            self._update_job(jid,status='failed',progress=100,message=str(exc),error={'code':'AUTO_REFRAME_FAILED','message':str(exc)})
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            self.unregister_process(jid)
            if frames is not None:frames._mmap.close()
            # Arquivo privado criado por este job, sem remoção recursiva.
            try:raw.unlink(missing_ok=True)
            except OSError:pass
            self._finalize_job(jid)

    def apply_auto_reframe(self,pid,cid,data,revision,context=None):
        from .responsive import reframe_overlays
        with self.lock:
            p,clip,asset,path=self._reframe_context(pid,cid)
            self._check_revision(p,revision)
            if context and (p['revision']!=context['revision'] or p.get('activeSequenceId')!=context['sequence'] or cid!=context['clipId']):
                raise ValueError('A análise pertence a uma revisão anterior. Refaça a análise.')
            data=normalize(data)
            if data and (data.get('assetId')!=asset['assetId'] or not same_source(data.get('source'),identity(path))):
                raise ValueError('A trajetória pertence a outra mídia. Refaça a análise.')
            clip['autoReframe']=data
            if data:
                # Preservar a altura do projeto e alterar sua proporção em um único save/histórico.
                settings=p['settings'];origin=(settings['width'],settings['height'])
                a,b=(9,16) if data['aspect']=='9:16' else (16,9)
                unit=math.ceil(max(320/a,240/b,settings['height']/b)/2)*2
                dest=(a*unit,b*unit)
                for item in reframe_overlays(p['clips'],origin,dest):
                    next(c for c in p['clips'] if c['clipId']==item['clipId'])['overlayScale']=item['overlayScale']
                settings['width'],settings['height']=dest
            return self._decorate_project(self._save_project(p))
