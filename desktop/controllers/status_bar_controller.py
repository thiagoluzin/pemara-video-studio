"""StatusBarController — barra de estado (item 412 do plano).

Mostra o que a janela inteira precisa saber sem abrir dialogo: resolucao e
FPS do projeto, estado do proxy, GPU detectada e tamanho do cache. O estado
de RENDER nao mora aqui (e do ExportController, ligado direto no QML).

Regra de custo: tudo aqui e leitura de JSON/arquivos, com uma excecao —
`provisioning.gpu_profile()` chama `nvidia-smi`/WMI, entao roda UMA vez so
e fica em cache; a barra nunca refaz a son da GPU a cada tick.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

from desktop.polling import poll_interval


def _formatar_bytes(quantidade: float) -> str:
    """Bytes -> texto curto da barra (KB/MB/GB, uma casa decimal)."""
    valor = max(0.0, float(quantidade or 0.0))
    for sufixo, divisor in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024.0)):
        if valor >= divisor:
            return f"{valor / divisor:.1f} {sufixo}"
    return f"{int(valor)} B"


class StatusBarController(QObject):
    """Le o projeto/core e publica textos prontos para a barra de estado."""

    projectChanged = Signal()
    statusChanged = Signal()

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._project_id = ""
        self._resolution = ""
        self._fps = ""
        self._proxy = ""
        self._cache = ""
        self._gpu = ""
        self._gpu_sonda: str | None = None  # None = ainda nao sondou
        self._poller = QTimer(self)
        self._poller.setInterval(poll_interval(3000))
        self._poller.timeout.connect(self.refresh)

    # -- projeto ------------------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, value: str) -> None:
        value = str(value or "")
        if value != self._project_id:
            self._project_id = value
            self.projectChanged.emit()
            self.refresh()

    projectId = Property(str, _get_project_id, _set_project_id, notify=projectChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    # -- textos da barra ----------------------------------------------
    def _get_resolution(self) -> str:
        return self._resolution

    def _get_fps(self) -> str:
        return self._fps

    def _get_proxy(self) -> str:
        return self._proxy

    def _get_cache(self) -> str:
        return self._cache

    def _get_gpu(self) -> str:
        return self._gpu

    resolution = Property(str, _get_resolution, notify=statusChanged)
    fps = Property(str, _get_fps, notify=statusChanged)
    proxy = Property(str, _get_proxy, notify=statusChanged)
    cache = Property(str, _get_cache, notify=statusChanged)
    gpu = Property(str, _get_gpu, notify=statusChanged)

    # -- leitura ------------------------------------------------------
    @Slot()
    def refresh(self) -> None:
        """Relê projeto, proxy e cache; a GPU so e sondada na primeira vez."""
        if not self._project_id:
            self._resolution = self._fps = self._proxy = self._cache = ""
            self._poller.stop()
            self.statusChanged.emit()
            return
        try:
            project = self._suite.get_project(self._project_id)
        except Exception:  # noqa: BLE001 - projeto aberto por outra instancia
            return
        settings = project.get("settings") if isinstance(project.get("settings"), dict) else {}
        largura = int(settings.get("width") or 0)
        altura = int(settings.get("height") or 0)
        self._resolution = f"{largura}x{altura}" if largura and altura else ""
        try:
            taxa = float(settings.get("fps") or 0.0)
        except (TypeError, ValueError):
            taxa = 0.0
        self._fps = f"{taxa:g} fps" if taxa > 0 else ""

        videos = [
            item
            for item in project.get("assets") or []
            if str(item.get("kind") or "") in {"video", "image"}
        ]
        com_proxy = [item for item in videos if str(item.get("proxyPath") or "")]
        if not videos:
            self._proxy = ""
        elif not com_proxy:
            self._proxy = "Proxy: sem"
        elif len(com_proxy) == len(videos):
            self._proxy = f"Proxy: {len(videos)}/{len(videos)}"
        else:
            self._proxy = f"Proxy: {len(com_proxy)}/{len(videos)}"

        try:
            info = self._suite.cache_info(self._project_id)
            cache = info.get("cache") or {}
            total = sum(
                float((cache.get(chave) or {}).get("bytes") or 0.0)
                for chave in ("thumbnails", "waveforms", "proxies", "previews")
            )
            self._cache = f"Cache: {_formatar_bytes(total)}"
        except Exception:  # noqa: BLE001 - cache e acessorio
            self._cache = ""

        if self._gpu_sonda is None:
            self._gpu_sonda = self._sondar_gpu()
            self._gpu = self._gpu_sonda
        if not self._poller.isActive():
            self._poller.start()
        self.statusChanged.emit()

    def _sondar_gpu(self) -> str:
        """`nvidia-smi`/WMI uma unica vez (caro demais para cada tick)."""
        try:
            import provisioning

            perfil = provisioning.gpu_profile()
            nome = str(perfil.get("name") or "").strip()
            if not nome:
                return "GPU: CPU"
            try:
                vram = float(perfil.get("vramGb") or 0.0)
            except (TypeError, ValueError):
                vram = 0.0
            return f"GPU: {nome}" + (f" · {vram:.0f} GB" if vram > 0 else "")
        except Exception:  # noqa: BLE001 - sonda nunca derruba a barra
            return "GPU: -"
