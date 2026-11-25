"""Explicit owner paths keep source track controls separate from root tracks."""
import copy
import uuid
from .common import EditorSuiteError
from .group_composition import composition_context


def _source_tracks(context):
    # Match the renderer's legacy track defaults on this detached context.
    # Reading a source never writes default metadata into the user's project.
    from .tracks import TrackMixin
    TrackMixin()._ensure_tracks(context)
    return context


def track_view_id(path,track_id):
    return 'composition-track-'+uuid.uuid5(uuid.NAMESPACE_URL,'/'.join([*path,track_id])).hex


def source_context(project,path,*,check_parents=False):
    context=project
    for gid in path:
        group=next((g for g in context.get('compositionGroups') or [] if g['groupId']==gid),None)
        if group is None:raise EditorSuiteError('COMPOSITION_NOT_FOUND','A composição não está disponível.')
        members=[c for c in context['clips'] if (c.get('compositionGroupIds') or [None])[-1]==gid]
        child,parent=composition_context(group,members)
        tracks={t['trackId']:t for t in context.get('tracks') or []}
        if check_parents and (parent.get('locked') or tracks.get(parent.get('trackId') or parent.get('track'),{}).get('locked')):
            raise EditorSuiteError('COMPOSITION_LOCKED','A composição ou sua faixa está travada.')
        context=_source_tracks(child)
    return context


def owner_descriptor(project,path):
    context=project;group=None
    for gid in path:
        group=next((g for g in context.get('compositionGroups') or [] if g['groupId']==gid),None)
        if group is None:raise EditorSuiteError('COMPOSITION_NOT_FOUND','A composição não está disponível.')
        context=group['sequence']
    if group is None:raise EditorSuiteError('COMPOSITION_NOT_FOUND','Escolha a composição da faixa.')
    return group


def iter_source_contexts(project,path=(),names=()):
    for group in project.get('compositionGroups') or []:
        members=[c for c in project['clips'] if (c.get('compositionGroupIds') or [None])[-1]==group['groupId']]
        if members and all(c.get('_compositionSupport') for c in members):continue
        child,_parent=composition_context(group,members);_source_tracks(child)
        child_path=(*path,group['groupId']);child_names=(*names,group.get('name') or 'Composição')
        yield child_path,child_names,child
        yield from iter_source_contexts(child,child_path,child_names)


def check_member_tracks(suite,project,members):
    contexts={};ids=set()
    for clip in members:
        if clip.get('locked'):raise EditorSuiteError('CLIP_LOCKED','O clipe está travado.')
        path=tuple(reversed(clip.get('compositionGroupIds') or []))
        if path not in contexts:contexts[path]=source_context(project,path,check_parents=True)
        actual=next((c for c in contexts[path]['clips'] if c['clipId']==clip['clipId']),clip)
        tid=str(actual.get('trackId') or actual['track'])
        suite._edit_track_ids(contexts[path],{tid},False);ids.add(tid)
    return ids


def patch_source_track(suite,project,path,track_id,fields):
    from .common import TrackPatch
    context=source_context(project,path,check_parents=True)
    group=owner_descriptor(project,path)
    if not group['sequence'].get('tracks'):group['sequence']['tracks']=copy.deepcopy(context['tracks'])
    tracks=group['sequence']['tracks']
    track=next((t for t in tracks if t['trackId']==track_id),None)
    if track is None:raise EditorSuiteError('TRACK_NOT_FOUND','A faixa da composição mudou.')
    allowed={'volume','pan','muted','solo','syncLock','locked','name','blendMode'}
    if not fields or set(fields)-allowed:raise EditorSuiteError('INVALID_TRACK_FIELD','Este ajuste não está disponível na faixa da composição.')
    patch=TrackPatch(expectedRevision=project['revision'],**fields).model_dump(exclude_none=True)
    patch.pop('expectedRevision',None)
    normalized=suite._normalize_track(patch,copy.deepcopy(track))
    tracks[tracks.index(track)]=normalized
