"""F07.02: HDR10 PQ/HLG nativo 10 bits, Wide Gamut, compressao perceptual, alfa e aninhamento v3."""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest

from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite
from editor_core.color_pipeline import (
    normalize_pipeline,
    resolve_profile,
    source_filters,
)
from editor_suite import (
    ClipCreate,
    EditorSuiteError,
    GradePatch,
    PreviewCreate,
    ProjectCreate,
    RenderCreate,
    SequenceCreate,
    SequenceNest,
    SequenceOpen,
    TrackCreate,
)


def _run(args, timeout=120):
    return subprocess.run(
        args,
        check=True,
        capture_output=True,
        timeout=timeout,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def _wait_job(suite, job_id, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = suite.get_job(job_id)
        if job['status'] in ('completed', 'failed', 'canceled'):
            assert job['status'] == 'completed', json.dumps(job, ensure_ascii=False, indent=2)
            return job
        time.sleep(0.02)
    raise AssertionError(f'Job {job_id} timed out: {suite.get_job(job_id)}')


def _probe_video(path: Path) -> tuple[dict, list[dict]]:
    raw = _run([
        resolve_ffprobe(), '-v', 'error', '-select_streams', 'v:0',
        '-show_streams', '-show_frames', '-read_intervals', '%+#1',
        '-of', 'json', str(path),
    ]).stdout
    data = json.loads(raw)
    stream = data['streams'][0]
    side_data = (data.get('frames') or [{}])[0].get('side_data_list') or []
    return stream, side_data


def _decode_first_rgb(path: Path, width: int, height: int) -> np.ndarray:
    _run([resolve_ffmpeg(), '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'])
    raw = _run([
        resolve_ffmpeg(), '-v', 'error', '-i', str(path),
        '-frames:v', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', 'pipe:1',
    ]).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)


def _make_source(path: Path, *, color_expr='color=c=0xB09030:s=320x240:r=20:d=0.4',
                 vf='format=yuv420p10le', primaries='bt2020', transfer='smpte2084',
                 matrix='bt2020nc', color_range='tv'):
    range_name = 'limited' if color_range in ('tv', 'limited') else 'full'
    _run([
        resolve_ffmpeg(), '-v', 'error', '-y',
        '-f', 'lavfi', '-i', color_expr,
        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=0.4',
        '-vf', f'{vf},setparams=range={range_name}:color_primaries={primaries}:color_trc={transfer}:colorspace={matrix}',
        '-color_primaries', primaries, '-color_trc', transfer,
        '-colorspace', matrix, '-color_range', color_range,
        '-c:v', 'ffv1', '-c:a', 'pcm_s16le', str(path),
    ])


def test_v3_hdr10_pq_native_10bit_export_with_sei_metadata(tmp_path):
    src = tmp_path / 'pq_10bit.mkv'
    _make_source(src)
    suite = create_suite(tmp_path / 'suite')
    try:
        pid = suite.create_project(ProjectCreate(name='HDR10', width=320, height=240, fps=20))['projectId']
        aid = suite.add_local_file(pid, src)['assetId']
        p = suite.add_clip(pid, ClipCreate(
            expectedRevision=suite.get_project(pid)['revision'],
            track='video', assetId=aid, sourceStart=0, sourceEnd=0.4,
        ))
        cm = normalize_pipeline(dict(
            version=3, enabled=True, working='bt2020', output='bt2020',
            outputTransfer='smpte2084', sourcePeakNits=1000, targetNits=100,
        ))
        p = suite.set_grade(pid, GradePatch(expectedRevision=p['revision'], enabled=True, colorManagement=cm))

        _wait_job(suite, suite.start_render(pid, RenderCreate(
            expectedRevision=p['revision'], encoder='cpu', outputDir=str(tmp_path / 'export'),
        ))['jobId'])
        exported = next((tmp_path / 'export').glob('*.mp4'))
        stream, side_data = _probe_video(exported)
        assert stream['codec_name'] == 'hevc'
        assert stream['pix_fmt'] == 'yuv420p10le'
        assert stream.get('codec_tag_string') == 'hvc1'
        assert (
            stream.get('color_primaries'),
            stream.get('color_transfer'),
            stream.get('color_space'),
            stream.get('color_range'),
        ) == ('bt2020', 'smpte2084', 'bt2020nc', 'tv')
        side_types = {str(s.get('side_data_type') or '') for s in side_data}
        assert 'Mastering display metadata' in side_types, side_types
        assert 'Content light level metadata' in side_types, side_types
        _run([resolve_ffmpeg(), '-v', 'error', '-xerror', '-i', str(exported), '-f', 'null', '-'])

        prev_job = _wait_job(suite, suite.start_preview(pid, PreviewCreate(
            expectedRevision=suite.get_project(pid)['revision'], sourceKey='0' * 32, resolutionDivisor=1, segmentCache=True,
        ))['jobId'])
        prev_path = suite._preview_dir(pid) / prev_job['result']['preview']['filename']
        p_stream, _ = _probe_video(prev_path)
        assert (p_stream['codec_name'], p_stream['pix_fmt'], p_stream['color_transfer']) == ('hevc', 'yuv420p10le', 'smpte2084')
    finally:
        shutdown_suite(suite)


@pytest.mark.parametrize('working,output,transfer,exp_matrix,exp_codec,exp_pix', [
    ('bt2020', 'bt2020', 'arib-std-b67', 'bt2020nc', 'hevc', 'yuv420p10le'),
    ('bt2020', 'bt2020', 'bt2020-10', 'bt2020nc', 'hevc', 'yuv420p10le'),
    ('smpte432', 'smpte432', 'iec61966-2-1', 'bt709', 'hevc', 'yuv420p10le'),
    ('bt2020', 'bt709', 'bt709', 'bt709', 'h264', 'yuv420p'),
])
def test_v3_hlg_sdr2020_display_p3_and_wide_working_to_sdr(
    tmp_path, working, output, transfer, exp_matrix, exp_codec, exp_pix
):
    src = tmp_path / 'src.mkv'
    _make_source(
        src, color_expr='color=c=0x80B040:s=320x240:r=20:d=0.3',
        vf='format=yuv420p', primaries='bt709', transfer='bt709', matrix='bt709',
    )
    suite = create_suite(tmp_path / 'suite')
    try:
        pid = suite.create_project(ProjectCreate(name='Wide', width=320, height=240, fps=20))['projectId']
        aid = suite.add_local_file(pid, src)['assetId']
        p = suite.add_clip(pid, ClipCreate(
            expectedRevision=suite.get_project(pid)['revision'],
            track='video', assetId=aid, sourceStart=0, sourceEnd=0.3,
        ))
        cm = normalize_pipeline(dict(
            version=3, enabled=True, working=working, output=output, outputTransfer=transfer,
        ))
        p = suite.set_grade(pid, GradePatch(expectedRevision=p['revision'], colorManagement=cm))
        _wait_job(suite, suite.start_render(pid, RenderCreate(
            expectedRevision=p['revision'], encoder='cpu', outputDir=str(tmp_path / 'out'),
        ))['jobId'])
        exported = next((tmp_path / 'out').glob('*.mp4'))
        stream, _ = _probe_video(exported)
        assert stream['codec_name'] == exp_codec
        assert stream['pix_fmt'] == exp_pix
        assert (
            stream.get('color_primaries'),
            stream.get('color_transfer'),
            stream.get('color_space'),
            stream.get('color_range'),
        ) == (output, transfer, exp_matrix, 'tv')
        _run([resolve_ffmpeg(), '-v', 'error', '-xerror', '-i', str(exported), '-f', 'null', '-'])
    finally:
        shutdown_suite(suite)


def test_v3_perceptual_gamut_compression_differs_from_clip_and_preserves_neutrals(tmp_path):
    ff = resolve_ffmpeg()
    src = tmp_path / 'wide_split.mkv'
    # Metade esquerda vermelho saturado BT.2020 (fora do gamut Rec.709), metade direita cinza neutro.
    _run([
        ff, '-v', 'error', '-y',
        '-f', 'lavfi', '-i', 'color=c=0xFF0000:s=160x240:r=20:d=0.3',
        '-f', 'lavfi', '-i', 'color=c=0x808080:s=160x240:r=20:d=0.3',
        '-filter_complex', '[0:v][1:v]hstack=inputs=2,format=yuv420p10le,setparams=range=limited:color_primaries=bt2020:color_trc=bt2020-10:colorspace=bt2020nc[v]',
        '-map', '[v]',
        '-color_primaries', 'bt2020', '-color_trc', 'bt2020-10',
        '-colorspace', 'bt2020nc', '-color_range', 'tv',
        '-c:v', 'ffv1', str(src),
    ])
    results = {}
    for comp in ('clip', 'perceptual'):
        suite = create_suite(tmp_path / f'suite_{comp}')
        try:
            pid = suite.create_project(ProjectCreate(name=comp, width=320, height=240, fps=20))['projectId']
            aid = suite.add_local_file(pid, src)['assetId']
            p = suite.add_clip(pid, ClipCreate(
                expectedRevision=suite.get_project(pid)['revision'],
                track='video', assetId=aid, sourceStart=0, sourceEnd=0.3,
            ))
            cm = normalize_pipeline(dict(
                version=3, enabled=True, working='bt709', output='bt709',
                outputTransfer='bt709', gamutCompression=comp,
            ))
            p = suite.set_grade(pid, GradePatch(expectedRevision=p['revision'], colorManagement=cm))
            _wait_job(suite, suite.start_render(pid, RenderCreate(
                expectedRevision=p['revision'], encoder='cpu', outputDir=str(tmp_path / f'out_{comp}'),
            ))['jobId'])
            exported = next((tmp_path / f'out_{comp}').glob('*.mp4'))
            results[comp] = _decode_first_rgb(exported, 320, 240)
        finally:
            shutdown_suite(suite)

    neutral_clip = results['clip'][120, 240].astype(int)
    neutral_perc = results['perceptual'][120, 240].astype(int)
    assert abs(neutral_clip - neutral_perc).max() <= 4, (neutral_clip, neutral_perc)
    sat_clip = results['clip'][120, 80].astype(int)
    sat_perc = results['perceptual'][120, 80].astype(int)
    assert abs(sat_clip - sat_perc).max() >= 10, (sat_clip, sat_perc)


def test_v3_color_managed_alpha_preservation_on_sdr_and_hdr10(tmp_path):
    ff = resolve_ffmpeg()
    bg = tmp_path / 'bg.mkv'
    v2_alpha = tmp_path / 'v2_pq_alpha.mkv'
    ov_png = tmp_path / 'overlay_alpha.png'
    _make_source(
        bg, color_expr='color=c=0x00C800:s=320x240:r=20:d=0.4',
        vf='format=yuv420p', primaries='bt709', transfer='bt709', matrix='bt709',
    )
    # Clipe V2 PQ 10 bits com canal alfa real (semitransparente) centrado.
    _run([
        ff, '-v', 'error', '-y',
        '-f', 'lavfi', '-i', 'color=c=0x0000FF:s=120x120:r=20:d=0.4,format=rgba,geq=r=0:g=0:b=255:a=128,format=yuva444p10le,setparams=range=limited:color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc',
        '-color_primaries', 'bt2020', '-color_trc', 'smpte2084',
        '-colorspace', 'bt2020nc', '-color_range', 'tv',
        '-c:v', 'ffv1', str(v2_alpha),
    ])
    # Sobreposicao PNG RGBA vermelha semitransparente.
    _run([
        ff, '-v', 'error', '-y',
        '-f', 'lavfi', '-i', 'color=c=0xFF0000:s=64x64:d=0.05,format=rgba,geq=r=255:g=0:b=0:a=128',
        '-frames:v', '1', str(ov_png),
    ])

    for mode_name, target in (
        ('sdr709', dict(working='bt709', output='bt709', outputTransfer='bt709')),
        ('hdr10', dict(working='bt2020', output='bt2020', outputTransfer='smpte2084')),
    ):
        suite = create_suite(tmp_path / f'suite_{mode_name}')
        try:
            pid = suite.create_project(ProjectCreate(name=mode_name, width=320, height=240, fps=20))['projectId']
            aid_bg = suite.add_local_file(pid, bg)['assetId']
            aid_v2 = suite.add_local_file(pid, v2_alpha)['assetId']
            aid_ov = suite.add_local_file(pid, ov_png)['assetId']
            p = suite.get_project(pid)
            v1_id = next(t['trackId'] for t in p['tracks'] if t['kind'] == 'video')
            p = suite.add_track(pid, TrackCreate(expectedRevision=p['revision'], kind='video', name='V2'))
            v2_id = [t['trackId'] for t in p['tracks'] if t['kind'] == 'video'][-1]
            p = suite.add_clip(pid, ClipCreate(
                expectedRevision=p['revision'], track='video', trackId=v1_id,
                assetId=aid_bg, sourceStart=0, sourceEnd=0.4, timelineStart=0,
            ))
            p = suite.add_clip(pid, ClipCreate(
                expectedRevision=p['revision'], track='video', trackId=v2_id,
                assetId=aid_v2, sourceStart=0, sourceEnd=0.4, timelineStart=0,
            ))
            p = suite.add_clip(pid, ClipCreate(
                expectedRevision=p['revision'], track='overlay',
                assetId=aid_ov, sourceStart=0, sourceEnd=0.4, timelineStart=0,
                overlayX=0.85, overlayY=0.5, overlayScale=0.25,
            ))
            cm = normalize_pipeline(dict(version=3, enabled=True, unknownPolicy='sdr709', **target))
            p = suite.set_grade(pid, GradePatch(expectedRevision=p['revision'], colorManagement=cm))

            _wait_job(suite, suite.start_render(pid, RenderCreate(
                expectedRevision=p['revision'], encoder='cpu', outputDir=str(tmp_path / f'exp_{mode_name}'),
            ))['jobId'])
            exported = next((tmp_path / f'exp_{mode_name}').glob('*.mp4'))
            stream, _ = _probe_video(exported)
            assert stream['color_transfer'] == target['outputTransfer']
            rgb = _decode_first_rgb(exported, 320, 240)
            # Canto superior esquerdo fora do V2 (120x120 centrado -> pilar preto? Sem pillarbox preto com pad black@0!).
            bg_px = rgb[10, 10]
            assert bg_px[1] > bg_px[0] and bg_px[1] > bg_px[2], (mode_name, bg_px)
            # Centro do quadro onde V2 PQ azul com alfa 128 compoe sobre verde -> azul e verde visiveis.
            center_px = rgb[120, 160]
            assert center_px[1] > 20 and center_px[2] > 20, (mode_name, center_px)
        finally:
            shutdown_suite(suite)


def test_v3_managed_nested_composition_propagates_pipeline_without_double_conversion(tmp_path):
    pq_src = tmp_path / 'pq.mkv'
    sdr_src = tmp_path / 'sdr.mkv'
    _make_source(pq_src)
    _make_source(sdr_src, vf='format=yuv420p', primaries='bt709', transfer='bt709', matrix='bt709')

    suite = create_suite(tmp_path / 'suite_nested')
    try:
        # Caso A: pai v3 SDR Rec.709 com grade criativa + filha contendo fonte PQ
        pid = suite.create_project(ProjectCreate(name='Nested CM v3', width=320, height=240, fps=20))['projectId']
        aid_pq = suite.add_local_file(pid, pq_src)['assetId']
        p = suite.add_clip(pid, ClipCreate(
            expectedRevision=suite.get_project(pid)['revision'],
            track='video', assetId=aid_pq, sourceStart=0, sourceEnd=0.4,
        ))
        p = suite.nest_clips(pid, SequenceNest(expectedRevision=p['revision'], clipIds=[p['clips'][0]['clipId']]))
        cm_sdr = normalize_pipeline(dict(version=3, enabled=True, working='bt709', output='bt709', outputTransfer='bt709'))
        p = suite.set_grade(pid, GradePatch(expectedRevision=p['revision'], enabled=True, exposure=0.2, colorManagement=cm_sdr))
        work_a = tmp_path / 'work_a'
        work_a.mkdir()
        cmd_a, total_a = suite._render_command(
            suite._load_project(pid), tmp_path / 'nested_sdr.mp4',
            work_dir=work_a, profile='quality', encoder='cpu',
        )
        assert total_a == pytest.approx(0.4, abs=1e-4)
        graph_a = cmd_a[cmd_a.index('-filter_complex') + 1]
        assert graph_a.count('tonemap=tonemap=hable') == 1
        assert graph_a.count('exposure=exposure=') == 1
        _run(cmd_a)
        _run([resolve_ffmpeg(), '-v', 'error', '-xerror', '-i', str(tmp_path / 'nested_sdr.mp4'), '-f', 'null', '-'])

        # Caso B: pai v3 HDR10 PQ + sequencia filha SDR + recusa quando filha diverge em espaco de trabalho
        pid_b = suite.create_project(ProjectCreate(name='Nested HDR10', width=320, height=240, fps=20))['projectId']
        aid_sdr = suite.add_local_file(pid_b, sdr_src)['assetId']
        p_b = suite.get_project(pid_b)
        root_sid = p_b['activeSequenceId']
        p_b = suite.create_sequence(pid_b, SequenceCreate(expectedRevision=p_b['revision'], name='FilhaSDR'))
        child_sid = next(s['sequenceId'] for s in p_b['sequences'] if s['name'] == 'FilhaSDR')
        p_b = suite.open_sequence(pid_b, SequenceOpen(expectedRevision=p_b['revision'], sequenceId=child_sid))
        p_b = suite.add_clip(pid_b, ClipCreate(
            expectedRevision=p_b['revision'], track='video', assetId=aid_sdr, sourceStart=0, sourceEnd=0.4,
        ))
        p_b = suite.open_sequence(pid_b, SequenceOpen(expectedRevision=p_b['revision'], sequenceId=root_sid))
        p_b = suite.add_clip(pid_b, ClipCreate(
            expectedRevision=p_b['revision'], track='video', sequenceId=child_sid,
            timelineStart=0, sourceStart=0, sourceEnd=0.4,
        ))
        cm_hdr = normalize_pipeline(dict(
            version=3, enabled=True, working='bt2020', output='bt2020', outputTransfer='smpte2084',
        ))
        p_b = suite.set_grade(pid_b, GradePatch(expectedRevision=p_b['revision'], colorManagement=cm_hdr))
        work_b = tmp_path / 'work_b'
        work_b.mkdir()
        hdr_out = tmp_path / 'nested_hdr10.mp4'
        cmd_b, _ = suite._render_command(
            suite._load_project(pid_b), hdr_out,
            work_dir=work_b, profile='quality', encoder='cpu',
        )
        _run(cmd_b)
        st_b, sd_b = _probe_video(hdr_out)
        assert (st_b['codec_name'], st_b['pix_fmt'], st_b['color_transfer']) == ('hevc', 'yuv420p10le', 'smpte2084')
        assert any('Mastering display' in str(s.get('side_data_type')) for s in sd_b)

        raw_b = suite._load_project(pid_b)
        raw_b['sequences'][1]['grade'] = {
            'enabled': False,
            'colorManagement': dict(version=3, enabled=True, working='bt709', output='bt709', outputTransfer='bt709'),
        }
        suite._save_project(raw_b)
        with pytest.raises(EditorSuiteError) as exc:
            suite._render_command(suite._load_project(pid_b), tmp_path / 'bad.mp4', work_dir=work_b, profile='quality', encoder='cpu')
        assert exc.value.code == 'COLOR_NESTED_INPUT'
    finally:
        shutdown_suite(suite)


def test_v3_explicit_refusals_dolby_vision_invalid_spaces_and_tvbox480(tmp_path):
    for bad in (
        dict(version=3, enabled=True, working='bt2020', output='bt709', outputTransfer='smpte2084'),
        dict(version=3, enabled=True, working='bt709', output='bt2020', outputTransfer='bt2020-10'),
        dict(version=3, enabled=True, working='smpte432', output='smpte432', outputTransfer='bt709'),
    ):
        with pytest.raises(ValueError):
            normalize_pipeline(bad)

    v3_sdr = normalize_pipeline(dict(version=3, enabled=True, working='bt709', output='bt709', outputTransfer='bt709', toneMap='none'))
    with pytest.raises(ValueError, match='Dolby Vision'):
        resolve_profile(dict(color_primaries='bt2020', color_transfer='smpte2084', color_space='bt2020nc', color_range='tv', pix_fmt='yuv420p10le', dynamicHdr=['DOVI configuration record']), v3_sdr)
    with pytest.raises(ValueError, match='tone mapping'):
        source_filters(resolve_profile(dict(color_primaries='bt2020', color_transfer='smpte2084', color_space='bt2020nc', color_range='tv', pix_fmt='yuv420p10le'), v3_sdr), v3_sdr)

    src = tmp_path / 'src.mkv'
    _make_source(src)
    suite = create_suite(tmp_path / 'suite_tv')
    try:
        pid = suite.create_project(ProjectCreate(name='TVBox check', width=320, height=240, fps=20))['projectId']
        aid = suite.add_local_file(pid, src)['assetId']
        p = suite.add_clip(pid, ClipCreate(
            expectedRevision=suite.get_project(pid)['revision'],
            track='video', assetId=aid, sourceStart=0, sourceEnd=0.3,
        ))
        cm = normalize_pipeline(dict(version=3, enabled=True, working='bt2020', output='bt2020', outputTransfer='smpte2084'))
        p = suite.set_grade(pid, GradePatch(expectedRevision=p['revision'], colorManagement=cm))
        work = tmp_path / 'work'
        work.mkdir()
        with pytest.raises(EditorSuiteError) as exc:
            suite._render_command(
                suite._load_project(pid), tmp_path / 'tv.mp4',
                work_dir=work, profile='quality', encoder='cpu', spec={'compatibilityPreset': 'tvbox480'},
            )
        assert exc.value.code == 'COLOR_MANAGEMENT'
    finally:
        shutdown_suite(suite)


def test_v3_color_management_panel_qml_and_controller_wiring(tmp_path):
    from PySide6.QtCore import QCoreApplication, QObject, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
    from PySide6.QtQuick import QQuickItem
    from copilot.task_groups import get_history
    from desktop.controllers.grade_controller import GradeController
    from editor_suite import EditorSuite

    app = QGuiApplication.instance() or QGuiApplication([])
    assert app is not None
    src = tmp_path / 'pq.mkv'
    _make_source(src)
    suite = EditorSuite(tmp_path / 'qml_suite')
    pid = suite.create_project(ProjectCreate(name='QML v3', width=320, height=240, fps=20))['projectId']
    aid = suite.add_local_file(pid, src)['assetId']
    suite.add_clip(pid, ClipCreate(
        expectedRevision=suite.get_project(pid)['revision'],
        assetId=aid, track='video', sourceStart=0, sourceEnd=0.4, timelineStart=0,
    ))
    controller = GradeController(suite)
    controller.setProjectId(pid)
    history = get_history(suite)

    engine = QQmlEngine()
    warnings = []
    engine.warnings.connect(lambda rows: warnings.extend(e.toString() for e in rows))
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / 'desktop/qml/ColorManagementPanel.qml')))
    obj = component.create()
    assert isinstance(obj, QQuickItem), [e.toString() for e in component.errors()]
    assert obj.setProperty('controller', controller)

    def activate(name: str, index: int):
        control = obj.findChild(QObject, name)
        assert control is not None, name
        control.setProperty('currentIndex', index)
        expr = QQmlExpression(QQmlEngine.contextForObject(control), control, f'activated({index})')
        expr.evaluate()
        assert not expr.hasError(), expr.error().toString()
        QCoreApplication.processEvents()

    try:
        activate('colorPipelineMode', 1)  # metadata
        activate('colorOutputTarget', 1)  # hdr10_pq
        assert controller.colorPipeline['version'] == 3
        assert controller.colorPipeline['outputMode'] == 'hdr10_pq'
        assert controller.colorPipeline['outputTransfer'] == 'smpte2084'

        activate('colorGamutCompression', 1)  # clip
        assert controller.colorPipeline['gamutCompression'] == 'clip'

        activate('colorOutputTarget', 4)  # display_p3
        assert controller.colorPipeline['outputMode'] == 'display_p3'
        assert controller.colorPipeline['output'] == 'smpte432'

        activate('colorPipelineMode', 7)  # p3 input
        assert controller.colorPipeline['mode'] == 'p3'

        assert history.undo(suite, pid)
        controller.refresh()
        assert controller.colorPipeline['mode'] == 'metadata'
        assert history.redo(suite, pid)
        controller.refresh()
        assert controller.colorPipeline['mode'] == 'p3'
        assert controller.colorPipeline['outputMode'] == 'display_p3'

        obj.setProperty('controller', None)
        QCoreApplication.processEvents()
        assert not warnings, warnings
    finally:
        obj.deleteLater()
        QCoreApplication.processEvents()
        controller.shutdown()
        suite.shutdown()
