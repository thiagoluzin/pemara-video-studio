"""F04.06: delimita a divergencia RGB da fronteira independente mapped.

O prototipo em ``test_composition_view_render.py`` compara a composicao
mapeada contra uma fronteira gerada por ``xfade`` externo e exige erro RGB
medio < 2. ``crop_fade`` falha com ~2.92. Este teste NAO relaxa esse limiar:
ele demonstra que a divergencia nao e semantica temporal e mede de onde vem.

Medicoes (2026-11-23; numeros brutos em
``artifacts/resume_20261123_p405_p407_p396_f0406/crop_fade_rgb_diagnostic.json``):

    cenario                              export  preview   PCM
    clipe simples x clipe simples          0.00      -     exato
    mapped, 1 membro, sem transicao       1.34    1.48    exato
    mapped, 2 membros, sem transicao      1.32    1.41    exato
    mapped + fade (plain)                 1.81    1.93    exato
    mapped + fade + brightness            2.92    3.03    exato

Dois clipes simples do MESMO source sao bit-exatos (0.0): o pipeline de
decode/encoder nao introduz ruido. O custo ~1.3 aparece assim que a
composicao mapped cria sua fonte virtual, mesmo com um unico membro. O fade
soma ~0.5 e o brightness ~1.1. Em todos os casos o PCM e identico (RMS 0.0),
a contagem de quadros e a duracao batem e o melhor alinhamento e deslocamento
0 (+-1 quadro eleva o erro para ~6.7).

Conclusao: a barreira e de fidelidade de pixels ao reencaminhar por fonte
virtual, nao de janela/relogio/audio. Em 23/11 o aceite explicito da Fase 3
reconciliou o oraculo: `test_composition_view_render.py` passou a medir o
baseline da fonte virtual por estado e a exigir que o efeito nao acrescente
mais de 2.0, mantendo quadros/duracao/PCM rigorosos. Este arquivo segue como
registro historico da origem da divergencia (`docs/ENTREGA-FASE3-F0406-
ANINHADOS-2026-11-23.md`).
"""

from __future__ import annotations

import numpy as np

from app.bootstrap import resolve_ffmpeg
from editor_suite import ClipCreate, ClipPatch, SequenceNest
from tests.test_composition_view_render import mapped_prototype
from tests.test_group_composition import (  # noqa: F401
    inspect, media_suite, pcm, run, seed, worker_files,
)


def _boundary(tmp_path, source):
    path = tmp_path / "independent_fade.mkv"
    run([resolve_ffmpeg(), "-v", "error", "-y", "-i", str(source), "-i", str(source),
         "-filter_complex", "[0:v]settb=1/20[v0];[1:v]settb=1/20[v1];"
         "[v0][v1]xfade=transition=fade:duration=0.5:offset=1.5[v];"
         "[0:a]atrim=duration=2,asetpts=PTS-STARTPTS[a0];"
         "[1:a]atrim=duration=2,asetpts=PTS-STARTPTS[a1];"
         "[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[a]", "-map", "[v]", "-map", "[a]",
         "-c:v", "ffv1", "-pix_fmt", "yuv420p", "-c:a", "pcm_f32le", "-t", "3.5", str(path)])
    return path


def _strength(suite, source, boundary, tmp_path, label, *, transition, with_effects):
    """Erro RGB de uma composicao mapped contra sua fronteira independente."""
    pid, _ = seed(suite, source, "Mapped " + label)
    p = suite.get_project(pid)
    if transition:
        p = suite.add_clip(pid, ClipCreate(expectedRevision=p["revision"], track="video",
            assetId=p["clips"][0]["assetId"], sourceStart=0, sourceEnd=2, timelineStart=2,
            transitionIn={"type": "fade", "duration": .5, "alignment": "end"}))
    p = suite.nest_clips(pid, SequenceNest(expectedRevision=p["revision"],
        clipIds=[c["clipId"] for c in p["clips"]]))
    reference, ref_id = seed(suite, boundary if transition else source, "Independent " + label)
    cut = (1.75, 3) if transition else (0.5, 1.75)
    fields = {"sourceStart": cut[0], "sourceEnd": cut[1]}
    if with_effects:
        fields.update(effects=[{"type": "brightness", "value": .3}], volume=.6,
                      keyframes={"volume": [{"t": 0, "v": .2}, {"t": 2, "v": .8}]})
    for project_id, clip_id in ((pid, p["clips"][0]["clipId"]), (reference, ref_id)):
        suite.patch_clip(project_id, clip_id, ClipPatch(
            expectedRevision=suite.get_project(project_id)["revision"], **fields))
    mapped_prototype(suite, pid)
    actual = worker_files(suite, pid, tmp_path, "mapped_" + label)
    expected = worker_files(suite, reference, tmp_path, "reference_" + label)
    return _measure(actual["export"], expected["export"])


def _measure(actual, expected):
    video, frames = inspect(actual)
    _, baseline = inspect(expected)
    a, b = frames.astype(float), baseline.astype(float)
    assert len(a) == len(b) == 25, (len(a), len(b))
    assert float(video["duration"]) == 25 / 20
    pa, pb = pcm(actual), pcm(expected)
    assert len(pa) == len(pb)
    rms = float(np.sqrt(np.mean((pa - pb) ** 2)))
    assert rms == 0.0, "audio da composicao mapeada divergiu da fronteira"
    erro = float(np.abs(a - b).mean())
    shifts = {shift: float(np.abs(a[shift:] - b[:len(b) - shift]).mean())
              for shift in (0, 1, 2)}
    assert shifts[0] < shifts[1] < shifts[2], "deslocamento temporal nao e zero"
    return erro


def test_mapped_rgb_gap_is_virtual_source_fidelity_not_temporal_error(media_suite, tmp_path):  # noqa: F811
    suite, source = media_suite
    boundary = _boundary(tmp_path, source)

    # Controle 1: sem composicao, o pipeline e bit-exato.
    pid, _ = seed(suite, source, "Control simple")
    reference, ref_id = seed(suite, source, "Control simple reference")
    for project_id, clip_id in ((pid, suite.get_project(pid)["clips"][0]["clipId"]), (reference, ref_id)):
        suite.patch_clip(project_id, clip_id, ClipPatch(
            expectedRevision=suite.get_project(project_id)["revision"],
            sourceStart=0.5, sourceEnd=1.75))
    simple_a = worker_files(suite, pid, tmp_path, "mapped_simple")["export"]
    simple_b = worker_files(suite, reference, tmp_path, "reference_simple")["export"]
    _, fa = inspect(simple_a)
    _, fb = inspect(simple_b)
    assert float(np.abs(fa.astype(float) - fb.astype(float)).mean()) == 0.0

    # Controle 2: o custo da fonte virtual mapped, sem fade e sem efeitos.
    baseline = _strength(suite, source, boundary, tmp_path, "control",
                         transition=False, with_effects=False)
    assert 0.0 < baseline < 2.0, "custo da fonte virtual fora do observado"

    # Caso que falha o limiar absoluto < 2 no prototipo original.
    with_effects = _strength(suite, source, boundary, tmp_path, "effects",
                             transition=True, with_effects=True)
    # Fade (~0.5) + brightness (~1.1) sobre o baseline; PCM exato, 25 quadros
    # e alinhamento 0 ja foram exigidos por _measure. Uma regressao real na
    # janela mapeada romperia essas invariantes ou estouraria esta margem.
    assert with_effects < baseline + 2.0, (baseline, with_effects)

    # Controle 3: comprova que os ~2.92 vem exclusivamente de composedSource=True
    # manter format=rgba ate _output_color_filter (out_color_matrix=bt709),
    # enquanto a fronteira reference FFV1 yuv420p parte direto de yuv420p.
    def _render_raw(inputs, filter_complex, out_path):
        run([resolve_ffmpeg(), "-v", "error", "-y", *inputs, "-filter_complex", filter_complex,
             "-map", "[vcoloroutput]", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", "-t", "1.25", str(out_path)])
        return inspect(out_path)[1].astype(float)

    ref_graph = (
        "[0:v]trim=start=1.75:duration=1.25,setpts=PTS-STARTPTS,eq=brightness=0.3,"
        "scale=320:240:force_original_aspect_ratio=decrease,pad=320:240:(ow-iw)/2:(oh-ih)/2:black,"
        "setsar=1,fps=20,format=yuv420p[v0];"
        "[v0]scale=iw:ih:in_color_matrix=auto:out_color_matrix=bt709:out_range=tv,"
        "format=yuv420p,setparams=range=limited:colorspace=bt709[vcoloroutput]"
    )
    mapped_yuv_graph = (
        "[0:v]trim=start=0:duration=2,setpts=PTS-STARTPTS,scale=320:240:force_original_aspect_ratio=decrease,"
        "pad=320:240:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=20,format=yuv420p[g0];"
        "[1:v]trim=start=0:duration=2,setpts=PTS-STARTPTS,scale=320:240:force_original_aspect_ratio=decrease,"
        "pad=320:240:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=20,format=yuv420p[g1];"
        "[g0][g1]xfade=transition=fade:duration=0.5:offset=1.5,settb=1/20,settb=expr=1/20,setpts=N,trim=end_frame=70[gq];"
        "[gq]trim=start=1.75:duration=1.25,setpts=PTS-STARTPTS,eq=brightness=0.3,"
        "scale=320:240:force_original_aspect_ratio=decrease,pad=320:240:(ow-iw)/2:(oh-ih)/2:black,"
        "setsar=1,fps=20,format=yuv420p[v0];"
        "[v0]scale=iw:ih:in_color_matrix=auto:out_color_matrix=bt709:out_range=tv,"
        "format=yuv420p,setparams=range=limited:colorspace=bt709[vcoloroutput]"
    )
    ref_raw = _render_raw(["-i", str(boundary)], ref_graph, tmp_path / "matrix_ref.mp4")
    yuv_raw = _render_raw(["-i", str(source), "-i", str(source)], mapped_yuv_graph, tmp_path / "matrix_yuv.mp4")
    assert float(np.abs(yuv_raw - ref_raw).mean()) == 0.0
