"""Operacoes de edicao classicas (itens 298, 323, 331/332).

- **Slip** (323): desliza a janela de FONTE do clipe sem mexer na timeline.
- **Nudge** (331/332): move um ou mais clipes por um delta de tempo.
- **Group/Ungroup** (298): clipes com o mesmo `groupId` formam um conjunto.

Tudo no nucleo: revisao atomica, nunca levanta por valor esquisito (faz
clamp). A UI apenas chama.
"""

from __future__ import annotations

import uuid
import math

from .common import *  # noqa: F401,F403
from .render_graph import (
    clip_output_duration as _out_dur,
    normalize_speed as _norm_speed,
)

__all__ = ["TrimOpsMixin"]

_MIN_DURACAO = 0.04
# Item 97: cada metade do clipe (antes/depois do congelamento) precisa ter
# um minimo; abaixo disso o corte nao vale.
_MIN_SEG = 0.1
_MAX_CLIPS = 2000


def _frozen_source_start(suite, project, clip, desired, limit, *, cancelled=None):
    """A held image consumes one observed frame, not its held duration."""
    from fractions import Fraction
    from .frame_index import BoundedFrameProbe, FrameProbeError
    from .frame_sampling import _nearest
    from .render_graph import fmt

    target = min(max(0.0, round(desired, 6)), max(0.0, limit-0.000001))
    try:
        start = max(Fraction(0), Fraction(str(target))-1)
        observed = BoundedFrameProbe(suite.ffprobe).read(
            suite._asset_local_path(project, clip['assetId']), start, start+2, cancelled=cancelled)
        threshold = _nearest(Fraction(fmt(target))/observed.time_base)*observed.time_base
        if any(p >= threshold for p in observed.decoder_pts):
            return target
        if observed.reached_eof and observed.decoder_pts:
            last = observed.decoder_pts[-1]
            # Never round beyond the last physical image into an empty trim.
            return min(target, max(0.0, (last*1000000).__floor__()/1000000))
        raise FrameProbeError('Nenhum quadro observado para o congelamento.')
    except (FrameProbeError, OSError, ValueError) as exc:
        raise EditorSuiteError('SLIP_FRAME_UNAVAILABLE',
            'Não foi possível localizar o quadro congelado na fonte.', 422) from exc


def _lane(clip: Dict[str, Any]) -> str:
    return str(clip.get("trackId") or clip.get("track") or "")


def _textual(clip: Dict[str, Any]) -> bool:
    return str(clip.get("track") or "") in ("text", "caption")


def _alvo_editavel(suite, project: Dict[str, Any], clip_id: str) -> List[Dict[str, Any]]:
    """Membros do alvo logico, com recusa de trava -- mesma politica do Slip.

    Sem isto os comandos temporais ignoravam cadeado e mexiam em **um** membro
    do par A/V; a gravacao seguinte reprovava a relacao publica e o usuario
    recebia `INVALID_AV_LINK`, que fala do vinculo e nao do que aconteceu.
    """
    from .av_links import _editable, relation

    members = relation(project, clip_id)
    _editable(suite, project, members)
    return members


def _resize_window(suite, project, clip, output_duration, edge, code):
    """Use the trim engine's source map and curve slicing for every edge edit."""
    from .keyframes import slice_keyframes
    if output_duration < _MIN_DURACAO or not math.isfinite(output_duration):
        raise EditorSuiteError(code, 'O ajuste deixaria o clipe curto demais.', 422)
    old = _out_dur(clip)
    head, tail = (old-output_duration, old) if edge == 'start' else (0.0, output_duration)
    asset = next((a for a in project.get('assets', []) if a.get('assetId') == clip.get('assetId')), {})
    timeless = _textual(clip) or asset.get('kind') == 'image'
    if timeless:
        clip['keyframes'] = slice_keyframes(clip.get('keyframes'), head, tail)
        clip['duration'] = clip['sourceEnd'] = round(output_duration, 6)
        clip['sourceStart'] = 0.0
    else:
        lo, hi = suite._trim_output_limits(project, clip)
        if head < lo-1e-6 or tail > hi+1e-6:
            raise EditorSuiteError(code, 'Não há mídia suficiente nas bordas da fonte.', 422)
        suite._trim_source_window(clip, head, tail)
    normalized = suite._normalize_clip(project, clip)
    clip.clear()
    clip.update(normalized)


def _resize_end(suite, project, clip, out_dur, code):
    _resize_window(suite, project, clip, out_dur, 'end', code)


def _resize_start(suite, project, clip, out_dur, code):
    _resize_window(suite, project, clip, out_dur, 'start', code)


def _estender_membro(suite, project, clip, destino, edge):
    start = _float(clip.get('timelineStart'), 0.0)
    old_end = start + _out_dur(clip)
    duration = old_end-destino if edge == 'start' else destino-start
    _resize_window(suite, project, clip, duration, edge, 'INVALID_EXTEND')
    if edge == 'start':
        clip['timelineStart'] = round(destino, 6)


class TrimOpsMixin:
    def slip_clip(
        self, project_id: str, clip_id: str, spec: ClipSlip, *, frozen_admission=None
    ) -> Dict[str, Any]:
        """Item 323: move a fonte por `delta`, mantendo tempo e duracao."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clip = next(
                (c for c in project.get("clips", []) if c.get("clipId") == clip_id),
                None,
            )
            if clip is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            track = str(clip.get("track") or "")
            if track not in ("video", "voice", "music", "sfx", "overlay"):
                raise EditorSuiteError(
                    "SLIP_REQUIRES_MEDIA", "Slip so vale para clipes de midia.", 422
                )
            from .av_links import _editable, relation

            members = relation(project, clip_id)
            _editable(self, project, members)
            fonte = max(0.05, self._clip_source_limit(project, clip))
            inicio = _float(clip.get("sourceStart"), 0.0)
            fim = _float(clip.get("sourceEnd"), inicio + _float(clip.get("duration"), 0.0))
            duracao = max(_MIN_DURACAO, fim - inicio)
            novo_inicio = inicio + _float(spec.delta, 0.0)
            if novo_inicio < 0.0:
                novo_inicio = 0.0
            asset = next((a for a in project.get('assets', [])
                          if a.get('assetId') == clip.get('assetId')), {})
            if clip.get('freeze') and asset.get('kind') == 'video' and not clip.get('sequenceId'):
                if frozen_admission is None:
                    novo_inicio = _frozen_source_start(self, project, clip, novo_inicio, fonte)
                else:
                    from .frozen_slip import FrozenSlipAdmission
                    if not isinstance(frozen_admission,FrozenSlipAdmission):
                        raise EditorSuiteError('SLIP_FRAME_STALE','Consulta de quadro inválida.',409)
                    novo_inicio = frozen_admission.resolve(self,project,clip,novo_inicio,fonte)
            elif novo_inicio + duracao > fonte:
                novo_inicio = max(0.0, fonte - duracao)
            from .video_sampling import shift_sampling_window
            novo_inicio = round(novo_inicio, 6)
            for member in members:
                shift_sampling_window(member, novo_inicio-_float(member.get('sourceStart'), 0.0))
                member["sourceStart"] = novo_inicio
                member["sourceEnd"] = round(novo_inicio + duracao, 6)
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved), "sourceStart": clip["sourceStart"]}

    def nudge_clips(self, project_id: str, spec: ClipNudge) -> Dict[str, Any]:
        """Move on the ruler; validate the whole selection before one save."""
        delta = _float(spec.delta, 0.0)
        from .selection_edit import expand_selection
        from .av_links import _editable
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            ids = expand_selection(project,list(dict.fromkeys(spec.clipIds)))
            members=[c for c in project['clips'] if c['clipId'] in ids]
            _editable(self,project,members)
            if delta == 0:
                return {'project':self._decorate_project(project),'moved':0}
            if any(c.get('compositionGroupIds') for c in members):
                from .projected_move import prepare_projected_move,apply_projected_move
                plan=prepare_projected_move(self,project,ids,ids[0])
                project=apply_projected_move(self,project,plan,delta)
                movidos=len(ids)
            else:
                # Independently selected clips keep the legacy clamp-to-zero.
                # Linked/grouped clips share one correction, preserving sync.
                by_id={c['clipId']:c for c in members};pending=set(ids);movidos=0
                while pending:
                    component=expand_selection(project,[next(iter(pending))])
                    local=[by_id[cid] for cid in component]
                    actual=max(delta,-min(float(c['timelineStart']) for c in local))
                    for clip in local:
                        if actual != 0:
                            clip['timelineStart']=max(0,float(clip['timelineStart'])+actual)
                            movidos+=1
                    pending.difference_update(component)
                if not movidos:
                    return {'project':self._decorate_project(project),'moved':0}
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved), "moved": movidos}

    def group_clips(self, project_id: str, spec: ClipGroup) -> Dict[str, Any]:
        from .selection_edit import group
        return group(self, project_id, spec)

    def ungroup_clips(self, project_id: str, spec: ClipGroup) -> Dict[str, Any]:
        from .selection_edit import group
        return group(self, project_id, spec, ungroup=True)

    def roll_clip(
        self, project_id: str, clip_id: str, spec: ClipRoll
    ) -> Dict[str, Any]:
        """Item 320: move o corte entre este clipe e o vizinho seguinte."""
        delta = _float(spec.delta, 0.0)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._roll_in_project(project,clip_id,delta)
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved)}

    def _roll_in_project(self,project,clip_id,delta,*,neighbor_ids=None):
        clips = project.get("clips", [])
        esquerda = next((c for c in clips if c.get("clipId") == clip_id), None)
        if esquerda is None:
            raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
        alvo = _alvo_editavel(self, project, clip_id)
        lane = _lane(esquerda)
        limite = _float(esquerda.get("timelineStart"), 0.0) + _out_dur(esquerda)
        direita = next(
            (
                c
                for c in clips
                if c is not esquerda
                and _lane(c) == lane
                    and (neighbor_ids is None or c['clipId'] in neighbor_ids)
                and abs(_float(c.get("timelineStart"), 0.0) - limite) < 0.03
            ),
            None,
        )
        if direita is None:
            raise EditorSuiteError(
                "ROLL_NO_NEIGHBOR",
                "Nao ha clipe vizinho para o rolling edit.",
                422,
            )
        vizinho = _alvo_editavel(self, project, str(direita.get("clipId") or ""))
        if neighbor_ids is not None:
            if any(c['clipId'] not in neighbor_ids for c in alvo+vizinho):
                raise EditorSuiteError('COMPOSITION_AV_CROSSING','O par A/V cruza a fonte da composição.')
            candidates=[c for c in clips if c is not esquerda and _lane(c)==lane and c['clipId'] in neighbor_ids
                        and abs(_float(c.get('timelineStart'),0)-limite)<.03]
            if len(candidates)!=1:
                raise EditorSuiteError('ROLL_AMBIGUOUS','Há mais de um vizinho neste corte.')
            from .video_sampling import ensure_sampling_window
            for c in alvo+vizinho:ensure_sampling_window(c)
        esq_out = _out_dur(esquerda) + delta
        dir_out = _out_dur(direita) - delta
        if esq_out < _MIN_DURACAO or dir_out < _MIN_DURACAO:
            raise EditorSuiteError(
                "INVALID_ROLL", "O rolling deixaria um clipe curto demais.", 422
            )
        # O alvo inteiro acompanha a janela; o vizinho e o par dele andam
        # juntos, para nenhum membro sair de sincronia com o parceiro.
        for membro in alvo:
            _resize_end(self, project, membro, esq_out, 'INVALID_ROLL')
        for membro in vizinho:
            _resize_start(self, project, membro, dir_out, 'INVALID_ROLL')
            membro["timelineStart"] = round(limite + delta, 6)

    def slide_clip(
        self, project_id: str, clip_id: str, spec: ClipSlide
    ) -> Dict[str, Any]:
        """Item 324: desliza o clipe no tempo; os vizinhos acompanham."""
        delta = _float(spec.delta, 0.0)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._slide_in_project(project,clip_id,delta)
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved)}

    def _slide_in_project(self,project,clip_id,delta,*,neighbor_ids=None):
        clips = project.get("clips", [])
        clip = next((c for c in clips if c.get("clipId") == clip_id), None)
        if clip is None:
            raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
        alvo = _alvo_editavel(self, project, clip_id)
        inicio = _float(clip.get("timelineStart"), 0.0)
        outd = _out_dur(clip)
        novo_inicio = inicio + delta
        # Os vizinhos sao POR FAIXA CONCRETA: cada membro do alvo tem a sua,
        # e o par de cada vizinho acompanha. Procurar so na faixa do clipe
        # escolhido deixaria o audio do par para tras.
        ids_alvo = {str(m.get("clipId") or "") for m in alvo}
        anteriores: List[Dict[str, Any]] = []
        seguintes: List[Dict[str, Any]] = []
        vistos: set = set()
        for membro in alvo:
            lane = _lane(membro)
            m_inicio = _float(membro.get("timelineStart"), 0.0)
            m_fim = m_inicio + _out_dur(membro)
            for c in clips:
                cid = str(c.get("clipId") or "")
                if neighbor_ids is not None and cid not in neighbor_ids:
                    continue
                if cid in ids_alvo or cid in vistos or _lane(c) != lane:
                    continue
                c_inicio = _float(c.get("timelineStart"), 0.0)
                c_fim = c_inicio + _out_dur(c)
                if abs(c_fim - m_inicio) < 0.03:
                    anteriores.append(c)
                    vistos.add(cid)
                elif abs(c_inicio - m_fim) < 0.03:
                    seguintes.append(c)
                    vistos.add(cid)
        if neighbor_ids is not None:
            for member in alvo:
                if (sum(_lane(c)==_lane(member) for c in anteriores)!=1
                        or sum(_lane(c)==_lane(member) for c in seguintes)!=1):
                    raise EditorSuiteError('SLIDE_NO_NEIGHBOR','O Slide exige dois vizinhos contíguos e únicos na fonte.')
        if not anteriores and novo_inicio < 0.0:
            novo_inicio = 0.0
        grupos_ant: List[tuple] = []
        for c in anteriores:
            ant_out = _out_dur(c) + delta
            if ant_out < _MIN_DURACAO:
                raise EditorSuiteError(
                    "INVALID_SLIDE", "O slide deixaria o clipe anterior curto demais.", 422
                )
            grupos_ant.append((_alvo_editavel(self, project, str(c.get("clipId") or "")), ant_out))
        grupos_seg: List[tuple] = []
        for c in seguintes:
            seg_out = _out_dur(c) - delta
            if seg_out < _MIN_DURACAO:
                raise EditorSuiteError(
                    "INVALID_SLIDE", "O slide deixaria o clipe seguinte curto demais.", 422
                )
            grupos_seg.append((_alvo_editavel(self, project, str(c.get("clipId") or "")), seg_out))
        if neighbor_ids is not None:
            groups=[alvo,*[g for g,_ in grupos_ant],*[g for g,_ in grupos_seg]]
            if any(c['clipId'] not in neighbor_ids for g in groups for c in g):
                raise EditorSuiteError('COMPOSITION_AV_CROSSING','O par A/V cruza a fonte da composição.')
            grupos_ant=list({frozenset(c['clipId'] for c in g):(g,d) for g,d in grupos_ant}.values())
            grupos_seg=list({frozenset(c['clipId'] for c in g):(g,d) for g,d in grupos_seg}.values())
            from .video_sampling import ensure_sampling_window
            for g in groups:
                for c in g:ensure_sampling_window(c)
        for grupo, ant_out in grupos_ant:
            for membro in grupo:
                _resize_end(self, project, membro, ant_out, 'INVALID_SLIDE')
        for grupo, seg_out in grupos_seg:
            for membro in grupo:
                _resize_start(self, project, membro, seg_out, 'INVALID_SLIDE')
                membro["timelineStart"] = round(novo_inicio + outd, 6)
        for membro in alvo:
            membro["timelineStart"] = round(novo_inicio, 6)

    def extend_clip(
        self, project_id: str, clip_id: str, spec: ClipExtend
    ) -> Dict[str, Any]:
        """Item 333: estende uma borda do clipe ate `toSeconds`."""
        destino = _float(spec.toSeconds, 0.0)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clip = next(
                (c for c in project.get("clips", []) if c.get("clipId") == clip_id),
                None,
            )
            if clip is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            alvo = _alvo_editavel(self, project, clip_id)
            for membro in alvo:
                _estender_membro(self, project, membro, destino, spec.edge)
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved)}

    def rate_stretch(
        self, project_id: str, clip_id: str, spec: ClipRateStretch
    ) -> Dict[str, Any]:
        """Item 321: velocidade para o clipe encaixar numa duracao alvo.

        `speed` e campo COMPARTILHADO da relacao A/V: aplicar so num membro
        reprovaria o vinculo. O alvo logico inteiro recebe a mesma velocidade,
        e a duracao de saida dos dois muda junto.

        Ripple das trilhas seguintes continua fora deste comando: encurtar ou
        alongar a saida sem deslocar os vizinhos e o comportamento historico, e
        mudar isso e um contrato novo (nao um reparo).
        """
        alvo_duracao = _float(spec.targetDuration, 0.0)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            velocidade = self._rate_stretch_in_project(project,clip_id,alvo_duracao)
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved), "speed": velocidade}

    def _rate_stretch_in_project(self,project,clip_id,alvo_duracao):
        clip = next(
            (c for c in project.get("clips", []) if c.get("clipId") == clip_id),
            None,
        )
        if clip is None:
            raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
        alvo = _alvo_editavel(self, project, clip_id)
        if any(_textual(membro) for membro in alvo):
            raise EditorSuiteError(
                "RATE_STRETCH_REQUIRES_MEDIA",
                "Rate stretch so vale para clipes de midia.",
                422,
            )
        from .render_graph import normalize_speed_ramp
        old_duration = _out_dur(clip)
        if old_duration <= 0 or alvo_duracao <= 0 or not math.isfinite(alvo_duracao):
            raise EditorSuiteError('INVALID_DURATION', 'Duração alvo inválida.', 422)
        factor = old_duration/alvo_duracao
        for membro in alvo:
            if membro.get('freeze'):
                raise EditorSuiteError('RATE_STRETCH_REQUIRES_MEDIA', 'Use a duração do quadro congelado, não sua velocidade.', 422)
            ramp = normalize_speed_ramp(membro.get('speedRamp'), membro.get('speed'))
            rates = [p['speed'] for p in ramp] if len(ramp)>=2 else [_norm_speed(membro.get('speed'))]
            if any(rate*factor < .1-1e-9 or rate*factor > 16+1e-9 for rate in rates):
                raise EditorSuiteError('INVALID_SPEED', 'A duração exige uma velocidade fora de 0,1–16×.', 422)
            from .video_sampling import stretch_sampling_window
            stretch_sampling_window(membro, factor)
            membro['speed'] = rates[0]*factor
            if len(ramp)>=2:
                membro['speedRamp'] = [dict(p,t=p['t']/factor,speed=p['speed']*factor) for p in ramp]
            membro['keyframes'] = {prop:[dict(point,t=point['t']/factor) for point in points]
                                   for prop,points in (membro.get('keyframes') or {}).items()}
            normalized = self._normalize_clip(project, membro)
            membro.clear()
            membro.update(normalized)
        velocidade = clip['speed']
        return velocidade

    def assume_frame_rate(
        self, project_id: str, clip_id: str, spec: ClipAssumeFrameRate
    ) -> Dict[str, Any]:
        """Item 337: interpreta o clipe a `fps`, virando slow/fast motion.

        60 fps interpretado como 24 fps: speed = 24/60 = 0.4 (2.5x mais longo).
        """
        alvo = _float(spec.fps, 0.0)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clip = next(
                (c for c in project.get("clips", []) if c.get("clipId") == clip_id),
                None,
            )
            if clip is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            if _textual(clip):
                raise EditorSuiteError(
                    "INTERPRET_REQUIRES_MEDIA",
                    "Interpretar taxa de quadros so vale para midia.",
                    422,
                )
            asset = self._asset(project, str(clip.get("assetId") or ""))
            fonte = _float(asset.get("fps"), 0.0)
            if fonte <= 0.0:
                raise EditorSuiteError(
                    "ASSET_FPS_UNKNOWN",
                    "O arquivo nao informa a taxa de quadros original.",
                    422,
                )
            velocidade = max(0.1, min(16.0, alvo / fonte))
            clip["speed"] = round(velocidade, 6)
            clip["interpretFps"] = round(alvo, 6)
            saved = self._save_project(project)
        return {
            "project": self._decorate_project(saved),
            "speed": clip["speed"],
            "sourceFps": fonte,
        }

    def synchronize_clips(self, project_id: str, spec: ClipSync) -> Dict[str, Any]:
        """Item 335: alinha os clipes (inicio/fim) na referencia mais extrema."""
        ids = {str(cid) for cid in spec.clipIds if str(cid)}
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            clips = [
                c
                for c in project.get("clips", [])
                if str(c.get("clipId") or "") in ids
            ]
            if len(clips) < 2:
                raise EditorSuiteError(
                    "SYNC_REQUIRES_TWO", "Selecione ao menos dois clipes.", 422
                )
            if spec.mode == "start":
                base = min(_float(c.get("timelineStart"), 0.0) for c in clips)
                for clip in clips:
                    clip["timelineStart"] = round(base, 6)
            else:
                base = max(
                    _float(c.get("timelineStart"), 0.0) + _out_dur(c) for c in clips
                )
                for clip in clips:
                    clip["timelineStart"] = round(max(0.0, base - _out_dur(clip)), 6)
            saved = self._save_project(project)
        return {"project": self._decorate_project(saved), "aligned": len(clips)}

    def add_frame_hold(
        self, project_id: str, clip_id: str, spec: ClipFrameHold
    ) -> Dict[str, Any]:
        """Item 97: insere um segmento CONGELADO no meio do clipe.

        Divide o clipe no ponto pedido e coloca entre as metades um trecho com
        `freeze` (o mesmo quadro) pela duracao escolhida. O que vinha depois na
        MESMA faixa e empurrado para a frente, senao o trecho novo ficaria por
        cima do material seguinte.
        """
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            index = next(
                (
                    i
                    for i, c in enumerate(project.get("clips", []))
                    if c.get("clipId") == clip_id
                ),
                -1,
            )
            if index < 0:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            clip = project["clips"][index]
            if bool(clip.get("locked", False)):
                raise EditorSuiteError(
                    "CLIP_LOCKED",
                    "Clipe travado: destrave no Inspector para editar.",
                )
            if len(project.get("clips", [])) + 2 > _MAX_CLIPS:
                raise EditorSuiteError(
                    "TOO_MANY_CLIPS", "Este projeto chegou ao limite de clipes."
                )
            if str(clip.get("track") or "") != "video" or _textual(clip):
                raise EditorSuiteError(
                    "FRAME_HOLD_REQUIRES_VIDEO",
                    "Congelar um quadro so vale para clipes de video.",
                    422,
                )
            start = _float(clip.get("timelineStart"), 0.0)
            total = _out_dur(clip)
            offset = _float(spec.atSeconds, 0.0) - start
            if offset <= _MIN_SEG or offset >= total - _MIN_SEG:
                raise EditorSuiteError(
                    "INVALID_HOLD_POINT",
                    "Escolha um ponto no meio do clipe para o congelamento.",
                    422,
                )
            hold_seconds = max(_MIN_SEG, _float(spec.duration, 1.0))
            if start + total + hold_seconds > 86400.0:
                raise EditorSuiteError(
                    "INVALID_HOLD_POINT", "O congelamento ultrapassa o limite.", 422
                )
            speed = _norm_speed(clip.get("speed"))
            source_start = _float(clip.get("sourceStart"), 0.0)
            source_end = _float(clip.get("sourceEnd"), source_start + total * speed)
            frame = source_start + offset * speed

            head = _clone(clip)
            hold = _clone(clip)
            tail = _clone(clip)

            head["sourceEnd"] = round(frame, 6)
            head["duration"] = round(offset * speed, 6)

            hold["clipId"] = uuid.uuid4().hex
            hold["freeze"] = True
            hold["reverse"] = False
            hold["speed"] = 1.0
            hold.pop("speedRamp", None)
            hold["sourceStart"] = round(frame, 6)
            hold["sourceEnd"] = round(frame + hold_seconds, 6)
            hold["duration"] = round(hold_seconds, 6)
            hold["timelineStart"] = round(start + offset, 6)
            hold["order"] = int(clip.get("order") or 0) + 1
            hold["transitionIn"] = None

            tail["clipId"] = uuid.uuid4().hex
            tail["sourceStart"] = round(frame, 6)
            tail["sourceEnd"] = round(source_end, 6)
            tail["duration"] = round(max(_MIN_SEG, source_end - frame), 6)
            tail["timelineStart"] = round(start + offset + hold_seconds, 6)
            tail["order"] = int(clip.get("order") or 0) + 2
            tail["transitionIn"] = None

            for novo in (hold, tail):
                novo["createdAt"] = _now_iso()
                for key in ("captionJobId", "captionSource", "generatedBy"):
                    novo.pop(key, None)

            lane = _lane(clip)
            fim_original = start + total
            for outro in project.get("clips", []):
                if outro is clip:
                    continue
                if _lane(outro) != lane:
                    continue
                atual = _float(outro.get("timelineStart"), 0.0)
                if atual >= fim_original - 1e-6:
                    outro["timelineStart"] = round(atual + hold_seconds, 6)

            head = self._normalize_clip(project, head)
            hold = self._normalize_clip(project, hold)
            tail = self._normalize_clip(project, tail)
            project["clips"][index] = head
            project["clips"].extend([hold, tail])
            saved = self._save_project(project)
        return {
            "project": self._decorate_project(saved),
            "clipIds": [head["clipId"], hold["clipId"], tail["clipId"]],
            "holdSeconds": round(hold_seconds, 6),
        }
