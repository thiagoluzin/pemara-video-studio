"""Prepare ASR PCM from the actual Program render graph, without playback."""
import copy
import json
import hashlib
import os
import subprocess
import uuid
import time

from .audio_streams import media_source_key
from .common import EditorSuiteError
from .group_composition import prepare_flatten_groups,sequence_source_clock,command_graph,_graph_option


def signature(suite,project):
    """Relevant edit state and file stats; caption/text edits do not replace audio."""
    used=set()
    def context(p,root=False):
        clips=[c for c in p.get('clips',[]) if c.get('track') not in ('text','caption')]
        for c in clips:
            if c.get('assetId'):used.add(c['assetId'])
        clean={**p,'clips':clips} if root else p
        tracks=[]
        for track in p.get('tracks',[]):
            if track.get('kind') in ('text','caption'):continue
            normalized=suite._normalize_track(track)
            tracks.append({k:normalized.get(k) for k in ('trackId','kind','index','volume','pan','muted','solo','submixId','hidden')})
        settings=p.get('settings') or {}
        return dict(clips=clips,tracks=tracks,submixes=p.get('submixes') or [],
                    settings=dict(fps=float(settings.get('fps') or 30),sampleRate=int(settings.get('sampleRate') or 48000)),
                    compositionGroups=p.get('compositionGroups') or [],duration=sequence_source_clock(clean).duration)
    root=context(project,True);children=[]
    from .group_composition import sequence_dependencies
    dependencies=sequence_dependencies(project)
    for sid in sorted(dependencies):
        sequence=next(s for s in project['sequences'] if s['sequenceId']==sid)
        children.append((sid,context(sequence)))
    assets=[]
    for aid in sorted(used):
        asset=suite._asset(project,aid);path=suite._asset_local_path(project,aid);stat=path.stat()
        assets.append((media_source_key(asset),asset.get('audioStream',0),stat.st_size,stat.st_mtime_ns))
    return hashlib.sha256(json.dumps(dict(root=root,children=children,assets=assets),sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def has_sources(suite,project,stack=()):
    prepared=prepare_flatten_groups(project)
    for c in prepared.get('clips',[]):
        if c.get('track') in ('text','caption') or c.get('muted') or float(c.get('volume',1))<=0:
            continue
        if c.get('track')=='video' and not c.get('audioLinked',True):continue
        sid=c.get('sequenceId')
        if sid:
            if sid in stack or len(stack)>=8:raise EditorSuiteError('SEQUENCE_CYCLE','Ciclo na sequência de áudio.',409)
            child=next(s for s in prepared['sequences'] if s['sequenceId']==sid)
            if has_sources(suite,{**prepared,**child},(*stack,sid)):return True
        elif c.get('assetId') and suite._asset(prepared,c['assetId']).get('hasAudio'):return True
    return not project.get('clips') and bool(suite._caption_audio_from_library(project))


def prepare(suite,job_id,project,output):
    project=prepare_flatten_groups(copy.deepcopy(project));work=output.parent
    if not project.get('clips'):
        item=suite._caption_audio_from_library(project)[0];a=item['asset']
        project['clips']=[dict(item['clip'],clipId=uuid.uuid4().hex,assetId=a['assetId'],track='voice',trackId='voice',
            sourceEnd=a['duration'],audioStream=a.get('audioStream',0))]
    canvas=None
    try:
        if not suite._video_clips(project):
            duration=sequence_source_clock(project).duration;aid='asr-'+uuid.uuid4().hex
            canvas=suite._project_dir(project['projectId'])/'media'/(aid+'.ppm')
            with canvas.open('xb') as f:f.write(b'P6\n2 2\n255\n'+bytes(12))
            project['assets'].append(dict(assetId=aid,kind='image',duration=duration,width=2,height=2,hasAudio=False,
                relativePath=canvas.relative_to(suite._project_dir(project['projectId'])).as_posix()))
            project['tracks'].append(dict(trackId=aid,kind='video',index=-1,locked=False,muted=False,hidden=False))
            project['clips'].append(dict(clipId=aid,assetId=aid,track='video',trackId=aid,timelineStart=0,
                sourceStart=0,sourceEnd=duration,duration=duration,speed=1,audioLinked=False))
        command,duration=suite._render_command(project,work/'unused-asr.mp4',profile='quality',encoder='cpu',work_dir=work,
            spec=dict(resolution='480p',burnCaptions=False,includeAudio=True))
        graph=command_graph(command)
        if 'a' not in graph.outputs:raise EditorSuiteError('CAPTION_SOURCE_HAS_NO_AUDIO','O Programa não contém áudio habilitado.',422)
        script=work/'asr-program.ffgraph';script.write_text(graph.filters+f";[{graph.outputs['v']}]nullsink",encoding='utf-8')
        raw=work/'asr-program-pcm.nut'
        commands=[
            [*command[:_graph_option(command)],'-filter_complex_threads','1','-filter_complex_script',str(script),
             '-map',f"[{graph.outputs['a']}]",'-vn','-c:a','pcm_f32le','-t',format(duration,'.17g'),'-f','nut',str(raw)],
            [suite.ffmpeg,'-hide_banner','-y','-i',str(raw),'-vn','-af',
             f'aresample=16000:async=1:first_pts=0,apad,atrim=end_sample={round(duration*16000)}',
             '-c:a','pcm_s16le','-ar','16000','-ac','1',str(output)],
        ]
        deadline=time.monotonic()+1800
        try:
            for cmd in commands:
                process=suite.start_process(job_id,subprocess.Popen,cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                try:
                    _,stderr=process.communicate(timeout=max(.1,deadline-time.monotonic()))
                except subprocess.TimeoutExpired as exc:
                    suite._kill_process(job_id);process.communicate(timeout=30)
                    raise EditorSuiteError('CAPTION_AUDIO_TIMEOUT','A preparação do áudio excedeu30minutos.',408) from exc
                finally:suite.unregister_process(job_id)
                if suite.job_service.is_canceled(job_id):
                    suite._update_job(job_id,status='canceled',progress=100);return False
                if process.returncode!=0:
                    raise EditorSuiteError('CAPTION_AUDIO_PREP_FAILED','Não foi possível preparar o áudio do Programa.',500,stderr.decode('utf-8',errors='replace')[-3000:])
            if not output.is_file():raise EditorSuiteError('CAPTION_AUDIO_PREP_FAILED','O áudio preparado não foi criado.',500)
            return True
        finally:raw.unlink(missing_ok=True)
    finally:
        if canvas is not None:canvas.unlink(missing_ok=True)


def asset_signature(suite,project,asset_id):
    asset=suite._asset(project,asset_id);stat=suite._asset_local_path(project,asset_id).stat()
    return (media_source_key(asset),asset.get('audioStream',0),stat.st_size,stat.st_mtime_ns)
