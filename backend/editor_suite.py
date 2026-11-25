"""Nucleo do editor: timeline, projetos, render, voz e legendas.

A implementacao fica dividida em backend/editor_core/, um modulo por
assunto. Aqui ficam a classe montada, o construtor e as rotas HTTP.
Tudo o que este modulo exportava antes continua exportado.
"""

from __future__ import annotations

import functools
import uuid

from starlette.concurrency import run_in_threadpool
from editor_core.job_service import JobService

from editor_core.common import *  # noqa: F401,F403
from editor_core.storage import StorageMixin
from editor_core.assets import AssetsMixin
from editor_core.timeline import TimelineMixin
from editor_core.tracks import TrackMixin
from editor_core.submix_ops import SubmixMixin
from editor_core.jobs import JobsMixin
from editor_core.captions import CaptionsMixin
from editor_core.sequences import SequencesMixin
from editor_core.multicam import MulticamMixin
from editor_core.media_org import MediaOrgMixin
from editor_core.diagnostics_tools import DiagnosticsMixin
from editor_core.macros import MacrosMixin
from editor_core.media_tools import MediaToolsMixin
from editor_core.project_tools import ProjectToolsMixin
from editor_core.shortcuts_store import ShortcutsMixin
from editor_core.workspaces_store import WorkspacesMixin
from editor_core.plugins_store import PluginsMixin
from editor_core.qc import QCMixin
from editor_core.trim_ops import TrimOpsMixin
from editor_core.render import RenderMixin
from editor_core.voice import VoiceMixin
from editor_core.voice_conversion import VoiceConversionMixin
from editor_core.motion_analysis import MotionAnalysisMixin
from editor_core.auto_reframe import AutoReframeMixin
from editor_core.content_index import ContentIndexMixin
from editor_core.assistant import AssistantMixin
from editor_core.assistant_tasks import AssistantTasksMixin
from editor_core.capabilities import CapabilitiesMixin
from editor_core.favorites_store import FavoritesMixin
from editor_core.presets_store import PresetsMixin


class EditorSuite(StorageMixin, AssetsMixin, TimelineMixin, TrackMixin, SubmixMixin, JobsMixin, CaptionsMixin, SequencesMixin, MulticamMixin, MediaOrgMixin, TrimOpsMixin, QCMixin, ProjectToolsMixin, DiagnosticsMixin, MacrosMixin, ShortcutsMixin, WorkspacesMixin, PluginsMixin, MediaToolsMixin, RenderMixin, VoiceMixin, VoiceConversionMixin, AutoReframeMixin, MotionAnalysisMixin, ContentIndexMixin, AssistantTasksMixin, AssistantMixin, CapabilitiesMixin, PresetsMixin, FavoritesMixin):
    def __init__(
        self,
        root: Path,
        *,
        ffmpeg: str = "ffmpeg",
        ffprobe: str = "ffprobe",
        ollama_url: str = "http://127.0.0.1:11434",
        max_upload_bytes: int = 64 * 1024 * 1024 * 1024,
    ):
        # Item 277: identidade desta instancia para o lock de projeto.
        self.instance_id = uuid.uuid4().hex
        self.root = Path(root).resolve()
        self.projects_root = self.root / "projects"
        self.jobs_root = self.root / "jobs"
        self.voices_root = self.root / "voices"
        self.runtime_root = self.root / "runtime"
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.ollama_url = ollama_url.rstrip("/")
        self.max_upload_bytes = max(1024 * 1024, int(max_upload_bytes))
        self.lock = threading.RLock()
        self.process_lock = threading.RLock()
        self.processes: Dict[str, subprocess.Popen[str]] = {}
        self.voice_gpu_lock = threading.RLock()
        self._voice_gpu_job_id = ""
        self.asr_lock = threading.RLock()
        self._asr_model: Any = None
        self._asr_model_path = ""
        self.voice_provider_lock = threading.RLock()
        self._elevenlabs_capability_cache: Dict[str, Any] = {
            "expiresAt": 0.0,
            "value": None,
        }
        # 2.1: um preview em andamento por projeto.
        self._preview_jobs: Dict[str, str] = {}
        for folder in (
            self.projects_root,
            self.jobs_root,
            self.voices_root,
            self.runtime_root,
        ):
            folder.mkdir(parents=True, exist_ok=True)
        self.job_service = JobService(self.jobs_root)
        self.processes = self.job_service.processes
        self.process_lock = self.job_service.process_lock


def create_editor_router(
    suite: EditorSuite,
    *,
    is_internal_request: Callable[[Request], bool],
    forbidden_response: Callable[[], JSONResponse],
) -> APIRouter:
    router = APIRouter(prefix="/api/editor", tags=["editor"])

    def protected(request: Request) -> Optional[JSONResponse]:
        return None if is_internal_request(request) else forbidden_response()

    def guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
        """Protege a rota: checa a origem e converte EditorSuiteError.

        Antes, cada um dos 29 endpoints repetia as tres linhas de checagem
        de origem e o try/except EditorSuiteError. Centralizar aqui tem dois
        efeitos: corta ~120 linhas repetidas, e — o que importa mais — faz
        com que esquecer a checagem de origem num endpoint novo deixe de ser
        possivel. Hoje ela e opt-in por esquecimento; aqui e automatica.

        `functools.wraps` preserva __annotations__ e __wrapped__, de modo que
        o FastAPI continua enxergando a assinatura original (Request,
        path params, Body, Form, File...) para montar a validacao.
        """
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            request = kwargs.get("request")
            if request is None and args:
                request = args[0]
            # Falha fechada: sem o Request nao ha como checar a origem,
            # entao a resposta e negar — nunca "deixar passar".
            if request is None:
                return forbidden_response()
            denied = protected(request)
            if denied:
                return denied
            try:
                return await run_in_threadpool(fn, *args, **kwargs)
            except EditorSuiteError as exc:
                return _error_response(exc)

        return wrapper

    @router.get("/capabilities")
    @guarded
    def editor_capabilities(request: Request):
        return suite.capabilities()

    @router.get("/plugins")
    @guarded
    def editor_plugins_list(request: Request):
        """Item 379: plugins instalados e o estado de cada um."""
        return {"ok": True, **suite.list_plugins()}

    @router.post("/plugins")
    @guarded
    def editor_plugins_install(request: Request, spec: PluginInstall):
        return {"ok": True, **suite.install_plugin(spec)}

    @router.patch("/plugins/{plugin_id}")
    @guarded
    def editor_plugins_patch(request: Request, plugin_id: str, spec: PluginPatch):
        return {"ok": True, **suite.patch_plugin(plugin_id, spec)}

    @router.delete("/plugins/{plugin_id}")
    @guarded
    def editor_plugins_remove(request: Request, plugin_id: str):
        return {"ok": True, **suite.remove_plugin(plugin_id)}

    @router.get("/workspaces")
    @guarded
    def editor_workspaces(request: Request):
        """Itens 282-289: workspaces de layout de paineis."""
        return {"ok": True, **suite.list_workspaces()}

    @router.post("/workspaces")
    @guarded
    def editor_workspaces_save(request: Request, spec: WorkspaceSave):
        return {"ok": True, **suite.save_workspace(spec)}

    @router.delete("/workspaces/{workspace_id}")
    @guarded
    def editor_workspaces_delete(request: Request, workspace_id: str):
        return {"ok": True, **suite.delete_workspace(workspace_id)}

    @router.post("/workspaces/{workspace_id}/apply")
    @guarded
    def editor_workspaces_apply(request: Request, workspace_id: str):
        return {"ok": True, **suite.apply_workspace(workspace_id)}

    @router.post("/workspaces/reset")
    @guarded
    def editor_workspaces_reset(request: Request):
        return {"ok": True, **suite.reset_workspaces()}

    @router.get("/automation/tools")
    @guarded
    def editor_automation_tools(request: Request):
        """Item 381: lista as ferramentas da Automation API."""
        from copilot import tool_router

        return {"ok": True, "tools": tool_router.available_tools()}

    @router.post("/automation/call")
    @guarded
    def editor_automation_call(request: Request, spec: AutomationCall):
        """Item 381: executa uma ferramenta pela Automation API."""
        from copilot import tool_router

        resultado = tool_router.call(
            suite, spec.projectId, spec.tool, dict(spec.args)
        )
        return {"ok": True, "result": resultado}

    @router.get("/shortcuts")
    @guarded
    def editor_shortcuts(request: Request):
        """Item 290: atalhos efetivos (padrao + sobreposicoes) e conflitos."""
        return {"ok": True, **suite.list_shortcuts()}

    @router.put("/shortcuts")
    @guarded
    def editor_shortcuts_set(request: Request, spec: ShortcutPatch):
        return {"ok": True, **suite.set_shortcut(spec)}

    @router.post("/shortcuts/reset")
    @guarded
    def editor_shortcuts_reset(request: Request):
        return {"ok": True, **suite.reset_shortcuts()}

    @router.get("/self-test/export")
    @guarded
    def editor_export_self_test(request: Request):
        return suite.export_self_test()

    @router.get("/diagnostics/audio")
    @guarded
    def editor_diagnostics_audio(request: Request):
        return suite.audio_diagnostics()

    @router.get("/diagnostics/plugins")
    @guarded
    def editor_diagnostics_plugins(request: Request):
        return suite.plugin_diagnostics()

    @router.get("/diagnostics/camera")
    @guarded
    def editor_diagnostics_camera(request: Request):
        """Item 260: codecs de camera/RAW que o FFmpeg local decodifica."""
        return suite.camera_formats()

    @router.get("/export-options")
    @guarded
    def editor_export_options(request: Request):
        """Onda 5: listas de resolucao/FPS/container para o painel."""
        return {"ok": True, **suite.export_options()}

    @router.get("/grade-options")
    @guarded
    def editor_grade_options(request: Request):
        """Onda 7: faixas e presets da camada global de cor."""
        return {"ok": True, **suite.grade_options()}

    @router.put("/projects/{project_id}/grade")
    @guarded
    def editor_grade_set(request: Request, project_id: str, patch: GradePatch):
        """Onda 7: aplica o ajuste de cor/blur do video inteiro."""
        return {"ok": True, "project": suite.set_grade(project_id, patch)}

    @router.put("/projects/{project_id}/timecode")
    @guarded
    def editor_timecode_set(request: Request, project_id: str, spec: TimecodeOverlay):
        """Item 236: overlay de timecode queimado no video."""
        return {"ok": True, "project": suite.set_timecode(project_id, spec)}

    @router.get("/browse/folders")
    @guarded
    def editor_browse_folders(request: Request, path: str = ""):
        """Seletor de pasta de destino (o navegador nao ve o disco)."""
        return {"ok": True, **suite.browse_folders(path)}

    @router.post("/system/open-path")
    @guarded
    def editor_open_path(request: Request, spec: OpenPathPayload):
        return {"ok": True, **suite.open_path(spec.path, spec.reveal)}

    @router.get("/projects")
    @guarded
    def editor_projects(request: Request, page: int = 1, pageSize: int = 20):
        return suite.list_projects(page, pageSize)

    @router.post("/projects", status_code=201)
    @guarded
    def editor_project_create(request: Request, spec: ProjectCreate):
        return {"ok": True, "project": suite.create_project(spec)}

    @router.get("/projects/{project_id}")
    @guarded
    def editor_project_get(request: Request, project_id: str):
        return {"ok": True, "project": suite.get_project(project_id)}

    @router.patch("/projects/{project_id}")
    @guarded
    def editor_project_patch(request: Request, project_id: str, patch: ProjectPatch):
        return {"ok": True, "project": suite.patch_project(project_id, patch)}

    @router.get("/projects/{project_id}/lock")
    @guarded
    def editor_project_lock_status(request: Request, project_id: str):
        """Item 277: estado do lock de instancia do projeto."""
        return {"ok": True, **suite.project_lock_status(project_id)}

    @router.post("/projects/{project_id}/lock")
    @guarded
    def editor_project_lock(request: Request, project_id: str, spec: ProjectLock):
        return {"ok": True, **suite.lock_project(project_id, spec)}

    @router.post("/projects/{project_id}/unlock")
    @guarded
    def editor_project_unlock(request: Request, project_id: str, spec: ProjectLock):
        return {"ok": True, **suite.unlock_project(project_id, spec)}

    @router.get("/projects/{project_id}/history")
    @guarded
    def editor_history_list(request: Request, project_id: str):
        """Item 275: revisoes guardadas do projeto."""
        return {"ok": True, **suite.list_history(project_id)}

    @router.get("/projects/{project_id}/changes")
    @guarded
    def editor_changes(request: Request, project_id: str):
        """Item 390: resumo legivel do que mudou na ultima revisao."""
        return {"ok": True, **suite.explain_changes(project_id)}

    @router.post("/projects/{project_id}/history/restore")
    @guarded
    def editor_history_restore(
        request: Request, project_id: str, spec: VersionRestore
    ):
        return {"ok": True, "project": suite.restore_revision(project_id, spec)}

    @router.get("/projects/{project_id}/macros")
    @guarded
    def editor_macros_list(request: Request, project_id: str):
        """Item 382: macros gravados no projeto."""
        return {"ok": True, **suite.list_macros(project_id)}

    @router.post("/projects/{project_id}/macros")
    @guarded
    def editor_macros_save(request: Request, project_id: str, spec: MacroSave):
        return {"ok": True, **suite.save_macro(project_id, spec)}

    @router.delete("/projects/{project_id}/macros/{macro_id}")
    @guarded
    def editor_macros_delete(request: Request, project_id: str, macro_id: str):
        return {"ok": True, **suite.delete_macro(project_id, macro_id)}

    @router.post("/projects/{project_id}/macros/{macro_id}/run")
    @guarded
    def editor_macros_run(request: Request, project_id: str, macro_id: str):
        return {"ok": True, **suite.run_macro(project_id, macro_id)}

    @router.delete("/projects/{project_id}")
    @guarded
    def editor_project_delete(request: Request, project_id: str):
        return suite.delete_project(project_id)

    # -- item 12/13: sequencias aninhadas ------------------------------
    @router.get("/projects/{project_id}/sequences")
    @guarded
    def editor_sequences_list(request: Request, project_id: str):
        return {"ok": True, **suite.list_sequences(project_id)}

    @router.post("/projects/{project_id}/sequences", status_code=201)
    @guarded
    def editor_sequences_create(
        request: Request, project_id: str, spec: SequenceCreate
    ):
        return {"ok": True, "project": suite.create_sequence(project_id, spec)}

    @router.post("/projects/{project_id}/sequences/open")
    @guarded
    def editor_sequences_open(request: Request, project_id: str, spec: SequenceOpen):
        return {"ok": True, "project": suite.open_sequence(project_id, spec)}

    @router.post("/projects/{project_id}/sequences/duplicate", status_code=201)
    @guarded
    def editor_sequences_duplicate(
        request: Request, project_id: str, spec: SequenceDuplicate
    ):
        return {"ok": True, "project": suite.duplicate_sequence(project_id, spec)}

    @router.patch("/projects/{project_id}/sequences/settings")
    @guarded
    def editor_sequences_settings(
        request: Request, project_id: str, spec: SequenceSettings
    ):
        return {"ok": True, "project": suite.update_sequence_settings(project_id, spec)}

    @router.get("/projects/{project_id}/sequence-index")
    @guarded
    def editor_sequence_index(request: Request, project_id: str):
        return {"ok": True, **suite.sequence_index(project_id)}

    @router.post("/projects/{project_id}/sequences/nest", status_code=201)
    @guarded
    def editor_sequences_nest(request: Request, project_id: str, spec: SequenceNest):
        return {"ok": True, "project": suite.nest_clips(project_id, spec)}

    @router.post("/projects/{project_id}/sequences/flatten")
    @guarded
    def editor_sequences_flatten(
        request: Request, project_id: str, spec: SequenceFlatten
    ):
        return {"ok": True, "project": suite.flatten_sequence(project_id, spec)}

    @router.patch("/projects/{project_id}/sequences/{sequence_id}")
    @guarded
    def editor_sequences_rename(
        request: Request, project_id: str, sequence_id: str, spec: SequencePatch
    ):
        return {"ok": True, "project": suite.rename_sequence(project_id, sequence_id, spec)}

    @router.post("/projects/{project_id}/sequences/{sequence_id}/delete")
    @guarded
    def editor_sequences_delete(
        request: Request, project_id: str, sequence_id: str, spec: SequenceDelete
    ):
        return {
            "ok": True,
            "project": suite.delete_sequence(project_id, sequence_id, spec.expectedRevision),
        }

    # -- item 20: multicam ---------------------------------------------
    @router.get("/projects/{project_id}/multicam")
    @guarded
    def editor_multicam_list(request: Request, project_id: str):
        return {"ok": True, **suite.list_multicam(project_id)}

    @router.post("/projects/{project_id}/multicam", status_code=201)
    @guarded
    def editor_multicam_create(
        request: Request, project_id: str, spec: MulticamCreate
    ):
        return {"ok": True, **suite.create_multicam(project_id, spec)}

    @router.patch("/projects/{project_id}/multicam/{multicam_id}")
    @guarded
    def editor_multicam_patch(request: Request,project_id: str,multicam_id: str,spec: MulticamPatch):
        from editor_core.edit_commands import EditCommandManager,SetMulticamCommand
        from copilot.task_groups import get_history
        result=EditCommandManager(suite,get_history(suite)).execute(project_id,
            SetMulticamCommand(source_id=multicam_id,changes=spec.model_dump(exclude={'expectedRevision'},exclude_none=True)),revision=spec.expectedRevision)
        return {'ok':True,**result}

    @router.post("/projects/{project_id}/multicam/cut")
    @guarded
    def editor_multicam_cut(request: Request, project_id: str, spec: MulticamCut):
        from editor_core.edit_commands import EditCommandManager,ApplyMulticamCommand
        from copilot.task_groups import get_history
        command=ApplyMulticamCommand(source_id=spec.multicamId,cuts=[c.model_dump(exclude_none=True) for c in spec.cuts],
            track_id=spec.trackId,audio_track_id=spec.audioTrackId,at_seconds=spec.atSeconds)
        # Keep an explicit API override without changing the saved source policy.
        if spec.audioMode is not None:
            command.audio_mode=spec.audioMode
        return {"ok": True, **EditCommandManager(suite,get_history(suite)).execute(project_id,command,revision=spec.expectedRevision)}

    @router.post("/projects/{project_id}/assets", status_code=201)
    @guarded
    def editor_assets_upload(
        request: Request,
        project_id: str,
        files: List[UploadFile] = File(...),
    ):
        if not files or len(files) > 50:
            raise EditorSuiteError(
                "INVALID_UPLOAD_COUNT",
                "Envie de 1 a 50 arquivos por vez.",
            )
        assets = [suite.add_upload(project_id, upload) for upload in files]
        return {
            "ok": True,
            "assets": assets,
            "project": suite.get_project(project_id),
        }

    @router.get("/projects/{project_id}/assets/{asset_id}/content")
    @guarded
    def editor_asset_content(
        request: Request,
        project_id: str,
        asset_id: str,
        download: bool = False,
    ):
        path, asset = suite.asset_path(project_id, asset_id)
        return FileResponse(
            path,
            media_type=asset.get("mediaType")
            or mimetypes.guess_type(path.name)[0]
            or "application/octet-stream",
            filename=asset["name"] if download else None,
        )

    @router.post("/projects/{project_id}/clips", status_code=201)
    @guarded
    def editor_clip_create(request: Request, project_id: str, spec: ClipCreate):
        return {"ok": True, "project": suite.add_clip(project_id, spec)}

    @router.get("/projects/{project_id}/assets/{asset_id}/scenes")
    @guarded
    def editor_asset_scenes(
        request: Request, project_id: str, asset_id: str, threshold: float = 0.35
    ):
        return {"ok": True, **suite.detect_asset_scenes(project_id, asset_id, threshold)}

    @router.post("/projects/{project_id}/import-image-sequence")
    @guarded
    def editor_import_image_sequence(
        request: Request, project_id: str, spec: ImageSequenceImport
    ):
        """Item 258: importa uma sequencia de imagens como video."""
        return {"ok": True, **suite.import_image_sequence(project_id, spec)}

    @router.post("/projects/{project_id}/batch-assets")
    @guarded
    def editor_batch_assets(request: Request, project_id: str, spec: BatchAssets):
        """Item 383: copia/proxy/transcodifica varios assets."""
        return {"ok": True, **suite.batch_assets(project_id, spec)}

    @router.post("/projects/{project_id}/assets/{asset_id}/copy")
    @guarded
    def editor_asset_copy(
        request: Request, project_id: str, asset_id: str, spec: CopyAsset
    ):
        """Item 252/255: duplica o arquivo do asset (proxy opcional)."""
        return {"ok": True, **suite.copy_asset(project_id, asset_id, spec)}

    @router.post("/projects/{project_id}/assets/{asset_id}/transcode")
    @guarded
    def editor_asset_transcode(
        request: Request, project_id: str, asset_id: str, spec: TranscodeSpec
    ):
        """Itens 253/256/257: re-codifica o asset (H.264/H.265/ProRes)."""
        return {"ok": True, **suite.transcode_asset(project_id, asset_id, spec)}

    @router.get("/projects/{project_id}/assets/{asset_id}/meters")
    @guarded
    def editor_asset_meters(request: Request, project_id: str, asset_id: str):
        """Item 188: pico/RMS por canal do audio do asset."""
        return {"ok": True, **suite.audio_meters(project_id, asset_id)}

    @router.post("/projects/{project_id}/shapes", status_code=201)
    @guarded
    def editor_shapes_create(request: Request, project_id: str, spec: ShapeCreate):
        """Item 104: cria uma forma grafica como sobreposicao."""
        return {"ok": True, **suite.add_shape_overlay(project_id, spec)}

    @router.get("/projects/{project_id}/assets/{asset_id}/beats")
    @guarded
    def editor_asset_beats(
        request: Request,
        project_id: str,
        asset_id: str,
        sensitivity: float = 1.5,
        minGap: float = 0.25,
    ):
        """Item 67: batidas detectadas no audio do asset."""
        return {
            "ok": True,
            **suite.detect_asset_beats(
                project_id, asset_id, sensitivity=sensitivity, min_gap=minGap
            ),
        }

    @router.post("/projects/{project_id}/clips/{clip_id}/beats")
    @guarded
    def editor_clip_beats(
        request: Request, project_id: str, clip_id: str, spec: BeatMarkers
    ):
        """Item 67: marca na timeline as batidas do audio do clipe."""
        return {
            "ok": True,
            **suite.add_beat_markers(
                project_id, spec.model_copy(update={"clipId": clip_id})
            ),
        }

    @router.post("/projects/{project_id}/clips/{clip_id}/color-match")
    @guarded
    def editor_clip_color_match(
        request: Request, project_id: str, clip_id: str, spec: ClipColorMatch
    ):
        """Item 55: casa a cor do clipe com a de um clipe de referencia."""
        return {
            "ok": True,
            **suite.color_match_clip(project_id, clip_id, spec),
        }

    # -- itens 135-141: organizacao de midia ---------------------------
    @router.get("/projects/{project_id}/bins")
    @guarded
    def editor_bins_list(request: Request, project_id: str):
        return {"ok": True, **suite.list_bins(project_id)}

    @router.post("/projects/{project_id}/bins", status_code=201)
    @guarded
    def editor_bins_create(request: Request, project_id: str, spec: BinCreate):
        return {"ok": True, **suite.create_bin(project_id, spec)}

    @router.patch("/projects/{project_id}/bins/{bin_id}")
    @guarded
    def editor_bins_rename(
        request: Request, project_id: str, bin_id: str, spec: BinPatch
    ):
        return {"ok": True, **suite.rename_bin(project_id, bin_id, spec)}

    @router.post("/projects/{project_id}/bins/{bin_id}/delete")
    @guarded
    def editor_bins_delete(
        request: Request, project_id: str, bin_id: str, expectedRevision: int
    ):
        return {"ok": True, **suite.delete_bin(project_id, bin_id, expectedRevision)}

    @router.patch("/projects/{project_id}/assets/{asset_id}/metadata")
    @guarded
    def editor_asset_metadata(
        request: Request, project_id: str, asset_id: str, spec: AssetMetadataPatch
    ):
        return {"ok": True, **suite.set_asset_metadata(project_id, asset_id, spec)}

    @router.get("/projects/{project_id}/smart-bins")
    @guarded
    def editor_smart_bins(request: Request, project_id: str):
        return {"ok": True, **suite.list_smart_bins(project_id)}

    @router.get("/projects/{project_id}/offline-media")
    @guarded
    def editor_offline_media(request: Request, project_id: str):
        return {"ok": True, **suite.offline_media(project_id)}

    @router.post("/projects/{project_id}/media/remove-unused")
    @guarded
    def editor_media_remove_unused(
        request: Request, project_id: str, spec: MediaRemoveUnused
    ):
        return {"ok": True, **suite.remove_unused_media(project_id, spec)}

    @router.post("/projects/{project_id}/consolidate")
    @guarded
    def editor_project_consolidate(
        request: Request, project_id: str, spec: ProjectConsolidate
    ):
        return {"ok": True, **suite.consolidate_project(project_id, spec)}

    @router.post("/projects/{project_id}/package")
    @guarded
    def editor_project_package(
        request: Request, project_id: str, spec: ProjectConsolidate
    ):
        return {"ok": True, **suite.package_project(project_id, spec)}

    @router.get("/projects/{project_id}/notes")
    @guarded
    def editor_project_notes(request: Request, project_id: str):
        return {"ok": True, **suite.get_project_notes(project_id)}

    @router.post("/projects/{project_id}/notes")
    @guarded
    def editor_project_set_notes(
        request: Request, project_id: str, spec: ProjectNotes
    ):
        return {"ok": True, **suite.set_project_notes(project_id, spec)}

    @router.get("/projects/{project_id}/cache")
    @guarded
    def editor_cache_info(request: Request, project_id: str):
        return {"ok": True, **suite.cache_info(project_id)}

    @router.post("/projects/{project_id}/cache/clear")
    @guarded
    def editor_cache_clear(request: Request, project_id: str, spec: CacheClear):
        return {"ok": True, **suite.clear_cache(project_id, spec)}

    @router.get("/projects/{project_id}/preflight-export")
    @guarded
    def editor_preflight_export(request: Request, project_id: str):
        return {"ok": True, **suite.preflight_export(project_id)}

    @router.get("/projects/{project_id}/media/search")
    @guarded
    def editor_media_search(request: Request, project_id: str, query: str = ""):
        return {"ok": True, **suite.search_media(project_id, query)}

    @router.post("/projects/{project_id}/media/auto-relink")
    @guarded
    def editor_media_auto_relink(request: Request, project_id: str, folder: str):
        return {"ok": True, **suite.auto_relink(project_id, folder)}

    @router.post("/projects/{project_id}/assets/{asset_id}/relink")
    @guarded
    def editor_asset_relink(
        request: Request, project_id: str, asset_id: str, spec: AssetRelink
    ):
        return {"ok": True, "asset": suite.relink_media(project_id, asset_id, spec)}

    @router.patch("/projects/{project_id}/clips/{clip_id}")
    @guarded
    def editor_clip_patch(
        request: Request,
        project_id: str,
        clip_id: str,
        patch: ClipPatch,
    ):
        return {"ok": True, "project": suite.patch_clip(project_id, clip_id, patch)}

    @router.delete("/projects/{project_id}/clips/{clip_id}")
    @guarded
    def editor_clip_delete(
        request: Request,
        project_id: str,
        clip_id: str,
        spec: ClipDelete,
    ):
        return {
            "ok": True,
            "project": suite.delete_clip(project_id, clip_id, spec.expectedRevision),
        }

    @router.get("/projects/{project_id}/clips/{clip_id}/reveal")
    @guarded
    def editor_clip_reveal(request: Request, project_id: str, clip_id: str):
        """Item 303: revela a midia (e o bin) de um clipe no painel."""
        return {"ok": True, **suite.reveal_in_project(project_id, clip_id)}

    @router.patch("/projects/{project_id}/clips/{clip_id}/split")
    @guarded
    def editor_clip_split(
        request: Request,
        project_id: str,
        clip_id: str,
        spec: ClipSplit,
    ):
        return {"ok": True, "project": suite.split_clip(project_id, clip_id, spec)}

    @router.post("/projects/{project_id}/clips/reorder")
    @guarded
    def editor_clip_reorder(request: Request, project_id: str, spec: ClipReorder):
        return {"ok": True, "project": suite.reorder_clips(project_id, spec)}

    # -- edicao: slip / nudge / agrupar (itens 298, 323, 331/332) ------
    @router.post("/projects/{project_id}/clips/{clip_id}/slip")
    @guarded
    def editor_clip_slip(
        request: Request, project_id: str, clip_id: str, spec: ClipSlip
    ):
        return {"ok": True, **suite.slip_clip(project_id, clip_id, spec)}

    @router.post("/projects/{project_id}/clips/{clip_id}/frame-hold")
    @guarded
    def editor_clip_frame_hold(
        request: Request, project_id: str, clip_id: str, spec: ClipFrameHold
    ):
        """Item 97: congela um quadro no meio do clipe."""
        return {"ok": True, **suite.add_frame_hold(project_id, clip_id, spec)}

    @router.post("/projects/{project_id}/clips/nudge")
    @guarded
    def editor_clip_nudge(request: Request, project_id: str, spec: ClipNudge):
        return {"ok": True, **suite.nudge_clips(project_id, spec)}

    @router.post("/projects/{project_id}/clips/group")
    @guarded
    def editor_clip_group(request: Request, project_id: str, spec: ClipGroup):
        return {"ok": True, **suite.group_clips(project_id, spec)}

    @router.post("/projects/{project_id}/clips/ungroup")
    @guarded
    def editor_clip_ungroup(request: Request, project_id: str, spec: ClipGroup):
        return {"ok": True, **suite.ungroup_clips(project_id, spec)}

    @router.post("/projects/{project_id}/clips/{clip_id}/roll")
    @guarded
    def editor_clip_roll(
        request: Request, project_id: str, clip_id: str, spec: ClipRoll
    ):
        return {"ok": True, **suite.roll_clip(project_id, clip_id, spec)}

    @router.post("/projects/{project_id}/clips/{clip_id}/slide")
    @guarded
    def editor_clip_slide(
        request: Request, project_id: str, clip_id: str, spec: ClipSlide
    ):
        return {"ok": True, **suite.slide_clip(project_id, clip_id, spec)}

    @router.post("/projects/{project_id}/clips/{clip_id}/extend")
    @guarded
    def editor_clip_extend(
        request: Request, project_id: str, clip_id: str, spec: ClipExtend
    ):
        return {"ok": True, **suite.extend_clip(project_id, clip_id, spec)}

    @router.post("/projects/{project_id}/clips/{clip_id}/rate-stretch")
    @guarded
    def editor_clip_rate_stretch(
        request: Request, project_id: str, clip_id: str, spec: ClipRateStretch
    ):
        return {"ok": True, **suite.rate_stretch(project_id, clip_id, spec)}

    @router.post("/projects/{project_id}/clips/synchronize")
    @guarded
    def editor_clip_synchronize(request: Request, project_id: str, spec: ClipSync):
        return {"ok": True, **suite.synchronize_clips(project_id, spec)}

    @router.post("/projects/{project_id}/clips/{clip_id}/interpret-fps")
    @guarded
    def editor_clip_interpret_fps(
        request: Request, project_id: str, clip_id: str, spec: ClipAssumeFrameRate
    ):
        return {"ok": True, **suite.assume_frame_rate(project_id, clip_id, spec)}

    @router.get("/projects/{project_id}/default-transition")
    @guarded
    def editor_default_transition(request: Request, project_id: str):
        return {"ok": True, **suite.get_default_transition(project_id)}

    @router.post("/projects/{project_id}/default-transition")
    @guarded
    def editor_set_default_transition(
        request: Request, project_id: str, spec: DefaultTransition
    ):
        return {"ok": True, **suite.set_default_transition(project_id, spec)}

    @router.post("/projects/{project_id}/audio/merge-external")
    @guarded
    def editor_merge_external_audio(
        request: Request, project_id: str, spec: MergeExternalAudio
    ):
        return {"ok": True, **suite.merge_external_audio(project_id, spec)}

    # -- trilhas (faixas) multiplas: item 8 -------------------------------
    @router.post("/projects/{project_id}/tracks", status_code=201)
    @guarded
    def editor_track_create(
        request: Request, project_id: str, spec: TrackCreate
    ):
        return {"ok": True, "project": suite.add_track(project_id, spec)}

    @router.patch("/projects/{project_id}/tracks/{track_id}")
    @guarded
    def editor_track_patch(
        request: Request, project_id: str, track_id: str, patch: TrackPatch
    ):
        return {"ok": True, "project": suite.patch_track(project_id, track_id, patch)}

    @router.delete("/projects/{project_id}/tracks/{track_id}")
    @guarded
    def editor_track_delete(
        request: Request, project_id: str, track_id: str, spec: TrackDelete
    ):
        return {
            "ok": True,
            "project": suite.remove_track(project_id, track_id, spec.expectedRevision),
        }

    @router.post("/projects/{project_id}/clips/{clip_id}/track")
    @guarded
    def editor_clip_move_track(
        request: Request, project_id: str, clip_id: str, spec: ClipMoveTrack
    ):
        return {
            "ok": True,
            "project": suite.move_clip_to_track(project_id, clip_id, spec),
        }

    # -- 83/84: copiar / colar / remover atributos -----------------------
    @router.post("/projects/{project_id}/clips/{clip_id}/attributes/copy")
    @guarded
    def editor_clip_attributes_copy(request: Request, project_id: str, clip_id: str):
        return {"ok": True, "attributes": suite.copy_clip_attributes(project_id, clip_id)}

    @router.post("/projects/{project_id}/clips/attributes/paste")
    @guarded
    def editor_clip_attributes_paste(
        request: Request, project_id: str, spec: ClipPasteAttributes
    ):
        return {"ok": True, "project": suite.paste_clip_attributes(project_id, spec)}

    @router.post("/projects/{project_id}/clips/{clip_id}/attributes/remove")
    @guarded
    def editor_clip_attributes_remove(
        request: Request, project_id: str, clip_id: str, spec: ClipRemoveAttributes
    ):
        return {"ok": True, "project": suite.remove_attributes(project_id, clip_id, spec)}

    @router.put("/projects/{project_id}/restore")
    @guarded
    def editor_project_restore(
        request: Request,
        project_id: str,
        spec: ProjectRestore,
    ):
        """1.2: desfazer/refazer. O snapshot e revalidado clip a clip."""
        return {"ok": True, "project": suite.restore_project(project_id, spec)}

    @router.post("/projects/{project_id}/renders", status_code=202)
    @guarded
    def editor_render_start(request: Request, project_id: str, spec: RenderCreate):
        return {"ok": True, "job": suite.start_render(project_id, spec)}

    @router.post("/projects/{project_id}/export-frame")
    @guarded
    def editor_export_frame(request: Request, project_id: str, spec: FrameCreate):
        """Item 273: exporta um quadro da timeline como PNG/JPEG/TIFF."""
        return suite.export_frame(project_id, spec)

    @router.post("/projects/{project_id}/review-copy")
    @guarded
    def editor_review_copy(request: Request, project_id: str, spec: ReviewCopy):
        """Item 377: copia leve (480p) do projeto para revisao."""
        return suite.export_review_copy(project_id, spec)

    @router.post("/projects/{project_id}/export-selection")
    @guarded
    def editor_export_selection(
        request: Request, project_id: str, spec: SelectionExport
    ):
        """Item 271: exporta apenas os clipes selecionados."""
        return suite.export_selected_clips(project_id, spec)

    @router.post("/projects/{project_id}/export-sequence")
    @guarded
    def editor_export_sequence(request: Request, project_id: str, spec: SequenceExport):
        """Item 272: exporta uma sequencia especifica do projeto."""
        return suite.export_sequence(project_id, spec)

    @router.post("/projects/{project_id}/batch-export")
    @guarded
    def editor_batch_export(request: Request, project_id: str, spec: BatchExport):
        """Item 270: exporta varias sequencias de uma vez."""
        return suite.batch_export_sequences(project_id, spec)

    @router.post("/projects/{project_id}/preview", status_code=202)
    @guarded
    def editor_preview_start(request: Request, project_id: str, spec: PreviewCreate):
        """2.1: gera o preview renderizado da timeline (job)."""
        return {"ok": True, "job": suite.start_preview(project_id, spec)}

    @router.get("/projects/{project_id}/preview")
    @guarded
    def editor_preview_state(request: Request, project_id: str):
        return {"ok": True, "preview": suite.preview_state(project_id)}

    @router.get("/projects/{project_id}/preview/content")
    @guarded
    def editor_preview_content(request: Request, project_id: str):
        return FileResponse(suite.preview_file(project_id), media_type="video/mp4")

    @router.post("/projects/{project_id}/captions", status_code=202)
    @guarded
    def editor_captions_start(
        request: Request,
        project_id: str,
        spec: CaptionCreate,
    ):
        return {"ok": True, "job": suite.start_captions(project_id, spec)}

    @router.post("/projects/{project_id}/captions/import")
    @guarded
    def editor_captions_import(
        request: Request,
        project_id: str,
        spec: CaptionImport,
    ):
        return {"ok": True, **suite.import_captions(project_id, spec)}

    @router.post("/projects/{project_id}/captions/export")
    @guarded
    def editor_captions_export(
        request: Request,
        project_id: str,
        spec: CaptionExport,
    ):
        return {"ok": True, **suite.export_captions(project_id, spec)}

    @router.get("/jobs")
    @guarded
    def editor_jobs(
        request: Request,
        projectId: str = "",
        limit: int = 50,
    ):
        return {"ok": True, "items": suite.list_jobs(projectId, limit)}

    @router.get("/jobs/{job_id}")
    @guarded
    def editor_job_get(request: Request, job_id: str):
        return {"ok": True, "job": suite.get_job(job_id)}

    @router.post("/jobs/{job_id}/cancel")
    @guarded
    def editor_job_cancel(request: Request, job_id: str):
        return {"ok": True, "job": suite.cancel_job(job_id)}

    @router.get("/projects/{project_id}/exports/{export_id}")
    @guarded
    def editor_export_get(
        request: Request,
        project_id: str,
        export_id: str,
        download: bool = False,
    ):
        path, export = suite.export_path(project_id, export_id)
        container = _export_container(export.get("container"))
        return FileResponse(
            path,
            media_type=str(container["mediaType"]),
            filename=export["filename"] if download else None,
        )

    @router.get("/projects/{project_id}/handoffs/capcut-local")
    @guarded
    def editor_capcut_local_handoff(
        request: Request,
        project_id: str,
        mode: Literal["quick", "editable"] = "quick",
    ):
        path, metadata = suite.capcut_local_handoff_path(project_id, mode)
        return FileResponse(
            path,
            media_type="application/zip",
            filename=metadata["filename"],
            headers={
                "X-Pemara-Handoff-Mode": metadata["mode"],
                "X-Pemara-Handoff-SHA256": metadata["sha256"],
            },
        )

    @router.get("/voices")
    @guarded
    def editor_voices(request: Request):
        capabilities = suite.capabilities()["voice"]
        return {"ok": True, **capabilities}

    @router.post("/voices", status_code=201)
    @guarded
    def editor_voice_profile_create(
        request: Request,
        name: str = Form(...),
        consent: str = Form(...),
        file: UploadFile = File(...),
    ):
        accepted = consent.strip().lower() in {"1", "true", "yes", "sim", "on"}
        return {
            "ok": True,
            "voiceProfile": suite.create_voice_profile(name, accepted, file),
        }

    @router.post("/projects/{project_id}/voices", status_code=202)
    @guarded
    def editor_voice_create(request: Request, project_id: str, spec: VoiceCreate):
        return {"ok": True, "job": suite.start_voice(project_id, spec)}

    @router.get("/projects/{project_id}/analysis")
    @guarded
    def editor_analysis_get(request: Request, project_id: str):
        return {"ok": True, **suite.project_analysis(project_id)}

    @router.post("/projects/{project_id}/analysis", status_code=202)
    @guarded
    def editor_analysis_start(request: Request, project_id: str, spec: CaptionCreate):
        return {"ok": True, "job": suite.start_captions(project_id, spec.model_copy(update={"mode": "analyze"}))}

    @router.post("/projects/{project_id}/assistant/jobs", status_code=202)
    @guarded
    def editor_assistant_start(request: Request, project_id: str, spec: AssistantCreate):
        return {"ok": True, "job": suite.start_assistant(project_id, spec)}

    @router.post("/projects/{project_id}/assistant")
    @guarded
    def editor_assistant(request: Request, project_id: str, spec: AssistantCreate):
        return suite.assist(project_id, spec)

    @router.post("/projects/{project_id}/assistant/apply")
    @guarded
    def editor_assistant_apply(
        request: Request,
        project_id: str,
        spec: AssistantApply,
    ):
        return suite.apply_assistant_proposal(project_id, spec)

    return router
