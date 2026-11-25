"""Empacota uma release do editor: congelar, build, conferir, jornada e instalar.

Fases (uma por vez, cada uma com recibo proprio em
``artifacts/release_<data>/package-<fase>.json``):

    python tools/empacotar_release.py 2026-10-20 prepare
    python tools/empacotar_release.py 2026-10-20 build
    python tools/empacotar_release.py 2026-10-20 bundle
    python tools/empacotar_release.py 2026-10-20 journey
    python tools/empacotar_release.py 2026-10-20 install

Regras que a ferramenta garante:

* a arvore congelada e a unica coisa empacotada; os hashes sao conferidos
  antes e depois de cada fase;
* a confericao do bundle compara o codigo de cada modulo empacotado com o
  da arvore (igualdade de CodeType) e os QML byte a byte, entao o
  executavel instalado nao pode divergir das fontes registradas;
* a jornada roda o proprio executavel (--smoke, --checkpoint e
  --content-check) em perfil privado, sem tela e sem microfone;
* a instalacao guarda copia do executavel e das configuracoes anteriores
  antes de sobrescrever e confere o hash depois.

Nao apaga recibo anterior: cada fase recusa rodar duas vezes no mesmo
lote e cada rodada grava em pasta propria.
"""
from __future__ import annotations

import ctypes
from contextlib import nullcontext
from datetime import datetime, timezone, timedelta
import hashlib
import json
import marshal
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import CodeType

ROOT = Path(__file__).resolve().parents[1]
FASES = ("prepare", "build", "bundle", "journey", "install")
PASTAS = ("app", "backend", "copilot", "desktop", "engines", "packaging", "tests")
CONFIGURACOES = ("omnivoice_runtime.json", "ofm_runtime.json",
                 "voice_conversion_runtime.json", "content_index_runtime.json")
# Modulos que a correcao de 20/10 tocou: precisam estar no bundle final.
CORRIGIDOS = (
    "backend.editor_core.content_index",
    "backend.desktop.controllers.content_search_controller",
    "backend.app.main",
)


def sha(path) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def norm(code) -> CodeType:
    assert isinstance(code, CodeType)
    return code.replace(
        co_filename="<source>",
        co_consts=tuple(norm(c) if isinstance(c, CodeType) else c for c in code.co_consts),
    )


def bounded(comando, cwd, ambiente, log, stderr=None, limite=1800):
    """Executa sem janela e sem console, com limite de tempo e arvore propria."""
    restantes = limite - (time.monotonic() - started)
    assert restantes > 30, "sem tempo para a fase"
    with (BASE / log).open("w", encoding="utf-8") as saida:
        erros = (BASE / stderr).open("w", encoding="utf-8") if stderr else nullcontext(subprocess.STDOUT)
        with erros as erro:
            anterior = ctypes.windll.kernel32.SetErrorMode(3)
            try:
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = 0
                processo = subprocess.Popen(
                    comando, cwd=cwd, env=ambiente, stdout=saida, stderr=erro,
                    startupinfo=startup,
                    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
                )
            finally:
                ctypes.windll.kernel32.SetErrorMode(anterior)
            try:
                return processo.wait(timeout=restantes)
            except BaseException:
                if processo.poll() is None:
                    subprocess.run(["taskkill", "/PID", str(processo.pid), "/T", "/F"],
                                   capture_output=True, timeout=30)
                processo.wait(timeout=30)
                raise


def main() -> int:
    global BASE, TREE, estado, started
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    data, fase = sys.argv[1], sys.argv[2]
    rotulo = sys.argv[3] if len(sys.argv) > 3 else ""
    if fase not in FASES:
        print(f"fase invalida: {fase} (use uma de {', '.join(FASES)})")
        return 2
    BASE = ROOT / "artifacts" / f"release_{rotulo or data.replace('-', '')}"
    TREE = BASE / "source"
    CANDIDATO = BASE / "dist" / "PemaraVideoStudio.exe"
    recibo = BASE / f"package-{fase}.json"
    if recibo.exists():
        # Um recibo que passou nao e reaproveitado; um recibo que falhou e
        # preservado com outro nome para nao perder a evidencia.
        anterior = json.loads(recibo.read_text(encoding="utf-8"))
        if anterior.get("status") == "passed":
            print(f"a fase {fase} ja tem recibo aprovado em {recibo}; preserve e use outra data")
            return 1
        sufixo = 1
        antigo = BASE / f"package-{fase}-falhou-{sufixo}.json"
        while antigo.exists():
            sufixo += 1
            antigo = BASE / f"package-{fase}-falhou-{sufixo}.json"
        recibo.rename(antigo)
        print(f"recibo anterior preservado em {antigo.name}")
    BASE.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=-3)))
    estado = {
        "status": "running", "phase": fase, "date": data,
        "started_local": agora.isoformat(), "base": str(BASE),
        "candidate": str(CANDIDATO), "full_suite": "not_run",
        "physical_ui_approved": False, "microphone_opened": False,
    }
    congelado_path = BASE / "frozen.json"
    started = time.monotonic()
    ambiente = os.environ.copy()
    for chave in ("PYTHONPATH", "PYTEST_ADDOPTS", "PVS_DATA_DIR", "PVS_OMNIVOICE_CONFIG",
                  "TYPESAFE_API_KEY", "JEV_API_KEY"):
        ambiente.pop(chave, None)
    ambiente["QT_QUICK_CONTROLS_STYLE"] = "Fusion"

    def salvar():
        recibo.write_text(json.dumps(estado, indent=2, ensure_ascii=False), encoding="utf-8")

    def conferir_arvore():
        congelado = json.loads(congelado_path.read_text(encoding="utf-8"))
        for nome, digest in congelado["source_sha256"].items():
            assert sha(TREE / nome) == digest, f"fonte alterada depois do congelamento: {nome}"
        return congelado

    try:
        if fase == "prepare":
            if TREE.exists():
                shutil.rmtree(TREE)
            arquivos = []
            for pasta in PASTAS:
                origem = ROOT / pasta
                destino = TREE / pasta
                destino.mkdir(parents=True, exist_ok=True)
                for caminho in origem.rglob("*"):
                    if not caminho.is_file() or "__pycache__" in caminho.parts:
                        continue
                    if caminho.suffix not in (".py", ".qml", ".js", ".mjs", ".txt", ".toml", ".spec") \
                            and caminho.name != "qmldir":
                        continue
                    alvo = destino / caminho.relative_to(origem)
                    alvo.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(caminho, alvo)
                    arquivos.append(alvo.relative_to(TREE).as_posix())
            for nome in CONFIGURACOES:
                origem = ROOT / nome
                if origem.is_file():
                    shutil.copy2(origem, TREE / nome)
                    arquivos.append(nome)
            hashes = {nome: sha(TREE / nome) for nome in sorted(arquivos)}
            python = [nome for nome in hashes if nome.endswith(".py")]
            for nome in python:
                compile((TREE / nome).read_bytes(), nome, "exec", dont_inherit=True)
            lint = subprocess.run([sys.executable, "-m", "ruff", "check", *python],
                                  capture_output=True, timeout=300)
            (BASE / "ruff.log").write_bytes(lint.stdout + lint.stderr)
            assert lint.returncode == 0, lint.stdout.decode(errors="replace")[-2000:]
            estado["source_sha256"] = hashes
            estado["files"] = len(hashes)
            estado["python_files"] = len(python)
            congelado = {
                "recorded_utc": datetime.now(timezone.utc).isoformat(),
                "status": "frozen_for_release", "date": data,
                "source_sha256": hashes, "python_compiled": len(python),
                "ruff_passed": True,
                "proof_scope": ("Fontes congeladas e conferidas por hash; bundle comparado por "
                                "igualdade de codigo e jornada curta no proprio executavel. "
                                "Nao e suite integral nem homologacao fisica."),
                "full_suite_required": False, "physical_ui_approved": False,
                "human_listening_approved": False,
            }
            congelado_path.write_text(json.dumps(congelado, indent=2, ensure_ascii=False), encoding="utf-8")
            estado["frozen_sha256"] = sha(congelado_path)
        elif fase == "build":
            congelado = conferir_arvore()
            assert not CANDIDATO.exists(), "a candidata ja existe; preserve a anterior"
            modelo = (TREE / "packaging" / "pvs_raiz.spec").read_text(encoding="utf-8")
            antigo = "REPO = Path(SPECPATH).parent  # SPECPATH ja e o diretorio packaging/"
            assert modelo.count(antigo) == 1
            modelo = modelo.replace(antigo, f"REPO = Path({str(TREE)!r})")
            modelo = modelo.replace(
                "a = Analysis(",
                "hiddenimports.append('engines.hyperframes.sandbox')\n\na = Analysis(")
            spec = BASE / f"release_{data}.spec"
            spec.write_text(modelo, encoding="utf-8")
            estagio = BASE / "tmp"
            estagio.mkdir(exist_ok=True)
            ambiente.update(TEMP=str(estagio), TMP=str(estagio))
            codigo = bounded([sys.executable, "-m", "PyInstaller", str(spec), "--noconfirm",
                              "--distpath", str(BASE / "dist"), "--workpath", str(BASE / "build")],
                             TREE, ambiente, "package-build.log", limite=2400)
            assert codigo == 0 and CANDIDATO.is_file(), codigo
            configuracoes = {}
            for nome in CONFIGURACOES:
                origem = TREE / nome
                if origem.is_file():
                    (CANDIDATO.parent / nome).write_bytes(origem.read_bytes())
                    configuracoes[nome] = sha(origem)
            estado["exit_code"] = codigo
            estado["bytes"] = CANDIDATO.stat().st_size
            estado["candidate_sha256"] = sha(CANDIDATO)
            estado["runtime_config_sha256"] = configuracoes
            estado["frozen_sha256"] = sha(congelado_path)
        elif fase == "bundle":
            conferir_arvore()
            build = json.loads((BASE / "package-build.json").read_text(encoding="utf-8"))
            assert build["status"] == "passed", build["status"]
            assert sha(CANDIDATO) == build["candidate_sha256"], "a candidata mudou depois do build"
            from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader

            arquivo = CArchiveReader(str(CANDIDATO))
            nome_pyz = next(n for n in arquivo.toc if n.endswith(".pyz"))
            pyz_path = BASE / "candidate.pyz"
            pyz_path.write_bytes(arquivo.extract(nome_pyz))
            pyz = ZlibArchiveReader(str(pyz_path))
            modulos = []
            faltando = []
            for relativo in estado.get("source_sha256", json.loads(congelado_path.read_text(encoding="utf-8"))["source_sha256"]):
                caminho = Path(relativo)
                if caminho.suffix != ".py" or caminho.parts[0] in ("tests", "tools", "packaging"):
                    continue
                partes = list(caminho.with_suffix("").parts)
                if partes[-1] == "__init__":
                    partes.pop()
                nomes = [".".join(partes)]
                if partes[0] == "backend":
                    nomes.append(".".join(partes[1:]))
                presentes = [n for n in nomes if n in pyz.toc]
                if not presentes:
                    faltando.append(relativo)
                    continue
                referencia = norm(compile((TREE / relativo).read_bytes(), str(TREE / relativo),
                                           "exec", dont_inherit=True, optimize=0))
                for modulo in presentes:
                    assert norm(pyz.extract(modulo)) == referencia, (modulo, relativo)
                    modulos.append({"module": modulo, "source": relativo})
            implantados = {r["module"] for r in modulos}
            for exigido in CORRIGIDOS:
                assert exigido in implantados or exigido.split(".", 1)[1] in implantados, exigido
            qml = []
            for caminho in (TREE / "desktop" / "qml").rglob("*"):
                if not caminho.is_file() or (caminho.suffix not in (".qml", ".js") and caminho.name != "qmldir"):
                    continue
                relativo = caminho.relative_to(TREE).as_posix()
                nomes = [n for n in arquivo.toc if n.replace("\\", "/") == relativo]
                assert len(nomes) == 1 and arquivo.extract(nomes[0]) == caminho.read_bytes(), relativo
                qml.append(relativo)
            nomes = [n for n in arquivo.toc if n.replace("\\", "/") == "backend/ofm_service.mjs"]
            assert len(nomes) == 1 and arquivo.extract(nomes[0]) == (TREE / "backend" / "ofm_service.mjs").read_bytes()
            assert norm(marshal.loads(arquivo.extract("main"))) == norm(
                compile((TREE / "app" / "main.py").read_bytes(), str(TREE / "app" / "main.py"),
                        "exec", dont_inherit=True, optimize=0))
            estado.update(python_modules=modulos, qml_files=qml, unimported_sources=faltando,
                          entrypoint_equal=True, corrected_modules_present=list(CORRIGIDOS),
                          exit_code=0)
        elif fase == "journey":
            conferir_arvore()
            bundle = json.loads((BASE / "package-bundle.json").read_text(encoding="utf-8"))
            assert bundle["status"] == "passed" and sha(CANDIDATO) == bundle["candidate_sha256"]
            privado = BASE / "journey_private"
            if privado.exists():
                shutil.rmtree(privado)
            privado.mkdir(parents=True)
            # O boot do executavel de arquivo unico extrai para TEMP/TMP: a
            # pasta tem de ser gravavel, senao o processo morre antes do
            # primeiro comando (exit -1, sem saida).
            estagio = BASE / "staging"
            estagio.mkdir(exist_ok=True)
            ambiente_jornada = ambiente.copy()
            ambiente_jornada.update(TEMP=str(estagio), TMP=str(estagio))
            ambiente_jornada["QT_QPA_PLATFORM"] = "offscreen"
            ambiente_jornada["PVS_DATA_DIR"] = str(privado / "data")
            config = privado / "config.json"
            config.write_text(json.dumps({"initialized": True, "ai": {"mode": "none"}}), encoding="utf-8")
            ambiente_jornada["PEMARA_EDITOR_CONFIG"] = str(config)
            ambiente_jornada.pop("PVS_OFM_CONFIG", None)
            corridas = []
            for modo in ("smoke", "checkpoint", "content-check", "reframe-check"):
                destino = privado / modo
                codigo = bounded([str(CANDIDATO), "--" + modo, "--data-dir", str(destino)],
                                 privado, ambiente_jornada, f"journey-{modo}.json",
                                 f"journey-{modo}.stderr.log", limite=900)
                assert codigo == 0, modo
                resultado = json.loads((BASE / f"journey-{modo}.json").read_text(encoding="utf-8-sig"))
                assert resultado.get("ok"), (modo, resultado)
                if modo == "smoke":
                    assert resultado["renamed"] and resultado["deleted"]
                if modo == "content-check":
                    assert resultado["indexedScenes"] > 500 and resultado["readable"]
                    assert resultado["controllerOpened"] and abs(resultado["openedStart"] - 590.0) < 0.001
                if modo == "reframe-check":
                    assert resultado["previewExportAgree"] and resultado["manualEditUndoRedo"]
                corridas.append({"modo": modo, "exit_code": codigo, "relatorio": resultado})
            sys.path[:0] = [str(TREE), str(TREE / "backend")]
            from app.bootstrap import resolve_ffmpeg, resolve_ffprobe

            arquivos = list((privado / "checkpoint" / "out").glob("*.mp4"))
            assert len(arquivos) == 1
            probe = subprocess.run([resolve_ffprobe(), "-v", "error", "-show_streams", "-show_format",
                                    "-of", "json", str(arquivos[0])], capture_output=True, check=True,
                                   timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
            (BASE / "journey-ffprobe.json").write_bytes(probe.stdout)
            info = json.loads(probe.stdout)
            video = next(x for x in info["streams"] if x["codec_type"] == "video")
            audio = next(x for x in info["streams"] if x["codec_type"] == "audio")
            assert (video["codec_name"], video["width"], video["height"], int(video["nb_frames"])) == ("h264", 854, 480, 60)
            assert audio["codec_name"] == "aac" and abs(float(info["format"]["duration"]) - 2) < 0.05
            decode = subprocess.run([resolve_ffmpeg(), "-v", "error", "-i", str(arquivos[0]), "-f", "null", "-"],
                                     capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
            assert decode.returncode == 0 and not decode.stderr, decode.stderr
            estado["corridas"] = corridas
            estado["exportacao"] = {"caminho": str(arquivos[0]), "sha256": sha(arquivos[0]),
                                    "quadros": 60, "segundos": 2, "decode_completo": True}
            estado["exit_code"] = 0
        elif fase == "install":
            conferir_arvore()
            jornada = json.loads((BASE / "package-journey.json").read_text(encoding="utf-8"))
            assert jornada["status"] == "passed" and sha(CANDIDATO) == jornada["candidate_sha256"]
            destino = ROOT / "PemaraVideoStudio.exe"
            backup = BASE / "root_before"
            backup.mkdir(parents=True, exist_ok=True)
            antes = {}
            if destino.exists():
                shutil.copy2(destino, backup / destino.name)
                antes[destino.name] = sha(destino)
            for nome in CONFIGURACOES:
                origem = ROOT / nome
                if origem.exists():
                    shutil.copy2(origem, backup / nome)
                    antes[nome] = sha(origem)
            manifesto = {"date": data, "backup": str(backup), "sha256": antes,
                         "candidate_sha256": sha(CANDIDATO)}
            (backup / "backup-before-install.json").write_text(json.dumps(manifesto, indent=2), encoding="utf-8")
            shutil.copy2(CANDIDATO, destino)
            for nome in CONFIGURACOES:
                origem = CANDIDATO.parent / nome
                if origem.is_file():
                    shutil.copy2(origem, ROOT / nome)
            assert sha(destino) == sha(CANDIDATO), "o executavel instalado difere da candidata"
            # Prova da instalacao: o proprio arquivo instalado e exercitado.
            estagio = BASE / "staging"
            estagio.mkdir(exist_ok=True)
            privado = BASE / "install_private"
            if privado.exists():
                shutil.rmtree(privado)
            privado.mkdir(parents=True)
            ambiente_instalado = ambiente.copy()
            ambiente_instalado.update(TEMP=str(estagio), TMP=str(estagio))
            ambiente_instalado["QT_QPA_PLATFORM"] = "offscreen"
            ambiente_instalado["PVS_DATA_DIR"] = str(privado / "data")
            config = privado / "config.json"
            config.write_text(json.dumps({"initialized": True, "ai": {"mode": "none"}}), encoding="utf-8")
            ambiente_instalado["PEMARA_EDITOR_CONFIG"] = str(config)
            codigo = bounded([str(destino), "--content-check", "--data-dir", str(privado / "run")],
                             privado, ambiente_instalado, "install-content-check.json",
                             "install-content-check.stderr.log", limite=900)
            assert codigo == 0, "o executavel instalado falhou na jornada de busca"
            relatorio = json.loads((BASE / "install-content-check.json").read_text(encoding="utf-8-sig"))
            assert relatorio.get("ok") and relatorio["readable"] and relatorio["controllerOpened"], relatorio
            estado["backup"] = manifesto
            estado["installed_sha256"] = sha(destino)
            estado["installed_bytes"] = destino.stat().st_size
            estado["installed_journey"] = relatorio
            codigo = bounded([str(destino), "--reframe-check", "--data-dir", str(privado / "reframe")],
                             privado, ambiente_instalado, "install-reframe-check.json",
                             "install-reframe-check.stderr.log", limite=900)
            assert codigo == 0, "o executavel instalado falhou no Auto Reframe"
            reframe = json.loads((BASE / "install-reframe-check.json").read_text(encoding="utf-8-sig"))
            assert reframe.get("ok") and reframe["previewExportAgree"]
            estado["installed_reframe_journey"] = reframe
            estado["exit_code"] = 0
        else:
            raise ValueError(fase)
        conferir_arvore()
        estado.update(status="passed", seconds=time.monotonic() - started,
                      candidate_sha256=sha(CANDIDATO) if CANDIDATO.exists() else None)
    except BaseException as erro:
        estado.update(status="failed_or_interrupted", exception=repr(erro),
                      seconds=time.monotonic() - started)
        salvar()
        raise
    salvar()
    resumo = {k: v for k, v in estado.items()
              if k not in ("source_sha256", "python_modules", "qml_files", "unimported_sources", "corridas")}
    print(json.dumps(resumo, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
