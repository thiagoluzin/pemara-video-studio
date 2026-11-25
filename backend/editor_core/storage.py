"""Projetos: criar, listar, carregar, salvar, revisao."""

from __future__ import annotations

import hashlib

from .common import *  # noqa: F401,F403
from .color_graph import (
    COLOR_SPACES,
    CURVE_CHANNELS,
    HSL_BANDS,
    TONE_MAP_ALGOS,
    WHEEL_BANDS,
)
from .grade_graph import (
    GRADE_DEFAULTS,
    GRADE_FIELD_KEYS,
    GRADE_PRESET_LABELS,
    GRADE_PRESETS,
    TONE_MAP_MODES,
    grade_fields,
    grade_payload,
    normalize_grade,
)
from .sequences import _ensure_sequences, _sync_active_sequence
from .timecode_overlay import normalize_timecode_overlay

__all__ = ["StorageMixin"]

# Item 275: quantas revisoes ficam no historico do projeto.
_HISTORY_LIMIT = 20


class StorageMixin:
    def _project_dir(self, project_id: str) -> Path:
        project_id = _safe_id(project_id, "Projeto")
        path = (self.projects_root / project_id).resolve()
        if path.parent != self.projects_root:
            raise EditorSuiteError("INVALID_ID", "Projeto invalido.", 400)
        return path

    def _project_path(self, project_id: str) -> Path:
        return self._project_dir(project_id) / "project.json"

    def _load_project(self, project_id: str) -> Dict[str, Any]:
        project = _read_json(self._project_path(project_id))
        if project.get("projectId") != project_id:
            raise EditorSuiteError("CORRUPT_STATE", "Identidade do projeto inconsistente.", 500)
        from .project_recovery import validate_project_schema, validate_project_format, validate_project_structure
        validate_project_schema(project)
        validate_project_structure(project)
        if (not isinstance(project.get("settings"), dict)
                or any(not isinstance(project.get(key), list)
                       or any(not isinstance(item, dict) for item in project[key])
                       for key in ("assets", "clips"))):
            raise EditorSuiteError("CORRUPT_STATE", "Estrutura do projeto inválida.", 500)
        try:
            validate_project_format(project['settings'], str(project.get('name') or project_id))
        except (ValueError, TypeError, KeyError) as exc:
            raise EditorSuiteError('CORRUPT_STATE',
                'O formato do projeto está inválido. O arquivo original foi mantido.', 422) from exc
        # Item 12: garante a estrutura de sequencias. O topo e autoritativo
        # para a ativa (projeto editado a mao continua valendo); abrir outra
        # sequencia e que carrega ela no topo.
        _ensure_sequences(project)
        from .group_composition import upgrade_legacy_windows
        upgrade_legacy_windows(project)
        return project

    def _check_revision(self, project: Dict[str, Any], expected: int) -> None:
        actual = int(project.get("revision") or 0)
        if actual != int(expected):
            raise EditorSuiteError(
                "REVISION_CONFLICT",
                "O projeto mudou em outra tela. Atualize antes de salvar.",
                409,
                {"expectedRevision": int(expected), "actualRevision": actual},
            )

    def _save_project(self, project: Dict[str, Any], *, av_unlink_before=None) -> Dict[str, Any]:
        # Item 277: projeto travado por outra instancia nao aceita gravacao.
        self._check_project_lock(str(project.get("projectId") or ""))
        from .group_composition import finish_composition_shifts
        finish_composition_shifts(project)
        project["revision"] = int(project.get("revision") or 0) + 1
        project["updatedAt"] = _now_iso()
        # Item 12: garante a estrutura de sequencias SEM pisar no topo (que e
        # a fonte das mudancas) e, no fim, espelha o topo na sequencia ativa.
        _ensure_sequences(project)
        self._ensure_tracks(project)
        self._ensure_submixes(project)
        self._reflow_video(project)
        _sync_active_sequence(project)
        from .group_composition import sequence_dependencies, upgrade_legacy_windows, validate_composition_windows
        upgrade_legacy_windows(project)
        validate_composition_windows(project)
        sequence_dependencies(project)  # rejeita ciclo/referencia invalida antes de gravar
        from .av_links import validate_project
        validate_project(project, unchanged_invalid=av_unlink_before)
        _atomic_json(self._project_path(project["projectId"]), project)
        # Item 275: guarda um snapshot da revisao e poda os mais antigos.
        self._record_history(project)
        return _clone(project)

    def _history_dir(self, project_id: str) -> Path:
        return self._project_dir(project_id) / "history"

    def _history_files(self, project_id: str) -> List[tuple[int, Path]]:
        """Somente nomes de revisão; ordem numérica, inclusive além de seis dígitos."""
        versions = []
        for path in self._history_dir(project_id).glob('r*.json'):
            number = path.stem[1:]
            if number.isascii() and number.isdigit():
                versions.append((int(number), path))
        return sorted(versions, reverse=True)

    @staticmethod
    def _version_token(snapshot: Dict[str, Any]) -> str:
        content = json.dumps(snapshot, ensure_ascii=False, sort_keys=True,
            separators=(',', ':'), allow_nan=False).encode('utf-8')
        return hashlib.sha256(content).hexdigest()

    def _read_history_snapshot(self, project_id: str, path: Path, revision: int) -> Dict[str, Any]:
        from .project_recovery import validate_snapshot
        try:
            snapshot = validate_snapshot(self, project_id, _read_json(path))
            if snapshot['revision'] != revision:
                raise ValueError('Revisão diferente do nome do backup')
            self._version_token(snapshot)  # Rejeita números não finitos também nos metadados.
            return snapshot
        except (EditorSuiteError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise EditorSuiteError('VERSION_INVALID',
                'A revisão salva está inválida ou ilegível. O projeto atual foi mantido.', 422) from exc

    def _record_history(self, project: Dict[str, Any]) -> None:
        try:
            pasta = self._history_dir(str(project.get("projectId") or ""))
            pasta.mkdir(parents=True, exist_ok=True)
            revisao = int(project.get("revision") or 0)
            _atomic_json(pasta / f"r{revisao:06d}.json", project)
            for _, antigo in self._history_files(str(project.get('projectId') or ''))[_HISTORY_LIMIT:]:
                try:
                    antigo.unlink()
                except OSError:
                    pass
        except (OSError, EditorSuiteError):
            # Historico e conveniencia: nunca pode derrubar uma gravacao.
            pass

    def list_history(self, project_id: str) -> Dict[str, Any]:
        """Item 275: revisoes guardadas (mais nova primeiro)."""
        with self.lock:
            self._load_project(project_id)
            pasta = self._history_dir(project_id)
            itens: List[Dict[str, Any]] = []
            if pasta.is_dir():
                for revisao, arquivo in self._history_files(project_id):
                    try:
                        dados = self._read_history_snapshot(project_id, arquivo, revisao)
                    except EditorSuiteError:
                        continue
                    itens.append(
                        {
                            "revision": int(dados.get("revision") or 0),
                            "savedAt": dados.get("updatedAt"),
                            "clipCount": len(dados.get("clips") or []),
                            "assetCount": len(dados.get("assets") or []),
                            "name": str(dados.get('name') or project_id),
                            "snapshotToken": self._version_token(dados),
                        }
                    )
            return {"items": itens[:50], "count": len(itens)}

    @staticmethod
    def _diff_projects(antes: Dict[str, Any], depois: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Mudancas legiveis entre dois snapshots (item 390)."""
        mudancas: List[Dict[str, Any]] = []
        if antes.get("name") != depois.get("name"):
            mudancas.append(
                {
                    "type": "name",
                    "detail": f"Nome: {antes.get('name')} -> {depois.get('name')}",
                }
            )
        clips_antes = {
            str(c.get("clipId")): c
            for c in antes.get("clips", [])
            if isinstance(c, dict) and c.get("clipId")
        }
        clips_depois = {
            str(c.get("clipId")): c
            for c in depois.get("clips", [])
            if isinstance(c, dict) and c.get("clipId")
        }
        for clip_id in clips_depois.keys() - clips_antes.keys():
            clip = clips_depois[clip_id]
            rotulo = clip.get("name") or clip.get("text") or clip_id
            mudancas.append(
                {"type": "clip_added", "clipId": clip_id, "detail": f"Clipe adicionado: {rotulo}"}
            )
        for clip_id in clips_antes.keys() - clips_depois.keys():
            mudancas.append(
                {"type": "clip_removed", "clipId": clip_id, "detail": f"Clipe removido: {clip_id}"}
            )
        for clip_id in clips_antes.keys() & clips_depois.keys():
            antigo, novo = clips_antes[clip_id], clips_depois[clip_id]
            for campo in ("timelineStart", "duration", "volume", "speed", "muted", "label"):
                if antigo.get(campo) != novo.get(campo):
                    mudancas.append(
                        {
                            "type": "clip_changed",
                            "clipId": clip_id,
                            "field": campo,
                            "detail": (
                                f"Clipe {clip_id}: {campo} "
                                f"{antigo.get(campo)} -> {novo.get(campo)}"
                            ),
                        }
                    )
        assets_antes = {
            str(a.get("assetId")) for a in antes.get("assets", []) if isinstance(a, dict)
        }
        assets_depois = {
            str(a.get("assetId")) for a in depois.get("assets", []) if isinstance(a, dict)
        }
        if assets_depois - assets_antes:
            mudancas.append(
                {"type": "assets_added", "detail": f"{len(assets_depois - assets_antes)} midia(s) adicionada(s)"}
            )
        if assets_antes - assets_depois:
            mudancas.append(
                {"type": "assets_removed", "detail": f"{len(assets_antes - assets_depois)} midia(s) removida(s)"}
            )
        if len(antes.get("markers") or []) != len(depois.get("markers") or []):
            mudancas.append(
                {
                    "type": "markers",
                    "detail": (
                        f"Marcadores: {len(antes.get('markers') or [])} -> "
                        f"{len(depois.get('markers') or [])}"
                    ),
                }
            )
        if bool((antes.get("grade") or {}).get("enabled")) != bool(
            (depois.get("grade") or {}).get("enabled")
        ):
            mudancas.append(
                {
                    "type": "grade",
                    "detail": "Camada de cor ligada/desligada",
                }
            )
        return mudancas

    def explain_changes(self, project_id: str) -> Dict[str, Any]:
        """Item 390: resumo legivel do que mudou desde a revisao anterior."""
        with self.lock:
            project = self._load_project(project_id)
            atual = int(project.get("revision") or 0)
            pasta = self._history_dir(project_id)
            anterior: Dict[str, Any] = {}
            if pasta.is_dir():
                for revisao, arquivo in self._history_files(project_id):
                    if revisao >= atual:
                        continue
                    try:
                        dados = self._read_history_snapshot(project_id, arquivo, revisao)
                    except EditorSuiteError:
                        continue
                    if int(dados.get("revision") or 0) < atual:
                        anterior = dados
                        break
            if not anterior:
                return {
                    "changes": [],
                    "fromRevision": None,
                    "toRevision": atual,
                    "message": "Sem revisao anterior para comparar.",
                }
            return {
                "changes": self._diff_projects(anterior, project),
                "fromRevision": int(anterior.get("revision") or 0),
                "toRevision": atual,
            }

    def restore_revision(
        self, project_id: str, spec: VersionRestore
    ) -> Dict[str, Any]:
        """Item 275: reabre uma revisao antiga como NOVA revisao."""
        with self.lock:
            path = self._project_path(project_id)
            original = path.read_bytes()
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            self._check_project_lock(project_id)
            arquivo = self._history_dir(project_id) / f"r{int(spec.revision):06d}.json"
            if not arquivo.is_file():
                raise EditorSuiteError(
                    "VERSION_NOT_FOUND", "Revisao nao encontrada no historico.", 404
                )
            snapshot = self._read_history_snapshot(project_id, arquivo, int(spec.revision))
            token = self._version_token(snapshot)
            if (spec.expectedSnapshotToken is not None and spec.expectedSnapshotToken != token
                    or path.read_bytes() != original):
                raise EditorSuiteError('VERSION_CHANGED',
                    'O projeto ou a versão salva mudou. Atualize a lista antes de restaurar.', 409)
            from .project_recovery import _preserve_original
            preserved = _preserve_original(path.parent, original, prefix='project-before-restore')
            if (path.read_bytes() != original
                    or self._version_token(self._read_history_snapshot(project_id, arquivo, int(spec.revision))) != token):
                raise EditorSuiteError('VERSION_CHANGED',
                    'O projeto ou a versão salva mudou. O original foi guardado; atualize a lista.', 409)
            snapshot["revision"] = max([int(project.get('revision') or 0)]
                + [revision for revision, _ in self._history_files(project_id)])
            snapshot["updatedAt"] = _now_iso()
            result = self._decorate_project(self._save_project(snapshot))
            result['preservedRelativePath'] = preserved
            return result

    def get_edit_state(self, project_id: str) -> Dict[str, Any]:
        """Snapshot de edicao, incluindo filhas que o resumo publico omite."""
        with self.lock:
            project = self._load_project(project_id)
            _ensure_sequences(project)
            project["tracks"] = [self._normalize_track(t) for t in project.get("tracks") or []]
            for sequence in project["sequences"]:
                sequence["tracks"] = [self._normalize_track(t) for t in sequence.get("tracks") or []]
            result = self._decorate_project(project)
            _sync_active_sequence(project)
            result["sequenceState"] = {
                "activeSequenceId": project["activeSequenceId"],
                "sequences": _clone(project["sequences"]),
            }
            return result

    def _decorate_project(self, project: Dict[str, Any]) -> Dict[str, Any]:
        _ensure_sequences(project)
        self._ensure_tracks(project)
        self._ensure_submixes(project)
        result = _clone(project)
        project_id = result["projectId"]
        for asset in result.get("assets", []):
            asset["url"] = (
                f"/api/editor/projects/{urllib.parse.quote(project_id)}/assets/"
                f"{urllib.parse.quote(asset['assetId'])}/content"
            )
        exports = []
        for export in result.get("exports", []):
            item = _clone(export)
            item["url"] = (
                f"/api/editor/projects/{urllib.parse.quote(project_id)}/exports/"
                f"{urllib.parse.quote(item['exportId'])}"
            )
            exports.append(item)
        result["exports"] = exports
        result["duration"] = self._timeline_duration(result)
        # Item 12: lista de sequencias (a ativa e o proprio topo).
        result["activeSequenceId"] = project.get("activeSequenceId")
        result["sequences"] = [
            {
                "sequenceId": str(seq.get("sequenceId") or ""),
                "name": str(seq.get("name") or ""),
                "active": str(seq.get("sequenceId") or "")
                == str(project.get("activeSequenceId") or ""),
                "clipCount": len(seq.get("clips") or []),
                "duration": round(_sequence_duration(seq), 3),
            }
            for seq in (project.get("sequences") or [])
        ]
        # Onda 7: a camada global de cor sempre volta normalizada, mesmo em
        # projeto antigo (que nao tem a chave). O painel nunca precisa
        # adivinhar valor faltando.
        result["grade"] = grade_payload(project.get("grade"))
        # Item 236: overlay de timecode sempre volta normalizado.
        result["timecode"] = normalize_timecode_overlay(project.get("timecode"))
        return result

    def create_project(self, spec: ProjectCreate) -> Dict[str, Any]:
        project_id = uuid.uuid4().hex
        now = _now_iso()
        project = {
            "schemaVersion": SCHEMA_VERSION,
            "projectId": project_id,
            "name": _safe_project_name(spec.name),
            "revision": 1,
            "createdAt": now,
            "updatedAt": now,
            "settings": {
                "width": int(spec.width),
                "height": int(spec.height),
                "fps": float(spec.fps),
                "sampleRate": 48000,
            },
            "assets": [],
            "clips": [],
            "tracks": _default_tracks(),
            "exports": [],
            # Onda 7: camada global de cor, desligada por padrao. Um projeto
            # novo tem de abrir com a imagem intacta.
            "grade": dict(GRADE_DEFAULTS),
        }
        project_dir = self._project_dir(project_id)
        for folder in ("media", "exports", "work"):
            (project_dir / folder).mkdir(parents=True, exist_ok=True)
        # Item 12: nasce com a sequencia principal (= o topo do projeto).
        project["sequences"] = [
            {
                "sequenceId": DEFAULT_SEQUENCE_ID,
                "name": "Sequencia principal",
                "clips": project["clips"],
                "tracks": project["tracks"],
                "settings": project["settings"],
            }
        ]
        project["activeSequenceId"] = DEFAULT_SEQUENCE_ID
        _atomic_json(self._project_path(project_id), project)
        return self._decorate_project(project)

    def list_projects(self, page: int, page_size: int) -> Dict[str, Any]:
        page = max(1, int(page))
        page_size = max(1, min(100, int(page_size)))
        items = []
        with self.lock:
            for directory in self.projects_root.iterdir():
                if not directory.is_dir() or not ((directory / 'project.json').exists()
                        or (directory / 'history').is_dir()):
                    continue
                try:
                    project = self._load_project(directory.name)
                    items.append(
                        {
                            "projectId": project.get("projectId"),
                            "name": project.get("name"),
                            "revision": project.get("revision"),
                            "updatedAt": project.get("updatedAt"),
                            "assetCount": len(project.get("assets", [])),
                            "clipCount": len(project.get("clips", [])),
                            "duration": self._timeline_duration(project),
                        }
                    )
                except (EditorSuiteError, ValueError, TypeError, KeyError, AttributeError):
                    try:
                        info = self.project_recovery_info(directory.name)
                    except EditorSuiteError as exc:
                        if exc.code == 'INVALID_ID':
                            continue
                        info = {}
                    except OSError:
                        info = {}
                    items.append({'projectId': directory.name,
                        'name': str(info.get('name') or directory.name) + ' — precisa de recuperação',
                        'revision': 0, 'updatedAt': str(info.get('savedAt') or ''),
                        'assetCount': 0, 'clipCount': 0, 'duration': 0,
                        'needsRepair': True, 'recoveryAvailable': bool(info.get('available'))})
        items.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        start = (page - 1) * page_size
        return {
            "ok": True,
            "items": items[start : start + page_size],
            "pagination": {
                "page": page,
                "pageSize": page_size,
                "totalItems": len(items),
                "totalPages": max(1, (len(items) + page_size - 1) // page_size),
            },
        }

    def get_project(self, project_id: str) -> Dict[str, Any]:
        with self.lock:
            return self._decorate_project(self._load_project(project_id))

    def project_recovery_info(self, project_id: str) -> Dict[str, Any]:
        from .project_recovery import describe_recovery
        return describe_recovery(self, project_id)

    def recover_damaged_project(self, project_id: str, token: str) -> Dict[str, Any]:
        from .project_recovery import restore_recovery
        return restore_recovery(self, project_id, token)

    def delete_project(self, project_id: str) -> Dict[str, Any]:
        """Apaga o projeto e tudo que ele produziu (midia, preview, exports).

        Um job em andamento e cancelado antes: apagar a pasta com o FFmpeg
        escrevendo dentro dela deixa lixo pela metade e um job que nunca sai
        de "running".
        """
        directory = self._project_dir(project_id)
        with self.lock:
            if not self._project_path(project_id).exists():
                # Mesmo codigo de um GET de projeto inexistente, para o
                # frontend nao precisar de um caso novo.
                raise EditorSuiteError("NOT_FOUND", "Projeto nao encontrado.", 404)
            running = [
                job["jobId"]
                for job in self.list_jobs(project_id, limit=200)
                if job.get("status") not in TERMINAL_JOB_STATES
            ]
        # O cancelamento e o rmtree ficam fora do lock: terminar processo e
        # apagar midia podem levar segundos e nao vale travar o editor.
        for job_id in running:
            try:
                self.cancel_job(job_id)
            except EditorSuiteError:
                pass
        getattr(self, "_preview_jobs", {}).pop(project_id, None)
        shutil.rmtree(directory, ignore_errors=True)
        if directory.exists():
            raise EditorSuiteError(
                "PROJECT_DELETE_FAILED",
                "Nao foi possivel apagar a pasta do projeto (arquivo em uso?).",
                500,
            )
        return {"ok": True, "projectId": project_id}

    def grade_options(self) -> Dict[str, Any]:
        """Onda 7: controles e presets da camada global para o painel.

        As faixas e os presets moram no backend (como as listas de
        exportacao): se a interface hardcodasse, um preset novo exigiria
        dois deploys e o slider aceitaria um valor que o FFmpeg recusa.
        """
        return {
            "fields": grade_fields(),
            "presets": [
                {
                    "id": key,
                    "label": GRADE_PRESET_LABELS.get(key, key),
                    **{field: value for field, value in values.items()},
                }
                for key, values in GRADE_PRESETS.items()
            ],
            "defaults": dict(GRADE_DEFAULTS),
            "toneMapModes": list(TONE_MAP_MODES),
            # Itens 47/50/51/52: catalogos dos blocos de cor.
            "colorManagementSpaces": list(COLOR_SPACES),
            "toneMapAlgorithms": list(TONE_MAP_ALGOS),
            "curveChannels": list(CURVE_CHANNELS),
            "wheelBands": list(WHEEL_BANDS),
            "hslBands": list(HSL_BANDS),
        }

    def set_grade(self, project_id: str, patch: "GradePatch") -> Dict[str, Any]:
        """Aplica a camada global de cor. Campos ausentes mantem o valor."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, patch.expectedRevision)
            current = normalize_grade(project.get("grade"))
            updates: Dict[str, Any] = {}
            preset = str(patch.preset or "").strip().lower()
            if preset in GRADE_PRESETS:
                updates.update(GRADE_PRESETS[preset])
                if preset=='neutro':
                    updates.update(GRADE_DEFAULTS)
                    updates.update({k:{} for k in ('curves','wheels','hslSecondary','lut')})
                # Escolher um preset e um pedido de resultado visivel: faz
                # parte da acao ligar a camada.
                updates["enabled"] = True
            for key in GRADE_FIELD_KEYS:
                value = getattr(patch, key)
                if value is not None:
                    updates[key] = value
                    # Mexer num slider tambem liga a camada -- do contrario o
                    # usuario arrasta o controle, nada muda no video e o
                    # painel parece quebrado.
                    updates["enabled"] = True
            if patch.enabled is not None:
                updates["enabled"] = bool(patch.enabled)
            tom = getattr(patch, "toneMap", None)
            if tom is not None:
                # Item 48: escolher um tone map e pedido de resultado: liga.
                updates["toneMap"] = str(tom)
                updates["enabled"] = True
            # Itens 47/50/51/52: blocos de cor. Dicionario vazio LIMPA o bloco.
            for bloco in ("colorManagement", "curves", "wheels", "hslSecondary", "lut"):
                valor = getattr(patch, bloco, None)
                if valor is not None:
                    updates[bloco] = valor
                    if valor:
                        updates["enabled"] = True
            if patch.enabled is not None:updates['enabled']=bool(patch.enabled)
            try:updated=normalize_grade({**current, **updates})
            except ValueError as exc:raise EditorSuiteError('COLOR_CONFIG',str(exc),422) from exc
            if updated==current:
                return self._decorate_project(project)
            project["grade"] = updated
            return self._decorate_project(self._save_project(project))

    def set_timecode(
        self, project_id: str, spec: TimecodeOverlay
    ) -> Dict[str, Any]:
        """Item 236: liga/desliga e posiciona o overlay de timecode."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            project["timecode"] = normalize_timecode_overlay(
                spec.model_dump(exclude={"expectedRevision"})
            )
            return self._decorate_project(self._save_project(project))

    def patch_project(self, project_id: str, patch: ProjectPatch) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, patch.expectedRevision)
            if patch.name is not None:
                project["name"] = _safe_project_name(patch.name)
            settings = project["settings"]
            for field in ("width", "height", "fps", "stillImageDuration"):
                value = getattr(patch, field)
                if value is not None:
                    settings[field] = value
            return self._decorate_project(self._save_project(project))
