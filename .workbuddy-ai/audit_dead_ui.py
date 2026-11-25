"""Varredura de UI morta: controles sem handler e rotas sem consumidor.

Duas classes de bug reais ja apareceram neste projeto:
  1. `#image-form` (painel "Ajustar imagem") existia no HTML sem nenhum
     handler no JS e sem rota no backend -- nao fazia nada.
  2. os `<select>` de resolucao das ferramentas eram hardcoded e o QHD
     ficava de fora.

Este script cruza o HTML com o JS e com a tabela de rotas do backend para
achar o proximo caso antes que o usuario esbarre nele.

Uso:  python .workbuddy-ai/audit_dead_ui.py
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
ASSETS = FRONTEND / "assets"
BACKEND = ROOT / "backend"

# Elementos que existem so para CSS/ancora/label nao precisam de handler.
IGNORAR_ID = re.compile(
    r"^(main-content|editor-title|editor-preview-title|editor-timeline-title"
    r"|editor-caption-title|editor-sequence|editor-preview"
    # As abas sao ligadas em laco por data-editor-panel, nao pelo id.
    r"|editor-tab-[a-z]+)$"
)
# Rotas chamadas por string montada em runtime (ex.: "/browse/folders?path=").
PREFIXOS_CONHECIDOS = ("/api/editor", "/api/tools", "/api/setup", "/api/system", "/api/provision")


def html_files():
    # maestro_index_referencia.html e um HTML do Maestro antigo mantido so
    # como referencia: nunca e servido, entao seus ids nao tem handler.
    return sorted(
        path for path in FRONTEND.glob("*.html")
        if path.name != "maestro_index_referencia.html"
    )


def js_text():
    return "\n".join(
        (ASSETS / name).read_text(encoding="utf-8")
        for name in sorted(p.name for p in ASSETS.glob("*.js"))
    )


def ids_no_html():
    """Todos os id= de elementos interativos (ou dentro de form)."""
    pattern = re.compile(
        r"<(?P<tag>input|select|button|textarea|form|output|a)\b[^>]*?\bid=\"(?P<id>[^\"]+)\"",
        re.IGNORECASE,
    )
    found = {}
    for path in html_files():
        text = path.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            found[match.group("id")] = (path.name, match.group("tag").lower())
    return found


def rotas_backend():
    """Extrai (metodo, path) das rotas registradas no backend."""
    saida = subprocess.run(
        [sys.executable, "-c", _ROUTE_SCRIPT],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if saida.returncode != 0:
        print("(!) nao foi possivel ler as rotas:", saida.stderr.strip()[:200])
        return set()
    return set(l.strip() for l in saida.stdout.splitlines() if l.strip())


# `app.routes` guarda `_IncludedRouter` (sem .path): as rotas reais ficam
# em `route.routes` de cada APIRouter incluido. Precisa descer recursivo.
_ROUTE_SCRIPT = """
import sys
sys.path.insert(0, "backend")
import server

def walk(routes, prefix=""):
    for route in routes:
        path = getattr(route, "path", None)
        if path is None:
            # `_IncludedRouter` guarda o APIRouter original em
            # `original_router.routes` (nao existe `.routes` nele).
            inner = getattr(route, "original_router", None)
            if inner is not None:
                walk(getattr(inner, "routes", []), prefix)
            else:
                walk(getattr(route, "routes", []), prefix)
            continue
        methods = getattr(route, "methods", None)
        if not methods:
            continue
        full = prefix + path
        if full.startswith("/api") or full in {"/", "/setup", "/editor"}:
            print(",".join(sorted(methods)) + "\\t" + full)

walk(server.app.routes)
"""


def rotas_chamadas_no_js(js):
    paths = set()
    for match in re.finditer(r"""["'`]((?:/api)?/[A-Za-z0-9_\-/{}.]+)["'`]""", js):
        value = match.group(1)
        if value.startswith("/api"):
            paths.add(value)
    # request("/export-options") — prefixo vem de state.apiRoot
    for match in re.finditer(
        r"""(?:request|submit|fetch)\(\s*["'`](/[A-Za-z0-9_\-/{}.]+)""", js
    ):
        paths.add(match.group(1))
    return paths


def main():
    js = js_text()
    ids = ids_no_html()
    rotas = rotas_backend()

    print("=" * 68)
    print("1) CONTROLES SEM REFERENCIA NO JS (candidatos a UI morta)")
    print("=" * 68)
    orfaos = []
    for element_id, (page, tag) in sorted(ids.items()):
        if IGNORAR_ID.match(element_id):
            continue
        # Referencia direta ao id...
        if element_id in js:
            continue
        # ...ou ao id em camelCase (dataset), ou como alvo de label/for.
        if element_id.replace("-", "_") in js:
            continue
        if f'"{element_id}"' in js or f"'{element_id}'" in js:
            continue
        # ...ou montado em template: `#${id}-value` no laco do inspetor. Sem
        # isso os <output> de overlay apareciam como mortos sem estar.
        base = re.sub(r"-(value|out|text|label)$", "", element_id)
        if base != element_id and base in js and "-value" in js:
            continue
        orfaos.append((element_id, page, tag))
    if orfaos:
        for element_id, page, tag in orfaos:
            print(f"  {page:<14} <{tag}> #{element_id}")
    else:
        print("  (nenhum)")
    print(f"  total: {len(orfaos)}\n")

    print("=" * 68)
    print("2) FORMS SEM NENHUM LISTENER DE SUBMIT")
    print("=" * 68)
    form_pattern = re.compile(r"<form\b[^>]*?\bid=\"(?P<id>[^\"]+)\"", re.IGNORECASE)
    sem_submit = []
    for path in html_files():
        text = path.read_text(encoding="utf-8")
        for match in form_pattern.finditer(text):
            form_id = match.group("id")
            if f'#{form_id}' not in js and f'"{form_id}"' not in js:
                sem_submit.append((path.name, form_id))
    if sem_submit:
        for page, form_id in sem_submit:
            print(f"  {page:<14} # {form_id}")
    else:
        print("  (nenhum)")
    print(f"  total: {len(sem_submit)}\n")

    print("=" * 68)
    print("3) ROTAS DO BACKEND NAO CHAMADAS POR NENHUM JS")
    print("=" * 68)
    chamadas = rotas_chamadas_no_js(js)
    nao_usadas = []
    for entry in sorted(rotas):
        methods, path = entry.split("\t", 1)
        if "GET" not in methods and "POST" not in methods:
            continue
        base = path.split("/{")[0] if "/{" in path else path
        if any(base == c or c.startswith(base + "/") or base.startswith(c) for c in chamadas):
            continue
        if not any(base.startswith(p) for p in PREFIXOS_CONHECIDOS) and base != "/":
            continue
        nao_usadas.append((methods, path))
    if nao_usadas:
        for methods, path in nao_usadas:
            print(f"  {methods:<12} {path}")
    else:
        print("  (nenhuma)")
    print(f"  total: {len(nao_usadas)}\n")

    print("=" * 68)
    print("4) CAMINHOS QUE O JS CHAMA E NAO EXISTEM NO BACKEND")
    print("=" * 68)
    conhecidos = {entry.split("\t", 1)[1] for entry in rotas}
    # Rotas com parametro de caminho: compara pelo prefixo.
    prefixos_conhecidos = {p.split("/{")[0] for p in conhecidos}
    suspeitos = []
    for path in sorted(chamadas):
        if path in conhecidos:
            continue
        # Caminho relativo no JS (ex.: submit("/convert")): o prefixo vem de
        # state.apiRoot / API, entao testa contra cada API conhecida.
        if not path.startswith("/api"):
            if any((prefixo + path) in conhecidos for prefixo in PREFIXOS_CONHECIDOS):
                continue
            if any((prefixo + path).rsplit("/", 1)[0] in prefixos_conhecidos
                   for prefixo in PREFIXOS_CONHECIDOS):
                continue
        if path.rstrip("/") in prefixos_conhecidos:
            continue
        suspeitos.append(path)
    if suspeitos:
        for path in suspeitos:
            print(f"  {path}")
    else:
        print("  (nenhum)")
    print(f"  total: {len(suspeitos)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
