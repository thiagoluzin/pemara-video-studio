"""Faixas (trilhas) multiplas: a base do NLE profissional (itens 8, 12, 14, 20, 165).

Antes o editor tinha seis *tipos* fixos de trilha (video/voice/music/sfx/text/
overlay) e cada tipo era uma unica faixa. Um NLE de verdade precisa de V1, V2,
V3... e A1, A2... ilimitados, com lock/mute/solo/visibilidade/targeting por
faixa, e faixas especiais (aninhadas, adjustment layer, multicam).

O modelo aqui e incremental e nao quebra o que existe:

- O clipe continua com ``track`` = o *tipo* de midia (validacao de asset e o
  render nao mudam). ``trackId`` aponta para a faixa concreta.
- Um projeto antigo (sem ``tracks``) ganha seis faixas padrao cujos ``trackId``
  sao iguais aos tipos -- entao ``track=="video"`` cai na faixa ``video``.
- Operacoes do desktop usam a faixa concreta. ``track`` continua sendo o tipo
  de midia; clientes antigos podem pedir ripple por tipo explicitamente.

So o render que decide o que fazer com varias faixas de video (empilhar por
z-order) e o passo seguinte (Fase 1B); a edicao e a UI ja enxergam faixas.
"""

from __future__ import annotations

from .common import *  # noqa: F401,F403
from .render_graph import normalize_blend_mode, normalize_effects  # noqa: E402  (42/74, 14/80)

__all__ = ["TrackMixin"]


class TrackMixin:
    # -- garantia de estrutura --------------------------------------------
    def _ensure_tracks(self, project: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Garante ``project["tracks"]`` e um ``trackId`` valido em cada clipe.

        Idempotente: rodar de novo nao mexe no que ja esta certo. Chamado em
        todo save/decorate, entao projetos antigos se normalizam sozinhos.
        """
        tracks = project.get("tracks")
        if not isinstance(tracks, list) or not tracks:
            tracks = _default_tracks()
            project["tracks"] = tracks
        # Item 122: legenda mora em faixa propria. Se ja existe clipe de
        # legenda e a faixa ainda nao existe (projeto editado a mao, ou clipe
        # criado direto pela API), cria a faixa -- assim nenhum clipe aponta
        # para uma faixa inexistente e a legenda fica visivel na timeline.
        if not any(str(t.get("kind") or "") == "caption" for t in tracks):
            if any(
                str(clip.get("track") or "") == "caption"
                for clip in project.get("clips", [])
                if isinstance(clip, dict)
            ):
                position = next(
                    (i for i, t in enumerate(tracks) if str(t.get("kind")) == "text"),
                    len(tracks),
                )
                tracks.insert(position, _track_payload("caption", position))
        by_id = {str(t.get("trackId")): t for t in tracks}
        for clip in project.get("clips", []):
            if not isinstance(clip, dict):
                continue
            kind = str(clip.get("track") or "")
            if clip.get('compositionGroupIds'):
                # Owner-local tracks need not exist in the root track table.
                # Their concrete identity is validated in the source context.
                continue
            tid = str(clip.get("trackId") or "")
            if tid not in by_id or str(by_id[tid].get("kind") or "") != kind:
                # Sem faixa valida, cai na faixa padrao do tipo (trackId==kind).
                clip["trackId"] = kind
        for index, track in enumerate(tracks):
            track["index"] = index
            # Opt-in: abrir um projeto antigo nao autoriza deslocar outras faixas.
            track["syncLock"] = bool(track.get("syncLock", False))
        return tracks

    def _track_index_map(self, project: Dict[str, Any]) -> Dict[str, int]:
        tracks = project.get("tracks")
        if not isinstance(tracks, list):
            return {}
        return {str(t.get("trackId")): int(t.get("index", 0)) for t in tracks}

    def _find_track(self, project: Dict[str, Any], track_id: str) -> Optional[Dict[str, Any]]:
        track_id = _safe_track_id(track_id, "Trilha")
        for track in project.get("tracks", []):
            if str(track.get("trackId") or "") == track_id:
                return track
        return None

    def _normalize_track(
        self, payload: Dict[str, Any], existing: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        track = _clone(existing) if existing else {}
        for key, value in payload.items():
            if (value is None and key != 'trackMatte') or key == "expectedRevision":
                continue
            track[key] = value
        kind = str(track.get("kind") or "")
        if kind not in TRACK_KINDS:
            raise EditorSuiteError("INVALID_TRACK", "Tipo de trilha invalido.")
        track["trackId"] = str(track.get("trackId") or "")
        track["name"] = str(track.get("name") or _TRACK_KIND_DEFAULT_NAME.get(kind, kind))[:40]
        for flag in ("locked", "muted", "hidden", "solo", "targeted", "syncLock"):
            track[flag] = bool(track.get(flag, False))
        # Itens 58/59: ganho (0..4) e pan (-1 esquerda .. 1 direita) da faixa.
        # Sem clamp aqui o FFmpeg recusa o filtro e a exportacao inteira cai.
        track["volume"] = round(
            max(0.0, min(4.0, _float(track.get("volume", 1.0), 1.0))), 4
        )
        track["pan"] = round(max(-1.0, min(1.0, _float(track.get("pan", 0.0), 0.0))), 4)
        # Itens 42/74: modo de mescla. Desconhecido volta para `normal` (a
        # `normalize_blend_mode` nunca levanta: modo errado nao pode derrubar
        # a exportacao).
        track["blendMode"] = normalize_blend_mode(track.get("blendMode", "normal"))
        # Itens 14/80: pilha de efeitos da faixa (mesmo formato da do clipe:
        # cada efeito com id + enabled, ordem preservada).
        track["effects"] = normalize_effects(track.get("effects"))
        # Item 60: bus para onde o audio da faixa vai. E guardado em
        # minusculas porque o id entra no rotulo do grafo (`[bus_dialogue]`);
        # quem valida que o bus existe e o `submix_do_track` no render, que
        # cai no padrao do tipo em vez de sumir com o audio.
        track["submixId"] = str(track.get("submixId") or "").strip().lower()[:32]
        from .track_mattes import normalize_matte
        # Explicit absence lets new history snapshots clear a later matte,
        # while old snapshots can still preserve fields they did not know.
        track['trackMatte'] = normalize_matte(track.get('trackMatte'))
        track["index"] = int(track.get("index", 0))
        return track

    # -- criar / remover / ajustar ----------------------------------------
    def add_track(self, project_id: str, spec: TrackCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._ensure_tracks(project)
            kind = str(spec.kind)
            if kind not in TRACK_KINDS:
                raise EditorSuiteError("INVALID_TRACK", "Tipo de trilha invalido.")
            if len(project["tracks"]) >= MAX_TRACKS:
                raise EditorSuiteError("TOO_MANY_TRACKS", "Limite de trilhas atingido.")
            count = sum(1 for t in project["tracks"] if str(t.get("kind")) == kind)
            track_id = f"{kind}:{count + 1}"
            while any(str(t.get("trackId")) == track_id for t in project["tracks"]):
                count += 1
                track_id = f"{kind}:{count + 1}"
            name = str(spec.name or f"{_TRACK_KIND_DEFAULT_NAME.get(kind, kind)[:-1]}{count + 1}")[:40]
            track = self._normalize_track(
                {"kind": kind, "trackId": track_id, "name": name}
            )
            # Sem posicao pedida, entra logo apos a ultima faixa do mesmo tipo
            # (V1,V2,V3 agrupadas; A1,A2... agrupadas) -- como um NLE de verdade.
            if spec.index is not None:
                index = int(spec.index)
            else:
                same_kind = [t for t in project["tracks"] if str(t.get("kind")) == kind]
                index = (
                    max(int(t.get("index", 0)) for t in same_kind) + 1
                    if same_kind
                    else len(project["tracks"])
                )
            index = max(0, min(len(project["tracks"]), index))
            project["tracks"].insert(index, track)
            self._ensure_tracks(project)
            return self._decorate_project(self._save_project(project))

    def remove_track(self, project_id: str, track_id: str, expected_revision: int) -> Dict[str, Any]:
        track_id = _safe_track_id(track_id, "Trilha")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            self._ensure_tracks(project)
            track = self._find_track(project, track_id)
            if track is None:
                raise EditorSuiteError("TRACK_NOT_FOUND", "Trilha nao encontrada.", 404)
            if any(isinstance(t.get('trackMatte'),dict) and t['trackMatte'].get('sourceTrackId')==track_id for t in project['tracks']):
                raise EditorSuiteError('MATTE_IN_USE','Remova as referências de track matte antes de apagar esta faixa.',409)
            if any(
                str(clip.get("trackId") or "") == track_id
                for clip in project.get("clips", [])
                if isinstance(clip, dict)
            ):
                raise EditorSuiteError(
                    "TRACK_NOT_EMPTY",
                    "Esvazie a trilha antes de remove-la (mova ou apague os clipes).",
                )
            project["tracks"] = [
                t for t in project["tracks"] if str(t.get("trackId") or "") != track_id
            ]
            self._ensure_tracks(project)
            return self._decorate_project(self._save_project(project))

    def patch_track(self, project_id: str, track_id: str, patch: TrackPatch) -> Dict[str, Any]:
        track_id = _safe_track_id(track_id, "Trilha")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, patch.expectedRevision)
            self._ensure_tracks(project)
            track = self._find_track(project, track_id)
            if track is None:
                raise EditorSuiteError("TRACK_NOT_FOUND", "Trilha nao encontrada.", 404)
            payload = patch.model_dump(exclude_none=True)
            payload.pop("expectedRevision", None)
            if track.get('locked') and ('trackMatte' in payload or payload.get('clearTrackMatte')):
                raise EditorSuiteError('TRACK_LOCKED','Destrave a faixa antes de alterar o track matte.',409)
            if payload.pop('clearTrackMatte',False):
                track.pop('trackMatte',None)
            if 'trackMatte' in payload:
                from .track_mattes import normalize_matte
                payload['trackMatte']=normalize_matte(payload['trackMatte'])
            updated = self._normalize_track(payload, track)
            # Reordenar a faixa na ordem de exibicao, se pediram `index`.
            index = payload.get("index", track["index"])
            tracks = project["tracks"]
            tracks[:] = [t for t in tracks if str(t.get("trackId") or "") != track_id]
            position = max(0, min(len(tracks), int(index)))
            tracks.insert(position, updated)
            self._ensure_tracks(project)
            from .track_mattes import validate_mattes
            validate_mattes(project['tracks'])
            return self._decorate_project(self._save_project(project))

    # -- mover clipe entre faixas -----------------------------------------
    def move_clip_to_track(
        self, project_id: str, clip_id: str, spec: ClipMoveTrack
    ) -> Dict[str, Any]:
        clip_id = _safe_id(clip_id, "Clipe")
        track_id = _safe_track_id(spec.trackId, "Trilha")
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._ensure_tracks(project)
            index = next(
                (i for i, item in enumerate(project.get("clips", []))
                 if item.get("clipId") == clip_id),
                -1,
            )
            if index < 0:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            track = self._find_track(project, track_id)
            if track is None:
                raise EditorSuiteError("TRACK_NOT_FOUND", "Trilha nao encontrada.", 404)
            clip = project["clips"][index]
            from .timeline import _recusa_travado
            _recusa_travado(clip)
            self._edit_track_ids(project, {str(clip.get('trackId') or clip['track']), track_id}, False)
            if _media_category(clip.get("track")) != _media_category(track.get("kind")):
                raise EditorSuiteError(
                    "TRACK_KIND_MISMATCH",
                    "A faixa de destino nao aceita este tipo de midia.",
                )
            if clip.get('avLinkId'):
                from .av_links import edit_pair
                patch = ClipPatch(expectedRevision=spec.expectedRevision,
                                  track=track['kind'], trackId=track_id,
                                  timelineStart=spec.timelineStart)
                return edit_pair(self, project, clip_id, 'patch', patch)
            # Audio categories share media, but the saved role must match the
            # concrete destination; otherwise _ensure_tracks resets trackId.
            clip["track"] = str(track["kind"])
            clip["trackId"] = track_id
            if spec.timelineStart is not None:
                clip["timelineStart"] = round(max(0.0, _float(spec.timelineStart, 0.0)), 6)
            return self._decorate_project(self._save_project(project))
