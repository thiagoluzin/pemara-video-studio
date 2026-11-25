"""Limpeza autorizada de builds/QA antigos; nunca apaga dados ativos ou fontes."""
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/cleanup/20261117"
TRANSFER = ROOT / "TRANSFERENCIA_2026-11-12"
KEEP = ("artifacts/media/", "artifacts/splice_delivery_20261102/",
        "artifacts/program_splice_20261102/", "artifacts/release_program-splice-20261102-r2/",
        "artifacts/cleanup/")
CURRENT = "entrega/PemaraVideoStudio-2026-11-02-cortes-sobreposicoes-r2/"
BULK = {".exe", ".dll", ".lib", ".pyd", ".pkg", ".pyz", ".safetensors", ".bin",
        ".pt", ".pth", ".onnx", ".parquet", ".mp4", ".mkv", ".mov", ".avi",
        ".nut", ".wav", ".mp3", ".m4a", ".aac", ".flac", ".pcm", ".rgb",
        ".rgba", ".raw", ".npy", ".npz", ".zip", ".7z", ".sqlite", ".db"}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(path):
    result = path.resolve()
    if result == ROOT or not result.is_relative_to(ROOT):
        raise RuntimeError(f"Fora da raiz: {path}")
    return result


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / "result.json").exists():
        raise RuntimeError("Lote já concluído")
    old = json.loads((TRANSFER / "manifesto.json").read_text(encoding="utf-8"))
    protected = set()

    def refs(value):
        if isinstance(value, dict):
            for v in value.values():
                refs(v)
        elif isinstance(value, list):
            for v in value:
                refs(v)
        elif isinstance(value, str) and len(value) < 32760:
            try:
                path = Path(value)
                if path.is_absolute() and path.is_file():
                    protected.add(path.resolve())
            except (OSError, ValueError):
                pass

    project_roots = [ROOT / "dados/editor_suite/projects",
                     Path(os.environ["APPDATA"]) / "PemaraVideoStudio/editor_suite/projects",
                     TRANSFER / "externos/perfil-exe/editor_suite/projects"]
    for base in project_roots:
        for path in base.glob("**/project.json"):
            refs(json.loads(path.read_text(encoding="utf-8-sig")))
    # Fontes atuais e recursos operacionais conferidos antes/depois.
    crucial = [ROOT / "PemaraVideoStudio.exe", *ROOT.glob("*runtime.json"),
               *list((ROOT / "voice_workers").glob("*"))]
    for name in ("app", "backend", "desktop", "engines", "copilot", "packaging"):
        crucial += [p for p in (ROOT / name).rglob("*") if p.is_file() and p.suffix in {".py", ".qml", ".spec"}]
    baseline = {str(p.relative_to(ROOT)): sha(p) for p in crucial if p.is_file()}
    (OUT / "protected-before.json").write_text(json.dumps(baseline, indent=2), encoding="utf-8")
    selected = []
    for item in old["files"]:
        rel = item["path"]
        path = ROOT / rel
        parts = Path(rel).parts
        if rel.startswith(KEEP) or "native_voice_v5_source_manual_20261010_r1" in parts:
            continue
        reason = None
        if rel.startswith("entrega/") and not rel.startswith(CURRENT):
            reason = "distribuicao_antiga"
        elif rel.startswith("artifacts/"):
            generated = any(p.lower() in {"build", "dist", "venv", ".venv", "site-packages", "runtime", ".pvs-stage", "__pycache__"}
                            or p.lower().startswith("build_") for p in parts[2:-1])
            if generated or path.suffix.lower() in BULK:
                reason = "build_ou_midia_de_ensaio_antigo"
        elif parts[0] == ".pvs-stage" or parts[0].startswith(("pytest-of-", "pvs-janela-")):
            reason = "temporario"
        if reason and path.resolve() not in protected:
            selected.append({**item, "reason": reason})
    (OUT / "plan.json").write_text(json.dumps(selected, ensure_ascii=False), encoding="utf-8")
    print(f"Removendo {len(selected)} arquivos descartáveis ({sum(i['bytes'] for i in selected)/2**30:.2f} GiB)...", flush=True)
    removed = set()
    failures = []
    parents = set()
    total = 0
    with (OUT / "deleted.jsonl").open("w", encoding="utf-8") as log:
        for n, item in enumerate(selected, 1):
            path = checked(ROOT / item["path"])
            try:
                if not path.is_file():
                    continue
                if path.stat().st_size != item["bytes"]:
                    failures.append({"path": item["path"], "reason": "alterado_desde_inventario_preservado"})
                    continue
                path.unlink()
                removed.add(item["path"])
                total += item["bytes"]
                parents.add(path.parent)
                log.write(json.dumps({"path": item["path"], "bytes": item["bytes"], "reason": item["reason"]}, ensure_ascii=False) + "\n")
            except OSError as exc:
                failures.append({"path": item["path"], "reason": str(exc)})
            if n % 20000 == 0:
                log.flush()
                print(f"{n}/{len(selected)}; {total/2**30:.2f} GiB removidos", flush=True)
    # Só diretórios vazios, sempre dentro da raiz verificada.
    for parent in sorted(parents, key=lambda p: len(p.parts), reverse=True):
        while parent != ROOT and parent.is_relative_to(ROOT):
            try:
                checked(parent).rmdir()
            except OSError:
                break
            parent = parent.parent
    # Caches da ferramenta/compilação; não entra em dados, runtimes ou .git.
    for name in ("app", "backend", "desktop", "engines", "copilot", "tests", "tools", ".pytest_cache", ".ruff_cache"):
        base = ROOT / name
        if not base.exists():
            continue
        targets = [base] if name.startswith(".") else list(base.rglob("__pycache__"))
        for target in targets:
            target = checked(target)
            shutil.rmtree(target)
    for rel, digest in baseline.items():
        if sha(ROOT / rel) != digest:
            raise RuntimeError(f"Recurso protegido mudou: {rel}")
    # Atualiza o manifesto sem invalidar hashes de arquivos preservados.
    old["files"] = [i for i in old["files"] if i["path"] not in removed and (ROOT / i["path"]).is_file()]
    old["cleanupDate"] = "2026-11-17"
    old["cleanupReceipt"] = "artifacts/cleanup/20261117/result.json"
    (TRANSFER / "manifesto.json").write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")
    result = {"date": "2026-11-17", "removedFiles": len(removed), "freedBytes": total,
              "freedGiB": round(total/2**30, 3), "remainingInventoriedGiB": round(sum(i['bytes'] for i in old['files'])/2**30, 3),
              "protectedHashChecks": len(baseline), "protectedUnchanged": True, "failures": failures,
              "policy": "Preservados fontes, Git, dados ativos, modelos em uso, originais, amostras aprovadas e última entrega. Binários/mídias históricos de QA removidos; relatórios e snapshots de fontes fora de ambientes gerados preservados."}
    (OUT / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!='failures'}, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
