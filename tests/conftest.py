"""Divisao entre suíte rapida e suíte completa.

Medido em 13/09/2026 (157 testes, 329s no total):

    test_render_graph     1s   25 testes   puro, sem subprocesso
    test_voice_providers  1s   12 testes   puro
    test_provisioning     1s   23 testes   puro
    test_assistant       68s   20 testes   FFmpeg / rede
    test_editor_suite    98s   26 testes   FFmpeg
    test_nle            118s   27 testes   FFmpeg

Os tres primeiros sao 60 testes em ~3s. E esse o loop de feedback do dev.

Como usar:
    pytest                      # rapido, ~3s (so os modulos puros)
    TESTES_COMPLETOS=1 pytest   # tudo, ~330s (ou ~180s com -n auto)

Regra de ouro: MODULOS_RAPIDOS e uma lista FECHADA. Arquivo novo entra
por padrao no grupo lento. Assim a suíte rapida nao degrada escondido
quando alguem adiciona um teste que chama o FFmpeg — para entrar no
grupo rapido, o autor tem de declarar isso aqui de proposito.
"""

import os
import json
from datetime import datetime
from pathlib import Path
import re

import pytest

# Pollers da interface: em teste, 20 ms em vez de ~1000 ms (ver
# desktop/polling.py). Nao altera o comportamento em producao.
os.environ.setdefault("PVS_POLL_MS", "20")

MODULOS_RAPIDOS = frozenset(
    {
        "test_project_legacy_open.py",  # Abertura e integridade de JSON legado, sem render/rede.
        "test_media_dependencies.py",  # Sondas -version curtas, timeout e ausência; sem render/rede.
        "test_project_recovery.py",  # Arquivos/projeto/backup reais, sem FFmpeg/rede.
        "test_project_format_qml.py",  # Formulario real QML, formato/FPS e persistencia.
        "test_group_graph.py",  # Parser/namespace e dependencias, sem FFmpeg.
        "test_sync_lock.py",  # Identidade de faixa/historico, assets injetados, sem FFmpeg.
        "test_program_output.py",  # fanout QVideoSink e recuperação, sem FFmpeg.
        "test_preview_composition.py",  # Integridade e histórico de MP4, sem FFmpeg.
        "test_preview_dependencies.py",  # Identidade temporal pura, sem FFmpeg/Qt.
        "test_render_graph.py",
        "test_keyframes.py",  # Fase 2: normalizacao (puro) + 1 execucao FFmpeg 64x64 (~1s)
        "test_keyframe_retiming.py",  # Subcurvas exatas em split/retiming, puro.
        "test_temporal_map.py",  # Fonte/saida, inversa e composicao; calculo puro.
        "test_frame_sampling.py",  # Identidade observada, quantizacao e EOF; puro.
        "test_composition_views.py",  # Vistas/identidades de membros; calculo puro.
        "test_composition_views_edges.py",  # Oclusao, handles e hierarquia; calculo puro.
        "test_keyframe_editor.py",  # item 17: operacoes e curva do Graph Editor, puro
        "test_attributes.py",  # itens 83/84: copiar/colar/remover atributos, sem FFmpeg
        "test_markers.py",  # item 22: marcadores (tipos, duracao, navegacao), sem FFmpeg
        "test_voice_providers.py",
        "test_provisioning.py",
        "test_voice_builders.py",  # construtores puros de voz, sem subprocesso
        "test_voice_desktop.py",  # Aba QML, cultura PT-BR e troca de projeto; sem sintese.
        "test_editor_router.py",  # contrato HTTP, sem FFmpeg
        "test_assistant_workflow.py",  # concorrencia e contratos sem rede/modelos
        "test_export_options.py",  # geometria/catalogo de exportacao, sem FFmpeg
        "test_overlay_graph.py",  # grafo de sobreposicao (Onda 6), sem FFmpeg
        "test_grade_graph.py",  # camada global de cor (Onda 7), sem FFmpeg
        "test_app_bootstrap.py",  # Fase 0: paths + suite direta, sem FFmpeg/rede
        "test_p113_diarizacao_metricas.py",  # P113: medição por intervalos, sem FFmpeg/Qt/rede.
        "test_f15_04_migracao_preferencias.py",  # F15.04: migração de config/layout, sem FFmpeg/rede.
        "test_dll_search_registration.py",  # Windows loader real; sem mídia, modelos ou rede.
        "test_desktop_bootstrap.py",  # Fase 1: controller Qt offscreen, sem FFmpeg/rede
        "test_player.py",  # Fase 3: transporte sem midia, offscreen
        "test_timeline.py",  # Fase 4: edicao via nucleo (texto + asset fake), sem FFmpeg
        "test_export.py",  # Fase 5: opcoes/guards sem render
        "test_copilot.py",  # Fase 6: maquina de estados com suite fake, sem LLM
        "test_project_manager.py",  # FASE 3: recentes/settings/wizard, config isolado
        "test_jobs_panel.py",  # FASE 11: painel sobre JobService (fake), sem FFmpeg
        "test_captions_panel.py",  # FASE 17: maquina de estados (fake), sem Whisper
        "test_audio.py",  # FASE 18: filtros puros + guards (fake), sem FFmpeg
        "test_ai_video_bridge.py",  # FASE 23: sonda (localhost), sem modelos
        "test_autonomous.py",  # FASE 24: planner/executor/recovery (fake propose)
        "test_app_controller.py",  # FINAL: autosave/recovery (fake), sem FFmpeg
        "test_logging.py",  # FINAL: logs rotativos + traceback, sem FFmpeg
        "test_creative_sandbox.py",  # FASE 21: validacao pura, sem FFmpeg
        "test_tool_router.py",  # FASE 15: namespaces sobre o core, sem FFmpeg
        "test_grade_controller.py",  # Onda 7 no desktop: cor via suite fake, sem FFmpeg
        "test_overlay_desktop.py",  # Onda 6 no desktop: overlay via suite fake, sem FFmpeg
        "test_caption_style.py",  # item 121: estilo de legenda (builder puro), sem FFmpeg
        "test_caption_granularity.py",  # item 120: clipes por frase/palavra (puro), sem FFmpeg
        "test_caption_tracks.py",  # item 122: legenda em faixa propria (nucleo), sem FFmpeg
        "test_caption_formats.py",  # item 123: parser SRT/VTT/ASS/SSA (puro), sem disco
        "test_caption_import.py",  # item 123: importacao na suite (sem FFmpeg)
        "test_caption_export.py",  # item 124: exportacao na suite (sem FFmpeg)
        "test_sequences.py",  # itens 12/13: sequencias aninhadas (nucleo), sem FFmpeg
        "test_fase3_aninhados_relogio_fps.py",  # F04.06: matriz pura relogio/FPS/rampa/efeito + vista, sem FFmpeg
        "test_scene_detect.py",  # item 21: parser da deteccao de cena (puro), sem FFmpeg
        "test_multicam.py",  # item 20: fonte multicam + cortes (nucleo), sem FFmpeg
        "test_multicam_controller.py",  # item 20: ponte QML do multicam (suite falsa)
        "test_media_org.py",  # itens 135-141: bins/metadata/offline (nucleo), sem FFmpeg
        "test_trim_ops.py",  # itens 298/323/331/332: slip/nudge/group (nucleo), sem FFmpeg
        "test_automation.py",  # itens 344/345: modos de automacao (nucleo puro)
        "test_audio_automation.py",  # item 344: volume automatizado (montagem pura)
        "test_beat_detect.py",  # item 67: picos do envelope de energia (puro)
        "test_timecode_overlay.py",  # item 236: montagem do filtro de timecode (puro)
        "test_macros.py",  # item 382: macros (nucleo, sem FFmpeg)
        "test_shapes.py",  # item 104: formas graficas (montagem do geq, puro)
        "test_version_history.py",  # item 275: historico de revisoes (nucleo)
        "test_audio_meters.py",  # item 188: parser do astats (puro)
        "test_shortcuts.py",  # item 290: atalhos de teclado (nucleo)
        "test_commands_desktop.py",  # comandos reais na janela Qt + preferências
        "test_cache_policy.py",
        "test_workspaces.py",  # itens 282-289: workspaces de layout (nucleo)
        "test_plugins.py",  # item 379: gerenciador de plugins (nucleo)
        "test_qc.py",  # item 351: painel de QC (helpers puros + suite)
        "test_project_tools.py",  # itens 143/144: consolidate/package (copia real)
        "test_project_notes.py",  # itens 374/375/376: notas, comentarios e review
        "test_merge_audio.py",  # item 341: merge de audio externo (offset injetado)
        "test_diagnostics_tools.py",  # itens 416/417: diagnosticos de audio/plugins
        "test_timeline_snap.py",  # secao 21: ima da timeline (calculo puro), sem FFmpeg
        "test_setup_wizard.py",  # FASE 3: deteccao da IA local (controller falso), sem rede
        "test_verifica_exe.py",  # conferidor do bundle: alvos e lista de QML, sem abrir o EXE
        "test_task_groups.py",  # FASE 16: agrupamento de gesto continuo, suite/relogio falsos
        # Gravacao atomica: a espera no `os.replace` (WinError 5) e o erro de
        # verdade. Puro, com `os.replace`/`sleep` falsos -- sem disco real.
        "test_atomic_json.py",
        # Guarda de classe do `@Slot`: so arvore sintatica, sem Qt. Existe
        # porque a chamada direta de Python nao passa pelo decorador e deixou
        # `addRegistryEffect` quebrado na interface com 1375 testes verdes.
        "test_slots_declarados.py",
        # Correcao da timeline: nucleo puro (tempo, selecao, playhead, ima) e
        # edicao via controlador com asset FAKE -- nenhum dos dois chama FFmpeg.
        "test_timeline_nucleo.py",
        "test_timeline_edicao.py",
        # Item 17 na ponte: keyframes pelo controlador (suite com asset FAKE e
        # o `_snapshot` de verdade) -- nenhum FFmpeg.
        "test_timeline_keyframes.py",
        # Previa: o `Sequence` e puro (nenhum Qt, nenhum arquivo) e a maquina
        # de estados do player roda contra um QMediaPlayer FALSO.
        "test_sequence.py",
        # Item 60: nucleo puro de submixagem (normalizacao, ordem, roteamento).
        # O grafo de FFmpeg e `test_submix_graph.py` (lento); as operacoes da
        # suite sao `test_submix_ops.py` (lento, usa suite real).
        "test_submix.py",
        # Triagem Jev/fallback + filtro anti-alucinacao, sem rede/modelos.
        "test_jev.py",
        # Busca por conteudo: indice semeado no disco, sem FFmpeg/rede/tela.
        # Cobre o limite de linhas listadas (o defeito das 500 cenas).
        "test_content_index_limits.py",
        # Jornada de busca do proprio aplicativo (modo --content-check),
        # sem FFmpeg, rede, tela ou microfone.
        "test_content_check_cli.py",
        # Busca semantica: parafrases com expansao local simulada, sem
        # FFmpeg, rede, tela ou microfone.
        "test_content_search_semantic.py",
        # Monitor de trim (P328): limites de aparacao no nucleo, sem FFmpeg.
        "test_trim_limits.py",
    }
)

# Categorias para selecao ad-hoc via `-m` (markers registrados no pyproject).
# Nao substituem a lista fechada acima: sao um filtro a mais.
MODULOS_WHISPER = frozenset({"test_captions.py"})
MODULOS_REDE = frozenset(
    {
        "test_ai_video_bridge.py",
        "test_ai_bridge.py",
        "test_setup_wizard.py",
        "test_jev.py",
    }
)
# Modulos que rodam o FFmpeg de verdade (curados): entram no gate de lote.
MODULOS_FFMPEG = frozenset(
    {
        "test_command_cache_transaction.py",
        "test_preview_revision_race.py",
        "test_output_color_render.py",
        "test_preview_seek_native.py",
        "test_frame_contributors_render.py",
        "test_transition_contributors_render.py",
        "test_source_frame_native.py",
        "test_source_frame_qml.py",
        "test_frame_ordinals_render.py",
        "test_composition_view_render.py",
        "test_frame_sampling_render.py",
        "test_frame_path_render.py",
        "test_freeze_identity_render.py",
        "test_frame_index_render.py",
        "test_group_composition",
        "test_sync_lock_render.py",
        "test_audio_streams.py",
        "test_preview_cache.py",
        "test_preview_desktop.py",
        "test_editor_suite.py",
        "test_nle.py",
        "test_assistant.py",
        "test_caption_style_render.py",
        "test_effect_stack_render.py",
        "test_submix_graph.py",
        "test_blend_modes.py",
        "test_adjustment_layer.py",
        "test_scene_text.py",
        "test_scene_text_modes.py",
        "test_mask_graph.py",
        "test_audio_chain.py",
        "test_color_graph.py",
        "test_hyperframes.py",
        "test_motion_graphics_templates.py",
        "test_caption_library.py",
        "test_multicam_sync.py",  # item 20: sincronia por audio (FFmpeg real)
        "test_frame_qc.py",  # itens 347/350: dropped/flash com FFmpeg real
        "test_export_frame.py",  # item 273: exportacao de quadro (FFmpeg real)
        "test_audio_automation_render.py",  # item 344: volume automatizado (FFmpeg)
        "test_beat_detect_ffmpeg.py",  # item 67: batidas com audio real (FFmpeg)
        "test_color_match.py",  # item 55: color match entre clipes (FFmpeg)
        "test_shapes_render.py",  # item 104: forma renderizada como overlay (FFmpeg)
        "test_audio_meters_ffmpeg.py",  # item 188: medidores com audio real (FFmpeg)
        "test_media_tools.py",  # itens 252/253/255: copiar/transcodificar (FFmpeg)
    }
)


def pytest_collection_modifyitems(config, items):
    # Markers de categoria (registrados em pyproject): permitem selecao ad-hoc
    # (`-m "not ffmpeg"`, `-m whisper`) sem duplicar a lista fechada acima.
    for item in items:
        nome = item.path.name
        if nome in MODULOS_WHISPER:
            item.add_marker(pytest.mark.whisper)
        if nome in MODULOS_REDE:
            item.add_marker(pytest.mark.network)
        if nome in MODULOS_FFMPEG:
            item.add_marker(pytest.mark.ffmpeg)
        if nome not in MODULOS_RAPIDOS:
            item.add_marker(pytest.mark.slow)

    if os.environ.get("TESTES_COMPLETOS"):
        return
    skip_lento = pytest.mark.skip(reason="lento: rode com TESTES_COMPLETOS=1")
    for item in items:
        if item.path.name not in MODULOS_RAPIDOS:
            item.add_marker(skip_lento)


# ---------------------------------------------------------------------------
# Ensaios de aceite: dependem de artefatos locais e gravam recibos.
#
# Regras (separacao entre ensaio historico e teste repetivel):
# - exigem execucao explicita (PVS_ENSAIO=1); sem isso sao ignorados;
# - cada rodada grava em uma pasta nova, com carimbo de horario;
# - nunca reaproveitam a pasta de uma rodada anterior, entao um recibo
#   anterior existente nunca faz o ensaio reprovar;
# - os recibos antigos permanecem no disco, intactos.
ENSAIO_RAIZ = Path(__file__).resolve().parents[1] / "artifacts" / "ensaios"


@pytest.fixture()
def ensaio(request):
    """Pasta nova por rodada para ensaios que dependem de artefatos locais."""
    if os.environ.get("PVS_ENSAIO") != "1":
        pytest.skip(
            "Ensaio de aceite: rode com PVS_ENSAIO=1 (usa artefatos locais e grava recibo novo)."
        )
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    nome = re.sub(r"[^A-Za-z0-9_.-]+", "-", request.node.name)[:60]
    pasta = ENSAIO_RAIZ / f"{carimbo}-{nome}"
    sufixo = 1
    while pasta.exists():
        sufixo += 1
        pasta = ENSAIO_RAIZ / f"{carimbo}-{nome}-{sufixo}"
    pasta.mkdir(parents=True)
    return pasta


# A single application per worker must outlive every Qt fixture. Each process
# also gets its own settings before collection imports backend.config.
_SESSION_GUI_APP = None


def pytest_sessionstart(session):
    global _SESSION_GUI_APP
    profile = session.config._tmp_path_factory.getbasetemp() / 'pvs_worker_profile'
    profile.mkdir(parents=True, exist_ok=True)
    config_file = profile / 'config.json'
    if not config_file.exists():
        config_file.write_text(json.dumps({'initialized': True, 'ai': {'mode': 'none'}}), encoding='utf-8')
    # `tempfile` cai no CWD quando TEMP/TMP nao e gravavel, e deixa lixo na
    # raiz do repositorio. A sessao aponta para uma pasta propria e gravavel.
    temporarios = session.config._tmp_path_factory.getbasetemp() / 'tmp'
    temporarios.mkdir(parents=True, exist_ok=True)
    os.environ['TEMP'] = str(temporarios)
    os.environ['TMP'] = str(temporarios)
    # `tempfile` guarda o caminho escolhido na primeira chamada: fixar aqui
    # evita que os testes derrubem pastas temporarias na raiz do repositorio.
    import tempfile

    tempfile.tempdir = str(temporarios)
    os.environ['PVS_DATA_DIR'] = str(profile)
    os.environ['PEMARA_EDITOR_DATA'] = str(profile)
    os.environ['PEMARA_EDITOR_CONFIG'] = str(config_file)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    session.config._pvs_worker_profile = profile
    try:
        from PySide6.QtGui import QGuiApplication
    except ImportError:
        return  # Backend-only environments can still run their non-Qt tests.
    _SESSION_GUI_APP = QGuiApplication.instance() or QGuiApplication([])
    session.config._pvs_gui_app = _SESSION_GUI_APP
