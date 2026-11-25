"""Legendas automaticas (Faster Whisper em CPU)."""

from __future__ import annotations

from .audio_streams import audio_input_label

from .common import *  # noqa: F401,F403

__all__ = ["CaptionsMixin", "caption_clip_specs", "recorta_segmentos_na_janela"]


def recorta_segmentos_na_janela(
    segmentos: List[Dict[str, Any]], inicio: float, fim: float
) -> List[Dict[str, Any]]:
    """Item 364: recorta segmentos na janela In/Out e re-basa o tempo em 0.

    Segmentos inteiamente fora da janela somem; os que cruzam a borda sao
    truncados no ponto exato. Puro: nao mexe na lista de entrada.
    """
    ini = _float(inicio, 0.0)
    limite = _float(fim, 0.0)
    saida: List[Dict[str, Any]] = []
    for seg in segmentos:
        if not isinstance(seg, dict):
            continue
        comeca = max(_float(seg.get("start"), 0.0), ini)
        termina = min(_float(seg.get("end"), 0.0), limite)
        if termina - comeca < 0.01:
            continue
        saida.append(
            {
                **seg,
                "start": round(comeca - ini, 3),
                "end": round(termina - ini, 3),
            }
        )
    return saida


class _CaptionCanceled(Exception):
    """0.3: aborta a transcricao quando o usuario pede cancelamento."""


# Item 26 (Filler word detection): muletas por idioma, configuravel.
# Lista conservadora de proposito: "entao"/"ai" saem porque tambem sao
# palavra valida no meio de frase — o usuario revisa e remove o que quiser.
FILLER_WORDS: Dict[str, List[str]] = {
    "pt": ["é", "eh", "ahn", "ah", "hum", "hm", "tipo", "né", "assim", "sabe"],
    "en": ["um", "uh", "like", "right", "well", "actually", "basically", "so"],
}


def normalize_filler_language(value: Any) -> str:
    """Idioma da lista: 'pt' default, 'en' se ingles; resto cai no 'pt'."""
    text = str(value or "").strip().lower()
    if text.startswith("en"):
        return "en"
    return "pt"


def detect_fillers(
    segments: Any, language: Any = "pt"
) -> List[Dict[str, Any]]:
    """Palavras-muleta com tempo (item 26). Puro: mesma entrada, mesma saida.

    Casa palavra inteira (minuscula, sem pontuacao) contra a lista do
    idioma. Segmentos sem `words` nao rendem filler (sem tempo de palavra,
    sem remocao precisa — a UI mostra "transcreva de novo" nesses casos).
    """
    lang = normalize_filler_language(language)
    alvos = set(FILLER_WORDS[lang])
    achados: List[Dict[str, Any]] = []
    if not isinstance(segments, (list, tuple)):
        return achados
    for si, seg in enumerate(segments):
        if not isinstance(seg, dict):
            continue
        for wi, word in enumerate(seg.get("words") or []):
            if not isinstance(word, dict):
                continue
            token = " ".join(str(word.get("text") or "").split()).strip().lower()
            token = token.strip(".,!?;:…—–-\"'()[]{}")
            if token in alvos:
                achados.append(
                    {
                        "start": max(0.0, _float(word.get("start"), 0.0)),
                        "end": max(0.0, _float(word.get("end"), 0.0)),
                        "text": str(word.get("text") or ""),
                        "segmentIndex": si,
                        "wordIndex": wi,
                        "language": lang,
                    }
                )
    achados.sort(key=lambda f: (f["start"], f["end"]))
    return achados


def caption_clip_specs(
    segments: Any,
    *,
    source_offset: float = 0.0,
    granularity: str = "segment",
    label: str = "Legenda automatica",
    language: str = "",
    job_id: str = "",
    source: str = "",
    asset_id: str = "",
    base_order: int = 0,
    style: Any = None,
    generated_by: str = "offline_cpu_asr",
    minimum_duration: float = 0.04,
) -> List[Dict[str, Any]]:
    """Payloads de clipes de legenda (item 120). Puro: mesma entrada, mesma
    saida. `word` = um clipe por PALAVRA (modo karaoke do Premiere 26.3);
    sem `words` no segmento, cai para o segmento inteiro (nunca perde fala).

    `style` (item 121): estilo de legenda copiado para cada clipe. None =
    o chamador resolve para o padrao do projeto antes de chamar.
    """
    from editor_core.caption_style import normalize_caption_style

    estilo = normalize_caption_style(style)
    por_palavra = str(granularity or "segment").strip().lower() == "word"
    desloc = max(0.0, _float(source_offset, 0.0))
    lingua = str(language or "")
    specs: List[Dict[str, Any]] = []
    ordem = max(0, int(base_order or 0))
    for segment in (segments or []):
        if not isinstance(segment, dict):
            continue
        unidades: List[Dict[str, Any]] = []
        if por_palavra:
            for word in (segment.get("words") or []):
                if not isinstance(word, dict):
                    continue
                token = " ".join(str(word.get("text") or "").split()).strip()
                if not token:
                    continue
                ini = max(0.0, _float(word.get("start"), 0.0))
                fim = max(ini + minimum_duration, _float(word.get("end"), ini + minimum_duration))
                unidades.append({"start": ini, "end": fim, "text": token[:200]})
        if not unidades:
            text = "\n".join(
                " ".join(linha.split())
                for linha in str(segment.get("text") or "").split("\n")
            ).strip()
            if not text:
                continue
            ini = max(0.0, _float(segment.get("start"), 0.0))
            fim = max(ini + minimum_duration, _float(segment.get("end"), ini + minimum_duration))
            unidades.append({"start": ini, "end": fim, "text": text[:2000]})
        for unidade in unidades:
            start = desloc + unidade["start"]
            end = desloc + unidade["end"]
            duracao = max(minimum_duration, end - start)
            specs.append(
                {
                    "clipId": uuid.uuid4().hex,
                    "track": "caption",
                    "assetId": None,
                    "text": unidade["text"],
                    "timelineStart": round(start, 6),
                    "duration": round(duracao, 6),
                    "sourceStart": 0.0,
                    "sourceEnd": round(duracao, 6),
                    "volume": 1.0,
                    "muted": False,
                    "order": ordem,
                    "label": label,
                    "createdAt": _now_iso(),
                    "generatedBy": generated_by,
                    "captionJobId": job_id,
                    "captionSource": source,
                    "captionSourceAssetId": asset_id,
                    "language": lingua,
                    "captionStyle": dict(estilo),
                }
            )
            ordem += 1
    return specs


# Item 29 (Traducao automatica): nomes do plano + tamanho do lote.
TRANSLATION_LANGUAGES = {
    "pt": "Portuguese",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "it": "Italian",
    "ja": "Japanese",
}
TRANSLATION_BATCH = 20


def normalize_translation_language(value: Any) -> str:
    """Codigo suportado ou '' (invalido — o chamador recusa)."""
    text = str(value or "").strip().lower()[:8]
    return text if text in TRANSLATION_LANGUAGES else ""


def build_translation_batches(
    segments: Any, batch_size: int = TRANSLATION_BATCH
) -> List[List[Dict[str, Any]]]:
    """Segmentos em lotes para o LLM (puro). Lote vazio nao vira request."""
    lote = max(1, min(50, int(batch_size or TRANSLATION_BATCH)))
    itens = [s for s in (segments or []) if isinstance(s, dict)]
    return [itens[i : i + lote] for i in range(0, len(itens), lote)]


def parse_translation_batch(response: Any, expected: int) -> List[str]:
    """Resposta 'N|texto' -> textos na ordem. Rigoroso: contagem errada,
    numero fora de ordem ou linha malformada = erro (traduzir a legenda
    errada e pior que nao traduzir)."""
    linhas = [
        line.strip()
        for line in str(response or "").splitlines()
        if line.strip() and not line.strip().startswith("```")
    ]
    traduzidos: Dict[int, str] = {}
    for linha in linhas:
        numero, sep, texto = linha.partition("|")
        if not sep or not texto.strip():
            raise ValueError(f"linha malformada: {linha[:60]!r}")
        try:
            indice = int(numero.strip())
        except (TypeError, ValueError):
            raise ValueError(f"numero invalido: {linha[:60]!r}") from None
        if not 1 <= indice <= expected or indice in traduzidos:
            raise ValueError(f"numero fora do lote: {linha[:60]!r}")
        traduzidos[indice] = texto.strip()[:2000]
    if len(traduzidos) != expected:
        raise ValueError(
            f"lote incompleto: {len(traduzidos)}/{expected}"
        )
    return [traduzidos[i + 1] for i in range(expected)]


class CaptionsMixin:
    @staticmethod
    def _valid_whisper_model_dir(path: Path) -> bool:
        return (
            path.is_dir()
            and (path / "model.bin").is_file()
            and (path / "config.json").is_file()
        )

    def _offline_whisper_models(self) -> List[Dict[str, str]]:
        candidates: List[tuple[str, Path]] = []
        configured = (
            os.environ.get("PEMARA_EDITOR_WHISPER_MODEL", "").strip()
            or os.environ.get("MAESTRO_EDITOR_WHISPER_MODEL", "").strip()
        )
        if configured:
            configured_path = Path(configured).expanduser()
            if configured_path.is_absolute():
                candidates.append(("configured", configured_path))
                candidates.extend(
                    ("configured", item)
                    for item in configured_path.glob("snapshots/*")
                    if item.is_dir()
                )

        cache_roots: List[Path] = []
        for raw_root in (
            os.environ.get("HUGGINGFACE_HUB_CACHE", ""),
            (
                str(Path(os.environ["HF_HOME"]).expanduser() / "hub")
                if os.environ.get("HF_HOME")
                else ""
            ),
            str(Path.home() / ".cache" / "huggingface" / "hub"),
        ):
            if raw_root:
                root = Path(raw_root).expanduser()
                if root not in cache_roots:
                    cache_roots.append(root)

        requested_size = (
            os.environ.get("PEMARA_EDITOR_WHISPER_SIZE")
            or os.environ.get("MAESTRO_EDITOR_WHISPER_SIZE")
            or "small"
        ).strip().lower()
        sizes = [requested_size, "small", "base", "tiny"]
        for root in cache_roots:
            for size in dict.fromkeys(item for item in sizes if item):
                repo = root / f"models--Systran--faster-whisper-{size}"
                candidates.extend(
                    (size, item)
                    for item in repo.glob("snapshots/*")
                    if item.is_dir()
                )

        result: List[Dict[str, str]] = []
        seen: set[str] = set()
        for name, candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            key = os.path.normcase(str(resolved))
            if key in seen or not self._valid_whisper_model_dir(resolved):
                continue
            seen.add(key)
            detected_name = name
            repo_name = resolved.parent.parent.name
            prefix = "models--Systran--faster-whisper-"
            if repo_name.startswith(prefix):
                detected_name = repo_name[len(prefix) :]
            result.append({"name": detected_name, "path": str(resolved)})
        return result

    def _resolve_offline_whisper_model(self) -> Path:
        try:
            package_ready = importlib.util.find_spec("faster_whisper") is not None
        except (ImportError, ValueError):
            package_ready = False
        models = self._offline_whisper_models()
        if not package_ready or not models:
            raise EditorSuiteError(
                "OFFLINE_ASR_UNAVAILABLE",
                "O modelo local de legendas nao esta instalado nesta maquina.",
                503,
            )
        return Path(models[0]["path"])

    def _caption_audio_clips(self, project: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Fontes de audio para transcrever, em ordem de autoridade.

        1) A timeline: se existe clipe com som, e ela que manda.
        2) A biblioteca: se nao existe NENHUM clipe utilizavel, usa o
           arquivo solto. E o cenario real de quem acabou de enviar um
           video e ainda nao montou a timeline — antes isto morria em
           "a timeline ainda nao contem audio", embora o arquivo tivesse
           som (hasAudio=True).
        """
        items: List[Dict[str, Any]] = []
        for clip in project.get("clips", []):
            if clip.get("track") not in {"video", "voice", "music", "sfx"}:
                continue
            if clip.get("muted") or _float(clip.get("volume"), 1.0) <= 0:
                continue
            if clip.get("track") == "video" and not clip.get("audioLinked", True):
                continue
            asset = self._asset(project, str(clip.get("assetId") or ""))
            if not asset.get("hasAudio"):
                continue
            items.append({"clip": clip, "asset": asset})
        if items:
            return items
        # So cai para a biblioteca se a timeline estiver REALMENTE vazia.
        # Se existe clipe mas nenhum com som (mutado, volume zero, sem faixa),
        # o silencio e decisao do usuario: sair transcrevendo a biblioteca por
        # conta propria geraria legenda de um audio que ele escolheu calar.
        if project.get("clips"):
            return []
        return self._caption_audio_from_library(project)

    def _caption_audio_from_library(self, project: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Biblioteca sem timeline: sintetiza um clipe para o arquivo com som.

        Prefere video (o que o usuario normalmente quer legendar) e so
        depois audio avulso. Devolve no maximo um item: misturar arquivos
        soltos produziria uma transcricao sem sentido.
        """
        candidates = [
            asset
            for asset in project.get("assets", [])
            if asset.get("kind") in {"video", "audio"} and asset.get("hasAudio")
        ]
        if not candidates:
            return []
        asset = next(
            (item for item in candidates if item.get("kind") == "video"),
            candidates[0],
        )
        return [
            {
                "clip": {
                    "sourceStart": 0.0,
                    "duration": max(0.04, _float(asset.get("duration"), 0.0)),
                    "timelineStart": 0.0,
                    "volume": 1.0,
                    "fromLibrary": True,
                },
                "asset": asset,
            }
        ]

    def _prepare_caption_audio(
        self,
        job_id: str,
        project: Dict[str, Any],
        spec: Dict[str, Any],
        output: Path,
    ) -> bool:
        source = str(spec.get("source") or "asset")
        if source == "project":
            from .program_audio import prepare
            return prepare(self,job_id,project,output)
        command = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
        filters: List[str] = []
        if source == "asset":
            asset = self._asset(project, str(spec.get("assetId") or ""))
            if not asset.get("hasAudio"):
                raise EditorSuiteError(
                    "CAPTION_SOURCE_HAS_NO_AUDIO",
                    "O arquivo escolhido nao contem audio.",
                )
            command.extend(["-i", str(self._asset_local_path(project, asset["assetId"]))])
            filters.append(f"[{audio_input_label(0,asset)}]aresample=16000:async=1:first_pts=0,aformat=sample_fmts=s16:channel_layouts=mono[mix]")
        command.extend(
            [
                "-filter_complex",
                ";".join(filters),
                "-map",
                "[mix]",
                "-vn",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(output),
            ]
        )
        process = self.start_process(job_id, subprocess.Popen,
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            stdout, stderr = process.communicate()
        finally:
            self.unregister_process(job_id)
        current = self.get_job(job_id)
        if current.get("status") == "canceling":
            self._update_job(
                job_id,
                status="canceled",
                progress=100,
                message="Geracao de legendas cancelada.",
            )
            return False
        if process.returncode != 0 or not output.is_file():
            raise EditorSuiteError(
                "CAPTION_AUDIO_PREP_FAILED",
                "Nao foi possivel preparar o audio para as legendas.",
                500,
                (stderr or stdout)[-3000:],
            )
        return True

    def normalize_transcript(self, raw: Any) -> List[Dict[str, Any]]:
        """Segmentos com palavras, limpos e ordenados. Nunca levanta: uma
        transcricao torta nao pode impedir a edicao por texto."""
        segments: List[Dict[str, Any]] = []
        if not isinstance(raw, (list, tuple)):
            return segments
        for seg in raw:
            if not isinstance(seg, dict):
                continue
            text = " ".join(str(seg.get("text") or "").split()).strip()
            if not text:
                continue
            start = max(0.0, _float(seg.get("start"), 0.0))
            end = max(start + 0.04, _float(seg.get("end"), start + 0.04))
            words: List[Dict[str, Any]] = []
            for word in (seg.get("words") or []):
                if not isinstance(word, dict):
                    continue
                token = " ".join(str(word.get("text") or "").split()).strip()
                if not token:
                    continue
                wstart = max(0.0, _float(word.get("start"), start))
                wend = max(wstart + 0.01, min(_float(word.get("end"), end), end))
                words.append(
                    {
                        "start": round(wstart, 3),
                        "end": round(wend, 3),
                        "text": token[:200],
                        "probability": round(
                            max(0.0, min(1.0, _float(word.get("probability"), 0.0))), 3
                        ),
                    }
                )
            confidence = _float(seg.get("confidence"), -1.0)
            if confidence < 0 and words:
                confidence = sum(w["probability"] for w in words) / len(words)
            segments.append(
                {
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "text": text[:2000],
                    "words": words,
                    "confidence": round(max(0.0, min(1.0, confidence)), 3),
                    "speaker": str(seg.get("speaker") or "Speaker 1")[:80],
                }
            )
        segments.sort(key=lambda s: (s["start"], s["end"]))
        return segments

    def save_transcript(
        self,
        project_id: str,
        asset_id: str,
        expected_revision: int,
        transcript: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Grava a transcricao no ASSET (item 23): sobrevive ao reload e
        alimenta edicao por texto, paper edit, fillers e silencio sem
        transcrever de novo."""
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(expected_revision or 0))
            asset = self._asset(project, asset_id)
            if not asset.get("hasAudio"):
                raise EditorSuiteError(
                    "CAPTION_SOURCE_HAS_NO_AUDIO",
                    "O arquivo escolhido nao contem audio.",
                    422,
                )
            stored = {
                "language": str(transcript.get("language") or "")[:16],
                "engine": str(transcript.get("engine") or "faster-whisper")[:40],
                "model": str(transcript.get("model") or "")[:80],
                "segments": self.normalize_transcript(transcript.get("segments")),
                "createdAt": _now_iso(),
            }
            for item in project.get("assets", []):
                if item.get("assetId") == asset.get("assetId"):
                    item["transcript"] = stored
                    break
            saved = self._save_project(project)
            return next(
                item
                for item in self._decorate_project(saved)["assets"]
                if item.get("assetId") == asset.get("assetId")
            )

    def get_transcript(self, project_id: str, asset_id: str) -> Dict[str, Any]:
        """Leitura da transcricao gravada (normalizada, mesmo a antiga)."""
        with self.lock:
            project = self._load_project(project_id)
            asset = self._asset(project, asset_id)
            stored = asset.get("transcript") or {}
            return {
                "assetId": asset.get("assetId"),
                "language": str(stored.get("language") or ""),
                "engine": str(stored.get("engine") or ""),
                "model": str(stored.get("model") or ""),
                "segments": self.normalize_transcript(stored.get("segments")),
                "createdAt": str(stored.get("createdAt") or ""),
            }

    def detect_asset_fillers(
        self, project_id: str, asset_id: str, language: Any = ""
    ) -> Dict[str, Any]:
        """Muletas do asset com tempo (item 26). Idioma: o da transcricao
        quando nao informado."""
        stored = self.get_transcript(project_id, asset_id)
        lang = str(language or "").strip() or str(stored.get("language") or "pt")
        fillers = detect_fillers(stored.get("segments"), lang)
        return {
            "assetId": stored.get("assetId"),
            "language": normalize_filler_language(lang),
            "fillers": fillers,
            "count": len(fillers),
            "hasWordTiming": any(
                isinstance(seg, dict) and seg.get("words")
                for seg in (stored.get("segments") or [])
            ),
        }

    def translate_transcript(
        self,
        project_id: str,
        asset_id: str,
        target_language: str,
        expected_revision: int,
        *,
        timeout: int = 180,
    ) -> Dict[str, Any]:
        """Traduz a transcricao gravada (item 29) via LLM local.

        Sincrono e potencialmente lento: chamar fora da thread da UI (o
        controller usa worker). Mesmos tempos, so o texto muda — por isso
        edicao por texto/paper/fillers continuam valendo. Grava em
        asset.translations[target].
        """
        alvo = normalize_translation_language(target_language)
        if not alvo:
            raise EditorSuiteError(
                "INVALID_LANGUAGE",
                f"Idioma alvo invalido. Use: {', '.join(sorted(TRANSLATION_LANGUAGES))}.",
                422,
            )
        stored = self.get_transcript(project_id, asset_id)
        segments = stored.get("segments") or []
        if not segments:
            raise EditorSuiteError(
                "NO_TRANSCRIPT",
                "Transcreva o asset antes de traduzir.",
                422,
            )
        origem = str(stored.get("language") or "")
        if normalize_translation_language(origem) == alvo:
            raise EditorSuiteError(
                "SAME_LANGUAGE",
                "A transcricao ja esta neste idioma.",
                422,
            )
        provedor = getattr(self, "_provider", None)
        if provedor is None:
            raise EditorSuiteError(
                "AI_NOT_CONFIGURED",
                "Nenhum provedor de IA configurado.",
                503,
            )
        try:
            provider = provedor()
        except Exception as exc:
            raise EditorSuiteError(
                "AI_NOT_CONFIGURED",
                f"Provedor de IA indisponivel: {exc}",
                503,
            ) from exc
        # Copia por chamada (nunca mexe na configuracao global): sem
        # thinking (resposta direta no formato) e teto folgado — com
        # thinking ligado o raciocinio comeria os tokens da legenda.
        try:
            import dataclasses as _dc

            provider.settings = _dc.replace(
                provider.settings,
                max_tokens=max(512, int(getattr(provider.settings, "max_tokens", 0) or 1024)),
                temperature=0.0,
                think=False,
            )
        except Exception:  # noqa: BLE001 - provedor sem settings mutavel
            pass
        de_nome = TRANSLATION_LANGUAGES.get(
            normalize_translation_language(origem), origem or "the source language"
        )
        para_nome = TRANSLATION_LANGUAGES[alvo]
        sistema = (
            f"You translate subtitles from {de_nome} to {para_nome}. "
            "Return ONLY the translated lines, one per line, in the exact format "
            "'N|translated text' with the same numbers and the same line count. "
            "No explanations, no extra lines."
        )
        traduzidos: List[str] = []
        for lote in build_translation_batches(segments):
            numeradas = "\n".join(
                f"{i + 1}|{seg.get('text') or ''}" for i, seg in enumerate(lote)
            )
            resposta = ""
            ultimo_erro: Optional[Exception] = None
            # Ollama carrega o modelo sob demanda: as primeiras chamadas
            # podem voltar vazias com o modelo ainda subindo (cold start de
            # ~15-60s num 9B). Ate 3 tentativas com 30s entre elas cobrem a
            # subida; erro de verdade passa adiante.
            for _tentativa in range(3):
                try:
                    resposta = provider.chat(
                        [
                            {"role": "system", "content": sistema},
                            {"role": "user", "content": numeradas},
                        ],
                        timeout=max(30, int(timeout or 180)),
                    )
                    ultimo_erro = None
                    break
                except Exception as exc:
                    ultimo_erro = exc
                    if "vazio" not in str(exc).lower() and "empty" not in str(exc).lower():
                        break
                    import time as _time

                    _time.sleep(30)
            if ultimo_erro is not None:
                raise EditorSuiteError(
                    "TRANSLATION_FAILED",
                    f"O modelo nao respondeu: {ultimo_erro}",
                    502,
                ) from ultimo_erro
            try:
                traduzidos.extend(parse_translation_batch(resposta, len(lote)))
            except ValueError as exc:
                raise EditorSuiteError(
                    "TRANSLATION_PARSE",
                    f"O modelo devolveu formato invalido ({exc}). "
                    "Troque o modelo no provedor e tente de novo.",
                    502,
                ) from exc
        saida = []
        for seg, texto in zip(segments, traduzidos, strict=True):
            saida.append(
                {
                    "start": seg.get("start"),
                    "end": seg.get("end"),
                    "text": texto,
                    "speaker": seg.get("speaker") or "Speaker 1",
                }
            )
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(expected_revision or 0))
            asset = self._asset(project, asset_id)
            translations = dict(asset.get("translations") or {})
            translations[alvo] = {
                "language": alvo,
                "sourceLanguage": origem,
                "engine": getattr(getattr(provider, "settings", None), "model", "")
                or "llm",
                "segments": saida,
                "createdAt": _now_iso(),
            }
            for item in project.get("assets", []):
                if item.get("assetId") == asset.get("assetId"):
                    item["translations"] = translations
                    break
            saved = self._save_project(project)
            return {
                "assetId": asset.get("assetId"),
                "language": alvo,
                "segments": saida,
                "revision": saved.get("revision"),
            }

    # -- item 121: estilo de legenda ----------------------------------
    def get_default_caption_style(self, project_id: str) -> Dict[str, Any]:
        """Estilo padrao do projeto (item 121), normalizado (nunca levanta)."""
        from editor_core.caption_style import normalize_caption_style

        try:
            project = self._load_project(project_id)
        except Exception:
            from editor_core.caption_style import DEFAULT_CAPTION_STYLE

            return dict(DEFAULT_CAPTION_STYLE)
        return normalize_caption_style(project.get("captionStyle"))

    def set_default_caption_style(
        self, project_id: str, style: Any, expected_revision: int
    ) -> Dict[str, Any]:
        """Define o estilo padrao do projeto (item 121). Afeta os clipes de
        legenda que NAO tem estilo proprio; a UI 'aplicar a todas' chama
        `set_caption_style` com todos os ids."""
        from editor_core.caption_style import normalize_caption_style

        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(expected_revision or 0))
            project["captionStyle"] = normalize_caption_style(style)
            saved = self._save_project(project)
        return {
            "captionStyle": saved.get("captionStyle"),
            "revision": saved.get("revision"),
        }

    def set_caption_style(
        self,
        project_id: str,
        clip_ids: Any,
        style: Any,
        expected_revision: int,
        *, update_default: bool = False,
    ) -> Dict[str, Any]:
        """Aplica `style` (item 121) aos clipes de texto indicados.

        `clip_ids`: lista de clipId; lista vazia/None = todos os clipes de
        legenda do projeto. Atualiza `captionStyle` de cada clipe (copia
        normalizada). Rev Atomica + revisao.
        """
        from editor_core.caption_style import normalize_caption_style

        alvos = set()
        if clip_ids:
            if isinstance(clip_ids, str):
                import json as _json

                try:
                    clip_ids = _json.loads(clip_ids)
                except Exception as exc:
                    raise EditorSuiteError('INVALID_CAPTION_TARGET','Informe uma lista válida de clipes de legenda.',422) from exc
            if not isinstance(clip_ids,(list,tuple)) or any(not isinstance(cid,str) or not cid for cid in clip_ids):
                raise EditorSuiteError('INVALID_CAPTION_TARGET','Informe uma lista válida de clipes de legenda.',422)
            for cid in clip_ids or []:
                if isinstance(cid, str) and cid:
                    alvos.add(cid)
        estilo = normalize_caption_style(style)
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(expected_revision or 0))
            from .timeline import _recusa_travado
            targets=[c for c in project.get('clips',[]) if c.get('track') in ('text','caption') and (not alvos or c['clipId'] in alvos)]
            if alvos and {c['clipId'] for c in targets}!=alvos:
                raise EditorSuiteError('NO_CAPTION_TARGET','Um clipe de legenda não existe mais ou tem tipo incompatível.',422)
            for clip in targets:
                _recusa_travado(clip)
            self._edit_track_ids(project,{str(c.get('trackId') or c['track']) for c in targets},False)
            atualizados: List[str] = []
            for clip in project.get("clips", []):
                if clip.get("track") not in ("text", "caption"):
                    continue
                if alvos and str(clip.get("clipId") or "") not in alvos:
                    continue
                clip["captionStyle"] = dict(estilo)
                atualizados.append(str(clip.get("clipId") or ""))
            if not atualizados and not update_default:
                raise EditorSuiteError(
                    "NO_CAPTION_TARGET",
                    "Nenhum clipe de legenda foi encontrado para estilizar.",
                    422,
                )
            if update_default:project['captionStyle']=dict(estilo)
            saved = self._save_project(project)
        return {
            "updated": len(atualizados),
            "clipIds": atualizados,
            "revision": saved.get("revision"),
        }

    # -- item 123: importacao de legendas (SRT/VTT/ASS/SSA) -------------
    def import_captions(self, project_id: str, spec: CaptionImport) -> Dict[str, Any]:
        """Importa um arquivo de legenda como clipes na faixa de legendas.

        `replaceExisting` remove o que ja veio do ASR ou de outra importacao
        (nunca cartoes de texto do usuario). O parser e puro; aqui so entram
        clipe normalizado, revisao atomica e persistencia.
        """
        from editor_core.caption_formats import parse_caption_text
        from copilot.task_groups import get_history

        parsed = parse_caption_text(
            spec.filename, spec.content, forced_format=spec.format or ""
        )
        segments = parsed["segments"]
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, int(spec.expectedRevision))
            history = get_history(self)
            before = history.capture(self, project_id)
            if spec.replaceExisting:
                project["clips"] = [
                    clip
                    for clip in project.get("clips", [])
                    if clip.get("generatedBy") not in ("offline_cpu_asr", "caption_import")
                ]
            base_order = len(
                [
                    clip
                    for clip in project.get("clips", [])
                    if clip.get("track") == "caption"
                ]
            )
            payloads = caption_clip_specs(
                segments,
                source_offset=spec.timelineStart,
                granularity="segment",
                label=str(spec.filename or "Legenda importada")[:160],
                language=str(spec.language or ""),
                job_id="",
                source="import",
                asset_id="",
                base_order=base_order,
                style=project.get("captionStyle"),
                generated_by="caption_import",
            )
            clip_ids: List[str] = []
            for payload in payloads:
                clip = self._normalize_clip(project, payload)
                project.setdefault("clips", []).append(clip)
                clip_ids.append(str(payload["clipId"]))
            if not clip_ids:
                raise EditorSuiteError(
                    "EMPTY_CAPTION_FILE",
                    "Nenhuma legenda com tempo valido foi encontrada no arquivo.",
                    422,
                )
            saved = self._save_project(project)
            history.commit(self, project_id, "Importar legendas", before)
        return {
            "format": parsed["format"],
            "imported": len(clip_ids),
            "captionClipIds": clip_ids,
            "revision": saved.get("revision"),
        }

    # -- item 124: exportacao de legendas (SRT/VTT/ASS/SSA) -------------
    @staticmethod
    def _caption_segments(
        project: Dict[str, Any], include_text: bool = False
    ) -> List[Dict[str, Any]]:
        """Segmentos de legenda do projeto (tempo de timeline, ordenados).

        Sem `include_text`, a faixa "text" so entra quando o clipe veio do
        ASR ou de importacao -- cartoes de texto do usuario ficam de fora.
        """
        marcadores = ("offline_cpu_asr", "caption_import")
        segmentos: List[Dict[str, Any]] = []
        for clip in project.get("clips", []):
            track = str(clip.get("track") or "")
            if track == "caption":
                pass
            elif track == "text":
                if not include_text and clip.get("generatedBy") not in marcadores:
                    continue
            else:
                continue
            texto = str(clip.get("text") or "").strip()
            if not texto:
                continue
            inicio = max(0.0, _float(clip.get("timelineStart"), 0.0))
            fim = inicio + max(0.0, _float(clip.get("duration"), 0.0))
            segmentos.append({"start": inicio, "end": fim, "text": texto})
        segmentos.sort(key=lambda seg: (seg["start"], seg["end"]))
        return segmentos

    def export_captions(self, project_id: str, spec: CaptionExport) -> Dict[str, Any]:
        """Escreve as legendas do projeto num arquivo SRT/VTT/ASS/SSA."""
        import os as _os
        from pathlib import Path

        from editor_core.caption_formats import build_caption_text, detect_caption_format

        with self.lock:
            project = self._load_project(project_id)
            segmentos = self._caption_segments(project, bool(spec.includeTextTrack))
            if not segmentos:
                raise EditorSuiteError(
                    "NO_CAPTIONS_TO_EXPORT",
                    "Nao ha legendas para exportar.",
                    422,
                )
            fmt = str(spec.format or "").strip().lower()
            if fmt not in ("srt", "vtt", "ass", "ssa"):
                fmt = detect_caption_format(spec.filename) or detect_caption_format(
                    spec.destination
                )
            if fmt not in ("srt", "vtt", "ass", "ssa"):
                raise EditorSuiteError(
                    "UNSUPPORTED_CAPTION_FORMAT",
                    "Formato nao suportado. Use SRT, VTT, ASS ou SSA.",
                    422,
                )
            texto = build_caption_text(segmentos, fmt)
            destino = Path(spec.destination)
            try:
                destino.parent.mkdir(parents=True, exist_ok=True)
                temporario = destino.with_name(destino.name + ".tmp")
                temporario.write_text(texto, encoding="utf-8", newline="")
                _os.replace(temporario, destino)
            except OSError as exc:
                raise EditorSuiteError(
                    "CAPTION_EXPORT_FAILED",
                    f"Nao foi possivel gravar a legenda: {exc}",
                    500,
                ) from exc
        return {
            "format": fmt,
            "count": len(segmentos),
            "path": str(destino),
            "bytes": len(texto.encode("utf-8")),
        }

    def write_caption_sidecar(
        self,
        project: Dict[str, Any],
        video_path: Any,
        fmt: str,
        *,
        window: Optional[Tuple[float, float]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Item 126: grava a legenda ao lado do video exportado.

        Devolve {format, path, count} ou None quando nao ha legenda/formato
        valido. Falhas de escrita/relógio são devolvidas ao worker, que mantém
        o vídeo pronto e registra o aviso em vez de ocultar a falha.

        `window` (item 364) e a regiao In/Out em tempo CRONOLOGICO da
        timeline: janela e segmentos passam ao relógio de saída composto
        antes do recorte e rebase em0, igual ao vídeo com transições.
        """
        import tempfile
        from pathlib import Path

        from editor_core.caption_formats import build_caption_text
        from .caption_delivery import output_segments
        from .group_composition import sequence_source_clock
        from .render_graph import to_output_time

        formato = str(fmt or "").strip().lower()
        if formato not in ("srt", "vtt", "ass", "ssa"):
            return None
        segmentos = output_segments(project)
        if window:
            clock = sequence_source_clock(project)
            segmentos = recorta_segmentos_na_janela(segmentos,
                to_output_time(window[0],clock.time_map),min(clock.duration,to_output_time(window[1],clock.time_map)))
        if not segmentos:
            return None
        texto = build_caption_text(segmentos, formato)
        destino = Path(video_path).with_suffix("." + formato)
        temporario = None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',newline='',dir=destino.parent,
                                             prefix='.pvs-caption-',suffix='.tmp',delete=False) as stream:
                temporario = Path(stream.name)
                stream.write(texto)
            destino = self._publish_export(temporario,destino)
        finally:
            if temporario is not None:
                temporario.unlink(missing_ok=True)
        return {"format": formato, "path": str(destino), "count": len(segmentos)}

    def _transcribe_cpu(
        self,
        model_path: Path,
        audio_path: Path,
        *,
        language: Optional[str],
        duration: float,
        on_progress: Callable[[int], None],
        should_abort: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise EditorSuiteError(
                "OFFLINE_ASR_UNAVAILABLE",
                "Faster Whisper nao esta instalado.",
                503,
            ) from exc
        try:
            with self.asr_lock:
                resolved_model = str(model_path.resolve())
                if self._asr_model is None or self._asr_model_path != resolved_model:
                    self._asr_model = WhisperModel(
                        resolved_model,
                        device="cpu",
                        compute_type="int8",
                        local_files_only=True,
                        cpu_threads=max(1, min(8, (os.cpu_count() or 4) // 2)),
                        num_workers=1,
                    )
                    self._asr_model_path = resolved_model
                segments_iter, info = self._asr_model.transcribe(
                    str(audio_path),
                    language=(language or None),
                    beam_size=3,
                    vad_filter=True,
                    # Item 23: timestamps por PALAVRA (text-based editing,
                    # paper edit e filler detection precisam do tempo de
                    # cada palavra, nao so do segmento).
                    word_timestamps=True,
                    condition_on_previous_text=True,
                )
                segments: List[Dict[str, Any]] = []
                for segment in segments_iter:
                    text = " ".join(str(segment.text or "").split()).strip()
                    if not text:
                        continue
                    start = max(0.0, _float(segment.start, 0.0))
                    end = max(start + 0.04, _float(segment.end, start + 0.04))
                    words: List[Dict[str, Any]] = []
                    for word in (segment.words or []):
                        token = " ".join(str(word.word or "").split()).strip()
                        if not token:
                            continue
                        wstart = max(0.0, _float(word.start, start))
                        wend = max(wstart + 0.01, _float(word.end, end))
                        words.append(
                            {
                                "start": round(wstart, 3),
                                "end": round(min(wend, end), 3),
                                "text": token[:200],
                                "probability": round(
                                    max(0.0, min(1.0, _float(word.probability, 0.0))), 3
                                ),
                            }
                        )
                    confidence = (
                        round(
                            sum(w["probability"] for w in words) / len(words), 3
                        )
                        if words
                        else 0.0
                    )
                    segments.append(
                        {
                            "start": round(start, 3),
                            "end": round(end, 3),
                            "text": text[:2000],
                            "words": words,
                            "confidence": confidence,
                            # Sem modelo de diarizacao local: tudo nasce num
                            # locutor so; o dado aceita varios (rename e
                            # reatribuicao funcionam, a deteccao nao separa).
                            "speaker": "Speaker 1",
                        }
                    )
                    ratio = min(1.0, end / max(0.1, duration))
                    on_progress(45 + int(ratio * 40))
                    # 0.3: o Whisper roda dentro do processo, entao nao existe
                    # processo externo para matar. Checamos o cancelamento a
                    # cada segmento e abandonamos a transcricao de verdade.
                    if should_abort is not None and should_abort():
                        raise _CaptionCanceled()
                return {
                    "language": str(getattr(info, "language", "") or language or ""),
                    "segments": segments,
                }
        except _CaptionCanceled:
            raise
        except EditorSuiteError:
            raise
        except Exception as exc:
            raise EditorSuiteError(
                "CAPTION_TRANSCRIPTION_FAILED",
                "O Faster Whisper local nao conseguiu transcrever o audio.",
                500,
                str(exc)[:2000],
            ) from exc

    def transcribe_short_audio(
        self,
        audio_path: Path,
        *,
        language: Optional[str] = "pt",
        max_duration_seconds: float = 120.0,
    ) -> Dict[str, Any]:
        """Transcreve um ditado curto sem persistir o audio nem usar a GPU."""

        source = Path(audio_path).resolve()
        if not source.is_file():
            raise EditorSuiteError(
                "INVALID_AUDIO",
                "O audio enviado nao foi encontrado.",
                422,
            )
        normalized_language = (language or "").strip().lower() or None
        if normalized_language not in {None, "pt", "en"}:
            raise EditorSuiteError(
                "INVALID_LANGUAGE",
                "Use portugues, ingles ou deteccao automatica.",
                422,
            )
        max_duration = max(1.0, min(300.0, float(max_duration_seconds)))
        source_probe = self._probe(source)
        if not source_probe.get("hasAudio"):
            raise EditorSuiteError(
                "INVALID_AUDIO",
                "O arquivo enviado nao contem uma faixa de audio.",
                422,
            )

        model_path = self._resolve_offline_whisper_model()
        with tempfile.TemporaryDirectory(prefix="maestro-dictation-") as work_dir:
            normalized = Path(work_dir) / "dictation.wav"
            command = [
                self.ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-vn",
                "-t",
                f"{max_duration + 1.0:.3f}",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(normalized),
            ]
            try:
                process = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=60,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise EditorSuiteError(
                    "AUDIO_PREPARATION_FAILED",
                    "Nao foi possivel preparar o audio para transcricao.",
                    503,
                ) from exc
            if process.returncode != 0 or not normalized.is_file():
                raise EditorSuiteError(
                    "INVALID_AUDIO",
                    "O arquivo de audio esta corrompido ou usa um formato nao suportado.",
                    422,
                )

            probe = self._probe(normalized)
            duration = _float(probe.get("duration"), 0.0)
            if duration <= 0:
                raise EditorSuiteError(
                    "INVALID_AUDIO",
                    "Nao foi possivel medir a duracao do audio.",
                    422,
                )
            if duration > max_duration + 0.25:
                raise EditorSuiteError(
                    "AUDIO_TOO_LONG",
                    f"O ditado pode ter no maximo {int(max_duration)} segundos.",
                    413,
                )

            transcription = self._transcribe_cpu(
                model_path,
                normalized,
                language=normalized_language,
                duration=duration,
                on_progress=lambda _progress: None,
            )
            segments = transcription.get("segments")
            if not isinstance(segments, list):
                segments = []
            text = " ".join(
                str(segment.get("text") or "").strip()
                for segment in segments
                if isinstance(segment, dict) and str(segment.get("text") or "").strip()
            ).strip()
            if not text:
                raise EditorSuiteError(
                    "NO_SPEECH_DETECTED",
                    "Nenhuma fala foi detectada no audio.",
                    422,
                )
            model_name = next(
                (
                    item["name"]
                    for item in self._offline_whisper_models()
                    if Path(item["path"]).resolve() == model_path.resolve()
                ),
                model_path.name,
            )
            return {
                "text": text[:12000],
                "language": str(transcription.get("language") or normalized_language or ""),
                "durationSeconds": round(duration, 3),
                "segmentCount": len(segments),
                "engine": "faster-whisper",
                "model": model_name,
                "device": "cpu",
                "computeType": "int8",
            }

    def start_captions(self, project_id: str, spec: CaptionCreate) -> Dict[str, Any]:
        from .program_audio import has_sources,signature,asset_signature
        model_path = self._resolve_offline_whisper_model()
        with self.lock:
            project = self._load_project(project_id)
            self._check_revision(project, spec.expectedRevision)
            if spec.source == "asset":
                if not spec.assetId:
                    raise EditorSuiteError(
                        "CAPTION_ASSET_REQUIRED",
                        "Escolha um arquivo de audio ou video para transcrever.",
                    )
                asset = self._asset(project, spec.assetId)
                if not asset.get("hasAudio"):
                    raise EditorSuiteError(
                        "CAPTION_SOURCE_HAS_NO_AUDIO",
                        "O arquivo escolhido nao contem audio.",
                    )
            elif spec.assetId:
                raise EditorSuiteError(
                    "AMBIGUOUS_CAPTION_SOURCE",
                    "Para transcrever a timeline, nao envie assetId.",
                )
            elif not has_sources(self,project):
                raise EditorSuiteError(
                    "CAPTION_SOURCE_HAS_NO_AUDIO",
                    "Nenhum audio utilizavel para transcrever: coloque na "
                    "timeline um clipe com som, ou envie um video/audio que "
                    "tenha faixa de som (os clipes atuais estao mutados ou "
                    "sem audio).",
                )
            worker_spec=spec.model_dump()
            if spec.source=='project':worker_spec['_programSignature']=signature(self,project)
            else:worker_spec['_assetSignature']=asset_signature(self,project,spec.assetId)
            job = self._create_job(project_id, "analysis" if spec.mode == "analyze" else "captions", "Transcricao local na fila.")
            job = self._update_job(
                job["jobId"],
                sourceRevision=int(project["revision"]),
                source=spec.source,
                sourceAssetId=spec.assetId,
                engine="faster-whisper",
                device="cpu",
                computeType="int8",
            )
            job = self._capture_job_request(job,project,spec.model_dump(exclude_none=True))
            project_snapshot = _clone(project)
        thread = threading.Thread(
            target=self._captions_worker,
            args=(
                job["jobId"],
                project_id,
                worker_spec,
                project_snapshot,
                str(model_path),
            ),
            name=f"maestro-editor-captions-{job['jobId'][:8]}",
            daemon=True,
        )
        thread.start()
        return job

    def _captions_worker(
        self,
        job_id: str,
        project_id: str,
        spec: Dict[str, Any],
        project_snapshot: Dict[str, Any],
        model_path: str,
    ) -> None:
        work_dir = self.runtime_root / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            audio_path = work_dir / "caption_source.wav"
            self._update_job(
                job_id,
                status="running",
                progress=5,
                message="Preparando audio localmente.",
            )
            if not self._prepare_caption_audio(
                job_id,
                project_snapshot,
                spec,
                audio_path,
            ):
                return
            probe = self._probe(audio_path)
            spec['_preparedDuration']=float(probe['duration'])
            self._update_job(
                job_id,
                progress=40,
                message="Transcrevendo em CPU, sem enviar arquivos para a nuvem.",
            )
            transcription = self._transcribe_cpu(
                Path(model_path),
                audio_path,
                language=spec.get("language"),
                duration=max(0.1, _float(probe.get("duration"), 0.0)),
                on_progress=lambda progress: self._update_job(
                    job_id,
                    progress=max(40, min(88, int(progress))),
                    message="Transcrevendo em CPU, sem enviar arquivos para a nuvem.",
                ),
                should_abort=lambda: self.get_job(job_id).get("status") == "canceling",
            )
            segments = transcription.get("segments")
            if not isinstance(segments, list) or not segments:
                raise EditorSuiteError(
                    "NO_SPEECH_DETECTED",
                    "Nenhuma fala foi detectada no audio escolhido.",
                )
            if self.get_job(job_id).get("status") == "canceling":
                self._update_job(
                    job_id,
                    status="canceled",
                    progress=100,
                    message="Geracao de legendas cancelada.",
                )
                return
            if spec.get("mode") == "analyze":
                analysis = {
                    "analysisId": job_id,
                    "projectId": project_id,
                    "sourceRevision": int(spec["expectedRevision"]),
                    "source": spec.get("source"),
                    "assetId": spec.get("assetId"),
                    "language": transcription.get("language") or spec.get("language"),
                    "segments": segments,
                    "createdAt": _now_iso(),
                }
                from .transcript_edit import publish_analysis
                publish_analysis(self,job_id,project_id,spec,project_snapshot,analysis,model_path)
                return
            self._update_job(job_id, progress=92, message="Aplicando legendas ao projeto de forma atomica.")
            with self.lock,self.job_service.lock:
                project = self._load_project(project_id)
                if self.job_service.is_canceled(job_id):raise _CaptionCanceled()
                from .caption_publication import validate_apply
                removed=validate_apply(self,project,project_snapshot,spec)
                from .transcript_edit import caption_lane
                from copilot.task_groups import get_history
                history=get_history(self);before=history.capture(self,project_id)
                lane=caption_lane(project)
                project['clips']=[c for c in project['clips'] if c['clipId'] not in removed]
                source_offset = (
                    _float(spec.get("timelineStart"), 0.0)
                    if spec.get("source") == "asset"
                    else 0.0
                )
                base_order = len(
                    [
                        clip
                        for clip in project.get("clips", [])
                        if clip.get("track") == "caption"
                    ]
                )
                caption_ids: List[str] = []
                payloads = caption_clip_specs(
                    segments,
                    source_offset=source_offset,
                    granularity=str(spec.get("granularity") or "segment"),
                    language=str(
                        transcription.get("language") or spec.get("language") or ""
                    ),
                    job_id=job_id,
                    source=str(spec.get("source") or ""),
                    asset_id=str(spec.get("assetId") or ""),
                    base_order=base_order,
                    style=spec.get("style") or project.get("captionStyle"),
                )
                if spec.get('source')=='project':
                    from .sequence_transcript import place_payloads
                    place_payloads(project,payloads)
                for payload in payloads:
                    payload['trackId']=lane['trackId']
                    clip = self._normalize_clip(project, payload)
                    project.setdefault("clips", []).append(clip)
                    caption_ids.append(str(payload["clipId"]))
                if not caption_ids:
                    raise EditorSuiteError(
                        "NO_SPEECH_DETECTED",
                        "Nenhuma fala utilizavel foi detectada no audio escolhido.",
                    )
                saved = self._save_project(project)
                history.commit(self, project_id, "Gerar legendas", before)
                decorated = self._decorate_project(saved)
                self._update_job(
                    job_id,
                    status="completed",
                    progress=100,
                    message=f"{len(caption_ids)} legendas adicionadas ao projeto.",
                    result={
                        "captionCount": len(caption_ids),
                        "captionClipIds": caption_ids,
                        "language": transcription.get("language") or spec.get("language") or "",
                        "project": decorated,
                    },
                )
        except _CaptionCanceled:
            self._update_job(
                job_id,
                status="canceled",
                progress=100,
                message="Geracao de legendas cancelada.",
            )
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
                message="Falha inesperada ao gerar legendas.",
                error={"code": "CAPTION_GENERATION_FAILED", "message": str(exc)},
            )
        finally:
            self.unregister_process(job_id)
            shutil.rmtree(work_dir, ignore_errors=True)
            self._finalize_job(job_id)
