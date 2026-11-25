"""SettingsController — configuracao via `config.py` existente (FASE 3).

Usado pelo SetupWizard (primeira execucao) e futuro Settings.qml.
Nunca expoe a chave completa ao QML (usa `public_dict()` do core).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import threading
from dataclasses import replace

from PySide6.QtCore import Property, QObject, Signal, Slot, Qt

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

import config as config_module  # noqa: E402


class SettingsController(QObject):
    """Ponte QML <-> config persistente (`dados/config.json`)."""

    settingsChanged = Signal()
    errorOccurred = Signal(str)
    verificationChanged = Signal()
    _verificationFinished = Signal(int, object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._managed_dsh = None
        self._verification_generation = 0
        self._verification_busy = False
        self._verification = {'state':'unknown', 'ok':False, 'message':'Conexão ainda não verificada.'}
        self._verificationFinished.connect(self._finishVerification, Qt.ConnectionType.QueuedConnection)

    @Slot(result='QVariantMap')
    def aiVerification(self):
        return {**self._verification, 'busy':self._verification_busy}

    @Slot()
    def invalidateAiVerification(self):
        self._verification_generation += 1
        self._verification = {'state':'unknown', 'ok':False, 'message':'Configuração alterada; verifique a conexão novamente.'}
        self.verificationChanged.emit()

    @Slot(int, object)
    def _finishVerification(self, generation, report):
        self._verification_busy = False
        if generation == self._verification_generation:
            self._verification = report
        self.verificationChanged.emit()

    @Slot(str, str, str, str, str, result=bool)
    def verifyAi(self, mode, provider, base_url, api_key, model):
        if self._verification_busy:
            return False
        self.invalidateAiVerification()
        generation = self._verification_generation
        try:
            from app.log_safety import register_secret
            key = str(api_key or '').strip()
            if not key:
                saved = self._matching_ai(provider, base_url)
                key = saved.api_key if saved is not None else ''
                if not key and provider == 'dsh' and self._managed_dsh and self._managed_dsh['baseUrl'].rstrip('/') == str(base_url).rstrip('/'):
                    key = self._managed_dsh['apiKey']
            register_secret(key)
            current = config_module.load_config().ai
            draft = replace(current, mode=str(mode),provider=str(provider),base_url=str(base_url),
                            api_key=key,model=str(model),temperature=0,max_tokens=96,think=False)
        except Exception:
            self._verification = {'state':'error','ok':False,'message':'Não foi possível preparar a verificação.'}
            self.verificationChanged.emit()
            return False
        self._verification_busy = True
        self._verification = {'state':'checking','ok':False,'message':'Verificando o modelo; nenhum projeto ou mídia será enviado.'}
        self.verificationChanged.emit()

        def worker():
            try:
                from provider_readiness import verify_readiness
                report = verify_readiness(draft)
            except Exception:
                report = {'state':'error','ok':False,'message':'Não foi possível concluir a verificação.'}
            try:self._verificationFinished.emit(generation, report)
            except RuntimeError:pass  # Dialog/controller already destroyed.

        try:
            threading.Thread(target=worker,daemon=True,name='pemara-provider-verification').start()
        except RuntimeError:
            self._finishVerification(generation,{'state':'error','ok':False,'message':'Não foi possível iniciar a verificação.'})
            return False
        return True

    @Slot(result=bool)
    def isConfigured(self) -> bool:
        try:
            return bool(config_module.is_configured())
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(result="QVariantMap")
    def currentSettings(self) -> dict:
        """AI (chave mascarada) + midia + flags. Seguro para o QML."""
        try:
            config = config_module.load_config()
            data = config.public_dict()
            full = config.to_dict()
            data["media"] = full["media"]
            data["ui"] = full["ui"]
            return data
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}

    def _get_text_scale(self) -> float:
        try:
            return float(config_module.load_config().ui.text_scale)
        except Exception:
            return 1.0

    textScale = Property(float, _get_text_scale, notify=settingsChanged)

    @Slot(float, result=bool)
    def saveUi(self, text_scale: float) -> bool:
        try:
            scale = float(text_scale)
        except (TypeError, ValueError, OverflowError):
            self.errorOccurred.emit("Escala de texto inválida (use entre 90% e 150%).")
            return False
        if not math.isfinite(scale) or not (0.9 <= scale <= 1.5):
            self.errorOccurred.emit("Escala de texto inválida (use entre 90% e 150%).")
            return False
        try:
            config_module.update_config(ui={"text_scale": round(scale, 2)})
            self.settingsChanged.emit()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(result="QVariantMap")
    def storageInfo(self) -> dict:
        """Caminhos de dados (projetos, config, logs, cache)."""
        try:
            from app.paths import describe

            return describe()
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {}

    @Slot(result="QVariantList")
    def providerCatalog(self) -> list:
        """Catalogo de provedores conhecidos (locais primeiro, depois nuvem).

        O QML usa isto para montar a lista de provedores em vez de deixar o
        usuario digitar `openai`/`ollama` num campo de texto livre.
        """
        try:
            from providers import list_providers

            return list_providers()
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return []

    @Slot(int, result="QVariantList")
    def detectLocalServers(self, timeout_ms: int = 2000) -> list:
        """Sonda a maquina e devolve os servidores de IA locais que respondem.

        Cada item traz `provider`, `baseUrl`, `label` e `models` (ja prontos
        para o usuario escolher). Inclui servidor vivo SEM modelo baixado —
        assim o assistente consegue dizer "achei o Ollama, falta baixar um
        modelo" em vez do inutil "nada encontrado".
        """
        try:
            from providers import detect_local_servers

            segundos = max(1, min(int(timeout_ms or 2000), 15000)) / 1000.0
            return detect_local_servers(timeout=int(segundos), include_empty=True)
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return []

    @Slot(str, str, str, result="QVariantList")
    def listModels(self, provider: str, base_url: str, api_key: str) -> list:
        """Modelos de um provedor (botao "atualizar" do assistente).

        Serve tambem para a nuvem: o catalogo traz uma lista estatica, e isto
        consulta o servidor de verdade quando ha chave.
        """
        try:
            from providers import build_provider

            key = str(api_key or "").strip()
            if not key:
                if self._managed_dsh and self._managed_dsh['baseUrl'].rstrip('/') == str(base_url).rstrip('/') and provider == 'dsh':
                    key = self._managed_dsh['apiKey']
                saved = self._matching_ai(provider, base_url)
                if not key:
                    key = saved.api_key if saved is not None else ""

            settings = config_module.AiSettings(
                mode="local",
                provider=str(provider or "ollama"),
                base_url=str(base_url or ""),
                api_key=key,
            )
            return list(build_provider(settings).list_models(timeout=8))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return []

    @Slot(result="QVariantMap")
    def connectManagedDsh(self) -> dict:
        try:
            from ofm_runtime import ensure_service
            self._managed_dsh = ensure_service()
            return {'ok': True, 'baseUrl': self._managed_dsh['baseUrl']}
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return {'ok': False}

    def _matching_ai(self, provider: str, base_url: str):
        saved = config_module.load_config().ai
        if (saved.provider == str(provider or "").strip()
                and saved.base_url.rstrip("/") == str(base_url or "").strip().rstrip("/")):
            return saved
        return None

    @Slot(str, str, str, str, str, result=bool)
    def saveAi(self, mode: str, provider: str, base_url: str, api_key: str, model: str) -> bool:
        """Grava IA. `mode`: local | cloud | none. Chave vazia preserva a atual."""
        mode = str(mode or "").strip()
        from app.log_safety import register_secret
        register_secret(api_key)
        if not str(api_key or '').strip() and provider == 'dsh' and self._managed_dsh:
            if self._managed_dsh['baseUrl'].rstrip('/') == str(base_url).rstrip('/'):
                api_key = self._managed_dsh['apiKey']
        if mode not in ("local", "cloud", "none"):
            self.errorOccurred.emit("Modo de IA invalido.")
            return False
        register_secret(api_key)
        if mode == "cloud" and not str(api_key or "").strip():
            try:
                saved = self._matching_ai(provider, base_url)
                has = saved is not None and bool(saved.api_key)
            except Exception:
                has = False
            if not has:
                self.errorOccurred.emit("Informe a chave da nuvem.")
                return False
        try:
            changes: dict[str, Any] = {
                "ai": {
                    "mode": mode,
                    "provider": str(provider or "ollama")[:40],
                    "base_url": str(base_url or "")[:400],
                    "model": str(model or "")[:120],
                }
            }
            if str(api_key or "").strip():
                changes["ai"]["api_key"] = str(api_key).strip()[:400]
            config_module.update_config(initialized=True, **changes)
            self.invalidateAiVerification()
            self.settingsChanged.emit()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(str, str, str, float, result=bool)
    def saveMedia(self, container: str, encoder: str, resolution: str, fps: float) -> bool:
        """Defaults de exportacao (secao 71 do plano)."""
        if container not in ("mp4", "mkv", "mov"):
            self.errorOccurred.emit("Container invalido.")
            return False
        if encoder not in ("cpu", "nvenc"):
            self.errorOccurred.emit("Encoder invalido.")
            return False
        try:
            config_module.update_config(
                media={
                    "default_container": container,
                    "default_encoder": encoder,
                    "default_resolution": str(resolution or "1920x1080")[:16],
                    "default_fps": float(fps or 30.0),
                }
            )
            self.settingsChanged.emit()
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
