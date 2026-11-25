"""Preferências e manutenção do cache reutilizável, sem tocar no player."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
from pathlib import Path

from .common import EditorSuiteError, TERMINAL_JOB_STATES, _atomic_json

DEFAULT_BUDGET_MIB = 2048
DEFAULT_TOTAL_BUDGET_MIB = 8192


def cache_lock(suite, project_id):
    # O mesmo lock cobre leitura, publicação e poda de um render completo.
    # Um preview substituído ainda pode estar encerrando seu FFmpeg.
    with suite.lock:
        if not hasattr(suite, "_segment_cache_locks"):
            suite._segment_cache_locks = {}
        return suite._segment_cache_locks.setdefault(project_id, threading.Lock())


def _managed_lock(suite, registry_name, key):
    with suite.lock:
        registry = getattr(suite, registry_name, None)
        if registry is None:
            registry = {}
            setattr(suite, registry_name, registry)
        return registry.setdefault(str(key), threading.Lock())


def asset_cache_lock(suite, asset_id):
    """Serializes generated thumbnail/waveform creation with quota cleanup."""
    return _managed_lock(suite, "_asset_cache_locks", asset_id)


def render_work_lock(suite, project_id, job_id):
    """Protects a render work directory until its worker finishes cleanup."""
    return _managed_lock(suite, "_render_work_locks", f"{project_id}:{job_id}")


def budget_mib(suite):
    try:
        data = json.loads((suite.root / "preview_cache_settings.json").read_text(encoding="utf-8"))
        value = data["budgetMiB"]
        if type(value) is int and 0 <= value <= 65536:
            return value
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return DEFAULT_BUDGET_MIB


def set_budget(suite, value):
    if type(value) is not int or not 0 <= value <= 65536:
        raise ValueError("O limite deve estar entre 0 e 65536 MiB.")
    with suite.lock:
        _atomic_json(suite.root / "preview_cache_settings.json", {"budgetMiB": value})


def total_budget_mib(suite):
    try:
        data = json.loads((suite.root / "preview_total_cache_settings.json").read_text(encoding="utf-8"))
        value = data["budgetMiB"]
        if type(value) is int and 0 <= value <= 65536:
            return value
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return DEFAULT_TOTAL_BUDGET_MIB


def set_total_budget(suite, value):
    if type(value) is not int or not 0 <= value <= 65536:
        raise ValueError("O limite global deve estar entre 0 e 65536 MiB.")
    with suite.lock:
        _atomic_json(suite.root / "preview_total_cache_settings.json", {"budgetMiB": value})


def _global_cache_lock(suite):
    with suite.lock:
        if not hasattr(suite, "_global_preview_cache_lock"):
            suite._global_preview_cache_lock = threading.Lock()
        return suite._global_preview_cache_lock


def _direct_file(path, directory):
    try:
        return (path.parent == directory and not path.is_symlink() and path.is_file()
                and path.resolve().parent == directory)
    except (OSError, RuntimeError, ValueError):
        return False


def _direct_directory(path, parent):
    try:
        return (path.parent == parent and not path.is_symlink() and path.is_dir()
                and path.resolve() == path)
    except (OSError, RuntimeError, ValueError):
        return False


def _valid_project_manifests(suite):
    """Yield only manifests directly inside verified project directories."""
    try:
        projects_root = suite.projects_root.resolve(strict=True)
        candidates = list(projects_root.iterdir())
    except (OSError, RuntimeError):
        return
    for candidate in candidates:
        try:
            if candidate.is_symlink() or not candidate.is_dir():
                continue
            project_id = candidate.name
            project_dir = suite._project_dir(project_id)
            if (project_dir.resolve() != project_dir or project_dir.parent != projects_root
                    or project_dir != candidate):
                continue
            manifest_path = project_dir / "project.json"
            if not _direct_file(manifest_path, project_dir):
                continue
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or manifest.get("projectId") != project_id:
                continue
            yield project_id, project_dir, manifest
        except (OSError, RuntimeError, ValueError, EditorSuiteError):
            continue


def _asset_cache_entries(suite):
    """Enumerate regenerable thumbnail and waveform files in managed folders."""
    asset_projects = {}
    for project_id, _project_dir, manifest in _valid_project_manifests(suite):
        assets = manifest.get("assets")
        if not isinstance(assets, list):
            continue
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            asset_id = str(asset.get("assetId") or "")
            if re.fullmatch(r"[A-Za-z0-9_-]{1,96}", asset_id):
                asset_projects.setdefault(asset_id.casefold(), set()).add(project_id)
            generation = str(asset.get("mediaGeneration") or "")
            if re.fullmatch(r"[0-9a-f]{32}", generation):
                asset_projects.setdefault(('relink-' + generation).casefold(), set()).add(project_id)

    cache_root = suite.root.parent / "cache"
    entries = {}
    for category, folder, suffix in (
        ("thumbnails", "thumbnails", ".jpg"),
        ("waveforms", "waveforms", ".json"),
    ):
        directory = cache_root / folder
        if not _direct_directory(directory, cache_root):
            continue
        try:
            candidates = list(directory.iterdir())
        except OSError:
            continue
        for path in candidates:
            asset_id = path.stem
            thumb_temp = re.fullmatch(
                r"\.([A-Za-z0-9_-]{1,96})\.[0-9a-fA-F]{32}\.jpg", path.name
            ) if category == "thumbnails" else None
            if thumb_temp:
                asset_id = thumb_temp.group(1)
            if (path.suffix.casefold() != suffix
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", asset_id)
                    or not _direct_file(path, directory)):
                continue
            try:
                stat = path.stat()
                identity = ((stat.st_dev, stat.st_ino) if stat.st_ino
                            else str(path.resolve()).casefold())
                key = (category, identity)
                entry = entries.get(key)
                if entry is None:
                    entry = {"category": category, "files": [], "projectIds": set(),
                             "assetIds": set(), "bytes": stat.st_size,
                             "stamp": stat.st_mtime_ns}
                    entries[key] = entry
                if all(existing[0] != path for existing in entry["files"]):
                    entry["files"].append((path, None))
                    entry["assetIds"].add(asset_id)
                    entry["projectIds"].update(asset_projects.get(asset_id.casefold(), ()))
                entry["stamp"] = max(entry["stamp"], stat.st_mtime_ns)
            except (OSError, RuntimeError, ValueError):
                continue
    return entries


def _work_tree_stats(directory):
    """Measure files without following links; unsafe trees cannot be pruned."""
    total = count = 0
    stamp = 0
    unsafe = False
    for root, directories, files in os.walk(directory, topdown=True, followlinks=False):
        base = Path(root)
        for name in list(directories):
            item = base / name
            if item.is_symlink():
                directories.remove(name)
                unsafe = True
        for name in files:
            item = base / name
            try:
                if item.is_symlink() or not item.is_file():
                    unsafe = True
                    continue
                info = item.stat()
                total += info.st_size
                count += 1
                stamp = max(stamp, info.st_mtime_ns)
            except OSError:
                unsafe = True
    return total, count, stamp, unsafe


def _render_work_entries(suite):
    """Count render work folders and mark nonterminal/untracked jobs protected."""
    entries = {}
    for project_id, project_dir, _manifest in _valid_project_manifests(suite):
        work_root = project_dir / "work"
        if not _direct_directory(work_root, project_dir):
            continue
        try:
            jobs = {str(job.get("jobId") or ""): job
                    for job in suite.job_service.list(project_id, limit=10000)
                    if isinstance(job, dict)}
            candidates = list(work_root.iterdir())
        except (OSError, RuntimeError, ValueError, EditorSuiteError):
            continue
        for directory in candidates:
            work_id = directory.name
            is_job = re.fullmatch(r"[0-9a-fA-F]{32}", work_id) is not None
            is_frame = re.fullmatch(r"frame-[0-9a-fA-F]{8}", work_id) is not None
            if (not (is_job or is_frame)
                    or not _direct_directory(directory, work_root)):
                continue
            try:
                job = jobs.get(work_id) if is_job else None
                status = str((job or {}).get("status") or "")
                size, count, stamp, unsafe = _work_tree_stats(directory)
                entries[("workdir", project_id, work_id)] = {
                    "category": "work", "files": [], "projectIds": {project_id},
                    "workPath": directory, "projectPath": project_dir,
                    "workKind": "job" if is_job else "frame",
                    "workLockId": work_id, "workJobId": work_id if is_job else "",
                    "fileCount": count, "bytes": size,
                    "stamp": stamp or directory.stat().st_mtime_ns,
                    "protected": (is_job and (job is None or status not in TERMINAL_JOB_STATES))
                                or unsafe,
                }
            except (OSError, RuntimeError, ValueError):
                continue
    return entries


def _preview_temporary_entries(suite):
    """Counts partial preview MP4s; the owning render job controls their lease."""
    entries = {}
    pattern = re.compile(r"\.preview-r\d+-([0-9a-fA-F]{32})\.partial\.mp4$")
    for project_id, project_dir, _manifest in _valid_project_manifests(suite):
        preview = project_dir / "preview"
        if not _direct_directory(preview, project_dir):
            continue
        try:
            jobs = {str(job.get("jobId") or ""): job
                    for job in suite.job_service.list(project_id, limit=10000)
                    if isinstance(job, dict)}
            candidates = list(preview.iterdir())
        except (OSError, RuntimeError, ValueError, EditorSuiteError):
            continue
        for path in candidates:
            match = pattern.fullmatch(path.name)
            if not match or not _direct_file(path, preview):
                continue
            job_id = match.group(1)
            try:
                stat = path.stat()
                job = jobs.get(job_id)
                status = str((job or {}).get("status") or "")
                entries[("partial", project_id, job_id)] = {
                    "category": "work", "files": [], "projectIds": {project_id},
                    "workKind": "partial", "workLockId": job_id,
                    "workJobId": job_id, "partialPath": path,
                    "projectPath": project_dir, "fileCount": 1,
                    "bytes": stat.st_size, "stamp": stat.st_mtime_ns,
                    "protected": job is None or status not in TERMINAL_JOB_STATES,
                }
            except (OSError, RuntimeError, ValueError):
                continue
    return entries


def _preview_cache_entries(suite):
    """Only enumerates generated compositions and addressed segment caches."""
    entries = {}
    try:
        projects_root = suite.projects_root.resolve(strict=True)
        projects = list(projects_root.iterdir())
    except (OSError, RuntimeError):
        return entries
    for project_path in projects:
        try:
            if project_path.is_symlink() or not project_path.is_dir():
                continue
            project_id = project_path.name
            safe_project = suite._project_dir(project_id)
            if safe_project.resolve() != safe_project or safe_project.parent != projects_root:
                continue
            project_file = safe_project / "project.json"
            if not _direct_file(project_file, safe_project):
                continue
            manifest = json.loads(project_file.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or manifest.get("projectId") != project_id:
                continue
            preview = safe_project / "preview"
            if not preview.is_dir() or preview.is_symlink() or preview.resolve() != preview:
                continue
        except (OSError, RuntimeError, ValueError, EditorSuiteError):
            continue

        preview_files = [path for path in preview.glob("preview-r*.mp4")
                         if _direct_file(path, preview)]
        preview_stems = {path.stem.casefold() for path in preview_files}
        files = [(path, "preview") for path in preview_files]
        files.extend((path, "preview") for path in preview.glob("preview-r*.json")
                     if path.stem.casefold() not in preview_stems)
        segments = preview / "segments"
        if segments.is_dir() and not segments.is_symlink() and segments.resolve() == segments:
            segment_files = list(segments.iterdir())
            primaries = [path for path in segment_files
                         if path.suffix.casefold() in {".nut", ".m4a"}
                         and _direct_file(path, segments)]
            files.extend((path, "segments") for path in primaries)
            primary_stems = {path.stem.casefold() for path in primaries}
            files.extend((path, "segments") for path in segment_files
                         if path.suffix.casefold() == ".json"
                         and path.stem.casefold() not in primary_stems)
        for path, category in files:
            try:
                if not _direct_file(path, path.parent):
                    continue
                stat = path.stat()
                # Multiple revisions may be hard links to the same composition.
                identity = ((stat.st_dev, stat.st_ino) if stat.st_ino
                            else str(path.resolve()).casefold())
                sidecar = path.with_suffix(".json") if path.suffix.casefold() != ".json" else None
                if sidecar and (sidecar.is_symlink()
                                or (sidecar.exists() and not _direct_file(sidecar, sidecar.parent))):
                    sidecar = None
                if sidecar and not sidecar.is_file():
                    sidecar = None
                stamp_path = sidecar or path
                stamp = stamp_path.stat().st_mtime_ns
                entry = entries.get(identity)
                if entry is None:
                    entry = {"category": category, "files": [], "projectIds": set(),
                             "bytes": stat.st_size, "stamp": stamp}
                    entries[identity] = entry
                if all(existing[0] != path for existing in entry["files"]):
                    entry["files"].append((path, sidecar))
                    entry["projectIds"].add(project_id)
                    entry["bytes"] += sidecar.stat().st_size if sidecar and sidecar.is_file() else 0
                entry["stamp"] = max(entry["stamp"], stamp)
            except (OSError, RuntimeError, ValueError):
                continue
    return entries


def _all_cache_entries(suite):
    entries = {}
    entries.update({("preview", key): value for key, value in _preview_cache_entries(suite).items()})
    entries.update({("asset", key): value for key, value in _asset_cache_entries(suite).items()})
    entries.update(_render_work_entries(suite))
    entries.update(_preview_temporary_entries(suite))
    return entries


def preview_cache_info(suite):
    entries = _all_cache_entries(suite)
    return {
        "totalBytes": sum(entry["bytes"] for entry in entries.values()),
        "previewBytes": sum(entry["bytes"] for entry in entries.values()
                             if entry["category"] == "preview"),
        "segmentBytes": sum(entry["bytes"] for entry in entries.values()
                             if entry["category"] == "segments"),
        "thumbnailBytes": sum(entry["bytes"] for entry in entries.values()
                               if entry["category"] == "thumbnails"),
        "waveformBytes": sum(entry["bytes"] for entry in entries.values()
                              if entry["category"] == "waveforms"),
        "workingBytes": sum(entry["bytes"] for entry in entries.values()
                             if entry["category"] == "work"),
        "protectedWorkingBytes": sum(entry["bytes"] for entry in entries.values()
                                     if entry["category"] == "work" and entry["protected"]),
        "totalBudgetMiB": total_budget_mib(suite),
    }


def prune_preview_cache(suite, *, protected_paths=(), protected_project_id=""):
    """Enforces a profile-wide LRU limit without touching originals or outputs."""
    lock = _global_cache_lock(suite)
    if not lock.acquire(blocking=False):
        info = preview_cache_info(suite)
        budget = info["totalBudgetMiB"] * 1024**2
        return {**info, "removed": 0, "removedBytes": 0, "failed": 0, "busy": True,
                "overBudgetBytes": max(0, info["totalBytes"] - budget)}
    try:
        entries = _all_cache_entries(suite)
        total = sum(entry["bytes"] for entry in entries.values())
        budget = total_budget_mib(suite) * 1024**2
        protected = set()
        for path in protected_paths:
            try:
                protected.add(Path(path).resolve())
            except (OSError, RuntimeError, ValueError):
                continue
        if protected_project_id:
            try:
                safe_project = suite._project_dir(protected_project_id)
                directory = safe_project / "preview"
                if directory.is_dir() and not directory.is_symlink():
                    candidates = [p for p in directory.glob("preview-r*.mp4")
                                  if _direct_file(p, directory)]
                    if candidates:
                        latest = max(candidates, key=lambda p: (p.with_suffix(".json").stat().st_mtime_ns
                                                               if p.with_suffix(".json").is_file()
                                                               and not p.with_suffix(".json").is_symlink()
                                                               else p.stat().st_mtime_ns))
                        protected.add(latest.resolve())
            except (OSError, RuntimeError, ValueError, EditorSuiteError):
                pass
            for entry in entries.values():
                if (entry["category"] in {"thumbnails", "waveforms"}
                        and protected_project_id in entry["projectIds"]):
                    for path, _sidecar in entry["files"]:
                        try:
                            protected.add(path.resolve())
                        except (OSError, RuntimeError, ValueError):
                            pass

        removed = failed = removed_bytes = 0
        def is_protected(path):
            try:
                return path.resolve() in protected
            except (OSError, RuntimeError, ValueError):
                return True

        for entry in sorted(entries.values(), key=lambda item: item["stamp"]):
            if total <= budget:
                break
            if entry.get("protected"):
                continue
            if entry["category"] == "work":
                project_id = next(iter(entry["projectIds"]))
                work_kind = entry["workKind"]
                work_lock = render_work_lock(suite, project_id, entry["workLockId"])
                if not work_lock.acquire(blocking=False):
                    failed += max(1, entry["fileCount"])
                    continue
                try:
                    if work_kind in {"job", "partial"}:
                        job = suite.get_job(entry["workJobId"])
                        if job.get("status") not in TERMINAL_JOB_STATES:
                            failed += max(1, entry["fileCount"])
                            continue
                    if work_kind == "partial":
                        preview = entry["projectPath"] / "preview"
                        path = entry["partialPath"]
                        if (not _direct_directory(preview, entry["projectPath"])
                                or not _direct_file(path, preview)):
                            failed += 1
                            continue
                        actual_size = path.stat().st_size
                        path.unlink()
                        removed += 1
                        removed_bytes += actual_size
                        total -= actual_size
                        continue

                    work_root = entry["projectPath"] / "work"
                    work_dir = entry["workPath"]
                    if not (_direct_directory(work_root, entry["projectPath"])
                            and _direct_directory(work_dir, work_root)):
                        failed += max(1, entry["fileCount"])
                        continue
                    actual_size, actual_count, _stamp, unsafe = _work_tree_stats(work_dir)
                    if unsafe:
                        failed += max(1, actual_count)
                        continue
                    shutil.rmtree(work_dir)
                    removed += actual_count
                    removed_bytes += actual_size
                    total -= actual_size
                except (OSError, RuntimeError, ValueError, EditorSuiteError):
                    failed += max(1, entry["fileCount"])
                finally:
                    work_lock.release()
                continue
            files = entry["files"]
            if any(is_protected(path) for path, _ in files):
                continue
            project_locks = []
            asset_locks = []
            acquired = True
            locked_projects = (entry["projectIds"]
                               if entry["category"] in {"preview", "segments"} else ())
            for project_id in sorted(locked_projects):
                project_lock = cache_lock(suite, project_id)
                if not project_lock.acquire(blocking=False):
                    acquired = False
                    break
                project_locks.append(project_lock)
            if acquired:
                for asset_id in sorted(entry.get("assetIds", ())):
                    asset_lock = asset_cache_lock(suite, asset_id)
                    if not asset_lock.acquire(blocking=False):
                        acquired = False
                        break
                    asset_locks.append(asset_lock)
            if not acquired:
                failed += len(files)
                for asset_lock in reversed(asset_locks):
                    asset_lock.release()
                for project_lock in reversed(project_locks):
                    project_lock.release()
                continue
            try:
                success = True
                for path, sidecar in files:
                    try:
                        # Revalidate each target directly beneath its known cache folder.
                        if not _direct_file(path, path.parent):
                            success = False
                            failed += 1
                            continue
                        existed = path.is_file()
                        path.unlink(missing_ok=True)
                        if existed:
                            removed += 1
                        if sidecar and sidecar != path:
                            if _direct_file(sidecar, sidecar.parent):
                                sidecar_existed = sidecar.is_file()
                                sidecar.unlink(missing_ok=True)
                                if sidecar_existed:
                                    removed += 1
                    except (OSError, RuntimeError, ValueError):
                        success = False
                        failed += 1
                if success:
                    total -= entry["bytes"]
                    removed_bytes += entry["bytes"]
            finally:
                for asset_lock in reversed(asset_locks):
                    asset_lock.release()
                for project_lock in reversed(project_locks):
                    project_lock.release()
        info = preview_cache_info(suite)
        return {**info, "removed": removed, "removedBytes": removed_bytes,
                "failed": failed, "busy": False, "overBudgetBytes": max(0, info["totalBytes"]-budget)}
    finally:
        lock.release()


def segment_directory(suite, project_id):
    root = suite._project_dir(project_id).resolve()
    directory = root / "preview" / "segments"
    # Nem mesmo um link para media/ dentro do projeto é um destino de limpeza.
    if directory.resolve() != directory:
        raise EditorSuiteError("CACHE_PATH", "Pasta de cache redirecionada ou fora do projeto.", 409)
    return directory


def cache_size(suite, project_id):
    if not project_id:
        return 0
    directory = segment_directory(suite, project_id)
    total = 0
    for path in directory.glob("*"):
        try:
            if path.is_file() and not path.is_symlink() and path.suffix in {".nut", ".m4a", ".json"}:
                total += path.stat().st_size
        except OSError:
            continue
    return total


def clear_segments(suite, project_id):
    suite.get_project(project_id)  # Valida ID e existência antes de acessar o disco.
    lock = cache_lock(suite, project_id)
    if not lock.acquire(blocking=False):
        raise EditorSuiteError("CACHE_BUSY", "Aguarde a composição da prévia terminar para limpar o cache.", 409)
    try:
        directory = segment_directory(suite, project_id)
        removed = failed = 0
        for path in directory.glob("*"):
            if path.suffix not in {".nut", ".m4a", ".json"} or path.is_symlink() or not path.is_file():
                continue
            try:
                path.unlink()
                removed += 1
            except OSError:
                failed += 1
        return {"removed": removed, "failed": failed, "bytes": cache_size(suite, project_id)}
    finally:
        lock.release()
