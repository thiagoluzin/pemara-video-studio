"""Windows cold-profile text paths render without Fontconfig discovery."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from app.bootstrap import resolve_ffmpeg, resolve_ffprobe
from editor_core.caption_style import build_caption_filters
from editor_core.timecode_overlay import timecode_filter
from font_paths import default_font, render_font_file
from text_overlay import _build_filters, STYLE_PRESETS


@pytest.mark.skipif(os.name != 'nt', reason='Windows font discovery regression')
def test_missing_explicit_font_is_reported_before_ffmpeg(tmp_path):
    with pytest.raises(ValueError, match='fonte não encontrado'):
        render_font_file(str(tmp_path/'missing.ttf'))


@pytest.mark.ffmpeg
@pytest.mark.skipif(os.name != 'nt', reason='Windows font discovery regression')
@pytest.mark.parametrize('kind', ['caption', 'card', 'timecode'])
def test_text_render_with_fresh_private_font_cache(tmp_path, kind):
    assert Path(default_font()).is_file()
    text = tmp_path/'text.txt'
    text.write_text('Olá, Pemara!', encoding='utf-8')
    if kind == 'caption':
        graph = ','.join(build_caption_filters('Olá, Pemara!', {}, text_paths=[str(text)],
                           width=320, height=180, start=0, end=.5))
    elif kind == 'card':
        graph = _build_filters([{'text': 'Olá, Pemara!', 'duration': .5}],
                              STYLE_PRESETS['impacto'], 'none', '', tmp_path, 320, 180)
    else:
        graph = timecode_filter({'enabled': True}, width=320, height=180, fps=24, font_file='')
    assert 'fontfile=' in graph and 'font=Arial' not in graph
    profile = tmp_path/'private-profile'
    profile.mkdir()
    env = dict(os.environ, LOCALAPPDATA=str(profile), APPDATA=str(profile),
               XDG_CACHE_HOME=str(profile/'xdg-cache'))
    for key in ('FONTCONFIG_FILE', 'FONTCONFIG_PATH'):
        env.pop(key, None)
    output = tmp_path/'render.mp4'
    result = subprocess.run([resolve_ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i',
        'color=black:s=320x180:r=24:d=0.5', '-vf', graph, '-c:v', 'libx264', str(output)],
        capture_output=True, timeout=30, env=env)
    assert result.returncode == 0, result.stderr
    assert b'Fontconfig' not in result.stderr
    probe = subprocess.run([resolve_ffprobe(), '-v', 'error', '-count_frames',
        '-show_streams', '-of', 'json', str(output)], capture_output=True, check=True, timeout=30)
    assert int(json.loads(probe.stdout)['streams'][0]['nb_read_frames']) == 12
    subprocess.run([resolve_ffmpeg(), '-v', 'error', '-xerror', '-i', str(output),
                    '-f', 'null', '-'], check=True, capture_output=True, timeout=30)
