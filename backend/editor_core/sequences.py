"""Sequencias (itens 12/13): timeline dentro da timeline.

Um projeto tem uma lista de sequencias e UMA ativa. O topo do projeto
(`clips`/`tracks`/`settings`) e sempre a sequencia ATIVA -- todo o codigo
existente continua valendo para ela. Uma sequencia filha aparece no pai como
um clipe ANINHADO (`sequenceId` em vez de `assetId`). O render compoe a filha
como fonte do pai; a projecao inline permanece para edicao/achatar.

Operacoes: criar, abrir (trocar a ativa), renomear, apagar, aninhar (os clipes
selecionados viram uma filha) e achatar (o inverso do aninhar).
"""

from __future__ import annotations

import uuid

from .common import *  # noqa: F401,F403
from .keyframes import slice_keyframes
from .render_graph import clip_output_duration, normalize_speed, normalize_speed_ramp, speed_ramp_segments
from .render_graph import to_output_time
from .render_graph import transition_durations
from .group_composition import (
    COMPOSED_SOURCE_CLOCK,
    ensure_member_storage,
    mapped_flatten_group,
    sequence_source_clock,
)

__all__ = ["SequencesMixin"]


def _ensure_sequences(project: Dict[str, Any]) -> None:
    """Garante `sequences`/`activeSequenceId` e as chaves de cada sequencia.

    NAO mexe no topo: `clips`/`tracks`/`settings` do topo sao autoritativos
    para a sequencia ATIVA (projeto editado a mao continua valendo). Quem
    carrega outra sequencia no topo e `open_sequence`, via
    `_load_sequence_into_top`.
    """
    sequences = project.get("sequences")
    if not isinstance(sequences, list) or not sequences:
        project["sequences"] = [
            {
                "sequenceId": DEFAULT_SEQUENCE_ID,
                "name": "Sequencia principal",
                "clips": project.get("clips") or [],
                "tracks": project.get("tracks") or [],
                "settings": project.get("settings") or {},
                "compositionGroups": project.get("compositionGroups") or [],
            }
        ]
        project["activeSequenceId"] = DEFAULT_SEQUENCE_ID
        return
    ids = [str(seq.get("sequenceId") or "") for seq in sequences]
    active_id = str(project.get("activeSequenceId") or "")
    if active_id not in ids:
        project["activeSequenceId"] = ids[0]
    for seq in sequences:
        seq.setdefault("clips", [])
        seq.setdefault("tracks", [])
        seq.setdefault("settings", {})
        seq.setdefault("compositionGroups", [])


def _load_sequence_into_top(project: Dict[str, Any], sequence_id: str) -> bool:
    """Carrega uma sequencia no topo (`clips`/`tracks`/`settings`)."""
    for seq in project.get("sequences", []):
        if str(seq.get("sequenceId")) == str(sequence_id):
            from .program_source_scope import activate
            activate(project,seq)
            project["clips"] = seq.get("clips") or []
            project["tracks"] = seq.get("tracks") or []
            project["settings"] = seq.get("settings") or project.get("settings") or {}
            project["compositionGroups"] = _clone(seq.get("compositionGroups") or [])
            return True
    return False


def _sync_active_sequence(project: Dict[str, Any]) -> None:
    """Escreve o topo (`clips`/`tracks`/`settings`) de volta na ativa."""
    sequences = project.get("sequences")
    if not isinstance(sequences, list):
        return
    active_id = str(project.get("activeSequenceId") or "")
    for seq in sequences:
        if str(seq.get("sequenceId")) == active_id:
            seq["clips"] = project.get("clips") or []
            seq["tracks"] = project.get("tracks") or []
            seq["settings"] = project.get("settings") or {}
            seq["compositionGroups"] = project.get("compositionGroups") or []
            from .program_source_scope import sync
            sync(project,seq)
            return


class SequencesMixin:
    # -- consultas -------------------------------------------------------
    def list_sequences(self, project_id: str) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            _ensure_sequences(project)
            itens = []
            for seq in project.get("sequences", []):
                itens.append(
                    {
                        "sequenceId": str(seq.get("sequenceId") or ""),
                        "name": str(seq.get("name") or ""),
                        "active": str(seq.get("sequenceId") or "")
                        == str(project.get("activeSequenceId") or ""),
                        "clipCount": len(seq.get("clips") or []),
                        "duration": round(_sequence_duration(seq), 3),
                        "settings": _clone(seq.get("settings") or {}),
                    }
                )
            return {
                "activeSequenceId": project.get("activeSequenceId"),
                "items": itens,
            }

    # -- criar / abrir / renomear / apagar -------------------------------
    def create_sequence(self, project_id: str, spec: SequenceCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_sequences(project)
            _sync_active_sequence(project)
            active = next(
                (
                    seq
                    for seq in project["sequences"]
                    if str(seq.get("sequenceId")) == str(project.get("activeSequenceId"))
                ),
                None,
            )
            nome = str(spec.name or "").strip() or f"Sequencia {len(project['sequences']) + 1}"
            nova = {
                "sequenceId": uuid.uuid4().hex,
                "name": nome[:60],
                "clips": [],
                # A filha herda as faixas e os ajustes da ativa (mesmo quadro).
                "tracks": _clone(active.get("tracks") if active else _default_tracks()),
                "settings": _clone(active.get("settings") if active else project.get("settings") or {}),
            }
            project["sequences"].append(nova)
            return self._decorate_project(self._save_project(project))

    def open_sequence(self, project_id: str, spec: SequenceOpen) -> Dict[str, Any]:
        """Troca a sequencia ativa (topo passa a ser ela)."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_sequences(project)
            _sync_active_sequence(project)
            alvo = str(spec.sequenceId)
            if not any(str(seq.get("sequenceId")) == alvo for seq in project["sequences"]):
                raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Sequencia nao encontrada.", 404)
            project["activeSequenceId"] = alvo
            _load_sequence_into_top(project, alvo)
            return self._decorate_project(self._save_project(project))

    def rename_sequence(
        self, project_id: str, sequence_id: str, spec: SequencePatch
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_sequences(project)
            nome = str(spec.name or "").strip()
            if not nome:
                raise EditorSuiteError("INVALID_NAME", "Informe o nome da sequencia.")
            achou = False
            for seq in project["sequences"]:
                if str(seq.get("sequenceId")) == str(sequence_id):
                    seq["name"] = nome[:60]
                    achou = True
            if not achou:
                raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Sequencia nao encontrada.", 404)
            return self._decorate_project(self._save_project(project))

    def delete_sequence(
        self, project_id: str, sequence_id: str, expected_revision: int
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(expected_revision))
            _ensure_sequences(project)
            _sync_active_sequence(project)
            alvo = str(sequence_id)
            if alvo == str(project.get("activeSequenceId")):
                raise EditorSuiteError(
                    "SEQUENCE_ACTIVE", "Nao da para apagar a sequencia aberta."
                )
            if self._sequence_referenciada(project, alvo):
                raise EditorSuiteError(
                    "SEQUENCE_IN_USE",
                    "A sequencia esta aninhada em outra; achate antes de apagar.",
                )
            if len(project["sequences"]) <= 1:
                raise EditorSuiteError(
                    "SEQUENCE_LAST", "O projeto precisa de ao menos uma sequencia."
                )
            project["sequences"] = [
                seq for seq in project["sequences"] if str(seq.get("sequenceId")) != alvo
            ]
            return self._decorate_project(self._save_project(project))

    def _sequence_referenciada(self, project: Dict[str, Any], sequence_id: str) -> bool:
        for seq in project.get("sequences", []):
            for clip in seq.get("clips") or []:
                if isinstance(clip, dict) and str(clip.get("sequenceId") or "") == sequence_id:
                    return True
        return False

    # -- duplicar / ajustes / indice (itens 171-173) -------------------
    def duplicate_sequence(
        self, project_id: str, spec: SequenceDuplicate
    ) -> Dict[str, Any]:
        """Item 171: copia clipes, faixas e ajustes numa sequencia nova."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_sequences(project)
            _sync_active_sequence(project)
            origem = next(
                (
                    seq
                    for seq in project["sequences"]
                    if str(seq.get("sequenceId")) == str(spec.sequenceId)
                ),
                None,
            )
            if origem is None:
                raise EditorSuiteError(
                    "SEQUENCE_NOT_FOUND", "Sequencia nao encontrada.", 404
                )
            nome = str(spec.name or "").strip() or (
                f"{origem.get('name') or 'Sequencia'} (copia)"
            )
            # A sequence owns more than its clip list: imported/nested local
            # grade, caption style, timecode and buses affect its render too.
            # Clone the complete persisted descriptor so new metadata does
            # not silently disappear when the sequence format grows.
            nova = _clone(origem)
            nova.update(sequenceId=uuid.uuid4().hex, name=nome[:60])
            for clip in nova["clips"]:
                if isinstance(clip, dict):
                    clip["clipId"] = uuid.uuid4().hex
            project["sequences"].append(nova)
            return self._decorate_project(self._save_project(project))

    def update_sequence_settings(
        self, project_id: str, spec: SequenceSettings
    ) -> Dict[str, Any]:
        """Item 172: quadro, fps, sample rate e espaco de cor da sequencia."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_sequences(project)
            _sync_active_sequence(project)
            alvo = next(
                (
                    seq
                    for seq in project["sequences"]
                    if str(seq.get("sequenceId")) == str(spec.sequenceId)
                ),
                None,
            )
            if alvo is None:
                raise EditorSuiteError(
                    "SEQUENCE_NOT_FOUND", "Sequencia nao encontrada.", 404
                )
            settings = alvo.setdefault("settings", {})
            mudou = False
            for campo in ("width", "height", "fps", "sampleRate", "colorSpace"):
                valor = getattr(spec, campo, None)
                if valor is not None:
                    settings[campo] = valor
                    mudou = True
            if not mudou:
                raise EditorSuiteError(
                    "NO_CHANGES", "Nada para alterar nos ajustes.", 422
                )
            if str(project.get("activeSequenceId")) == str(spec.sequenceId):
                project.setdefault("settings", {}).update(settings)
            return self._decorate_project(self._save_project(project))

    def sequence_index(self, project_id: str) -> Dict[str, Any]:
        """Item 173: linhas (sequencia, clipe, trilha, tempo) para a planilha."""
        with self.lock:
            project = self._load_project(project_id)
            _ensure_sequences(project)
            nomes = {
                str(a.get("assetId") or ""): str(a.get("name") or "")
                for a in project.get("assets", [])
            }
            linhas: List[Dict[str, Any]] = []
            for seq in project["sequences"]:
                sid = str(seq.get("sequenceId") or "")
                sname = str(seq.get("name") or "")
                for clip in seq.get("clips") or []:
                    if not isinstance(clip, dict):
                        continue
                    asset_id = str(clip.get("assetId") or "")
                    linhas.append(
                        {
                            "sequenceId": sid,
                            "sequenceName": sname,
                            "clipId": str(clip.get("clipId") or ""),
                            "track": str(clip.get("track") or ""),
                            "name": str(clip.get("label") or clip.get("text") or ""),
                            "assetId": asset_id,
                            "assetName": nomes.get(asset_id, ""),
                            "start": round(_float(clip.get("timelineStart"), 0.0), 3),
                            "duration": round(_float(clip.get("duration"), 0.0), 3),
                            "speed": round(_float(clip.get("speed"), 1.0), 4),
                            "nested": bool(clip.get("sequenceId")),
                        }
                    )
            return {
                "rows": linhas,
                "count": len(linhas),
                "sequences": len(project["sequences"]),
            }

    # -- aninhar (item 12/13) e achatar --------------------------------
    def nest_clips(self, project_id: str, spec: SequenceNest) -> Dict[str, Any]:
        """Os clipes selecionados viram uma sequencia FILHA e sao substituidos
        por um unico clipe aninhado na posicao original (subsequencia)."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_sequences(project)
            _sync_active_sequence(project)
            selected_ids = [str(cid) for cid in spec.clipIds if str(cid)]
            selected = [
                clip
                for clip in project.get("clips", [])
                if str(clip.get("clipId") or "") in selected_ids
            ]
            if not selected:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Nenhum clipe selecionado foi encontrado.", 404)
            from .timeline import _recusa_travado
            for clip in selected:
                _recusa_travado(clip)
            self._edit_track_ids(project, {str(c.get("trackId") or c.get("track")) for c in selected}, False)
            if any(clip.get("sequenceId") for clip in selected):
                raise EditorSuiteError(
                    "SEQUENCE_NESTED_SELECTION",
                    "Nao da para aninhar um clipe que ja e uma sequencia.",
                )
            paths = [list(c.get("compositionGroupIds") or []) for c in selected]
            shared_path = paths[0][:]
            while shared_path and not all(len(p) >= len(shared_path) and p[-len(shared_path):] == shared_path for p in paths):
                shared_path.pop(0)
            if any(paths) and not shared_path:
                raise EditorSuiteError("SEQUENCE_COMPOSITION_SELECTION",
                    "Selecione clipes da mesma composicao herdada para aninhar.")
            inicio = min(_float(clip.get("timelineStart"), 0.0) for clip in selected)
            fim = max(
                _float(clip.get("timelineStart"), 0.0) + clip_output_duration(clip)
                for clip in selected
            )
            if fim - inicio <= 0.04:
                raise EditorSuiteError("INVALID_DURATION", "A selecao nao tem duracao.")
            ativa = next(
                (
                    seq
                    for seq in project["sequences"]
                    if str(seq.get("sequenceId")) == str(project.get("activeSequenceId"))
                ),
                None,
            )
            filha_id = uuid.uuid4().hex
            nome = str(spec.name or "").strip() or f"Sequencia {len(project['sequences']) + 1}"
            filha = {
                "sequenceId": filha_id,
                "name": nome[:60],
                "clips": [
                    {
                        **_clone(clip),
                        "timelineStart": round(
                            _float(clip.get("timelineStart"), 0.0) - inicio, 6
                        ),
                    }
                    for clip in selected
                ],
                "tracks": _clone(project.get("tracks") or []),
                "settings": _clone(project.get("settings") or {}),
            }
            if shared_path:
                definitions = project.get("compositionGroups") or []
                for gid in reversed(shared_path):
                    owner = next(g for g in definitions if g["groupId"] == gid)
                    definitions = owner["sequence"].get("compositionGroups") or []
                filha["compositionGroups"] = _clone(definitions)
                for clip in filha["clips"]:
                    clip["compositionGroupIds"] = clip["compositionGroupIds"][:-len(shared_path)]
                    if not clip["compositionGroupIds"]:
                        clip.pop("compositionGroupIds")
            clock = sequence_source_clock(filha)
            # A compressao de tempo que antes acontecia no grafo do pai
            # passa para a fonte da filha. Eventos externos conservam seu
            # instante visivel; nao deixar um buraco no lugar do xfade.
            def composed_time(moment):
                if moment < inicio:
                    return moment
                if moment >= fim:
                    return round(moment-(fim-inicio)+clock.duration, 6)
                return round(inicio+to_output_time(moment-inicio, clock.time_map), 6)

            if abs(clock.duration-(fim-inicio)) > 1e-6:
                from .group_composition import remember_composition_shifts
                remember_composition_shifts(project)
                for clip in project.get("clips", []):
                    if str(clip.get("clipId") or "") in selected_ids:
                        continue
                    start = _float(clip.get("timelineStart"), 0.0)
                    end = start+clip_output_duration(clip)
                    new_start, new_end = composed_time(start), composed_time(end)
                    changes_extent = clip.get("track") in ("text", "caption", "overlay")
                    if abs(new_start-start) < 1e-6 and (not changes_extent or abs(new_end-end) < 1e-6):
                        continue
                    _recusa_travado(clip)
                    self._edit_track_ids(project, {str(clip.get("trackId") or clip.get("track"))}, False)
                    clip["timelineStart"] = new_start
                    if changes_extent:
                        # Texto e overlay ja usam inicio E fim remapeados no
                        # render; preservar esse mesmo intervalo visivel.
                        self._trim_source_window(clip, 0.0, new_end-new_start)
                for marker in project.get("markers") or []:
                    old_time = _float(marker.get("time"), 0.0)
                    marker["time"] = composed_time(old_time)
                    if marker.get("duration"):
                        marker["duration"] = max(0.0, composed_time(old_time+_float(marker["duration"], 0.0))-marker["time"])
                for key in ("in", "out"):
                    if (project.get("region") or {}).get(key) is not None:
                        project["region"][key] = composed_time(_float(project["region"][key], 0.0))
            # Remove os selecionados da ativa e insere o clipe aninhado.
            project["clips"] = [
                clip
                for clip in project.get("clips", [])
                if str(clip.get("clipId") or "") not in selected_ids
            ]
            # A filha precisa existir ANTES de normalizar o clipe aninhado (o
            # normalizador procura a sequencia para validar ciclo/duracao).
            project["sequences"].append(filha)
            video_track = next(
                (t.get("trackId") for t in project.get("tracks", []) if t.get("kind") == "video"),
                "video",
            )
            first_video = next((c for c in sorted(selected,
                key=lambda c: (_float(c.get("timelineStart"), 0.0), int(c.get("order") or 0)))
                if c.get("track") == "video"), {})
            spans = {c.get("renderSpanId") for c in selected}
            aninhado = self._normalize_clip(
                project,
                {
                    "clipId": uuid.uuid4().hex,
                    "track": "video",
                    "trackId": video_track,
                    "sequenceId": filha_id,
                    "assetId": None,
                    "timelineStart": round(inicio, 6),
                    "duration": clock.duration,
                    "sequenceSourceClock": COMPOSED_SOURCE_CLOCK,
                    "compositionGroupIds": shared_path,
                    "renderSpanId": next(iter(spans)) if len(spans) == 1 else None,
                    "transitionClock": first_video.get("transitionClock"),
                    "transitionIn": next((c.get("transitionIn") for c in sorted(selected,
                        key=lambda c: (_float(c.get("timelineStart"), 0.0), int(c.get("order") or 0)))
                        if c.get("track") == "video"), None),
                    "order": len(project.get("clips", [])),
                    "label": nome[:160],
                    "createdAt": _now_iso(),
                },
            )
            project.setdefault("clips", []).append(aninhado)
            _ = ativa  # a ativa permanece a mesma; a filha nasce separada
            return self._decorate_project(self._save_project(project))

    def flatten_sequence(self, project_id: str, spec: SequenceFlatten) -> Dict[str, Any]:
        """Achata: devolve os clipes da sequencia filha ao pai, deslocados."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_sequences(project)
            _sync_active_sequence(project)
            clip_id = str(spec.clipId)
            aninhado = next(
                (
                    clip
                    for clip in project.get("clips", [])
                    if str(clip.get("clipId") or "") == clip_id
                ),
                None,
            )
            if aninhado is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            from .timeline import _recusa_travado
            _recusa_travado(aninhado)
            self._edit_track_ids(project, {str(aninhado.get("trackId") or aninhado.get("track"))}, False)
            filha_id = str(aninhado.get("sequenceId") or "")
            if not filha_id:
                raise EditorSuiteError(
                    "NOT_NESTED", "Esse clipe nao e uma sequencia aninhada."
                )
            filha = next(
                (seq for seq in project["sequences"] if str(seq.get("sequenceId")) == filha_id),
                None,
            )
            if filha is None:
                raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Sequencia nao encontrada.", 404)
            children = self._composed_sequence_clips(filha) if aninhado.get("sequenceSourceClock") == COMPOSED_SOURCE_CLOCK else filha.get("clips") or []
            whole = (abs(_float(aninhado.get("sourceStart"), 0.0)) < 1e-6
                     and abs(_float(aninhado.get("sourceEnd"), 0.0)-sequence_source_clock(filha).duration) < 1e-6
                     and normalize_speed(aninhado.get("speed")) == 1.0
                     and not aninhado.get("speedRamp") and not aninhado.get("reverse")
                     and not aninhado.get("freeze"))
            needs_mapped = not whole and (
                any(aninhado.get(key) for key in (
                    "freeze", "effects", "audioEffects", "keyframes", "mask", "chromaKey",
                    "visualTransform", "warp", "fillFrame",
                ))
                or bool(filha.get("compositionGroups"))
            )
            if needs_mapped:
                group, projected = mapped_flatten_group(filha, aninhado)
                av_remap: Dict[str, str] = {}
                grp_remap: Dict[str, str] = {}
                for item in projected:
                    if item.get("avLinkId"):
                        item["avLinkId"] = av_remap.setdefault(str(item["avLinkId"]), uuid.uuid4().hex)
                    if item.get("groupId"):
                        item["groupId"] = grp_remap.setdefault(str(item["groupId"]), uuid.uuid4().hex)
                project.setdefault("compositionGroups", []).append(group)
            elif whole:
                # O resultado do grupo continua uma composicao explicita;
                # os membros editaveis sao a unica fonte do seu conteudo.
                gid = uuid.uuid4().hex
                projected = _clone(children)
                for child in projected:
                    child["timelineStart"] = round(_float(child.get("timelineStart"), 0.0)
                                                   +_float(aninhado.get("timelineStart"), 0.0), 6)
                    child["compositionGroupIds"] = [*(child.get("compositionGroupIds") or []), gid]
                project.setdefault("compositionGroups", []).append({
                    "groupId": gid, "name": filha.get("name") or "Composicao herdada",
                    "timelineOrigin": _float(aninhado.get("timelineStart"), 0.0),
                    "firstStart": min((_float(c.get("timelineStart"), 0.0) for c in children), default=0.0),
                    "parent": _clone(aninhado),
                    "sequence": {k: _clone(v) for k, v in filha.items()
                                 if k not in ("clips", "sequenceId", "name")},
                })
            else:
                projected = self._project_sequence_window(aninhado, children)
            first = min((c for c in projected if c.get("track") == "video"),
                        key=lambda c: (_float(c.get("timelineStart"), 0.0), int(c.get("order") or 0)), default=None)
            if first is not None and not whole and not needs_mapped:
                first["transitionIn"] = _clone(aninhado.get("transitionIn"))
                if aninhado.get("transitionClock") == "composed":
                    first["transitionClock"] = "composed"
                else:
                    first.pop("transitionClock", None)
            project["clips"] = [
                clip
                for clip in project.get("clips", [])
                if str(clip.get("clipId") or "") != clip_id
            ]
            for novo in projected:
                novo["clipId"] = uuid.uuid4().hex
                project.setdefault("clips", []).append(
                    self._normalize_clip(project, novo)
                )
            ensure_member_storage(project)
            # Se a filha nao e mais referenciada, some com ela.
            _sync_active_sequence(project)
            if not self._sequence_referenciada(project, filha_id):
                project["sequences"] = [
                    seq
                    for seq in project["sequences"]
                    if str(seq.get("sequenceId")) != filha_id
                ]
            return self._decorate_project(self._save_project(project))

    def patch_composition_group(self, project_id: str, group_id: str, patch: ClipPatch) -> Dict[str, Any]:
        """Edita os atributos que fecham o grupo, com o mesmo normalizador.

        Janela/retiming ainda pertencem ao fluxo de projecao temporal.
        Mover o conjunto desloca sua origem e os membros atomicamente.
        """
        from .group_composition import prepare_flatten_groups,source_canvas_duration
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, patch.expectedRevision)
            from .composition_owner_scope import OwnerScope
            scope=OwnerScope(project,group_id,check_parents=True);project=scope.project;group_id=scope.group_id
            group = next((g for g in project.get("compositionGroups") or [] if g["groupId"] == group_id), None)
            if group is None:
                raise EditorSuiteError("COMPOSITION_NOT_FOUND", "Composicao herdada nao encontrada.", 404)
            members = [c for c in project.get("clips") or []
                       if (c.get("compositionGroupIds") or [None])[-1] == group_id]
            if not members and not (group.get('windowMode')=='mapped' and source_canvas_duration(group)>0):
                raise EditorSuiteError("COMPOSITION_EMPTY", "A composicao nao tem mais clipes.")
            from .timeline import _recusa_travado
            _recusa_travado(group.get('parent') or {})
            for clip in members:
                _recusa_travado(clip)
            self._edit_member_tracks(project,members)
            fields = patch.model_dump(exclude_none=True)
            fields.pop("expectedRevision", None)
            allowed = {"effects", "audioEffects", "keyframes", "volume", "muted", "audioLinked",
                       "mask", "chromaKey", "fillFrame", "clearEffects", "clearMask", "clearChromaKey",
                       "clearAudioEffects", "label", "timelineStart", "trackId"}
            if fields.keys()-allowed:
                raise EditorSuiteError("INVALID_COMPOSITION_PATCH", "Edite tempo e fontes nos clipes da composicao.")
            prepared = prepare_flatten_groups(project)
            parent = next(c for c in prepared["clips"] if c["clipId"] == "flatten_"+group_id)
            current_parent = self._normalize_clip(prepared, {}, existing=parent)
            self._edit_track_ids(project, {str(current_parent.get('trackId') or current_parent['track'])}, False)
            if "trackId" in fields:
                target = next((t for t in project['tracks'] if t['trackId'] == fields['trackId']), None)
                if target is None:
                    raise EditorSuiteError('TRACK_NOT_FOUND', 'A faixa de destino não existe.', 404)
                if target['kind'] != 'video':
                    raise EditorSuiteError('INVALID_TRACK', 'A composição precisa de uma faixa de vídeo.')
                if fields['trackId'] == current_parent['trackId'] and len(fields) == 1:
                    return self._decorate_project(scope.root)
            normalized = self._normalize_clip(prepared, fields, existing=parent)
            self._edit_track_ids(project,{str(normalized.get('trackId') or normalized['track'])},False)
            if "timelineStart" in fields:
                from .group_composition import set_composition_placement
                set_composition_placement(group,members,normalized['timelineStart'])
            for flag, key, empty in (("clearEffects", "effects", []), ("clearAudioEffects", "audioEffects", []),
                                     ("clearMask", "mask", None), ("clearChromaKey", "chromaKey", None)):
                if fields.get(flag):
                    normalized[key] = empty
            # Nao congelar a duracao: futuras edicoes dos membros a recalculam.
            changed_keys = fields.keys() & (allowed-{"clearEffects", "clearMask", "clearChromaKey", "clearAudioEffects"})
            for flag, key in (("clearEffects", "effects"), ("clearAudioEffects", "audioEffects"),
                              ("clearMask", "mask"), ("clearChromaKey", "chromaKey")):
                if fields.get(flag):
                    changed_keys.add(key)
            for key in changed_keys:
                if key in normalized:
                    group["parent"][key] = _clone(normalized[key])
                else:
                    group["parent"].pop(key, None)
            return self._decorate_project(self._save_project(scope.commit()))

    # -- render: expande os clipes aninhados -----------------------------
    def expand_nested_sequences(self, project: Dict[str, Any]) -> Dict[str, Any]:
        """Devolve uma copia do projeto com os clipes aninhados INLINE.

        Projecao editavel: cada clipe aninhado e substituido pela janela
        visivel da filha, com seus tempos de fonte
        preservados e o retiming do pai composto. Recursivo com teto de
        profundidade para nunca entrar em laco.

        ATENCAO: a sequencia ATIVA e `project["clips"]`; a expansao mexe nele.
        """
        resultado = _clone(project)
        self._expand_sequence_clips(resultado, resultado, depth=0)
        return resultado

    def _expand_sequence_clips(
        self, project: Dict[str, Any], sequence: Dict[str, Any], depth: int
    ) -> None:
        novos: List[Dict[str, Any]] = []
        for clip in sequence.get("clips") or []:
            if not isinstance(clip, dict):
                continue
            filha_id = str(clip.get("sequenceId") or "")
            if not filha_id:
                novos.append(clip)
                continue
            if depth >= 8:
                raise EditorSuiteError("SEQUENCE_CYCLE", "Limite de aninhamento excedido.")
            filha = next(
                (
                    seq
                    for seq in project.get("sequences", [])
                    if str(seq.get("sequenceId")) == filha_id
                ),
                None,
            )
            if filha is None:
                raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Sequencia aninhada nao encontrada.", 404)
            copia = {"clips": _clone(filha.get("clips") or []), "tracks": _clone(filha.get("tracks") or [])}
            self._expand_sequence_clips(project, copia, depth + 1)
            children = self._composed_sequence_clips(copia) if clip.get("sequenceSourceClock") == COMPOSED_SOURCE_CLOCK else copia["clips"]
            novos.extend(self._project_sequence_window(clip, children))
        sequence["clips"] = novos

    def _project_sequence_window(self, parent: Dict[str, Any], children: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Intersecao no tempo da filha -> clipes na timeline do pai.

        O sourceStart do pai e um instante na timeline da filha, nao um
        multiplicador da duracao da midia. Cada trecho de sua rampa e
        projetado separadamente, usando o mesmo recorte de split/trim.
        """
        duration = _float(parent.get("duration"), 0.0)
        source_start = _float(parent.get("sourceStart"), 0.0)
        source_end = _float(parent.get("sourceEnd"), source_start+duration)
        offset = _float(parent.get("timelineStart"), 0.0)
        ramp = normalize_speed_ramp(parent.get("speedRamp"), parent.get("speed"))
        variable = len(ramp) >= 2
        audio_muted = len({p["speed"] for p in ramp}) >= 2 or bool(parent.get("retimeAudioMuted"))
        if variable:
            _, segments = speed_ramp_segments(ramp, duration)
        else:
            segments = [(0.0, duration, 0.0, normalize_speed(parent.get("speed")))]
        reversed_parent = bool(parent.get("reverse"))
        projected = []
        for segment_index, (consumed_start, consumed_end, output_start, rate) in enumerate(segments):
            lo = source_end-consumed_end if reversed_parent else source_start+consumed_start
            hi = source_end-consumed_start if reversed_parent else source_start+consumed_end
            for child in children:
                child_start = _float(child.get("timelineStart"), 0.0)
                child_duration = clip_output_duration(child)
                start, end = max(lo, child_start), min(hi, child_start+child_duration)
                if end-start <= 1e-6:
                    continue
                sub = _clone(child)
                self._trim_source_window(sub, start-child_start, end-child_start)
                visible_duration = end-start
                sub["keyframes"] = slice_keyframes(sub.get("keyframes"), 0.0, visible_duration,
                                                   rate=rate, reverse=reversed_parent)
                if sub.get("track") in ("text", "caption"):
                    sub["sourceStart"] = 0.0
                    sub["sourceEnd"] = sub["duration"] = round(visible_duration/rate, 6)
                    sub["speed"] = 1.0
                    sub["speedRamp"] = []
                elif not sub.get("freeze"):
                    child_ramp = normalize_speed_ramp(sub.get("speedRamp"), sub.get("speed"))
                    if reversed_parent and len(child_ramp) >= 2:
                        total, child_segments = speed_ramp_segments(child_ramp, sub["duration"])
                        child_ramp = [{"t": max(0.0, total-(t+(b-a)/s)), "speed": s}
                                      for a, b, t, s in reversed(child_segments)]
                    sub["speed"] = normalize_speed(sub.get("speed"))*rate
                    sub["speedRamp"] = [{"t": round(p["t"]/rate, 6), "speed": p["speed"]*rate}
                                        for p in child_ramp] if len(child_ramp) >= 2 else []
                    if reversed_parent:
                        sub["reverse"] = not bool(sub.get("reverse"))
                else:
                    sub["duration"] = round(visible_duration/rate, 6)
                    sub["sourceEnd"] = sub["sourceStart"]+sub["duration"]
                position = hi-end if reversed_parent else start-lo
                sub["timelineStart"] = round(offset+output_start+position/rate, 6)
                # Identidade estavel para cache/preview; achatar renova IDs ao salvar.
                sub["clipId"] = uuid.uuid5(uuid.NAMESPACE_URL,
                    f"pvs:{parent.get('clipId')}:{child.get('clipId')}:{segment_index}").hex
                sub["volume"] = _float(child.get("volume"), 1.0)*_float(parent.get("volume"), 1.0)
                sub["muted"] = bool(child.get("muted")) or bool(parent.get("muted")) or audio_muted
                sub["audioLinked"] = bool(child.get("audioLinked", True)) and bool(parent.get("audioLinked", True))
                if start > child_start+1e-6 or segment_index > 0 or reversed_parent:
                    sub["transitionIn"] = None
                projected.append(sub)
        return projected

    @staticmethod
    def _composed_sequence_clips(sequence: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Clipes editaveis posicionados no relogio composto da filha.

        Mantem as fontes originais e representa a sobreposicao da transicao
        nas posicoes, em vez de recortar a cauda como se fosse tempo bruto.
        """
        clock = sequence_source_clock(sequence)
        children = _clone(sequence.get("clips") or [])
        video = sorted((c for c in children if c.get("track") == "video"),
                       key=lambda c: (_float(c.get("timelineStart"), 0.0), int(c.get("order") or 0),
                                      str(c.get("clipId") or "")))
        tracks = sorted((t for t in sequence.get("tracks") or [] if t.get("kind") == "video"),
                        key=lambda t: int(t.get("index") or 0))
        groups = [[c for c in video if str(c.get("trackId")) == str(t.get("trackId"))] for t in tracks] if tracks else [video]
        for group in groups:
            for clip, transition in zip(group, transition_durations(group), strict=True):
                if transition > 0:
                    clip["transitionClock"] = "composed"
        for clip in children:
            start = _float(clip.get("timelineStart"), 0.0)
            end = start+clip_output_duration(clip)
            clip["timelineStart"] = to_output_time(start, clock.time_map)
            if clip.get("track") in ("text", "caption"):
                clip["duration"] = to_output_time(end, clock.time_map)-clip["timelineStart"]
                clip["sourceEnd"] = clip["duration"]
        return children
