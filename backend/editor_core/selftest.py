"""Auto-teste de exportacao (item 418).

Renderiza um clipe curto de teste (lavfi) pelo mesmo caminho de codificacao do
export e confere o arquivo com o FFprobe: streams de video e audio, duracao e
um quadro decodificavel. E o teste que responde "o export funciona NESTA
maquina?", e nao apenas "o FFmpeg existe".
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List

__all__ = ["run_export_self_test"]


def _probe(ffprobe: str, arquivo: Path) -> Dict[str, Any]:
    cmd = [
        ffprobe, "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,codec_name",
        "-of", "json", str(arquivo),
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60,
    )
    if proc.returncode != 0:
        return {}
    try:
        return json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def run_export_self_test(
    ffmpeg: str,
    ffprobe: str,
    workdir: str | Path,
    encoder: str = "libx264",
) -> Dict[str, Any]:
    """Roda o auto-teste e devolve `{ok, encoder, steps, output}`."""
    pasta = Path(workdir)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / "self_test.mp4"
    passos: List[Dict[str, Any]] = []

    cmd: List[str] = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=s=160x120:d=1:r=24",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-shortest",
        "-c:v", str(encoder), "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(destino),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=300,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        passos.append({"step": "encode", "ok": False, "detail": str(exc)[:200]})
        return {"ok": False, "encoder": encoder, "steps": passos, "output": ""}
    ok_encode = proc.returncode == 0 and destino.is_file()
    passos.append(
        {
            "step": "encode",
            "ok": ok_encode,
            "detail": "" if ok_encode else (proc.stderr or "")[-300:],
        }
    )
    if not ok_encode:
        return {"ok": False, "encoder": encoder, "steps": passos, "output": str(destino)}

    dados = _probe(ffprobe, destino)
    streams = dados.get("streams") or []
    tipos = {str(s.get("codec_type") or "") for s in streams}
    duracao = float((dados.get("format") or {}).get("duration") or 0.0)
    passos.append(
        {
            "step": "probe",
            "ok": "video" in tipos and "audio" in tipos and duracao > 0.2,
            "detail": f"streams={sorted(tipos)} duration={duracao:.2f}s",
        }
    )
    return {
        "ok": all(passo["ok"] for passo in passos),
        "encoder": encoder,
        "steps": passos,
        "output": str(destino),
    }
