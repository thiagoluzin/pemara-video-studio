"""Lossless final-export segments, separate from lossy playback cache.

Full-graph trimming preserves filter state. Only dependency-local edits already
proven by segment_plan reuse individual video segments; audio stays one PCM
stream, encoded to AAC once. No source packet cuts or AAC segment splicing.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from .cache_policy import budget_mib,cache_lock,segment_directory,total_budget_mib
from .common import EditorSuiteError,_atomic_json
from .preview_cache import (_check,_checked_digest,_digest,_run as _cache_run,
                            prune_segments,segment_plan,SEGMENT_SECONDS)


def _run(*args,**kwargs):
    try:return _cache_run(*args,**kwargs)
    except EditorSuiteError as exc:
        if 'no space left on device' in str(exc.details).lower():
            raise EditorSuiteError('LOW_DISK_SPACE','O disco ficou sem espaço no Smart Rendering. Libere espaço e tente novamente.',507,exc.details) from exc
        raise EditorSuiteError('SMART_RENDER_FAILED','Falha no Smart Rendering. Tente exportar sem reutilização de trechos.',500,exc.details) from exc


def eligibility(spec,metadata):
    if spec.get('encoder','cpu')!='cpu':return 'Este encoder usa o render integral.'
    if spec.get('regionOnly') or spec.get('selectedClipIds'):return 'Seleção e In/Out usam o render integral.'
    if spec.get('compatibilityPreset')=='tvbox480':return 'O perfil TV Box usa o render integral.'
    if float(metadata.get('fps') or 0) not in (24,25,30,50,60,120):return 'Este FPS usa o render integral.'
    if float(metadata.get('duration') or 0)<8:return 'Trechos menores que8s usam o render integral.'
    return ''


def dependencies(suite,project,job_id):
    """Content hashes, not only path/mtime; cancellation remains responsive."""
    from text_overlay import default_font
    from .caption_style import _resolve_font_file
    from .group_composition import sequence_dependencies
    used={c.get('assetId') for c in project.get('clips') or []}
    for child in sequence_dependencies(project).values():used.update(c.get('assetId') for c in child.get('clips') or [])
    paths={Path(suite.ffmpeg).resolve(),Path(suite.ffprobe).resolve(),Path(default_font()).resolve()}
    for asset in project.get('assets') or []:
        if asset.get('assetId') in used and asset.get('kind') in ('video','audio','image'):
            paths.add(Path(suite._asset_local_path(project,asset['assetId'])).resolve())
    def resources(value):
        if isinstance(value,dict):
            for key,child in value.items():
                if key in ('assets','exports'):continue
                if key=='font' and isinstance(child,str) and child:
                    font=_resolve_font_file(child)
                    if font:paths.add(Path(font).resolve())
                if isinstance(child,str):
                    try:
                        if Path(child).is_absolute() and Path(child).is_file():paths.add(Path(child).resolve())
                    except OSError:pass  # A literal text string is not a resource path.
                if key!='exports':resources(child)
        elif isinstance(value,list):
            for child in value:resources(child)
    resources(project)
    if getattr(sys,'frozen',False):paths.add(Path(sys.executable).resolve())
    else:
        root=Path(__file__).resolve().parents[2]
        for folder in (root/'backend',root/'engines'):
            paths.update(p.resolve() for p in folder.rglob('*.py') if '__pycache__' not in p.parts)
    rows=[]
    for path in sorted(paths):
        before=path.stat();digest=_checked_digest(suite,job_id,path);after=path.stat()
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            raise EditorSuiteError('SMART_SOURCE_CHANGED','Uma fonte mudou durante a verificação. Tente novamente.',409)
        rows.append((str(path),digest,after.st_size,after.st_mtime_ns))
    return rows


def valid(suite,job_id,path,key):
    try:
        data=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
        if not isinstance(data,dict):return False
        return data.get('key')==key and path.stat().st_size==data['size'] and _checked_digest(suite,job_id,path)==data['sha256']
    except (OSError,ValueError,KeyError,TypeError):return False


def lossless_command(command,fps,path,work_dir):
    from .group_composition import _graph_option
    cmd=list(command);at=_graph_option(cmd);graph=Path(cmd[at+1]).read_text(encoding='utf-8') if cmd[at]=='-filter_complex_script' else cmd[at+1]
    if '-c:a' in cmd:
        maps=[i+1 for i,x in enumerate(cmd) if x=='-map'];audio=maps[1]
        graph+=f';{cmd[audio]}aformat=sample_fmts=flt:sample_rates=48000,asetnsamples=n=480:p=0[smartpcm]'
        cmd[audio]='[smartpcm]';cmd[cmd.index('-c:a')+1]='pcm_f32le'
    graph_path=work_dir/'smart-lossless.ffgraph';graph_path.write_text(graph,encoding='utf-8')
    cmd[at:at+2]=['-filter_complex_script',str(graph_path)]
    for option in ('-b:a','-preset','-crf','-cq','-maxrate','-bufsize','-movflags'):
        if option in cmd:
            i=cmd.index(option);del cmd[i:i+2]
    cmd[cmd.index('-c:v')+1]='ffv1'
    at=max(i for i,x in enumerate(cmd) if x=='-f');cmd[at+1]='segment'
    # Matroska retains AV colour tags that NUT drops. Its millisecond video
    # timestamps are not used as the export clock: verified CFR packet ordinals
    # reconstruct that clock exactly before the final encoder.
    return cmd[:-1]+['-level','3','-g','1','-segment_time',str(SEGMENT_SECONDS),
                     '-reset_timestamps','1','-segment_format','matroska','-segment_time_delta',str(.5/fps),str(path)]


def listing(path,plan):
    rows=['ffconcat version 1.0']
    for item in plan:
        escaped=item['path'].resolve().as_posix().replace("'","'\\''")
        rows += [f"file '{escaped}'",f"duration {item['end']-item['start']:.9f}"]
    path.write_text('\n'.join(rows)+'\n',encoding='utf-8')


def render_smart_export(suite,project,spec,job_id,work_dir,output,metadata,command):
    reason=eligibility(spec,metadata)
    if reason:return dict(requested=True,used=False,reason=reason)
    if not budget_mib(suite) or not total_budget_mib(suite):
        return dict(requested=True,used=False,reason='Cache desativado; usando render integral.')
    with cache_lock(suite,project['projectId']):
        return _render(suite,project,spec,job_id,work_dir,output,metadata,command)


def _render(suite,project,spec,job_id,work_dir,output,metadata,command):
    plan=segment_plan(suite,project,spec,metadata);directory=segment_directory(suite,project['projectId']);directory.mkdir(parents=True,exist_ok=True)
    resources=dependencies(suite,project,job_id);identity=_digest(resources)
    settings={k:v for k,v in spec.items() if k not in ('expectedRevision','outputDir','smartRendering')}
    for item in plan:
        item['key']=_digest(('final-ffv1-mkv-pcm-v2',identity,settings,item['key']))
        item['path']=directory/(item['key']+'.nut')
        if item['path'].is_symlink() or item['path'].with_suffix('.json').is_symlink():
            raise EditorSuiteError('SMART_CACHE_PATH','Cache redirecionado; exportação recusada.',409)
        item['cached']=valid(suite,job_id,item['path'],item['key'])
    has_audio='-c:a' in command
    audio_key=_digest(('final-continuous-pcm-v2',identity,settings,plan[0]['base']))
    audio=directory/(audio_key+'.nut')
    if audio.is_symlink() or audio.with_suffix('.json').is_symlink():
        raise EditorSuiteError('SMART_CACHE_PATH','Cache de áudio redirecionado; exportação recusada.',409)
    audio_ok=not has_audio or valid(suite,job_id,audio,audio_key)
    missing=[item for item in plan if not item['cached']]
    cold=len(missing)==len(plan) or not audio_ok
    reused=0 if cold else len(plan)-len(missing)
    def publish(path,target,key,start,end):
        _check(suite,job_id);digest=_checked_digest(suite,job_id,path)
        if not path.stat().st_size:raise EditorSuiteError('SMART_CACHE_EMPTY','Trecho sem dados.',500)
        if target!=audio:
            import subprocess
            probe=subprocess.run([suite.ffprobe,'-v','error','-select_streams','v:0','-count_packets',
                '-show_entries','stream=codec_name,width,height,pix_fmt,nb_read_packets','-of','json',str(path)],
                check=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            stream=json.loads(probe.stdout)['streams'][0]
            import math
            expected=math.ceil((end-start)*float(metadata['fps'])-1e-7)
            if stream['codec_name']!='ffv1' or int(stream['width'])!=metadata['width'] or int(stream['height'])!=metadata['height'] or stream['pix_fmt']!='yuv420p' or int(stream['nb_read_packets'])!=expected:
                raise EditorSuiteError('SMART_CACHE_FRAMES','Trecho fora da geometria ou grade de quadros. Use render integral.',409)
        os.replace(path,target)
        _atomic_json(target.with_suffix('.json'),dict(key=key,size=target.stat().st_size,sha256=digest,start=start,end=end,kind='final-lossless-v2'))
    groups=[plan] if cold else []
    if not cold:
        for item in missing:
            if groups and item['index']==groups[-1][-1]['index']+1:groups[-1].append(item)
            else:groups.append([item])
    for number,group in enumerate(groups):
        _check(suite,job_id);pattern=work_dir/f'smart-{number}-%06d.nut'
        if cold:cmd=command;seconds=float(metadata['duration'])
        else:
            cmd,seconds=suite._render_command(project,pattern,profile=str(spec.get('profile') or 'quality'),encoder='cpu',work_dir=work_dir,
                spec=spec,preview=False,output_window=(group[0]['start'],group[-1]['end']))
        _run(suite,job_id,lossless_command(cmd,float(metadata['fps']),pattern,work_dir),seconds,'Preparando trechos sem perdas…',5,80)
        for index,item in enumerate(group):
            publish(work_dir/f'smart-{number}-{index:06d}.nut',item['path'],item['key'],item['start'],item['end'])
    for item in plan:os.utime(item['path'].with_suffix('.json'),None)
    concat=work_dir/'smart.ffconcat';listing(concat,plan)
    if has_audio and (cold or not audio_ok):
        staged=work_dir/'smart-audio.nut'
        extract=[suite.ffmpeg,'-hide_banner','-y','-f','concat','-safe','0','-i',str(concat),'-map','0:a:0','-vn','-c:a','copy','-progress','pipe:1','-nostats','-f','nut',str(staged)]
        _run(suite,job_id,extract,float(metadata['duration']),'Guardando PCM contínuo…',80,83)
        publish(staged,audio,audio_key,0,float(metadata['duration']))
    join=[suite.ffmpeg,'-hide_banner','-y','-f','concat','-safe','0','-i',str(concat)]
    if has_audio:join += ['-i',str(audio),'-map','0:v:0','-map','1:a:0']
    else:join += ['-map','0:v:0']
    join += ['-vf',f"setpts=N/({metadata['fps']}*TB)",'-r',str(metadata['fps'])]
    tail=command.index('-c:a') if has_audio else command.index('-an')
    join+=command[tail:-1]+[str(output)]
    _run(suite,job_id,join,float(metadata['duration']),'Codificando exportação final…',83,97)
    # Recheck mutable resources before allowing publication. Hashes detect
    # replacements that preserve size and mtime as well as normal edits.
    if dependencies(suite,project,job_id)!=resources:
        raise EditorSuiteError('SMART_SOURCE_CHANGED','Uma fonte mudou durante a exportação. Tente novamente.',409)
    quota=budget_mib(suite)*1024**2;prune_segments(directory,budget=quota)
    return dict(requested=True,used=True,total=len(plan),reused=reused,rendered=len(plan) if cold else len(missing),audioReused=has_audio and not cold,
                losslessVideo='ffv1/yuv420p/matroska',audioIntermediate='pcm_f32le/48000' if has_audio else None,sourceHashesVerified=True,namespace='final-lossless-v2')
