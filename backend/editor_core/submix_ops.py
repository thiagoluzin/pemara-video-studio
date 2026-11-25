"""Buses de submixagem no PROJETO (item 60): criacao, edicao e roteamento.

O modulo puro (`submix.py`) decide quem vai para onde; este aqui grava. E o
mesmo recorte de `tracks.py` para faixas: um Mixin sobre a suíte, com lock,
revisao e gravacao atomica.

Regras que vieram de medicao, nao de gosto:

- O `master` nao pode ser criado (ja existe) nem removido -- todo caminho
  termina nele e apaga-lo mudaria a forma do arquivo exportado.
- Um bus cujo `submixId` aponta para um bus inexistente cai no padrao do tipo
  em vez de sumir com o audio: som que desaparece sem aviso e o pior defeito
  de uma mesa.
- Um ciclo entre buses nao e recusado: e QUEBRADO na normalizacao. Recusar
  derrubaria o projeto por causa de um valor; quebrar preserva o resto.
"""

from __future__ import annotations

from .common import (  # noqa: F401
    Any,
    Dict,
    EditorSuiteError,
    List,
    Optional,
    SubmixCreate,
    SubmixPatch,
    TrackRouteSubmix,
    _clone,
    _float,
)
from .submix import MASTER, MAX_SUBMIXES, normalize_submixes, submix_padrao

__all__ = ["SubmixMixin"]


class SubmixMixin:
    # -- garantia de estrutura --------------------------------------------
    def _ensure_submixes(self, project: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Garante ``project["submixes"]`` com o master no fim.

        Idempotente: rodar de novo nao mexe no que ja esta certo. Projetos
        antigos ganham os tres buses do plano (Dialogue/Music/Effects) e o
        master -- entao o roteamento padrao por tipo comeca a valer sem
        migracao manual.
        """
        bruto = project.get("submixes")
        if not isinstance(bruto, list) or not bruto:
            project["submixes"] = submix_padrao()
        else:
            # Normaliza SEMPRE: quem grava valores fora da faixa ou um ciclo
            # tem de ser corrigido mesmo em projeto que ja tem a chave.
            project["submixes"] = normalize_submixes(bruto)
        return project["submixes"]

    def _find_submix(
        self, project: Dict[str, Any], submix_id: str
    ) -> Optional[Dict[str, Any]]:
        alvo = str(submix_id or "").strip().lower()
        for bus in project.get("submixes", []):
            if str(bus.get("id") or "") == alvo:
                return bus
        return None

    # -- criar / remover / ajustar ----------------------------------------
    def add_submix(self, project_id: str, spec: SubmixCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._ensure_tracks(project)
            self._ensure_submixes(project)
            identificador = str(spec.id or "").strip().lower()
            if identificador == MASTER:
                raise EditorSuiteError(
                    "SUBMIX_EXISTS",
                    "O master ja existe: e o ponto de encontro de todos os buses.",
                )
            if self._find_submix(project, identificador) is not None:
                raise EditorSuiteError("SUBMIX_EXISTS", "Ja existe um bus com este id.")
            if len(project["submixes"]) >= MAX_SUBMIXES:
                raise EditorSuiteError("TOO_MANY_SUBMIXES", "Limite de buses atingido.")
            payload = {
                "id": identificador,
                "name": spec.name,
                "kind": spec.kind,
                "volume": spec.volume,
                "pan": spec.pan,
                "muted": bool(spec.muted),
                "solo": bool(spec.solo),
            }
            if spec.output:
                payload["output"] = spec.output
            if spec.effects:
                payload["effects"] = spec.effects
            project["submixes"] = normalize_submixes(
                list(project["submixes"]) + [payload]
            )
            return self._decorate_project(self._save_project(project))

    def patch_submix(
        self, project_id: str, submix_id: str, patch: SubmixPatch
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, patch.expectedRevision)
            self._ensure_tracks(project)
            self._ensure_submixes(project)
            bus = self._find_submix(project, submix_id)
            if bus is None:
                raise EditorSuiteError("SUBMIX_NOT_FOUND", "Bus nao encontrado.", 404)
            payload = patch.model_dump(exclude_none=True)
            payload.pop("expectedRevision", None)
            # O id e a identidade: mudar o id quebraria o roteamento de quem
            # aponta para ele.
            payload.pop("id", None)
            if str(bus.get("id")) == MASTER:
                # O master nao pode ser reencaminhado: e o fim da corrente.
                payload.pop("output", None)
            bus.update(payload)
            project["submixes"] = normalize_submixes(project["submixes"])
            return self._decorate_project(self._save_project(project))

    def remove_submix(
        self, project_id: str, submix_id: str, expected_revision: int
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            self._ensure_tracks(project)
            self._ensure_submixes(project)
            alvo = str(submix_id or "").strip().lower()
            if alvo == MASTER:
                raise EditorSuiteError(
                    "SUBMIX_PROTECTED",
                    "O master nao pode ser removido: e onde tudo se encontra.",
                )
            if self._find_submix(project, alvo) is None:
                raise EditorSuiteError("SUBMIX_NOT_FOUND", "Bus nao encontrado.", 404)
            project["submixes"] = [
                b for b in project["submixes"] if str(b.get("id")) != alvo
            ]
            # Quem apontava para o bus apagado volta ao padrao do tipo --
            # cai no `_ensure_tracks` -> `_normalize_track`.
            project["submixes"] = normalize_submixes(project["submixes"])
            self._ensure_tracks(project)
            return self._decorate_project(self._save_project(project))

    def route_track_submix(
        self, project_id: str, spec: TrackRouteSubmix
    ) -> Dict[str, Any]:
        """Encaminha uma faixa para um bus (o "Voice -> Dialogue Bus")."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._ensure_tracks(project)
            self._ensure_submixes(project)
            if self._find_submix(project, spec.submixId) is None:
                raise EditorSuiteError("SUBMIX_NOT_FOUND", "Bus nao encontrado.", 404)
            track = self._find_track(project, spec.trackId)
            if track is None:
                raise EditorSuiteError("TRACK_NOT_FOUND", "Trilha nao encontrada.", 404)
            track["submixId"] = str(spec.submixId).strip().lower()
            return self._decorate_project(self._save_project(project))
