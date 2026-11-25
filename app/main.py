"""Ponto de entrada do Pemara Video Studio (Fase 0).

Uso (dev, sem FastAPI):

    python app/main.py --smoke          # nucleo ponta a ponta sem HTTP
    python app/main.py --check          # diagnostico de hardware/midia
    python app/main.py --api            # modo legado: sobe backend/server.py
    python app/main.py --api --port 8033

`--smoke` e o pre-checkpoint da secao 97 do plano: criar, listar, ler,
renomear e excluir projeto + ler capabilities, tudo via chamada direta
ao `PemaraEditorSuite` (Fase 2 / secao 89), sem localhost.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Funciona nos dois modos: `python app/main.py` (script) e `python -m app.main`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.paths import REPO_ROOT, describe


def _cmd_program_transcript_check(args: argparse.Namespace) -> int:
    """Verify a retained private project without repeating neural transcription."""
    import copy,hashlib,shutil,wave
    from app.bootstrap import create_suite,shutdown_suite
    if not args.data_dir:raise ValueError('Informe um --data-dir privado novo.')
    suite=create_suite(Path(args.data_dir))
    try:
        from editor_core.sequence_transcript import capture
        from editor_core.transcript_edit import edit_word,apply
        from copilot.task_groups import get_history
        source=Path(args.program_transcript_check).resolve(strict=True)
        project=json.loads((source/'project.json').read_text(encoding='utf-8'))
        pid=project['projectId'];target=suite.projects_root/pid
        if target.exists():raise ValueError('O perfil privado já contém este projeto.')
        shutil.copytree(source,target)
        ctx=capture(suite,pid);before=copy.deepcopy(ctx['transcript']);word=before['segments'][0]['words'][0]
        edit_word(suite,ctx,0,0,'Conferência',word['start'],word['end'])
        changed=copy.deepcopy(capture(suite,pid)['transcript']);assert changed['segments'][0]['words'][0]['text']=='Conferência'
        history=get_history(suite);history.undo(suite,pid);assert capture(suite,pid)['transcript']==before
        history.redo(suite,pid);assert capture(suite,pid)['transcript']==changed
        history.undo(suite,pid);assert capture(suite,pid)['transcript']==before
        clips=copy.deepcopy(suite.get_project(pid)['clips']);result=apply(suite,capture(suite,pid),0,'word')
        after=copy.deepcopy(suite.get_project(pid)['clips']);history.undo(suite,pid);assert suite.get_project(pid)['clips']==clips
        history.redo(suite,pid);assert suite.get_project(pid)['clips']==after
        job=suite._create_job(pid,'analysis','Diagnóstico: somente PCM do Programa, sem inferência')
        work=suite.runtime_root/job['jobId'];work.mkdir(parents=True);output=work/'program.wav'
        assert suite._prepare_caption_audio(job['jobId'],suite._load_project(pid),dict(source='project'),output)
        probe=suite._probe(output);assert probe['hasAudio']
        with wave.open(str(output),'rb') as pcm:
            assert pcm.getframerate()==16000 and pcm.getnchannels()==1 and pcm.getsampwidth()==2 and pcm.getnframes()>0
        suite._update_job(job['jobId'],status='completed',progress=100,result={'preparationOnly':True})
        print(json.dumps(dict(ok=True,projectId=pid,historyVerified=True,appliedWords=len(result['captionClipIds']),
            programPcm=str(output),programPcmSha256=hashlib.sha256(output.read_bytes()).hexdigest(),
            programPcmProbe=probe,neuralPerformed=False,noScreen=True,noMicrophone=True,noAudibleSound=True),ensure_ascii=True))
        return 0
    except Exception as exc:
        print(json.dumps(dict(ok=False,error=str(exc),details=getattr(exc,'details',None)),ensure_ascii=True));return 1
    finally:shutdown_suite(suite)


def _cmd_asr_check(args: argparse.Namespace) -> int:
    """One explicit local-file diagnostic, without UI, capture or playback."""
    import hashlib
    from app.bootstrap import create_suite,shutdown_suite
    if not args.data_dir:raise ValueError('Informe um --data-dir privado para verificar a transcrição.')
    source=Path(args.asr_check).resolve(strict=True)
    suite=create_suite(Path(args.data_dir))
    try:
        result=suite.transcribe_short_audio(source,language='pt',max_duration_seconds=30)
        with source.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
        print(json.dumps(dict(ok=True,**result,inputSha256=digest,noScreen=True,noMicrophone=True,
                              noAudibleSound=True,offline=True),ensure_ascii=True))
        return 0
    except Exception as exc:
        print(json.dumps(dict(ok=False,code=getattr(exc,'code','ASR_CHECK_FAILED'),error=str(exc),details=getattr(exc,'details',None)),ensure_ascii=True))
        return 1
    finally:shutdown_suite(suite)


def _cmd_voice_readiness(args: argparse.Namespace) -> int:
    """Probe only the configured runtime/device; no synthesis, UI or playback."""
    from app.bootstrap import create_suite,shutdown_suite
    if not args.data_dir:raise ValueError('Informe um --data-dir privado para a verificação de voz.')
    suite=create_suite(Path(args.data_dir))
    try:
        from editor_core.omnivoice_runtime import load_runtime
        runtime=load_runtime();device=suite._voice_device_status(runtime,wait=True)
        state=suite.voice_workspace_state()
        report=dict(ok=state['cloneReady'],engine='omnivoice',cloneReady=state['cloneReady'],
                    conversionReady=state['conversionReady'],conversionMessage=state['conversionMessage'],
                    message=state['cloneMessage'],device=device,cpuFallbackConfigured=bool(runtime.get('cpuFallback')),
                    generationPerformed=False,voiceQualityApproved=False,noScreen=True,noMicrophone=True,noAudibleSound=True)
        print(json.dumps(report,ensure_ascii=False));return 0 if report['ok'] else 1
    finally:shutdown_suite(suite)


def _cmd_smoke(args: argparse.Namespace) -> int:
    from app.bootstrap import create_suite, resolve_ffmpeg, resolve_ffprobe, shutdown_suite

    if args.data_dir:
        data_root = Path(args.data_dir).expanduser()
        data_root.mkdir(parents=True, exist_ok=True)
        tmp = None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="pvs-smoke-")
        data_root = Path(tmp.name) / "editor_suite"

    suite = create_suite(data_root)
    try:
        # Import tardio: tipos Pydantic vivem no backend.
        sys.path.insert(0, str(REPO_ROOT / "backend"))
        from editor_suite import ProjectCreate  # noqa: E402

        created = suite.create_project(ProjectCreate(name="PVS Smoke"))
        project_id = created["projectId"]
        listed = suite.list_projects(1, 20)
        fetched = suite.get_project(project_id)
        caps = suite.capabilities()
        editor_caps = caps.get("editor", {})

        report = {
            "ok": True,
            "mode": "direct-core-no-http",
            "ffmpeg": resolve_ffmpeg(),
            "ffprobe": resolve_ffprobe(),
            "paths": describe(),
            "projectId": project_id,
            "projectName": fetched.get("name"),
            "revision": fetched.get("revision"),
            "totalProjects": listed.get("pagination", {}).get("totalItems"),
            "editor": {
                "ffmpeg": editor_caps.get("ffmpeg"),
                "ffprobe": editor_caps.get("ffprobe"),
                "nvenc": editor_caps.get("nvenc"),
            },
        }
        # Rename exercita o fluxo de revisao (secao 31 do plano).
        try:
            if hasattr(suite, "patch_project"):
                from editor_suite import ProjectPatch  # noqa: E402

                patched = suite.patch_project(
                    project_id,
                    ProjectPatch(
                        name="PVS Smoke OK", expectedRevision=int(fetched.get("revision") or 0)
                    ),
                )
                report["renamed"] = patched.get("name") == "PVS Smoke OK"
                report["revisionAfterPatch"] = patched.get("revision")
        except Exception as exc:  # rename e opcional no smoke
            report["renamed"] = False
            report["renameError"] = str(exc)[:200]
        suite.delete_project(project_id)
        report["deleted"] = True
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:500]}, ensure_ascii=False))
        return 1
    finally:
        try:
            shutdown_suite(suite)
        except Exception:
            pass
        try:
            import logging as _logging

            _logging.shutdown()  # solta os handlers p/ tmp.cleanup() no Windows
        except Exception:
            pass
        if tmp is not None:
            tmp.cleanup()


def _cmd_check(args: argparse.Namespace) -> int:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
    import diagnostics  # noqa: E402

    result = diagnostics.scan(getattr(args, "ollama_url", "http://127.0.0.1:11434"))
    print(json.dumps({"paths": describe(), "scan": result}, ensure_ascii=False, indent=2)[:6000])
    return 0


def _cmd_checkpoint(args: argparse.Namespace) -> int:
    """Checkpoint da secao 97: importar -> timeline -> salvar -> fechar ->
    abrir -> exportar, tudo sem HTTP. Gera a midia com lavfi (sem fixtures)."""
    import shutil
    import time

    from app.bootstrap import create_suite, resolve_ffmpeg, shutdown_suite

    ffmpeg = resolve_ffmpeg()
    if not (shutil.which("ffmpeg") or Path(ffmpeg).is_file()):
        print(json.dumps({"ok": False, "error": "FFmpeg nao encontrado"}))
        return 1
    sys.path.insert(0, str(REPO_ROOT / "backend"))
    from editor_suite import ClipCreate, ProjectCreate, RenderCreate  # noqa: E402

    if args.data_dir:
        root = Path(args.data_dir).expanduser()
        root.mkdir(parents=True, exist_ok=True)
        tmp = None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="pvs-checkpoint-")
        root = Path(tmp.name)
    steps: dict = {}
    try:
        origin = root / "orig.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=2:size=320x240:rate=10",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=2",
                "-shortest",
                str(origin),
            ],
            check=True,
        )
        steps["fixture"] = True
        suite = create_suite(root / "editor_suite")
        created = suite.create_project(ProjectCreate(name="Checkpoint"))
        pid = created["projectId"]
        asset = suite.add_local_file(pid, origin)
        steps["import"] = asset["kind"]
        rev = suite.get_project(pid)["revision"]
        added = suite.add_clip(
            suite.get_project(pid)["projectId"],
            ClipCreate(expectedRevision=rev, track="video", assetId=asset["assetId"]),
        )
        steps["timeline"] = True
        clip_id = added["clips"][0]["clipId"]
        # Prova do caminho de trim no próprio EXE, sem entrada nativa.
        from PySide6.QtGui import QGuiApplication
        from desktop.controllers.timeline_controller import TimelineController
        qt_app = QGuiApplication.instance() or QGuiApplication([])
        trim = TimelineController(suite)
        trim.setProjectId(pid)
        trim.selectClip(clip_id)
        assert trim.enterTrimMonitor() == clip_id
        assert trim.trimMonitorInfo()["limitOutTime"] >= 2
        trim.setTrimEdge("end")
        trim.setDynamicTrim(True)
        trim.dynamicTrimTo(1.5)
        assert trim.endDynamicTrim()
        assert abs(suite.get_project(pid)["clips"][0]["sourceEnd"] - 1.5) < .04
        assert trim.undoLast()["ok"]
        assert trim.redoLast()["ok"]
        assert trim.undoLast()["ok"]
        trim.setDynamicTrim(False)
        trim.setJklTrim(True)
        assert trim.jklTrimStep(-1)
        trim.jklTrimStop()
        assert suite.get_project(pid)["clips"][0]["sourceEnd"] < 2
        assert trim.undoLast()["ok"]
        trim.exitTrimMonitor()
        trim.sourceFrames.shutdown()
        steps["trimMonitorDynamicJklUndoRedo"] = True
        # Manter o QApplication vivo até a prova de playback mais abaixo.
        assert qt_app is not None
        rev2 = suite.get_project(pid)["revision"]
        from editor_suite import ClipSplit  # noqa: E402

        suite.split_clip(pid, clip_id, ClipSplit(expectedRevision=rev2, atSeconds=1.0))
        steps["split"] = True
        moved = suite.get_project(pid)["clips"]
        from editor_suite import ClipPatch  # noqa: E402

        suite.patch_clip(
            pid, moved[0]["clipId"],
            ClipPatch(expectedRevision=suite.get_project(pid)["revision"], volume=0.5),
        )
        steps["volume"] = True
        shutdown_suite(suite)  # FECHAR
        reopened = create_suite(root / "editor_suite")  # ABRIR
        try:
            project = reopened.get_project(pid)
            steps["reopen"] = len(project.get("clips", []))
            if steps["reopen"] != 2:  # 1 clipe dividido em 2 persiste
                steps["reopenMismatch"] = True
                print(json.dumps({"ok": False, "steps": steps}, ensure_ascii=False, indent=2))
                return 1
            out_dir = root / "out"
            job = reopened.start_render(
                pid,
                RenderCreate(
                    expectedRevision=int(project.get("revision") or 0),
                    profile="quality",
                    encoder="cpu",
                    resolution="480p",
                    container="mp4",
                    outputDir=str(out_dir),
                ),
            )
            deadline = time.time() + 300
            final: dict = {}
            while time.time() < deadline:
                final = reopened.get_job(job["jobId"])
                if str(final.get("status")) in ("completed", "failed", "canceled", "interrupted"):
                    break
                time.sleep(2)
            steps["exportStatus"] = final.get("status")
            outputs = sorted(out_dir.glob("*.mp4")) if out_dir.is_dir() else []
            steps["outputs"] = [o.name for o in outputs]
            ok = final.get("status") == "completed" and bool(outputs)
            if ok:
                # TESTE 16: o MP4 exportado reproduz no player empacotado.
                playback_detail: dict = {}
                steps["played"] = _checkpoint_playback(outputs[0], playback_detail)
                if playback_detail:
                    steps["playbackDetail"] = playback_detail
                ok = bool(steps["played"])
            print(json.dumps({"ok": ok, "steps": steps}, ensure_ascii=False, indent=2))
            return 0 if ok else 1
        finally:
            shutdown_suite(reopened)
    except Exception as exc:
        print(json.dumps({"ok": False, "steps": steps, "error": str(exc)[:500]}))
        return 1
    finally:
        try:
            import logging as _logging

            _logging.shutdown()  # solta os handlers p/ tmp.cleanup() no Windows
        except Exception:
            pass
        if tmp is not None:
            import gc
            gc.collect()
            try:
                tmp.cleanup()
            except PermissionError:
                shutil.rmtree(tmp.name, ignore_errors=True)


def _checkpoint_playback(path, detail: dict | None = None) -> bool:
    """Reproduz o MP4 com o PlayerController empacotado (QtMultimedia)."""
    detail = detail if detail is not None else {}
    player = None
    app = None
    try:
        from PySide6.QtGui import QGuiApplication  # noqa: E402
        from PySide6.QtCore import QEventLoop, QTimer, QUrl  # noqa: E402

        from desktop.controllers.player_controller import PlayerController  # noqa: E402

        app = QGuiApplication.instance() or QGuiApplication([])
        player = PlayerController()
        player.setMuted(True)  # QA do decoder nunca reproduz áudio audível.
        done: dict = {}
        loop = QEventLoop()
        player.mediaLoaded.connect(lambda: (done.update(ok=True), loop.quit()))
        player.errorOccurred.connect(
            lambda message: (detail.update(error=str(message)[:300]), loop.quit())
        )
        if not player.playFile(str(path)):
            detail.setdefault("error", "playFile recusou o arquivo")
            return False

        def _load_timeout() -> None:
            detail.setdefault("error", "timeout esperando LoadedMedia")
            loop.quit()

        QTimer.singleShot(25000, _load_timeout)
        loop.exec()
        if not done.get("ok"):
            detail.setdefault("mediaStatus", str(player._player.mediaStatus()))
            return False
        # Seek real no bundle (gauntlet T7): posicao > 0 apos seek.
        #
        # ARMADILHA (corrigida): posicao NAO pode ser lida depois de uma
        # espera fixa. O clip do checkpoint tem 2 s; qualquer espera maior
        # deixa a midia terminar, e o QtMultimedia zera `position` no
        # EndOfMedia -> falso negativo. Alem disso, ler a posicao logo apos
        # o executar() do loop de eventos e uma corrida: o loop pode quitar
        # (positionChanged da chegada do seek, ou o timeout) antes de o
        # valor ser aplicado. Solucao: capturar a posicao no PROPRIO
        # callback, no instante em que ela muda para algo > 0.
        moved = {"ok": False}

        def _on_position() -> None:
            # `positionChanged` e uma Property NOTIFY sem argumentos: ler o
            # valor pelo getter, nao pela assinatura.
            if int(player.property("position") or 0) > 0:
                moved["ok"] = True
                loop2.quit()

        loop2 = QEventLoop()
        player.positionChanged.connect(_on_position)
        player.errorOccurred.connect(lambda _message: loop2.quit())
        player.seek(1000)
        QTimer.singleShot(8000, loop2.quit)  # rede de seguranca, nao espera fixa
        loop2.exec()
        try:
            player.positionChanged.disconnect(_on_position)
        except (RuntimeError, TypeError):
            pass
        position_ms = int(player.property("position") or 0)
        duration_ms = int(player.property("duration") or 0)
        media_status = str(player._player.mediaStatus())
        if not moved["ok"]:
            detail.setdefault("error", "seek nao avancou o playhead")
            detail["positionMs"] = position_ms
            detail["durationMs"] = duration_ms
            detail["mediaStatus"] = media_status
        return moved["ok"]
    except Exception as exc:
        detail.setdefault("error", f"{type(exc).__name__}: {exc}"[:300])
        return False
    finally:
        if player is not None:
            try:
                player.pause()
                player.stop()
                player._player.setSource(QUrl())
                player.deleteLater()
            except Exception:
                pass
        if app is not None:
            try:
                app.processEvents()
            except Exception:
                pass


def _cmd_content_check(args: argparse.Namespace) -> int:
    """Jornada de busca e abertura de resultado acima do limite de listagem.

    Sem tela e sem microfone: semeia um indice com mais de 500 cenas, procura
    uma cena que fica depois do limite de linhas listadas, confirma que o
    registro continua legivel (o defeito de 20/10 recusava esse resultado) e
    lista as cenas parecidas. Serve como prova do executavel empacotado.
    """
    import hashlib
    import tempfile

    from app.bootstrap import create_suite, shutdown_suite

    tmp = None
    if args.data_dir:
        root = Path(args.data_dir).expanduser()
        root.mkdir(parents=True, exist_ok=True)
    else:
        tmp = tempfile.TemporaryDirectory(prefix="pvs-content-")
        root = Path(tmp.name)
    steps: dict = {}
    suite = None
    try:
        suite = create_suite(root / "editor_suite")
        sys.path.insert(0, str(REPO_ROOT / "backend"))
        from editor_suite import ProjectCreate  # noqa: E402
        from editor_core.content_index import fingerprint, runtime  # noqa: E402

        try:
            modelo_local = runtime()["visionModel"]
        except Exception:
            modelo_local = ""

        created = suite.create_project(ProjectCreate(name="PVS Busca 500 cenas"))
        pid = created["projectId"]
        pasta = suite._project_dir(pid)
        (pasta / "media").mkdir(parents=True, exist_ok=True)
        (pasta / "media" / "fonte.mp4").write_bytes(b"0" * 64)
        project = suite.get_project(pid)
        asset = {
            "assetId": "a" * 32, "name": "fonte.mp4", "kind": "video",
            "relativePath": "media/fonte.mp4", "duration": 600.0, "hasAudio": True,
        }
        project["assets"] = [asset]
        (pasta / "project.json").write_text(json.dumps(project), encoding="utf-8")

        rows = []
        for numero in range(600):
            rows.append({
                "id": f"{numero:024x}", "kind": "scene", "start": float(numero),
                "end": float(numero + 1),
                "text": f"cena {numero} descricao propria zebra{numero}",
                "feature": [numero / 1000, 0.5, 0.25], "hash": f"{numero % 2:064b}",
            })
        # Uma descricao de verdade, para a prova da parafrase: a consulta nao
        # casa literalmente e so aparece quando a busca semantica esta ligada.
        rows[10] = {
            "id": rows[10]["id"], "kind": "scene", "start": 10.0, "end": 11.0,
            "text": "Um apresentador fala diretamente para a camera em um estudio, com microfone de mesa",
            "feature": [0.1, 0.5, 0.25], "hash": rows[10]["hash"],
        }
        indice = {
            "key": {"source": fingerprint(*suite.asset_path(pid, asset["assetId"])),
                    "settings": {"audioStream": 0, "visionModel": modelo_local}, "schema": 1},
            "assetId": asset["assetId"], "complete": True, "rows": rows,
            "completedChunks": 1, "centroids": [],
        }
        suite._index_path(pid, asset["assetId"]).write_text(json.dumps(indice), encoding="utf-8")
        steps["indexedScenes"] = len(rows)

        busca = suite.content_search(pid, "zebra590", "scene")
        steps["found"] = len(busca)
        steps["foundStart"] = busca[0]["start"] if busca else None
        if not busca:
            raise RuntimeError("a cena depois do limite de listagem nao foi encontrada")
        achado = suite.content_row(pid, asset["assetId"], busca[0]["id"])
        steps["readable"] = achado is not None
        if achado is None:
            raise RuntimeError("o resultado valido foi recusado pela verificacao")
        parecidas = suite.similar_content(pid, asset["assetId"], 590.0)
        steps["similar"] = len(parecidas)
        steps["similarBeyondLimit"] = any(row["start"] > 500 for row in parecidas)
        if not parecidas or not steps["similarBeyondLimit"]:
            raise RuntimeError("a busca de cenas parecidas ignorou o indice inteiro")

        # O mesmo caminho do painel: controlador, busca e abertura do trecho.
        from PySide6.QtCore import QObject, Signal, QCoreApplication, QTimer  # noqa: E402
        qt_app = QCoreApplication.instance() or QCoreApplication([])
        from desktop.controllers.content_search_controller import ContentSearchController  # noqa: E402

        class _Midia(QObject):
            projectChanged = Signal()

            def __init__(self, suite, pid):
                super().__init__()
                self._suite = suite
                self._project_id = pid

        abertos: list = []
        ctl = ContentSearchController(_Midia(suite, pid))
        ctl.openRequested.connect(lambda row: abertos.append(row))
        steps["controllerSearch"] = ctl.search("zebra590", "scene")
        steps["controllerResults"] = len(ctl.results)
        steps["controllerOpened"] = ctl.openResult(0)
        steps["controllerMessage"] = ctl.message
        steps["openedRows"] = len(abertos)
        steps["openedStart"] = abertos[0]["start"] if abertos else None
        if not abertos or abs(float(abertos[0]["start"]) - 590.0) > 0.001:
            raise RuntimeError("a abertura do resultado nao chegou ao trecho correto")

        # A prova semantica: a consulta nao casa literalmente com a
        # descricao e so aparece quando a busca semantica esta ligada. Sem
        # modelo local no ar, o passo e pulado e dito no relatorio.
        import urllib.request

        steps["semanticSkipped"] = True
        steps["semanticFound"] = 0
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5):
                modelo_disponivel = True
        except Exception:
            modelo_disponivel = False
        if modelo_disponivel:
            import time
            ticks = []
            heartbeat = QTimer()
            heartbeat.setInterval(10)
            heartbeat.timeout.connect(lambda: ticks.append(1))
            heartbeat.start()
            begin = time.monotonic()
            ctl.searchSemantic("quem apresenta diante da camera", "scene", True)
            steps["semanticDispatchSeconds"] = time.monotonic() - begin
            if not ctl.searching:
                raise RuntimeError("a consulta semantica nao iniciou em segundo plano")
            deadline = begin + 60
            while ctl.searching and time.monotonic() < deadline:
                qt_app.processEvents()
                time.sleep(.01)
            heartbeat.stop()
            steps["semanticHeartbeatTicks"] = len(ticks)
            if ctl.searching or not ticks:
                ctl.cancelSearch()
                raise RuntimeError("a consulta nao terminou ou o loop Qt nao respondeu")
            semantica = ctl.results
            steps["semanticSkipped"] = False
            steps["semanticFound"] = len(semantica)
            if not semantica and getattr(suite, "_semantic_error", ""):
                steps["semanticSkipped"] = True
                steps["semanticUnavailable"] = suite._semantic_error
            else:
                if not semantica or semantica[0].get("match") != "semantica":
                    raise RuntimeError("a parafrase nao encontrou a descricao da cena")
                if not str(semantica[0].get("text", "")).startswith("Um apresentador"):
                    raise RuntimeError("a parafrase trouxe o registro errado")
                steps["semanticStart"] = semantica[0]["start"]

        report = {
            "ok": True, "mode": "content-search-beyond-listing-limit",
            "indexedScenes": steps["indexedScenes"], "found": steps["found"],
            "foundStart": steps["foundStart"], "readable": steps["readable"],
            "similar": steps["similar"], "similarBeyondLimit": steps["similarBeyondLimit"],
            "controllerOpened": steps["controllerOpened"], "openedStart": steps["openedStart"],
            "semanticSkipped": steps["semanticSkipped"], "semanticFound": steps["semanticFound"],
            "semanticStart": steps.get("semanticStart"),
            "semanticUnavailable": steps.get("semanticUnavailable"),
            "semanticDispatchSeconds": steps.get("semanticDispatchSeconds"),
            "semanticHeartbeatTicks": steps.get("semanticHeartbeatTicks"),
            "physical_ui_approved": False, "microphone_opened": False,
            "source_sha256": hashlib.sha256((pasta / "media" / "fonte.mp4").read_bytes()).hexdigest(),
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:500], "steps": steps}, ensure_ascii=False))
        return 1
    finally:
        if suite is not None:
            try:
                shutdown_suite(suite)
            except Exception:
                pass
        try:
            import logging as _logging

            _logging.shutdown()  # solta os handlers antes de apagar a pasta
        except Exception:
            pass
        if tmp is not None:
            try:
                tmp.cleanup()
            except Exception:
                pass


def _cmd_api(args: argparse.Namespace) -> int:
    """Modo legado/opcional (secao 16): server.py como API/MCP, nunca obrigatorio."""
    env = dict(os.environ)
    if args.data_dir:
        # Legado server.py: PEMARA_EDITOR_DATA = pasta editor_suite/.
        env["PEMARA_EDITOR_DATA"] = str(Path(args.data_dir).expanduser())
    cmd = [sys.executable, str(REPO_ROOT / "backend" / "server.py"), "--port", str(args.port)]
    if args.no_browser:
        cmd.append("--no-browser")
    print(f"[pvs] API opcional: {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd, env=env)


def _cmd_desktop(args: argparse.Namespace) -> int:
    """Janela Qt nativa (Fase 1, secao 88): sem FastAPI, sem navegador."""
    try:
        from desktop.window import run_desktop
    except ImportError as exc:
        print(
            "PySide6 nao instalado. Rode: "
            ".venv\\Scripts\\pip install -r packaging/requirements-desktop.txt"
            f" ({exc})"
        )
        return 3
    data_root = Path(args.data_dir).expanduser() if args.data_dir else None
    return run_desktop(data_root)



def _cmd_reframe_check(args):
    """Ensaio local do enquadramento no EXE: sem janela/entrada/saída de áudio."""
    import os
    import time
    import numpy as np
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    from app.bootstrap import create_suite, shutdown_suite, resolve_ffmpeg, resolve_ffprobe
    sys.path.insert(0, str(REPO_ROOT / "backend"))
    from editor_suite import ProjectCreate, ClipCreate, RenderCreate, PreviewCreate
    from desktop.controllers.timeline_controller import TimelineController
    app = QGuiApplication.instance() or QGuiApplication([])
    root = Path(args.data_dir).resolve() if args.data_dir else Path(tempfile.mkdtemp(prefix="pvs-reframe-"))
    root.mkdir(parents=True, exist_ok=True)
    suite = None
    ctl = None
    def until(predicate, seconds=60):
        deadline = time.monotonic() + seconds
        while not predicate() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.02)
        if not predicate():raise RuntimeError("Timeout da jornada Auto Reframe.")
    try:
        ff,probe=resolve_ffmpeg(),resolve_ffprobe()
        rng=np.random.default_rng(42)
        texture=np.repeat(rng.integers(30,256,(40,40,1),dtype=np.uint8),3,axis=2)
        images=[]
        for n in range(20):
            image=np.zeros((180,320,3),dtype=np.uint8);x=40+round(n*7)
            image[70:110,x:x+40]=texture;images.append(image)
        source=root/'moving.mkv'
        subprocess.run([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','320x180','-r','10',
            '-i','pipe:0','-c:v','ffv1',str(source)],input=np.stack(images).tobytes(),capture_output=True,check=True,timeout=30)
        suite=create_suite(root/'editor_suite')
        pid=suite.create_project(ProjectCreate(name="Auto Reframe EXE",width=320,height=240,fps=10))['projectId']
        asset=suite.add_local_file(pid,source)
        project=suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],track='video',assetId=asset['assetId']))
        cid=project['clips'][0]['clipId'];ctl=TimelineController(suite);ctl.setProjectId(pid);ctl.selectClip(cid)
        auto=ctl.autoReframe
        assert auto.start(.125,70/180,.125,40/180,'9:16')
        until(lambda:not auto.busy)
        assert auto.ready,auto.message
        points=[dict(p) for p in auto.points]
        assert points[-1]['x']-points[0]['x']>.3
        assert auto.editPoint(0,points[0]['x']+.005,points[0]['y'])
        assert auto.apply(),auto.message
        assert ctl.undoLast()['ok'] and not suite.get_project(pid)['clips'][0].get('autoReframe')
        assert ctl.redoLast()['ok'] and suite.get_project(pid)['clips'][0]['autoReframe']
        project=suite.get_project(pid)
        assert project['settings']['width']*16==project['settings']['height']*9
        def job_result(job):
            until(lambda:suite.get_job(job['jobId'])['status'] in ('completed','failed','canceled','interrupted'))
            result=suite.get_job(job['jobId'])
            assert result['status']=='completed',result
            return result
        job_result(suite.start_render(pid,RenderCreate(expectedRevision=project['revision'],profile='quality',encoder='cpu',outputDir=str(root/'out'))))
        preview=job_result(suite.start_preview(pid,PreviewCreate(expectedRevision=suite.get_project(pid)['revision'],resolutionDivisor=1)))['result']['preview']
        paths=[next((root/'out').glob('*.mp4')),suite._preview_dir(pid)/preview['filename']]
        centers=[]
        for path in paths:
            info=json.loads(subprocess.run([probe,'-v','error','-show_streams','-of','json',str(path)],capture_output=True,check=True,timeout=30).stdout)
            v=next(x for x in info['streams'] if x['codec_type']=='video');w,h=v['width'],v['height']
            frames=np.frombuffer(subprocess.run([ff,'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','pipe:1'],capture_output=True,check=True,timeout=30).stdout,dtype=np.uint8).reshape(-1,h,w,3)
            values=[]
            for frame in frames:
                yy,xx=np.nonzero(frame.mean(axis=2)>25)
                assert len(xx)>100
                values.append(float(xx.mean()/w))
            assert max(abs(x-.5) for x in values)<.17,values
            centers.append(values)
        assert len(centers[0])==len(centers[1])
        assert np.max(np.abs(np.array(centers[0])-np.array(centers[1])))<.03
        print(json.dumps({'ok':True,'mode':'auto-reframe','points':len(points),'targetMotion':points[-1]['x']-points[0]['x'],
            'frames':len(centers[0]),'previewExportAgree':True,'manualEditUndoRedo':True,
            'screenUsed':False,'microphoneUsed':False,'audioPlayed':False},indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({'ok':False,'mode':'auto-reframe','error':str(exc)[:1000]}))
        return 1
    finally:
        if ctl is not None:ctl.autoReframe.cancel();ctl.sourceFrames.shutdown()
        if suite is not None:shutdown_suite(suite)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pvs", description="Pemara Video Studio (bootstrap Fase 0)"
    )
    parser.add_argument(
        "--data-dir",
        default="",
        help="Raiz editor_suite/ (default: temp no smoke, paths.py no resto)",
    )
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    # FASE 1: `python app/main.py` puro abre a janela (nenhuma flag = desktop).
    sub = parser.add_mutually_exclusive_group(required=False)
    sub.add_argument(
        "--smoke", action="store_true", help="Cria/lista/le/renomeia/exclui projeto sem HTTP"
    )
    sub.add_argument(
        "--check", action="store_true", help="Diagnostico de hardware/midia (diagnostics.scan)"
    )
    sub.add_argument("--api", action="store_true", help="Sobe backend/server.py como API opcional")
    sub.add_argument("--desktop", action="store_true", help="Abre a janela Qt nativa (Fase 1)")
    sub.add_argument(
        "--checkpoint",
        action="store_true",
        help="Secao 97: importar->timeline->salvar->reabrir->exportar sem HTTP",
    )
    sub.add_argument(
        "--content-check",
        action="store_true",
        help="Busca e abertura de resultado acima do limite de listagem, sem HTTP",
    )
    sub.add_argument("--reframe-check", action="store_true", help="Alvo móvel, aplicação, undo/redo e prévia/exportação offscreen")
    sub.add_argument("--workspace-check", action="store_true", help="Painéis vivos, layouts e exportação em perfil privado offscreen")
    sub.add_argument("--volume-check", action="store_true", help="Curva de áudio, histórico e exportação real offscreen em perfil privado")
    sub.add_argument("--program-splice-check", metavar="PROJECT_DIR", help="Jornada privada de corte no Programa e fontes independentes, sem inferência")
    sub.add_argument("--program-transcript-check", metavar="PROJECT_DIR", help="Confere revisão/histórico/PCM em cópia privada de projeto retido, sem inferência")
    sub.add_argument("--asr-check", metavar="WAV", help="Transcreve até30s de arquivo local em perfil privado, sem reprodução")
    sub.add_argument("--voice-readiness", action="store_true", help="Verifica motor/dispositivo de voz em perfil privado, sem gerar ou tocar áudio")
    sub.add_argument("--media-relink-check", action="store_true", help="Religação/mídia movida em perfil privado offscreen")
    sub.add_argument("--asset-placement-check", action="store_true", help="Inserção, destino e imagem em perfil privado offscreen")
    sub.add_argument("--history-selection-check", action="store_true", help="Histórico/seleção e imagem restaurada em perfil privado offscreen")
    sub.add_argument("--selection-edit-check", action="store_true", help="Seleção/grupos/cópias e composição em perfil privado offscreen")
    sub.add_argument("--cut-workflow-check", action="store_true", help="Cortes/A-V/travas e composição em perfil privado offscreen")
    sub.add_argument("--audio-cache-upgrade-check", action="store_true", help="Migração de cache de DSP em perfil privado")
    sub.add_argument("--sequence-duplicate-check", action="store_true", help="Cópia de sequência com estado local em perfil privado silencioso")
    sub.add_argument("--cache-delivery-check", action="store_true", help="Cache de interpolação e exportação em perfil privado silencioso")
    sub.add_argument("--region-preview-check", action="store_true", help="Prévia In/Out em perfil privado silencioso")
    sub.add_argument("--mask-anchor-check", action="store_true", help="Rastreamento ancorado e alfa interpolado em perfil privado")
    sub.add_argument("--mask-tracking-check", action="store_true", help="Máscara rastreada com mídia real em perfil privado")
    sub.add_argument("--pixel-viewport-check", action="store_true", help="Geometria de pixels do Programa em perfil privado offscreen")
    sub.add_argument("--timeline-hand-check", action="store_true", help="Navegação Mão por eventos Qt offscreen em perfil privado")
    sub.add_argument("--mesh-warp-check", action="store_true", help="Malha Warp com referência independente em perfil privado silencioso")
    sub.add_argument("--rolling-shutter-check", action="store_true", help="Leitura linear do sensor em perfil privado silencioso")
    sub.add_argument("--motion-check", action="store_true", help="Movimento CPU/estabilização em perfil privado silencioso")
    sub.add_argument("--frame-animation-check", action="store_true", help="Curvas visuais por quadro em perfil privado silencioso")
    sub.add_argument("--frame-animation-reopen-check", action="store_true", help="Reabertura de animação visual")
    sub.add_argument("--visual-composition-check", action="store_true", help="Máscara/chroma/matte/transform em perfil privado")
    sub.add_argument("--visual-composition-reopen-check", action="store_true", help="Reabertura de composição visual")
    sub.add_argument("--audio-envelope-check", action="store_true", help="Curvas/fades por amostra em perfil privado silenciado")
    sub.add_argument("--audio-envelope-reopen-check", action="store_true", help="Reabertura de curvas/fades")
    sub.add_argument("--audio-mixer-check", action="store_true", help="Mesa e buses em perfil privado silenciado")
    sub.add_argument("--audio-mixer-reopen-check", action="store_true", help="Reabertura da mesa e aba persistida")
    sub.add_argument("--program-meter-check", action="store_true", help="PCM do Programa em perfil privado silenciado")
    sub.add_argument("--audio-stack-check", action="store_true", help="Pilha e presets de áudio em perfil privado")
    sub.add_argument("--audio-stack-reopen-check", action="store_true", help="Reabertura de pilha e presets de áudio")
    sub.add_argument("--effects-workflow-check", action="store_true", help="Efeitos e presets em perfil privado")
    sub.add_argument("--effects-reopen-check", action="store_true", help="Reabertura persistente de efeitos e presets")
    sub.add_argument("--decoder-scope-check", action="store_true", help="Decode, codecs e atribuição em perfil privado")
    sub.add_argument("--preview-quality-check", action="store_true", help="Qualidade, resolução, pausa e cache em perfil privado")
    sub.add_argument("--onboarding-support-check", action="store_true", help="Primeiro uso, projetos e diagnóstico em perfil privado")
    sub.add_argument("--composition-copy-check", action="store_true", help="Cópias de composição e referência independente em perfil privado")
    sub.add_argument("--temporal-curves-check", action="store_true", help="Curvas/tempo composto e referência FFmpeg em perfil privado offscreen")
    sub.add_argument("--media-tasks-check", action="store_true", help="Cancelamento e recuperação de prévias/proxies em perfil privado")
    sub.add_argument("--media-import-check", action="store_true", help="Importação/contexto/metadados em perfil privado offscreen")
    sub.add_argument("--project-open-check", action="store_true", help="Abertura legada e recuperação em perfil privado offscreen")
    sub.add_argument("--multicam-live-check", action="store_true", help="Tomada multicam e rascunho em perfil privado offscreen")
    sub.add_argument("--multicam-edit-check", action="store_true", help="Cortes, offsets e áudio mestre em perfil privado offscreen")
    sub.add_argument("--multicam-check", action="store_true", help="Monitor Multicam sincronizado em perfil privado offscreen")
    sub.add_argument("--source-transport-check", action="store_true", help="Transporte do Fonte e montagem real em perfil privado offscreen")
    sub.add_argument("--control-check", action="store_true", help="Foco de parâmetros, botões e ganho real em perfil privado offscreen")
    sub.add_argument("--menu-check", action="store_true", help="Menu de comandos, histórico e mídia em perfil privado offscreen")
    sub.add_argument("--frame-check", action="store_true", help="Passos por quadro com PTS no sink, em perfil privado offscreen")
    sub.add_argument("--sync-scope-check", action="store_true", help="Sync Lock e membros A/V em perfil privado offscreen")
    sub.add_argument("--transport-check", action="store_true", help="Transporte J/K/L composto, frames e relógio em perfil privado offscreen")
    sub.add_argument("--install-release", metavar="MANIFEST", help="Instalar/reparar pacote verificado sem alterar dados do usuário")
    sub.add_argument("--rollback-release", metavar="RECEIPT", help="Restaurar arquivos anteriores pelo recibo de instalação")
    parser.add_argument("--install-dir", help="Pasta de instalação para --install-release")
    sub.add_argument("--workspace-reopen-check", action="store_true", help="Reabrir somente o perfil privado criado pela jornada de painéis")
    parser.add_argument("--port", type=int, default=8033)
    parser.add_argument("--no-browser", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.smoke:
        return _cmd_smoke(args)
    if args.program_splice_check:
        from desktop.program_splice_check import run
        return run(args.data_dir,args.program_splice_check)
    if args.program_transcript_check:
        return _cmd_program_transcript_check(args)
    if args.asr_check:
        return _cmd_asr_check(args)
    if args.voice_readiness:
        return _cmd_voice_readiness(args)
    if args.check:
        return _cmd_check(args)
    if args.api:
        return _cmd_api(args)
    if args.checkpoint:
        return _cmd_checkpoint(args)
    if args.content_check:
        return _cmd_content_check(args)
    if args.reframe_check:
        return _cmd_reframe_check(args)
    if args.install_release or args.rollback_release:
        try:
            from app.release_manager import install_release, rollback_release
            if args.install_release:
                if not args.install_dir:
                    raise ValueError("Informe --install-dir para instalar o pacote.")
                installed = install_release(args.install_release, args.install_dir)
            else:
                installed = rollback_release(args.rollback_release)
            print(json.dumps({"ok": True, **installed}, ensure_ascii=True))
            return 0
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=True))
            return 1
    if args.volume_check:
        from desktop.volume_check import run
        return run(args.data_dir)
    if args.audio_cache_upgrade_check:
        from desktop.audio_stack_check import upgrade
        return upgrade(args.data_dir)
    if args.sequence_duplicate_check:
        from desktop.sequence_duplicate_check import run
        return run(args.data_dir)
    if args.cache_delivery_check:
        from desktop.cache_delivery_check import run
        return run(args.data_dir)
    if args.region_preview_check:
        from desktop.region_preview_check import run
        return run(args.data_dir)
    if args.mask_anchor_check:
        from desktop.mask_anchor_check import run
        return run(args)

    if args.mask_tracking_check:
        from desktop.mask_tracking_check import run
        return run(args)

    if args.pixel_viewport_check:
        from desktop.pixel_viewport_check import run
        return run(args)

    if args.timeline_hand_check:
        from desktop.timeline_hand_check import run
        return run(args)
    if args.mesh_warp_check:
        from desktop.mesh_warp_check import run
        return run(args)
    if args.rolling_shutter_check:
        from desktop.rolling_shutter_check import run
        return run(args)
    if args.motion_check:
        from desktop.motion_check import run
        return run(args)
    if args.frame_animation_check or args.frame_animation_reopen_check:
        from desktop.frame_animation_check import run
        return run(args.data_dir,args.frame_animation_reopen_check)
    if args.visual_composition_check or args.visual_composition_reopen_check:
        from desktop.visual_composition_check import run
        return run(args.data_dir,args.visual_composition_reopen_check)
    if args.audio_envelope_check or args.audio_envelope_reopen_check:
        from desktop.audio_envelope_check import run
        return run(args.data_dir,args.audio_envelope_reopen_check)
    if args.audio_mixer_check or args.audio_mixer_reopen_check:
        from desktop.audio_mixer_check import run
        return run(args.data_dir,args.audio_mixer_reopen_check)
    if args.program_meter_check:
        from desktop.program_meter_check import run
        return run(args.data_dir)
    if args.audio_stack_check:
        from desktop.audio_stack_check import run
        return run(args.data_dir)
    if args.audio_stack_reopen_check:
        from desktop.audio_stack_check import reopen
        return reopen(args.data_dir)
    if args.effects_workflow_check:
        from desktop.effects_workflow_check import run
        return run(args.data_dir)
    if args.effects_reopen_check:
        from desktop.effects_workflow_check import reopen
        return reopen(args.data_dir)
    if args.decoder_scope_check:
        from desktop.decoder_scope_check import run
        return run(args.data_dir)
    if args.preview_quality_check:
        from desktop.preview_quality_check import run
        return run(args.data_dir)
    if args.onboarding_support_check:
        from desktop.onboarding_support_check import run
        return run(args.data_dir)
    if args.composition_copy_check:
        from desktop.composition_copy_check import run
        return run(args.data_dir)
    if args.temporal_curves_check:
        from desktop.temporal_curves_check import run
        return run(args.data_dir)
    if args.cut_workflow_check:
        from desktop.cut_workflow_check import run
        return run(args.data_dir)
    if args.selection_edit_check:
        from desktop.selection_edit_check import run
        return run(args.data_dir)
    if args.history_selection_check:
        from desktop.history_selection_check import run
        return run(args.data_dir)
    if args.asset_placement_check:
        from desktop.asset_placement_check import run
        return run(args.data_dir)
    if args.media_relink_check:
        from desktop.media_relink_check import run
        return run(args.data_dir)
    if args.media_tasks_check:
        from desktop.media_tasks_check import run
        return run(args.data_dir)
    if args.media_import_check:
        from desktop.media_import_check import run
        return run(args.data_dir)
    if args.project_open_check:
        from desktop.project_open_check import run
        return run(args.data_dir)
    if args.multicam_live_check:
        from desktop.multicam_live_check import run
        return run(args.data_dir)
    if args.multicam_edit_check:
        from desktop.multicam_edit_check import run
        return run(args.data_dir)
    if args.multicam_check:
        from desktop.multicam_check import run
        return run(args.data_dir)
    if args.source_transport_check:
        from desktop.source_transport_check import run
        return run(args.data_dir)
    if args.control_check:
        from desktop.control_check import run
        return run(args.data_dir)

    if args.menu_check:
        from desktop.menu_check import run
        return run(args.data_dir)

    if args.frame_check:
        from desktop.frame_check import run
        return run(args.data_dir)

    if args.sync_scope_check:
        from desktop.sync_scope_check import run
        return run(args.data_dir)

    if args.transport_check:
        from desktop.transport_check import run
        return run(args.data_dir)
    if args.workspace_check or args.workspace_reopen_check:
        from desktop.workspace_check import run
        return run(args.data_dir,reopen=args.workspace_reopen_check)
    return _cmd_desktop(args)  # default FASE 1: sem flag = janela desktop


if __name__ == "__main__":
    raise SystemExit(main())
