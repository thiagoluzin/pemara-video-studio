"""Vitrine de recursos que a interface consulta."""

from __future__ import annotations

from .common import *  # noqa: F401,F403

__all__ = ["CapabilitiesMixin"]


class CapabilitiesMixin:
    def nvenc_status(self,*,wait=False,refresh=False):
        from .encoder_probe import NvencProbe
        with self.lock:
            if not hasattr(self,'_nvenc_probe') or self._nvenc_probe.ffmpeg!=self.ffmpeg:
                self._nvenc_probe=NvencProbe(self.job_service,self.ffmpeg)
            probe=self._nvenc_probe
        return probe.read(wait=wait,refresh=refresh)

    def export_self_test(self, encoder: str = "libx264") -> Dict[str, Any]:
        """Item 418: renderiza um clipe de teste e valida com o FFprobe."""
        from .selftest import run_export_self_test

        pasta = self.root.parent / "work" / "self_test"
        try:
            return run_export_self_test(self.ffmpeg, self.ffprobe, pasta, encoder)
        except Exception as exc:  # noqa: BLE001 - diagnostico nunca derruba
            return {
                "ok": False,
                "encoder": encoder,
                "steps": [{"step": "start", "ok": False, "detail": str(exc)[:200]}],
                "output": "",
            }

    def capabilities(self) -> Dict[str, Any]:
        chatterbox_python = self._chatterbox_python()
        chatterbox_readiness = (
            self._chatterbox_gpu_status(release_idle=False)
            if chatterbox_python
            else None
        )
        system_voices = self._system_voices()
        models = self._ollama_models()
        whisper_models = self._offline_whisper_models()
        try:
            faster_whisper_installed = (
                importlib.util.find_spec("faster_whisper") is not None
            )
        except (ImportError, ValueError):
            faster_whisper_installed = False
        configured_model = os.environ.get("MAESTRO_EDITOR_LLM_MODEL", "").strip()
        default_model = next(
            (
                item
                for item in (
                    configured_model,
                    "qwen3.5:4b",
                    "qwen3:4b",
                    "gemma3:4b",
                )
                if item and item in models
            ),
            models[0] if models else "",
        )
        disk = shutil.disk_usage(self.root)
        nvenc=self.nvenc_status()
        return {
            "ok": True,
            "editor": {
                "ffmpeg": bool(shutil.which(self.ffmpeg) or Path(self.ffmpeg).is_file()),
                "ffprobe": bool(shutil.which(self.ffprobe) or Path(self.ffprobe).is_file()),
                "drawtext": self._ffmpeg_has_filter("drawtext"),
                "nvenc": nvenc['available'],
                "nvencStatus": nvenc,
                "defaultEncoder": "cpu",
                # Item 19: interpolacao de quadros. O "ai" nao tem modelo
                # embarcado: a UI nao deve oferece-lo.
                "timeInterpolation": {
                    "sampling": True,
                    "blending": self._ffmpeg_has_filter("minterpolate"),
                    "opticalFlow": self._ffmpeg_has_filter("minterpolate"),
                    "ai": False,
                },
            },
            "voice": {
                "recommended": "chatterbox_multilingual_v3",
                "chatterbox": {
                    "installed": bool(chatterbox_python),
                    "supportsVoiceClone": bool(chatterbox_python),
                    "languages": ["pt", "en", "es", "fr", "de", "it"],
                    "previewMaxCharacters": VOICE_PREVIEW_MAX_CHARS,
                    "readiness": chatterbox_readiness,
                },
                "system": {
                    "installed": bool(system_voices),
                    "voices": system_voices,
                    "supportsVoiceClone": False,
                },
                "elevenlabs": self._elevenlabs_capabilities(),
                "profiles": self.list_voice_profiles(),
            },
            "assistant": {
                "ollama": bool(models),
                "models": models,
                "defaultModel": default_model,
            },
            "captions": {
                "offlineCpuAsr": bool(faster_whisper_installed and whisper_models),
                "engine": "faster-whisper",
                "device": "cpu",
                "computeType": "int8",
                "model": whisper_models[0]["name"] if whisper_models else "",
                "models": [item["name"] for item in whisper_models],
                "downloadsDisabled": True,
            },
            "storage": {
                "freeBytes": disk.free,
                "totalBytes": disk.total,
                "lowSpace": disk.free < 15 * 1024 * 1024 * 1024,
                "neuralVoiceInstallRecommended": disk.free >= 15 * 1024 * 1024 * 1024,
            },
        }
