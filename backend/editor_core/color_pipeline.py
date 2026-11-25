"""Explicit source interpretation, before precision loss and creative effects.

Version 2 delivers a managed SDR Rec.709 working/output pipeline.
Version 3 extends the pipeline with 10-bit Native HDR10 (PQ/HLG), Wide Gamut
(BT.2020 / Display P3), perceptual gamut compression, color-managed alpha and
managed nested compositions, while still refusing unsupported combinations and
Dolby Vision explicitly.
"""
from __future__ import annotations

import json
import math
from typing import Any, Dict, List

HDR_TRANSFERS = ('smpte2084', 'arib-std-b67')
INPUT_SPACES = ('auto', 'bt709', 'bt2020', 'smpte170m', 'bt470bg')
INPUT_SPACES_V3 = ('auto', 'bt709', 'bt2020', 'smpte432', 'smpte170m', 'bt470bg')
WORKING_SPACES_V3 = ('bt709', 'smpte432', 'bt2020')
OUTPUT_SPACES_V3 = ('bt709', 'smpte432', 'bt2020')
OUTPUT_TRANSFERS_V3 = ('bt709', 'bt2020-10', 'iec61966-2-1', 'smpte2084', 'arib-std-b67')
GAMUT_COMPRESSIONS = ('clip', 'perceptual')
TRANSFERS = ('auto', 'bt709', 'bt2020-10', 'bt2020-12', 'smpte170m', 'gamma22', 'gamma28', 'iec61966-2-1', *HDR_TRANSFERS)
ALGORITHMS = ('hable', 'reinhard', 'mobius', 'clip', 'linear', 'gamma', 'none')
TONE_DEFAULTS = dict(hable=1, reinhard=.5, mobius=.3, clip=1, linear=1, gamma=1.8, none=1)
_GAMUT_RANK = {'bt470bg': 0, 'smpte170m': 0, 'bt709': 1, 'smpte432': 2, 'bt2020': 3}
_SPACE_MATRIX = {'bt709': 'bt709', 'smpte432': 'bt709', 'bt2020': 'bt2020nc', 'smpte170m': 'smpte170m', 'bt470bg': 'bt470bg'}


def _choice(raw, key, choices, default):
    value = str(raw.get(key, default)).strip().lower()
    if value not in choices:
        raise ValueError(f'Configuração de cor inválida: {key}={value}.')
    return value


def _number(raw, key, default, low, high):
    val = raw.get(key, default)
    if isinstance(val, bool):
        raise ValueError(f'Valor de cor inválido: {key}.')
    try:
        value = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Valor de cor inválido: {key}.') from exc
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{key} precisa estar entre {low} e {high}.')
    return round(value, 4)


def interpretation(raw, *, version: int = 2):
    """Normalize explicit input color interpretation fields."""
    raw = raw if isinstance(raw, dict) else {}
    spaces = INPUT_SPACES_V3 if version >= 3 else INPUT_SPACES
    return dict(
        input=_choice(raw, 'input', spaces, 'auto'),
        inputTransfer=_choice(raw, 'inputTransfer', TRANSFERS, 'auto'),
        inputRange=_choice(raw, 'inputRange', ('auto', 'limited', 'full'), 'auto'),
    )


def normalize_pipeline(raw):
    """Validate and normalize color management pipeline v2 (SDR) or v3 (HDR/wide gamut)."""
    if not isinstance(raw, dict):
        raise ValueError('Configuração de cor inválida.')
    raw_version = raw.get('version')
    if raw_version is None:
        ver = 3 if ('outputTransfer' in raw or 'gamutCompression' in raw) else 2
    elif not isinstance(raw_version, bool) and raw_version in (2, 3):
        ver = int(raw_version)
    else:
        raise ValueError('Versão de gerenciamento de cor não suportada.')

    algorithm = _choice(raw, 'toneMap', ALGORITHMS, 'hable')
    common = dict(
        enabled=bool(raw.get('enabled', False)),
        unknownPolicy=_choice(raw, 'unknownPolicy', ('reject', 'sdr709'), 'reject'),
        toneMap=algorithm,
        toneMapParam=_number(raw, 'toneMapParam', TONE_DEFAULTS[algorithm], .01, .99 if algorithm in ('reinhard', 'mobius') else 100),
        sourcePeakNits=_number(raw, 'sourcePeakNits', 1000, 100, 10000),
        targetNits=_number(raw, 'targetNits', 100, 50, 500),
    )

    if ver == 2:
        allowed = {'version', 'enabled', 'input', 'inputTransfer', 'inputRange', 'working', 'output',
                   'unknownPolicy', 'toneMap', 'toneMapParam', 'sourcePeakNits', 'targetNits', 'inputOverrides'}
        if set(raw) - allowed:
            raise ValueError('Opções de cor não suportadas: ' + ', '.join(sorted(set(raw) - allowed)))
        cfg = dict(
            version=2,
            **common,
            **interpretation(raw, version=2),
            working=_choice(raw, 'working', ('bt709',), 'bt709'),
            output=_choice(raw, 'output', ('bt709',), 'bt709'),
        )
        if cfg['sourcePeakNits'] < cfg['targetNits']:
            raise ValueError('O pico de entrada não pode ser menor que o branco de referência SDR neste modo.')
    else:
        allowed = {'version', 'enabled', 'input', 'inputTransfer', 'inputRange', 'working', 'output',
                   'outputTransfer', 'gamutCompression', 'unknownPolicy', 'toneMap', 'toneMapParam',
                   'sourcePeakNits', 'targetNits', 'inputOverrides'}
        if set(raw) - allowed:
            raise ValueError('Opções de cor não suportadas: ' + ', '.join(sorted(set(raw) - allowed)))
        working = _choice(raw, 'working', WORKING_SPACES_V3, 'bt709')
        output = _choice(raw, 'output', OUTPUT_SPACES_V3, 'bt709')
        default_trc = 'bt2020-10' if output == 'bt2020' else 'iec61966-2-1' if output == 'smpte432' else 'bt709'
        output_transfer = _choice(raw, 'outputTransfer', OUTPUT_TRANSFERS_V3, default_trc)
        gamut_comp = _choice(raw, 'gamutCompression', GAMUT_COMPRESSIONS, 'perceptual')
        if output_transfer in ('smpte2084', 'arib-std-b67', 'bt2020-10') and output != 'bt2020':
            raise ValueError('Transferência HDR/BT.2020 exige saída Rec.2020 (bt2020).')
        if output_transfer == 'bt709' and output != 'bt709':
            raise ValueError('Transferência Rec.709 exige saída Rec.709.')
        if output_transfer == 'iec61966-2-1' and output not in ('smpte432', 'bt709'):
            raise ValueError('Transferência sRGB/Display P3 exige saída Display P3 ou Rec.709.')
        if _GAMUT_RANK[working] < _GAMUT_RANK[output]:
            raise ValueError('O espaço de trabalho não pode ter gamut menor que a saída.')
        if output_transfer not in HDR_TRANSFERS and common['sourcePeakNits'] < common['targetNits']:
            raise ValueError('O pico de entrada não pode ser menor que o branco de referência SDR neste modo.')
        cfg = dict(
            version=3,
            **common,
            **interpretation(raw, version=3),
            working=working,
            output=output,
            outputTransfer=output_transfer,
            gamutCompression=gamut_comp,
        )

    overrides = raw.get('inputOverrides', {})
    if not isinstance(overrides, dict) or len(overrides) > 1000:
        raise ValueError('Interpretações de mídia inválidas.')
    cfg['inputOverrides'] = {str(k): interpretation(v, version=ver) for k, v in overrides.items() if isinstance(v, dict)}
    if len(cfg['inputOverrides']) != len(overrides):
        raise ValueError('Interpretação de mídia inválida.')
    return cfg


def color_info(stream):
    """Keep actual ffprobe fields; missing metadata stays missing."""
    result = {k: str(stream.get(k) or '') for k in ('color_primaries', 'color_transfer', 'color_space', 'color_range', 'pix_fmt')}
    result['dynamicHdr'] = [
        str(s.get('side_data_type', ''))
        for s in stream.get('side_data_list', [])
        if 'dovi' in str(s.get('side_data_type', '')).lower() or 'dolby' in str(s.get('side_data_type', '')).lower()
    ]
    return result


def read_color_info(suite, path):
    """Bounded owned probe cached by the actual source path/size/mtime."""
    from engines.media.process import run_media_process
    path = path.resolve()
    before = path.stat()
    key = (str(path), before.st_size, before.st_mtime_ns)
    cache = getattr(suite, '_color_stream_cache', None)
    if cache is None:
        cache = suite._color_stream_cache = {}
    if key in cache:
        return dict(cache[key])
    command = [
        suite.ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=color_primaries,color_transfer,color_space,color_range,pix_fmt:stream_side_data=side_data_type,dv_profile',
        '-of', 'json', str(path),
    ]
    result = run_media_process(command, timeout=15)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError('A mídia mudou durante a leitura de cor.')
    if result.returncode:
        raise ValueError('Não foi possível ler os metadados de cor da mídia.')
    streams = json.loads(result.stdout).get('streams', [])
    if not streams:
        raise ValueError('A mídia não contém um fluxo de vídeo para interpretar.')
    info = color_info(streams[0])
    if len(cache) >= 128:
        cache.pop(next(iter(cache)))
    cache[key] = info
    return dict(info)


def resolve_profile(info, cfg, asset_id=''):
    """Resolve effective source primaries/transfer/matrix/range or refuse incomplete/Dolby Vision."""
    if info.get('dynamicHdr'):
        raise ValueError('Dolby Vision exige preparação específica; não será tratado silenciosamente como HDR10.')
    ver = int((cfg or {}).get('version', 2))
    selected = {**interpretation(cfg, version=ver), **cfg.get('inputOverrides', {}).get(asset_id, {})}
    space = selected['input']
    primaries = info.get('color_primaries', '')
    matrix = info.get('color_space', '')
    if space != 'auto':
        primaries = space
        matrix = _SPACE_MATRIX[space]
    transfer = info.get('color_transfer', '') if selected['inputTransfer'] == 'auto' else selected['inputTransfer']
    range_name = (
        {'tv': 'limited', 'pc': 'full', 'limited': 'limited', 'full': 'full'}.get(info.get('color_range', ''), '')
        if selected['inputRange'] == 'auto' else selected['inputRange']
    )
    fallback = []
    allowed_primaries = ('bt709', 'bt2020', 'smpte432', 'smpte170m', 'bt470bg') if ver >= 3 else ('bt709', 'bt2020', 'smpte170m', 'bt470bg')
    allowed_matrices = ('bt709', 'bt2020nc', 'smpte170m', 'bt470bg', 'gbr', 'rgb')
    rgb = str(info.get('pix_fmt', '')).startswith(('rgb', 'bgr', 'gbr'))
    values = dict(primaries=primaries, matrix=matrix, transfer=transfer, range=range_name)
    defaults = dict(primaries='bt709', matrix='gbr' if rgb else 'bt709', transfer='bt709', range='full' if rgb else 'limited')
    choices = dict(primaries=allowed_primaries, matrix=allowed_matrices, transfer=TRANSFERS[1:], range=('limited', 'full'))
    for key in values:
        if values[key] not in choices[key]:
            if values[key] not in ('', 'unknown', 'unspecified', 'reserved'):
                raise ValueError(f'Interpretação de cor não suportada: {key}={values[key]}. Defina uma interpretação explícita correta.')
            if cfg['unknownPolicy'] != 'sdr709':
                raise ValueError(f'Metadados de cor ausentes ou não suportados ({key}). Defina a interpretação da mídia ou uma política explícita para SDR sem metadados.')
            values[key] = defaults[key]
            fallback.append(key)
    if fallback and (values['transfer'] in HDR_TRANSFERS or values['primaries'] in ('bt2020', 'smpte432')):
        raise ValueError('Metadados HDR/Rec.2020 incompletos exigem interpretação explícita; a política de fallback SDR Rec.709 não se aplica.')
    if rgb:
        values['matrix'] = 'gbr'
        values['range'] = 'full'
    values.update(fallbackFields=fallback, overridden=space != 'auto' or selected['inputTransfer'] != 'auto' or selected['inputRange'] != 'auto')
    return values


def _working_target(cfg: Dict[str, Any] | None) -> tuple[str, str, str]:
    """Return (primaries, transfer, matrix) for the compositor working space."""
    if not cfg or int(cfg.get('version', 2)) < 3:
        return ('bt709', 'bt709', 'bt709')
    prim = cfg['working']
    out_trc = cfg.get('outputTransfer', 'bt709')
    if out_trc in HDR_TRANSFERS:
        trc = out_trc
    else:
        trc = {'bt2020': 'bt2020-10', 'smpte432': 'iec61966-2-1'}.get(prim, 'bt709')
    return (prim, trc, _SPACE_MATRIX[prim])


def is_high_bit_depth(cfg: Dict[str, Any] | None) -> bool:
    """True when v3 pipeline operates in 10-bit working/output precision."""
    if not cfg or int(cfg.get('version', 2)) < 3 or not cfg.get('enabled'):
        return False
    return (
        cfg.get('working') != 'bt709'
        or cfg.get('output') != 'bt709'
        or cfg.get('outputTransfer', 'bt709') != 'bt709'
    )


def source_filters(profile, cfg, *, alpha=False):
    """Build per-source zscale/tonemap filter chain into the working color space."""
    hdr = profile['transfer'] in HDR_TRANSFERS
    if int(cfg.get('version', 2)) < 3:
        identity = profile['primaries'] == 'bt709' and profile['transfer'] in ('bt709', 'smpte170m') and profile['matrix'] in ('bt709', 'gbr', 'rgb')
        if hdr and cfg['toneMap'] == 'none':
            raise ValueError('HDR → SDR exige tone mapping explícito; nenhuma conversão foi feita.')
        if alpha and not identity:
            raise ValueError('Esta conversão de cor com alfa exige preparação da mídia; o alfa não será descartado silenciosamente.')
        if identity:
            if profile['range'] == 'full' and profile['matrix'] not in ('gbr', 'rgb'):
                if alpha:
                    raise ValueError('Normalização YUV de faixa completa com alfa ainda não é suportada; prepare a mídia sem perder o alfa.')
                return [
                    'zscale=primariesin=bt709:matrixin=bt709:transferin=bt709:rangein=full:primaries=bt709:matrix=bt709:transfer=bt709:range=limited',
                    'format=yuv444p16le',
                    'setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709',
                ]
            return [f"setparams=range={profile['range']}:color_primaries=bt709:color_trc=bt709:colorspace=bt709"]
        head = (
            f"zscale=primariesin={profile['primaries']}:matrixin={profile['matrix']}:transferin={profile['transfer']}"
            f":rangein={profile['range']}:primaries=bt709:transfer=linear:npl={cfg['targetNits']:g}"
        )
        filters = [head, 'format=gbrpf32le']
        if hdr:
            filters.append(f"tonemap=tonemap={cfg['toneMap']}:param={cfg['toneMapParam']:g}:desat=0:peak={cfg['sourcePeakNits'] / cfg['targetNits']:g}")
        filters.extend([
            'zscale=primaries=bt709:transfer=bt709:matrix=bt709:range=limited:dither=error_diffusion',
            'format=yuv444p16le',
        ])
        if hdr:
            filters.extend([
                'limiter=min=4096:max=60160:planes=1',
                'limiter=min=4096:max=61440:planes=6',
                'sidedata=delete:type=MASTERING_DISPLAY_METADATA',
                'sidedata=delete:type=CONTENT_LIGHT_LEVEL',
            ])
        filters.append('setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709')
        return filters

    target_prim, target_trc, target_mat = _working_target(cfg)
    dst_hdr = target_trc in HDR_TRANSFERS
    if hdr and not dst_hdr and cfg['toneMap'] == 'none':
        raise ValueError('HDR → SDR exige tone mapping explícito; nenhuma conversão foi feita.')

    identity = (
        profile['primaries'] == target_prim
        and (profile['transfer'] == target_trc or (target_trc == 'bt709' and profile['transfer'] == 'smpte170m'))
        and profile['matrix'] in (target_mat, 'gbr', 'rgb')
    )
    if identity:
        if profile['range'] == 'full' and profile['matrix'] not in ('gbr', 'rgb'):
            return [
                f"zscale=primariesin={target_prim}:matrixin={target_mat}:transferin={target_trc}:rangein=full"
                f":primaries={target_prim}:matrix={target_mat}:transfer={target_trc}:range=limited",
                'format=yuv444p16le',
                f"setparams=range=limited:color_primaries={target_prim}:color_trc={target_trc}:colorspace={target_mat}",
            ]
        return [f"setparams=range={profile['range']}:color_primaries={target_prim}:color_trc={target_trc}:colorspace={target_mat}"]

    head = (
        f"zscale=primariesin={profile['primaries']}:matrixin={profile['matrix']}:transferin={profile['transfer']}"
        f":rangein={profile['range']}:primaries={target_prim}:transfer=linear:npl={cfg['targetNits']:g}"
    )
    filters = [head, 'format=gbrpf32le']
    if hdr and not dst_hdr:
        desat = 2 if cfg.get('gamutCompression', 'perceptual') == 'perceptual' else 0
        filters.append(f"tonemap=tonemap={cfg['toneMap']}:param={cfg['toneMapParam']:g}:desat={desat}:peak={cfg['sourcePeakNits'] / cfg['targetNits']:g}")
    elif not hdr and not dst_hdr and cfg.get('gamutCompression') == 'perceptual' and _GAMUT_RANK.get(profile['primaries'], 1) > _GAMUT_RANK.get(target_prim, 1):
        # Soft gamut compression in linear light preserves neutral gray/white and tames out-of-gamut colors.
        filters.append('tonemap=tonemap=clip:desat=1:peak=1')
    out_npl = f":npl={cfg['targetNits']:g}" if dst_hdr else ''
    filters.extend([
        f"zscale=primaries={target_prim}:transfer={target_trc}:matrix={target_mat}:range=limited{out_npl}:dither=error_diffusion",
        'format=yuv444p16le',
    ])
    if hdr and not dst_hdr:
        filters.extend([
            'limiter=min=4096:max=60160:planes=1',
            'limiter=min=4096:max=61440:planes=6',
            'sidedata=delete:type=MASTERING_DISPLAY_METADATA',
            'sidedata=delete:type=CONTENT_LIGHT_LEVEL',
        ])
    filters.append(f"setparams=range=limited:color_primaries={target_prim}:color_trc={target_trc}:colorspace={target_mat}")
    return filters


def apply_source_color_graph(
    filters: List[str],
    input_label: str,
    chain: List[str],
    out_label: str,
    prefix: str,
    *,
    alpha: bool = False,
    high_bit_depth: bool = False,
    source_rgb: bool = False,
) -> str:
    """Apply per-source color chain, preserving alpha cleanly without zimg premultiplication."""
    if not chain:
        return input_label
    if not alpha:
        filters.append(f"[{input_label}]{','.join(chain)}[{out_label}]")
        return out_label
    rgb_in, a_in = f'{prefix}rgb_in', f'{prefix}a_in'
    rgb_out, a_out = f'{prefix}rgb_out', f'{prefix}a_out'
    # Keep alpha explicitly ahead of split=2 so format=strip_fmt on branch 0 never strips alpha before alphaextract.
    pre_fmt = 'gbrap16le' if source_rgb else 'yuva444p16le'
    strip_fmt = 'gbrp16le' if source_rgb else 'yuv444p16le'
    color_out_fmt = 'yuv444p10le' if high_bit_depth else 'rgba'
    gray_fmt = 'gray10le' if high_bit_depth else 'gray'
    merged_fmt = 'yuva444p10le' if high_bit_depth else 'rgba'
    filters.append(f"[{input_label}]format={pre_fmt},split=2[{rgb_in}][{a_in}]")
    filters.append(f"[{rgb_in}]format={strip_fmt},{','.join(chain)},format={color_out_fmt}[{rgb_out}]")
    filters.append(f"[{a_in}]alphaextract,format={gray_fmt}[{a_out}]")
    filters.append(f"[{rgb_out}][{a_out}]alphamerge,format={merged_fmt}[{out_label}]")
    return out_label


def output_color_spec(cfg: Dict[str, Any] | None) -> Dict[str, Any]:
    """Return output conversion filter, bit depth, pixel format, codec, tags and SEI params."""
    default_filter = (
        'scale=iw:ih:in_color_matrix=auto:out_color_matrix=bt709:out_range=tv,'
        'format=yuv420p,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709'
    )
    if not cfg or int(cfg.get('version', 2)) < 3:
        return dict(
            bitDepth=8,
            pixFmt='yuv420p',
            primaries='bt709',
            transfer='bt709',
            matrix='bt709',
            filter=default_filter,
            codec='libx264',
            nvencCodec='h264_nvenc',
            colorFlags=['-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv'],
            x265Params='',
        )
    work_prim, work_trc, work_mat = _working_target(cfg)
    out_prim = cfg['output']
    out_trc = cfg['outputTransfer']
    out_mat = _SPACE_MATRIX[out_prim]
    ten_bit = out_prim != 'bt709' or out_trc != 'bt709'
    pix_fmt = 'yuv420p10le' if ten_bit else 'yuv420p'
    scale_mat = 'bt2020' if out_mat == 'bt2020nc' else 'bt709'

    if (work_prim, work_trc) == (out_prim, out_trc):
        in_mat = scale_mat if ten_bit else 'auto'
        filt = (
            f"scale=iw:ih:in_color_matrix={in_mat}:out_color_matrix={scale_mat}:out_range=tv,"
            f"format={pix_fmt},"
            f"setparams=range=limited:color_primaries={out_prim}:color_trc={out_trc}:colorspace={out_mat}"
        )
    else:
        parts = [
            f"zscale=primariesin={work_prim}:matrixin={work_mat}:transferin={work_trc}:rangein=limited"
            f":primaries={out_prim}:transfer=linear:npl={cfg['targetNits']:g}",
            'format=gbrpf32le',
        ]
        if cfg.get('gamutCompression') == 'perceptual' and _GAMUT_RANK.get(work_prim, 1) > _GAMUT_RANK.get(out_prim, 1):
            parts.append('tonemap=tonemap=clip:desat=1:peak=1')
        parts.extend([
            f"zscale=primaries={out_prim}:transfer={out_trc}:matrix={out_mat}:range=limited:dither=error_diffusion",
            f"format={pix_fmt}",
            f"setparams=range=limited:color_primaries={out_prim}:color_trc={out_trc}:colorspace={out_mat}",
        ])
        filt = ','.join(parts)

    x265_params = ''
    if ten_bit:
        base = f"repeat-headers=1:colorprim={out_prim}:transfer={out_trc}:colormatrix={out_mat}"
        if out_trc == 'smpte2084':
            peak = max(100, int(round(float(cfg.get('sourcePeakNits') or 1000))))
            fall = max(50, min(peak, int(round(peak * 0.4))))
            x265_params = (
                f"hdr10=1:{base}:master-display=G(13250,34500)B(7500,3000)R(34000,16000)"
                f"WP(15635,16450)L({peak * 10000},50):max-cll={peak},{fall}"
            )
        else:
            x265_params = base

    return dict(
        bitDepth=10 if ten_bit else 8,
        pixFmt=pix_fmt,
        primaries=out_prim,
        transfer=out_trc,
        matrix=out_mat,
        filter=filt,
        codec='libx265' if ten_bit else 'libx264',
        nvencCodec='hevc_nvenc' if ten_bit else 'h264_nvenc',
        colorFlags=['-color_primaries', out_prim, '-color_trc', out_trc, '-colorspace', out_mat, '-color_range', 'tv'],
        x265Params=x265_params,
    )


def effective_pipeline(grade):
    """Return active color management pipeline (v2 or v3), migrating legacy hdr_to_sdr."""
    raw = (grade or {}).get('colorManagement') or {}
    if raw.get('version') in (2, 3):
        cfg = normalize_pipeline(raw)
        return cfg if cfg['enabled'] else None
    if not raw and (grade or {}).get('toneMap') == 'hdr_to_sdr':
        return normalize_pipeline(dict(version=2, enabled=True))
    return None
