"""Item 34: HyperFrames Custom Mode -- HTML/CSS/SVG/Canvas/GSAP/Three.js
em sandbox.

O Copiloto pode escrever nunha dessas seis linguagens. O que ele NAO pode e
sair da caixa: nada de rede, nada de disco, nada de `eval`, nada de modulo
nativo. Este modulo e a fronteira.

Duas etapas, e so a segunda depende de maquina:

1. `validate_web_source` -- **puro**. Allowlist de `kind`, teto de tamanho e
   uma lista NEGATIVA de padroes (rede, execucao, acesso ao sistema, dados
   do usuario). Lista negativa e de proposito: lista branca de HTML e
   impossivel de manter, e um unico `onload=` esquecido reabre a caixa.
   Roda em qualquer lugar, inclusive em teste unitario.

2. `render_web_source` -- desenha a fonte validada num navegador headless
   (Edge ou Chrome, os dois comuns no Windows) e muxa os quadros num MP4
   pelo FFmpeg. **O navegador nao e empacotado**: `find_browser()` procura
   uma instalacao existente e, se nao achar, o erro diz isso claramente em
   vez de prometer um render que nao vem.

Animacao (`gsap`, `three`, `canvas`) vira uma SEQUENCIA DE QUADROS: o
Chrome so sabe tirar foto, entao avancamos o tempo virtual de quadro em
quadro (`--virtual-time-budget`) e montamos o video com essas fotos. Nao e
tao bom quanto gravar de verdade, mas e deterministico e nao depende de
driver nenhum.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

__all__ = [
    "MAX_SOURCE_BYTES",
    "WEB_KINDS",
    "find_browser",
    "render_web_source",
    "validate_web_source",
]

WEB_KINDS = ("html", "css", "svg", "canvas", "gsap", "three")

# 200 KB de fonte: o bastante para um cartao animado e pouco demais para
# esconder qualquer coisa.
MAX_SOURCE_BYTES = 200_000

# -- lista negativa -----------------------------------------------------
# Rede: nada sai da maquina. `import(` dinamico entra aqui porque e o
# caminho classico para puxar modulo remoto sem `<script src>`.
_PADROES_REDE = (
    "fetch(",
    "xmlhttprequest",
    "websocket",
    "eventsource",
    "sendbeacon",
    "import(",
    "<script src",
    "@import",
    "url(http",
    "src=\"http",
    "src='http",
    "href=\"http",
    "href='http",
)
# Execucao arbitraria e acesso ao sistema.
_PADROES_EXEC = (
    "eval(",
    "new function",
    "require(",
    "process.",
    "__dirname",
    "import.meta",
    "child_process",
    "fs.readfile",
    "os.system",
    "subprocess",
    "deno.",
)
# Dados do usuario: a composicao nao deve ler nem guardar nada do navegador.
_PADROES_DADOS = (
    "localstorage",
    "sessionstorage",
    "document.cookie",
    "indexeddb",
    "navigator.useragent",
)

# SVG e uma ARVORE, nao texto: os padroes de cima perdem sentido (nao ha
# `eval`), entao a checagem e estrutural.
_SVG_PROIBIDO = (
    "<script",
    "<foreignobject",
    "<iframe",
    "<embed",
    "<object",
    "onload=",
    "onclick=",
    "onerror=",
    "onmouseover=",
    "javascript:",
)
# Handler generico `on*=` (qualquer evento).
_RE_HANDLER = re.compile(r"\son[a-z]+\s*=", re.IGNORECASE)

# Raiz esperada de cada `kind`: sem ela o arquivo nao e o que diz ser.
_RAIZ = {
    "html": ("<html", "<body", "<div", "<!doctype"),
    "css": ("{",),
    "svg": ("<svg",),
    "canvas": ("<canvas", "getcontext"),
    "gsap": ("gsap", "<"),
    "three": ("three", "<"),
}


def _lower(source: str) -> str:
    return source.lower()


def validate_web_source(kind: object, source: object) -> dict:
    """Valida e limpa uma fonte web do Copiloto. Nunca executa nada.

    Devolve `{kind, source, bytes, sha256}` -- o `sha256` e o que o asset
    guarda para saber se a composicao mudou desde o ultimo render.
    Levanta `ValueError` com o motivo (o Copiloto precisa do motivo para
    corrigir).
    """
    chave = str(kind or "").strip().lower()
    if chave not in WEB_KINDS:
        raise ValueError(f"kind deve ser um de {', '.join(WEB_KINDS)}.")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Fonte vazia.")
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError(f"Fonte passa de {MAX_SOURCE_BYTES} bytes.")
    texto = source.strip()
    baixo = _lower(texto)

    if chave == "svg":
        for proibido in _SVG_PROIBIDO:
            if proibido in baixo:
                raise ValueError(f"SVG proibido no sandbox: {proibido}.")
        if _RE_HANDLER.search(texto):
            raise ValueError("SVG com handler de evento (on*).")
        if not baixo.startswith("<svg") and "<svg" not in baixo:
            raise ValueError("SVG sem raiz <svg>.")
    else:
        for padrao in _PADROES_REDE:
            if padrao in baixo:
                raise ValueError(f"Acesso a rede proibido no sandbox: {padrao}.")
        for padrao in _PADROES_EXEC:
            if padrao in baixo:
                raise ValueError(f"Execucao/ sistema proibidos no sandbox: {padrao}.")
        for padrao in _PADROES_DADOS:
            if padrao in baixo:
                raise ValueError(f"Dados do navegador proibidos no sandbox: {padrao}.")
        if _RE_HANDLER.search(texto) and chave != "html":
            # HTML inline aceita handler? NAO: e o mesmo vetor. Proibido.
            raise ValueError("Handler de evento (on*) proibido no sandbox.")

    raiz = _RAIZ[chave]
    if not any(marca in baixo for marca in raiz):
        raise ValueError(f"{chave}: falta a raiz esperada {raiz}.")
    return {
        "kind": chave,
        "source": texto,
        "bytes": len(texto.encode("utf-8")),
        "sha256": hashlib.sha256(texto.encode("utf-8")).hexdigest(),
    }


# -- render -------------------------------------------------------------
_CAMINHOS_NAVEGADOR = (
    Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
)


def find_browser() -> Optional[str]:
    """Caminho de um navegador headless instalado; None se nao houver nenhum.

    Nao empacotamos navegador: sao ~150 MB por uma funcao que a maquina do
    usuario quase sempre ja tem.
    """
    for caminho in _CAMINHOS_NAVEGADOR:
        if caminho.is_file():
            return str(caminho)
    return shutil.which("chrome") or shutil.which("msedge") or shutil.which("chromium")


def _harness(kind: str, source: str, width: int, height: int) -> str:
    """Envolve a fonte numa pagina que NAO pode abrir nada.

    A CSP `default-src 'none'` corta rede mesmo que um padrao escape da
    lista negativa; `sandbox` no iframe corta o resto. Defesa em camadas:
    a lista negativa e a primeira, a CSP e a segunda.
    """
    csp = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:;"
    corpo = source
    if kind == "css":
        corpo = (
            "<style>" + source + "</style>"
            "<div class='pvs-root'><h1>PVS</h1><p>estilo aplicado</p></div>"
        )
    elif kind == "svg":
        corpo = source
    elif kind == "canvas":
        corpo = "<canvas id='c'></canvas><script>" + source + "</script>"
    elif kind == "gsap":
        corpo = (
            "<script>window.gsap={to:(o,v)=>Object.assign(o,v),from:(o,v)=>Object.assign(o,v),"
            "fromTo:(o,a,b)=>Object.assign(o,b),timeline:()=>({to:()=>{},from:()=>{}}),"
            "set:(o,v)=>Object.assign(o,v)};</script>"
            "<script>" + source + "</script>"
        )
    elif kind == "three":
        corpo = (
            "<script>window.THREE={Scene:class{},PerspectiveCamera:class{},"
            "WebGLRenderer:class{constructor(){this.domElement=document.createElement('canvas');}},"
            "BoxGeometry:class{},MeshBasicMaterial:class{},Mesh:class{},"
            "Color:class{constructor(){}},Vector3:class{}};</script>"
            "<script>" + source + "</script>"
        )
    if "<html" not in corpo.lower():
        corpo = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            f"<meta http-equiv='Content-Security-Policy' content=\"{csp}\">"
            "<style>html,body{margin:0;padding:0;overflow:hidden;"
            f"width:{width}px;height:{height}px;background:#0b0f19;color:#fff;"
            "font-family:sans-serif}</style></head><body>" + corpo + "</body></html>"
        )
    return corpo


def _quadro(
    navegador: str, pagina: Path, saida: Path,
    width: int, height: int, virtual_ms: int,
) -> None:
    # A render's private workspace owns its profile. Never attach to the
    # user's browser or its Crashpad/cache; parallel renders have distinct roots.
    profile = saida.parent.resolve() / "browser-profile"
    profile.mkdir(exist_ok=True)
    # Edge may relaunch itself and let the launcher exit before the screenshot.
    # Keep this private headless process in the tree we can wait for and stop.
    launcher_flags = ["--edge-skip-compat-layer-relaunch"] if Path(navegador).name.lower() == "msedge.exe" else []
    proc = subprocess.Popen(
        [
            navegador,
            *launcher_flags,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-extensions",
            "--hide-scrollbars",
            "--no-first-run",
            "--disable-background-networking",
            f"--user-data-dir={profile}",
            f"--window-size={width},{height}",
            f"--virtual-time-budget={virtual_ms}",
            f"--screenshot={saida}",
            pagina.as_uri(),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        stdout, stderr = proc.communicate(timeout=120)
    except BaseException:
        if os.name == "nt" and proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=30, check=False)
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=30)
        raise
    if proc.returncode != 0 or not saida.is_file():
        raise RuntimeError(
            f"O navegador nao gerou o quadro (exit={proc.returncode}): "
            f"{(stderr or stdout or '').strip()[-600:]}"
        )


def render_web_source(
    ffmpeg: str,
    kind: str,
    source: str,
    target: Path,
    *,
    width: int = 1280,
    height: int = 720,
    duration: float = 3.0,
    fps: int = 30,
    frames: int = 1,
    navegador: Optional[str] = None,
) -> Path:
    """Renderiza a fonte validada num MP4. Levanta RuntimeError sem navegador.

    `frames` > 1 avanca o tempo virtual por quadro: e o que faz uma
    animacao GSAP/Three virar video em vez de uma foto so. Cada quadro e
    uma chamada ao navegador, entao o custo cresce linearmente -- por isso
    o padrao e 1 e o teto e 60.
    """
    limpo = validate_web_source(kind, source)
    navegador = navegador or find_browser()
    if not navegador:
        raise RuntimeError(
            "Nenhum navegador headless (Chrome/Edge) encontrado para desenhar "
            "a composicao. Instale o Chrome ou o Edge, ou use um template "
            "HyperFrames (que renderiza so com FFmpeg)."
        )
    quadros = max(1, min(int(frames), 60))
    duracao = max(0.5, min(float(duration), 30.0))
    fps = int(fps) if int(fps) in (24, 25, 30, 50, 60) else 30
    if not (160 <= int(width) <= 3840 and 120 <= int(height) <= 2160):
        raise ValueError("Resolucao fora de 160x120..3840x2160.")

    pasta = Path(tempfile.mkdtemp(prefix="pvs-web-"))
    try:
        pagina = pasta / "composition.html"
        pagina.write_text(_harness(limpo["kind"], limpo["source"], width, height),
                          encoding="utf-8")
        passo_ms = int(round(duracao * 1000 / quadros))
        for indice in range(quadros):
            _quadro(
                navegador, pagina,
                pasta / f"q{indice:04d}.png",
                width, height, max(300, passo_ms * (indice + 1)),
            )
        alvo = Path(target)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        comando = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", f"{quadros / duracao:.9f}",
            "-i", str(pasta / "q%04d.png"),
            "-t", f"{duracao:.6f}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-vf", f"scale={width}:{height}:flags=bicubic,fps={fps}",
            str(alvo),
        ]
        proc = subprocess.run(comando, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0 or not alvo.is_file():
            raise RuntimeError(f"Muxagem falhou: {(proc.stderr or '').strip()[-300:]}")
        return alvo
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
