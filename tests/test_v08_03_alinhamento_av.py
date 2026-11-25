"""V08.03: alinhamento A/V apos conversao de voz em cenario multifaixa.

Sem motor neural, GPU, microfone ou audicao: a voz convertida e injetada
como asset ja publicado, o projeto tem tres faixas de audio e um `timeMap`
de faixa capturada, e o filtro de audio real e executado no FFmpeg para
medir o inicio do PCM no relogio de saida.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import wave

import numpy as np
import pytest

from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite
from editor_core.audio_streams import media_source_key
from editor_core.common import ClipCreate, ProjectCreate
from editor_core.group_composition import sequence_source_clock
from editor_core.render_graph import build_audio_graph, to_output_time
from editor_core.voice_conversion import av_alignment_report

pytestmark = pytest.mark.ffmpeg
RATE = 48000
TIME_MAP = [[0.0, 0.0], [2.0, 1.5], [4.0, 3.5]]


def _escreve_raw(suite, pid, mutacao):
    caminho = suite._project_path(pid)
    bruto = json.loads(caminho.read_text(encoding='utf-8'))
    mutacao(bruto)
    caminho.write_text(json.dumps(bruto, ensure_ascii=False), encoding='utf-8')
    return bruto


def _tom(caminho: Path, inicio: float, duracao: float, frequencia: float,
         total: float = 8.0, amplitude: float = .3):
    amostras = np.zeros(round(total * RATE), dtype='<f4')
    a = round(inicio * RATE)
    b = round((inicio + duracao) * RATE)
    tempo = np.arange(b - a) / RATE
    amostras[a:b] = amplitude * np.sin(2 * np.pi * frequencia * tempo)
    with wave.open(str(caminho), 'wb') as arquivo:
        arquivo.setnchannels(1)
        arquivo.setsampwidth(2)
        arquivo.setframerate(RATE)
        arquivo.writeframes((np.clip(amostras, -1, 1) * 32767).astype('<i2').tobytes())


def _spec(clip, indice=0):
    return {
        'input': indice,
        'sourceStart': clip['sourceStart'],
        'sourceEnd': clip['sourceEnd'],
        'duration': clip.get('duration') or (clip['sourceEnd'] - clip['sourceStart']),
        'speed': clip.get('speed') or 1.0,
        'speedRamp': clip.get('speedRamp'),
        'reverse': clip.get('reverse', False),
        'freeze': clip.get('freeze', False),
        'volume': clip.get('volume', 1.0),
        'audioEffects': clip.get('audioEffects'),
        'volumeKeyframes': (clip.get('keyframes') or {}).get('volume'),
        'delay': to_output_time(float(clip.get('timelineStart') or 0), TIME_MAP),
    }


def _executa_filtro(caminho_wav, spec):
    filtros, rotulo = build_audio_graph([spec])
    comando = [str(resolve_ffmpeg()), '-v', 'error', '-i', str(caminho_wav),
               '-filter_complex', ';'.join(filtros), '-map', f'[{rotulo}]',
               '-ac', '1', '-ar', str(RATE), '-f', 'f32le', 'pipe:1']
    processo = subprocess.run(comando, capture_output=True, timeout=30,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    assert processo.returncode == 0 and not processo.stderr.strip(), processo.stderr
    pcm = np.frombuffer(processo.stdout, dtype='<f4')
    ativo = np.flatnonzero(np.abs(pcm) > .01)
    assert ativo.size, 'O filtro nao produziu sinal audivel'
    return ativo[0] / RATE, ativo[-1] / RATE


def _cenario(tmp_path, *, speed: float = 1.0):
    suite = create_suite(tmp_path / 'perfil')
    pid = suite.create_project(ProjectCreate(name='V08.03'))['projectId']

    # `_asset()` exige `[A-Za-z0-9_-]{8,80}`: IDs curtos como `video1` sao
    # recusados por `_safe_id()` ja no primeiro `add_clip`.
    def injeta(bruto):
        bruto['assets'] = [
            {'assetId': 'video0001', 'name': 'cena.mp4', 'kind': 'video', 'duration': 8.0,
             'hasAudio': True, 'audioStreams': [{'index': 0}], 'relativePath': 'media/cena.mp4',
             'width': 320, 'height': 240, 'fps': 30},
            {'assetId': 'musica0001', 'name': 'musica.wav', 'kind': 'audio', 'duration': 4.0,
             'hasAudio': True, 'relativePath': 'media/musica.wav'},
            {'assetId': 'efeito0001', 'name': 'efeito.wav', 'kind': 'audio', 'duration': 4.0,
             'hasAudio': True, 'relativePath': 'media/efeito.wav'},
        ]
    _escreve_raw(suite, pid, injeta)
    rev = lambda: suite._load_project(pid)['revision']
    suite.add_clip(pid, ClipCreate(expectedRevision=rev(), track='video', assetId='video0001',
                                  sourceStart=0, sourceEnd=2, timelineStart=0))
    resultado = suite.add_clip(pid, ClipCreate(
        expectedRevision=rev(), track='video', assetId='video0001', sourceStart=2, sourceEnd=4,
        timelineStart=2, speed=speed, transitionIn={'type': 'fade', 'duration': .5}))
    cid = resultado['clips'][-1]['clipId']
    suite.add_clip(pid, ClipCreate(expectedRevision=rev(), track='music', assetId='musica0001',
                                  sourceStart=0, sourceEnd=2, timelineStart=.5, volume=.8))
    suite.add_clip(pid, ClipCreate(expectedRevision=rev(), track='sfx', assetId='efeito0001',
                                  sourceStart=0, sourceEnd=1, timelineStart=3, volume=.6))

    def politica(bruto):
        bruto['programLaneContext'] = {
            'version': 1, 'layered': True, 'multiTrack': True, 'freeOverlap': False,
            'timeMap': TIME_MAP, 'duration': 3.5}
    _escreve_raw(suite, pid, politica)
    return suite, pid, cid


def _publica_conversao(suite, pid, cid):
    bruto = suite._load_project(pid)
    video = next(c for c in bruto['clips'] if c['clipId'] == cid)
    original = next(a for a in bruto['assets'] if a['assetId'] == video['assetId'])
    convertido = {
        'assetId': 'vozconvertida', 'name': 'Voz convertida.wav', 'kind': 'audio',
        'mediaType': 'audio/wav', 'relativePath': 'media/voz.wav', 'size': 1,
        'duration': 8.0, 'hasAudio': True, 'width': 0, 'height': 0,
        'source': 'voice-conversion',
        'sourceAssetId': original['assetId'], 'sourceMediaKey': media_source_key(original),
        'sourceAudioStream': 0, 'conversionClipId': cid,
        'conversionClipAssetId': video['assetId'],
        'conversionSequenceId': bruto['activeSequenceId'],
        'conversionRange': [video['sourceStart'], video['sourceEnd']],
        'voiceProfileId': 'perfil-teste', 'referenceSha256': 'referencia',
        'preservedBackground': False, 'engine': 'openvoice_v2_hdemucs',
        'conversionDevice': 'cpu',
    }

    def injeta(bruto):
        bruto.setdefault('assets', []).append(convertido)
    _escreve_raw(suite, pid, injeta)
    return suite.apply_voice_conversion(pid, cid, 'vozconvertida', suite._load_project(pid)['revision'])


def test_alignment_report_preserves_all_tracks_and_captured_time_map(tmp_path):
    suite, pid, cid = _cenario(tmp_path)
    try:
        antes = suite._load_project(pid)
        outros = sorted((dict(c) for c in antes['clips'] if c['clipId'] != cid),
                        key=lambda c: c['clipId'])
        relogio_antes = sequence_source_clock(antes)
        _publica_conversao(suite, pid, cid)
        depois = suite._load_project(pid)
        relogio_depois = sequence_source_clock(depois)
        assert relogio_depois.duration == pytest.approx(relogio_antes.duration)
        assert relogio_depois.time_map == relogio_antes.time_map == [tuple(p) for p in TIME_MAP]
        assert sorted((dict(c) for c in depois['clips']
                       if c['clipId'] not in {cid, } and c.get('avLinkRole') != 'audio'),
                      key=lambda c: c['clipId']) == outros

        relatorio = suite.voice_conversion_alignment(pid)
        assert relatorio['aligned'] is True
        assert relatorio['duration'] == pytest.approx(3.5)
        assert relatorio['timeMap'] == TIME_MAP
        assert len(relatorio['audioTracks']) >= 3
        assert len(relatorio['pairs']) == 1
        par = relatorio['pairs'][0]
        assert par['errors'] == []
        assert par['video']['clipId'] == cid
        assert par['audio']['assetId'] == 'vozconvertida'
        assert par['audio']['outputStart'] == pytest.approx(1.5)
        assert par['audio']['outputEnd'] == pytest.approx(3.5)
        assert par['audio']['sourceStart'] == 2.0 and par['audio']['sourceEnd'] == 4.0
        assert par['audio']['transitionIn'] == par['video']['transitionIn']
        # As outras faixas continuam no mesmo relogio mapeado.
        atrasos = sorted(round(c['outputStart'], 6) for c in relatorio['audioClips'])
        assert atrasos == pytest.approx([.5, 1.5, 2.5])
    finally:
        shutdown_suite(suite)


def test_alignment_report_detects_induced_drift(tmp_path):
    suite, pid, cid = _cenario(tmp_path)
    try:
        _publica_conversao(suite, pid, cid)
        bruto = suite._load_project(pid)
        audio = next(c for c in bruto['clips'] if c.get('avLinkRole') == 'audio')
        audio['timelineStart'] += .25
        relatorio = av_alignment_report(bruto, cid)
        assert relatorio['aligned'] is False
        assert 'timelineStart' in relatorio['pairs'][0]['errors']
        assert 'outputStart' in relatorio['pairs'][0]['errors']
    finally:
        shutdown_suite(suite)


def test_converted_voice_pcm_starts_at_mapped_output_time(tmp_path):
    suite, pid, cid = _cenario(tmp_path)
    try:
        _publica_conversao(suite, pid, cid)
        bruto = suite._load_project(pid)
        audio = next(c for c in bruto['clips'] if c.get('avLinkRole') == 'audio')
        wav = tmp_path / 'voz.wav'
        _tom(wav, audio['sourceStart'], audio['sourceEnd'] - audio['sourceStart'], 440)
        inicio, fim = _executa_filtro(wav, _spec(audio))
        esperado = to_output_time(float(audio['timelineStart']), TIME_MAP)
        assert inicio == pytest.approx(esperado, abs=.01), (inicio, esperado)
        assert fim == pytest.approx(esperado + (audio['sourceEnd'] - audio['sourceStart']), abs=.02)
        assert math.isfinite(inicio) and math.isfinite(fim)
    finally:
        shutdown_suite(suite)


def test_other_audio_tracks_keep_mapped_delays_after_conversion(tmp_path):
    suite, pid, cid = _cenario(tmp_path)
    try:
        _publica_conversao(suite, pid, cid)
        bruto = suite._load_project(pid)
        relatorio = av_alignment_report(bruto)
        por_id = {c['clipId']: c for c in relatorio['audioClips']}
        faixas = [c for c in bruto['clips'] if c['track'] in ('music', 'sfx')]
        assert len(faixas) == 2
        for indice, clip in enumerate(faixas):
            wav = tmp_path / f'faixa{indice}.wav'
            _tom(wav, clip['sourceStart'], clip['sourceEnd'] - clip['sourceStart'],
                 660 + 220 * indice)
            inicio, fim = _executa_filtro(wav, _spec(clip))
            item = por_id[clip['clipId']]
            assert inicio == pytest.approx(item['outputStart'], abs=.01), (clip['track'], inicio, item['outputStart'])
            assert fim == pytest.approx(item['outputEnd'], abs=.02), (clip['track'], fim, item['outputEnd'])
        musica = next(c for c in faixas if c['track'] == 'music')
        assert por_id[musica['clipId']]['outputEnd'] == pytest.approx(2.5)
    finally:
        shutdown_suite(suite)


def test_alignment_report_handles_none_volume_default(tmp_path):
    suite, pid, cid = _cenario(tmp_path)
    try:
        _publica_conversao(suite, pid, cid)
        bruto = suite._load_project(pid)
        video = next(c for c in bruto['clips'] if c['clipId'] == cid)
        audio = next(c for c in bruto['clips'] if c.get('avLinkRole') == 'audio')
        video['volume'] = None
        audio['volume'] = 1.0
        relatorio = av_alignment_report(bruto, cid)
        assert relatorio['aligned'] is True
        assert relatorio['pairs'][0]['video']['volume'] == pytest.approx(1.0)
        video['volume'] = 0.0
        zerado = av_alignment_report(bruto, cid)
        assert zerado['aligned'] is False
        assert zerado['pairs'][0]['video']['volume'] == pytest.approx(0.0)
        assert 'volume' in zerado['pairs'][0]['errors']
    finally:
        shutdown_suite(suite)


def test_alignment_report_detects_orphaned_av_link(tmp_path):
    suite, pid, cid = _cenario(tmp_path)
    try:
        _publica_conversao(suite, pid, cid)
        sem_audio = suite._load_project(pid)
        sem_audio['clips'] = [c for c in sem_audio['clips'] if c.get('avLinkRole') != 'audio']
        rel_audio = av_alignment_report(sem_audio, cid)
        assert rel_audio['aligned'] is False
        assert len(rel_audio['pairs']) == 1
        assert rel_audio['pairs'][0]['errors'] == ['missing_audio']
        assert rel_audio['pairs'][0]['audio'] is None

        sem_video = suite._load_project(pid)
        sem_video['clips'] = [c for c in sem_video['clips'] if c['clipId'] != cid]
        rel_video = av_alignment_report(sem_video)
        assert rel_video['aligned'] is False
        assert len(rel_video['pairs']) == 1
        assert rel_video['pairs'][0]['errors'] == ['missing_video']
        assert rel_video['pairs'][0]['video'] is None
    finally:
        shutdown_suite(suite)


def test_alignment_report_and_pcm_handle_retimed_clip(tmp_path):
    suite, pid, cid = _cenario(tmp_path, speed=2.0)
    try:
        _publica_conversao(suite, pid, cid)
        bruto = suite._load_project(pid)
        relatorio = av_alignment_report(bruto, cid)
        assert relatorio['aligned'] is True
        par = relatorio['pairs'][0]
        assert par['audio']['speed'] == pytest.approx(2.0)
        assert par['audio']['outputStart'] == pytest.approx(1.5)
        assert par['audio']['outputEnd'] == pytest.approx(2.5)
        audio = next(c for c in bruto['clips'] if c.get('avLinkRole') == 'audio')
        wav = tmp_path / 'voz_retime.wav'
        _tom(wav, audio['sourceStart'], audio['sourceEnd'] - audio['sourceStart'], 520)
        inicio, fim = _executa_filtro(wav, _spec(audio))
        assert inicio == pytest.approx(par['audio']['outputStart'], abs=.01)
        assert fim == pytest.approx(par['audio']['outputEnd'], abs=.02)
    finally:
        shutdown_suite(suite)
