"""Verificacao das ferramentas (Onda 5b): QHD no conversor e upscale de imagem.

Cobre dois buracos reais:
  1. `GET /api/tools/formats` lista 2560x1440, mas o <select> do conversor
     nao mostrava QHD (lista hardcoded no HTML).
  2. o painel "Ajustar imagem" nao tinha handler nenhum -- escolher
     "Upscale 4x" nao fazia nada.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import os as _os

PORTA = _os.environ.get("PEMARA_PORT", "8033")
EDITOR = f"http://127.0.0.1:{PORTA}/api/editor"
TOOLS = f"http://127.0.0.1:{PORTA}/api/tools"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(base, method, path, payload=None):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with OPENER.open(request, timeout=120) as response:
        text = response.read().decode("utf-8")
        return json.loads(text) if text else {}


def upload(project_id, path, mime):
    boundary = "----pemara" + str(int(time.time()))
    body = bytearray()
    body += f"--{boundary}\r\n".encode()
    body += (
        f'Content-Disposition: form-data; name="files"; filename="{path.name}"\r\n'
    ).encode()
    body += f"Content-Type: {mime}\r\n\r\n".encode()
    body += path.read_bytes()
    body += f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(
        f"{EDITOR}/projects/{project_id}/assets",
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
            "-show_entries", "stream=width,height", "-of", "json", str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    stream = json.loads(out.stdout)["streams"][0]
    return stream["width"], stream["height"]


def wait_job(job_id, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        current = call(TOOLS, "GET", f"/jobs/{job_id}")["job"]
        if current["status"] in {"completed", "failed", "canceled"}:
            return current
        time.sleep(1.5)
    return {"status": "timeout"}


def main():
    work = Path(tempfile.mkdtemp(prefix="pemara-tools-"))
    failures = 0

    def check(label, ok, detail=""):
        nonlocal failures
        if not ok:
            failures += 1
        print(f"[{'OK ' if ok else 'FALHA'}] {label}" + (f" -> {detail}" if detail else ""))

    # 1. O catalogo do backend tem QHD.
    formats = call(TOOLS, "GET", "/formats")
    check("backend lista 2560x1440", "2560x1440" in formats["resolutions"],
          ",".join(formats["resolutions"]))

    # 2. Imagem 4x via FFmpeg.
    source_png = work / "quadrado.png"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=160x90:rate=1:duration=1",
         "-frames:v", "1", str(source_png)],
        check=True,
    )
    project = call(EDITOR, "POST", "/projects", {
        "name": "Teste Ferramentas", "width": 1920, "height": 1080, "fps": 30,
    })["project"]
    pid = project["projectId"]

    image_asset = upload(pid, source_png, "image/png")["assets"][0]
    job = call(TOOLS, "POST", "/image", {
        "projectId": pid, "assetId": image_asset["assetId"],
        "action": "upscale", "scale": 4,
    })["job"]
    result = wait_job(job["jobId"])
    check("job de upscale concluiu", result["status"] == "completed", result.get("message", ""))
    if result["status"] == "completed":
        created = result.get("result", {}).get("assets") or []
        check("asset novo registrado", len(created) == 1, str(created[:1]))
        if created:
            media = Path("D:/Pemara_editor/dados/editor_suite/projects") / pid / created[0]["relativePath"]
            width, height = probe(media)
            check("imagem 4x (640x360)", (width, height) == (640, 360), f"{width}x{height}")

    # 3. rembg precisa falhar alto, nao em silencio.
    job = call(TOOLS, "POST", "/image", {
        "projectId": pid, "assetId": image_asset["assetId"], "action": "rembg",
    })["job"]
    result = wait_job(job["jobId"])
    message = str(result.get("error", {}).get("message", "") or result.get("message", ""))
    check("rembg avisa que nao esta disponivel",
          result["status"] == "failed" and "rembg" in message.lower(), message[:80])

    # 4. Converter um video 720p para QHD.
    source_mp4 = work / "fonte720.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=3",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(source_mp4)],
        check=True,
    )
    video_asset = upload(pid, source_mp4, "video/mp4")["assets"][0]
    job = call(TOOLS, "POST", "/convert", {
        "projectId": pid, "assetId": video_asset["assetId"],
        "container": "mp4", "resolution": "2560x1440", "fps": 60,
        "encoder": "cpu", "quality": "rapida",
    })["job"]
    result = wait_job(job["jobId"], timeout=420)
    check("conversao QHD concluiu", result["status"] == "completed", result.get("message", ""))
    if result["status"] == "completed":
        created = result.get("result", {}).get("assets") or []
        if created:
            media = Path("D:/Pemara_editor/dados/editor_suite/projects") / pid / created[0]["relativePath"]
            width, height = probe(media)
            check("video convertido em 2560x1440", (width, height) == (2560, 1440), f"{width}x{height}")

    call(EDITOR, "DELETE", f"/projects/{pid}")
    print(f"\n[limpeza] projeto {pid} removido")
    print("RESULTADO:", "TUDO OK" if failures == 0 else f"{failures} FALHA(S)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
