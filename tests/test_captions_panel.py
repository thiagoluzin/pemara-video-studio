"""FASE 17 (rapida): CaptionController — maquina de estados com suite fake.

Whisper de verdade vive em `tests/test_captions.py` (lento).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtCore = pytest.importorskip("PySide6.QtCore")

from desktop.controllers.caption_controller import CaptionController  # noqa: E402


class FakeCaptions:
    def __init__(self) -> None:
        self.jobs: dict = {}
        self.canceled: list = []
        self.specs: list = []
        self.imported: object = None
        self.exported: object = None
        self.project = {
            "projectId": "proj1",
            "revision": 2,
            "assets": [
                {"assetId": "a1", "name": "voz.wav", "kind": "audio", "hasAudio": True},
                {"assetId": "v1", "name": "foto.png", "kind": "image", "hasAudio": False},
            ],
            "clips": [],
        }

    def get_project(self, pid):
        return dict(self.project)

    def start_captions(self, pid, spec):
        self.specs.append(spec)
        self.jobs["job1"] = {
            "jobId": "job1",
            "status": "running",
            "polls": 0,
            "progress": 10,
            "message": "Ouvindo.",
        }
        return {"jobId": "job1"}

    def get_job(self, job_id):
        job = self.jobs[job_id]
        if job_id in self.canceled:
            return {"jobId": job_id, "status": "canceled", "message": "X"}
        job["polls"] += 1
        if job["polls"] >= 2:
            return {
                "jobId": job_id,
                "status": "completed",
                "progress": 100,
                "message": "Pronto.",
                "result": {
                    "analysis": {
                        "segments": [
                            {"start": 0.5, "end": 1.5, "text": "Hello world"},
                            {"start": 2.0, "end": 3.0, "text": "Testing one two"},
                        ]
                    }
                },
            }
        return dict(job)

    def cancel_job(self, job_id):
        self.canceled.append(job_id)
        return {"ok": True}

    def capabilities(self):
        return {"captions": {"offlineCpuAsr": True, "models": ["small"], "model": "small"}}

    def get_default_caption_style(self, pid):
        from editor_core.caption_style import DEFAULT_CAPTION_STYLE

        return dict(DEFAULT_CAPTION_STYLE)

    def import_captions(self, pid, spec):
        self.imported = spec
        return {"format": "srt", "imported": 1, "captionClipIds": []}

    def export_captions(self, pid, spec):
        self.exported = spec
        return {"format": "srt", "count": 2, "path": spec.destination, "bytes": 12}


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def _wait_for(predicate, timeout_ms=8000):
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setInterval(100)
    timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    timer.start()
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return predicate()


@pytest.fixture()
def ctl():
    _app()
    controller = CaptionController(FakeCaptions())
    controller.setProjectId("proj1")
    return controller


def test_transcribe_search_goto(ctl):
    assert ctl.property("state") == "idle"
    assets = ctl.transcribableAssets()
    assert [a["assetId"] for a in assets] == ["", "a1"]  # timeline + audio
    assert ctl.startTranscription("a1") is True
    assert ctl.property("state") == "working"
    assert _wait_for(lambda: ctl.property("state") == "done")
    assert len(ctl.property("transcript")) == 2
    matches = ctl.searchPhrase("world")
    assert len(matches) == 1 and matches[0]["start"] == 0.5
    assert ctl.searchPhrase("zzz") == []
    assert ctl.searchPhrase("") == []
    heard: list = []
    ctl.phraseFound.connect(heard.append)
    ctl.gotoPhrase(2.0)
    assert heard == [2.0]
    ctl.gotoPhrase(-5)
    assert heard[-1] == 0.0


def test_cancel_e_guards():
    _app()
    controller = CaptionController(FakeCaptions())
    errors: list = []
    controller.errorOccurred.connect(errors.append)
    assert controller.startTranscription("a1") is False  # sem projeto
    assert controller.cancelTranscription() is False
    assert errors
    controller.setProjectId("proj1")
    assert controller.startTranscription("a1") is True
    assert controller.startTranscription("a1") is False  # busy barra
    assert controller.cancelTranscription() is True
    assert _wait_for(lambda: controller.property("state") == "idle")


def test_whisper_status(ctl):
    status = ctl.whisperStatus()
    assert status == {"ready": True, "models": ["small"], "model": "small"}


def test_granularity_word_vai_para_o_spec(ctl):
    assert ctl.property("granularity") == "segment"
    ctl.setGranularity("word")
    assert ctl.property("granularity") == "word"
    assert ctl.createCaptions("a1") is True
    assert ctl._suite.specs[-1].granularity == "word"
    assert _wait_for(lambda: ctl.property("state") == "done")


def test_granularity_invalida_cai_para_segment(ctl):
    ctl.setGranularity("karaoke")
    assert ctl.property("granularity") == "segment"


def test_analyze_ignora_granularidade_word(ctl):
    # Analyze so transcreve: nao gera clipes, entao nao faz sentido "word".
    ctl.setGranularity("word")
    assert ctl.startTranscription("a1") is True
    assert ctl._suite.specs[-1].granularity == "segment"
    assert _wait_for(lambda: ctl.property("state") == "done")


def test_import_caption_file_le_e_chama_suite(tmp_path):
    _app()
    fake = FakeCaptions()
    ctl = CaptionController(fake)
    ctl.setProjectId("proj1")
    src = tmp_path / "fala.srt"
    src.write_text("1\n00:00:01,000 --> 00:00:02,000\nOla\n", encoding="utf-8")
    assert ctl.importCaptionFile(str(src)) is True
    assert fake.imported.filename == "fala.srt"
    assert fake.imported.content.startswith("1")
    assert fake.imported.expectedRevision == 2
    assert fake.imported.replaceExisting is True


def test_import_caption_file_caminho_vazio_avisa():
    _app()
    ctl = CaptionController(FakeCaptions())
    ctl.setProjectId("proj1")
    erros: list = []
    ctl.errorOccurred.connect(erros.append)
    assert ctl.importCaptionFile("") is False
    assert erros


def test_export_caption_file_chama_suite(tmp_path):
    _app()
    fake = FakeCaptions()
    ctl = CaptionController(fake)
    ctl.setProjectId("proj1")
    destino = tmp_path / "saida.srt"
    assert ctl.exportCaptionFile(str(destino)) is True
    assert fake.exported.filename == "saida.srt"
    assert fake.exported.destination == str(destino)


def test_export_caption_file_sem_projeto_avisa():
    _app()
    ctl = CaptionController(FakeCaptions())
    erros: list = []
    ctl.errorOccurred.connect(erros.append)
    assert ctl.exportCaptionFile("x.srt") is False
    assert erros


def test_caption_qml():
    qml = REPO_ROOT / "desktop" / "qml" / "CaptionDialog.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "controller" in text and "searchPhrase" in text and "gotoPhrase" in text
    # Item 121: painel de estilo ligado aos slots do controller.
    for needed in ("setCaptionStyle", "setDefaultCaptionStyle",
                   "getDefaultCaptionStyle", "styleObj", "Posição"):
        assert needed in text, f"faltou {needed} no CaptionDialog"
    # Item 120: controle de quebra por frase/palavra ligado ao controller.
    for needed in ("setGranularity", "granularity", "Palavras (karaoke)"):
        assert needed in text, f"faltou {needed} no CaptionDialog"
    # Item 123: botao de importar legenda ligado ao slot do controller.
    for needed in ("importCaptionFile", "Importar", "FileDialog"):
        assert needed in text, f"faltou {needed} no CaptionDialog"
    # Item 124: botao de exportar legenda ligado ao slot do controller.
    for needed in ("exportCaptionFile", "Exportar"):
        assert needed in text, f"faltou {needed} no CaptionDialog"
    for banned in ("backend", "XMLHttpRequest", "fetch("):
        assert banned not in text
    main = (REPO_ROOT / "desktop" / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert "CaptionDialog" in main and "captionController" in main
    # Player recebe o controller de legendas para a previsao WYSIWYG.
    assert "captionController: captionController" in main


def test_player_qml_caption_overlay():
    player = (REPO_ROOT / "desktop" / "qml" / "Player.qml").read_text(encoding="utf-8")
    assert "captionController" in player
    assert "captionForTime" in player
    assert "captionLayer" in player


# ---------------------------------------------------------------------
# Item 23 (Transcription Engine): palavras, confianca, locutor e
# persistencia no asset. Sem modelo aqui (rapida); o Whisper de verdade
# vive em test_captions.py.
# ---------------------------------------------------------------------


def _suite_nova(tmp_path):
    from app.bootstrap import create_suite

    suite = create_suite(tmp_path / "editor_suite")
    from editor_suite import ClipCreate, ProjectCreate

    projeto = suite.create_project(ProjectCreate(name="TR"))
    return suite, projeto["projectId"], ClipCreate


def _inject_audio(suite, project_id, asset_id="audfake23"):
    import json as _json

    path = suite.projects_root / project_id / "project.json"
    project = _json.loads(path.read_text(encoding="utf-8"))
    project.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": "audio", "hasAudio": True, "name": "voz.wav"}
    )
    path.write_text(_json.dumps(project), encoding="utf-8")
    return asset_id


def test_normalize_transcript_limpa_e_ordena(tmp_path):
    suite, _pid, _Clip = _suite_nova(tmp_path)
    try:
        sujo = [
            {"start": 5.0, "end": 6.0, "text": "mundo",
             "words": [{"start": 5.0, "end": 5.4, "text": "mun", "probability": 0.5},
                       {"start": 5.4, "end": 9.9, "text": "do", "probability": 0.9}]},
            {"start": -2.0, "end": 1.0, "text": "  olá   mundo  ",
             "confidence": 0.7, "speaker": "Ana"},
            {"start": 2.0, "end": 2.0, "text": "   "},
            "lixo",
        ]
        limpos = suite.normalize_transcript(sujo)
        assert [s["text"] for s in limpos] == ["olá mundo", "mundo"]
        # Palavra presa ao segmento (end 9.9 -> 6.0) e confianca recalculada.
        assert limpos[1]["words"][1]["end"] == pytest.approx(6.0)
        assert limpos[1]["confidence"] == pytest.approx(0.7, abs=0.01)
        assert limpos[0]["confidence"] == pytest.approx(0.7)
        assert limpos[0]["speaker"] == "Ana"
        assert limpos[1]["speaker"] == "Speaker 1"
        assert suite.normalize_transcript("nada") == []
    finally:
        from app.bootstrap import shutdown_suite

        shutdown_suite(suite)


def test_save_get_transcript_roundtrip(tmp_path):
    suite, pid, _Clip = _suite_nova(tmp_path)
    try:
        asset = _inject_audio(suite, pid)
        revisao = int(suite.get_project(pid).get("revision") or 0)
        gravado = suite.save_transcript(
            pid, asset, revisao,
            {"language": "pt", "engine": "faster-whisper", "model": "small",
             "segments": [{"start": 0.5, "end": 1.5, "text": "olá mundo",
                           "words": [{"start": 0.5, "end": 0.9, "text": "olá", "probability": 0.8}],
                           "speaker": "Speaker 1"}]},
        )
        assert gravado["transcript"]["segments"][0]["words"][0]["text"] == "olá"
        lido = suite.get_transcript(pid, asset)
        assert lido["language"] == "pt"
        assert len(lido["segments"]) == 1
        assert lido["segments"][0]["confidence"] == pytest.approx(0.8)
    finally:
        from app.bootstrap import shutdown_suite

        shutdown_suite(suite)


def test_save_transcript_recusa_sem_audio_e_revisao_velha(tmp_path):
    from editor_suite import EditorSuiteError

    suite, pid, _Clip = _suite_nova(tmp_path)
    try:
        _inject_audio(suite, pid, asset_id="ok")
        revisao = int(suite.get_project(pid).get("revision") or 0)
        with pytest.raises(EditorSuiteError) as bravo:
            suite.save_transcript(pid, "inexistente", revisao, {"segments": []})
        assert bravo.value.code == "ASSET_NOT_FOUND"
        with pytest.raises(EditorSuiteError) as bravo2:
            suite.save_transcript(pid, "ok", revisao + 99, {"segments": []})
        assert bravo2.value.code == "REVISION_CONFLICT"
    finally:
        from app.bootstrap import shutdown_suite

        shutdown_suite(suite)


# ---------------------------------------------------------------------
# Item 26 (Filler word detection): muletas com tempo, por idioma.
# ---------------------------------------------------------------------

_SEGMENTOS_MULETA = [
    {"start": 0.0, "end": 2.0, "text": "é tipo isso né",
     "words": [
         {"start": 0.0, "end": 0.3, "text": "é", "probability": 0.9},
         {"start": 0.3, "end": 0.8, "text": "tipo", "probability": 0.8},
         {"start": 0.8, "end": 1.2, "text": "isso", "probability": 0.95},
         {"start": 1.2, "end": 1.5, "text": "né?", "probability": 0.7},
     ]},
    {"start": 3.0, "end": 4.0, "text": "então vamos", "words": [
        {"start": 3.0, "end": 3.4, "text": "então", "probability": 0.9},
        {"start": 3.4, "end": 3.8, "text": "vamos", "probability": 0.9},
    ]},
]


def test_detect_fillers_pt_casa_muleta_e_pula_palavra_valida():
    from editor_core.captions import detect_fillers

    achados = detect_fillers(_SEGMENTOS_MULETA, "pt")
    assert [a["text"] for a in achados] == ["é", "tipo", "né?"]
    assert achados[0]["start"] == pytest.approx(0.0)
    # "então" nao e muleta na lista conservadora.
    assert all(a["start"] < 3.0 for a in achados)
    assert detect_fillers("nada", "pt") == []
    assert detect_fillers(_SEGMENTOS_MULETA, "xx") == detect_fillers(_SEGMENTOS_MULETA, "pt")


def test_detect_fillers_en_usa_lista_inglesa():
    from editor_core.captions import detect_fillers

    segs = [{"start": 0.0, "end": 1.0, "text": "well like this",
             "words": [{"start": 0.0, "end": 0.3, "text": "well", "probability": 0.9},
                       {"start": 0.3, "end": 0.6, "text": "like", "probability": 0.8},
                       {"start": 0.6, "end": 1.0, "text": "this", "probability": 0.9}]}]
    assert [a["text"] for a in detect_fillers(segs, "en")] == ["well", "like"]
    assert detect_fillers(segs, "pt") == []


def test_detect_asset_fillers_no_asset_gravado_e_controller(tmp_path):
    _app()
    suite, pid, _Clip = _suite_nova(tmp_path)
    try:
        asset = _inject_audio(suite, pid, asset_id="muleta01")
        revisao = int(suite.get_project(pid).get("revision") or 0)
        suite.save_transcript(
            pid, asset, revisao,
            {"language": "pt", "segments": _SEGMENTOS_MULETA},
        )
        resultado = suite.detect_asset_fillers(pid, asset, "")
        assert resultado["language"] == "pt"
        assert resultado["count"] == 3
        assert resultado["hasWordTiming"] is True

        sem_palavras = suite.detect_asset_fillers(pid, asset, "en")
        assert sem_palavras["count"] == 0

        ctl = CaptionController(suite)
        ctl.setProjectId(pid)
        assert ctl.detectFillers(asset, "") is True
        assert len(ctl.property("fillers")) == 3
        assert ctl.property("fillerLanguage") == "pt"
        assert ctl.detectFillers("inexistente123456", "") is False
    finally:
        from app.bootstrap import shutdown_suite

        shutdown_suite(suite)


# ---------------------------------------------------------------------
# Item 29 (Traducao): lotes, parser rigoroso e recusas sem LLM.
# O Ollama de verdade vive em test_captions.py (lento).
# ---------------------------------------------------------------------

_SEGS_TRAD = [
    {"start": 0.0, "end": 1.0, "text": "olá mundo"},
    {"start": 1.0, "end": 2.0, "text": "tudo bem?"},
]


def test_translation_batches_e_parser():
    from editor_core.captions import (
        build_translation_batches,
        normalize_translation_language,
        parse_translation_batch,
    )

    assert normalize_translation_language("EN") == "en"
    assert normalize_translation_language("xx") == ""
    lotes = build_translation_batches(_SEGS_TRAD * 25, 20)
    assert [len(l) for l in lotes] == [20, 20, 10]
    assert build_translation_batches([]) == []

    assert parse_translation_batch("1|hello world\n2|how are you?", 2) == [
        "hello world",
        "how are you?",
    ]
    # Fora de ordem na resposta, ordem certa na saida.
    assert parse_translation_batch("2|b\n1|a", 2) == ["a", "b"]
    for ruim in ("1|a", "1|a\n2|b\n3|c", "a|b", "1|", "1|a\n1|b", "3|a\n4|b"):
        try:
            parse_translation_batch(ruim, 2)
        except ValueError:
            continue
        raise AssertionError(f"parser aceitou: {ruim!r}")


def test_translate_recusa_sem_transcricao_e_mesmo_idioma(tmp_path):
    from editor_suite import EditorSuiteError

    suite, pid, _Clip = _suite_nova(tmp_path)
    try:
        asset = _inject_audio(suite, pid, asset_id="tradfake01")
        revisao = int(suite.get_project(pid).get("revision") or 0)
        # Idioma invalido recusa antes de qualquer LLM.
        with pytest.raises(EditorSuiteError) as bravo:
            suite.translate_transcript(pid, asset, "xx", revisao)
        assert bravo.value.code == "INVALID_LANGUAGE"
        # Sem transcricao gravada, nada para traduzir.
        with pytest.raises(EditorSuiteError) as bravo2:
            suite.translate_transcript(pid, asset, "en", revisao)
        assert bravo2.value.code == "NO_TRANSCRIPT"
        # Mesmo idioma nao traduz.
        suite.save_transcript(
            pid, asset, revisao,
            {"language": "pt", "segments": _SEGS_TRAD},
        )
        revisao2 = int(suite.get_project(pid).get("revision") or 0)
        with pytest.raises(EditorSuiteError) as bravo3:
            suite.translate_transcript(pid, asset, "pt", revisao2)
        assert bravo3.value.code == "SAME_LANGUAGE"
    finally:
        from app.bootstrap import shutdown_suite

        shutdown_suite(suite)


# ---------------------------------------------------------------------
# Item 121 (Caption Styling): estilo de legenda no controller — default,
# mutacao em massa, leitura por tempo (WYSIWYG) e ids.
# ---------------------------------------------------------------------


def test_caption_style_controller_roundtrip(tmp_path):
    suite, pid, ClipCreate = _suite_nova(tmp_path)
    try:
        revisao = int(suite.get_project(pid).get("revision") or 0)
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=revisao, track="text", text="Ola legenda",
                timelineStart=0.0, duration=1.0,
            ),
        )
        ctl = CaptionController(suite)
        ctl.setProjectId(pid)

        # Estilo padrao normalizado.
        default = ctl.getDefaultCaptionStyle()
        assert default["position"] == "bottom"
        assert "fontColorQml" not in default  # so o captionForTime injeta

        # Aplica a todas as legendas (clipIds vazio).
        estilo = {
            "fontSize": 0.09, "fontColor": "#FFFF00FF", "position": "top",
            "safeArea": True, "background": False, "strokeWidth": 0,
            "animation": "none",
        }
        assert ctl.setCaptionStyle([], estilo) is True
        proj = suite.get_project(pid)
        texto = next(c for c in proj["clips"] if c.get("track") == "text")
        assert texto["captionStyle"]["position"] == "top"
        assert texto["captionStyle"]["fontColor"] == "#ffff00ff"

        # Define o padrao do projeto tambem.
        assert ctl.setDefaultCaptionStyle(dict(estilo)) is True
        assert suite.get_project(pid)["captionStyle"]["position"] == "top"

        # captionForTime dentro da janela devolve texto + estilo (cores QML).
        ativo = ctl.captionForTime(0.5)
        assert ativo["text"] == "Ola legenda"
        assert ativo["style"]["position"] == "top"
        # #FFFF00FF -> QML #AARRGGBB = alpha FF + FFFF00 (amarelo opaco).
        assert ativo["style"]["fontColorQml"] == "#ffffff00"
        # Fora da janela: vazio.
        assert ctl.captionForTime(5.0) == {}

        # ids de legenda.
        assert ctl.captionClipIds() == [texto["clipId"]]
    finally:
        from app.bootstrap import shutdown_suite

        shutdown_suite(suite)


def test_caption_style_controller_usa_faixa_caption(tmp_path):
    """Regressao: a legenda REAL nasce na faixa `caption` (item 122), nao em
    `text`. Estilo e previa (captionForTime) tem de alcancar essa faixa --
    filtrar so `text` deixava a legenda de fora (NO_CAPTION_TARGET / previa
    vazia no Program Monitor)."""
    suite, pid, ClipCreate = _suite_nova(tmp_path)
    try:
        revisao = int(suite.get_project(pid).get("revision") or 0)
        suite.add_clip(
            pid,
            ClipCreate(
                expectedRevision=revisao, track="caption", text="Legenda real",
                timelineStart=0.0, duration=1.0,
            ),
        )
        ctl = CaptionController(suite)
        ctl.setProjectId(pid)

        # Acha o clipe na faixa caption (nao em text).
        assert ctl.captionClipIds()

        estilo = {"fontSize": 0.07, "fontColor": "#00FF00FF", "position": "bottom"}
        assert ctl.setCaptionStyle([], estilo) is True
        proj = suite.get_project(pid)
        cap = next(c for c in proj["clips"] if c.get("track") == "caption")
        assert cap["captionStyle"]["fontColor"] == "#00ff00ff"

        # A previa le a legenda da faixa caption.
        ativo = ctl.captionForTime(0.5)
        assert ativo["text"] == "Legenda real"
        assert ativo["style"]["position"] == "bottom"
        assert ctl.captionForTime(5.0) == {}
    finally:
        from app.bootstrap import shutdown_suite

        shutdown_suite(suite)
