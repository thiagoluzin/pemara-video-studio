"""Verificacao ponta a ponta da Onda 5 (resolucao/FPS/formato/destino).

Cria um projeto de teste com um clipe 720p, exporta em QHD/60fps/MKV com
upscale para uma pasta escolhida e confere o resultado com o ffprobe.
Nada disso toca nos projetos do usuario: o destino e um diretorio temporario.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import os as _os
PORTA = _os.environ.get("PEMARA_PORT", "8033")
BASE = f"http://127.0.0.1:{PORTA}/api/editor"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, payload=None):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with OPENER.open(request, timeout=120) as response:
        text = response.read().decode("utf-8")
        return json.loads(text) if text else {}


def upload(project_id, path):
    boundary = "----pemara" + str(int(time.time()))
    body = bytearray()
    body += f"--{boundary}\r\n".encode()
    body += (
        f'Content-Disposition: form-data; name="files"; '
        f'filename="{path.name}"\r\n'
    ).encode()
    body += b"Content-Type: video/mp4\r\n\r\n"
    body += path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(
        f"{BASE}/projects/{project_id}/assets",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with OPENER.open(request, timeout=300) as response:
        return json.loads(response.read().decode("utf-8"))


def probe(path):
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height,r_frame_rate,codec_name",
            "-show_entries", "format=format_name,duration",
            "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout)


def revision(project_id):
    return call("GET", f"/projects/{project_id}")["project"]["revision"]


def main():
    work = Path(tempfile.mkdtemp(prefix="pemara-export-"))
    source = work / "fonte720.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            "-pix_fmt", "yuv420p", str(source),
        ],
        check=True,
    )
    info = probe(source)
    stream = info["streams"][0]
    print(f"[fonte] {stream['width']}x{stream['height']} @ {stream['r_frame_rate']}")

    project = call("POST", "/projects", {
        "name": "Teste Onda 5",
        "width": 1920,
        "height": 1080,
        "fps": 30,
    })["project"]
    pid = project["projectId"]
    print(f"[projeto] {pid}")

    assets = upload(pid, source)["assets"]
    asset_id = assets[0]["assetId"]
    print(f"[asset] {asset_id} ({assets[0]['name']})")

    project = call("POST", f"/projects/{pid}/clips", {
        "expectedRevision": revision(pid),
        "track": "video",
        "assetId": asset_id,
        "duration": 4.0,
    })["project"]
    print(f"[clipes] {len(project['clips'])}")

    destination = work / "saida"
    destination.mkdir()
    scenarios = [
        {
            "nome": "QHD 60fps MKV upscale (pasta escolhida)",
            "pedido": {
                "resolution": "qhd", "fps": 60, "container": "mkv",
                "upscale": True, "outputDir": str(destination),
            },
            "checks": {
                "2560x1440": lambda s: s["width"] == 2560 and s["height"] == 1440,
                "60 fps": lambda s: s["r_frame_rate"].startswith("60"),
                "matroska": lambda s: "matroska" in s["_format"],
                "extensao .mkv": lambda s: s["_path"].suffix == ".mkv",
                "pasta escolhida": lambda s: s["_path"].parent == destination,
            },
        },
        {
            "nome": "4K MOV (herda 30fps do projeto, pasta do projeto)",
            "pedido": {"resolution": "4k", "container": "mov", "upscale": True},
            "checks": {
                "3840x2160": lambda s: s["width"] == 3840 and s["height"] == 2160,
                "30 fps": lambda s: s["r_frame_rate"].startswith("30"),
                "mov": lambda s: "mov" in s["_format"],
                "extensao .mov": lambda s: s["_path"].suffix == ".mov",
            },
        },
        {
            "nome": "1080p 120fps MP4 (pasta escolhida)",
            "pedido": {
                "resolution": "1080p", "fps": 120, "container": "mp4",
                "outputDir": str(destination),
            },
            "checks": {
                "1920x1080": lambda s: s["width"] == 1920 and s["height"] == 1080,
                "120 fps": lambda s: s["r_frame_rate"].startswith("120"),
                "mp4": lambda s: "mp4" in s["_format"],
                "extensao .mp4": lambda s: s["_path"].suffix == ".mp4",
            },
        },
    ]

    failures = 0
    for scenario in scenarios:
        print(f"\n=== {scenario['nome']} ===")
        job = call("POST", f"/projects/{pid}/renders", {
            "expectedRevision": revision(pid),
            "profile": "quality",
            "encoder": "cpu",
            **scenario["pedido"],
        })["job"]
        deadline = time.time() + 600
        while time.time() < deadline:
            current = call("GET", f"/jobs/{job['jobId']}")["job"]
            if current["status"] in {"completed", "failed", "canceled"}:
                break
            time.sleep(1.5)
        print(f"[job] {current['status']} - {current.get('message')}")
        if current["status"] != "completed":
            print(json.dumps(current.get("error"), indent=2, ensure_ascii=False))
            failures += 1
            continue
        export = call("GET", f"/projects/{pid}")["project"]["exports"][0]
        final = Path(export["absolutePath"])
        meta = probe(final)
        stream = meta["streams"][0]
        stream["_format"] = meta["format"]["format_name"]
        stream["_path"] = final
        print(f"[ffprobe] {stream['width']}x{stream['height']} "
              f"@ {stream['r_frame_rate']} codec={stream['codec_name']} "
              f"formato={stream['_format']} -> {final.name}")
        for label, check in scenario["checks"].items():
            ok = check(stream)
            if not ok:
                failures += 1
            print(f"[{'OK ' if ok else 'FALHA'}] {label}")

    # Limpeza: o projeto de teste nao deve sobrar para o usuario.
    call("DELETE", f"/projects/{pid}")
    print(f"\n[limpeza] projeto {pid} removido; temporario em {work}")
    print("RESULTADO:", "TUDO OK" if failures == 0 else f"{failures} FALHA(S)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
