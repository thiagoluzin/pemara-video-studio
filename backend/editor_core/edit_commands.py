"""EditCommandManager — as operacoes de edicao como COMANDOS nomeados.

Por que comandos nomeados e nao `patch` solto espalhado pela interface:

* cada operacao tem NOME, e o nome vai para o historico ("Dividir clipe",
  "Ripple delete") -- o usuario ve o que o CTRL+Z vai desfazer;
* a operacao tem um lugar so. Antes, "mover" existia no QML, no controlador
  e no nucleo, cada um com uma regra um pouco diferente;
* o gesto continuo (arrastar) tem uma chave de agrupamento declarada junto
  com a operacao, e nao num `if` esquecido no meio do arrasto.

Sobre `undo()`/`redo()`: **nao** sao metodos do comando. O desfazer deste
projeto e por SNAPSHOT (`copilot/task_groups.py`): antes de rodar o comando
tira-se uma foto do projeto, depois tira-se outra, e desfazer restaura a
primeira. Ações da biblioteca guardam somente sua mídia, pasta ou campos
alterados: restaurar toda a timeline apagaria trabalho posterior. O núcleo
revalida cada restauração. O `EditCommandManager` executa, agrupa e desfaz, e o
historico e a pilha de comandos. Implementar `undo()` em cada comando
criaria um SEGUNDO sistema de desfazer, que e o que este trabalho existe
para evitar.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .common import _float  # noqa: E402  (item 31: leitura tolerante)

from .common import (
    ClipInsert,
    ClipJoin,
    ClipOverwrite,
    ClipPatch,
    ClipRipple,
    ClipRippleTrim,
    ClipSlip,
    ClipRoll,
    ClipSlide,
    ClipExtend,
    ClipRateStretch,
    ClipEdgeTrim,
    ClipSplit,
    GapRipple,
    MarkerCreate,
    RegionPatch,
    SequenceNest,
    SequenceFlatten,
    TrackPatch,
    MulticamCut,
    MulticamPatch,
)


class EditCommandError(RuntimeError):
    """Erro de edicao que a interface mostra ao usuario."""


@dataclass
class EditCommand:
    """Uma operacao de edicao, com nome e (opcional) chave de gesto."""

    label: str = "Editar"
    # Chave do gesto continuo: commits da MESMA chave dentro da janela de
    # coalescencia viram um unico passo no desfazer. Sem chave, cada
    # chamada e um passo.
    coalesce_key: Optional[str] = None
    gesture_token: Optional[str] = field(default=None, kw_only=True)

    def run(self, suite: Any, project_id: str, revision: int) -> Any:  # pragma: no cover
        raise NotImplementedError

    def describe(self) -> Dict[str, Any]:
        return {"label": self.label, "coalesce": self.coalesce_key}


@dataclass
class RemoveAssetCommand(EditCommand):
    asset_id: str = ""
    label: str = "Remover mídia da biblioteca"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.remove_asset(project_id, self.asset_id, expected_revision=revision)


@dataclass
class SetAssetOrganizationCommand(EditCommand):
    asset_id: str = ""
    fields: Dict[str, Any] = field(default_factory=dict)
    label: str = "Organizar mídia"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import AssetMetadataPatch

        if not self.fields or set(self.fields) - {'favorite', 'binId'}:
            raise EditCommandError('Campos de organização inválidos.')
        return suite.set_asset_metadata(project_id, self.asset_id,
                                        AssetMetadataPatch(expectedRevision=revision, **self.fields))


@dataclass
class ChangeBinCommand(EditCommand):
    action: str = "create"
    bin_id: str = ""
    name: str = ""
    label: str = "Organizar pastas"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import BinCreate, BinPatch

        if self.action == 'create':
            return suite.create_bin(project_id, BinCreate(expectedRevision=revision, name=self.name))
        if self.action == 'rename':
            return suite.rename_bin(project_id, self.bin_id, BinPatch(expectedRevision=revision, name=self.name))
        if self.action == 'delete':
            return suite.delete_bin(project_id, self.bin_id, revision)
        raise EditCommandError('Operação de pasta inválida.')


@dataclass
class ApplyVoiceConversionCommand(EditCommand):
    clip_id: str = ""
    asset_id: str = ""
    label: str = "Aplicar voz convertida"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.apply_voice_conversion(project_id, self.clip_id, self.asset_id, revision)


@dataclass
class ReplaceClipAudioVariantCommand(EditCommand):
    clip_id: str = ""
    asset_id: str = ""
    label: str = "Usar variante de áudio"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.replace_clip_audio_variant(project_id, self.clip_id, self.asset_id, revision)


@dataclass
class AddCompositionAssetCommand(EditCommand):
    plan: dict = field(default_factory=dict)
    label: str = 'Adicionar à fonte da composição'

    def run(self,suite,project_id,revision):
        from .common import EditorSuiteError
        from .composition_drop import prepare_source_drop
        p=self.plan
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            if (project_id!=p['projectId'] or project['revision']!=p['revision']
                    or project.get('activeSequenceId')!=p['sequenceId']):
                raise EditorSuiteError('COMPOSITION_VIEW_STALE','O destino mudou. Arraste novamente.')
            result,observed=prepare_source_drop(suite,project,p['compositionPath'],p['sourceTrackId'],p['assetId'],
                float(p['requestedStart']),p['contextToken'])
            if (observed['trackId']!=p['trackId'] or abs(observed['timelineStart']-float(p['timelineStart']))>1e-7
                    or abs(observed['duration']-float(p['duration']))>1e-7):
                raise EditorSuiteError('COMPOSITION_VIEW_STALE','A prévia do destino mudou. Arraste novamente.')
            return suite._decorate_project(suite._save_project(result))


@dataclass
class AddClipCommand(EditCommand):
    track: str = "video"
    track_id: Optional[str] = None
    asset_id: str = ""
    timeline_start: float = 0.0
    expected_revision: Optional[int] = None
    label: str = "Adicionar a timeline"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import ClipCreate, EditorSuiteError

        if self.expected_revision is not None and revision != self.expected_revision:
            raise EditorSuiteError("REVISION_CONFLICT", "O destino mudou durante o arrasto. Arraste novamente.")

        return suite.add_clip(
            project_id,
            ClipCreate(
                expectedRevision=revision,
                track=self.track,  # type: ignore[arg-type]
                trackId=self.track_id,
                assetId=self.asset_id,
                timelineStart=max(0.0, float(self.timeline_start or 0.0)),
            ),
        )


@dataclass
class SetStillImageDurationCommand(EditCommand):
    duration: float = 4.0
    label: str = "Duração padrão das imagens"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import ProjectPatch
        return suite.patch_project(project_id, ProjectPatch(expectedRevision=revision, stillImageDuration=self.duration))


@dataclass
class AddTextClipCommand(EditCommand):
    text: str = ""
    start: float = 0.0
    duration: float = 3.0
    # Item 122: "text" cria um cartao/legenda avulsa; "caption" cria na faixa
    # de legendas (usado por colar/duplicar um clipe de legenda).
    track: str = "text"
    label: str = "Adicionar texto"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import ClipCreate

        return suite.add_clip(
            project_id,
            ClipCreate(
                expectedRevision=revision,
                track=self.track if self.track in ("text", "caption") else "text",
                text=str(self.text).strip()[:2000],
                timelineStart=max(0.0, float(self.start or 0.0)),
                duration=max(0.05, float(self.duration or 3.0)),
            ),
        )


@dataclass
class MoveClipCommand(EditCommand):
    clip_id: str = ""
    timeline_start: float = 0.0
    track: Optional[str] = None
    track_id: Optional[str] = None
    label: str = "Mover clipe"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        if not self.track and not self.track_id:
            from .selection_edit import move
            return move(suite, project_id, [self.clip_id], self.clip_id, self.timeline_start, revision)
        from .common import ClipMoveTrack
        return suite.move_clip_to_track(project_id, self.clip_id, ClipMoveTrack(
            expectedRevision=revision, trackId=self.track_id or self.track,
            timelineStart=self.timeline_start))


@dataclass
class MoveSelectionCommand(EditCommand):
    clip_ids: List[str] = field(default_factory=list)
    anchor_id: str = ''
    timeline_start: float = 0.0
    expected_revision: Optional[int] = None
    label: str = 'Mover seleção'

    def run(self, suite, project_id, revision):
        from .common import EditorSuiteError
        from .selection_edit import move
        if self.expected_revision is not None and revision != self.expected_revision:
            raise EditorSuiteError('REVISION_CONFLICT', 'A timeline mudou durante o arrasto. Arraste novamente.')
        return move(suite, project_id, self.clip_ids, self.anchor_id, self.timeline_start, revision)


@dataclass
class NudgeClipsCommand(EditCommand):
    clip_ids: List[str] = field(default_factory=list)
    delta: float = 0.0
    observed_revision: Optional[int] = None
    label: str = 'Mover clipes por quadros'

    def run(self,suite,project_id,revision):
        from .common import ClipNudge
        if self.observed_revision is not None:suite._check_revision(suite._load_project(project_id),self.observed_revision)
        return suite.nudge_clips(project_id,ClipNudge(expectedRevision=revision,clipIds=self.clip_ids,delta=self.delta))


@dataclass
class GroupSelectionCommand(EditCommand):
    clip_ids: List[str] = field(default_factory=list)
    ungroup: bool = False
    label: str = 'Agrupar clipes'

    def run(self, suite, project_id, revision):
        from .common import ClipGroup
        method = suite.ungroup_clips if self.ungroup else suite.group_clips
        return method(project_id, ClipGroup(expectedRevision=revision, clipIds=self.clip_ids))


@dataclass
class TrimClipCommand(EditCommand):
    """Aparar. Sempre manda os tres campos juntos.

    Aparar a borda esquerda muda `timelineStart` E `sourceStart`; mandar um
    so deixaria o clipe "escorregando" na timeline em vez de cortar o trecho
    do arquivo.
    """

    clip_id: str = ""
    timeline_start: float = 0.0
    source_start: Optional[float] = None
    source_end: Optional[float] = None
    duration: Optional[float] = None
    label: str = "Aparar clipe"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        patch: Dict[str, Any] = {
            "expectedRevision": revision,
            "timelineStart": max(0.0, float(self.timeline_start or 0.0)),
        }
        if self.source_start is not None:
            patch["sourceStart"] = max(0.0, float(self.source_start))
        if self.source_end is not None:
            patch["sourceEnd"] = max(0.05, float(self.source_end))
        if self.duration is not None:
            patch["duration"] = max(0.05, float(self.duration))
        return suite.patch_clip(project_id, self.clip_id, ClipPatch(**patch))


@dataclass
class EdgeTrimCommand(EditCommand):
    """Borda em tempo de saida; o nucleo resolve reverso, rampa e curvas."""

    clip_id: str = ""
    edge: str = "end"
    at_seconds: float = 0.0
    label: str = "Aparar clipe"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.trim_clip_edge(project_id, self.clip_id, ClipEdgeTrim(
            expectedRevision=revision, edge=self.edge, atSeconds=self.at_seconds))


@dataclass
class MoveProjectedSelectionCommand(EditCommand):
    plan: dict = field(default_factory=dict,repr=False)
    delta: float = 0.0
    label: str = 'Mover seleção no relógio da composição'

    def run(self,suite,project_id,revision):
        from .projected_move import apply_projected_move
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            moved=apply_projected_move(suite,project,self.plan,self.delta)
            if abs(self.delta)<=1e-12:return suite._decorate_project(project)
            return suite._decorate_project(suite._save_project(moved))


@dataclass
class MoveCompositionViewCommand(EditCommand):
    group_id: str = ''
    view_id: str = ''
    context_token: str = ''
    anchor: float = 0.0
    destination: float = 0.0
    label: str = 'Mover membro no relógio da composição'

    def run(self,suite,project_id,revision):
        import math
        from .group_composition import ensure_member_storage
        from .composition_views import editable_composition_view,composition_member_clock_point,composition_member_root_time
        from .av_links import relation
        from .common import EditorSuiteError
        if not all(math.isfinite(v) and 0<=v<=86400 for v in (self.anchor,self.destination)):
            raise EditorSuiteError('INVALID_TIME','Informe um destino válido na sequência.')
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            view=editable_composition_view(suite,project,self.group_id,self.view_id,self.context_token)
            anchor=composition_member_clock_point(project,view,self.anchor)['memberOutputTime']
            members=relation(project,view.member_id)
            path=members[0].get('compositionGroupIds')
            if any(c.get('compositionGroupIds')!=path for c in members):
                raise EditorSuiteError('COMPOSITION_AV_CROSSING','O par A/V cruza a fonte da composição.')
            if abs(self.anchor-self.destination)<=1e-12:return suite._decorate_project(project)
            for _ in range(16):
                if abs(composition_member_root_time(project,view,anchor,timeline_hint=self.destination)-self.destination)<=1e-7:break
                delta=composition_member_clock_point(project,view,self.destination)['memberOutputTime']-anchor
                for c in members:c['timelineStart']=float(c.get('timelineStart') or 0)+delta
                ensure_member_storage(project)
            else:raise EditorSuiteError('COMPOSITION_MOVE_AMBIGUOUS','O destino não tem uma posição estável nesta composição.')
            return suite._decorate_project(suite._save_project(project))


@dataclass
class SlideCompositionViewCommand(EditCommand):
    group_id: str = ''
    view_id: str = ''
    context_token: str = ''
    delta: float = 0.0
    label: str = 'Slide no relógio da composição'

    def run(self,suite,project_id,revision):
        from .composition_views import editable_composition_view,composition_slide_point
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            view=editable_composition_view(suite,project,self.group_id,self.view_id,self.context_token)
            args=composition_slide_point(project,view,self.delta)
            if abs(args['delta'])<=1e-12:return suite._decorate_project(project)
            suite._slide_in_project(project,**args)
            return suite._decorate_project(suite._save_project(project))


@dataclass
class RollCompositionViewCommand(EditCommand):
    group_id: str = ''
    view_id: str = ''
    context_token: str = ''
    delta: float = 0.0
    label: str = 'Roll no relógio da composição'

    def run(self,suite,project_id,revision):
        from .composition_views import editable_composition_view,composition_roll_point
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            view=editable_composition_view(suite,project,self.group_id,self.view_id,self.context_token)
            args=composition_roll_point(project,view,self.delta)
            if abs(args['delta'])<=1e-12:return suite._decorate_project(project)
            suite._roll_in_project(project,**args)
            return suite._decorate_project(suite._save_project(project))


@dataclass
class RateCompositionViewCommand(EditCommand):
    group_id: str = ''
    view_id: str = ''
    context_token: str = ''
    duration: float = 0.0
    label: str = 'Duração do membro na fonte da composição'

    def run(self,suite,project_id,revision):
        import math
        from .composition_views import editable_composition_view
        from .common import EditorSuiteError
        from .render_graph import clip_output_duration
        if not math.isfinite(self.duration) or not 0 < self.duration <= 86400:
            raise EditorSuiteError('INVALID_DURATION','Informe uma duração positiva de até 86400 segundos.')
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            view=editable_composition_view(suite,project,self.group_id,self.view_id,self.context_token)
            member=next(c for c in project['clips'] if c['clipId']==view.member_id)
            if abs(clip_output_duration(member)-self.duration)<=1e-12:
                return suite._decorate_project(project)
            suite._rate_stretch_in_project(project,view.member_id,self.duration)
            return suite._decorate_project(suite._save_project(project))


@dataclass
class TrimCompositionViewCommand(EditCommand):
    group_id: str = ''
    view_id: str = ''
    context_token: str = ''
    at_seconds: float = 0.0
    edge: str = 'end'
    ripple: bool = False
    label: str = 'Aparar borda do membro da composição'

    def run(self,suite,project_id,revision):
        import math
        from .composition_views import editable_composition_view,composition_member_clock_point
        from .common import EditorSuiteError
        from .av_links import relation
        from .video_sampling import ensure_sampling_window
        if self.edge not in ('start','end') or not math.isfinite(self.at_seconds) or self.at_seconds<0:
            raise EditorSuiteError('INVALID_TRIM','Informe uma borda e um destino válido na sequência.')
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            view=editable_composition_view(suite,project,self.group_id,self.view_id,self.context_token)
            point=composition_member_clock_point(project,view,self.at_seconds)
            edge=('start' if self.edge=='end' else 'end') if point['reverseEdge'] else self.edge
            if self.ripple:
                return suite.ripple_trim(project_id,view.member_id,ClipRippleTrim(
                    expectedRevision=revision,edge=edge,atSeconds=point['memberTimelineTime'],useSyncLock=True))
            for member in relation(project,view.member_id):ensure_sampling_window(member)
            changed=suite._trim_clip_edge_in_project(project,view.member_id,ClipEdgeTrim(
                expectedRevision=revision,edge=edge,atSeconds=point['memberTimelineTime']))
            return suite._decorate_project(suite._save_project(project) if changed else suite._load_project(project_id))


@dataclass
class SplitCompositionViewCommand(EditCommand):
    group_id: str = ''
    view_id: str = ''
    at_seconds: float = 0.0
    context_token: str = ''
    label: str = 'Dividir trecho da composicao'

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .composition_views import composition_view_point, editable_composition_view
        from .common import EditorSuiteError
        with suite.lock:
            project = suite._load_project(project_id)
            suite._check_revision(project, revision)
            view = editable_composition_view(suite,project, self.group_id, self.view_id, self.context_token)
            from .root_clock import alias_boundary
            from .group_composition import sequence_source_clock
            alias_edge=(view.output_start-1e-9<=self.at_seconds<=view.output_end+1e-9
                        and alias_boundary(self.at_seconds,sequence_source_clock(project).time_map))
            if not view.output_start+1e-6 < self.at_seconds < view.output_end-1e-6 and not alias_edge:
                raise EditorSuiteError('INVALID_SPLIT_POINT', 'Posicione o cursor dentro deste trecho da composicao.')
            point = composition_view_point(project, self.group_id, self.view_id, self.at_seconds, self.context_token)
            from .video_sampling import ensure_sampling_window
            from .av_links import relation
            for member in relation(project, point['clipId']):
                ensure_sampling_window(member)
            suite._split_clip_in_project(project, point['clipId'], ClipSplit(
                expectedRevision=revision, atSeconds=point['memberTimelineTime']))
            return suite._decorate_project(suite._save_project(project))


@dataclass
class SlipCompositionViewCommand(EditCommand):
    group_id: str = ''
    view_id: str = ''
    context_token: str = ''
    delta: float = 0.0
    frozen_admission: Any = field(default=None, kw_only=True, repr=False)
    label: str = 'Slip da fonte do membro da composição'

    def run(self,suite,project_id,revision):
        import math
        from .composition_views import editable_composition_view
        from .common import EditorSuiteError
        if not math.isfinite(self.delta) or abs(self.delta)<=1e-9 or abs(self.delta)>86400:
            raise EditorSuiteError('INVALID_SLIP','Informe um deslocamento finito, não nulo e de até 86400 segundos.')
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            view=editable_composition_view(suite,project,self.group_id,self.view_id,self.context_token)
            return suite.slip_clip(project_id,view.member_id,ClipSlip(expectedRevision=revision,delta=self.delta),
                                   frozen_admission=self.frozen_admission)


@dataclass
class SplitClipCommand(EditCommand):
    clip_id: str = ""
    at_seconds: float = 0.0
    label: str = "Dividir clipe"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.split_clip(
            project_id,
            self.clip_id,
            ClipSplit(expectedRevision=revision, atSeconds=max(0.0, float(self.at_seconds))),
        )


@dataclass
class TemporalEditCommand(EditCommand):
    clip_id: str = ""
    mode: str = ""
    value: float = 0.0
    edge: str = "end"
    observed_revision: Optional[int] = field(default=None, kw_only=True)
    label: str = "Editar tempo"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        if self.observed_revision is not None and revision != self.observed_revision:
            raise EditCommandError("O projeto mudou. Reabra a edição temporal.")
        if self.mode == "roll":
            return suite.roll_clip(project_id, self.clip_id, ClipRoll(expectedRevision=revision, delta=self.value))
        if self.mode == "slide":
            return suite.slide_clip(project_id, self.clip_id, ClipSlide(expectedRevision=revision, delta=self.value))
        if self.mode == "extend":
            return suite.extend_clip(project_id, self.clip_id, ClipExtend(expectedRevision=revision, toSeconds=self.value, edge=self.edge))
        if self.mode == "rate_stretch":
            return suite.rate_stretch(project_id, self.clip_id, ClipRateStretch(expectedRevision=revision, targetDuration=self.value))
        raise EditCommandError("Edição temporal desconhecida.")


@dataclass
class SlipClipCommand(EditCommand):
    """Item 323: desloca a janela de FONTE sem mexer na timeline.

    O `delta` e em SEGUNDOS DA FONTE (nao do tempo de saida) e pode ser
    negativo. O nucleo resolve a relacao A/V: os dois membros recebem a mesma
    janela sob um unico `_save_project`, portanto UMA entrada de historico.
    Por isso nao existe loop de comandos por membro aqui.
    """

    clip_id: str = ""
    delta: float = 0.0
    observed_revision: Optional[int] = field(default=None, kw_only=True)
    frozen_admission: Any = field(default=None, kw_only=True, repr=False)
    label: str = "Slip (deslocar a fonte)"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        if self.observed_revision is not None and revision != self.observed_revision:
            raise EditCommandError('A revisão do Slip mudou. Reabra o diálogo antes de aplicar.')
        return suite.slip_clip(
            project_id,
            self.clip_id,
            ClipSlip(expectedRevision=revision, delta=float(self.delta)),
            frozen_admission=self.frozen_admission,
        )


@dataclass
class NestClipsCommand(EditCommand):
    clip_ids: List[str] = field(default_factory=list)
    label: str = "Aninhar clipes"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.nest_clips(project_id, SequenceNest(expectedRevision=revision, clipIds=self.clip_ids))


@dataclass
class FlattenSequenceCommand(EditCommand):
    clip_id: str = ""
    label: str = "Achatar sequencia"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.flatten_sequence(project_id, SequenceFlatten(expectedRevision=revision, clipId=self.clip_id))


@dataclass
class SetCompositionGroupFieldsCommand(EditCommand):
    group_id: str = ""
    fields: Dict[str, Any] = field(default_factory=dict)
    label: str = "Editar composicao herdada"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.patch_composition_group(project_id, self.group_id,
                                            ClipPatch(expectedRevision=revision, **self.fields))


@dataclass
class DeleteClipCommand(EditCommand):
    clip_id: str = ""
    label: str = "Excluir clipe"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.delete_clip(project_id, self.clip_id, revision)


@dataclass
class DeleteClipsCommand(EditCommand):
    clip_ids: List[str] = field(default_factory=list)
    label: str = "Excluir selecionados"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.delete_clips(project_id, self.clip_ids, revision)


@dataclass
class SplitProjectedSelectionCommand(EditCommand):
    clip_ids: List[str] = field(default_factory=list)
    at_seconds: float = 0.0
    observed_revision: int = -1
    sequence_id: str = ''
    label: str = 'Dividir seleção no relógio da composição'

    def run(self,suite,project_id,revision):
        import math
        from .common import EditorSuiteError
        from .composition_selection import projected_split_plan
        from .video_sampling import ensure_sampling_window
        from .av_links import relation
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            if project['revision']!=self.observed_revision or project.get('activeSequenceId')!=self.sequence_id:
                raise EditorSuiteError('COMPOSITION_VIEW_STALE','A timeline mudou. Atualize antes de dividir.')
            if not math.isfinite(self.at_seconds) or self.at_seconds<0:
                raise EditorSuiteError('INVALID_SPLIT_POINT','Informe um instante válido.')
            plan=projected_split_plan(suite,project,self.clip_ids,self.at_seconds)
            if not plan:raise EditorSuiteError('INVALID_SPLIT_POINT','O playhead não cruza o interior dos clipes selecionados.')
            for cid,at,mapped in plan:
                if mapped:
                    for member in relation(project,cid):ensure_sampling_window(member)
                suite._split_clip_in_project(project,cid,ClipSplit(expectedRevision=revision,atSeconds=at))
            return suite._decorate_project(suite._save_project(project))


@dataclass
class SplitClipsCommand(EditCommand):
    clip_ids: List[str] = field(default_factory=list)
    at_seconds: float = 0.0
    label: str = "Dividir tudo no playhead"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.split_clips(project_id, self.clip_ids,
                                ClipSplit(expectedRevision=revision, atSeconds=self.at_seconds))


@dataclass
class RippleDeleteCommand(EditCommand):
    clip_id: str = ""
    group_id: str = ""
    clip_ids: Optional[Sequence[str]] = None
    tracks: Optional[Sequence[str]] = None
    label: str = "Ripple delete"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        if self.group_id:
            return suite.ripple_delete_owner(project_id,self.group_id,ClipRipple(expectedRevision=revision,useSyncLock=True))
        return suite.ripple_delete(
            project_id,
            self.clip_id,
            ClipRipple(
                expectedRevision=revision,
                clipIds=list(self.clip_ids) if self.clip_ids else None,
                useSyncLock=True,
                tracks=list(self.tracks) if self.tracks else None,  # type: ignore[arg-type]
            ),
        )


@dataclass
class RippleTrimCommand(EditCommand):
    clip_id: str = ""
    edge: str = "end"
    at_seconds: float = 0.0
    label: str = "Ripple trim"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.ripple_trim(project_id, self.clip_id, ClipRippleTrim(
            expectedRevision=revision, edge=self.edge, atSeconds=self.at_seconds))


@dataclass
class RippleDeleteGapCommand(EditCommand):
    track: str = "video"
    track_id: Optional[str] = None
    composition_path: Optional[List[str]] = None
    observed_revision: Optional[int] = None
    at_seconds: float = 0.0
    label: str = "Fechar vazio"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        if self.observed_revision is not None:suite._check_revision(suite._load_project(project_id),self.observed_revision)
        return suite.ripple_delete_gap(
            project_id,
            GapRipple(
                expectedRevision=revision,
                trackId=self.track_id,
                compositionPath=self.composition_path,
                useSyncLock=True,
                track=self.track,  # type: ignore[arg-type]
                atSeconds=max(0.0, float(self.at_seconds)),
            ),
        )


@dataclass
class ExtractRangeCommand(EditCommand):
    """Extract de intervalo (item 24): "delete frase" da edicao por texto."""

    at_seconds: float = 0.0
    duration: float = 0.0
    tracks: Optional[Tuple[str, ...]] = None
    label: str = "Extrair trecho"


    composition_path: Optional[List[str]] = None

    observed_revision: Optional[int] = None

    track_ids: Optional[List[str]] = None

    use_sync_lock: bool = False

    def run(self, suite: Any, project_id: str, revision: int) -> Any:

        if self.observed_revision is not None:suite._check_revision(suite._load_project(project_id),self.observed_revision)
        from .common import ClipExtractRange

        return suite.extract_range(
            project_id,
            ClipExtractRange(
                expectedRevision=revision,

                compositionPath=self.composition_path,

                trackIds=self.track_ids, useSyncLock=self.use_sync_lock,
                atSeconds=max(0.0, float(self.at_seconds)),
                duration=max(0.0, float(self.duration)),
                tracks=list(self.tracks) if self.tracks else None,  # type: ignore[arg-type]
            ),
        )


@dataclass
class DeleteTranscriptRangeCommand(EditCommand):
    asset_id: str = ''
    source_start: float = 0.0
    source_end: float = 0.0
    observed_revision: Optional[int] = None
    label: str = 'Excluir frase'

    def run(self,suite,project_id,revision):
        from .transcript_ranges import extract
        if self.observed_revision is not None:
            suite._check_revision(suite._load_project(project_id),self.observed_revision)
        return extract(suite,project_id,revision,self.asset_id,self.source_start,self.source_end)


@dataclass
class InsertClipCommand(EditCommand):
    track: str = "video"
    track_id: Optional[str] = None
    asset_id: Optional[str] = None
    media_component: Optional[str] = None
    text: Optional[str] = None
    at_seconds: float = 0.0
    duration: Optional[float] = None
    # Item 146: recorte de origem do Source Monitor (None = inteiro).
    source_start: Optional[float] = None
    source_end: Optional[float] = None
    audio_stream: Optional[int] = None
    label: str = "Inserir clipe"


    composition_path: Optional[List[str]] = None

    observed_revision: Optional[int] = None

    entry_at_end: bool = False

    root_at_seconds: Optional[float] = None

    def run(self, suite: Any, project_id: str, revision: int) -> Any:

        if self.observed_revision is not None:suite._check_revision(suite._load_project(project_id),self.observed_revision)
        return suite.insert_clip(
            project_id,
            ClipInsert(
                expectedRevision=revision,

                compositionPath=self.composition_path,

                entryAtEnd=self.entry_at_end, rootAtSeconds=self.root_at_seconds,
                useSyncLock=True,
                track=self.track,  # type: ignore[arg-type]
                trackId=self.track_id,
                assetId=self.asset_id,
                mediaComponent=self.media_component,
                text=self.text,
                duration=self.duration,
                sourceStart=self.source_start,
                sourceEnd=self.source_end,
                audioStream=self.audio_stream,
                atSeconds=max(0.0, float(self.at_seconds)),
            ),
        )


@dataclass
class OverwriteClipCommand(EditCommand):
    track: str = "video"
    track_id: Optional[str] = None
    asset_id: Optional[str] = None
    media_component: Optional[str] = None
    text: Optional[str] = None
    at_seconds: float = 0.0
    duration: Optional[float] = None
    # Item 146: recorte de origem do Source Monitor (None = inteiro).
    source_start: Optional[float] = None
    source_end: Optional[float] = None
    audio_stream: Optional[int] = None
    label: str = "Sobrescrever"


    composition_path: Optional[List[str]] = None

    observed_revision: Optional[int] = None

    entry_at_end: bool = False

    root_at_seconds: Optional[float] = None

    def run(self, suite: Any, project_id: str, revision: int) -> Any:

        if self.observed_revision is not None:suite._check_revision(suite._load_project(project_id),self.observed_revision)
        return suite.overwrite_clip(
            project_id,
            ClipOverwrite(
                expectedRevision=revision,

                compositionPath=self.composition_path,

                entryAtEnd=self.entry_at_end, rootAtSeconds=self.root_at_seconds,
                track=self.track,  # type: ignore[arg-type]
                trackId=self.track_id,
                assetId=self.asset_id,
                mediaComponent=self.media_component,
                text=self.text,
                duration=self.duration,
                sourceStart=self.source_start,
                sourceEnd=self.source_end,
                audioStream=self.audio_stream,
                atSeconds=max(0.0, float(self.at_seconds)),
            ),
        )


@dataclass
class SourceAVAssemblyCommand(EditCommand):
    asset_id: str = ""
    track_id: str = "video"
    audio_track_id: str = "voice"
    audio_stream: int = 0
    source_start: Optional[float] = None
    source_end: Optional[float] = None
    at_seconds: float = 0.0
    mode: str = "insert"
    use_sync_lock: bool = True
    label: str = "Montar vídeo e áudio"


    composition_path: Optional[List[str]] = None

    observed_revision: Optional[int] = None

    entry_at_end: bool = False

    root_at_seconds: Optional[float] = None

    def run(self, suite: Any, project_id: str, revision: int) -> Any:

        if self.observed_revision is not None:suite._check_revision(suite._load_project(project_id),self.observed_revision)
        from .common import SourceAVAssembly
        return suite.assemble_source_av(project_id, SourceAVAssembly(
            expectedRevision=revision, trackId=self.track_id, audioTrackId=self.audio_track_id,
            assetId=self.asset_id, audioStream=self.audio_stream, sourceStart=self.source_start,
            sourceEnd=self.source_end, atSeconds=self.at_seconds, mode=self.mode,

            useSyncLock=self.use_sync_lock, compositionPath=self.composition_path,

            entryAtEnd=self.entry_at_end, rootAtSeconds=self.root_at_seconds))


@dataclass
class UnlinkSourceAVCommand(EditCommand):
    clip_id: str = ""
    label: str = "Desvincular vídeo e áudio"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.unlink_source_av(project_id, self.clip_id, revision)


@dataclass
class CopySourceClipsCommand(EditCommand):
    snapshots: List[dict] = field(default_factory=list)
    compositions: Optional[List[dict]] = None
    at_seconds: float = 0.0
    label: str = 'Colar clipes da fonte'

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.copy_source_clips_at(project_id, self.snapshots, self.at_seconds, revision, self.compositions)


@dataclass
class DeleteCompositionOwnerCommand(EditCommand):
    group_id: str = ''
    label: str = 'Excluir composição inteira'

    def run(self,suite,project_id,revision):
        from .composition_owner_edit import delete_owner
        return delete_owner(suite,project_id,self.group_id,revision)


@dataclass
class TemporalCompositionOwnerCommand(EditCommand):
    group_id: str = ''
    mode: str = ''
    value: float = 0.0
    edge: str = 'end'
    observed_revision: int = 0
    ripple: bool = False
    label: str = 'Ajustar tempo da composição inteira'

    def run(self,suite,project_id,revision):
        from .composition_owner_edit import temporal_owner
        suite._check_revision(suite._load_project(project_id),self.observed_revision)
        return temporal_owner(suite,project_id,self.group_id,self.mode,self.value,self.edge,revision,ripple=self.ripple)


@dataclass
class PasteCompositionOwnerCommand(EditCommand):
    snapshot: dict = field(default_factory=dict)
    at_seconds: float = 0.0
    observed_revision: Optional[int] = field(default=None,kw_only=True)
    created_group_id: str = field(default='',init=False)
    label: str = 'Colar composição inteira'

    def run(self,suite,project_id,revision):
        from .composition_owner_edit import paste_owner
        if self.observed_revision is not None:
            suite._check_revision(suite._load_project(project_id),self.observed_revision)
        result=paste_owner(suite,project_id,self.snapshot,self.at_seconds,revision)
        self.created_group_id=result['groupId']
        return result


@dataclass
class SetGradeCommand(EditCommand):
    fields: Dict[str, Any] = field(default_factory=dict)
    label: str = "Ajustar cor"

    def run(self, suite, project_id, revision):
        from .common import GradePatch
        return suite.set_grade(project_id,GradePatch(expectedRevision=revision,**self.fields))


@dataclass
class MatchColorCommand(EditCommand):
    clip_id: str = ''
    reference_id: str = ''
    analysis: Dict[str, Any] = field(default_factory=dict)
    cancel_event: Any = None
    label: str = 'Aproximar cor da referência'

    def run(self,suite,project_id,revision):
        from .common import ClipColorMatch
        from .color_reference import apply_reference
        return apply_reference(suite,project_id,self.clip_id,ClipColorMatch(
            expectedRevision=revision,referenceClipId=self.reference_id),self.analysis,self.cancel_event)


@dataclass
class SetCaptionStyleCommand(EditCommand):
    style: Dict[str, Any] = field(default_factory=dict)
    clip_ids: List[str] = field(default_factory=list)
    default: bool = False
    apply_all: bool = False
    label: str = 'Estilo de legenda'

    def run(self,suite,project_id,revision):
        if self.apply_all:return suite.set_caption_style(project_id,[],self.style,revision,update_default=True)
        if self.default:return suite.set_default_caption_style(project_id,self.style,revision)
        return suite.set_caption_style(project_id,self.clip_ids,self.style,revision)


@dataclass
class SetMasterEffectsCommand(EditCommand):
    """Pilha de efeitos do MESTRE (item 78): um passo no desfazer.

    Trocar a pilha inteira de uma vez (como SetClipFieldsCommand faz para o
    clipe): o controlador monta a lista e o nucleo normaliza e grava.
    """

    asset_id: str = ""
    effects: List[Dict[str, Any]] = field(default_factory=list)
    label: str = "Efeito do mestre"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.set_master_effects(
            project_id, self.asset_id, revision, [dict(e) for e in (self.effects or [])]
        )


@dataclass
class JoinClipsCommand(EditCommand):
    clip_ids: Tuple[str, ...] = ()
    label: str = "Juntar clipes"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.join_clips(
            project_id,
            ClipJoin(expectedRevision=revision, clipIds=list(self.clip_ids)),
        )


@dataclass
class SetClipFieldsCommand(EditCommand):
    """Ajuste pontual de campos do clipe (volume, mudo, velocidade, trilha).

    Um comando so para os ajustes de valor: criar seis classes quase iguais
    para seis sliders seria cerimonia sem ganho -- o que muda entre eles e o
    campo e a chave do gesto, e os dois vem por parametro.
    """

    clip_id: str = ""
    fields: Dict[str, Any] = field(default_factory=dict)
    observed_revision: Optional[int] = None

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        if self.observed_revision is not None:suite._check_revision(suite._load_project(project_id),self.observed_revision)
        payload = dict(self.fields)
        payload["expectedRevision"] = revision
        return suite.patch_clip(project_id, self.clip_id, ClipPatch(**payload))


@dataclass
class SetCompositionTrackFieldsCommand(EditCommand):
    path: list = field(default_factory=list)
    track_id: str = ''
    context_token: str = ''
    observed_revision: int = -1
    sequence_id: str = ''
    fields: dict = field(default_factory=dict)
    label: str = 'Ajustar faixa da composição'

    def run(self,suite,project_id,revision):
        from .common import EditorSuiteError
        from .composition_views import composition_view_model
        from .composition_tracks import patch_source_track
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            if (project['revision']!=self.observed_revision or project.get('activeSequenceId')!=self.sequence_id
                    or not self.path or composition_view_model(project,self.path[0])['contextToken']!=self.context_token):
                raise EditorSuiteError('COMPOSITION_VIEW_STALE','A composição mudou. Atualize a faixa antes de editar.')
            patch_source_track(suite,project,self.path,self.track_id,self.fields)
            return suite._decorate_project(suite._save_project(project))


@dataclass
class SetTrackFieldsCommand(EditCommand):
    """Ajuste pontual de campos da FAIXA (volume, pan, mudo, solo, lock).

    Mesma racao do `SetClipFieldsCommand`: e o comando da mesa de audio. O
    gesto continuo (arrastar o fader) chega aqui com `coalesce_key` e vira
    UM passo no desfazer; a acao discreta (clicar no mute) vem sem chave.
    """

    track_id: str = ""
    fields: Dict[str, Any] = field(default_factory=dict)

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        payload = dict(self.fields)
        payload["expectedRevision"] = revision
        return suite.patch_track(project_id, self.track_id, TrackPatch(**payload))


@dataclass
class SetAspectRatioCommand(EditCommand):
    """Item 32: troca a proporcao do projeto e reenquadra os graficos.

    Uma troca de proporcao que NAO mexesse nas sobreposicoes deixaria a
    marca d'agua gigante num quadro estreito: e exatamente o que o
    "Responsive Design" do Premiere resolve. Aqui a proporcao e os graficos
    mudam no MESMO comando, entao o CTRL+Z devolve os dois juntos -- se
    fossem dois comandos, o usuario teria de desfazer duas vezes para
    voltar ao que via.
    """

    preset: str = ""
    label: str = "Trocar proporcao"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import ProjectPatch
        from .responsive import preset_dimensions, reframe_overlays

        chave = self.preset
        dimensoes = preset_dimensions(chave)
        if dimensoes is None:
            raise EditCommandError(f"Proporcao desconhecida: {self.preset}")
        projeto = suite.get_project(project_id)
        ajustes = (projeto.get("settings") or {})
        origem = (ajustes.get("width") or 1920, ajustes.get("height") or 1080)
        destino = (dimensoes[0], dimensoes[1])
        if (int(origem[0]), int(origem[1])) == destino:
            # Ja esta nessa proporcao: nada a fazer, e gravar subiria a
            # revisao e sujaria o historico com um passo vazio.
            return projeto

        saida = suite.patch_project(
            project_id,
            ProjectPatch(
                expectedRevision=revision, width=destino[0], height=destino[1]
            ),
        )
        # Cada gravacao sobe a revisao: o proximo patch precisa da nova.
        rev = int((saida or {}).get("revision") or revision + 1)
        graficos = reframe_overlays(projeto.get("clips", []), origem, destino)
        for item in graficos:
            saida = suite.patch_clip(
                project_id,
                item["clipId"],
                ClipPatch(
                    expectedRevision=rev, overlayScale=item["overlayScale"]
                ),
            )
            rev = int((saida or {}).get("revision") or rev + 1)
        return saida or projeto


@dataclass
class PasteAttributesCommand(EditCommand):
    """Item 83: cola atributos de um clipe em outros (um passo no desfazer)."""

    source_clip_id: str = ""
    target_clip_ids: List[str] = field(default_factory=list)
    groups: Optional[List[str]] = None
    label: str = "Colar atributos"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import ClipPasteAttributes

        return suite.paste_clip_attributes(
            project_id,
            ClipPasteAttributes(
                expectedRevision=revision,
                sourceClipId=self.source_clip_id,
                targetClipIds=list(self.target_clip_ids),
                groups=list(self.groups) if self.groups else None,
            ),
        )


@dataclass
class RemoveAttributesCommand(EditCommand):
    """Item 84: remove grupos de atributos de um clipe."""

    clip_id: str = ""
    groups: List[str] = field(default_factory=list)
    label: str = "Remover atributos"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import ClipRemoveAttributes

        return suite.remove_attributes(
            project_id,
            self.clip_id,
            ClipRemoveAttributes(expectedRevision=revision, groups=list(self.groups)),
        )


@dataclass
class AlignClipsCommand(EditCommand):
    """Item 31: alinhar/distribuir a selecao (um so passo no desfazer).

    O eixo e o campo da sobreposicao: `horizontal` mexe em `overlayX`,
    `vertical` em `overlayY`. Os modos:

    * ``start``/``center``/``end`` -- todos no mesmo valor (0 / 0.5 / 1);
    * ``distribute`` -- espalha os valores entre o menor e o maior, em ordem
      de tempo, mantendo as pontas no lugar.

    Varios clipes num UNICO comando: o usuario ve um so "Alinhar" na pilha do
    desfazer, nao um por clipe.
    """

    clip_ids: List[str] = field(default_factory=list)
    axis: str = "horizontal"
    mode: str = "center"
    at_seconds: float = 0.0
    observed_revision: Optional[int] = None
    label: str = "Alinhar"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .alignment_pose import geometry,alignment_patch
        axis_index=0 if self.axis=="horizontal" else 1
        with suite.lock:
            project=suite._load_project(project_id);suite._check_revision(project,revision)
            if self.observed_revision is not None:suite._check_revision(project,self.observed_revision)
            ids={cid for cid in self.clip_ids if cid}
            targets=[c for c in project['clips'] if c['clipId'] in ids]
            if not targets or len(targets)!=len(ids):
                raise EditCommandError('A seleção mudou. Selecione novamente os clipes.')
            targets=[c for c in targets if c['track'] in ('video','overlay')]
            if not targets:raise EditCommandError('Selecione vídeo ou sobreposição para alinhar.')
            suite._edit_member_tracks(project,targets)
            poses={c['clipId']:geometry(project,c,self.at_seconds) for c in targets}
            if self.mode=='distribute' and len(targets)<3:
                raise EditCommandError('Distribuir precisa de ao menos tres clipes.')
            visible={};models={}
            if self.mode=='distribute':
                from .composition_views import composition_view_model
                for clip in targets:
                    path=clip.get('compositionGroupIds') or []
                    if path:
                        gid=path[-1]
                        if gid not in models:models[gid]=composition_view_model(project,gid)
                        rows=[v['timelineStart'] for v in models[gid]['views'] if v['clipId']==clip['clipId']]
                        if rows:visible[clip['clipId']]=min(rows)
            targets.sort(key=lambda c:(visible.get(c['clipId'],_float(c.get('timelineStart'),0)),int(c.get('order') or 0),c['clipId']))
            if self.mode=='distribute':
                values=[poses[c['clipId']]['center'][axis_index] for c in targets];low,high=min(values),max(values)
                if high-low<1e-9:low,high=0.0,1.0
                values=[low+i*(high-low)/(len(targets)-1) for i in range(len(targets))]
            else:
                values=[(pose['box'][axis_index]/2 if self.mode=='start' else 1-pose['box'][axis_index]/2 if self.mode=='end' else .5) for pose in (poses[c['clipId']] for c in targets)]
            # Validate every target and stage every patch before the single save.
            for clip,value in zip(targets,values,strict=True):
                suite._patch_clip_in_project(project,clip['clipId'],ClipPatch(expectedRevision=revision,
                    **alignment_patch(clip,poses[clip['clipId']],self.axis,value)))
            return suite._decorate_project(suite._save_project(project))


@dataclass
class AddMarkerCommand(EditCommand):
    time: float = 0.0
    marker_label: str = ""
    label: str = "Adicionar marcador"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.add_marker(
            project_id,
            MarkerCreate(
                expectedRevision=revision,
                time=max(0.0, float(self.time)),
                label=self.marker_label or None,
            ),
        )


@dataclass
class RemoveMarkerCommand(EditCommand):
    marker_id: str = ""
    label: str = "Remover marcador"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        return suite.remove_marker(project_id, self.marker_id, revision)


@dataclass
class PatchMarkerCommand(EditCommand):
    """Item 22: editar um marcador (nome, cor, tipo, descricao, duracao)."""

    marker_id: str = ""
    fields: Dict[str, Any] = field(default_factory=dict)
    label: str = "Editar marcador"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        from .common import MarkerPatch

        payload = dict(self.fields)
        payload["expectedRevision"] = revision
        return suite.patch_marker(project_id, self.marker_id, MarkerPatch(**payload))


@dataclass
class SetRegionCommand(EditCommand):
    region_in: Optional[float] = None
    region_out: Optional[float] = None
    label: str = "Regiao In/Out"

    def run(self, suite: Any, project_id: str, revision: int) -> Any:
        # Item 364: `RegionPatch` trata None como "apaga". Um comando que
        # mexe SO no In (ou so no Out) enviaria None para o outro ponto e
        # apagaria a marca existente — I e depois O deixava só o O, e a
        # regiao nunca fechava. O comando le o ponto atual e mantem o que
        # nao foi mexido; os DOIS None continuam sendo o `clearRegion`.
        region_in, region_out = self.region_in, self.region_out
        if region_in is None or region_out is None:
            atual = suite.get_project(project_id).get("region")
            atual = atual if isinstance(atual, dict) else {}
            if not (region_in is None and region_out is None):
                if region_in is None:
                    region_in = atual.get("in")
                else:
                    region_out = atual.get("out")
        return suite.set_region(
            project_id,
            RegionPatch(
                expectedRevision=revision,
                regionIn=region_in,
                regionOut=region_out,
            ),
        )


@dataclass
class ApplyMulticamCommand(EditCommand):
    source_id: str = ""
    cuts: List[Dict[str,Any]] = field(default_factory=list)
    track_id: Optional[str] = None
    audio_track_id: Optional[str] = None
    at_seconds: Optional[float] = None
    audio_mode: Optional[str] = None
    label: str = "Aplicar cortes multicam"

    def run(self,suite,project_id,revision):
        return suite.multicam_cut(project_id,MulticamCut(expectedRevision=revision,multicamId=self.source_id,
            cuts=self.cuts,trackId=self.track_id,audioTrackId=self.audio_track_id,atSeconds=self.at_seconds,audioMode=self.audio_mode))


@dataclass
class SetMulticamCommand(EditCommand):
    source_id: str = ""
    changes: Dict[str,Any] = field(default_factory=dict)
    label: str = "Ajustar sincronização e áudio multicam"

    def run(self,suite,project_id,revision):
        return suite.patch_multicam(project_id,self.source_id,MulticamPatch(expectedRevision=revision,**self.changes))


class EditCommandManager:
    """Executa comandos sob o guarda-chuva do historico.

    Nao guarda estado do projeto: pega a revisao na hora. Snapshot, leitura,
    mutacao e registro no historico usam o mesmo RLock da suite, para que
    commits de cache e outras telas nao entrem no meio da operacao.
    """

    def __init__(self, suite: Any, history: Any) -> None:
        self._suite = suite
        self._history = history

    def execute(
        self,
        project_id: str,
        command: EditCommand,
        *,
        revision: Optional[int] = None,
    ) -> Any:
        if not project_id:
            raise EditCommandError("Abra um projeto antes de editar.")
        with self._suite.lock:
            from .audio_mix_edit import AudioMixCommand, capture_mix, prepare_mix
            library_command = isinstance(command, (SetAssetOrganizationCommand, ChangeBinCommand))
            if isinstance(command, AudioMixCommand):
                project = self._suite._load_project(project_id)
                prepare_mix(self._suite, project)
                before = {'revision': int(project.get('revision') or 0),
                          'audioMixCapture': capture_mix(project)}
            elif library_command:
                from .media_org import capture_library_organization
                project = self._suite.get_project(project_id)
                before = {'revision': int(project.get('revision') or 0),
                          'libraryCapture': capture_library_organization(project)}
            elif isinstance(command, SetCaptionStyleCommand) and (command.default or command.apply_all):
                from .caption_edit import capture_default
                project=self._suite.get_project(project_id)
                before=self._history.capture(self._suite,project_id) if command.apply_all else {'revision':int(project.get('revision') or 0)}
                before['captionDefaultCapture']=capture_default(project)
            elif isinstance(command, SetGradeCommand):
                from .grade_edit import capture_grade
                project=self._suite.get_project(project_id)
                before={'revision':int(project.get('revision') or 0),'gradeCapture':capture_grade(project)}
            elif isinstance(command, SetMasterEffectsCommand):
                from .effect_stack import master_effect_state
                project=self._suite.get_project(project_id)
                before={'revision':int(project.get('revision') or 0),
                        'masterEffectsCapture':{'assetId':command.asset_id,
                            'state':master_effect_state(project,command.asset_id)}}
            elif isinstance(command, SetMulticamCommand):
                from .multicam_edit import capture_source
                before=capture_source(self._suite,project_id,command.source_id)
            elif isinstance(command, UnlinkSourceAVCommand):
                from .av_links import capture_unlink_history
                project = self._suite._load_project(project_id)
                before = {'revision': int(project.get('revision') or 0),
                          'avUnlinkCapture': capture_unlink_history(project, command.clip_id)}
            else:
                before = self._history.capture(self._suite, project_id)
            if isinstance(command, RemoveAssetCommand):
                before['mediaChange'] = {'assetId': command.asset_id, 'present': True}
            if 'selectionState' not in before:
                before['selectionState'] = self._history.capture_selection(self._suite, project_id)
            if revision is not None:
                current = int(revision)
            elif library_command:
                current = int(before['revision'])
            else:
                # Preserve the existing timeline/cache transaction read.
                current = int(self._suite.get_project(project_id).get('revision') or 0)
            result = command.run(self._suite, project_id, current)
            token = getattr(command, 'gesture_token', None)
            options = {'gesture_token': token} if token else {}
            command.history_group = self._history.commit(
                self._suite, project_id, command.label, before, command.coalesce_key, **options
            )
            return result

    def undo(self, project_id: str) -> Dict[str, Any]:
        with self._suite.lock:
            return self._history.undo(self._suite, project_id)

    def redo(self, project_id: str) -> Dict[str, Any]:
        with self._suite.lock:
            return self._history.redo(self._suite, project_id)

    def can_undo(self, project_id: str) -> bool:
        return bool(self._history.can_undo(project_id))

    def can_redo(self, project_id: str) -> bool:
        return bool(self._history.can_redo(project_id))

    def describe_stack(self, project_id: str) -> List[Dict[str, Any]]:
        """Rotulos do que esta na pilha (para o painel de depuracao)."""
        stack = getattr(self._history, "_undo", None)
        if not isinstance(stack, dict):
            return []
        groups: Iterable[Dict[str, Any]] = stack.get(project_id, []) or []
        return [
            {
                "label": str(group.get("label") or ""),
                "revision": (group.get("after") or {}).get("revision"),
            }
            for group in groups
        ]

    def states(self, project_id: str) -> Dict[str, Any]:
        """Item 294: linha do tempo de estados (para o painel de Historico)."""
        return self._history.states(project_id)

    def library_only_between(self, project_id: str, index: int) -> bool:
        return self._history.library_only_between(project_id, index)

    def jump_to(self, project_id: str, index: int) -> Dict[str, Any]:
        """Item 294: salta para um estado pelo indice (desfaz/refaz)."""
        with self._suite.lock:
            return self._history.jump_to(self._suite, project_id, index)


@dataclass
class AutoReframeCommand(EditCommand):
    clip_id: str = ""
    trajectory: Dict[str, Any] = field(default_factory=dict)
    context: Optional[Dict[str, Any]] = None
    label: str = "Auto Reframe"

    def run(self, suite, project_id, revision):
        return suite.apply_auto_reframe(project_id, self.clip_id, self.trajectory, revision, self.context)


@dataclass
class MotionAnalysisCommand(EditCommand):
    clip_id: str = ""
    trajectory: Dict[str, Any] = field(default_factory=dict)
    context: Optional[Dict[str, Any]] = None
    label: str = "Estabilização de movimento"

    def run(self, suite, project_id, revision):
        return suite.apply_motion_analysis(project_id,self.clip_id,self.trajectory,revision,self.context)


@dataclass
class MaskTrackingCommand(EditCommand):
    clip_id: str = ""
    tracking: Dict[str, Any] = field(default_factory=dict)
    context: Optional[Dict[str, Any]] = None
    label: str = "Máscara rastreada"

    def run(self, suite, project_id, revision):
        from .mask_tracking import apply
        return apply(suite,project_id,self.clip_id,self.tracking,revision,self.context)
