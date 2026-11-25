"""Transferência privada: snapshot verificável, sem executar o editor/modelos.

Preparar no PC original; conferir no destino. Não altera configs ou projetos.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "TRANSFERENCIA_2026-11-12"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def files(root):
    errors = []
    for parent, dirs, names in os.walk(root, onerror=lambda e: errors.append(str(e))):
        dirs[:] = sorted(d for d in dirs if d not in {"__pycache__", ".pytest_cache", ".ruff_cache"})
        for name in sorted(names):
            path = Path(parent) / name
            if path.is_symlink() and not path.exists():
                raise RuntimeError(f"Link quebrado: {path}")
            yield path
    if errors:
        raise RuntimeError("; ".join(errors))


def prepare():
    if (OUT / "manifesto.json").exists():
        raise SystemExit("Snapshot já existe; preserve-o. Não sobrescrever uma transferência anterior.")
    OUT.mkdir(exist_ok=True)
    external = []
    candidates = [(Path(os.environ["APPDATA"]) / "PemaraVideoStudio", "perfil-exe"),
                  (Path.home() / ".cache/huggingface/hub", "huggingface-hub"),
                  (Path.home() / ".agents/skills/typesafe-ai", "skill-typesafe")]
    # As duas bases são necessárias aos venvs Windows, que não são portáveis.
    bases = {Path(sys.base_prefix)}
    for cfg in (ROOT / "dados/runtime").glob("*/venv/pyvenv.cfg"):
        for line in cfg.read_text(encoding="utf-8").splitlines():
            if line.startswith("home = "):
                bases.add(Path(line[7:]))
    candidates += [(p, f"python-base-{i}") for i, p in enumerate(sorted(bases), 1)]
    for source, label in candidates:
        item = {"original": str(source), "destination": f"externos/{label}", "exists": source.exists()}
        external.append(item)
        if source.exists():
            target = OUT / item["destination"]
            if target.exists():
                raise RuntimeError(f"Destino já existe (preparação interrompida?): {target}")
            print(f"Copiando {label}...", flush=True)
            shutil.copytree(source, target, symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            # Confere conteúdo contra a origem; links de modelos viram bytes portáveis.
            for copied in files(target):
                original = source / copied.relative_to(target)
                if digest(original) != digest(copied):
                    raise RuntimeError(f"Cópia divergente: {original}")
    write("externos.json", external)
    packages = sorted({f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions()})
    (OUT / "requirements-observados-dev.txt").write_text("\n".join(packages) + "\n", encoding="utf-8")
    runtime_py = ROOT / "dados/runtime/omnivoice-0.2.1-r2/venv/Scripts/python.exe"
    code = "import importlib.metadata,json,sys;print(json.dumps({'python':sys.version,'base':sys.base_prefix,'packages':sorted({d.metadata['Name']+'=='+d.version for d in importlib.metadata.distributions()})}))"
    if runtime_py.exists():
        result = subprocess.run([str(runtime_py), "-c", code], capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise RuntimeError("Não foi possível inventariar o Python de voz.")
        write("ambiente-voz.json", json.loads(result.stdout))
    for label, args in [("git-status.txt", ["status", "--porcelain=v1", "--untracked-files=all"]),
                        ("git-head.txt", ["rev-parse", "HEAD"])]:
        result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=30)
        (OUT / label).write_bytes(result.stdout)
    # Inventário de paths absolutos apenas; nunca serializa valores de API/tokens.
    paths = set()

    def paths_from(obj):
        if isinstance(obj, dict):
            for key, value in obj.items():
                if not re.search(r"api.?key|token|password|secret|credential", key, re.I):
                    if re.match(r"^[A-Za-z]:[/\\]", key):
                        paths.add(key)
                    paths_from(value)
        elif isinstance(obj, list):
            for value in obj:
                paths_from(value)
        elif isinstance(obj, str) and re.match(r"^[A-Za-z]:[/\\]", obj):
            paths.add(obj)

    configs = list(ROOT.glob("*runtime.json")) + [ROOT / "dados/config.json"]
    configs += list((ROOT / "dados/editor_suite/projects").glob("**/project.json"))
    profile = OUT / "externos/perfil-exe"
    configs += list(profile.glob("**/project.json")) + [profile / "config.json"]
    for path in configs:
        if path.exists():
            paths_from(json.loads(path.read_text(encoding="utf-8-sig")))
    write("caminhos-absolutos.json", [{"path": p, "existsAtOrigin": Path(p).exists(),
          "insideProject": Path(p).is_relative_to(ROOT)} for p in sorted(paths)])
    write("ambiente-dev.json", {"python": sys.version, "base": sys.base_prefix,
                               "originalRoot": str(ROOT), "date": "2026-11-12"})
    # Todo arquivo tem tamanho; SHA cobre código, documentação, binários operacionais,
    # perfil externo, modelos externos e projetos (não re-hasheia GB de evidência antiga).
    inventory = []
    for path in files(ROOT):
        rel = path.relative_to(ROOT)
        if rel.parts[0] == OUT.name or path.suffix == ".pyc":
            continue
        stat = path.stat()
        critical = (rel.parts[0] in {"app", "backend", "desktop", "engines", "copilot", "tests", "tools", "packaging", "docs", ".agents", "bin", "voice_workers", ".git"}
                    or len(rel.parts) == 1 or (rel.parts[0] == "dados" and path.suffix.lower() in {".json", ".yaml", ".yml", ".cfg"}))
        item = {"path": rel.as_posix(), "bytes": stat.st_size}
        if critical:
            item["sha256"] = digest(path)
        inventory.append(item)
    for path in files(OUT):
        if path.name in {"manifesto.json", "conferencia-destino.json"}:
            continue
        inventory.append({"path": path.relative_to(ROOT).as_posix(), "bytes": path.stat().st_size,
                          "sha256": digest(path)})
    write("manifesto.json", {"originalRoot": str(ROOT), "date": "2026-11-12", "files": inventory,
          "scope": "Tamanho de todos os arquivos inventariados; SHA256 apenas quando presente. Caches Python/pytest/ruff omitidos."})
    print(json.dumps({"files": len(inventory), "GiB": round(sum(i['bytes'] for i in inventory) / 2**30, 3),
                      "sha256Files": sum('sha256' in i for i in inventory)}, indent=2))


def verify():
    manifest = json.loads((OUT / "manifesto.json").read_text(encoding="utf-8"))
    failures = []
    for item in manifest["files"]:
        rel = Path(item["path"])
        if rel.is_absolute() or ".." in rel.parts:
            raise RuntimeError("Caminho inseguro no manifesto")
        path = ROOT / rel
        if not path.is_file():
            failures.append({"path": item["path"], "error": "ausente"})
        elif path.stat().st_size != item["bytes"]:
            failures.append({"path": item["path"], "error": "tamanho"})
        elif "sha256" in item and digest(path) != item["sha256"]:
            failures.append({"path": item["path"], "error": "sha256"})
    write("conferencia-destino.json", {"root": str(ROOT), "checked": len(manifest["files"]),
                                      "passed": not failures, "failures": failures})
    print(json.dumps({"checked": len(manifest["files"]), "failures": len(failures)}))
    return bool(failures)


def complete_media():
    """Acrescenta mídias referenciadas fora da raiz, sem editar os projetos."""
    marker = OUT / "midias-externas.json"
    if marker.exists():
        raise SystemExit("Complemento já existe; preserve o recibo.")
    node = shutil.which("node")
    if node:
        source = Path(node)
        target = OUT / "externos/node/node.exe"
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(source, target)
        if digest(source) != digest(target):
            raise RuntimeError("Cópia Node divergente")
        result = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10)
        if result.returncode:
            raise RuntimeError("Falha ao consultar versão Node")
        write("ambiente-node.json", {"original": node, "copied": target.relative_to(OUT).as_posix(),
                                    "version": result.stdout.strip()})
    refs = json.loads((OUT / "caminhos-absolutos.json").read_text(encoding="utf-8"))
    copied = []
    media_extensions = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".wav", ".mp3", ".flac", ".aac", ".png", ".jpg", ".jpeg", ".gif", ".webp"}
    profile = Path(os.environ["APPDATA"]) / "PemaraVideoStudio"
    for item in refs:
        source = Path(item["path"])
        if item["insideProject"] or source.is_relative_to(profile) or source.suffix.lower() not in media_extensions:
            continue
        entry = {"original": str(source), "exists": source.is_file()}
        if source.is_file():
            name = hashlib.sha256(str(source).encode()).hexdigest()[:16] + source.suffix.lower()
            target = OUT / "externos/midias" / name
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(source, target)
            sha = digest(source)
            if digest(target) != sha:
                raise RuntimeError("Cópia de mídia divergente")
            entry.update(destination=target.relative_to(OUT).as_posix(), sha256=sha, bytes=target.stat().st_size)
        copied.append(entry)
    write("midias-externas.json", copied)
    manifest = json.loads((OUT / "manifesto.json").read_text(encoding="utf-8"))
    indexed = {item["path"]: item for item in manifest["files"]}
    # Apenas materiais novos da transferência e esta ferramenta; demais hashes são imutáveis.
    for path in [Path(__file__), *files(OUT)]:
        if path.name in {"manifesto.json", "conferencia-destino.json"}:
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel in indexed and path != Path(__file__):
            continue  # Hashes do snapshot já verificado são preservados.
        indexed[rel] = {"path": rel, "bytes": path.stat().st_size, "sha256": digest(path)}
    manifest["files"] = list(indexed.values())
    write("manifesto.json", manifest)
    print(json.dumps({"externalMediaCopied": sum(i['exists'] for i in copied),
                      "missingMedia": sum(not i['exists'] for i in copied)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preparar", "complementar-midias", "conferir"])
    args = parser.parse_args()
    if args.action == "conferir":
        sys.exit(verify())
    elif args.action == "complementar-midias":
        complete_media()
    else:
        prepare()
