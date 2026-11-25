"""Sonda dos motores generativos de video (FASE 23).

Cada motor declara como e detectado localmente. Hoje: ComfyUI via HTTP
(`/system_stats`), H3/LTX/Wan via endpoint configuravel (`PVS_<NOME>_ENDPOINT`)
ou porta convencional. Tudo com timeout curto; nada bloqueia a UI.
"""

from __future__ import annotations

import json
import os
import socket
import urllib.request

TIMEOUT = 3.0


def _tcp_open(port: int, host: str = "127.0.0.1") -> bool:
    sock = socket.socket()
    sock.settimeout(TIMEOUT)
    try:
        sock.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _http_json(url: str, timeout: float = TIMEOUT) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
    except Exception:
        return None


def probe_comfyui(base_url: str = "http://127.0.0.1:8188") -> dict:
    """ComfyUI: `/system_stats` responde com versao e VRAM."""
    stats = _http_json(base_url.rstrip("/") + "/system_stats")
    if not stats:
        return {"available": False, "reason": "ComfyUI nao responde em 127.0.0.1:8188."}
    system = stats.get("system") or {}
    return {
        "available": True,
        "detail": f"ComfyUI {system.get('comfyui_version', '?')} "
        f"(vram {system.get('vram_total', '?')} MB)",
        "baseUrl": base_url,
    }


def probe_custom(name: str, env_var: str, ports: tuple[int, ...]) -> dict:
    """H3/LTX/Wan: endpoint via env ou porta convencional aberta."""
    endpoint = os.environ.get(env_var, "").strip()
    if endpoint:
        health = _http_json(endpoint.rstrip("/") + "/health")
        if health is not None:
            return {"available": True, "detail": endpoint, "baseUrl": endpoint}
        return {"available": False, "reason": f"{name}: {env_var}={endpoint} nao responde."}
    for port in ports:
        if _tcp_open(port):
            return {
                "available": True,
                "detail": f"porta local {port} aberta (verificar API).",
                "baseUrl": f"http://127.0.0.1:{port}",
            }
    return {
        "available": False,
        "reason": f"{name}: sem endpoint ({env_var} vazio, portas fechadas).",
    }


ENGINES = {
    "h3": ("PVS_H3_ENDPOINT", (8101,)),
    "ltx": ("PVS_LTX_ENDPOINT", (8102,)),
    "wan": ("PVS_WAN_ENDPOINT", (8103,)),
}


def probe_all(comfyui_url: str = "http://127.0.0.1:8188") -> dict:
    """Mapa honesto: so `available=True` vira UI um dia."""
    result = {"comfyui": probe_comfyui(comfyui_url)}
    for name, (env_var, ports) in ENGINES.items():
        result[name] = probe_custom(name, env_var, ports)
    return result
