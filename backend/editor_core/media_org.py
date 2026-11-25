"""Organizacao de midia (itens 135-141): bins, smart bins, rotulos, notas,
painel de metadata, midia offline e relink.

Metadata dos assets vive no proprio asset (`rating`, `favorite`, `label`,
`binId`, `tags`, `description`). Bins sao pastas VIRTUAIS (o arquivo nao se
move); smart bins sao filtros calculados na hora. Tudo puro no nucleo: a UI
apenas consome.
"""

from __future__ import annotations

import uuid
import copy
from pathlib import Path
from threading import Event

from .common import *  # noqa: F401,F403

__all__ = ["MediaOrgMixin"]


def _ensure_bins(project: Dict[str, Any]) -> None:
    if not isinstance(project.get("bins"), list):
        project["bins"] = []


def _meta(asset: Dict[str, Any]) -> Dict[str, Any]:
    """Metadata normalizada de um asset (nunca levanta)."""
    label = str(asset.get("label") or "none").strip().lower()
    if label not in ASSET_LABELS:
        label = "none"
    rating = int(_float(asset.get("rating"), 0.0))
    rating = max(-1, min(5, rating))
    tags = [
        str(item).strip()[:40]
        for item in (asset.get("tags") or [])
        if str(item).strip()
    ][:32]
    return {
        "rating": rating,
        "favorite": bool(asset.get("favorite", False)),
        "label": label,
        "binId": str(asset.get("binId") or ""),
        "tags": tags,
        "description": str(asset.get("description") or "")[:2000],
    }


def capture_library_organization(project: Dict[str, Any]) -> Dict[str, Any]:
    return {
        'projectId': project['projectId'],
        'bins': copy.deepcopy(project.get('bins') or []),
        'assets': {str(a['assetId']): {'favorite': bool(a.get('favorite', False)),
                                      'binId': str(a.get('binId') or '')}
                   for a in [*(project.get('assets') or []), *(project.get('retiredAssets') or [])]},
    }


def library_organization_changes(before: Dict[str, Any], after: Dict[str, Any]) -> tuple[dict, dict]:
    """Two scoped snapshots; subsequent imports and unrelated edits are absent."""
    assert before['projectId'] == after['projectId']

    def direction(target, expected):
        target_bins = {b['binId']: (i, b) for i, b in enumerate(target['bins'])}
        expected_bins = {b['binId']: (i, b) for i, b in enumerate(expected['bins'])}
        bins, assets = [], []
        for bid in dict.fromkeys([*target_bins, *expected_bins]):
            index, value = target_bins.get(bid, (0, None))
            previous = expected_bins.get(bid, (0, None))[1]
            if value != previous:
                bins.append({'binId': bid, 'value': copy.deepcopy(value),
                             'expected': copy.deepcopy(previous), 'index': index})
        for aid in target['assets'].keys() & expected['assets'].keys():
            fields = {key: {'value': value, 'expected': expected['assets'][aid][key]}
                      for key, value in target['assets'][aid].items()
                      if value != expected['assets'][aid][key]}
            if fields:
                assets.append({'assetId': aid, 'fields': fields})
        return {'projectId': target['projectId'], 'bins': bins, 'assets': assets}

    return direction(before, after), direction(after, before)


class MediaOrgMixin:
    def restore_library_organization(self, project_id: str, expected_revision: int,
                                     change: Dict[str, Any]) -> Dict[str, Any]:
        """Apply one history action atomically, refusing later changes to its targets."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, expected_revision)
            if (not isinstance(change, dict) or change.get('projectId') != project_id
                    or not isinstance(change.get('bins'), list) or not isinstance(change.get('assets'), list)):
                raise EditorSuiteError('INVALID_PROJECT', 'Histórico de biblioteca inválido.')
            project = copy.deepcopy(project)
            _ensure_bins(project)
            seen_bins, seen_assets, removed = set(), set(), set()
            for item in change['bins']:
                if not isinstance(item, dict):
                    raise EditorSuiteError('INVALID_PROJECT', 'Pasta inválida no histórico.')
                bid = item.get('binId')
                value, expected = item.get('value'), item.get('expected')
                index = item.get('index')
                if (not isinstance(bid, str) or not bid or bid in seen_bins
                        or type(index) is not int or index < 0):
                    raise EditorSuiteError('INVALID_PROJECT', 'Identidade de pasta inválida.')
                for record in (value, expected):
                    if record is not None and (not isinstance(record, dict) or set(record) != {'binId', 'name'}
                            or record.get('binId') != bid or not isinstance(record.get('name'), str)
                            or not record['name'].strip() or len(record['name']) > 60):
                        raise EditorSuiteError('INVALID_PROJECT', 'Nome de pasta inválido no histórico.')
                seen_bins.add(bid)
                current = next((b for b in project['bins'] if b.get('binId') == bid), None)
                if current != expected:
                    raise EditorSuiteError('HISTORY_CONFLICT', 'A pasta mudou depois desta ação.', 409)
                if value is None:
                    project['bins'] = [b for b in project['bins'] if b.get('binId') != bid]
                    removed.add(bid)
                elif current is None:
                    project['bins'].insert(min(index, len(project['bins'])), copy.deepcopy(value))
                else:
                    current.update(copy.deepcopy(value))
            known_bins = {b['binId'] for b in project['bins']}
            all_assets = [*(project.get('assets') or []), *(project.get('retiredAssets') or [])]
            for item in change['assets']:
                if not isinstance(item, dict):
                    raise EditorSuiteError('INVALID_PROJECT', 'Mídia inválida no histórico.')
                aid, fields = item.get('assetId'), item.get('fields')
                if (not isinstance(aid, str) or not aid or aid in seen_assets or not isinstance(fields, dict)
                        or not fields or set(fields) - {'favorite', 'binId'}):
                    raise EditorSuiteError('INVALID_PROJECT', 'Campos de biblioteca inválidos.')
                seen_assets.add(aid)
                asset = next((a for a in all_assets if a.get('assetId') == aid), None)
                if asset is None:
                    raise EditorSuiteError('ASSET_NOT_FOUND', 'Mídia do histórico não encontrada.', 404)
                for key, values in fields.items():
                    value_type = bool if key == 'favorite' else str
                    if (not isinstance(values, dict) or set(values) != {'value', 'expected'}
                            or type(values['value']) is not value_type or type(values['expected']) is not value_type):
                        raise EditorSuiteError('INVALID_PROJECT', 'Valor inválido no histórico.')
                    current = bool(asset.get(key, False)) if key == 'favorite' else str(asset.get(key) or '')
                    if current != values['expected']:
                        raise EditorSuiteError('HISTORY_CONFLICT', 'A organização desta mídia mudou depois da ação.', 409)
                    if key == 'binId' and values['value'] and values['value'] not in known_bins:
                        raise EditorSuiteError('BIN_NOT_FOUND', 'A pasta do histórico não existe mais.', 409)
                    asset[key] = values['value']
            if any(str(a.get('binId') or '') in removed for a in all_assets):
                raise EditorSuiteError('HISTORY_CONFLICT', 'A pasta recebeu outra mídia depois desta ação.', 409)
            if not change['bins'] and not change['assets']:
                return self._decorate_project(project)
            return self._decorate_project(self._save_project(project))

    # -- bins (135) ------------------------------------------------------
    def list_bins(self, project_id: str) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            _ensure_bins(project)
            contagem: Dict[str, int] = {}
            for asset in project.get("assets", []):
                bin_id = _meta(asset)["binId"]
                contagem[bin_id] = contagem.get(bin_id, 0) + 1
            itens = [
                {
                    "binId": str(bin.get("binId") or ""),
                    "name": str(bin.get("name") or ""),
                    "assetCount": contagem.get(str(bin.get("binId") or ""), 0),
                }
                for bin in project["bins"]
            ]
            return {"bins": itens, "rootCount": contagem.get("", 0)}

    def create_bin(self, project_id: str, spec: BinCreate) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_bins(project)
            nome = str(spec.name or "").strip()
            if not nome:
                raise EditorSuiteError("INVALID_NAME", "Informe o nome do bin.")
            bin_id = uuid.uuid4().hex
            project["bins"].append({"binId": bin_id, "name": nome[:60]})
            saved = self._save_project(project)
        return {"bin": {"binId": bin_id, "name": nome[:60]}, "revision": saved.get("revision")}

    def rename_bin(
        self, project_id: str, bin_id: str, spec: BinPatch
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            _ensure_bins(project)
            alvo = next(
                (b for b in project["bins"] if str(b.get("binId")) == str(bin_id)), None
            )
            if alvo is None:
                raise EditorSuiteError("BIN_NOT_FOUND", "Bin nao encontrado.", 404)
            nome = str(spec.name or "").strip()
            if not nome:
                raise EditorSuiteError("INVALID_NAME", "Informe o nome do bin.")
            alvo["name"] = nome[:60]
            saved = self._save_project(project)
        return {"bin": dict(alvo), "revision": saved.get("revision")}

    def delete_bin(
        self, project_id: str, bin_id: str, expected_revision: int
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(expected_revision))
            _ensure_bins(project)
            alvo = str(bin_id)
            if not any(str(b.get("binId")) == alvo for b in project["bins"]):
                raise EditorSuiteError("BIN_NOT_FOUND", "Bin nao encontrado.", 404)
            project["bins"] = [
                b for b in project["bins"] if str(b.get("binId")) != alvo
            ]
            # Includes retained media: undo must not restore a vanished folder.
            for asset in [*project.get("assets", []), *project.get("retiredAssets", [])]:
                if str(asset.get("binId") or "") == alvo:
                    asset["binId"] = ""
            saved = self._save_project(project)
        return {"deleted": alvo, "revision": saved.get("revision")}

    # -- rotulos / notas / metadata (137/138/139) ------------------------
    def set_asset_metadata(
        self, project_id: str, asset_id: str, spec: AssetMetadataPatch
    ) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            asset = self._asset(project, asset_id)
            if spec.rating is not None:
                asset["rating"] = max(-1, min(5, int(spec.rating)))
            if spec.favorite is not None:
                asset["favorite"] = bool(spec.favorite)
            if spec.label is not None:
                label = str(spec.label).strip().lower()
                asset["label"] = label if label in ASSET_LABELS else "none"
            if spec.binId is not None:
                bin_id = str(spec.binId).strip()
                if bin_id and not any(
                    str(b.get("binId")) == bin_id for b in project.get("bins", [])
                ):
                    raise EditorSuiteError("BIN_NOT_FOUND", "Bin nao encontrado.", 404)
                asset["binId"] = bin_id
            if spec.tags is not None:
                asset["tags"] = [str(t).strip()[:40] for t in spec.tags if str(t).strip()][:32]
            if spec.description is not None:
                asset["description"] = str(spec.description)[:2000]
            saved = self._save_project(project)
            atualizado = next(
                a for a in saved.get("assets", []) if str(a.get("assetId")) == asset_id
            )
        return {"asset": {**atualizado, "meta": _meta(atualizado)}, "revision": saved.get("revision")}

    # -- smart bins (136) ------------------------------------------------
    def list_smart_bins(self, project_id: str) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            assets = [a for a in project.get("assets", []) if isinstance(a, dict)]
            from .asset_usage import used_asset_ids
            usados=used_asset_ids(project)
            regras = (
                ("all_4k", "Footage 4K", lambda a: int(a.get("width") or 0) >= 3840 or int(a.get("height") or 0) >= 2160),
                ("audio", "Todo o audio", lambda a: str(a.get("kind")) == "audio"),
                ("long", "Clipes > 10 min", lambda a: _float(a.get("duration"), 0.0) > 600.0),
                ("favorite", "Favoritos", lambda a: _meta(a)["favorite"]),
                ("rejected", "Rejeitados", lambda a: _meta(a)["rating"] == -1),
                ("unused", "Nao usados", lambda a: str(a.get("assetId")) not in usados),
            )
            itens = []
            for ident, label, pred in regras:
                ids = [str(a.get("assetId")) for a in assets if pred(a)]
                itens.append({"id": ident, "label": label, "count": len(ids), "assetIds": ids})
            resultado = {"items": itens}
        return resultado

    # -- revelar na projeto (303) ----------------------------------------
    def reveal_in_project(self, project_id: str, clip_id: str) -> Dict[str, Any]:
        """Item 303: dado um clipe, acha a midia e o bin onde ela mora.

        Nao mexe no projeto (so leitura): a UI usa isto para selecionar o
        asset no painel de projeto quando o usuario pede "Reveal in Project".
        """
        with self.lock:
            project = self._load_project(project_id)
            clip = next(
                (
                    c
                    for c in project.get("clips", [])
                    if str(c.get("clipId")) == str(clip_id)
                ),
                None,
            )
            if clip is None:
                raise EditorSuiteError("CLIP_NOT_FOUND", "Clipe nao encontrado.", 404)
            asset_id = str(clip.get("assetId") or "")
            asset = next(
                (
                    a
                    for a in project.get("assets", [])
                    if str(a.get("assetId")) == asset_id
                ),
                None,
            )
            if asset is None:
                raise EditorSuiteError(
                    "ASSET_NOT_FOUND", "Midia do clipe nao encontrada.", 404
                )
            meta = _meta(asset)
            bin_item = next(
                (
                    b
                    for b in project.get("bins", [])
                    if str(b.get("binId")) == meta["binId"]
                ),
                None,
            )
            rel = str(asset.get("relativePath") or "")
            caminho = (self._project_dir(project_id) / rel) if rel else None
            return {
                "clipId": str(clip.get("clipId")),
                "assetId": asset_id,
                "name": str(asset.get("name") or ""),
                "kind": str(asset.get("kind") or ""),
                "binId": meta["binId"],
                "binName": str(bin_item.get("name") or "") if bin_item else "",
                "label": meta["label"],
                "offline": not (caminho and caminho.is_file()),
                "path": str(caminho) if caminho else "",
            }

    # -- busca por metadata (133) ----------------------------------------
    def search_media(self, project_id: str, query: str) -> Dict[str, Any]:
        """Busca por nome/rotulo/tags/descricao (case-insensitive)."""
        termo = str(query or "").strip().lower()
        with self.lock:
            project = self._load_project(project_id)
            itens: List[str] = []
            for asset in project.get("assets", []):
                meta = _meta(asset)
                if not termo:
                    itens.append(str(asset.get("assetId") or ""))
                    continue
                alvo = " ".join(
                    [
                        str(asset.get("name") or ""),
                        meta["label"],
                        meta["description"],
                        " ".join(meta["tags"]),
                    ]
                ).lower()
                if termo in alvo:
                    itens.append(str(asset.get("assetId") or ""))
            return {"query": termo, "assetIds": itens, "count": len(itens)}

    # -- relink automatico (142) -----------------------------------------
    def auto_relink(self, project_id: str, folder: str) -> Dict[str, Any]:
        """Procura na pasta os arquivos ausentes (pelo nome) e reconecta."""
        raiz = Path(folder)
        if not raiz.is_dir():
            raise EditorSuiteError("FOLDER_NOT_FOUND", "Pasta nao encontrada.", 404)
        candidatos: Dict[str, Path] = {}
        for caminho in raiz.rglob("*"):
            if caminho.is_file():
                candidatos.setdefault(caminho.name.lower(), caminho)
        with self.lock:
            project = self._load_project(project_id)
            project_dir = self._project_dir(project_id)
            pendentes = []
            for asset in project.get("assets", []):
                rel = str(asset.get("relativePath") or "")
                if rel and (project_dir / rel).is_file():
                    continue
                achado = candidatos.get(Path(str(asset.get("name") or "")).name.lower())
                if achado is not None:
                    pendentes.append((str(asset.get("assetId") or ""), achado))
        relinkados = []
        for asset_id, achado in pendentes:
            try:
                self.relink_media(
                    project_id,
                    asset_id,
                    AssetRelink(
                        expectedRevision=int(
                            self.get_project(project_id).get("revision") or 0
                        ),
                        path=str(achado),
                    ),
                )
                relinkados.append({"assetId": asset_id, "path": str(achado)})
            except EditorSuiteError:
                continue
        return {"relinked": relinkados, "count": len(relinkados)}

    # -- midia offline / relink (140/141) --------------------------------
    def offline_media(self, project_id: str) -> Dict[str, Any]:
        with self.lock:
            project = self._load_project(project_id)
            project_dir = self._project_dir(project_id)
            itens = []
            for asset in project.get("assets", []):
                rel = str(asset.get("relativePath") or "")
                caminho = (project_dir / rel) if rel else None
                if not (caminho and caminho.is_file()):
                    itens.append(
                        {
                            "assetId": str(asset.get("assetId") or ""),
                            "name": str(asset.get("name") or ""),
                            "relativePath": rel,
                        }
                    )
            return {"items": itens, "count": len(itens)}

    def remove_unused_media(
        self, project_id: str, spec: MediaRemoveUnused
    ) -> Dict[str, Any]:
        """Item 280: tira da biblioteca os assets que nenhum clipe usa.

        Nao apaga os arquivos do disco: so desfaz a referencia no projeto
        (apagar arquivo e o Consolidate/Project Manager, item 279)."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            from .asset_usage import used_asset_ids
            usados=used_asset_ids(project)
            orfaos = [
                str(asset.get("assetId") or "")
                for asset in project.get("assets", [])
                if str(asset.get("assetId") or "") not in usados
            ]
            if spec.dryRun:
                return {"removed": orfaos, "count": len(orfaos), "dryRun": True}
            project["assets"] = [
                asset
                for asset in project.get("assets", [])
                if str(asset.get("assetId") or "") in usados
            ]
            saved = self._save_project(project)
        return {
            "removed": orfaos,
            "count": len(orfaos),
            "dryRun": False,
            "project": self._decorate_project(saved),
        }

    def cache_info(self, project_id: str = "") -> Dict[str, Any]:
        """Item 359: tamanho/contagem dos caches de midia."""
        raiz = self.root.parent / "cache"

        def _medir(pasta: Path, *, recursive=False) -> Dict[str, Any]:
            count = size = 0
            if pasta.is_dir():
                for arquivo in (pasta.rglob("*") if recursive else pasta.iterdir()):
                    try:
                        if arquivo.is_file():
                            size += arquivo.stat().st_size
                            count += 1
                    except OSError:
                        # Um render pode substituir/podar o cache durante a medição.
                        continue
            return {"count": count, "bytes": size}

        info = {
            "thumbnails": _medir(raiz / "thumbnails"),
            "waveforms": _medir(raiz / "waveforms"),
        }
        proxies = []
        if project_id:
            pdir = self._project_dir(project_id) / "proxies"
            proxies = (
                [f for f in pdir.glob("*.mp4") if f.is_file()] if pdir.is_dir() else []
            )
        info["proxies"] = {
            "count": len(proxies),
            "bytes": sum(f.stat().st_size for f in proxies),
        }
        info["previews"] = (_medir(self._project_dir(project_id) / "preview", recursive=True)
                            if project_id else {"count": 0, "bytes": 0})
        return {"cache": info}

    def clear_cache(self, project_id: str, spec: CacheClear) -> Dict[str, Any]:
        """Item 359: apaga miniaturas/waveforms/proxies do projeto."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            project_dir = self._project_dir(project_id)
            raiz = self.root.parent / "cache"
            escopo = str(spec.scope or "all")
            removidos = 0

            def _limpar(pasta: Path) -> None:
                nonlocal removidos
                if not pasta.is_dir():
                    return
                for arquivo in pasta.iterdir():
                    if arquivo.is_file():
                        arquivo.unlink(missing_ok=True)
                        removidos += 1

            if escopo in ("thumbnails", "all"):
                _limpar(raiz / "thumbnails")
            if escopo in ("waveforms", "all"):
                _limpar(raiz / "waveforms")
            if escopo in ("proxies", "all"):
                proxies_dir = project_dir / "proxies"
                if proxies_dir.is_dir():
                    for arquivo in proxies_dir.glob("*.mp4"):
                        arquivo.unlink(missing_ok=True)
                        removidos += 1
                for asset in project.get("assets", []):
                    asset.pop("proxyPath", None)
                self._save_project(project)
        return {"removed": removidos, "scope": escopo}

    def relink_media(
        self, project_id: str, asset_id: str, spec: AssetRelink, *,
        cancel_event: Event | None = None,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> Dict[str, Any]:
        from .media_relink import relink_media
        return relink_media(self, project_id, asset_id, spec,
            cancel_event=cancel_event, progress_callback=progress_callback)
