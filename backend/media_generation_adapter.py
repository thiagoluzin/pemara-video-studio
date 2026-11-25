"""P396: adaptador opcional de geração/extensão de mídia.

Regras deste módulo (contrato do critério):

* desligado por padrão — nenhuma capacidade é anunciada nem requisitada
  enquanto o usuário não optar explicitamente por ``enabled=True``;
* cada capacidade só é oferecida se o provedor a declarar no catálogo;
* disponibilidade é observada, nunca deduzida da existência de um adaptador;
* cancelamento é cooperativo e não publica arquivo parcial;
* importação exige arquivo real, legível e não vazio — falha nunca cria clipe.

Nenhuma chamada de rede acontece neste módulo. A entrega de mídia é feita por
quem chama, através de ``publish``, com o arquivo já gravado em disco.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

from providers import CATALOG

CAPABILITIES = (
    "imageGeneration",
    "videoGeneration",
    "voiceGeneration",
)


@dataclass
class GenerationRequest:
    capability: str
    prompt: str
    output_path: Path
    provider: str = ""
    model: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GenerationResult:
    ok: bool
    state: str
    capability: str = ""
    path: str = ""
    sha256: str = ""
    bytes: int = 0
    source: str = ""
    asset_id: str = ""
    cancelled: bool = False
    message: str = ""

    def as_dict(self) -> Dict[str, Any]:
        payload = {
            "ok": self.ok, "state": self.state, "capability": self.capability,
            "path": self.path, "sha256": self.sha256, "bytes": self.bytes,
            "source": self.source, "cancelled": self.cancelled, "message": self.message,
        }
        if self.asset_id:
            payload["assetId"] = self.asset_id
        return payload


class MediaGenerationAdapter:
    """Adaptador opt-in; não é habilitado só por existir no código."""

    def __init__(self, *, enabled: bool = False, provider: str = "",
                 capabilities: Optional[List[str]] = None) -> None:
        self.enabled = bool(enabled)
        self.provider = str(provider or "")
        self._declared = set(capabilities or ())

    @classmethod
    def from_provider(cls, provider_id: str, *, enabled: bool = False) -> "MediaGenerationAdapter":
        info = CATALOG.get(str(provider_id))
        declared = [key for key in CAPABILITIES if info and getattr(info, key, False)]
        return cls(enabled=enabled, provider=str(provider_id), capabilities=declared)

    def capabilities(self) -> Dict[str, bool]:
        """Capacidades anunciadas: nenhuma enquanto o adaptador estiver desligado."""
        if not self.enabled:
            return {key: False for key in CAPABILITIES}
        return {key: key in self._declared for key in CAPABILITIES}

    def availability(self, *, reachable: Optional[bool] = None) -> Dict[str, Any]:
        """Disponibilidade observada nunca é inferida do catálogo."""
        caps = self.capabilities()
        offered = [key for key, value in caps.items() if value]
        if not self.enabled:
            state = "disabled"
        elif not offered:
            state = "unsupported"
        elif reachable is None:
            state = "unknown"
        elif reachable:
            state = "available"
        else:
            state = "unavailable"
        return {
            "state": state, "enabled": self.enabled, "provider": self.provider,
            "capabilities": caps, "offered": offered,
            "checkedAt": datetime.now(timezone.utc).isoformat(),
            "message": {
                "disabled": "Geração de mídia desligada; ative explicitamente para usar.",
                "unsupported": "O provedor não declara capacidade de geração de mídia.",
                "unknown": "Capacidade declarada; disponibilidade ainda não verificada.",
                "available": "Provedor respondeu e declarou a capacidade.",
                "unavailable": "Provedor não respondeu; nenhuma geração foi iniciada.",
            }[state],
        }

    def generate(self, request: GenerationRequest, *, producer: Callable[[Path, Callable[[], bool]], Any],
                 cancel_event: Optional[Callable[[], bool]] = None,
                 importer: Optional[Callable[[Path], Mapping[str, Any]]] = None) -> GenerationResult:
        """Chama ``producer(path, is_cancelled)`` e publica só se o arquivo for real."""
        cancelled = cancel_event or (lambda: False)
        if not self.enabled:
            return GenerationResult(ok=False, state="disabled", capability=request.capability,
                                    message="Adaptador desligado; nenhuma mídia foi gerada.")
        if request.capability not in self.capabilities() or not self.capabilities()[request.capability]:
            return GenerationResult(ok=False, state="unsupported", capability=request.capability,
                                    message="O provedor não oferece esta capacidade.")
        if not request.prompt.strip():
            return GenerationResult(ok=False, state="invalid_request", capability=request.capability,
                                    message="Pedido vazio; nenhuma mídia foi gerada.")
        if cancelled():
            return GenerationResult(ok=False, state="cancelled", capability=request.capability,
                                    cancelled=True, message="Cancelado antes do início.")
        path = Path(request.output_path)
        if not path.parent.is_dir():
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                return GenerationResult(ok=False, state="io_error", capability=request.capability,
                                        message=str(exc)[:300])
        try:
            producer(path, cancelled)
        except Exception as exc:  # falha do produtor nunca vira clipe vazio
            if path.exists():
                try:
                    path.unlink()
                except OSError:
                    pass
            return GenerationResult(ok=False, state="cancelled" if cancelled() else "failed",
                                    capability=request.capability, cancelled=cancelled(),
                                    message=str(exc)[:300])
        if cancelled():
            if path.exists():
                try:
                    path.unlink()
                except OSError:
                    pass
            return GenerationResult(ok=False, state="cancelled", capability=request.capability,
                                    cancelled=True, message="Cancelado; arquivo parcial descartado.")
        return self.publish(request, path, importer=importer)

    def import_into_project(
        self,
        suite: Any,
        project_id: str,
        request: GenerationRequest,
        *,
        producer: Callable[[Path, Callable[[], bool]], Any],
        cancel_event: Optional[Callable[[], bool]] = None,
    ) -> GenerationResult:
        """Gera mídia e importa no projeto como asset real via ``suite.add_local_file``."""
        return self.generate(
            request,
            producer=producer,
            cancel_event=cancel_event,
            importer=lambda media_path: suite.add_local_file(project_id, media_path),
        )

    def publish(
        self,
        request: GenerationRequest,
        path: Path,
        *,
        importer: Optional[Callable[[Path], Mapping[str, Any]]] = None,
    ) -> GenerationResult:
        """Importa mídia real. Nada é publicado se o arquivo não existir/estiver vazio."""
        try:
            path = Path(path)
            if not path.is_file() or path.stat().st_size <= 0:
                return GenerationResult(ok=False, state="no_media", capability=request.capability,
                                        message="O provedor não entregou um arquivo de mídia válido.")
            resolved = path.resolve()
            digest = hashlib.sha256()
            with resolved.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            asset_id = ""
            if importer is not None:
                try:
                    imported = importer(resolved)
                    if isinstance(imported, Mapping):
                        asset_id = str(imported.get("assetId") or "")
                except Exception as exc:
                    return GenerationResult(
                        ok=False, state="import_failed", capability=request.capability,
                        path=str(resolved), sha256=digest.hexdigest(),
                        bytes=resolved.stat().st_size,
                        source=request.metadata.get("source", self.provider),
                        message=str(exc)[:300],
                    )
            return GenerationResult(
                ok=True, state="published", capability=request.capability,
                path=str(resolved), sha256=digest.hexdigest(),
                bytes=resolved.stat().st_size, source=request.metadata.get("source", self.provider),
                asset_id=asset_id,
                message="Mídia real publicada como asset.",
            )
        except OSError as exc:
            return GenerationResult(ok=False, state="io_error", capability=request.capability,
                                    message=str(exc)[:300])
