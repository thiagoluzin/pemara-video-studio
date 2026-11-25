"""Tool Router (FASE 15, secoes 109/120 do plano).

UM roteador para UI, Copiloto e MCP futuros: `namespace.acao` vira chamada
ao Editor Core com revisao fresca. Ferramentas antigas (`rename_project`,
`split_clip`, ...) continuam funcionando — nada quebra na migracao.

Namespaces com motor ausente (scene_text, ai) NAO sao registrados:
`call` responde UNKNOWN_TOOL/ENGINE_UNAVAILABLE em vez de fingir.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from editor_suite import (  # noqa: E402
    AssetMetadataPatch,
    AssetRelink,
    MediaRemoveUnused,
    BinCreate,
    BeatMarkers,
    BinPatch,
    ClipColorMatch,
    ClipCreate,
    CopyAsset,
    ClipGroup,
    ClipNudge,
    ClipPatch,
    ClipReorder,
    ClipRoll,
    ClipSlide,
    ClipExtend,
    ClipRateStretch,
    CacheClear,
    ClipAssumeFrameRate,
    ClipSlip,
    ClipSplit,
    ClipSync,
    ClipFrameHold,
    DefaultTransition,
    EditorSuiteError,
    FrameCreate,
    GradePatch,
    ImageSequenceImport,
    MacroSave,
    MacroStep,
    MergeExternalAudio,
    ProjectConsolidate,
    ProjectCreate,
    ProjectNotes,
    ProjectPatch,
    PluginInstall,
    PluginPatch,
    BatchAssets,
    BatchExport,
    RenderCreate,
    ReviewCopy,
    SelectionExport,
    SequenceExport,
    MulticamAngleCut,
    MulticamCreate,
    MulticamCut,
    SequenceCreate,
    SequenceDuplicate,
    SequenceFlatten,
    SequenceNest,
    SequenceOpen,
    SequenceSettings,
    ShapeCreate,
    ShortcutPatch,
    TimecodeOverlay,
    TranscodeSpec,
    VersionRestore,
    WorkspaceSave,
)


def _revision(suite: Any, project_id: str) -> int:
    return int(suite.get_project(project_id).get("revision") or 0)


def _project_clips(suite: Any, project_id: str) -> list:
    return list(suite.get_project(project_id).get("clips", []))


def _find_clip(suite: Any, project_id: str, clip_id: str) -> dict:
    for clip in _project_clips(suite, project_id):
        if clip.get("clipId") == clip_id:
            return clip
    raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)


# -- project.* ---------------------------------------------------------------
def _project_create(suite: Any, project_id: str, args: dict) -> dict:
    name = str(args.get("name") or "Sem titulo")[:160]
    return {"project": suite.create_project(ProjectCreate(name=name))}


def _project_open(suite: Any, project_id: str, args: dict) -> dict:
    return {"project": suite.get_project(project_id)}


def _project_rename(suite: Any, project_id: str, args: dict) -> dict:
    name = str(args.get("name") or "").strip()
    if not name:
        raise EditorSuiteError("INVALID_NAME", "Informe o nome.", 422)
    from editor_core.common import _safe_project_name
    current=suite.get_project(project_id)
    if current.get('name')==_safe_project_name(name[:160]):return {'project':current}
    project = suite.patch_project(
        project_id, ProjectPatch(name=name[:160], expectedRevision=_revision(suite, project_id))
    )
    return {"project": project}


def _project_close(suite: Any, project_id: str, args: dict) -> dict:
    suite.get_project(project_id)  # valida existencia; sem estado remoto
    return {"ok": True, "projectId": project_id}


def _project_autosave(suite: Any, project_id: str, args: dict) -> dict:
    # O core salva a cada operacao: autosave e sempre verdadeiro.
    project = suite.get_project(project_id)
    return {"ok": True, "revision": project.get("revision")}


def _project_consolidate(suite: Any, project_id: str, args: dict) -> dict:
    """Item 143: copia so a midia usada para uma pasta de destino."""
    return suite.consolidate_project(
        project_id,
        ProjectConsolidate(
            expectedRevision=_revision(suite, project_id),
            destination=str(args.get("destination") or ""),
            includeAll=bool(args.get("includeAll")),
            zip=bool(args.get("zip")),
        ),
    )


def _system_audio_diagnostics(suite: Any, project_id: str, args: dict) -> dict:
    """Item 416: dispositivos de audio vistos pelo FFmpeg."""
    return suite.audio_diagnostics()


def _system_plugin_diagnostics(suite: Any, project_id: str, args: dict) -> dict:
    """Item 417: o que esta carregado no editor."""
    return suite.plugin_diagnostics()


def _system_camera_formats(suite: Any, project_id: str, args: dict) -> dict:
    """Item 260: codecs de camera/RAW disponiveis no FFmpeg local."""
    return suite.camera_formats()


def _grade_options(suite: Any, project_id: str, args: dict) -> dict:
    """Item 392: catalogo de cor (presets e campos) para o copiloto."""
    return suite.grade_options()


def _grade_set(suite: Any, project_id: str, args: dict) -> dict:
    """Item 392: aplica preset/campos de cor pelo copiloto."""
    campos = {
        chave: args[chave]
        for chave in (
            "enabled", "preset", "brightness", "contrast", "saturation",
            "temperature", "blur", "sharpen", "vignette", "toneMap",
            "colorManagement", "curves", "wheels", "hslSecondary", "lut",
        )
        if chave in args
    }
    return {
        "project": suite.set_grade(
            project_id,
            GradePatch(expectedRevision=_revision(suite, project_id), **campos),
        )
    }


def _grade_color_match(suite: Any, project_id: str, args: dict) -> dict:
    """Item 55: casa a cor de um clipe com a de outro (referencia)."""
    return suite.color_match_clip(
        project_id,
        str(args.get("clipId") or ""),
        ClipColorMatch(
            expectedRevision=_revision(suite, project_id),
            referenceClipId=str(args.get("referenceClipId") or ""),
            strength=float(args.get("strength", 1.0) or 1.0),
            at=float(args.get("at", 0.0) or 0.0),
        ),
    )


def _plugin_list(suite: Any, project_id: str, args: dict) -> dict:
    """Item 379: plugins instalados."""
    return suite.list_plugins()


def _plugin_install(suite: Any, project_id: str, args: dict) -> dict:
    return suite.install_plugin(
        PluginInstall(
            source=str(args.get("source") or ""),
            name=str(args.get("name") or "") or None,
        )
    )


def _plugin_patch(suite: Any, project_id: str, args: dict) -> dict:
    return suite.patch_plugin(
        str(args.get("pluginId") or ""),
        PluginPatch(
            enabled=args.get("enabled"),
            source=str(args.get("source") or "") or None,
        ),
    )


def _plugin_remove(suite: Any, project_id: str, args: dict) -> dict:
    return suite.remove_plugin(str(args.get("pluginId") or ""))


def _workspace_list(suite: Any, project_id: str, args: dict) -> dict:
    """Itens 282-289: lista os workspaces de layout."""
    return suite.list_workspaces()


def _workspace_save(suite: Any, project_id: str, args: dict) -> dict:
    return suite.save_workspace(
        WorkspaceSave(
            name=str(args.get("name") or "Workspace"),
            layout=dict(args.get("layout") or {}),
        )
    )


def _workspace_apply(suite: Any, project_id: str, args: dict) -> dict:
    return suite.apply_workspace(str(args.get("workspaceId") or ""))


def _workspace_delete(suite: Any, project_id: str, args: dict) -> dict:
    return suite.delete_workspace(str(args.get("workspaceId") or ""))


def _workspace_reset(suite: Any, project_id: str, args: dict) -> dict:
    return suite.reset_workspaces()


def _app_shortcuts(suite: Any, project_id: str, args: dict) -> dict:
    """Item 290: atalhos efetivos e conflitos."""
    return suite.list_shortcuts()


def _app_set_shortcut(suite: Any, project_id: str, args: dict) -> dict:
    """Item 290: sobrepoe/limpa um atalho."""
    return suite.set_shortcut(
        ShortcutPatch(
            action=str(args.get("action") or ""),
            keys=str(args.get("keys") or ""),
        )
    )


def _app_reset_shortcuts(suite: Any, project_id: str, args: dict) -> dict:
    return suite.reset_shortcuts()


def _project_history(suite: Any, project_id: str, args: dict) -> dict:
    """Item 275: revisoes guardadas do projeto."""
    return suite.list_history(project_id)


def _project_explain_changes(suite: Any, project_id: str, args: dict) -> dict:
    """Item 390: resumo legivel das ultimas mudancas."""
    return suite.explain_changes(project_id)


def _project_restore_version(suite: Any, project_id: str, args: dict) -> dict:
    """Item 275: reabre uma revisao antiga como nova revisao."""
    return {
        "project": suite.restore_revision(
            project_id,
            VersionRestore(
                expectedRevision=_revision(suite, project_id),
                revision=int(args.get("revision") or 1),
            ),
        )
    }


def _graphics_add_shape(suite: Any, project_id: str, args: dict) -> dict:
    """Item 104: cria uma forma grafica como sobreposicao."""
    campos = {
        chave: args[chave]
        for chave in (
            "shape", "color", "opacity", "x", "y", "w", "h", "points",
            "thickness", "duration", "timelineStart",
        )
        if chave in args
    }
    return suite.add_shape_overlay(
        project_id,
        ShapeCreate(expectedRevision=_revision(suite, project_id), **campos),
    )


def _macro_list(suite: Any, project_id: str, args: dict) -> dict:
    """Item 382: macros gravados no projeto."""
    return suite.list_macros(project_id)


def _macro_save(suite: Any, project_id: str, args: dict) -> dict:
    """Item 382: cria/atualiza um macro a partir de passos `{tool, args}`."""
    passos = args.get("steps")
    if not isinstance(passos, list) or not passos:
        raise EditorSuiteError("INVALID_MACRO", "Informe os passos do macro.", 422)
    return suite.save_macro(
        project_id,
        MacroSave(
            expectedRevision=_revision(suite, project_id),
            name=str(args.get("name") or ""),
            macroId=str(args.get("macroId") or "") or None,
            steps=[
                MacroStep(tool=str(p.get("tool") or ""), args=dict(p.get("args") or {}))
                for p in passos
                if isinstance(p, dict)
            ],
        ),
    )


def _macro_delete(suite: Any, project_id: str, args: dict) -> dict:
    """Item 382: apaga um macro."""
    return suite.delete_macro(project_id, str(args.get("macroId") or ""))


def _macro_run(suite: Any, project_id: str, args: dict) -> dict:
    """Item 382: executa um macro."""
    return suite.run_macro(project_id, str(args.get("macroId") or ""))


def _project_set_timecode(suite: Any, project_id: str, args: dict) -> dict:
    """Item 236: overlay de timecode do projeto."""
    campos = {k: args[k] for k in ("enabled", "position", "fontSize", "color", "box") if k in args}
    return {
        "project": suite.set_timecode(
            project_id,
            TimecodeOverlay(expectedRevision=_revision(suite, project_id), **campos),
        )
    }


def _project_notes(suite: Any, project_id: str, args: dict) -> dict:
    """Item 374: anotacoes livres do projeto."""
    return suite.get_project_notes(project_id)


def _project_set_notes(suite: Any, project_id: str, args: dict) -> dict:
    """Item 374: grava as anotacoes livres do projeto."""
    return {
        "project": suite.set_project_notes(
            project_id,
            ProjectNotes(
                expectedRevision=_revision(suite, project_id),
                notes=str(args.get("notes") or ""),
            ),
        )
    }


def _project_package(suite: Any, project_id: str, args: dict) -> dict:
    """Item 144: pacote completo do projeto (opcionalmente em zip)."""
    return suite.package_project(
        project_id,
        ProjectConsolidate(
            expectedRevision=_revision(suite, project_id),
            destination=str(args.get("destination") or ""),
            includeAll=True,
            zip=bool(args.get("zip")),
        ),
    )


# -- timeline.* ------------------------------------------------------------------
def _timeline_add_clip(suite: Any, project_id: str, args: dict) -> dict:
    track = str(args.get("track") or "video")
    spec_args: dict[str, Any] = {
        "expectedRevision": _revision(suite, project_id),
        "track": track,
    }
    for key in (
        "assetId",
        "text",
        "sourceStart",
        "sourceEnd",
        "timelineStart",
        "duration",
        "volume",
        "label",
        "speed",
    ):
        if args.get(key) is not None:
            spec_args[key] = args[key]
    project = suite.add_clip(project_id, ClipCreate(**spec_args))
    return {"project": project}


def _timeline_remove_clip(suite: Any, project_id: str, args: dict) -> dict:
    project = suite.delete_clip(project_id, str(args.get("clipId")), _revision(suite, project_id))
    return {"project": project}


def _timeline_split_clip(suite: Any, project_id: str, args: dict) -> dict:
    project = suite.split_clip(
        project_id,
        str(args.get("clipId")),
        ClipSplit(
            expectedRevision=_revision(suite, project_id),
            atSeconds=float(args.get("atSeconds", 0.0)),
        ),
    )
    return {"project": project}


def _timeline_frame_hold(suite: Any, project_id: str, args: dict) -> dict:
    """Item 97: congela um quadro no meio do clipe."""
    return suite.add_frame_hold(
        project_id,
        str(args.get("clipId")),
        ClipFrameHold(
            expectedRevision=_revision(suite, project_id),
            atSeconds=float(args.get("atSeconds", 0.0)),
            duration=float(args.get("duration", 1.0)),
        ),
    )


def _timeline_trim_clip(suite: Any, project_id: str, args: dict) -> dict:
    patch_args: dict[str, Any] = {"expectedRevision": _revision(suite, project_id)}
    for key in ("sourceStart", "sourceEnd", "duration"):
        if args.get(key) is not None:
            patch_args[key] = args[key]
    project = suite.patch_clip(project_id, str(args.get("clipId")), ClipPatch(**patch_args))
    return {"project": project}


def _timeline_move_clip(suite: Any, project_id: str, args: dict) -> dict:
    clip = _find_clip(suite, project_id, str(args.get("clipId")))
    revision = _revision(suite, project_id)
    if clip.get("track") == "video" and args.get("order") is not None:
        patch = ClipPatch(expectedRevision=revision, order=int(args["order"]))
    else:
        patch = ClipPatch(
            expectedRevision=revision,
            timelineStart=max(0.0, float(args.get("start", args.get("timelineStart", 0.0)))),
        )
    project = suite.patch_clip(project_id, str(args.get("clipId")), patch)
    return {"project": project}


def _timeline_reorder_clip(suite: Any, project_id: str, args: dict) -> dict:
    clip_ids = args.get("clipIds")
    if not isinstance(clip_ids, list) or not clip_ids:
        raise EditorSuiteError("INVALID_ORDER", "Informe clipIds.", 422)
    project = suite.reorder_clips(
        project_id,
        ClipReorder(
            expectedRevision=_revision(suite, project_id),
            track=str(args.get("track") or "video"),
            clipIds=[str(c) for c in clip_ids],
        ),
    )
    return {"project": project}


def _timeline_set_speed(suite: Any, project_id: str, args: dict) -> dict:
    """Velocidade e, item 18, time remapping (reverse/freeze)."""
    campos: dict[str, Any] = {"speed": float(args.get("speed", 1.0))}
    if "reverse" in args:
        campos["reverse"] = bool(args.get("reverse"))
    if "freeze" in args:
        campos["freeze"] = bool(args.get("freeze"))
    if isinstance(args.get("speedRamp"), list):
        campos["speedRamp"] = args.get("speedRamp")
    project = suite.patch_clip(
        project_id,
        str(args.get("clipId")),
        ClipPatch(expectedRevision=_revision(suite, project_id), **campos),
    )
    return {"project": project}


def _timeline_slip(suite: Any, project_id: str, args: dict) -> dict:
    """Item 323: desliza a janela de fonte do clipe."""
    return suite.slip_clip(
        project_id,
        str(args.get("clipId") or ""),
        ClipSlip(
            expectedRevision=_revision(suite, project_id),
            delta=float(args.get("delta", 0.0) or 0.0),
        ),
    )


def _timeline_nudge(suite: Any, project_id: str, args: dict) -> dict:
    """Itens 331/332: move clipes por frames (ou delta em segundos)."""
    ids = [str(cid) for cid in (args.get("clipIds") or []) if str(cid)]
    if args.get("delta") is not None:
        delta = float(args.get("delta") or 0.0)
    else:
        fps = float(
            (suite.get_project(project_id).get("settings") or {}).get("fps") or 30.0
        )
        delta = float(args.get("frames") or 0.0) / max(1.0, fps)
    return suite.nudge_clips(
        project_id,
        ClipNudge(
            expectedRevision=_revision(suite, project_id), clipIds=ids, delta=delta
        ),
    )


def _timeline_group(suite: Any, project_id: str, args: dict) -> dict:
    """Item 298: agrupa clipes."""
    ids = [str(cid) for cid in (args.get("clipIds") or []) if str(cid)]
    return suite.group_clips(
        project_id,
        ClipGroup(expectedRevision=_revision(suite, project_id), clipIds=ids),
    )


def _timeline_ungroup(suite: Any, project_id: str, args: dict) -> dict:
    """Item 298: desagrupa clipes."""
    ids = [str(cid) for cid in (args.get("clipIds") or []) if str(cid)]
    return suite.ungroup_clips(
        project_id,
        ClipGroup(expectedRevision=_revision(suite, project_id), clipIds=ids),
    )


def _timeline_roll(suite: Any, project_id: str, args: dict) -> dict:
    """Item 320: rolling edit entre o clipe e o vizinho seguinte."""
    return suite.roll_clip(
        project_id,
        str(args.get("clipId") or ""),
        ClipRoll(
            expectedRevision=_revision(suite, project_id),
            delta=float(args.get("delta", 0.0) or 0.0),
        ),
    )


def _timeline_slide(suite: Any, project_id: str, args: dict) -> dict:
    """Item 324: slide do clipe no tempo."""
    return suite.slide_clip(
        project_id,
        str(args.get("clipId") or ""),
        ClipSlide(
            expectedRevision=_revision(suite, project_id),
            delta=float(args.get("delta", 0.0) or 0.0),
        ),
    )


def _timeline_extend(suite: Any, project_id: str, args: dict) -> dict:
    """Item 333: estende a borda do clipe ate um tempo."""
    return suite.extend_clip(
        project_id,
        str(args.get("clipId") or ""),
        ClipExtend(
            expectedRevision=_revision(suite, project_id),
            toSeconds=float(args.get("toSeconds", 0.0) or 0.0),
            edge=str(args.get("edge") or "end"),
        ),
    )


def _timeline_rate_stretch(suite: Any, project_id: str, args: dict) -> dict:
    """Item 321: velocidade para encaixar numa duracao alvo."""
    return suite.rate_stretch(
        project_id,
        str(args.get("clipId") or ""),
        ClipRateStretch(
            expectedRevision=_revision(suite, project_id),
            targetDuration=float(args.get("targetDuration", 0.0) or 0.0),
        ),
    )


def _timeline_assume_frame_rate(suite: Any, project_id: str, args: dict) -> dict:
    """Item 337: interpreta o clipe numa taxa de quadros diferente."""
    return suite.assume_frame_rate(
        project_id,
        str(args.get("clipId") or ""),
        ClipAssumeFrameRate(
            expectedRevision=_revision(suite, project_id),
            fps=float(args.get("fps", 0.0) or 0.0),
        ),
    )


def _timeline_default_transition(suite: Any, project_id: str, args: dict) -> dict:
    """Item 88: transicao padrao atual do projeto."""
    return suite.get_default_transition(project_id)


def _timeline_set_default_transition(suite: Any, project_id: str, args: dict) -> dict:
    """Item 88: define a transicao padrao (atalho de aplicar)."""
    return suite.set_default_transition(
        project_id,
        DefaultTransition(
            expectedRevision=_revision(suite, project_id),
            type=str(args.get("type") or "cross_dissolve"),
            duration=float(args.get("duration", 0.6) or 0.6),
            direction=str(args.get("direction") or "") or None,
            alignment=str(args.get("alignment") or "end"),
            easing=str(args.get("easing") or "linear"),
        ),
    )


def _timeline_synchronize(suite: Any, project_id: str, args: dict) -> dict:
    """Item 335: alinha clipes selecionados (start/end)."""
    ids = [str(cid) for cid in (args.get("clipIds") or []) if str(cid)]
    return suite.synchronize_clips(
        project_id,
        ClipSync(
            expectedRevision=_revision(suite, project_id),
            clipIds=ids,
            mode=str(args.get("mode") or "start"),
        ),
    )


def _timeline_set_volume(suite: Any, project_id: str, args: dict) -> dict:
    project = suite.patch_clip(
        project_id,
        str(args.get("clipId")),
        ClipPatch(
            expectedRevision=_revision(suite, project_id),
            volume=max(0.0, min(4.0, float(args.get("volume", 1.0)))),
        ),
    )
    return {"project": project}


def _timeline_add_transition(suite: Any, project_id: str, args: dict) -> dict:
    from editor_suite import ClipTransition  # noqa: E402

    project = suite.patch_clip(
        project_id,
        str(args.get("clipId")),
        ClipPatch(
            expectedRevision=_revision(suite, project_id),
            transitionIn=ClipTransition(
                type=str(args.get("transitionType", "fade")),
                duration=max(0.2, min(2.0, float(args.get("transitionDuration", 0.6)))),
            ),
        ),
    )
    return {"project": project}


def _timeline_remove_transition(suite: Any, project_id: str, args: dict) -> dict:
    project = suite.patch_clip(
        project_id,
        str(args.get("clipId")),
        ClipPatch(expectedRevision=_revision(suite, project_id), clearTransition=True),
    )
    return {"project": project}


def _timeline_add_effect(suite: Any, project_id: str, args: dict) -> dict:
    from editor_suite import ClipEffect  # noqa: E402

    project = suite.patch_clip(
        project_id,
        str(args.get("clipId")),
        ClipPatch(
            expectedRevision=_revision(suite, project_id),
            effects=[
                ClipEffect(
                    type=str(args.get("effectType", "brightness")),
                    value=float(args.get("effectValue", 0.0)),
                )
            ],
        ),
    )
    return {"project": project}


def _timeline_remove_effect(suite: Any, project_id: str, args: dict) -> dict:
    project = suite.patch_clip(
        project_id,
        str(args.get("clipId")),
        ClipPatch(expectedRevision=_revision(suite, project_id), clearEffects=True),
    )
    return {"project": project}


# -- media.* ----------------------------------------------------------------------
def _media_import(suite: Any, project_id: str, args: dict) -> dict:
    path = str(args.get("path") or "")
    if not path:
        raise EditorSuiteError("INVALID_PATH", "Informe o caminho.", 422)
    return {"asset": suite.add_local_file(project_id, path)}


def _media_inspect(suite: Any, project_id: str, args: dict) -> dict:
    path, asset = suite.asset_path(project_id, str(args.get("assetId")))
    asset["absolutePath"] = str(path)
    return {"asset": asset}


def _media_create_proxy(suite: Any, project_id: str, args: dict) -> dict:
    return {"asset": suite.create_proxy(project_id, str(args.get("assetId")))}


def _media_detect_scenes(suite: Any, project_id: str, args: dict) -> dict:
    """Item 21: cortes de cena do video (limiar opcional)."""
    return suite.detect_asset_scenes(
        project_id,
        str(args.get("assetId") or ""),
        float(args.get("threshold", 0.35) or 0.35),
    )


def _media_add_scene_cuts(suite: Any, project_id: str, args: dict) -> dict:
    """Item 21: divide o clipe nos cortes de cena detectados."""
    return suite.add_scene_cuts(
        project_id,
        str(args.get("assetId") or ""),
        str(args.get("clipId") or ""),
        float(args.get("threshold", 0.35) or 0.35),
    )


def _media_create_subclip(suite: Any, project_id: str, args: dict) -> dict:
    """Item 246/306: recorta um trecho do asset como novo asset."""
    return {
        "asset": suite.create_subclip(
            project_id,
            str(args.get("assetId") or ""),
            float(args.get("start", 0.0) or 0.0),
            float(args.get("duration", 0.0) or 0.0),
        )
    }


# -- media.* organizacao (itens 135-141) -------------------------------------
def _media_bins(suite: Any, project_id: str, args: dict) -> dict:
    return suite.list_bins(project_id)


def _media_create_bin(suite: Any, project_id: str, args: dict) -> dict:
    return suite.create_bin(
        project_id,
        BinCreate(expectedRevision=_revision(suite, project_id), name=str(args.get("name") or "")),
    )


def _media_rename_bin(suite: Any, project_id: str, args: dict) -> dict:
    return suite.rename_bin(
        project_id,
        str(args.get("binId") or ""),
        BinPatch(expectedRevision=_revision(suite, project_id), name=str(args.get("name") or "")),
    )


def _media_delete_bin(suite: Any, project_id: str, args: dict) -> dict:
    return suite.delete_bin(
        project_id, str(args.get("binId") or ""), _revision(suite, project_id)
    )


def _media_set_metadata(suite: Any, project_id: str, args: dict) -> dict:
    return suite.set_asset_metadata(
        project_id,
        str(args.get("assetId") or ""),
        AssetMetadataPatch(
            expectedRevision=_revision(suite, project_id),
            rating=args.get("rating"),
            favorite=args.get("favorite"),
            label=args.get("label"),
            binId=args.get("binId"),
            tags=args.get("tags"),
            description=args.get("description"),
        ),
    )


def _media_smart_bins(suite: Any, project_id: str, args: dict) -> dict:
    return suite.list_smart_bins(project_id)


def _media_offline(suite: Any, project_id: str, args: dict) -> dict:
    return suite.offline_media(project_id)


def _media_relink(suite: Any, project_id: str, args: dict) -> dict:
    return {
        "asset": suite.relink_media(
            project_id,
            str(args.get("assetId") or ""),
            AssetRelink(
                expectedRevision=_revision(suite, project_id),
                path=str(args.get("path") or ""),
            ),
        )
    }


def _media_search(suite: Any, project_id: str, args: dict) -> dict:
    """Item 133: busca por nome/rotulo/tags/descricao."""
    return suite.search_media(project_id, str(args.get("query") or ""))


def _media_auto_relink(suite: Any, project_id: str, args: dict) -> dict:
    """Item 142: reconecta os ausentes procurando pelo nome numa pasta."""
    return suite.auto_relink(project_id, str(args.get("folder") or ""))


def _audio_merge_external(suite: Any, project_id: str, args: dict) -> dict:
    """Item 341: casa um audio externo com o clipe de camera."""
    return suite.merge_external_audio(
        project_id,
        MergeExternalAudio(
            expectedRevision=_revision(suite, project_id),
            clipId=str(args.get("clipId") or ""),
            assetId=str(args.get("assetId") or ""),
        ),
    )


def _media_remove_unused(suite: Any, project_id: str, args: dict) -> dict:
    """Item 280: tira da biblioteca os assets sem clipe."""
    return suite.remove_unused_media(
        project_id,
        MediaRemoveUnused(
            expectedRevision=_revision(suite, project_id),
            dryRun=bool(args.get("dryRun")),
        ),
    )


def _media_detect_black(suite: Any, project_id: str, args: dict) -> dict:
    """Item 348: trechos pretos do video."""
    return suite.detect_asset_black_frames(
        project_id,
        str(args.get("assetId") or ""),
        float(args.get("minDuration", 0.3) or 0.3),
    )


def _media_detect_freeze(suite: Any, project_id: str, args: dict) -> dict:
    """Item 346: trechos congelados/repetidos."""
    return suite.detect_asset_freeze_frames(
        project_id,
        str(args.get("assetId") or ""),
        float(args.get("noiseDb", -60.0) or -60.0),
        float(args.get("minDuration", 0.5) or 0.5),
    )


def _media_detect_flash(suite: Any, project_id: str, args: dict) -> dict:
    """Item 350: quadros claros (flash) muito curtos."""
    return suite.detect_asset_flash_frames(
        project_id,
        str(args.get("assetId") or ""),
        float(args.get("minDuration", 0.02) or 0.02),
        float(args.get("maxDuration", 0.20) or 0.20),
    )


def _media_import_sequence(suite: Any, project_id: str, args: dict) -> dict:
    """Item 258: importa uma sequencia de imagens numeradas como video."""
    return suite.import_image_sequence(
        project_id,
        ImageSequenceImport(
            expectedRevision=_revision(suite, project_id),
            folder=str(args.get("folder") or ""),
            pattern=str(args.get("pattern") or "%04d.png"),
            fps=float(args.get("fps") or 24.0),
            name=str(args.get("name") or "Sequencia de imagens"),
        ),
    )


def _media_batch(suite: Any, project_id: str, args: dict) -> dict:
    """Item 383: processa varios assets (copy/proxy/transcode)."""
    ids = args.get("assetIds")
    if not isinstance(ids, list) or not ids:
        raise EditorSuiteError("INVALID_SELECTION", "Informe assetIds.", 422)
    return suite.batch_assets(
        project_id,
        BatchAssets(
            assetIds=[str(a) for a in ids],
            operation=str(args.get("operation") or "copy"),
            makeProxy=bool(args.get("makeProxy")),
            proxyPreset=str(args.get("proxyPreset") or "720p"),
            codec=str(args.get("codec") or "h264"),
        ),
    )


def _media_copy_asset(suite: Any, project_id: str, args: dict) -> dict:
    """Item 252/255: duplica o asset (proxy opcional)."""
    return suite.copy_asset(
        project_id,
        str(args.get("assetId") or ""),
        CopyAsset(
            expectedRevision=_revision(suite, project_id),
            makeProxy=bool(args.get("makeProxy")),
            proxyPreset=str(args.get("proxyPreset") or "720p"),
        ),
    )


def _media_transcode(suite: Any, project_id: str, args: dict) -> dict:
    """Itens 253/256/257: transcodifica o asset."""
    return suite.transcode_asset(
        project_id,
        str(args.get("assetId") or ""),
        TranscodeSpec(
            expectedRevision=_revision(suite, project_id),
            codec=str(args.get("codec") or "h264"),
            crf=args.get("crf"),
        ),
    )


def _media_meters(suite: Any, project_id: str, args: dict) -> dict:
    """Item 188: niveis (pico/RMS) do audio do asset."""
    return suite.audio_meters(project_id, str(args.get("assetId") or ""))


def _media_beats(suite: Any, project_id: str, args: dict) -> dict:
    """Item 67: batidas no audio de um asset."""
    return suite.detect_asset_beats(
        project_id,
        str(args.get("assetId") or ""),
        sensitivity=float(args.get("sensitivity", 1.5) or 1.5),
        min_gap=float(args.get("minGap", 0.25) or 0.25),
    )


def _timeline_beat_markers(suite: Any, project_id: str, args: dict) -> dict:
    """Item 67: marca as batidas do clipe na timeline."""
    return suite.add_beat_markers(
        project_id,
        BeatMarkers(
            expectedRevision=_revision(suite, project_id),
            clipId=str(args.get("clipId") or ""),
            sensitivity=float(args.get("sensitivity", 1.5) or 1.5),
            minGap=float(args.get("minGap", 0.25) or 0.25),
        ),
    )


def _media_detect_dropped(suite: Any, project_id: str, args: dict) -> dict:
    """Item 347: quadros perdidos (buracos nos timestamps)."""
    return suite.detect_asset_dropped_frames(
        project_id,
        str(args.get("assetId") or ""),
        float(args.get("tolerance", 1.5) or 1.5),
    )


def _media_quality_check(suite: Any, project_id: str, args: dict) -> dict:
    """Item 351: painel de QC antes de exportar."""
    return suite.run_quality_check(
        project_id,
        deep=bool(args.get("deep")),
        luma_threshold=float(args.get("lumaThreshold", 200.0) or 200.0),
    )


def _media_cache_info(suite: Any, project_id: str, args: dict) -> dict:
    """Item 359: tamanho dos caches de midia."""
    return suite.cache_info(project_id)


def _media_clear_cache(suite: Any, project_id: str, args: dict) -> dict:
    """Item 359: limpa os caches de midia."""
    return suite.clear_cache(
        project_id,
        CacheClear(
            expectedRevision=_revision(suite, project_id),
            scope=str(args.get("scope") or "all"),
        ),
    )


def _media_preflight_export(suite: Any, project_id: str, args: dict) -> dict:
    """Item 352: portao antes de exportar."""
    return suite.preflight_export(project_id, deep=bool(args.get("deep")))


def _media_reveal(suite: Any, project_id: str, args: dict) -> dict:
    """Item 303: acha a midia/bin de um clipe (Reveal in Project)."""
    return suite.reveal_in_project(project_id, str(args.get("clipId") or ""))


# -- render.* ----------------------------------------------------------------------
def _render_export(suite: Any, project_id: str, args: dict) -> dict:
    job = suite.start_render(
        project_id,
        RenderCreate(
            expectedRevision=_revision(suite, project_id),
            profile="quality",
            encoder="nvenc" if args.get("encoder") == "nvenc" else "cpu",
            resolution=str(args.get("resolution") or "source"),
            container=str(args.get("container") or "mp4"),
            fps=float(args.get("fps") or 30.0),
            outputDir=str(args.get("outputDir") or "") or None,
        ),
    )
    return {"job": job}


def _render_export_selection(suite: Any, project_id: str, args: dict) -> dict:
    """Item 271: exporta apenas os clipes selecionados."""
    ids = args.get("clipIds")
    if not isinstance(ids, list) or not ids:
        raise EditorSuiteError("INVALID_SELECTION", "Informe clipIds.", 422)
    return suite.export_selected_clips(
        project_id,
        SelectionExport(
            clipIds=[str(cid) for cid in ids],
            outputDir=str(args.get("outputDir") or "") or None,
            container=str(args.get("container") or "mp4"),
        ),
    )


def _render_export_sequence(suite: Any, project_id: str, args: dict) -> dict:
    """Item 272: exporta uma sequencia especifica."""
    return suite.export_sequence(
        project_id,
        SequenceExport(
            sequenceId=str(args.get("sequenceId") or ""),
            outputDir=str(args.get("outputDir") or "") or None,
            container=str(args.get("container") or "mp4"),
        ),
    )


def _render_batch_export(suite: Any, project_id: str, args: dict) -> dict:
    """Item 270: exporta varias sequencias de uma vez."""
    ids = args.get("sequenceIds")
    if not isinstance(ids, list) or not ids:
        raise EditorSuiteError("INVALID_SELECTION", "Informe sequenceIds.", 422)
    return suite.batch_export_sequences(
        project_id,
        BatchExport(
            sequenceIds=[str(sid) for sid in ids],
            outputDir=str(args.get("outputDir") or "") or None,
            container=str(args.get("container") or "mp4"),
        ),
    )


def _render_review_copy(suite: Any, project_id: str, args: dict) -> dict:
    """Item 377: copia leve do projeto para revisao."""
    return suite.export_review_copy(
        project_id,
        ReviewCopy(outputDir=str(args.get("outputDir") or "") or None),
    )


def _render_export_frame(suite: Any, project_id: str, args: dict) -> dict:
    """Item 273: exporta um quadro da timeline como imagem."""
    return suite.export_frame(
        project_id,
        FrameCreate(
            time=float(args.get("time") or 0.0),
            format=str(args.get("format") or "png"),
            outputDir=str(args.get("outputDir") or "") or None,
        ),
    )


def _render_cancel(suite: Any, project_id: str, args: dict) -> dict:
    suite.cancel_job(str(args.get("jobId")))
    return {"ok": True}


def _render_open_output(suite: Any, project_id: str, args: dict) -> dict:
    path, _export = suite.export_path(project_id, str(args.get("exportId")))
    suite.open_path(str(path), False)
    return {"ok": True, "path": str(path)}


def _render_reveal_output(suite: Any, project_id: str, args: dict) -> dict:
    path, _export = suite.export_path(project_id, str(args.get("exportId")))
    suite.open_path(str(path), True)
    return {"ok": True, "path": str(path)}


# -- caption.* (FASE 17: Whisper local; jobs async retornam jobId) --------
def _caption_transcribe(suite: Any, project_id: str, args: dict) -> dict:
    from editor_suite import CaptionCreate  # noqa: E402

    asset_id = str(args.get("assetId") or "")
    if asset_id:
        spec = CaptionCreate(
            expectedRevision=_revision(suite, project_id),
            source="asset",
            assetId=asset_id,
            language=str(args.get("language") or "pt"),
            mode="analyze",
        )
    else:
        spec = CaptionCreate(
            expectedRevision=_revision(suite, project_id),
            source="project",
            language=str(args.get("language") or "pt"),
            mode="analyze",
        )
    return {"job": suite.start_captions(project_id, spec)}


def _caption_create(suite: Any, project_id: str, args: dict) -> dict:
    from editor_suite import CaptionCreate  # noqa: E402

    asset_id = str(args.get("assetId") or "")
    if asset_id:
        spec = CaptionCreate(
            expectedRevision=_revision(suite, project_id),
            source="asset",
            assetId=asset_id,
            language=str(args.get("language") or "pt"),
            mode="apply",
        )
    else:
        spec = CaptionCreate(
            expectedRevision=_revision(suite, project_id),
            source="project",
            language=str(args.get("language") or "pt"),
            mode="apply",
        )
    return {"job": suite.start_captions(project_id, spec)}


def _caption_find_phrase(suite: Any, project_id: str, args: dict) -> dict:
    """Busca nos clipes de legenda (estado pos-apply, deterministico)."""
    query = str(args.get("phrase") or args.get("query") or "").strip().lower()
    if not query:
        raise EditorSuiteError("INVALID_QUERY", "Informe a frase.", 422)
    matches = [
        {
            "clipId": c.get("clipId", ""),
            "start": float(c.get("timelineStart") or 0.0),
            "text": str(c.get("text") or ""),
        }
        for c in suite.get_project(project_id).get("clips", [])
        if c.get("track") in ("text", "caption") and query in str(c.get("text") or "").lower()
    ]
    return {"matches": matches}


# -- sequence.* (itens 12/13) ------------------------------------------------
def _sequence_list(suite: Any, project_id: str, args: dict) -> dict:
    return suite.list_sequences(project_id)


def _sequence_create(suite: Any, project_id: str, args: dict) -> dict:
    nome = str(args.get("name") or "").strip() or None
    return {
        "project": suite.create_sequence(
            project_id,
            SequenceCreate(expectedRevision=_revision(suite, project_id), name=nome),
        )
    }


def _sequence_open(suite: Any, project_id: str, args: dict) -> dict:
    return {
        "project": suite.open_sequence(
            project_id,
            SequenceOpen(
                expectedRevision=_revision(suite, project_id),
                sequenceId=str(args.get("sequenceId") or ""),
            ),
        )
    }


def _sequence_nest(suite: Any, project_id: str, args: dict) -> dict:
    ids = [str(cid) for cid in (args.get("clipIds") or []) if str(cid)]
    nome = str(args.get("name") or "").strip() or None
    return {
        "project": suite.nest_clips(
            project_id,
            SequenceNest(
                expectedRevision=_revision(suite, project_id), clipIds=ids, name=nome
            ),
        )
    }


def _sequence_flatten(suite: Any, project_id: str, args: dict) -> dict:
    return {
        "project": suite.flatten_sequence(
            project_id,
            SequenceFlatten(
                expectedRevision=_revision(suite, project_id),
                clipId=str(args.get("clipId") or ""),
            ),
        )
    }


def _sequence_duplicate(suite: Any, project_id: str, args: dict) -> dict:
    return {
        "project": suite.duplicate_sequence(
            project_id,
            SequenceDuplicate(
                expectedRevision=_revision(suite, project_id),
                sequenceId=str(args.get("sequenceId") or ""),
                name=str(args.get("name") or "") or None,
            ),
        )
    }


def _sequence_settings(suite: Any, project_id: str, args: dict) -> dict:
    return {
        "project": suite.update_sequence_settings(
            project_id,
            SequenceSettings(  # type: ignore[arg-type]
                expectedRevision=_revision(suite, project_id),
                sequenceId=str(args.get("sequenceId") or ""),
                width=args.get("width"),
                height=args.get("height"),
                fps=args.get("fps"),
                sampleRate=args.get("sampleRate"),
                colorSpace=args.get("colorSpace"),
            ),
        )
    }


def _sequence_index(suite: Any, project_id: str, args: dict) -> dict:
    return suite.sequence_index(project_id)


# -- multicam.* (item 20) ---------------------------------------------------
def _multicam_list(suite: Any, project_id: str, args: dict) -> dict:
    return suite.list_multicam(project_id)


def _multicam_create(suite: Any, project_id: str, args: dict) -> dict:
    ids = [str(aid) for aid in (args.get("assetIds") or []) if str(aid)]
    return suite.create_multicam(
        project_id,
        MulticamCreate(
            expectedRevision=_revision(suite, project_id),
            assetIds=ids,
            name=str(args.get("name") or "") or None,
            sync=str(args.get("sync") or "inpoint"),
        ),
    )


def _multicam_cut(suite: Any, project_id: str, args: dict) -> dict:
    cortes = [
        MulticamAngleCut(
            angleId=str(item.get("angleId") or ""),
            start=float(item.get("start") or 0.0),
            duration=float(item.get("duration") or 0.0),
        )
        for item in (args.get("cuts") or [])
        if isinstance(item, dict)
    ]
    return suite.multicam_cut(
        project_id,
        MulticamCut(
            expectedRevision=_revision(suite, project_id),
            multicamId=str(args.get("multicamId") or ""),
            trackId=str(args.get("trackId") or "") or None,
            cuts=cortes,
        ),
    )


# -- audio.* (FASE 18: motor FFmpeg nao-destrutivo) ---------------------------
def _audio_op(suite: Any, project_id: str, args: dict, op: str) -> dict:
    asset = suite.process_audio(
        project_id,
        str(args.get("assetId")),
        [{"op": op}],
        duck_asset_id=str(args.get("voiceAssetId") or ""),
        audio_stream=args.get('audioStream', 0),
    )
    return {"asset": asset}


def _audio_normalize(suite: Any, project_id: str, args: dict) -> dict:
    return _audio_op(suite, project_id, args, "normalize")


def _audio_denoise(suite: Any, project_id: str, args: dict) -> dict:
    return _audio_op(suite, project_id, args, "denoise")


def _audio_compress(suite: Any, project_id: str, args: dict) -> dict:
    return _audio_op(suite, project_id, args, "compress")


def _audio_enhance(suite: Any, project_id: str, args: dict) -> dict:
    """Item 63: realce de fala (highpass + denoise + compress + loudnorm)."""
    return _audio_op(suite, project_id, args, "enhance")


def _audio_remix(suite: Any, project_id: str, args: dict) -> dict:
    """Item 66: encaixa o audio numa duracao (loop/trim)."""
    return {
        "asset": suite.remix_audio(
            project_id,
            str(args.get("assetId") or ""),
            float(args.get("duration", 0.0) or 0.0),
        )
    }


def _audio_apply_role(suite: Any, project_id: str, args: dict) -> dict:
    """Item 62/190: Essential Sound -- aplica a cadeia do papel de audio."""
    return {
        "asset": suite.apply_audio_role(
            project_id,
            str(args.get("assetId") or ""),
            str(args.get("role") or "dialogue"),
            audio_stream=args.get('audioStream', 0),
        )
    }


def _audio_limit(suite: Any, project_id: str, args: dict) -> dict:
    return _audio_op(suite, project_id, args, "limit")


def _audio_duck(suite: Any, project_id: str, args: dict) -> dict:
    if not args.get("voiceAssetId"):
        raise EditorSuiteError("DUCK_VOICE_REQUIRED", "Duck precisa de voiceAssetId.", 422)
    return _audio_op(suite, project_id, args, "duck")


def _audio_equalize(suite: Any, project_id: str, args: dict) -> dict:
    from engines.audio.filters import validate_ops
    try:
        ops = validate_ops([{'op': 'equalize', 'bands': args.get('bands')}])
    except ValueError as exc:
        raise EditorSuiteError('INVALID_AUDIO_EQ', str(exc), 422) from exc
    return {'asset': suite.process_audio(project_id, str(args.get('assetId') or ''), ops,
                                       audio_stream=args.get('audioStream', 0))}


def _audio_detect_silence(suite: Any, project_id: str, args: dict) -> dict:
    return {"analysis": suite.audio_analysis(project_id, str(args.get("assetId")),
                                             audio_stream=args.get('audioStream', 0))}


# -- hyperframes.* (FASES 19-20: templates + editavel) -----------------------
def _hyperframes_create(suite: Any, project_id: str, args: dict, template: str) -> dict:
    params = {k: v for k, v in args.items() if k not in ("width", "height", "duration", "fps")}
    asset = suite.create_hyperframe(
        project_id,
        template,
        params,
        width=int(args.get("width") or 1280),
        height=int(args.get("height") or 720),
        duration=float(args.get("duration") or 3.0),
    )
    return {"asset": asset}


def _hyperframes_preview(suite: Any, project_id: str, args: dict) -> dict:
    import tempfile as _tempfile
    import uuid as _uuid

    from engines.hyperframes.bridge import render_template
    from engines.hyperframes.creative import render_creative, validate_composition

    template = str(args.get("template") or "")
    out = Path(_tempfile.gettempdir()) / f"pvs-hf-preview-{_uuid.uuid4().hex}.mp4"
    if template == "custom":
        # FASE 21: sandbox valida ANTES de qualquer render/preview.
        spec = validate_composition((dict(args.get("parameters") or {})).get("spec"))
        render_creative(suite.ffmpeg, spec, out, preview=True)
        return {"path": str(out)}
    render_template(
        suite.ffmpeg,
        template,
        dict(args.get("parameters") or {}),
        out,
        width=640,
        height=360,
        duration=min(5.0, float(args.get("duration") or 3.0)),
    )
    return {"path": str(out)}


def _hyperframes_update(suite: Any, project_id: str, args: dict) -> dict:
    return {
        "asset": suite.update_hyperframe(
            project_id, str(args.get("assetId")), dict(args.get("parameters") or {})
        )
    }


def _make_hf_creator(template: str):
    def creator(suite: Any, project_id: str, args: dict) -> dict:
        return _hyperframes_create(suite, project_id, args, template)

    return creator


def _hyperframes_render(suite: Any, project_id: str, args: dict) -> dict:
    return _hyperframes_create(suite, project_id, args, str(args.get("template") or ""))


def _hyperframes_create_custom(suite: Any, project_id: str, args: dict) -> dict:
    """FASE 21: custom SO com spec validada (sandbox); preview antes via preview."""
    from engines.hyperframes.creative import validate_composition

    spec = validate_composition(args.get("spec"))
    approved = bool(args.get("approved"))
    if not approved:
        raise EditorSuiteError(
            "APPROVAL_REQUIRED",
            "Gere o preview (hyperframes.preview) e revise antes de criar.",
            409,
        )
    return _hyperframes_create(suite, project_id, {"spec": spec}, "custom")


# -- scene_text.* (FASE 22: planar + callout; depth/occlusao depois) ------
def _scene_text_track(suite: Any, project_id: str, args: dict) -> dict:
    from engines.scene_text.planar import track_planar

    path, asset = suite.asset_path(project_id, str(args.get("assetId")))
    if asset.get("kind") != "video":
        raise EditorSuiteError("VIDEO_REQUIRED", "Tracking exige video.", 415)
    roi = args.get("roi")
    if not isinstance(roi, list) or len(roi) != 4:
        raise EditorSuiteError("INVALID_ROI", "ROI = [x, y, w, h] em pixels.", 422)
    track = track_planar(
        suite.ffmpeg,
        path,
        (float(roi[0]), float(roi[1]), float(roi[2]), float(roi[3])),
    )
    return {"track": track}


def _scene_text_create_callout(suite: Any, project_id: str, args: dict) -> dict:
    return {
        "asset": suite.create_tracked_callout(
            project_id,
            str(args.get("assetId")),
            args.get("roi") if isinstance(args.get("roi"), list) else [],
            str(args.get("text") or ""),
            mode=str(args.get("mode") or "callout"),
            replacement_asset_id=str(args.get("replacementAssetId") or ""),
        )
    }


def _make_scene_text_creator(modo: str):
    """Item 35: um criador por modo (o copiloto chama o nome do modo)."""

    def creator(suite: Any, project_id: str, args: dict) -> dict:
        return {
            "asset": suite.create_tracked_callout(
                project_id,
                str(args.get("assetId")),
                args.get("roi") if isinstance(args.get("roi"), list) else [],
                str(args.get("text") or ""),
                mode=modo,
                replacement_asset_id=str(args.get("replacementAssetId") or ""),
            )
        }

    return creator


REGISTRY: dict[tuple[str, str], Callable[[Any, str, dict], dict]] = {
    ("project", "create"): _project_create,
    ("project", "open"): _project_open,
    ("project", "rename"): _project_rename,
    ("project", "close"): _project_close,
    ("project", "autosave"): _project_autosave,
    ("project", "consolidate"): _project_consolidate,
    ("project", "package"): _project_package,
    ("project", "notes"): _project_notes,
    ("project", "set_notes"): _project_set_notes,
    ("project", "set_timecode"): _project_set_timecode,
    ("macro", "list"): _macro_list,
    ("macro", "save"): _macro_save,
    ("macro", "delete"): _macro_delete,
    ("macro", "run"): _macro_run,
    ("plugin", "list"): _plugin_list,
    ("plugin", "install"): _plugin_install,
    ("plugin", "patch"): _plugin_patch,
    ("plugin", "remove"): _plugin_remove,
    ("workspace", "list"): _workspace_list,
    ("workspace", "save"): _workspace_save,
    ("workspace", "apply"): _workspace_apply,
    ("workspace", "delete"): _workspace_delete,
    ("workspace", "reset"): _workspace_reset,
    ("app", "shortcuts"): _app_shortcuts,
    ("app", "set_shortcut"): _app_set_shortcut,
    ("app", "reset_shortcuts"): _app_reset_shortcuts,
    ("project", "history"): _project_history,
    ("project", "explain_changes"): _project_explain_changes,
    ("project", "restore_version"): _project_restore_version,
    ("graphics", "add_shape"): _graphics_add_shape,
    ("grade", "options"): _grade_options,
    ("grade", "set"): _grade_set,
    ("grade", "color_match"): _grade_color_match,
    ("system", "audio_diagnostics"): _system_audio_diagnostics,
    ("system", "plugin_diagnostics"): _system_plugin_diagnostics,
    ("system", "camera_formats"): _system_camera_formats,
    ("timeline", "add_clip"): _timeline_add_clip,
    ("timeline", "remove_clip"): _timeline_remove_clip,
    ("timeline", "split_clip"): _timeline_split_clip,
    ("timeline", "frame_hold"): _timeline_frame_hold,
    ("timeline", "trim_clip"): _timeline_trim_clip,
    ("timeline", "move_clip"): _timeline_move_clip,
    ("timeline", "reorder_clip"): _timeline_reorder_clip,
    ("timeline", "set_speed"): _timeline_set_speed,
    ("timeline", "time_remap"): _timeline_set_speed,
    ("timeline", "slip"): _timeline_slip,
    ("timeline", "nudge"): _timeline_nudge,
    ("timeline", "group"): _timeline_group,
    ("timeline", "ungroup"): _timeline_ungroup,
    ("timeline", "roll"): _timeline_roll,
    ("timeline", "slide"): _timeline_slide,
    ("timeline", "extend"): _timeline_extend,
    ("timeline", "rate_stretch"): _timeline_rate_stretch,
    ("timeline", "assume_frame_rate"): _timeline_assume_frame_rate,
    ("timeline", "synchronize"): _timeline_synchronize,
    ("timeline", "default_transition"): _timeline_default_transition,
    ("timeline", "set_default_transition"): _timeline_set_default_transition,
    ("timeline", "set_volume"): _timeline_set_volume,
    ("timeline", "add_transition"): _timeline_add_transition,
    ("timeline", "remove_transition"): _timeline_remove_transition,
    ("timeline", "add_effect"): _timeline_add_effect,
    ("timeline", "remove_effect"): _timeline_remove_effect,
    ("media", "import"): _media_import,
    ("media", "inspect"): _media_inspect,
    ("media", "create_proxy"): _media_create_proxy,
    ("media", "detect_scenes"): _media_detect_scenes,
    ("media", "add_scene_cuts"): _media_add_scene_cuts,
    ("media", "create_subclip"): _media_create_subclip,
    ("media", "bins"): _media_bins,
    ("media", "create_bin"): _media_create_bin,
    ("media", "rename_bin"): _media_rename_bin,
    ("media", "delete_bin"): _media_delete_bin,
    ("media", "set_metadata"): _media_set_metadata,
    ("media", "smart_bins"): _media_smart_bins,
    ("media", "offline"): _media_offline,
    ("media", "relink"): _media_relink,
    ("media", "search"): _media_search,
    ("media", "auto_relink"): _media_auto_relink,
    ("media", "remove_unused"): _media_remove_unused,
    ("media", "detect_black"): _media_detect_black,
    ("media", "detect_freeze"): _media_detect_freeze,
    ("media", "detect_flash"): _media_detect_flash,
    ("media", "detect_dropped"): _media_detect_dropped,
    ("media", "quality_check"): _media_quality_check,
    ("media", "cache_info"): _media_cache_info,
    ("media", "clear_cache"): _media_clear_cache,
    ("media", "preflight_export"): _media_preflight_export,
    ("media", "reveal"): _media_reveal,
    ("media", "beats"): _media_beats,
    ("media", "meters"): _media_meters,
    ("media", "copy"): _media_copy_asset,
    ("media", "batch"): _media_batch,
    ("media", "import_sequence"): _media_import_sequence,
    ("media", "transcode"): _media_transcode,
    ("timeline", "beat_markers"): _timeline_beat_markers,
    ("render", "export"): _render_export,
    ("render", "export_frame"): _render_export_frame,
    ("render", "review_copy"): _render_review_copy,
    ("render", "export_selection"): _render_export_selection,
    ("render", "export_sequence"): _render_export_sequence,
    ("render", "batch_export"): _render_batch_export,
    ("render", "cancel"): _render_cancel,
    ("render", "open_output"): _render_open_output,
    ("render", "reveal_output"): _render_reveal_output,
    ("caption", "transcribe"): _caption_transcribe,
    ("caption", "create"): _caption_create,
    ("caption", "find_phrase"): _caption_find_phrase,
    ("sequence", "list"): _sequence_list,
    ("sequence", "create"): _sequence_create,
    ("sequence", "open"): _sequence_open,
    ("sequence", "nest"): _sequence_nest,
    ("sequence", "flatten"): _sequence_flatten,
    ("sequence", "duplicate"): _sequence_duplicate,
    ("sequence", "settings"): _sequence_settings,
    ("sequence", "index"): _sequence_index,
    ("multicam", "list"): _multicam_list,
    ("multicam", "create"): _multicam_create,
    ("multicam", "cut"): _multicam_cut,
    ("audio", "normalize"): _audio_normalize,
    ("audio", "denoise"): _audio_denoise,
    ("audio", "compress"): _audio_compress,
    ("audio", "enhance_speech"): _audio_enhance,
    ("audio", "remix"): _audio_remix,
    ("audio", "apply_role"): _audio_apply_role,
    ("audio", "equalize"): _audio_equalize,
    ("audio", "limit"): _audio_limit,
    ("audio", "duck"): _audio_duck,
    ("audio", "detect_silence"): _audio_detect_silence,
    ("audio", "merge_external"): _audio_merge_external,
    ("hyperframes", "create_title"): _make_hf_creator("title"),
    ("hyperframes", "create_card"): _make_hf_creator("technical_card"),
    ("hyperframes", "create_chart"): _make_hf_creator("chart"),
    ("hyperframes", "create_comparison"): _make_hf_creator("comparison"),
    ("hyperframes", "create_callout"): _make_hf_creator("callout"),
    # Item 33: os dez templates do plano. O `technical_card` continua com o
    # nome antigo (`create_card`) porque projetos ja o chamam assim.
    ("hyperframes", "create_lower_third"): _make_hf_creator("lower_third"),
    ("hyperframes", "create_table"): _make_hf_creator("table"),
    ("hyperframes", "create_intro"): _make_hf_creator("intro"),
    ("hyperframes", "create_outro"): _make_hf_creator("outro"),
    ("hyperframes", "create_education"): _make_hf_creator("education"),
    ("hyperframes", "create_social"): _make_hf_creator("social"),
    ("hyperframes", "create_custom"): _hyperframes_create_custom,
    ("hyperframes", "preview"): _hyperframes_preview,
    ("hyperframes", "update"): _hyperframes_update,
    ("hyperframes", "render"): _hyperframes_render,
    ("scene_text", "track_object"): _scene_text_track,
    ("scene_text", "track_surface"): _scene_text_track,
    ("scene_text", "create_callout"): _scene_text_create_callout,
    # Item 35: os seis modos de texto na cena. `create_callout` continua
    # aceitando `mode`, e cada modo ganha o seu nome proprio.
    ("scene_text", "create_surface_text"): _make_scene_text_creator("surface_text"),
    ("scene_text", "create_object_text"): _make_scene_text_creator("object_text"),
    ("scene_text", "create_tracked_card"): _make_scene_text_creator("tracked_card"),
    ("scene_text", "create_spatial_text"): _make_scene_text_creator("spatial_text"),
    ("scene_text", "create_screen_replacement"): _make_scene_text_creator(
        "screen_replacement"
    ),
}

# Ferramentas legadas (secao 35 do plano) continuam validas via alias.
LEGACY_ALIASES = {
    "rename_project": ("project", "rename"),
    "trim_clip": ("timeline", "trim_clip"),
    "move_clip": ("timeline", "move_clip"),
    "set_volume": ("timeline", "set_volume"),
    "delete_clip": ("timeline", "remove_clip"),
    "add_text": ("timeline", "add_clip"),
    "split_clip": ("timeline", "split_clip"),
    "set_speed": ("timeline", "set_speed"),
    "add_transition": ("timeline", "add_transition"),
    "clear_transition": ("timeline", "remove_transition"),
    "set_effect": ("timeline", "add_effect"),
    "clear_effects": ("timeline", "remove_effect"),
    "reorder_clip": ("timeline", "reorder_clip"),
}

FUTURE_NAMESPACES = ("ai",)


def available_tools() -> list[str]:
    """Nomes registrados (para Copiloto/MCP listarem sem fingir)."""
    return sorted(f"{ns}.{action}" for ns, action in REGISTRY)


def call(suite: Any, project_id: str, tool: str, args: dict | None = None) -> dict:
    """Executa `namespace.acao`. Revisao sempre fresca (padrao desktop)."""
    name = str(tool or "").strip()
    if name in LEGACY_ALIASES:
        # These are the model's typed actions, not namespace-tool parameters.
        # Keep automatic and reviewed edits on the same core semantics.
        from editor_suite import AssistantAction, AssistantApply
        from pydantic import ValidationError
        try:
            action_spec=AssistantAction.model_validate({**dict(args or {}), 'type':name})
        except (ValidationError, TypeError, ValueError) as exc:
            raise EditorSuiteError('INVALID_ASSISTANT_ACTION','Parâmetros inválidos para a ação proposta.',422) from exc
        with suite.lock:
            result=suite.apply_assistant_proposal(project_id,AssistantApply(
                expectedRevision=_revision(suite,project_id),actions=[action_spec]))
        return {**result, 'ok':True, 'tool':name}
    if "." in name:
        namespace, _, action = name.partition(".")
        key = (namespace.strip(), action.strip())
    else:
        key = LEGACY_ALIASES.get(name, (None, None))
    if key in REGISTRY:
        assert key[0] is not None
        try:
            result = REGISTRY[key](suite, project_id, dict(args or {}))
        except EditorSuiteError:
            raise
        except Exception as exc:
            raise EditorSuiteError("TOOL_FAILED", f"Falha em {name}: {exc}", 500) from exc
        return {"ok": True, "tool": name, **result}
    namespace = name.partition(".")[0]
    if namespace in FUTURE_NAMESPACES:
        raise EditorSuiteError(
            "ENGINE_UNAVAILABLE",
            f"Motor '{namespace}' chega em fase propria (ver MIGRATION_MAP).",
            409,
        )
    raise EditorSuiteError("UNKNOWN_TOOL", f"Ferramenta desconhecida: {name}.", 404)
