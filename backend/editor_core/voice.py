"""Voz: perfis, SAPI, Chatterbox, ElevenLabs."""

from __future__ import annotations

from typing import Mapping
import array
import math
import wave

from .common import *  # noqa: F401,F403

__all__ = ["VoiceMixin"]

# ---------------------------------------------------------------------------
# Construtores puros: montam argumentos sem tocar em disco, rede ou subprocesso.
#
# `_voice_worker` chegou a 410 linhas porque cada motor (Chatterbox,
# ElevenLabs, SAPI) montava o proprio comando no meio da orquestracao —
# e o unico jeito de testar era gerar audio de verdade. Aqui eles sao
# funcoes puras: recebem spec, devolvem argumentos. E o mesmo truque que
# ja deu certo em render_graph.py.
# ---------------------------------------------------------------------------

SYSTEM_TTS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SelectVoice($env:PEMARA_TTS_VOICE)
$s.Rate = [int]$env:PEMARA_TTS_RATE
$s.Volume = 100
$s.SetOutputToWaveFile($env:PEMARA_TTS_OUTPUT)
$text = [IO.File]::ReadAllText($env:PEMARA_TTS_TEXT, [Text.Encoding]::UTF8)
$s.Speak($text)
$s.Dispose()
"""


def _system_tts_rate(speed: float) -> int:
    """Converte speed (~0..2) no Rate (-10..10) que o SAPI do Windows aceita."""
    return max(-10, min(10, int(round((speed - 1.0) * 10))))


def _chatterbox_default_cache() -> Path:
    return Path(__file__).resolve().parents[2] / "ferramentas" / "chatterbox" / "model-cache"


def _chatterbox_cache_env(base_env: Mapping[str, str], cache_root: Path) -> Dict[str, str]:
    """Redireciona os caches de modelo para fora do projeto."""
    env = dict(base_env)
    env["HF_HOME"] = str(cache_root / "huggingface")
    env["HF_HUB_CACHE"] = str(cache_root / "huggingface" / "hub")
    env["HUGGINGFACE_HUB_CACHE"] = str(cache_root / "huggingface" / "hub")
    env["TORCH_HOME"] = str(cache_root / "torch")
    return env


def _build_chatterbox_invocation(
    *,
    python: str,
    worker: Path,
    text_path: Path,
    raw_output: Path,
    spec: Dict[str, Any],
    reference: Optional[Path] = None,
) -> tuple[list[str], Dict[str, str]]:
    """Comando + env do Chatterbox local. Puro: nao executa nada."""
    controls = _local_voice_controls(spec)
    cmd = [
        python,
        str(worker),
        "--text-file",
        str(text_path),
        "--output",
        str(raw_output),
        "--language",
        str(spec.get("language") or "pt"),
        "--device",
        os.environ.get("MAESTRO_CHATTERBOX_DEVICE", "cuda"),
        "--exaggeration",
        str(controls["exaggeration"]),
        "--cfg-weight",
        str(controls["cfg_weight"]),
        "--temperature",
        str(controls["temperature"]),
        "--repetition-penalty",
        str(controls["repetition_penalty"]),
        "--min-p",
        str(controls["min_p"]),
        "--top-p",
        str(controls["top_p"]),
    ]
    if reference is not None:
        cmd.extend(["--reference", str(reference)])
    cache_root = Path(
        os.environ.get("MAESTRO_NEURAL_CACHE", str(_chatterbox_default_cache()))
    )
    return cmd, _chatterbox_cache_env(os.environ, cache_root)


def _build_system_tts_invocation(
    *,
    voice: str,
    rate: int,
    text_path: Path,
    raw_output: Path,
    base_env: Optional[Mapping[str, str]] = None,
) -> tuple[list[str], Dict[str, str]]:
    """Comando + env do SAPI do Windows. Puro: nao executa nada."""
    env = dict(os.environ if base_env is None else base_env)
    env.update(
        {
            "PEMARA_TTS_VOICE": voice,
            "PEMARA_TTS_RATE": str(rate),
            "PEMARA_TTS_OUTPUT": str(raw_output),
            "PEMARA_TTS_TEXT": str(text_path),
        }
    )
    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle",
        "Hidden",
        "-EncodedCommand",
        _powershell_encoded(SYSTEM_TTS_SCRIPT),
    ]
    return cmd, env


def _post_synth_speed(engine: str, spec: Dict[str, Any]) -> float:
    """Quanto acelerar DEPOIS da sintese.

    O Chatterbox recebe o speed de uma vez so. O ElevenLabs ja aplicou
    provider_speed na nuvem, entao o que sobra e a razao. Os outros
    motores nao aceitam speed: normaliza-se para 1.0.
    """
    requested = _float(spec.get("speed"), 1.0)
    if engine == "chatterbox":
        return requested
    if engine == "elevenlabs_cloud":
        provider_speed = _float(
            spec.get("voiceProvenance", {}).get("providerSpeed"), 1.0
        )
        # Guarda contra divisao por zero: o provedor pode devolver 0.
        return requested / provider_speed if provider_speed > 0 else requested
    return 1.0


def _build_voice_normalize_args(
    *,
    ffmpeg: str,
    raw_output: Path,
    final_output: Path,
    post_speed: float,
) -> list[str]:
    """Args do FFmpeg que normaliza o wav final. Puro: nao executa nada."""
    args = [ffmpeg, "-hide_banner", "-y", "-i", str(raw_output)]
    if abs(post_speed - 1.0) > 0.01:
        args.extend(["-filter:a", f"atempo={post_speed:.4f}"])
    args.extend(
        [
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            "-f",
            "wav",
            str(final_output),
        ]
    )
    return args


class VoiceMixin:
    def _voice_device_status(self,runtime,*,wait=False,refresh=False):
        from .voice_device import VoiceDeviceProbe
        python=str(runtime['pythonPath'])
        path=Path(python)
        try:
            if not path.is_file():raise FileNotFoundError
            info=path.stat()
        except OSError:
            return dict(available=False,state='unavailable',reason='O Python do motor de voz não está disponível.')
        key=(python,info.st_size,info.st_mtime_ns,os.environ.get('CUDA_VISIBLE_DEVICES',''))
        with self.lock:
            if not hasattr(self,'_voice_device_probes'):self._voice_device_probes={}
            probe=self._voice_device_probes.get(key)
            if probe is None:
                probe=VoiceDeviceProbe(self.job_service,python);self._voice_device_probes[key]=probe
        return probe.read(wait=wait,refresh=refresh)

    def refresh_voice_devices(self):
        with self.lock:probes=list(getattr(self,'_voice_device_probes',{}).values())
        for probe in probes:probe.read(refresh=True)
        return self.voice_workspace_state()

    def register_recording(self, project_id: str, source: Path, metadata: dict) -> dict:
        """Register a completed local take; recovery reuses the same immutable file."""
        with self.lock:
            project = self._load_project(project_id)
            candidates = [a for a in project['assets'] if a.get('name') == source.name
                          and a.get('size') == source.stat().st_size]
        asset = None
        for candidate in candidates:
            path, _ = self.asset_path(project_id, candidate['assetId'])
            if _sha256_file(path) == _sha256_file(source):
                asset = candidate
                break
        if asset is None:
            asset = self.add_local_file(project_id, source)
        details = {k: metadata[k] for k in ('sampleRate','channels','frames','timelineStart','alignmentMs','deviceName') if k in metadata}
        with self.lock:
            project = self._load_project(project_id)
            current = self._asset(project, asset['assetId'])
            if current.get('source') != 'voice-recording' or current.get('recording') != details:
                current.update(source='voice-recording', recording=details)
                self._save_project(project)
            return _clone(current)

    def save_voice_audio(self, project_id: str, asset_id: str, output_path: str,
                       *, overwrite: bool = False) -> dict:
        """Copy the generated WAV atomically without editing project/history."""
        source, asset = self.asset_path(project_id, asset_id)
        if (asset.get("kind") != "audio" or asset.get("mediaType") != "audio/wav"
                or not (str(asset.get("source") or "").startswith("tts:") or asset.get('source') in {'voice-conversion','voice-conversion-preview','voice-recording'})):
            raise ValueError("Selecione uma narração gerada pelo editor.")
        if not str(output_path).strip():
            raise ValueError("Escolha onde salvar a narração WAV.")
        destination = Path(output_path).expanduser()
        if destination.suffix.lower() != ".wav":
            raise ValueError("Salve a narração com a extensão .wav.")
        if destination.is_symlink():
            raise ValueError("Escolha um arquivo de destino que não seja um link.")
        destination = destination.parent.resolve(strict=True) / destination.name
        # A save-as must never replace assets, profiles, jobs or project metadata.
        if destination.is_relative_to(self.root.resolve()):
            raise ValueError("Escolha uma pasta fora dos dados internos do editor.")
        if destination.exists() and not overwrite:
            raise FileExistsError("O destino já existe. Confirme a substituição no seletor de arquivos.")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".pvs-voice-",
                                             suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                with source.open("rb") as audio:
                    shutil.copyfileobj(audio, stream, length=1024 * 1024)
                stream.flush()
                os.fsync(stream.fileno())
            if overwrite:
                os.replace(temporary, destination)
            else:
                # Exclusive publication: a competing file cannot be overwritten.
                os.link(temporary, destination)
            return {"projectId": project_id, "assetId": asset_id,
                    "outputPath": str(destination), "bytes": destination.stat().st_size}
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def voice_workspace_state(self) -> Dict[str, Any]:
        """Estado local da aba Voz, sem consultar provedores externos.

        Detectar um pacote nao comprova qualidade PT-BR. A clonagem so sera
        habilitada quando houver um adaptador brasileiro validado.
        """
        from .omnivoice_runtime import runtime_status
        cloning = runtime_status()
        from .voice_conversion_runtime import runtime_status as conversion_status
        conversion = conversion_status()
        checking=False
        if cloning['ready']:
            from .omnivoice_runtime import load_runtime
            runtime=load_runtime();device=self._voice_device_status(runtime)
            checking=checking or device['state']=='checking'
            if not device['available']:
                from .voice_cpu import cpu_admission
                try:cpu=cpu_admission(runtime,device)
                except EditorSuiteError as exc:cloning=dict(cloning,ready=False,message=str(exc))
                else:
                    cloning=dict(cloning,ready=bool(cpu),message='Geração local por CPU; pode levar vários minutos. Escolha um perfil de voz.' if cpu else runtime.get('cpuFallbackError') or device['reason'])
        if conversion['ready']:
            from .voice_conversion_runtime import load_runtime
            runtime=load_runtime();device=self._voice_device_status(runtime)
            checking=checking or device['state']=='checking'
            if not device['available']:
                from .voice_cpu import cpu_admission
                try:cpu=cpu_admission(runtime,device)
                except EditorSuiteError as exc:conversion=dict(conversion,ready=False,message=str(exc))
                else:conversion=dict(conversion,ready=bool(cpu),message='Conversão local por CPU disponível. Selecione uma pessoa falando.' if cpu else runtime.get('cpuFallbackError') or device['reason'])
        return {
            "deviceChecking":checking,
            "conversionReady": conversion['ready'],
            "conversionMessage": conversion['message'],
            "locale": "pt-BR",
            "profiles": [p for p in self.list_voice_profiles() if p.get("locale") == "pt-BR"],
            "systemVoices": self._system_voices(language="pt-BR"),
            "cloneReady": cloning["ready"],
            "cloneMessage": cloning["message"],
            "cloneEngine": "omnivoice",
        }

    def _elevenlabs_provider(self) -> ElevenLabsVoiceProvider:
        return ElevenLabsVoiceProvider(
            base_url=os.environ.get(
                "ELEVENLABS_API_BASE_URL",
                "https://api.elevenlabs.io",
            ).strip()
            or "https://api.elevenlabs.io",
            enable_logging=_env_bool("ELEVENLABS_ENABLE_LOGGING", True),
            timeout_seconds=_float(
                os.environ.get("ELEVENLABS_TIMEOUT_SECONDS"),
                60.0,
            ),
            max_retries=max(
                0,
                min(
                    5,
                    int(
                        _float(
                            os.environ.get("ELEVENLABS_MAX_RETRIES"),
                            2.0,
                        )
                    ),
                ),
            ),
        )

    def _elevenlabs_capabilities(self, *, refresh: bool = False) -> Dict[str, Any]:
        now = time.monotonic()
        with self.voice_provider_lock:
            cached = self._elevenlabs_capability_cache
            if (
                not refresh
                and isinstance(cached.get("value"), dict)
                and _float(cached.get("expiresAt"), 0.0) > now
            ):
                return _clone(cached["value"])

        feature_enabled = _env_bool("MAESTRO_VOICE_CLOUD_ENABLED", False)
        key_configured = bool(os.environ.get("ELEVENLABS_API_KEY", "").strip())
        default_voice_id = os.environ.get("ELEVENLABS_DEFAULT_VOICE_ID", "").strip()
        result: Dict[str, Any] = {
            "provider": "elevenlabs",
            "configured": key_configured,
            "enabled": False,
            "featureEnabled": feature_enabled,
            "status": "disabled" if not feature_enabled else "missing_key",
            "defaultVoiceId": default_voice_id,
            "defaultModelId": os.environ.get(
                "ELEVENLABS_TTS_MODEL_ID",
                "eleven_v3",
            ).strip()
            or "eleven_v3",
            "voices": [],
            "models": [
                {"modelId": "eleven_v3", "name": "Eleven v3 expressivo"},
                {
                    "modelId": "eleven_multilingual_v2",
                    "name": "Multilingual v2 estavel",
                },
                {"modelId": "eleven_flash_v2_5", "name": "Flash v2.5 preview"},
            ],
            "presets": [
                "expressive_v3",
                "stable_longform",
                "preview",
            ],
        }
        ttl = 300.0
        if feature_enabled and key_configured:
            try:
                provider = self._elevenlabs_provider()
                contract = provider.capabilities(include_remote=False)
                result["defaultModelId"] = contract["defaultModelId"]
                result["providerPresets"] = contract["presets"]
                voice_page = provider.list_voices(page_size=100)
                result["voices"] = voice_page["items"]
                remote_models = provider.list_models()["items"]
                tts_models = [
                    item
                    for item in remote_models
                    if item.get("canDoTextToSpeech") is not False
                ]
                if tts_models:
                    result["models"] = tts_models
                result["enabled"] = bool(default_voice_id or result["voices"])
                result["status"] = "ready" if result["enabled"] else "voice_required"
            except VoiceProviderError as exc:
                result["enabled"] = bool(default_voice_id)
                result["status"] = (
                    "degraded_default_voice"
                    if result["enabled"]
                    else "provider_unavailable"
                )
                result["error"] = {
                    "code": exc.code,
                    "retryable": exc.retryable,
                }
                ttl = 45.0
        with self.voice_provider_lock:
            self._elevenlabs_capability_cache = {
                "expiresAt": now + ttl,
                "value": _clone(result),
            }
        return result

    def _voice_profile_path(self, profile_id: str) -> Path:
        return self.voices_root / _safe_id(profile_id, "Voz") / "profile.json"

    def list_voice_profiles(self) -> List[Dict[str, Any]]:
        items = []
        with self.lock:
            for path in self.voices_root.glob("*/profile.json"):
                try:
                    profile = _read_json(path)
                except EditorSuiteError:
                    continue
                if profile.get("archived"):
                    continue
                profile.pop("referenceRelativePath", None)
                items.append(profile)
        items.sort(key=lambda item: str(item.get("createdAt") or ""), reverse=True)
        return items

    def update_voice_profile(self, profile_id: str, name: str, reference_text: str,
                             verified: bool, expected_revision: int) -> dict:
        """Edit metadata atomically; reference audio and generated assets stay intact."""
        safe_name = _safe_project_name(name)
        if not isinstance(reference_text, str) or len(reference_text) > 5000:
            raise EditorSuiteError("INVALID_REFERENCE_TEXT", "Use até 5000 caracteres na transcrição.", 422)
        text = " ".join(reference_text.split())
        if type(verified) is not bool or (verified and not text):
            raise EditorSuiteError("INVALID_REFERENCE_TEXT", "Confira uma transcrição não vazia.", 422)
        with self.lock:
            path = self._voice_profile_path(profile_id)
            profile = _read_json(path)
            if profile.get("archived"):
                raise EditorSuiteError("VOICE_PROFILE_NOT_FOUND", "Este perfil foi arquivado.", 404)
            if type(expected_revision) is not int or expected_revision != profile.get("profileRevision", 1):
                raise EditorSuiteError("VOICE_PROFILE_CONFLICT", "O perfil mudou. Atualize a lista antes de salvar.", 409)
            profile.update(name=safe_name, referenceText=text, referenceTextVerified=verified,
                           profileRevision=expected_revision + 1, updatedAt=_now_iso())
            _atomic_json(path, profile)
            public = _clone(profile)
            public.pop("referenceRelativePath", None)
            return public

    def archive_voice_profile(self, profile_id: str, expected_revision: int) -> dict:
        """Hide a profile without deleting its reference, cache, or existing narration."""
        with self.lock:
            path = self._voice_profile_path(profile_id)
            profile = _read_json(path)
            if type(expected_revision) is not int or expected_revision != profile.get("profileRevision", 1):
                raise EditorSuiteError("VOICE_PROFILE_CONFLICT", "O perfil mudou. Atualize a lista.", 409)
            if self._voice_gpu_job_id:
                try:
                    job = self.get_job(self._voice_gpu_job_id)
                except EditorSuiteError:
                    job = {}
                if job.get("status") in {"queued", "pending", "running", "canceling"}:
                    raise EditorSuiteError("VOICE_PROFILE_BUSY", "Aguarde ou cancele a geração antes de arquivar.", 409)
            profile.update(archived=True, profileRevision=expected_revision + 1, updatedAt=_now_iso())
            _atomic_json(path, profile)
            return {"voiceProfileId": profile_id, "archived": True}

    def transcribe_voice_reference(self, source: Path, *, sample_start: float = 0,
                                   sample_end: Optional[float] = None,
                                   audio_stream: int = 0) -> dict:
        """Transcribe the same selected interval/stream used to register a profile."""
        if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
            raise EditorSuiteError("INVALID_AUDIO_STREAM", "Selecione uma faixa de áudio válida.", 422)
        if (isinstance(sample_start, bool) or not isinstance(sample_start, (int, float))
                or not math.isfinite(sample_start) or sample_start < 0):
            raise EditorSuiteError("INVALID_VOICE_RANGE", "Início da amostra inválido.", 422)
        duration = float(self._probe(source)["duration"])
        end = min(duration, sample_start + 30) if sample_end is None else sample_end
        if (isinstance(end, bool) or not isinstance(end, (int, float)) or not math.isfinite(end)
                or end > duration + .001 or not 3 <= end - sample_start <= 30):
            raise EditorSuiteError("INVALID_VOICE_RANGE", "Escolha de 3 a 30 segundos dentro da amostra.", 422)
        with tempfile.TemporaryDirectory(dir=self.voices_root, prefix=".reference-transcript-") as temporary:
            normalized = Path(temporary) / "reference.wav"
            samples = round((end-sample_start) * 24000)
            result = subprocess.run([self.ffmpeg, "-v", "error",
                "-i", str(source), "-map", f"0:a:{audio_stream}",
                "-vn", "-ac", "1", "-ar", "24000", "-af",
                f"atrim=start={sample_start}:end={end},asetpts=PTS-STARTPTS,aresample=24000,apad=whole_len={samples},atrim=end_sample={samples},asetpts=N/SR/TB", str(normalized)],
                capture_output=True, timeout=90,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if result.returncode:
                raise EditorSuiteError("INVALID_VOICE_SAMPLE", "Não foi possível ler a faixa/trecho escolhidos.", 422)
            return self.transcribe_short_audio(normalized, language="pt", max_duration_seconds=30)

    def create_voice_profile(
        self,
        name: str,
        consent: bool,
        upload: UploadFile,
        *,
        locale: Optional[str] = None,
        reference_text: Optional[str] = None,
        reference_text_verified: bool = False,
        sample_start: float = 0.0,
        sample_end: Optional[float] = None,
        audio_stream: int = 0,
    ) -> Dict[str, Any]:
        if sample_start is None:
            upload.file.close()
            raise EditorSuiteError("INVALID_VOICE_RANGE", "Defina o início da amostra.", 422)
        for value in (sample_start, sample_end):
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                      or not math.isfinite(value) or value < 0):
                upload.file.close()
                raise EditorSuiteError("INVALID_VOICE_RANGE", "Defina início e fim válidos para a amostra.", 422)
        if type(audio_stream) is not int or not 0 <= audio_stream <= 255:
            upload.file.close()
            raise EditorSuiteError("INVALID_AUDIO_STREAM", "Selecione uma faixa de áudio válida.", 422)
        if locale is not None and locale != "pt-BR":
            upload.file.close()
            raise EditorSuiteError("VOICE_LOCALE_UNSUPPORTED", "Use somente português brasileiro.", 422)
        if not consent:
            try:
                upload.file.close()
            except Exception:
                pass
            raise EditorSuiteError(
                "VOICE_CONSENT_REQUIRED",
                "Confirme que voce tem autorizacao para usar esta voz.",
                422,
            )
        safe_name = _safe_project_name(name)
        if reference_text is not None and len(reference_text.strip()) > 5000:
            upload.file.close()
            raise EditorSuiteError("INVALID_REFERENCE_TEXT", "A transcricao da referencia e muito longa.", 422)
        suffix = Path(_safe_leaf(upload.filename or "")).suffix.lower()
        if suffix not in AUDIO_SUFFIXES and suffix not in VIDEO_SUFFIXES:
            try:
                upload.file.close()
            except Exception:
                pass
            raise EditorSuiteError("INVALID_VOICE_SAMPLE", "Envie audio ou video com uma voz limpa.", 415)
        profile_id = uuid.uuid4().hex
        profile_dir = self.voices_root / profile_id
        profile_dir.mkdir(parents=True, exist_ok=False)
        raw = profile_dir / f"source{suffix}"
        normalized = profile_dir / "reference.wav"
        try:
            _bounded_copy(upload, raw, min(self.max_upload_bytes, 256 * 1024 * 1024))
            source_probe = self._probe(raw)
            if not source_probe["hasAudio"] or source_probe["duration"] < 3:
                raise EditorSuiteError(
                    "INVALID_VOICE_SAMPLE",
                    "A amostra precisa ter pelo menos 3 segundos de voz.",
                )
            end = min(float(source_probe["duration"]), sample_start + 30) if sample_end is None else sample_end
            if end > source_probe["duration"] + .001 or not 3 <= end - sample_start <= 30:
                raise EditorSuiteError("INVALID_VOICE_RANGE", "Escolha de 3 a 30 segundos dentro da amostra.", 422)
            cmd = [
                self.ffmpeg,
                "-hide_banner",
                "-y",
                "-i",
                str(raw),
                "-map",
                f"0:a:{audio_stream}",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "24000",
                "-af",
                f"atrim=start={sample_start}:end={end},asetpts=PTS-STARTPTS,loudnorm=I=-18:TP=-2:LRA=11,aresample=24000,apad=whole_len={round((end-sample_start)*24000)},atrim=end_sample={round((end-sample_start)*24000)},asetpts=N/SR/TB",
                "-f",
                "wav",
                str(normalized),
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if proc.returncode != 0 or not normalized.is_file():
                raise EditorSuiteError(
                    "VOICE_NORMALIZE_FAILED",
                    "Nao foi possivel preparar a amostra de voz.",
                    422,
                    proc.stderr[-2000:],
                )
            raw.unlink(missing_ok=True)
            probe = self._probe(normalized)
            with wave.open(str(normalized), "rb") as reference:
                if reference.getsampwidth() != 2 or reference.getnchannels() != 1:
                    raise EditorSuiteError("INVALID_VOICE_SAMPLE", "Formato da referência inválido.", 422)
                values = array.array("h", reference.readframes(reference.getnframes()))
                rms = math.sqrt(sum(float(value) ** 2 for value in values) / max(1, len(values))) / 32768
                if rms < .0001:
                    raise EditorSuiteError("INVALID_VOICE_SAMPLE", "A amostra está silenciosa. Selecione um trecho com fala.", 422)
            profile = {
                "voiceProfileId": profile_id,
                "name": safe_name,
                "consentConfirmed": True,
                "duration": probe["duration"],
                "sha256": _sha256_file(normalized),
                "createdAt": _now_iso(),
                "referenceRelativePath": "reference.wav",
                "profileRevision": 1,
                "referenceStart": sample_start,
                "referenceEnd": end,
                "sourceAudioStream": audio_stream,
            }
            if locale is not None:
                profile["locale"] = locale
            if reference_text is not None:
                profile["referenceText"] = " ".join(reference_text.split()).strip()
                profile["referenceTextVerified"] = bool(reference_text_verified and profile["referenceText"])
            _atomic_json(profile_dir / "profile.json", profile)
            public = _clone(profile)
            public.pop("referenceRelativePath", None)
            return public
        except Exception:
            shutil.rmtree(profile_dir, ignore_errors=True)
            raise

    def _chatterbox_python(self) -> str:
        candidates = []
        configured = os.environ.get("MAESTRO_CHATTERBOX_PYTHON", "").strip()
        if configured:
            candidates.append(Path(configured))
        base = Path(__file__).resolve().parents[2] / "ferramentas" / "chatterbox"
        candidates.extend(
            [
                base / ".venv" / "Scripts" / "python.exe",
                base / ".venv" / "bin" / "python",
            ]
        )
        for candidate in candidates:
            if not candidate.is_file():
                continue
            try:
                proc = subprocess.run(
                    [
                        str(candidate),
                        "-c",
                        "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('chatterbox') else 1)",
                    ],
                    capture_output=True,
                    timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                if proc.returncode == 0:
                    return str(candidate)
            except (OSError, subprocess.SubprocessError):
                continue
        return ""

    def _system_voices(self, *, language: Optional[str] = None) -> List[str]:
        if os.name != "nt" or not shutil.which("powershell"):
            return []
        script = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$names = New-Object 'System.Collections.Generic.List[string]'
try {
    foreach ($installed in $s.GetInstalledVoices()) {
        if (-not $installed.Enabled) { continue }
        # CULTURE_FILTER
        try {
            $s.SelectVoice($installed.VoiceInfo.Name)
            $names.Add($installed.VoiceInfo.Name)
        } catch {
            # Installed/Enabled alone does not prove selection is permitted.
        }
    }
    ConvertTo-Json -InputObject @($names.ToArray()) -Compress
} finally { $s.Dispose() }
"""
        if language == "pt-BR":
            script = script.replace(
                "# CULTURE_FILTER",
                "if ($installed.VoiceInfo.Culture.Name -ne 'pt-BR') { continue }",
            )
        elif language is not None:
            return []
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-WindowStyle",
                    "Hidden",
                    "-EncodedCommand",
                    _powershell_encoded(script),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if proc.returncode != 0:
                return []
            payload = json.loads(proc.stdout.strip() or "[]")
            if isinstance(payload, str):
                payload = [payload]
            return [str(item) for item in payload if str(item).strip()]
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return []

    def _comfy_voice_request(
        self,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        timeout: float = 3.0,
    ) -> Dict[str, Any]:
        base_url = os.environ.get("PEMARA_COMFY_URL", "http://127.0.0.1:8188").rstrip("/")
        data = None
        headers: Dict[str, str] = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{base_url}{path}",
            data=data,
            headers=headers,
            method="POST" if data is not None else "GET",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _free_vram_gb(self) -> Optional[float]:
        executable = shutil.which("nvidia-smi")
        if not executable:
            return None
        try:
            proc = subprocess.run(
                [
                    executable,
                    "--query-gpu=memory.free",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if proc.returncode != 0:
                return None
            first = next(
                (line.strip() for line in proc.stdout.splitlines() if line.strip()),
                "",
            )
            return round(float(first) / 1024.0, 2) if first else None
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def _chatterbox_gpu_status(self, *, release_idle: bool = False) -> Dict[str, Any]:
        device = os.environ.get("MAESTRO_CHATTERBOX_DEVICE", "cuda").strip().lower() or "cuda"
        device_status=self._voice_device_status({'pythonPath':self._chatterbox_python()}) if device=='cuda' else None
        minimum_free = max(
            0.0,
            _float(
                os.environ.get("MAESTRO_CHATTERBOX_MIN_FREE_VRAM_GB"),
                CHATTERBOX_MIN_FREE_VRAM_GB,
            ),
        )
        with self.voice_gpu_lock:
            voice_busy = bool(self._voice_gpu_job_id)

        queue_reachable = False
        running = 0
        pending = 0
        released_idle_models = False
        if device == "cuda" and device_status['available']:
            try:
                queue = self._comfy_voice_request("/queue")
                queue_reachable = True
                running = len(list(queue.get("queue_running") or []))
                pending = len(list(queue.get("queue_pending") or []))
                if release_idle and not voice_busy and not running and not pending:
                    try:
                        self._comfy_voice_request(
                            "/free",
                            {"unload_models": True, "free_memory": True},
                            timeout=10.0,
                        )
                        released_idle_models = True
                    except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
                        released_idle_models = False
            except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
                queue_reachable = False

        free_vram = self._free_vram_gb() if device == "cuda" and device_status['available'] else None
        reason = "ready"
        if voice_busy:
            reason = "voice_busy"
        elif device_status and not device_status['available']:
            reason = 'cuda_checking' if device_status['state']=='checking' else 'cuda_unavailable'
        elif running or pending:
            reason = "comfy_busy"
        elif free_vram is not None and free_vram < minimum_free:
            reason = "low_vram"
        ready = reason == "ready"
        messages = {
            "ready": "GPU pronta para a voz neural local.",
            "voice_busy": "Outra voz neural local ja esta sendo gerada.",
            "comfy_busy": "A GPU está ocupada pela fila de imagem ou vídeo.",
            "low_vram": "A GPU não tem memória livre suficiente para iniciar a voz neural.",
            "cuda_checking":"Verificando CUDA no motor local; aguarde a consulta de vozes.",
            "cuda_unavailable":"CUDA está indisponível no motor local de voz.",
        }
        return {
            "ready": ready,
            "reason": reason,
            "message": messages[reason],
            "device": device,
            "freeVramGb": free_vram,
            "minimumFreeVramGb": minimum_free if device == "cuda" else None,
            "comfy": {
                "reachable": queue_reachable,
                "running": running,
                "pending": pending,
                "releasedIdleModels": released_idle_models,
            },
        }

    @staticmethod
    def _voice_preview_text(text: str) -> str:
        normalized = re.sub(r"\s+", " ", text).strip()
        if len(normalized) <= VOICE_PREVIEW_MAX_CHARS:
            return normalized
        window = normalized[: VOICE_PREVIEW_MAX_CHARS + 1]
        sentence_end = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
        if sentence_end >= VOICE_PREVIEW_MAX_CHARS // 2:
            return window[: sentence_end + 1].strip()
        word_end = window.rfind(" ")
        if word_end >= VOICE_PREVIEW_MAX_CHARS // 2:
            return window[:word_end].strip()
        return normalized[:VOICE_PREVIEW_MAX_CHARS].strip()

    @staticmethod
    def _voice_gpu_error(status: Dict[str, Any]) -> EditorSuiteError:
        reason = str(status.get("reason") or "voice_busy")
        code = "VOICE_GPU_MEMORY" if reason == "low_vram" else "VOICE_GPU_BUSY"
        if reason in ('cuda_checking','cuda_unavailable'):code='VOICE_DEVICE_CHECKING' if reason=='cuda_checking' else 'VOICE_DEVICE_UNAVAILABLE'
        http_status = 503 if reason == "low_vram" else 409
        if reason=='cuda_unavailable':http_status=503
        return EditorSuiteError(
            code,
            str(status.get("message") or "A voz neural local esta temporariamente indisponivel."),
            http_status,
            {
                "reason": reason,
                "freeVramGb": status.get("freeVramGb"),
                "minimumFreeVramGb": status.get("minimumFreeVramGb"),
                "comfy": status.get("comfy"),
                "recovery": "Aguarde a fila da GPU ou escolha Voz do Windows.",
            },
        )

    def _voice_reference(self, profile_id: str) -> Path:
        profile = _read_json(self._voice_profile_path(profile_id))
        if profile.get("archived"):
            raise EditorSuiteError("VOICE_PROFILE_NOT_FOUND", "Este perfil foi arquivado.", 404)
        root = self._voice_profile_path(profile_id).parent.resolve()
        path = (root / str(profile.get("referenceRelativePath") or "")).resolve(strict=True)
        if root not in path.parents or not path.is_file():
            raise EditorSuiteError("VOICE_PROFILE_NOT_FOUND", "Perfil de voz incompleto.", 404)
        return path

    def start_voice(self, project_id: str, spec: VoiceCreate) -> Dict[str, Any]:
        source_text = str(spec.text).strip()
        if not source_text:
            raise EditorSuiteError("VOICE_TEXT_REQUIRED", "Digite o texto da narracao.", 422)
        payload = spec.model_dump()
        payload["text"] = (
            self._voice_preview_text(source_text) if spec.mode == "preview" else source_text
        )
        payload["addToTimeline"] = bool(spec.addToTimeline and spec.mode == "final")
        payload["sourceTextSha256"] = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        payload["sourceTextCharacters"] = len(source_text)
        payload["synthesizedTextCharacters"] = len(str(payload["text"]))
        payload["previewLimitCharacters"] = (
            VOICE_PREVIEW_MAX_CHARS if spec.mode == "preview" else None
        )
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            requested_engine = spec.engine
            engine = "chatterbox" if spec.voiceProfileId and spec.engine == "auto" else spec.engine
            if spec.voiceProfileId and spec.engine == "auto":
                from .omnivoice_runtime import runtime_status
                if runtime_status()["ready"]:
                    engine = "omnivoice"
            chatterbox = (
                self._chatterbox_python()
                if engine in {"auto", "chatterbox"} or (spec.voiceProfileId and engine != "omnivoice")
                else ""
            )
            system_voices = (
                self._system_voices() if engine in {"auto", "system"} else []
            )
            if engine == "chatterbox" and not chatterbox:
                raise EditorSuiteError(
                    "CHATTERBOX_NOT_INSTALLED",
                    "A voz neural local ainda nao esta instalada; use Voz do Windows por enquanto.",
                    503,
                )
            if spec.voiceProfileId:
                self._voice_reference(spec.voiceProfileId)
            gpu_status: Optional[Dict[str, Any]] = None
            resolution = "requested"
            if engine == "omnivoice":
                from .omnivoice_adapter import gpu_admission, prepare_voice
                payload["omnivoicePrepared"] = prepare_voice(self,spec)
                with self.voice_gpu_lock:
                    gpu_status = gpu_admission(self,payload["omnivoicePrepared"])
            if engine in {"auto", "chatterbox"} and chatterbox:
                with self.voice_gpu_lock:
                    gpu_status = self._chatterbox_gpu_status(release_idle=True)
                    if engine == "auto":
                        if gpu_status["ready"]:
                            engine = "chatterbox"
                            resolution = "auto_neural"
                        elif system_voices:
                            engine = "system"
                            resolution = "auto_system_gpu_fallback"
                        else:
                            raise self._voice_gpu_error(gpu_status)
                    elif not gpu_status["ready"]:
                        raise self._voice_gpu_error(gpu_status)
            elif engine == "auto":
                engine = "system"
                resolution = "auto_system_no_neural"
            if engine == "system" and not system_voices:
                raise EditorSuiteError(
                    "SYSTEM_TTS_UNAVAILABLE",
                    "Nenhuma voz do Windows pode ser selecionada neste contexto.",
                    503,
                )
            if engine == "elevenlabs_cloud":
                cloud = self._elevenlabs_capabilities()
                if not cloud.get("featureEnabled"):
                    raise EditorSuiteError(
                        "VOICE_CLOUD_DISABLED",
                        "A geracao de voz em nuvem esta desativada no Maestro.",
                        503,
                    )
                if not cloud.get("configured"):
                    raise EditorSuiteError(
                        "ELEVENLABS_NOT_CONFIGURED",
                        "O provedor de voz em nuvem ainda nao possui credencial no servidor.",
                        503,
                    )
                selected_voice = (
                    str(spec.providerVoiceId or "").strip()
                    or str(cloud.get("defaultVoiceId") or "").strip()
                )
                if not selected_voice:
                    raise EditorSuiteError(
                        "ELEVENLABS_VOICE_REQUIRED",
                        "Selecione uma voz do provedor antes de gerar.",
                        422,
                    )
            if spec.voiceProfileId and engine not in {"chatterbox", "omnivoice"}:
                raise EditorSuiteError(
                    "VOICE_CLONE_REQUIRES_CHATTERBOX",
                    "Clonagem de voz exige o motor neural Chatterbox.",
                    422,
                )
            job = self._create_job(
                project_id,
                "voice",
                "Previa de voz na fila." if spec.mode == "preview" else "Narracao na fila.",
            )
            job = self._update_job(
                job["jobId"],
                engine=engine,
                requestedEngine=requested_engine,
                engineResolution=resolution,
                mode=spec.mode,
            )
            payload["sourceSequenceId"] = project.get("activeSequenceId")
            replay_spec = spec.model_copy(update={"engine":engine})
            job = self._capture_job_request(job,project,replay_spec.model_dump(exclude_none=True),
                {"message":"Texto da narração enviado à ElevenLabs; sem áudio/vídeo original."} if engine=="elevenlabs_cloud" else {"message":"Síntese no motor local selecionado; sem envio ao provedor do copiloto."})
            if engine in {"chatterbox", "omnivoice"}:
                with self.voice_gpu_lock:
                    self._voice_gpu_job_id = job["jobId"]
        payload["engine"] = engine
        payload["engineResolution"] = resolution
        if gpu_status is not None:
            payload["gpuAdmission"] = gpu_status
        thread = threading.Thread(
            target=self._voice_worker,
            args=(job["jobId"], project_id, payload),
            name=f"maestro-editor-voice-{job['jobId'][:8]}",
            daemon=True,
        )
        try:
            thread.start()
        except Exception:
            if engine in {"chatterbox", "omnivoice"}:
                with self.voice_gpu_lock:
                    if self._voice_gpu_job_id == job["jobId"]:
                        self._voice_gpu_job_id = ""
            raise
        return job

    def _voice_worker(self, job_id: str, project_id: str, spec: Dict[str, Any]) -> None:
        work_dir = self.runtime_root / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            text_path = work_dir / "text.txt"
            # Bytes para nao virar CRLF no Windows (o motor de voz leria o \r).
            text_path.write_bytes(str(spec["text"]).encode("utf-8"))
            raw_output = work_dir / "voice_raw.audio"
            final_output = work_dir / "voice.wav"
            engine = str(spec["engine"])
            mode = "preview" if spec.get("mode") == "preview" else "final"
            spec["voiceProvenance"] = {
                "provider": {
                    "chatterbox": "chatterbox",
                    "system": "windows_sapi",
                    "elevenlabs_cloud": "elevenlabs",
                }.get(engine, engine),
                "engine": engine,
                "engineResolution": spec.get("engineResolution"),
                "mode": mode,
                "local": engine != "elevenlabs_cloud",
                "language": spec.get("language") or "pt",
                "preset": spec.get("preset") or "natural",
                "intensity": _float(spec.get("intensity"), 0.5),
                "speed": _float(spec.get("speed"), 1.0),
                "sourceTextSha256": spec.get("sourceTextSha256"),
                "sourceTextCharacters": spec.get("sourceTextCharacters"),
                "synthesizedTextCharacters": spec.get("synthesizedTextCharacters"),
                "previewLimitCharacters": spec.get("previewLimitCharacters"),
            }
            if spec.get("voiceProfileId"):
                spec["voiceProvenance"]["voiceProfileId"] = spec["voiceProfileId"]
            self._update_job(
                job_id,
                status="running",
                progress=8,
                message=(
                    "Preparando síntese ElevenLabs."
                    if engine == "elevenlabs_cloud"
                    else "Preparando voz local."
                ),
            )
            if engine == "omnivoice":
                from .omnivoice_adapter import synthesize
                provenance = synthesize(self,job_id,work_dir,raw_output,spec)
                if provenance is None:
                    self._update_job(job_id,status="canceled",progress=100,message="Narracao cancelada.")
                    return
                spec["voiceProvenance"].update(provenance)
            elif engine == "chatterbox":
                python = self._chatterbox_python()
                if not python:
                    raise EditorSuiteError(
                        "CHATTERBOX_NOT_INSTALLED",
                        "O motor Chatterbox nao esta disponivel.",
                        503,
                    )
                reference = None
                if spec.get("voiceProfileId"):
                    reference = self._voice_reference(spec["voiceProfileId"])
                cmd, env = _build_chatterbox_invocation(
                    python=python,
                    worker=Path(__file__).with_name("chatterbox_cli.py"),
                    text_path=text_path,
                    raw_output=raw_output,
                    spec=spec,
                    reference=reference,
                )
                self._update_job(job_id, progress=20, message="Sintetizando com Chatterbox local.")
                proc = self.start_process(job_id, subprocess.Popen,
                    cmd,
                    shell=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                stdout, stderr = proc.communicate()
                current = self.get_job(job_id)
                if current.get("status") == "canceling":
                    self._update_job(
                        job_id,
                        status="canceled",
                        progress=100,
                        message="Narracao cancelada.",
                    )
                    return
                if proc.returncode != 0 or not raw_output.is_file():
                    raise EditorSuiteError(
                        "VOICE_GENERATION_FAILED",
                        "O Chatterbox nao conseguiu gerar a narracao.",
                        500,
                        (stderr or stdout)[-4000:],
                    )
            elif engine == "elevenlabs_cloud":
                provider = self._elevenlabs_provider()
                request = _elevenlabs_request(spec)
                selected_voice = str(spec.get("providerVoiceId") or "").strip()
                if not selected_voice:
                    cloud = self._elevenlabs_capabilities()
                    selected_voice = str(cloud.get("defaultVoiceId") or "").strip()
                if not selected_voice:
                    raise EditorSuiteError(
                        "ELEVENLABS_VOICE_REQUIRED",
                        "Selecione uma voz do ElevenLabs antes de gerar.",
                        422,
                    )
                self._update_job(
                    job_id,
                    progress=20,
                    message="Sintetizando com ElevenLabs cloud.",
                )
                try:
                    result = provider.synthesize(
                        text=str(spec["text"]),
                        voice_id=selected_voice,
                        preset=request["preset"],
                        model_id=request["model_id"],
                        language_code=request["language_code"],
                        direction=request["direction"],
                        audio_tags=request["audio_tags"],
                        voice_settings=request["voice_settings"],
                    )
                except VoiceProviderError as exc:
                    status = exc.status or (503 if exc.retryable else 502)
                    raise EditorSuiteError(
                        f"ELEVENLABS_{exc.code}",
                        "O ElevenLabs não conseguiu gerar a narração.",
                        status,
                        {
                            "providerCode": exc.code,
                            "retryable": exc.retryable,
                        },
                    ) from exc
                raw_output.write_bytes(result.audio_bytes)
                cloud_metadata = dict(result.metadata)
                spec["voiceProvenance"].update({
                    "provider": "elevenlabs",
                    "voiceId": cloud_metadata.get("voiceId") or selected_voice,
                    "modelId": cloud_metadata.get("modelId") or request["model_id"],
                    "preset": cloud_metadata.get("preset") or request["preset"],
                    "outputFormat": cloud_metadata.get("outputFormat"),
                    "languageCode": cloud_metadata.get("languageCode")
                    or request["language_code"],
                    "performance": cloud_metadata.get("performance") or {
                        "direction": request["direction"],
                        "audioTags": request["audio_tags"],
                    },
                    "requestId": cloud_metadata.get("requestId"),
                    "cacheKey": cloud_metadata.get("cacheKey"),
                    "providerSpeed": request["provider_speed"],
                })
            else:
                voices = self._system_voices()
                requested = str(spec.get("systemVoice") or "")
                selected = requested if requested in voices else (voices[0] if voices else "")
                if not selected:
                    raise EditorSuiteError(
                        "SYSTEM_TTS_UNAVAILABLE",
                        "Nenhuma voz local do Windows foi encontrada.",
                        503,
                    )
                rate = _system_tts_rate(_float(spec.get("speed"), 1.0))
                cmd, env = _build_system_tts_invocation(
                    voice=selected,
                    rate=rate,
                    text_path=text_path,
                    raw_output=raw_output,
                )
                self._update_job(job_id, progress=25, message="Sintetizando com voz do Windows.")
                proc = self.start_process(job_id, subprocess.Popen,
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    errors="replace",
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                try:
                    stdout, stderr = proc.communicate(timeout=300)
                except subprocess.TimeoutExpired as exc:
                    proc.kill()
                    stdout, stderr = proc.communicate()
                    raise EditorSuiteError(
                        "VOICE_GENERATION_TIMEOUT",
                        "A voz local do Windows excedeu o tempo limite.",
                        504,
                        (stderr or stdout)[-3000:],
                    ) from exc
                current = self.get_job(job_id)
                if current.get("status") == "canceling":
                    self._update_job(
                        job_id,
                        status="canceled",
                        progress=100,
                        message="Narracao cancelada.",
                    )
                    return
                if proc.returncode != 0 or not raw_output.is_file():
                    raise EditorSuiteError(
                        "VOICE_GENERATION_FAILED",
                        "A voz local do Windows falhou.",
                        500,
                        (stderr or stdout)[-3000:],
                    )
            self._update_job(job_id, progress=75, message="Finalizando narracao.")
            post_speed = _post_synth_speed(engine, spec)
            ffmpeg_args = _build_voice_normalize_args(
                ffmpeg=self.ffmpeg,
                raw_output=raw_output,
                final_output=final_output,
                post_speed=post_speed,
            )
            proc = self.start_process(job_id,subprocess.Popen,
                ffmpeg_args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                text=True,encoding='utf-8',errors='replace',
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            try:
                _stdout,post_stderr=proc.communicate(timeout=300)
            except subprocess.TimeoutExpired as exc:
                proc.kill();proc.communicate(timeout=5)
                raise EditorSuiteError('VOICE_POSTPROCESS_TIMEOUT','A normalização da voz excedeu o prazo.',504) from exc
            finally:
                if proc.poll() is None:
                    proc.kill();proc.wait(timeout=5)
                self.unregister_process(job_id)
                for pipe in (proc.stdout,proc.stderr):
                    if pipe:pipe.close()
            if proc.returncode != 0:
                raise EditorSuiteError(
                    "VOICE_POSTPROCESS_FAILED",
                    "A voz foi gerada, mas a normalização de áudio falhou.",
                    500,
                    post_stderr[-3000:],
                )
            if self.get_job(job_id).get("status") == "canceling":
                self._update_job(
                    job_id,
                    status="canceled",
                    progress=100,
                    message="Narracao cancelada.",
                )
                return
            probe = self._probe(final_output)
            from .voice_output import publish_voice
            publish_voice(self,job_id,project_id,spec,final_output,probe)
        except EditorSuiteError as exc:
            self._update_job(
                job_id,
                status="failed",
                progress=100,
                message=str(exc),
                error={"code": exc.code, "message": str(exc), "details": exc.details},
            )
        except Exception as exc:
            self._update_job(
                job_id,
                status="failed",
                progress=100,
                message="Falha inesperada ao gerar voz.",
                error={"code": "VOICE_GENERATION_FAILED", "message": str(exc)},
            )
        finally:
            self.unregister_process(job_id)
            if str(spec.get("engine") or "") in {"chatterbox", "omnivoice"}:
                with self.voice_gpu_lock:
                    if self._voice_gpu_job_id == job_id:
                        self._voice_gpu_job_id = ""
            shutil.rmtree(work_dir, ignore_errors=True)
            self._finalize_job(job_id)
