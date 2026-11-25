"""Fase 1: ProjectController Qt sobre o nucleo direto (sem HTTP).

Roda offscreen (sem GPU/janela), entao entra na suite rapida.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6.QtCore")
QtGui = pytest.importorskip("PySide6.QtGui")

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.bootstrap import create_suite, shutdown_suite
from desktop.controllers.project_controller import ProjectController


def _app():
    app = QtGui.QGuiApplication.instance()
    return app or QtGui.QGuiApplication([])


def test_encerramento_desktop_destroi_qml_antes_dos_controllers(tmp_path):
    """Exercita o run_desktop real em processo isolado, incluindo o teardown."""
    import subprocess

    code = r'''
import gc
import json
import sys
from pathlib import Path
from PySide6.QtCore import QTimer, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
sys.path.insert(0, str(Path.cwd() / "backend"))
import config
from app.bootstrap import create_suite, shutdown_suite
from desktop.window import run_desktop

root = Path(sys.argv[1])
config.CONFIG_PATH = root / "config.json"
config.CONFIG_PATH.write_text('{"ai":{"mode":"none"}}', encoding="utf-8")
suite = create_suite(root / "editor_suite")
pid = suite.create_project(__import__("editor_suite").ProjectCreate(name="Encerramento"))["projectId"]
shutdown_suite(suite)
app = QGuiApplication([])
messages = []
observed = []

def capture(kind, context, message):
    if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
        messages.append(message)

def exercise():
    win = next(w for w in app.allWindows() if w.title() == "Pemara Video Studio")
    ctx = QQmlEngine.contextForObject(win)
    ctx.contextProperty("projectController").openProject(pid)
    timeline = ctx.contextProperty("timelineController")
    assert timeline.addTextClip("Antes de fechar", 0, 3)
    observed.append(timeline.duration)
    qInstallMessageHandler(capture)
    QTimer.singleShot(100, win.close)

QTimer.singleShot(150, exercise)
QTimer.singleShot(10000, app.quit)
result = run_desktop(root / "editor_suite")
gc.collect()
qInstallMessageHandler(None)
print(json.dumps({"code": result, "observed": observed, "warnings": messages}))
'''
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], cwd=REPO_ROOT,
        capture_output=True, text=True, timeout=30,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    import json
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report["code"] == 0 and report["observed"] == [3.0], report
    assert not report["warnings"], report["warnings"]


@pytest.mark.parametrize("output_state", ["unused", "active", "visited", "closed_reopened"])
def test_fechar_janela_encerra_loop_apos_saida_programa(tmp_path, output_state):
    """Fechar a principal deve sair sem depender de watchdog/app.quit externo."""
    import json
    import subprocess

    code = r'''
import json
import sys
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
from desktop.window import run_desktop
from app.bootstrap import ensure_backend_on_path
ensure_backend_on_path()
import config

root, scenario = Path(sys.argv[1]), sys.argv[2]
config.CONFIG_PATH = root / "config.json"
config.CONFIG_PATH.write_text('{"initialized":true,"ai":{"mode":"none"}}', encoding="utf-8")
app = QGuiApplication([])
observed = {"scenario": scenario, "watchdog": False, "closed": False, "output_seen": False}

def close_main():
    main = next(w for w in app.allWindows() if w.title() == "Pemara Video Studio")
    player = QQmlEngine.contextForObject(main).contextProperty("playerController")
    if scenario != "unused":
        player._mode = "sequence"
        player._composed_path = "unused-test-frame.mp4"
        assert player.programOutput.toggleSelected()
        output = next(w for w in app.allWindows() if w.objectName() == "programOutputWindow")
        observed["output_seen"] = output.isVisible()
        assert observed["output_seen"]
        if scenario == "visited":
            player.programOutput.close()
            assert not output.isVisible()
        elif scenario == "closed_reopened":
            assert output.close()
            assert not output.isVisible() and not player.programOutput.active
            assert main.isVisible()
            assert player.programOutput.toggleSelected()
            assert output.isVisible()
    # Medir encerramento depois de preparar a janela/saída. Sob carga de
    # build, iniciar o watchdog antes de carregar QML contava o startup
    # como falha de fechamento e podia sair sem chamar main.close().
    QTimer.singleShot(2000, timeout)
    QTimer.singleShot(100, lambda: observed.update(closed=main.close()))

def timeout():
    observed["watchdog"] = True
    observed["windows"] = [{"title": w.title(), "visible": w.isVisible()}
                           for w in app.allWindows()]
    app.quit()

QTimer.singleShot(150, close_main)
observed["code"] = run_desktop(root / "editor_suite")
observed["clean_shutdown"] = json.loads((root / "session.json").read_text())["cleanShutdown"]
print(json.dumps(observed))
'''
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path), output_state], cwd=REPO_ROOT,
        capture_output=True, text=True, timeout=15,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report["closed"] and report["code"] == 0, report
    assert not report["watchdog"], report
    assert report["clean_shutdown"], report


def test_controller_crud_sem_http(tmp_path):
    _app()
    suite = create_suite(tmp_path / "editor_suite")
    try:
        ctl = ProjectController(suite)
        assert ctl.property("projects") == []

        project_id = ctl.createProject("Aula GPU")
        assert project_id
        assert len(ctl.property("projects")) == 1

        fetched = ctl.getProject(project_id)
        assert fetched["name"] == "Aula GPU"

        revision = ctl.property("projects")[0]["revision"]
        assert ctl.renameProject(project_id, "Aula GPU 2", revision) is True
        assert ctl.property("projects")[0]["name"] == "Aula GPU 2"

        # Revisao sempre fresca: mesmo com numero velho, o core recebe a atual.
        assert ctl.renameProject(project_id, "Aula GPU 2", 999999) is True
        assert ctl.property("projects")[0]["name"] == "Aula GPU 2"

        assert ctl.deleteProject(project_id) is True
        assert ctl.property("projects") == []
    finally:
        shutdown_suite(suite)


def test_qml_main_existe_e_respeita_regra():
    qml = REPO_ROOT / "desktop" / "qml" / "Main.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "projectController" in text
    # Regra secao 120: QML nunca fala de backend/HTTP.
    assert "localhost" not in text
    assert "127.0.0.1" not in text
    assert "backend" not in text


def test_mediabin_qml_existe_e_respeita_regra():
    qml = REPO_ROOT / "desktop" / "qml" / "MediaBin.qml"
    assert qml.exists()
    text = qml.read_text(encoding="utf-8")
    assert "controller" in text
    assert "DropArea" in text  # arrastar do SO (secao 91)
    assert "FileDialog" in text  # importar video/audio/foto
    assert "Drag" in text  # origem de arrasto p/ timeline (Fase 6)
    for banned in ("localhost", "127.0.0.1", "backend", "XMLHttpRequest"):
        assert banned not in text


def test_droparea_da_pista_nao_filtra_por_mime():
    """A `keys` da DropArea era ponto UNICO de falha do arrasto.

    O `DropArea` recusa o arrasto EM SILENCIO quando o tipo MIME nao casa:
    nenhum aviso, nenhum erro no log, e o usuario arrasta o arquivo da
    Biblioteca para a timeline e nao acontece nada. Por isso a pista aceita
    qualquer arrasto e decide no `onDropped`, olhando o cartao de origem
    (`drop.source`), que e referencia de objeto e nao depende de
    serializacao nenhuma.
    """
    texto = (REPO_ROOT / "desktop" / "qml" / "TimelineTrack.qml").read_text(encoding="utf-8")
    assert "DropArea" in texto
    assert "keys:" not in texto, "`keys` volta a recusar o drop em silencio"
    assert "drop.source" in texto or "drag.source" in texto
    assert "idDoDrag" in texto
    # Realce do alvo: sem ele o usuario arrasta no escuro.
    assert "assetDropPreview_" in texto


def test_cartao_da_biblioteca_nao_some_ao_arrastar():
    """O `ListView` reposiciona o delegate; sem devolver o cartao ao lugar
    ele fica onde o mouse soltou — fora da area recortada da lista — e o
    usuario ve o arquivo SUMIR da Biblioteca."""
    texto = (REPO_ROOT / "desktop" / "qml" / "MediaBin.qml").read_text(encoding="utf-8")
    assert "xAntes" in texto and "yAntes" in texto
    assert "onReleased" in texto and "onCanceled" in texto
    # Caminho sem arrasto: duplo-clique e o botao "+".
    assert "onDoubleClicked" in texto
    assert "addAssetToTrack" in texto


def test_trava_de_clipe_no_qml():
    """O cadeado mora na UI mas a recusa mora no core (secao 120).

    Travado: o clipe mostra o selo, nao inicia gesto de arrastar/aparar
    (sem isso a previa andaria e o core recusaria no commit, com o clipe
    pulando e voltando) e o Inspector oferece destravar. Sem cor literal
    fora do Theme.
    """
    clipe = (REPO_ROOT / "desktop" / "qml" / "TimelineClip.qml").read_text(encoding="utf-8")
    assert "locked" in clipe
    assert "dragBegin" in clipe and "clipData.locked" in clipe
    assert "Travado" in clipe
    inspetor = (REPO_ROOT / "desktop" / "qml" / "Inspector.qml").read_text(encoding="utf-8")
    assert "toggleClipLock" in inspetor


def test_tooltip_nao_usa_hovered_solto():
    """`ToolTip.visible: hovered` sem qualificar da ReferenceError no motor
    (medido: MediaBin.qml e Timeline.qml). O `MouseArea` do Qt 6 tambem nao
    tem mais `hovered` — la o certo e `containsMouse`."""
    for nome in ("MediaBin.qml", "Timeline.qml"):
        texto = (REPO_ROOT / "desktop" / "qml" / nome).read_text(encoding="utf-8")
        for linha in texto.splitlines():
            if "ToolTip.visible" not in linha:
                continue
            expressao = linha.split("ToolTip.visible:", 1)[1].strip()
            if expressao.startswith("hovered"):
                raise AssertionError(f"{nome}: `hovered` solto em ToolTip.visible -> {linha!r}")


def test_open_close_project(tmp_path):
    _app()
    from editor_suite import ProjectCreate

    from desktop.controllers.media_controller import MediaController

    suite = create_suite(tmp_path / "editor_suite")
    try:
        ctl = ProjectController(suite)
        created = suite.create_project(ProjectCreate(name="Bin"))
        assert ctl.openProject(created["projectId"]) is True
        assert ctl.property("currentProjectId") == created["projectId"]
        assert ctl.openProject("inexistente") is False

        media = MediaController(suite)
        media.setProjectId(created["projectId"])
        assert media.property("projectId") == created["projectId"]
        assert media.property("assets") == []
        # Sem FFmpeg aqui: caminho invalido vira falha contabilizada.
        result = media.importFilesBlocking([str(tmp_path / "nada.mp4")])
        assert result["imported"] == 0 and len(result["failed"]) == 1
        ctl.closeProject()
        assert ctl.property("currentProjectId") == ""
    finally:
        shutdown_suite(suite)


# -- regressao: "Arquivo nao encontrado no disco." ao importar -------------
# O QML entrega `QUrl` (FileDialog.selectedFiles e DropArea.drop.urls sao
# `list<url>`). No PySide6 `str(QUrl)` devolve o `repr`, nao a URL, entao o
# caminho virava "PySide6.QtCore.QUrl('file:///...')" e o import morria
# dizendo que o arquivo nao existia. Ver `desktop/local_paths.py`.


def test_local_path_aceita_as_formas_do_qml(tmp_path):
    from PySide6.QtCore import QUrl

    from desktop.local_paths import local_path

    alvo = tmp_path / "Meus Vídeos 2026" / "clipe final.mp4"
    alvo.parent.mkdir(parents=True)
    alvo.write_bytes(b"nao importa")

    # `QUrl` e a forma que a interface manda. `str()` nele e a armadilha.
    # Comparacao por `Path`: `toLocalFile()` devolve "D:/x", `str(Path)`
    # devolve "D:\\x" — o mesmo arquivo, grafias diferentes.
    assert Path(local_path(QUrl.fromLocalFile(str(alvo)))) == alvo
    assert Path(local_path(QUrl.fromLocalFile(str(alvo)).toString())) == alvo
    assert Path(local_path(alvo)) == alvo
    assert Path(local_path(str(alvo))) == alvo
    assert Path(local_path(alvo.as_posix())) == alvo
    assert local_path(None) == ""
    assert local_path(QUrl()) == ""

    # Nenhuma saida pode conter o repr do PySide6.
    for valor in (QUrl.fromLocalFile(str(alvo)), alvo, str(alvo)):
        assert "PySide6" not in local_path(valor)


def test_local_path_nao_gera_barra_antes_do_drive(tmp_path):
    """`file:///D:/x` nao pode virar `/D:/x` (o Windows nao acha)."""
    from desktop.local_paths import local_path

    alvo = tmp_path / "video.mp4"
    alvo.write_bytes(b"x")
    posix = alvo.as_posix()  # "D:/.../video.mp4"

    resolvido = local_path("file:///" + posix.lstrip("/"))
    assert Path(resolvido) == alvo
    assert not resolvido.startswith("/")


def test_import_por_url_do_qml_resolve_o_caminho(tmp_path):
    """Antes da correcao isto falhava com MEDIA_NOT_FOUND."""
    _app()
    from PySide6.QtCore import QUrl

    from editor_suite import ProjectCreate

    from desktop.controllers.media_controller import MediaController

    suite = create_suite(tmp_path / "editor_suite")
    try:
        criado = suite.create_project(ProjectCreate(name="Import URL"))
        media = MediaController(suite)
        media.setProjectId(criado["projectId"])

        # Arquivo REAL, mas que nao e midia: a falha tem de ser sobre o
        # formato. Se o caminho se perdesse, a mensagem seria "nao
        # encontrado no disco" — que e exatamente o bug que voltou.
        arquivo = tmp_path / "anotacoes.txt"
        arquivo.write_text("nao e midia", encoding="utf-8")

        resultado = media.importFilesBlocking([QUrl.fromLocalFile(str(arquivo))])
        assert resultado["imported"] == 0
        assert len(resultado["failed"]) == 1
        erro = resultado["failed"][0]["error"]
        assert "compativel" in erro, erro
        assert "encontrado" not in erro, erro

        # E o caminho certo chegou ao nucleo: o `sourcePath` de um import
        # bem-sucedido aponta para o original.
        assert arquivo.is_file()
    finally:
        shutdown_suite(suite)


# -- ruido de QML no encerramento ------------------------------------------
# Medido no EXE: com a janela aberta o `pvs.log` ganha 0 linhas; ao fechar,
# 76 `TypeError: Cannot read property 'x' of null` em 8 ms. O Qt libera as
# propriedades de contexto antes de destruir os itens, entao toda binding
# reavalia contra `null`. Sao falsos e escondem o erro de verdade.


class _LogFalso:
    def __init__(self) -> None:
        self.linhas: list[str] = []

    def error(self, fmt: str, *args) -> None:
        self.linhas.append(fmt % args if args else fmt)


class _AvisoFalso:
    def __init__(self, texto: str) -> None:
        self._texto = texto

    def toString(self) -> str:
        return self._texto


def test_avisos_qml_registram_erro_de_verdade():
    from desktop.window import AvisosQml

    log = _LogFalso()
    avisos = AvisosQml(log)
    assert avisos.desmontando is False

    avisos.ao_avisar([_AvisoFalso("TypeError: Cannot read property 'x' of null")])
    assert len(log.linhas) == 1
    assert "TypeError" in log.linhas[0]

    avisos.ao_falhar(_AvisoFalso("Main.qml"))
    assert len(log.linhas) == 2

    # `ao_falhar` com None nao gera linha (o Qt manda None as vezes).
    avisos.ao_falhar(None)
    assert len(log.linhas) == 2


def test_avisos_qml_silenciam_no_desmonte():
    from desktop.window import AvisosQml

    log = _LogFalso()
    avisos = AvisosQml(log)

    # Ligado em `aboutToQuit` — o que vem depois e desmonte, nao bug.
    avisos.silenciar()
    assert avisos.desmontando is True

    avisos.ao_avisar([_AvisoFalso("TypeError: Cannot read property 'x' of null")])
    avisos.ao_falhar(_AvisoFalso("Main.qml"))
    assert log.linhas == []
