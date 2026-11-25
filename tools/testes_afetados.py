"""Roda so os testes AFETADOS pelas mudancas atuais (loop de dev rapido).

O gargalo do projeto nao e o pytest: e rodar a suite COMPLETA (~6 min, com
Whisper e FFmpeg) a cada item. A suite "rapida" tambem cresceu: muitos testes
Qt de ~2 s somam 145-294 s. Aqui a estrategia e:

  1. descobrir os arquivos alterados (git diff + untracked);
  2. mapear para modulos de teste por palavra-chave, com um mapa explicito de
     acoplamentos conhecidos (common.py, editor_suite.py, render.py, ...);
  3. rodar SO esses modulos, em paralelo (`-n auto --dist loadscope`), que
     mantem cada modulo num worker (sem flake de ordem) e usa todos os cores.

Uso:
    python tools/testes_afetados.py              # modulos afetados (paralelo)
    python tools/testes_afetados.py --rapido     # suite rapida inteira
    python tools/testes_afetados.py --tudo       # suite completa (gate de lote)
    python tools/testes_afetados.py --serial     # modulos afetados, 1 processo
    python tools/testes_afetados.py <arquivos...>  # forca a lista de fontes

Por padrao, o runner usa `.venv` do repositorio quando existe, mesmo se o shell
nao tiver ativado o ambiente. `PVS_TEST_PYTHON` permite escolher outro Python.

Regra de ouro: rode `--tudo` uma vez por LOTE de itens (ou no fim do dia),
nao a cada edicao.
"""

from __future__ import annotations

import argparse
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS = REPO_ROOT / "tests"


def _python_runner() -> str:
    """Prefere o ambiente do projeto ao Python global sem pytest/xdist."""
    escolhido = os.environ.get("PVS_TEST_PYTHON", "").strip()
    if escolhido:
        return escolhido
    candidatos = (
        REPO_ROOT / ".venv" / "Scripts" / "python.exe",
        REPO_ROOT / ".venv" / "bin" / "python",
    )
    return str(next((c for c in candidatos if c.is_file()), Path(sys.executable)))


PY = _python_runner()

# Arquivo de origem -> modulos de teste (stems, sem .py). Acoplamentos que a
# heuristica de palavra-chave nao pega sozinha.
ACOPLAMENTOS = {
    "marker_report.py": ["test_marker_report", "test_markers", "test_marker_report_qml"],
    "ofm_runtime.py": ["test_ofm_runtime", "test_provider_transport", "test_marker_report_qml"],
    "ofm_service.mjs": ["test_ofm_runtime", "test_marker_report_qml"],
    "provider_responses.py": ["test_provider_transport", "test_ai_bridge", "test_assistant_workflow"],
    "providers.py": ["test_provider_transport", "test_ai_bridge", "test_assistant_workflow", "test_captions", "test_project_manager", "test_marker_report_qml"],
    "settings_controller.py": ["test_provider_transport", "test_marker_report_qml", "test_project_manager", "test_setup_wizard"],
    "test_generated_proxy_audio.py": ["test_generated_proxy_audio"],
    "test_proxy_replacement.py": ["test_proxy_replacement"],
    "test_source_asset_refresh_qml.py": ["test_source_asset_refresh_qml"],
    "test_source_transport_qml.py": ["test_source_transport_qml"],
    "SourceMonitor.qml": ["test_proxy_replacement", "test_source_asset_refresh_qml", "test_media_library_history_qml", "test_media_relink_qml", "test_media_remove_qml", "test_proxy_manager_qml", "test_source_transport_qml", "test_source_assembly", "test_source_assembly_qml", "test_source_monitor_qml", "test_commands_desktop"],
    "test_source_assembly.py": ["test_source_assembly"],
    "test_source_assembly_qml.py": ["test_source_assembly_qml"],
    "bootstrap.py": ["test_app_bootstrap", "test_dll_search_registration", "test_captions"],
    "test_dll_search_registration.py": ["test_dll_search_registration"],
    "conftest.py": ["test_dll_search_registration"],
    "media_library_controller.py": ["test_media_library_history", "test_media_library_history_qml", "test_media_library_qml", "test_media_org", "test_media_bin", "test_media_remove_qml"],
    "test_media_library_qml.py": ["test_media_library_qml"],
    "asset_usage.py": ["test_media_remove", "test_media_remove_qml", "test_task_groups", "test_media_bin", "test_sequences", "test_version_history"],
    "test_media_remove.py": ["test_media_remove", "test_media_remove_qml"],
    "test_media_remove_qml.py": ["test_media_remove_qml"],
    "media_relink_controller.py": ["test_media_relink_controller", "test_media_relink_qml", "test_media_relink", "test_media_bin", "test_player", "test_commands_desktop"],
    "media_controller.py": ["test_generated_proxy_audio", "test_source_assembly_qml", "test_media_library_qml", "test_media_remove", "test_media_remove_qml", "test_media_relink_controller", "test_media_relink_qml", "test_media_bin", "test_local_import", "test_drop_timeline", "test_command_cache_transaction", "test_commands_desktop"],
    "test_media_relink_controller.py": ["test_media_relink_controller"],
    "test_media_relink_qml.py": ["test_media_relink_qml"],
    "media_relink.py": ["test_media_relink", "test_media_org", "test_local_import", "test_cache_policy", "test_version_history", "test_sequences", "test_export_desktop"],
    "media_org.py": ["test_media_library_history", "test_media_library_history_qml", "test_media_library_qml", "test_media_relink", "test_media_org", "test_cache_policy", "test_media_tools", "test_export_desktop"],
    "test_media_relink.py": ["test_media_library_qml", "test_media_remove", "test_media_remove_qml", "test_media_relink", "test_media_relink_controller", "test_media_relink_qml"],
    "test_project_legacy_open.py": ["test_project_legacy_open"],
    "project_duplicate.py": ["test_project_tools", "test_project_manager", "test_project_recovery", "test_sequences", "test_commands_desktop", "test_nested_render"],
    "ProjectDuplicateDialog.qml": ["test_commands_desktop", "test_project_manager"],
    "recents.py": ["test_project_manager", "test_commands_desktop", "test_atomic_json"],
    "media_dependencies.py": ["test_media_dependencies", "test_app_controller", "test_commands_desktop", "test_desktop_bootstrap"],
    "MediaDependenciesDialog.qml": ["test_media_dependencies", "test_commands_desktop", "test_app_controller"],
    "app_controller.py": ["test_app_controller", "test_atomic_json", "test_task_groups", "test_commands_desktop", "test_desktop_bootstrap"],
    "project_controller.py": ["test_project_legacy_open", "test_project_format_qml", "test_project_manager", "test_desktop_bootstrap", "test_commands_desktop", "test_status_bar", "test_sequences"],
    "frame_contributors.py": ["test_frame_contributors_render", "test_transition_contributors_render", "test_frame_path_render", "test_frame_sampling", "test_frame_sampling_render"],
    "transitions_registry.py": ["test_transitions_registry", "test_transition_contributors_render", "test_frame_contributors_render", "test_render_graph", "test_group_graph", "test_group_composition", "test_preview_cache", "test_preview_desktop", "test_commands_desktop"],
    "frame_path_sampling.py": ["test_frame_path_render", "test_frame_sampling", "test_frame_sampling_render", "test_frame_ordinals_render"],
    "source_frame_controller.py": ["test_source_frame_native", "test_source_frame_qml", "test_frame_ordinals_render", "test_frame_sampling_render", "test_player", "test_timeline", "test_commands_desktop"],
    "frame_ordinals.py": ["test_frame_ordinals_render", "test_frame_index_render", "test_frame_sampling", "test_frame_sampling_render", "test_composition_views", "test_composition_views_edges", "test_temporal_map"],
    "composition_views.py": ["test_composition_views", "test_composition_views_edges", "test_composition_view_render", "test_group_graph", "test_group_composition", "test_sequences", "test_temporal_map", "test_frame_sampling", "test_frame_sampling_render"],
    "frame_sampling.py": ["test_frame_path_render", "test_frame_sampling", "test_frame_sampling_render", "test_frame_ordinals_render", "test_composition_views", "test_composition_views_edges", "test_temporal_map"],
    "frame_index.py": ["test_frame_index_render", "test_frame_sampling", "test_frame_sampling_render", "test_temporal_map", "test_composition_views", "test_composition_views_edges"],
    "temporal_map.py": ["test_temporal_map", "test_sequences", "test_nested_render", "test_group_graph", "test_group_composition", "test_trim_ops", "test_timeline", "test_timeline_edicao", "test_timeline_keyframes", "test_timeline_nucleo", "test_keyframe_retiming"],
    "sequences.py": ["test_sequences", "test_nested_render", "test_preview_dependencies", "test_commands_desktop"],
    "group_composition.py": ["test_group_graph", "test_group_composition", "test_nested_render", "test_sequences", "test_preview_dependencies", "test_preview_cache", "test_export", "test_render_graph"],
    "storage.py": ["test_project_legacy_open", "test_project_recovery", "test_version_history", "test_project_tools", "test_project_manager", "test_sequences", "test_task_groups", "test_assistant_workflow", "test_commands_desktop"],
    "project_recovery.py": ["test_project_legacy_open", "test_project_recovery", "test_project_tools", "test_version_history", "test_commands_desktop", "test_app_controller", "test_project_manager"],
    "ProjectRepairDialog.qml": ["test_project_recovery", "test_commands_desktop", "test_project_manager", "test_app_controller"],
    "ProjectVersionsDialog.qml": ["test_commands_desktop", "test_version_history", "test_project_manager", "test_shortcuts"],
    "task_groups.py": ["test_media_library_history", "test_media_library_history_qml", "test_media_remove", "test_media_remove_qml", "test_task_groups", "test_sequences", "test_commands_desktop"],
    "keyframes.py": ["test_keyframes", "test_keyframe_editor", "test_keyframe_retiming", "test_timeline_keyframes", "test_audio_automation", "test_audio_automation_render"],
    "window.py": ["test_desktop_bootstrap", "test_commands_desktop", "test_program_output", "test_preview_desktop"],
    "edit_commands.py": ["test_media_library_history", "test_media_library_history_qml", "test_media_remove", "test_media_remove_qml", "test_command_cache_transaction", "test_task_groups", "test_align", "test_align_qml", "test_sync_lock", "test_sync_lock_render", "test_tracks", "test_timeline_edicao", "test_timeline_keyframes", "test_timeline_snap", "test_overlay_desktop", "test_commands_desktop"],
    "tracks.py": ["test_sync_lock", "test_sync_lock_render", "test_tracks", "test_submix_ops", "test_commands_desktop", "test_mesa_audio_qml"],
    "TimelineTrack.qml": ["test_sync_lock", "test_commands_desktop", "test_drop_timeline", "test_mesa_audio_qml"],
    "TimelineClip.qml": ["test_commands_desktop", "test_timeline", "test_drop_timeline", "test_sync_lock", "test_preview_desktop"],
    "decoder_acceleration.py": ["test_decoder_acceleration", "test_preview_desktop", "test_preview_cache"],
    "program_output_controller.py": ["test_program_output", "test_preview_desktop", "test_commands_desktop", "test_player"],
    "ProgramOutput.qml": ["test_program_output", "test_commands_desktop", "test_preview_desktop"],
    "voice_controller.py": ["test_voice_desktop", "test_voice_export", "test_voice_jornada", "test_voice_builders", "test_voice_providers"],
    "VoicePanel.qml": ["test_voice_desktop", "test_voice_jornada"],
    "voice.py": ["test_voice_desktop", "test_voice_export", "test_voice_jornada", "test_voice_builders", "test_voice_providers", "test_editor_suite"],
    "audio_streams.py": ["test_generated_proxy_audio", "test_audio_streams", "test_render_graph", "test_captions", "test_timeline"],
    "export_presets.py": ["test_audio_streams", "test_export_options", "test_export"],
    "jev.py": ["test_jev", "test_assistant_workflow", "test_copilot", "test_autonomous"],
    "ai_bridge.py": ["test_jev", "test_assistant_workflow", "test_assistant", "test_copilot"],
    "CopilotPanel.qml": ["test_commands_desktop", "test_copilot", "test_marker_report_qml", "test_assistant_workflow"],
    "cache_policy.py": ["test_media_relink", "test_cache_policy", "test_preview_cache", "test_commands_desktop"],
    "cache_controller.py": ["test_cache_policy", "test_commands_desktop"],
    "Settings.qml": ["test_commands_desktop", "test_settings", "test_marker_report_qml", "test_project_manager", "test_setup_wizard"],
    "assets.py": ["test_generated_proxy_audio", "test_proxy_replacement", "test_source_asset_refresh_qml", "test_proxy_manager_qml", "test_media_remove", "test_media_remove_qml", "test_sequences", "test_version_history", "test_media_relink", "test_command_cache_transaction", "test_cache_policy", "test_audio_streams", "test_local_import", "test_media_bin", "test_media_org", "test_media_tools", "test_export_desktop"],
    "render_graph.py": ["test_audio_streams", "test_render_graph", "test_submix_graph", "test_audio_latency", "test_preview_cache", "test_preview_desktop", "test_freeze_identity_render", "test_frame_sampling_render", "test_frame_sampling", "test_composition_view_render", "test_group_composition", "test_group_graph", "test_temporal_map"],
    "audio_registry.py": ["test_audio_registry", "test_submix_graph", "test_audio_latency"],
    "audio_controller.py": ["test_audio", "test_audio_desktop", "test_audio_variant_replacement", "test_audio_variant_qml"],
    "test_audio_variant_replacement.py": ["test_audio_variant_replacement", "test_audio_variant_qml"],
    "export_controller.py": ["test_export", "test_export_desktop", "test_commands_desktop", "test_jornada_desktop"],
    "ExportDialog.qml": ["test_export", "test_export_desktop", "test_commands_desktop"],
    "preview_cache.py": ["test_preview_cache", "test_preview_dependencies", "test_preview_composition"],
    "Inspector.qml": ["test_commands_desktop", "test_timeline"],
    "Timeline.qml": ["test_commands_desktop", "test_timeline", "test_drop_timeline", "test_player", "test_mesa_audio_qml"],
    "timeline_controller.py": ["test_source_assembly", "test_source_assembly_qml", "test_media_library_history", "test_media_library_history_qml", "test_sequences", "test_composition_views", "test_composition_views_edges", "test_source_frame_native", "test_source_frame_qml", "test_sync_lock", "test_commands_desktop", "test_timeline", "test_timeline_nucleo", "test_timeline_edicao", "test_nested_render"],
    "test_preview_desktop.py": ["test_preview_desktop"],
    "preview_controller.py": ["test_preview_revision_race", "test_preview_desktop"],
    "player_controller.py": ["test_media_relink_qml", "test_media_relink_controller", "test_preview_seek_native", "test_source_frame_native", "test_source_frame_qml", "test_preview_desktop", "test_player"],
    "Player.qml": ["test_preview_desktop", "test_commands_desktop", "test_player", "test_program_monitor_qml", "test_drop_timeline"],
    "MediaBin.qml": ["test_media_library_qml", "test_media_remove_qml", "test_media_relink_qml", "test_media_relink_controller", "test_media_bin", "test_desktop_bootstrap", "test_drop_timeline", "test_commands_desktop"],
    "Main.qml": ["test_source_transport_qml", "test_source_assembly_qml", "test_media_library_qml", "test_media_remove_qml", "test_media_relink_qml", "test_media_relink_controller", "test_import_timeline_qml", "test_project_format_qml", "test_commands_desktop", "test_status_bar", "test_player", "test_jornada_desktop"],
    "command_controller.py": ["test_commands_desktop"],
    "workspace_controller.py": ["test_commands_desktop"],
    "CommandPalette.qml": ["test_commands_desktop"],
    "ShortcutEditor.qml": ["test_commands_desktop"],
    "common.py": ["test_sync_lock", "test_tracks", "test_editor_router", "test_assistant_workflow"],
    "editor_suite.py": ["test_editor_router", "test_editor_suite", "test_tool_router"],
    "render.py": ["test_output_color_render", "test_group_composition", "test_nested_render", "test_audio_automation_render", "test_render_graph", "test_export", "test_editor_suite", "test_nle", "test_preview_desktop", "test_preview_cache"],
    "timeline.py": [
        "test_media_remove", "test_media_remove_qml", "test_task_groups",
        "test_sequences", "test_nested_render", "test_keyframe_retiming", "test_timeline_keyframes",
        "test_trim_ops", "test_audio_automation_render",
        "test_sync_lock", "test_sync_lock_render",
        "test_timeline", "test_timeline_nucleo", "test_timeline_edicao",
        "test_nle", "test_tracks", "test_editor_suite",
    ],
    "captions.py": [
        "test_captions", "test_caption_import", "test_caption_tracks",
        "test_caption_granularity", "test_editor_suite", "test_assistant_workflow",
    ],
    "caption_formats.py": ["test_caption_formats", "test_caption_import"],
    "caption_style.py": ["test_caption_style", "test_caption_style_render"],
    "tool_router.py": ["test_tool_router", "test_copilot"],
}

for _variant_source in ('timeline.py', 'edit_commands.py', 'Inspector.qml'):
    ACOPLAMENTOS.setdefault(_variant_source, []).extend(['test_audio_variant_replacement', 'test_audio_variant_qml'])

for _variant_source in ('timeline.py', 'assets.py', 'processor.py', 'audio_controller.py', 'media_controller.py', 'Inspector.qml'):
    ACOPLAMENTOS.setdefault(_variant_source, []).extend(['test_processed_audio_stream_selection', 'test_audio_desktop'])

for _analysis_source in ('assets.py', 'processor.py', 'audio_controller.py', 'Inspector.qml', 'test_audio_analysis_selection.py'):
    ACOPLAMENTOS.setdefault(_analysis_source, []).extend(['test_audio_analysis_selection', 'test_audio', 'test_audio_desktop', 'test_captions'])

for _identity_source in ('assets.py', 'timeline.py', 'audio_streams.py', 'media_controller.py', 'Inspector.qml', 'test_audio_variant_media_identity.py'):
    ACOPLAMENTOS.setdefault(_identity_source, []).extend(['test_audio_variant_media_identity', 'test_audio_analysis_selection', 'test_media_relink', 'test_audio_variant_replacement', 'test_audio_variant_qml'])

for _equalize_source in ('assets.py', 'filters.py', 'processor.py', 'tool_router.py', 'test_audio_equalize_route.py'):
    ACOPLAMENTOS.setdefault(_equalize_source, []).extend(['test_audio_equalize_route', 'test_audio', 'test_audio_desktop', 'test_audio_registry'])

for _marker_source in ("timeline.py", "timeline_controller.py", "Timeline.qml"):
    ACOPLAMENTOS.setdefault(_marker_source, []).extend(["test_marker_report", "test_marker_report_qml"])

# Fumaca minima: sempre roda, e barato e pega quebra de contrato/QML.
SMOKE = {"test_editor_router", "test_slots_declarados", "test_grade_controller"}

for _linked_source in ("av_links.py", "timeline.py", "storage.py", "trim_ops.py", "tracks.py", "source_av.py",
                       "edit_commands.py", "timeline_controller.py", "Timeline.qml", "TimelineClip.qml",
                       "SourceMonitor.qml", "test_av_linked_core.py", "test_av_linked_qml.py"):
    ACOPLAMENTOS.setdefault(_linked_source, []).extend(["test_av_linked_core", "test_av_linked_qml"])

for _audio_move_source in ("tracks.py", "test_source_audio_move.py"):
    ACOPLAMENTOS.setdefault(_audio_move_source, []).extend(["test_source_audio_move", "test_source_audio_component", "test_source_av_transaction"])

for _av_source in ("common.py", "timeline.py", "edit_commands.py", "source_av.py", "test_source_av_transaction.py"):
    ACOPLAMENTOS.setdefault(_av_source, []).extend(["test_source_av_transaction", "test_audio_streams"])

for _component_source in ("common.py", "timeline.py", "edit_commands.py", "test_source_audio_component.py"):
    ACOPLAMENTOS.setdefault(_component_source, []).append("test_source_audio_component")

for _boundary_source in ("Main.qml", "SourceMonitor.qml", "test_source_boundaries_qml.py"):
    ACOPLAMENTOS.setdefault(_boundary_source, []).append("test_source_boundaries_qml")

# Fonte: UI, assembly, proxy catalog and history are one audio-selection path.
MAPA_AUDIO_FONTE = {
    "SourceMonitor.qml", "media_controller.py", "timeline_controller.py", "assets.py",
    "media_relink.py", "edit_commands.py", "common.py", "test_source_audio_selection.py",
}
for _audio_source in MAPA_AUDIO_FONTE:
    ACOPLAMENTOS.setdefault(_audio_source, []).append("test_source_audio_selection")
for _image_source in ("SourceMonitor.qml", "timeline_controller.py", "test_source_image_duration.py"):
    ACOPLAMENTOS.setdefault(_image_source, []).append("test_source_image_duration")
for _render_source in ("render.py", "export_size.py", "export_controller.py", "ExportDialog.qml"):
    ACOPLAMENTOS.setdefault(_render_source, []).extend([
        "test_source_audio_selection", "test_source_image_duration", "test_export", "test_export_desktop",
    ])
for _size_ui_source in ("ExportDialog.qml", "export_controller.py", "common.py", "render.py",
                        "export_size.py", "SourceMonitor.qml", "test_source_size_ui.py"):
    ACOPLAMENTOS.setdefault(_size_ui_source, []).append("test_source_size_ui")

# Modulos de minutos (Whisper real / FFmpeg / rede): ficam FORA do loop por
# edicao e entram so no gate de lote (`--lentos` ou `--tudo`).
PESADOS = {
    "test_av_linked_core", "test_av_linked_qml",
    "test_source_audio_move",
    "test_source_av_transaction",
    "test_source_audio_component",
    "test_source_size_ui",
    "test_source_image_duration",
    "test_source_audio_selection",
    "test_generated_proxy_audio",
    "test_proxy_replacement",
    "test_source_asset_refresh_qml",
    "test_source_transport_qml",
    "test_source_assembly", "test_source_assembly_qml",
    "test_media_library_history", "test_media_library_history_qml",  # Real media and scoped library history.
    "test_media_library_qml",  # Real media and pointer/keyboard input in the QML window.
    "test_media_remove", "test_media_remove_qml",  # Mídia real e cliques QML com dependências.
    "test_media_relink_controller", "test_media_relink_qml",  # Núcleo e decoder reais; QML offscreen.
    "test_media_relink",  # Religação: FFprobe, cópia, thumbnail/waveform e export real.
    "test_import_timeline_qml",  # Import assíncrono e botão real com projeto já aberto.
    "test_command_cache_transaction",  # Worker real e disputa com comandos/historico.
    "test_preview_seek_native",
    "test_frame_contributors_render",  # Identidades/pesos de ambas fontes: FFmpeg real.
    "test_transition_contributors_render",  # Endpoints e fase das curvas: pixels reais.
    "test_frame_path_render",  # Amostragem por nivel: grafo nativo e PTS reais.
    "test_source_frame_native",  # Worker, FFprobe e decoder Qt reais.
    "test_preview_revision_race",  # Revisão concorrente e jobs de prévia reais.
    "test_output_color_render",  # Matriz de saída/paleta: FFmpeg e FFprobe reais.
    "test_source_frame_qml",  # VideoOutput/RHI real em processo isolado.
    "test_frame_ordinals_render",  # EOF real, indice em disco e cancelamento.
    "test_composition_view_render",  # Projecao/composicao: FFmpeg/FFprobe reais.
    "test_frame_sampling_render",  # Identidade de quadros: PTS/FFmpeg/FFprobe reais.
    "test_freeze_identity_render",  # Freeze entre FPS distintos e workers reais.
    "test_frame_index_render",  # Janela limitada de PTS e processos FFprobe reais.
    "test_group_composition",    # Grafo recursivo: FFmpeg, FFprobe, pixels/PCM reais.
    "test_nested_render",        # Aninhamento: midia real e preview/export.
    "test_sync_lock_render",      # Ripple/insert: FFmpeg/FFprobe reais, A/V separado.
    "test_voice_jornada",         # Voz SAPI real + FFmpeg/FFprobe.
    "test_audio_streams",
    "test_preview_cache",
    "test_preview_desktop",
    "test_captions",             # Whisper real: minutos
    "test_editor_suite",         # FFmpeg
    "test_nle",                  # FFmpeg
    "test_caption_style_render", # FFmpeg
    "test_assistant",            # FFmpeg/rede
    "test_effect_stack_render",  # FFmpeg
    "test_caption_library",      # ASR/render
    "test_adjustment_layer",     # FFmpeg
    "test_export_frame",         # FFmpeg (item 273: exporta quadro)
    "test_audio_automation_render",  # item 344: volume automatizado (FFmpeg)
    "test_beat_detect_ffmpeg",   # item 67: batidas com audio real (FFmpeg)
    "test_color_match",          # item 55: color match entre clipes (FFmpeg)
    "test_shapes_render",        # item 104: forma renderizada como overlay (FFmpeg)
    "test_audio_meters_ffmpeg",  # item 188: medidores com audio real (FFmpeg)
    "test_media_tools",          # itens 252/253/255: copiar/transcodificar (FFmpeg)
}

# Palavras muito genericas: nao usadas sozinhas para casar modulos.
_IGNORAR = {"test", "core", "editor", "desktop", "main", "util", "controller", "py"}


def _git(*args: str) -> list[str]:
    try:
        out = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if out.returncode != 0:
        return []
    return [linha.strip() for linha in out.stdout.splitlines() if linha.strip()]


def arquivos_alterados() -> list[str]:
    vistos: list[str] = []
    for caminho in _git("diff", "--name-only", "HEAD") + _git(
        "ls-files", "--others", "--exclude-standard"
    ):
        normalizado = caminho.replace("\\", "/")
        if normalizado not in vistos:
            vistos.append(normalizado)
    return vistos


def modulos_disponiveis() -> set[str]:
    return {p.stem for p in TESTS.glob("test_*.py")}


def _palavras(caminho: str) -> set[str]:
    stem = Path(caminho).stem.lower()
    return {
        palavra
        for palavra in stem.replace("-", "_").split("_")
        if len(palavra) >= 4 and palavra not in _IGNORAR
    }


def afetados(alterados: list[str], disponiveis: set[str]) -> list[str]:
    """Stems de teste afetados pelos arquivos alterados (ordem estavel)."""
    escolhidos: set[str] = set(SMOKE) & disponiveis
    for caminho in alterados:
        nome = Path(caminho).name
        for modulo in ACOPLAMENTOS.get(nome, []):
            if modulo in disponiveis:
                escolhidos.add(modulo)
        if nome.startswith("test_") and nome in ACOPLAMENTOS:
            continue
        palavras = _palavras(caminho)
        for modulo in disponiveis:
            if palavras and palavras & set(modulo.split("_")):
                escolhidos.add(modulo)
    return sorted(escolhidos)


def _limite_segundos() -> float:
    seconds = float(os.environ.get("PVS_TEST_TIMEOUT_SECONDS", "3600"))
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("PVS_TEST_TIMEOUT_SECONDS deve ser finito e positivo")
    return seconds


def _encerrar_arvore(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True, timeout=30, check=False)
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=30)


def _executar_limitado(command: list[str], *, env: dict[str, str]) -> int:
    limite = _limite_segundos()
    proc = subprocess.Popen(command, cwd=REPO_ROOT, env=env, stdout=sys.stdout, stderr=sys.stderr,
                            start_new_session=os.name != "nt",
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    try:
        return proc.wait(timeout=limite)
    except subprocess.TimeoutExpired:
        _encerrar_arvore(proc)
        print(f"Limite de {limite:g}s excedido; árvore própria PID {proc.pid} encerrada.", flush=True)
        return 124
    except BaseException:
        _encerrar_arvore(proc)
        raise


def _rodar(
    rotulo: str,
    arquivos: list[str],
    *,
    completos: bool,
    paralelo: bool,
    cov: bool = False,
    fontes_cov: list[str] | None = None,
) -> int:
    fontes_cov = fontes_cov or []
    env = dict(os.environ)
    if completos:
        env["TESTES_COMPLETOS"] = "1"
    else:
        env.pop("TESTES_COMPLETOS", None)
    extra = ["-n", "auto", "--dist", "loadscope"] if paralelo else []
    print(f"\n=== {rotulo} ===", flush=True)
    inicio = time.perf_counter()
    base = [PY, "-m", "coverage", "run", "--branch", "-m", "pytest"] if cov else [PY, "-m", "pytest"]
    code = _executar_limitado([*base, "-q", *extra, *arquivos], env=env)
    if cov:
        include = ",".join(fontes_cov) if fontes_cov else "*"
        _executar_limitado(
            [PY, "-m", "coverage", "report", "--include=" + include, "-m"],
            env=env,
        )
    print(f"--- {rotulo}: {time.perf_counter() - inicio:.1f}s", flush=True)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fontes", nargs="*", help="forca a lista de arquivos-fonte")
    parser.add_argument("--rapido", action="store_true", help="suite rapida inteira")
    parser.add_argument("--tudo", action="store_true", help="suite completa (gate)")
    parser.add_argument("--lentos", action="store_true", help="inclui Whisper/FFmpeg")
    parser.add_argument("--serial", action="store_true", help="sem -n auto")
    parser.add_argument("--cov", action="store_true", help="cobertura dos fontes afetados")
    args = parser.parse_args()
    paralelo = not args.serial

    if args.tudo:
        return _rodar("SUITE COMPLETA", [], completos=True, paralelo=False)
    if args.rapido:
        return _rodar("SUITE RAPIDA", [], completos=False, paralelo=paralelo)

    fontes = args.fontes or arquivos_alterados()
    disponiveis = modulos_disponiveis()
    stems = afetados(fontes, disponiveis) if fontes else sorted(SMOKE & disponiveis)
    if not args.lentos:
        pesados = [s for s in stems if s in PESADOS]
        stems = [s for s in stems if s not in PESADOS]
        if pesados:
            print(
                f"(fora do loop: {', '.join(pesados)} - use --lentos/--tudo no lote)"
            )
    arquivos = [str(TESTS / f"{stem}.py") for stem in stems]
    print(f"afetados ({len(arquivos)}): {', '.join(stems)}")
    fontes_cov = [f.replace("\\", "/") for f in fontes if f.endswith(".py")]
    return _rodar(
        "MODULOS AFETADOS",
        arquivos,
        completos=True,
        # `coverage run` mede o processo do pytest; com xdist a medida se perde
        # nos workers, entao a cobertura roda serial.
        paralelo=paralelo and not args.cov,
        cov=args.cov,
        fontes_cov=fontes_cov,
    )


if __name__ == "__main__":
    raise SystemExit(main())
