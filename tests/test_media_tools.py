"""Itens 252/253/255/256/257: copiar e transcodificar midia (FFmpeg real)."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for caminho in (REPO_ROOT, REPO_ROOT / "backend"):
    if str(caminho) not in sys.path:
        sys.path.insert(0, str(caminho))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_suite import (  # noqa: E402
    BatchAssets,
    CopyAsset,
    ImageSequenceImport,
    ProjectCreate,
    TranscodeSpec,
)

pytestmark = pytest.mark.ffmpeg

FFMPEG = shutil.which("ffmpeg")


@pytest.fixture()
def suite(tmp_path):
    s = create_suite(tmp_path / "editor_suite")
    yield s
    shutdown_suite(s)


def _rev(suite, pid):
    return int(suite.get_project(pid).get("revision") or 0)


def _projeto_com_video(suite, tmp_path):
    pid = suite.create_project(ProjectCreate(name="MEDIA"))["projectId"]
    arquivo = tmp_path / "base.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=160x120:rate=24:duration=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(arquivo),
        ],
        check=True, timeout=120,
    )
    upload = SimpleNamespace(
        filename="base.mp4", content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    asset = suite.add_upload(pid, upload)
    return pid, asset["assetId"]


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_copia_o_arquivo_do_asset(suite, tmp_path):
    pid, asset_id = _projeto_com_video(suite, tmp_path)
    original = next(
        a for a in suite.get_project(pid)["assets"] if a["assetId"] == asset_id
    )
    info = suite.copy_asset(pid, asset_id, CopyAsset(expectedRevision=_rev(suite, pid)))
    copia = info["asset"]
    assert copia["assetId"] != asset_id
    assert "(copia)" in copia["name"]
    caminho = suite.projects_root / pid / copia["relativePath"]
    assert caminho.is_file()
    assert caminho.stat().st_size == int(original["size"])


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_importa_sequencia_de_imagens(suite, tmp_path):
    """Item 258: 5 PNGs a 10 fps viram um video de ~0,5 s."""
    pasta = tmp_path / "seq"
    pasta.mkdir()
    for indice in range(1, 6):
        subprocess.run(
            [
                FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=red:s=64x48", "-frames:v", "1",
                str(pasta / f"img_{indice:04d}.png"),
            ],
            check=True, timeout=60,
        )
    pid = suite.create_project(ProjectCreate(name="SEQIMG"))["projectId"]
    info = suite.import_image_sequence(
        pid,
        ImageSequenceImport(
            expectedRevision=_rev(suite, pid),
            folder=str(pasta),
            pattern="img_%04d.png",
            fps=10.0,
        ),
    )
    asset = info["asset"]
    assert asset["kind"] == "video"
    assert asset["fps"] == pytest.approx(10.0, abs=0.1)
    assert asset["frames"] == 5
    assert asset["duration"] == pytest.approx(0.5, abs=0.1)


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_batch_copia_varios_assets(suite, tmp_path):
    """Item 383: a mesma operacao em varios assets, sem parar nos que falham."""
    pid, _asset_id = _projeto_com_video(suite, tmp_path)
    # Sobe o mesmo arquivo de novo para ter dois assets.
    arquivo = tmp_path / "base.mp4"
    upload = SimpleNamespace(
        filename="base.mp4", content_type="video/mp4",
        file=io.BytesIO(arquivo.read_bytes()),
    )
    segundo = suite.add_upload(pid, upload)["assetId"]
    ids = [a["assetId"] for a in suite.get_project(pid)["assets"]]
    info = suite.batch_assets(
        pid, BatchAssets(assetIds=ids, operation="copy")
    )
    assert info["count"] == len(ids)
    assert info["errors"] == []
    assert segundo in {r["assetId"] for r in info["results"]}


def test_filtro_tvbox_converte_hdr_para_sdr_bt709(suite):
    graph = suite._tvbox_filter_graph(
        {
            "color_transfer": "smpte2084",
            "color_primaries": "bt2020",
            "color_space": "bt2020nc",
        }
    )
    assert "tonemap=hable" in graph
    assert "scale=854:480" in graph
    assert "color_primaries=bt709:color_trc=bt709:colorspace=bt709" in graph
    assert "sidedata=mode=delete:type=MASTERING_DISPLAY_METADATA" in graph
    assert "sidedata=mode=delete:type=CONTENT_LIGHT_LEVEL" in graph


def test_filtro_tvbox_converte_gamut_bt2020_sdr_sem_tonemap_hdr(suite):
    graph = suite._tvbox_filter_graph(
        {
            "color_transfer": "bt709",
            "color_primaries": "bt2020",
            "color_space": "bt2020nc",
        }
    )
    assert "tonemap=hable" not in graph
    assert "smpte2084" not in graph
    assert "zscale=transfer=bt709:primaries=bt709:matrix=bt709" in graph


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
def test_fila_tvbox_processa_um_por_vez_valida_saidas_e_preserva_fontes(suite, tmp_path):
    """A fila entrega MP4s 480p verificados sem tocar nos dois assets de origem."""
    pid = suite.create_project(ProjectCreate(name="TVBOX"))["projectId"]
    origem = tmp_path / "capítulo.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=1:size=320x240:rate=12",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
            "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0",
            "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-metadata:s:a:0", "language=por",
            "-metadata:s:a:1", "language=eng", str(origem),
        ],
        check=True,
        timeout=60,
    )
    first = suite.add_local_file(pid, origem)
    second = suite.add_local_file(pid, origem)
    source_paths = [suite.asset_path(pid, asset["assetId"])[0] for asset in (first, second)]
    source_stats = [(path.stat().st_size, path.stat().st_mtime_ns) for path in source_paths]
    output_dir = tmp_path / "tvbox-output"
    output_dir.mkdir()
    sentinel = output_dir / "capítulo-854x480.mp4"
    sentinel.write_bytes(b"preservar arquivo anterior")

    queued = suite.start_tvbox_conversion_queue(
        pid, [first["assetId"], second["assetId"]], str(output_dir)
    )
    deadline = time.monotonic() + 90
    job = suite.get_job(queued["jobId"])
    while job["status"] not in {"completed", "failed", "canceled", "interrupted"}:
        if time.monotonic() >= deadline:
            suite.cancel_job(queued["jobId"])
            pytest.fail("Fila TV Box não terminou em 90 segundos")
        time.sleep(0.1)
        job = suite.get_job(queued["jobId"])

    assert job["status"] == "completed", job.get("error")
    assert job["completedItems"] == 2
    outputs = job["conversionOutputs"]
    assert len(outputs) == 2
    assert len({item["path"] for item in outputs}) == 2
    assert sentinel.read_bytes() == b"preservar arquivo anterior"
    assert all(item["verified"] for item in outputs)
    for item in outputs:
        result = subprocess.run(
            [
                suite.ffprobe, "-v", "error", "-show_streams", "-show_format",
                "-of", "json", item["path"],
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        info = json.loads(result.stdout)
        video = next(stream for stream in info["streams"] if stream["codec_type"] == "video")
        audio = [stream for stream in info["streams"] if stream["codec_type"] == "audio"]
        assert (video["codec_name"], video["width"], video["height"], video["pix_fmt"]) == (
            "h264", 854, 480, "yuv420p"
        )
        assert video["profile"] in {"Baseline", "Constrained Baseline"}
        assert float(video["avg_frame_rate"].split("/")[0]) <= 30.001
        assert [stream["tags"]["language"] for stream in audio] == ["por", "eng"]
        assert all(
            (stream["codec_name"], stream["profile"], stream["sample_rate"], stream["channels"])
            == ("aac", "LC", "48000", 2)
            for stream in audio
        )
    assert [(path.stat().st_size, path.stat().st_mtime_ns) for path in source_paths] == source_stats


@pytest.mark.skipif(not FFMPEG, reason="FFmpeg ausente")
@pytest.mark.parametrize("codec,esperado", [("h265", "hevc"), ("prores", "prores")])
def test_transcodifica_para_outro_codec(suite, tmp_path, codec, esperado):
    pid, asset_id = _projeto_com_video(suite, tmp_path)
    info = suite.transcode_asset(
        pid, asset_id, TranscodeSpec(expectedRevision=_rev(suite, pid), codec=codec)
    )
    assert info["asset"]["videoCodec"] == esperado
    caminho = suite.projects_root / pid / info["asset"]["relativePath"]
    assert caminho.is_file() and caminho.stat().st_size > 0
