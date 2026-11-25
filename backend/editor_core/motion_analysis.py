"""Reusable CPU similarity tracking. Analysis never edits the timeline."""
from __future__ import annotations
import hashlib
import json
import math
import os
import subprocess
import threading
import time
from pathlib import Path

from .common import EditorSuiteError, _atomic_json, _read_json
from .owned_process import TreeProcess

VERSION = 'lk-ransac-1'
DECODE_CLOCK = 'trim-reset-v2'
FPS = 30
MAX_SECONDS = 600


def source_identity(path, check=lambda: None):
    path = Path(path);before = path.stat();digest = hashlib.sha256()
    with path.open('rb') as stream:
        while block := stream.read(4*1024*1024):
            check();digest.update(block)
    after = path.stat();check()
    if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
        raise ValueError('A mídia mudou durante a leitura.')
    from .auto_reframe import identity
    quick=identity(path)
    return dict(bytes=after.st_size,mtimeNs=after.st_mtime_ns,sha256=digest.hexdigest(),sample=quick['signature'])


def normalize(raw):
    if not raw:return {}
    if not isinstance(raw,dict) or raw.get('algorithm')!=VERSION or raw.get('fps')!=FPS:
        raise ValueError('Análise de movimento incompatível; analise novamente.')
    geometry=raw.get('geometry');source=raw.get('source')
    if not isinstance(geometry,list) or len(geometry)!=2 or not all(isinstance(v,int) and 2<=v<=16384 for v in geometry):
        raise ValueError('Geometria da análise inválida.')
    if not isinstance(source,dict) or len(str(source.get('sha256','')))!=64:
        raise ValueError('Identidade da análise inválida.')
    points=raw.get('points');interval=raw.get('interval')
    if not isinstance(points,list) or not 2<=len(points)<=MAX_SECONDS*FPS+2:
        raise ValueError('Trajetória de movimento inválida.')
    if not isinstance(interval,list) or len(interval)!=2 or not 0<=interval[0]<interval[1] or interval[1]-interval[0]>MAX_SECONDS+.1:
        raise ValueError('Intervalo da análise inválido.')
    previous=-1
    for point in points:
        values=[float(point[k]) for k in ('t','a','b','x','y')]
        if not all(math.isfinite(v) for v in values) or values[0]<=previous or not .05<math.hypot(values[1],values[2])<20:
            raise ValueError('Trajetória singular ou não finita.')
        previous=values[0]
    if abs(points[0]['t']-interval[0])>1e-5 or points[-1]['t']<interval[1]-1/FPS-1e-5:
        raise ValueError('Trajetória não cobre o intervalo.')
    if 'anchorTime' in raw:
        anchor=float(raw['anchorTime'])
        reference=next((p for p in points if abs(float(p['t'])-anchor)<1e-8),None)
        if (not math.isfinite(anchor) or raw.get('trackingDirections')!='both' or reference is None
                or max(abs(float(reference[k])-v) for k,v in [('a',1),('b',0),('x',0),('y',0)])>1e-6):
            raise ValueError('Quadro de referência da trajetória inválido.')
    if raw.get('mode','smooth') not in ('smooth','fixed','rolling'):
        raise ValueError('Modo de estabilização inválido.')
    from .rolling_shutter import settings
    settings(raw.get('rollingShutter'))
    for key,default,lo,hi in [('smoothing',.5,0,5),('maxZoom',1.3,1,2)]:
        v=float(raw.get(key,default))
        if not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Ajuste de estabilização inválido.')
    return raw


def require_source_clock(raw):
    if raw['interval'][0]>1e-8 and raw.get('decodeClock')!=DECODE_CLOCK:
        raise ValueError('Análise antiga de trecho com entrada recortada; analise novamente para corrigir o relógio da fonte.')


def correction(raw):
    """Inverse sampling maps in normalized source coordinates, independent of resolution."""
    import numpy as np
    data=normalize(raw);require_source_clock(data);width,height=data['geometry'];points=data['points']
    path=np.array([[p[k] for k in ('a','b','x','y')] for p in points],dtype=float)
    # Unwrap rotation before averaging, so crossing +/-pi cannot turn the frame.
    scale=np.hypot(path[:,0],path[:,1]);angles=np.unwrap(np.arctan2(path[:,1],path[:,0]))
    params=np.column_stack([np.log(scale),angles,path[:,2:]])
    radius=round(float(data.get('smoothing',.5))*FPS)
    if data.get('mode','smooth')=='fixed':target=np.tile(params[0],(len(path),1))
    elif data.get('mode')=='rolling':target=params.copy()
    elif radius:
        sums=np.vstack([np.zeros(4),np.cumsum(params,axis=0)])
        target=np.array([(sums[min(len(path),i+radius+1)]-sums[max(0,i-radius)])/(min(len(path),i+radius+1)-max(0,i-radius)) for i in range(len(path))])
    else:target=params.copy()
    maps=[];needed=1.;corners=np.array([[-.5,-.5],[.5,-.5],[-.5,.5],[.5,.5]])
    from .rolling_shutter import readout,velocity,crop_bound,settings
    config=settings(data.get('rollingShutter'));factor,axis=readout(config)
    rates=velocity(data) if factor else None
    for index,(p,t) in enumerate(zip(path,target,strict=True)):
        a,b,x,y=p;s=math.exp(t[0]);aa=s*math.cos(t[1]);bb=s*math.sin(t[1])
        current=np.array([[a,-b,x],[b,a,y],[0,0,1.]])
        desired=np.array([[aa,-bb,t[2]],[bb,aa,t[3]],[0,0,1.]])
        # Source positions to sample for target output; normalized with true aspect.
        inverse=current@np.linalg.inv(desired)
        norm=np.diag([1/width,1/height,1.]);inverse=norm@inverse@np.linalg.inv(norm)
        center=inverse@np.array([.5,.5,1.]);deltas=corners@inverse[:2,:2].T
        margins=np.minimum(center[:2],1-center[:2])-np.array([1/width,1/height])
        if np.any(margins<=0):raise ValueError('Movimento excede o quadro. Reduza o trecho ou a suavização.')
        if rates is not None:needed=max(needed,crop_bound(inverse,rates[index],factor,axis,width,height))
        else:needed=max(needed,float(np.max(np.abs(deltas)/margins)))
        maps.append(inverse)
    zoom=min(needed,float(data.get('maxZoom',1.3))) if data.get('autoScale',True) else 1.
    result=[]
    for point,m in zip(points,maps,strict=True):
        centered=m@np.array([.5,.5,1.]);linear=m[:2,:2]/zoom
        shift=centered[:2]-linear@np.array([.5,.5])
        result.append(dict(t=point['t'],m=[float(v) for v in [*linear[0],shift[0],*linear[1],shift[1]]]))
    return result,dict(zoomNeeded=needed,zoom=zoom,borderRisk=zoom+1e-6<needed,
                      frames=len(points),mode=data.get('mode','smooth'),smoothing=data.get('smoothing',.5),
                      maxZoom=data.get('maxZoom',1.3),autoScale=data.get('autoScale',True),rollingShutter=config)


def filter_chain(raw):
    from .audio_automation import _expression
    import re
    maps,_=correction(raw)
    from .rolling_shutter import readout,filter_chain as rolling_filter
    if readout(raw.get('rollingShutter'))[0]:return rolling_filter(raw,maps)
    # CFR normalization is explicit and identical to analysis. No external seek
    # is permitted for this clip; 'in' is 1-based in FFmpeg perspective.
    begin,end=raw['interval']
    chain=['fps=fps=30:start_time=0',f'trim=start={begin:.9f}:end={end:.9f}']
    # perspective reparses its coordinate expressions each frame. Bound each
    # active expression to 32 segments instead of quadratic full-path parsing.
    # Disabled instances pass frames through and keep their input frame count.
    for start in range(0,len(maps),32):
        group=maps[start:start+33]
        def expr(index,group=group):
            values=[dict(t=p['t'],v=p['m'][index]) for p in group]
            return re.sub(r'\bt\b',f'((in-1)/30+{begin:.9f})',_expression(values))
        terms=[expr(i) for i in range(6)];corners=[]
        for i,(x,y) in enumerate([(0,0),(1,0),(0,1),(1,1)]):
            corners.extend([f"x{i}='W*(({terms[0]})*{x}+({terms[1]})*{y}+({terms[2]}))'",
                            f"y{i}='H*(({terms[3]})*{x}+({terms[4]})*{y}+({terms[5]}))'"])
        stop=maps[start+32]['t'] if start+32<len(maps) else end+1/FPS
        chain.append('perspective='+':'.join(corners)+f":sense=source:eval=frame:interpolation=linear:enable='gte(t,{group[0]['t']:.9f})*lt(t,{stop:.9f})'")
    return chain


def track_frames(frames,width,height,begin,roi,check,progress):
    import cv2
    import numpy as np
    previous=None;total=np.eye(3);points=[];low_score=1.
    for index,frame in enumerate(frames):
        check()
        if previous is not None:
            # ROI follows the accumulated transform, not a stationary screen box.
            x,y,w,h=roi;corners=np.array([[x*width,y*height,1],[(x+w)*width,y*height,1],
                [x*width,(y+h)*height,1],[(x+w)*width,(y+h)*height,1]])@total.T
            x0,y0=np.floor(corners[:,:2].min(axis=0)).astype(int);x1,y1=np.ceil(corners[:,:2].max(axis=0)).astype(int)
            mask=np.zeros_like(previous);mask[max(0,y0):min(height,y1),max(0,x0):min(width,x1)]=255
            old=cv2.goodFeaturesToTrack(previous,300,.01,5,mask=mask,blockSize=5)
            if old is None or len(old)<12:raise ValueError(f'Alvo sem textura em {begin+index/FPS:.3f} s.')
            new,status,_=cv2.calcOpticalFlowPyrLK(previous,frame,old,None,winSize=(21,21),maxLevel=3)
            back,back_status,_=cv2.calcOpticalFlowPyrLK(frame,previous,new,None,winSize=(21,21),maxLevel=3)
            valid=(status.ravel()>0)&(back_status.ravel()>0)&(np.linalg.norm(old-back,axis=2).ravel()<1.)
            if valid.sum()<12:raise ValueError(f'Alvo perdido em {begin+index/FPS:.3f} s.')
            matrix,inliers=cv2.estimateAffinePartial2D(old[valid],new[valid],method=cv2.RANSAC,ransacReprojThreshold=1.5)
            score=float(inliers.mean()) if inliers is not None else 0.
            if matrix is None or score<.6 or not .8<math.hypot(matrix[0,0],matrix[1,0])<1.25:
                raise ValueError(f'Movimento ambíguo em {begin+index/FPS:.3f} s. Reduza o intervalo.')
            low_score=min(low_score,score);total=np.vstack([matrix,[0,0,1.]])@total
        points.append(dict(t=round(begin+index/FPS,9),a=float(total[0,0]),b=float(total[1,0]),x=float(total[0,2]),y=float(total[1,2])))
        previous=frame.copy();progress(index+1)
    return points,low_score


def track_from_anchor(frames,width,height,begin,roi,anchor_index,check,progress):
    """Follow actual image pairs on both sides of the selected reference frame.

    Backward poses map the anchor's coordinates into earlier frames; merely
    reversing already measured forward poses would not reselect the target.
    """
    count=len(frames)
    if not 0<=anchor_index<count:raise ValueError('O quadro de referência não foi decodificado; escolha outro instante.')
    forward,score_f=track_frames(frames[anchor_index:],width,height,0,roi,check,lambda n:progress(n))
    backward,score_b=track_frames(frames[anchor_index::-1],width,height,0,roi,check,lambda n:progress(len(forward)+n-1))
    points=[dict(p,t=round(begin+(anchor_index-index)/FPS,9)) for index,p in enumerate(backward)]
    points.reverse()
    points.extend(dict(p,t=round(begin+(anchor_index+index)/FPS,9)) for index,p in enumerate(forward) if index)
    return points,min(score_f,score_b)


class MotionAnalysisMixin:
    def start_motion_analysis(self,pid,cid,roi,anchor=None):
        roi=list(map(float,roi))
        if len(roi)!=4 or not all(math.isfinite(v) for v in roi) or min(roi[:2])<0 or min(roi[2:])<.05 or roi[0]+roi[2]>1 or roi[1]+roi[3]>1:
            raise ValueError('Escolha uma região de pelo menos 5% dentro do quadro.')
        with self.lock:
            p,c,a,path=self._reframe_context(pid,cid)
            begin=math.floor(float(c['sourceStart'])*FPS)/FPS;end=math.ceil(float(c['sourceEnd'])*FPS)/FPS
            if not 0<end-begin<=MAX_SECONDS:raise ValueError('Analise até dez minutos por vez.')
            if anchor is not None:
                anchor=float(anchor)
                if not math.isfinite(anchor) or not float(c['sourceStart'])-1e-8<=anchor<=float(c['sourceEnd'])+1e-8:
                    raise ValueError('O quadro de referência deve ficar no trecho selecionado.')
                first=math.ceil((float(c['sourceStart'])-begin)*FPS-1e-7)
                last=math.ceil((float(c['sourceEnd'])-begin)*FPS-1e-7)-1
                index=max(first,min(last,round((anchor-begin)*FPS)))
                anchor=round(begin+index/FPS,9)
            context=dict(revision=p['revision'],sequence=p.get('activeSequenceId'),clipId=cid,assetId=a['assetId'])
            job=self._create_job(pid,'motion-analysis','Lendo a fonte para análise de movimento.')
            request=dict(clipId=cid,roi=roi)
            if anchor is not None:request['anchor']=anchor
            job=self._capture_job_request(job,p,request)
        arguments=(job['jobId'],pid,context,str(path),begin,end,roi)
        if anchor is not None:arguments+=(anchor,)
        threading.Thread(target=self._motion_worker,args=arguments,name='pvs-motion',daemon=True).start()
        return job

    def _motion_worker(self,jid,pid,context,path,begin,end,roi,anchor=None):
        import numpy as np
        process=None;work=self.runtime_root/jid;work.mkdir(exist_ok=True);raw=work/'motion.gray';frames=None
        started=time.monotonic()
        def check():
            if self.job_service.is_canceled(jid):raise InterruptedError('Análise cancelada.')
            if time.monotonic()-started>900:raise TimeoutError('A análise excedeu quinze minutos.')
        try:
            source=source_identity(path,check)
            import cv2
            identity_parts=[source,begin,end,roi,VERSION,DECODE_CLOCK,cv2.__version__]
            if anchor is not None:identity_parts.extend(['anchor-both-v1',anchor])
            key=hashlib.sha256(json.dumps(identity_parts,sort_keys=True).encode()).hexdigest()
            cache=self._project_dir(pid)/'motion-cache'/f'{key}.json';reused=False
            if cache.is_file():
                try:
                    record=_read_json(cache);data=normalize(record['analysis'])
                    if record['digest']!=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest() or data['source']!=source:raise ValueError('Cache inválido.')
                    data=dict(data,assetId=context['assetId'])
                    reused=True
                except (ValueError,KeyError,TypeError,EditorSuiteError):data=None
            else:data=None
            if data is None:
                with self.lock:
                    p,c,a,_=self._reframe_context(pid,context['clipId'])
                    sw,sh=int(a.get('width') or 0),int(a.get('height') or 0)
                if min(sw,sh)<2:raise ValueError('Dimensões da fonte indisponíveis.')
                width=min(640,sw);height=max(2,round(width*sh/sw));count=math.ceil((end-begin)*FPS)
                # Bound private disk use before decoding; never overwrite originals.
                import shutil
                if shutil.disk_usage(work).free<count*width*height+64*1024*1024:raise ValueError('Espaço insuficiente para a análise privada.')
                command=[self.ffmpeg,'-v','error','-y','-i',path,'-an','-vf',f'fps=fps=30:start_time=0,trim=start={begin:.9f}:end={end:.9f},setpts=PTS-STARTPTS,scale={width}:{height},format=gray','-frames:v',str(count),'-f','rawvideo',str(raw)]
                with (work/'decode.log').open('wb') as log:
                    process=self.start_process(jid,TreeProcess,command,stdout=log,stderr=log,creationflags=(subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS) if os.name=='nt' else 0)
                    self._update_job(jid,status='running',progress=5,message='Decodificando movimento em CPU (30 amostras/s).')
                    while process.poll() is None:check();time.sleep(.05)
                    if process.returncode:raise ValueError('Falha ao decodificar o movimento; consulte decode.log.')
                check();actual=raw.stat().st_size//(width*height)
                if actual<2 or actual<count-1:raise ValueError('Decodificação incompleta do intervalo.')
                frames=np.memmap(raw,dtype='uint8',mode='r',shape=(actual,height,width))
                def progress(n):self._update_job(jid,progress=10+int(80*n/actual),message=f'Seguindo movimento: {n}/{actual} quadros.')
                if anchor is None:points,confidence=track_frames(frames,width,height,begin,roi,check,progress)
                else:points,confidence=track_from_anchor(frames,width,height,begin,roi,round((anchor-begin)*FPS),check,progress)
                frames._mmap.close();frames=None
                data=normalize(dict(algorithm=VERSION,decodeClock=DECODE_CLOCK,fps=FPS,points=points,interval=[begin,end],geometry=[width,height],roi=roi,source=source,assetId=context['assetId'],confidence=confidence,mode='smooth',smoothing=.5,maxZoom=1.3,autoScale=True))
                if anchor is not None:data=normalize(dict(data,anchorTime=anchor,trackingDirections='both'))
                if source_identity(path,check)!=source:raise ValueError('A mídia mudou durante a análise.')
                cache.parent.mkdir(exist_ok=True);check()
                _atomic_json(cache,dict(analysis=data,digest=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()))
            check()
            if source_identity(path,check)!=source:raise ValueError('A mídia mudou durante a análise.')
            with self.lock,self.job_service.process_lock:
                check();p,c,a,current=self._reframe_context(pid,context['clipId'])
                if p['revision']!=context['revision'] or p.get('activeSequenceId')!=context['sequence'] or str(current)!=path:
                    raise ValueError('O projeto mudou; analise novamente.')
                self._update_job(jid,status='completed',progress=100,message='Movimento pronto para revisar; nada foi aplicado.',result=dict(trajectory=data,context=context,reused=reused))
        except InterruptedError:self._update_job(jid,status='canceled',progress=100)
        except Exception as exc:self._update_job(jid,status='failed',progress=100,message=str(exc),error=dict(code='MOTION_ANALYSIS_FAILED',message=str(exc)))
        finally:
            if process is not None and process.poll() is None:process.terminate();process.wait(timeout=10)
            self.unregister_process(jid)
            if frames is not None:frames._mmap.close()
            raw.unlink(missing_ok=True);self._finalize_job(jid)

    def apply_motion_analysis(self,pid,cid,data,revision,context=None):
        with self.lock:
            p,c,a,path=self._reframe_context(pid,cid);self._check_revision(p,revision)
            if context and (p['revision']!=context['revision'] or p.get('activeSequenceId')!=context['sequence'] or cid!=context['clipId']):
                raise ValueError('Análise de outra revisão; analise novamente.')
            data=normalize(data)
            if data:
                # Never hash a multi-GB source on the UI thread. Full identity is
                # checked by analysis and render workers; admission uses metadata
                # plus the short sample, not a claim of full revalidation.
                from .auto_reframe import identity
                quick=identity(path);saved=data['source']
                if a['assetId']!=data['assetId'] or any(quick[k]!=saved[v] for k,v in [('bytes','bytes'),('mtimeNs','mtimeNs'),('signature','sample')]):
                    raise ValueError('A mídia mudou; analise novamente.')
                if float(c['sourceStart'])<data['interval'][0]-1e-6 or float(c['sourceEnd'])>data['interval'][1]+1e-6:raise ValueError('O recorte excede o intervalo analisado.')
                correction(data)
            c['motionStabilization']=data
            return self._save_project(p)
