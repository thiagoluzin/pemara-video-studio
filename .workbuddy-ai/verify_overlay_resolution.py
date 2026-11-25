"""Integracao Onda 5 x Onda 6: sobreposicao em resolucao nao-padrao.

A Onda 5 deixa exportar em QHD/4K; a Onda 6 empilha sobreposicoes. O risco
da costura e a sobreposicao ficar em pixel fixo: em 4K o logo sairia
minusculo no canto. `build_overlay_graph(..., width)` recebe a largura
JA resolvida, entao a geometria em fracao deve acompanhar.

Teste: video verde + logo vermelho no canto superior esquerdo, exportado em
1080p, QHD e 4K. Em cada saida, amostro o pixel do canto: tem de ser
vermelho (a sobreposicao cobriu o verde) e o frame tem de ter a resolucao
pedida.

Uso: PEMARA_PORT=8044 python .workbuddy-ai/verify_overlay_resolution.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PORTA = os.environ.get("PEMARA_PORT", "8044")
BASE = f"http://127.0.0.1:{PORTA}/api/editor"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, payload=None):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with OPENER.open(request, timeout=180) as response:
        text = response.read().decode("utf-8")
        return json.loads(text) if text else {}


def upload(project_id, path, mime):
    boundary = "----pemara" + str(int(time.time()))
    body = bytearray()
    body += f"--{boundary}\r\n".encode()
    body += f'Content-Disposition: form-data; name="files"; filename="{path.name}"\r\n'.encode()
    body += f"Content-Type: {mime}\r\n\r\n".encode()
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


def revisao(project_id):
    return call("GET", f"/projects/{project_id}")["project"]["revision"]


def resolucao(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    s = json.loads(out.stdout)["streams"][0]
    return s["width"], s["height"]


def pixel_de(path, segundo=1.0):
    """RGB medio de um quadradinho no canto superior esquerdo."""
    filtro = "crop=iw*0.03:ih*0.03:iw*0.02:ih*0.02,scale=1:1"
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(segundo), "-i", str(path),
         "-frames:v", "1", "-vf", filtro, "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True,
    )
    data = out.stdout[:3]
    return tuple(data) if len(data) == 3 else (0, 0, 0)


def main():
    work = Path(tempfile.mkdtemp(prefix="pemara-overlay-"))
    falhas = 0

    def check(label, ok, detail=""):
        nonlocal falhas
        if not ok:
            falhas += 1
        print(f"[{'OK ' if ok else 'FALHA'}] {label}" + (f" -> {detail}" if detail else ""))

    base = work / "verde.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=green:size=1280x720:rate=30:duration=2",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(base)],
        check=True,
    )
    logo = work / "logo.png"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=red:size=200x200,format=rgba",
         "-frames:v", "1", str(logo)],
        check=True,
    )

    projeto = call("POST", "/projects", {
        "name": "Overlay x Resolucao", "width": 1920, "height": 1080, "fps": 30,
    })["project"]
    pid = projeto["projectId"]
    print(f"[projeto] {pid}")

    video = upload(pid, base, "video/mp4")["assets"][0]
    imagem = upload(pid, logo, "image/png")["assets"][0]

    projeto = call("POST", f"/projects/{pid}/clips", {
        "expectedRevision": revisao(pid),
        "track": "video", "assetId": video["assetId"], "duration": 2.0,
    })["project"]
    try:
        projeto = call("POST", f"/projects/{pid}/clips", {
            "expectedRevision": revisao(pid),
            "track": "overlay", "assetId": imagem["assetId"],
            "timelineStart": 0.0, "duration": 2.0,
        })["project"]
        overlays = [c for c in projeto["clips"] if c.get("track") == "overlay"]
        check("clipe de overlay criado", len(overlays) == 1, f"{len(overlays)} clipe(s)")
    except Exception as error:  # noqa: BLE001
        check("clipe de overlay criado", False, str(error)[:120])
        call("DELETE", f"/projects/{pid}")
        return 1

    destino = work / "saida"
    destino.mkdir()
    for nome, pedido, esperado in (
        ("1080p", "1080p", (1920, 1080)),
        ("QHD", "qhd", (2560, 1440)),
        ("4K", "4k", (3840, 2160)),
    ):
        job = call("POST", f"/projects/{pid}/renders", {
            "expectedRevision": revisao(pid),
            "profile": "quality", "encoder": "cpu",
            "resolution": pedido, "container": "mp4", "upscale": True,
            "outputDir": str(destino),
        })["job"]
        prazo = time.time() + 600
        while time.time() < prazo:
            atual = call("GET", f"/jobs/{job['jobId']}")["job"]
            if atual["status"] in {"completed", "failed", "canceled"}:
                break
            time.sleep(2)
        if atual["status"] != "completed":
            check(f"export {nome}", False, str(atual.get("error", {}).get("message", atual.get("message")))[:120])
            continue
        saida = Path(atual["result"]["export"]["absolutePath"])
        w, h = resolucao(saida)
        r, g, b = pixel_de(saida)
        check(f"{nome}: {w}x{h}", (w, h) == esperado, f"{w}x{h}")
        # Verde puro ~ (0,135,0) no yuv420p; com o logo vermelho em cima,
        # o vermelho tem de dominar.
        check(f"{nome}: overlay visivel no canto", r > g + 30 and r > b + 30,
              f"rgb=({r},{g},{b})")

    # Limpeza nao pode derrubar o resultado: sob maquina carregada o DELETE
    # estoura o timeout de leitura mesmo tendo apagado o projeto no servidor.
    try:
        call("DELETE", f"/projects/{pid}")
        print(f"\n[limpeza] projeto {pid} removido")
    except Exception as error:  # noqa: BLE001
        print(f"\n[limpeza] DELETE nao confirmado ({type(error).__name__}); "
              f"remova {pid} pelo editor se ele aparecer na lista")
    print("RESULTADO:", "TUDO OK" if falhas == 0 else f"{falhas} FALHA(S)")
    return 0 if falhas == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
