"""A live inner owner inside the captured ROOT lane transition envelope."""
import copy
import uuid
from .composition_support import capture_support,clone_support,FIELD
from .group_composition import composition_context,sequence_source_clock
from .composition_views import parent_program_layout


def capture(project,group,members):
    support=capture_support(project,{c['clipId'] for c in members})
    ids={c['compositionGroupIds'][-1] for c in support if c.get('compositionGroupIds')}
    # ROOT track processing remains outside this envelope, once, at destination.
    tracks=copy.deepcopy(project.get('tracks') or [])
    for track in tracks:
        track.update(volume=1,pan=0,muted=False,solo=False,hidden=False,effects=[],audioEffects=[],keyframes={},
                     blendMode='normal',trackMatte=None,submixId='master')
    return dict(support=support,groups=[copy.deepcopy(g) for g in project.get('compositionGroups') or [] if g['groupId'] in ids],
                tracks=tracks,settings=copy.deepcopy(project.get('settings') or {}),
                parentProgramStart=parent_program_layout(project,composition_context(group,members)[1])[0])


def wrap(group,window):
    context=window['rootEnvelope'];inner=copy.deepcopy(group)
    inner.pop('_clipboardWindow',None);inner['groupId']=uuid.uuid4().hex
    inner['timelineOrigin']=float(window['parent'].get('timelineStart') or 0)
    inner['parent']=copy.deepcopy(window['parent'])
    inner['memberOrigin']=window['memberOrigin'];inner['sourceOffset']=0
    inner[FIELD]=clone_support(window.get('support',[]))
    # The source group itself stays intact, including its effects/retiming.
    sequence=dict(tracks=copy.deepcopy(context['tracks']),settings=copy.deepcopy(context['settings']),
                  compositionGroups=[*copy.deepcopy(context['groups']),inner],grade={},timecode={},
                  submixes=[dict(id='master',name='Master',volume=1,pan=0,muted=False,solo=False,effects=[])])
    support=clone_support(context['support'])
    # Use the lane's own composed clock; the original ROOT map may have been
    # driven by a different lower lane. The relative window is invariant.
    return sequence,inner,support


def finish(outer,inner,members,window):
    local=[copy.deepcopy(c) for c in members]
    for c in local:c['compositionGroupIds']=[*(c.get('compositionGroupIds') or [])[:-1],inner['groupId']]
    context={**outer['sequence'],'clips':[*local,*copy.deepcopy(outer[FIELD])]}
    parent=composition_context(inner,local)[1];layout=parent_program_layout(context,parent)
    lo=layout[0]+window['programStart']-window['rootEnvelope']['parentProgramStart']
    hi=layout[0]+window['programEnd']-window['rootEnvelope']['parentProgramStart']
    total=sequence_source_clock(context).duration
    outer.update(memberOrigin=0,sourceOffset=0,windowMode='mapped',sourceCanvasDuration=total)
    old=window['parent']
    outer['parent']=dict(track='video',trackId=old.get('trackId') or 'video',timelineStart=outer['timelineOrigin'],
        sourceStart=lo,sourceEnd=hi,duration=hi-lo,speed=1,reverse=False,freeze=False,effects=[],audioEffects=[],
        volume=1,opacity=1,audioLinked=True,transitionIn=None,keyframes={},
        sourceLaneEffectsTrackId=old.get('trackId') or 'video')
    return outer
