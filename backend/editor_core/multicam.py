"""Multicam (item 20): varias cameras sincronizadas com corte entre angulos.

Uma fonte multicam agrupa 2+ assets (angulos) e um offset de sincronia por
angulo (`sourceTime = tempo_multicam - offset`). A sincronia vem de in/out
point, timecode, marker ou correlacao do envelope de audio
(`multicam_sync.py`). `multicam_cut` transforma uma lista de trechos
{angleId, start, duration} em clipes de video na timeline, apagando o que
colidir (comportamento de overwrite do monitor multicam).

O monitor com grade e troca ao vivo por teclado e UI; o nucleo e a API/copiloto
ja entregam o corte.
"""

from __future__ import annotations

import uuid

from .common import *  # noqa: F401,F403

__all__ = ["MulticamMixin"]


def _ensure_multicam(project: Dict[str, Any]) -> None:
    if not isinstance(project.get("multicam"), list):
        project["multicam"] = []


class MulticamMixin:
    def load_multicam_draft(self,project_id):
        from .multicam_drafts import load
        return load(self,project_id)

    def save_multicam_draft(self,project_id,data):
        from .multicam_drafts import save
        return save(self,project_id,data)

    def _multicam_sync_points(
        self, spec: MulticamCreate, assets: List[Dict[str, Any]]
    ) -> List[float]:
        """Timecode inicial absoluto ou instante do mesmo evento (marcador), em segundos."""
        pontos_map = spec.syncPoints or {}
        pontos: List[float] = []
        for asset in assets:
            asset_id = str(asset.get("assetId") or "")
            if spec.sync in ("marker","timecode") and asset_id not in pontos_map:
                raise EditorSuiteError(
                    "SYNC_POINT_MISSING",
                    "Informe o instante de cada câmera para usar marcador ou timecode.",
                    422,
                )
            point=float(pontos_map[asset_id])
            if point<0 or (spec.sync=='marker' and point>float(asset.get('duration',0))):
                raise EditorSuiteError('SYNC_POINT_RANGE','O ponto de sincronia precisa caber na câmera; o timecode inicial deve ser não negativo.')
            pontos.append(round(point,6))
        return pontos

    def _multicam_audio_points(
        self,
        project_id: str,
        assets: List[Dict[str, Any]],
        spec: MulticamCreate,
        cancelled=None,
    ) -> List[float]:
        """Instante de sincronia por correlacao do envelope de audio."""
        from .multicam_sync import MAX_SECONDS, audio_sync_points

        caminhos = [
            self.asset_path(project_id, str(asset.get("assetId") or ""))[0]
            for asset in assets
        ]
        janela = _float(spec.audioSeconds, MAX_SECONDS) or MAX_SECONDS
        def fingerprint(path):
            st=path.stat();return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
        before=[fingerprint(p) for p in caminhos]
        points=audio_sync_points(str(getattr(self,"ffmpeg","ffmpeg")),caminhos,seconds=janela,cancelled=cancelled)
        if before!=[fingerprint(p) for p in caminhos]:raise EditorSuiteError('MEDIA_CHANGED','Uma câmera mudou durante a sincronização.')
        return points

    def list_multicam(self, project_id: str) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            _ensure_multicam(project)
            return {
                "items": [
                    {
                        "multicamId": str(mc.get("multicamId") or ""),
                        "name": str(mc.get("name") or ""),
                        "sync": str(mc.get("sync") or "inpoint"),
                        "angles": [dict(angle) for angle in mc.get("angles") or []],
                        "audioMode": mc.get("audioMode","follow"),
                        "masterAngleId": mc.get("masterAngleId",""),
                        "masterAudioStream": mc.get("masterAudioStream",0),
                    }
                    for mc in project["multicam"]
                ]
            }

    def create_multicam(
        self, project_id: str, spec: MulticamCreate, *, cancelled=None
    ) -> Dict[str, Any]:
        audio_points=None
        if spec.sync=='audio':
            with self.lock:
                snapshot=_clone(self._load_project(project_id));self._check_revision(snapshot,spec.expectedRevision)
                selected=[self._asset(snapshot,asset_id) for asset_id in spec.assetIds]
            audio_points=self._multicam_audio_points(project_id,selected,spec,cancelled)
        with self.lock:
            if cancelled is not None and cancelled.is_set():raise EditorSuiteError('CANCELLED','Sincronização cancelada.')
            project = _clone(self._load_project(project_id))
            self._check_revision(project, spec.expectedRevision)
            _ensure_multicam(project)
            assets = [self._asset(project, asset_id) for asset_id in spec.assetIds]
            for asset in assets:
                if str(asset.get("kind")) != "video":
                    raise EditorSuiteError(
                        "INVALID_ASSET_KIND", "Multicam so aceita video.", 422
                    )
            duracoes = [max(0.05, _float(asset.get("duration"), 0.0)) for asset in assets]
            pontos: List[float] = []
            if spec.sync == "outpoint":
                maior = max(duracoes)
                offsets = [round(maior - dur, 6) for dur in duracoes]
            elif spec.sync in ("timecode", "marker"):
                pontos = self._multicam_sync_points(spec, assets)
                if spec.sync=='timecode':offsets=[round(ponto-min(pontos),6) for ponto in pontos]
                else:offsets=[round(max(pontos)-ponto,6) for ponto in pontos]
            elif spec.sync == "audio":
                pontos = audio_points
                maior = max(pontos)
                offsets = [round(maior - ponto, 6) for ponto in pontos]
            else:
                offsets = [0.0 for _ in assets]
            angles = []
            for indice, asset in enumerate(assets):
                angle = {
                    "angleId": uuid.uuid4().hex,
                    "assetId": str(asset.get("assetId") or ""),
                    "name": str(asset.get("name") or f"Angulo {indice + 1}"),
                    "offset": offsets[indice],
                    "inPoint": 0.0,
                    "outPoint": round(duracoes[indice], 6),
                    "audioStream": 0 if asset.get("hasAudio") else -1,
                }
                if pontos:
                    angle["syncPoint"] = pontos[indice]
                angles.append(angle)
            nome = str(spec.name or "").strip() or f"Multicam {len(project['multicam']) + 1}"
            multicam = {
                "multicamId": uuid.uuid4().hex,
                "name": nome[:60],
                "sync": spec.sync,
                "angles": angles,
                "audioMode": "follow",
                "masterAngleId": next((a['angleId'] for a,asset in zip(angles,assets,strict=True) if asset.get('hasAudio')),''),
                "masterAudioStream": 0,
            }
            from .multicam_edit import validated_source
            multicam=validated_source(self,project,multicam)
            project["multicam"].append(multicam)
            saved = self._save_project(project)
        return {"multicam": _clone(multicam), "revision": saved.get("revision")}

    def patch_multicam(self, project_id: str, multicam_id: str, spec: MulticamPatch):
        from .multicam_edit import patch_source
        return patch_source(self,project_id,multicam_id,spec)

    def restore_multicam_history(self, project_id: str, revision: int, state: Dict[str,Any]):
        from .multicam_edit import restore_source
        return restore_source(self,project_id,revision,state)

    def multicam_cut(self, project_id: str, spec: MulticamCut) -> Dict[str,Any]:
        from .multicam_edit import apply_cuts
        return apply_cuts(self,project_id,spec)
