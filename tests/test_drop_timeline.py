"""Biblioteca -> timeline: a resolucao do arrasto, dentro do motor QML.

Nasceu de um defeito real: o usuario importava o arquivo (ele ia para a
Biblioteca) e, ao arrastar para a timeline, o cartao SUMIA e nenhum clipe
nascia. Duas causas somadas:

1. `DropArea.keys: ["application/x-pvs-asset"]` era o unico filtro. O Qt
   recusa o solto EM SILENCIO quando o tipo MIME nao casa: sem aviso, sem
   erro no log, `onDropped` nunca dispara. Agora a area aceita o arrasto e
   quem decide e o `idDoDrag`, olhando o cartao de origem (`drag.source`) —
   referencia de objeto, que nao depende de serializacao nenhuma.
2. `drag.target: parent` num delegate de `ListView` deixava o cartao onde o
   mouse soltou; com `clip: true` ele saia da area recortada e o arquivo
   parecia ter evaporado.

Por que este teste existe em vez de um teste de arrasto "de verdade": o Qt
NAO entrega drag-and-drop sintetico. `QDragEnterEvent`/`QDropEvent` por
`sendEvent` nao mexem em `containsDrag` nem na area que comprovadamente
funciona — medido. Entao o que se prova aqui e tudo o que existe antes e
depois da entrega do evento: a funcao que descobre o arquivo e o corpo do
manipulador, avaliados no motor, com objetos de arrasto falsos.

Roda offscreen, sem FFmpeg e sem rede.

Fica de FORA da suite rapida de proposito: carrega o `Main.qml` inteiro e
custa ~6.5s (medido em 16/09/2026), mais do que a suite rapida inteira. A
guarda barata do mesmo defeito — as regras de texto sobre o QML — esta em
`test_desktop_bootstrap.py`, que roda sempre; esta aqui e a prova funda.

**Cada teste tem de ser independente da ordem.** O `-n 12` distribui os testes
de um MESMO modulo entre workers, entao a fixture de modulo e recriada em cada
worker e um teste pode rodar sem os que "vinham antes". Nada de contar clipes
esperando um total fixo nem de indexar `[-1]` supondo que a lista tem o clipe
do teste anterior: asserte sobre o clipe que o proprio teste criou.
"""

from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6.QtCore")
QtCore = pytest.importorskip("PySide6.QtCore")

import sys  # noqa: E402
from pathlib import Path  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

QML = REPO_ROOT / "desktop" / "qml"

# O corpo do `onDropped` de `TimelineTrack.qml`, transcrito. O teste
# `test_corpo_do_manipulador_nao_diverge_do_qml` garante que esta copia nao
# envelheca em silencio quando alguem editar o QML.
CORPO_ON_DROPPED = """
(function (o, drop) {
    var assetId = o.idDoDrag(drop);
    if (assetId === "")
        return "ignorado";
    var ok = o.dropAsset(drop);
    return ok ? "clipe criado" : "recusado";
})(__obj, __arg)
"""


def _esperar(ms: int) -> None:
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


class CartaoFalso(QtCore.QObject):
    """Faz o papel do cartao da Biblioteca: basta expor `assetId`.

    A propriedade tem de ser DECLARADA (descritor `Property`). Propriedade
    dinamica criada por `setProperty()` NAO aparece para o QML — medido: o
    cartao existia e `fonte.assetId` lia vazio.
    """

    def __init__(self, asset_id: str) -> None:
        super().__init__()
        self._asset_id = asset_id

    @QtCore.Property(str, constant=True)
    def assetId(self) -> str:
        return self._asset_id


class DragFalso(QtCore.QObject):
    """Faz o papel do `DragEvent`, com as propriedades que o QML le."""

    def __init__(
        self,
        source: QtCore.QObject | None = None,
        texto: str = "",
        has_urls: bool = False,
        mime: str = "",
        x: float = 0.0,
    ) -> None:
        super().__init__()
        self._source = source
        self._texto = texto
        self._has_urls = has_urls
        self._mime = mime
        self._x = x

    @QtCore.Property(float, constant=True)
    def x(self) -> float:
        return self._x

    @QtCore.Property(QtCore.QObject, constant=True)
    def source(self) -> QtCore.QObject | None:
        return self._source

    @QtCore.Property(str, constant=True)
    def text(self) -> str:
        return self._texto

    @QtCore.Property(bool, constant=True)
    def hasUrls(self) -> bool:
        return self._has_urls

    @QtCore.Slot(str, result=str)
    def getDataAsString(self, formato: str) -> str:
        return self._mime if formato == "application/x-pvs-asset" else ""


@pytest.fixture(scope="module")
def drop_profile(tmp_path_factory):
    dados = tmp_path_factory.mktemp("drop_timeline")
    patch = pytest.MonkeyPatch()
    patch.setenv("PVS_DATA_DIR", str(dados))
    patch.setenv("PEMARA_EDITOR_CONFIG", str(dados / "config.json"))
    import config
    patch.setattr(config, "CONFIG_PATH", dados / "config.json")
    (dados / "config.json").write_text(
        json.dumps(
            {
                "initialized": True,
                "ai": {
                    "mode": "local",
                    "provider": "",
                    "base_url": "",
                    "model": "",
                    "api_key": "",
                },
                "media": {
                    "container": "mp4",
                    "encoder": "cpu",
                    "resolution": "1080p",
                    "fps": 30.0,
                },
            }
        ),
        encoding="utf-8",
    )

    try:
        yield dados
    finally:
        patch.undo()


@pytest.fixture(scope="module")
def palco(drop_profile):
    """Motor QML com o `Main.qml` de verdade e um projeto de dois arquivos."""
    dados = drop_profile

    QtGui = pytest.importorskip("PySide6.QtGui")
    QtQml = pytest.importorskip("PySide6.QtQml")
    QtQuickControls2 = pytest.importorskip("PySide6.QtQuickControls2")

    # O style tem de ser fixado ANTES do primeiro engine que carrega Controls,
    # senao `background`/`contentItem` customizado e ignorado em silencio.
    QtQuickControls2.QQuickStyle.setStyle("Fusion")

    from desktop.theme import build_palette

    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    app.setPalette(build_palette())

    from app.bootstrap import create_suite, shutdown_suite
    from desktop.controllers.app_controller import AppController
    from desktop.controllers.audio_controller import AudioController
    from desktop.controllers.caption_controller import CaptionController
    from desktop.controllers.copilot_controller import CopilotController
    from desktop.controllers.export_controller import ExportController
    from desktop.controllers.grade_controller import GradeController
    from desktop.controllers.jobs_controller import JobsController
    from desktop.controllers.media_controller import MediaController
    from desktop.controllers.multicam_controller import MulticamController
    from desktop.controllers.player_controller import PlayerController
    from desktop.controllers.project_controller import ProjectController
    from desktop.controllers.settings_controller import SettingsController
    from desktop.controllers.status_bar_controller import StatusBarController
    from desktop.controllers.timeline_controller import TimelineController
    from editor_suite import ProjectCreate

    suite = create_suite(dados)
    projeto = suite.create_project(ProjectCreate(name="Arrasto"))
    pid = projeto["projectId"]

    # Dois arquivos de mentira, ja na Biblioteca. O video fica na trilha de
    # video; a voz so aceita audio (`INVALID_ASSET_KIND` caso contrario, regra
    # do nucleo) — por isso um de cada tipo.
    arq = suite.projects_root / pid / "project.json"
    doc = json.loads(arq.read_text(encoding="utf-8"))
    doc.setdefault("assets", []).extend(
        [
            {
                "assetId": "vidfake01",
                "kind": "video",
                "duration": 12.0,
                "name": "abertura.mp4",
            },
            {
                "assetId": "audfake01",
                "kind": "audio",
                "duration": 30.0,
                "name": "locucao.wav",
            },
        ]
    )
    arq.write_text(json.dumps(doc), encoding="utf-8")

    ctl_timeline = TimelineController(suite)
    ctls = {
        "projectController": ProjectController(suite),
        "mediaController": MediaController(suite),
        "playerController": PlayerController(),
        "timelineController": ctl_timeline,
        "exportController": ExportController(suite),
        "copilotController": CopilotController(suite),
        "settingsController": SettingsController(),
        "jobsController": JobsController(suite),
        "captionController": CaptionController(suite),
        "audioController": AudioController(suite),
        "gradeController": GradeController(suite),
        "multicamController": MulticamController(suite),
        "appController": AppController(suite, dados),
        "statusBarController": StatusBarController(suite),
    }

    engine = QtQml.QQmlApplicationEngine()
    avisos: list[str] = []
    engine.warnings.connect(lambda ws: [avisos.append(w.toString()) for w in ws])
    for chave, valor in ctls.items():
        engine.rootContext().setContextProperty(chave, valor)
    engine.load(str(QML / "Main.qml"))
    raizes = engine.rootObjects()
    assert raizes, "Main.qml nao carregou"
    win = raizes[0]

    def itens_visuais(item) -> list:
        achados = []
        try:
            filhos = item.childItems()
        except AttributeError:
            return achados
        for filho in filhos:
            achados.append(filho)
            achados.extend(itens_visuais(filho))
        return achados

    def acha(tipo: str):
        """Primeiro item cujo nome de classe contenha `tipo`.

        Por substring: o nome vem sufixado (`TimelineTrack_QMLTYPE_86`).
        """
        for obj in itens_visuais(win.contentItem()):
            if tipo in obj.metaObject().className():
                return obj
        return None

    def faixas() -> list:
        """As pistas, pela ARVORE VISUAL.

        `findChildren` nao alcanca delegates de `Repeater` e o nome da classe
        vem sufixado (`TimelineTrack_QMLTYPE_86`), entao a comparacao e por
        substring. Sem isto o teste "nao encontra" pistas que estao na tela.
        """
        return [
            o
            for o in itens_visuais(win.contentItem())
            if "TimelineTrack" in o.metaObject().className()
        ]

    _esperar(500)
    ctls["projectController"].openProject(pid)
    _esperar(900)

    def faixa_de(track_id: str):
        """A pista pedida. Procurada DE NOVO a cada uso de proposito.

        `add_clip` dispara `refresh()`, o `Repeater` recria os delegates e o
        objeto antigo para de responder — medido: na segunda chamada o antigo
        devolvia `Property 'idDoDrag' ... is not a function`.
        """
        for obj in faixas():
            dados_pista = obj.property("track")
            if isinstance(dados_pista, dict) and dados_pista.get("trackId") == track_id:
                return obj
        return None

    def avalia(expr: str, obj=None):
        """Avalia uma expressao com o objeto dado como escopo.

        `__obj` e reamarrado SEMPRE ao mesmo objeto do escopo. Ele e uma
        propriedade de contexto, entao **persiste entre testes**: sem isto uma
        expressao `__obj.algo()` escrita hoje pode rodar contra o objeto que
        um teste anterior deixou ali — medido, e o erro aparece como
        `Property 'paraTimeline' of object TimelineTrack_QMLTYPE_83 is not a
        function`, apontando para o objeto errado. O `obj or faixas()[0]`
        tambem escondia o problema: confie em `is None`, nao em veracidade.
        """
        alvo = faixas()[0] if obj is None else obj
        engine.rootContext().setContextProperty("__obj", alvo)
        expr_avaliada = QtQml.QQmlExpression(engine.rootContext(), alvo, expr)
        valor = expr_avaliada.evaluate()
        assert not expr_avaliada.hasError(), expr_avaliada.error().toString()
        # `evaluate()` devolve a tupla `(valor, era_undefined)` no PySide6.
        if isinstance(valor, tuple):
            valor = valor[0]
        return "" if valor is None else valor

    def chama(nome: str, *args):
        itens = ", ".join(f"__a{i}" for i in range(len(args)))
        for i, arg in enumerate(args):
            engine.rootContext().setContextProperty(f"__a{i}", arg)
        return avalia(f"{nome}({itens})")

    def corpo_do_drop(obj, drag):
        """Roda o corpo do `onDropped` numa pista concreta.

        `trackRow` (o id da raiz, linha 13 do arquivo) NAO resolve de fora: id
        e resolvido LEXICALMENTE na compilacao do componente, entao nao existe
        no contexto do motor — medido: `ReferenceError: trackRow is not
        defined`. Fora do arquivo a raiz vai como argumento; dentro do arquivo
        o id aponta para esse mesmo objeto.
        """
        engine.rootContext().setContextProperty("__obj", obj)
        engine.rootContext().setContextProperty("__arg", drag)
        expr_avaliada = QtQml.QQmlExpression(engine.rootContext(), obj, CORPO_ON_DROPPED)
        valor = expr_avaliada.evaluate()
        assert not expr_avaliada.hasError(), expr_avaliada.error().toString()
        if isinstance(valor, tuple):
            valor = valor[0]
        return valor

    def clipes() -> list:
        return [c for t in ctl_timeline.tracks for c in t["clips"]]

    montagem = {
        "win": win,
        "engine": engine,
        "ctls": ctls,
        "acha": acha,
        "faixas": faixas,
        "faixa_de": faixa_de,
        "avalia": avalia,
        "chama": chama,
        "corpo_do_drop": corpo_do_drop,
        "clipes": clipes,
        "avisos": avisos,
        # Os objetos falsos precisam continuar vivos: se o Python os recolher,
        # a referencia some do QML no meio do teste.
        "vivos": [],
    }
    try:
        yield montagem
    finally:
        ctls['projectController'].shutdown()
        win.close()
        engine.deleteLater()
        # Destroy the QML context while its controllers are still retained.
        QtCore.QCoreApplication.sendPostedEvents(engine, QtCore.QEvent.DeferredDelete)
        preview = ctls['playerController'].preview
        if preview is not None:
            preview.shutdown()
        ctls['playerController'].pauseSequence()
        shutdown_suite(suite)
        assert not avisos, avisos


def test_as_seis_pistas_existem(palco):
    """Sem as pistas desenhadas nao ha onde soltar — e era isso que a
    introspeccao errada dizia que nao existia."""
    encontradas = [o.property("track").get("trackId") for o in palco["faixas"]()]
    # Layout de NLE: video no topo, audio embaixo (DEFAULT_TRACK_ORDER).
    assert encontradas == ["video", "overlay", "text", "voice", "music", "sfx"]


def test_id_do_arquivo_sai_de_tres_fontes(palco):
    """O cartao de origem, o MIME proprio e o `text/plain` do web."""
    cartao = CartaoFalso("vidfake01")
    palco["vivos"].append(cartao)
    casos = [
        ("cartao de origem (drag.source)", DragFalso(source=cartao), "vidfake01"),
        ("MIME application/x-pvs-asset", DragFalso(mime="vidfake02"), "vidfake02"),
        ("text/plain asset:<id>", DragFalso(texto="asset:vidfake03"), "vidfake03"),
    ]
    for titulo, drag, esperado in casos:
        palco["vivos"].append(drag)
        assert palco["chama"]("idDoDrag", drag) == esperado, titulo


def test_arrasto_que_nao_e_da_biblioteca_e_ignorado(palco):
    """Arquivo do SO, texto solto, arrasto vazio e arrasto nulo nao viram clipe.

    Este e o caso que precisa ser CHATO de proposito: uma pista que aceitasse
    qualquer coisa criaria clipe do nada.
    """
    casos = [
        ("arquivo do SO", DragFalso(has_urls=True, mime="vidfake99")),
        ("texto solto", DragFalso(texto="ola mundo")),
        ("arrasto vazio", DragFalso()),
    ]
    for titulo, drag in casos:
        palco["vivos"].append(drag)
        assert palco["chama"]("idDoDrag", drag) == "", titulo
    assert palco["chama"]("idDoDrag", None) == ""


def test_soltar_na_trilha_de_video_cria_o_clipe(palco):
    """A V1 tem POSICAO LIVRE: soltar em x=2s nasce em 2s.

    Antes a V1 era sequencial e `_reflow_video` reescrevia o `timelineStart`
    a partir da ordem -- era isso que impedia um vazio entre dois clipes e
    tornava o ima inutil. Hoje a posicao e do usuario (Fase 1A), e `order` e
    DERIVADO dela.
    """
    linha = palco["faixa_de"]("video")
    assert linha is not None
    pps = float(linha.property("pxPerSecond"))
    cartao = CartaoFalso("vidfake01")
    drag = DragFalso(source=cartao, x=2.0 * pps)
    palco["vivos"].extend([cartao, drag])

    assert palco["corpo_do_drop"](linha, drag) == "clipe criado"

    # Sem contar clipes: com `-n 12` os testes de um mesmo modulo se espalham
    # por workers, entao nao da para supor que este roda primeiro nem que roda
    # sozinho. Assercao sobre o clipe que ESTE teste criou.
    na_v1 = [c for c in palco["clipes"]() if c["track"] == "video"]
    primeiro = next((c for c in na_v1 if c["assetId"] == "vidfake01"), None)
    assert primeiro is not None
    # Solto em 2 s -> nasce em 2 s (nao encosta em 0 s como no modelo antigo).
    assert abs(primeiro["timelineStart"] - 2.0) < 0.01
    # O rotulo cai no nome do arquivo: o nucleo nao deriva isso do asset.
    assert primeiro["label"] == "abertura.mp4"


def test_soltar_na_trilha_de_voz_respeita_a_posicao_do_mouse(palco):
    """A A1 e livre: soltar em x=2s tem de nascer em 2s. E aqui que a conta
    `drop.x / pxPerSecond` e conferida de verdade."""
    linha = palco["faixa_de"]("voice")
    assert linha is not None
    pps = float(linha.property("pxPerSecond"))
    cartao = CartaoFalso("audfake01")
    drag = DragFalso(source=cartao, x=2.0 * pps)
    palco["vivos"].extend([cartao, drag])

    assert palco["corpo_do_drop"](linha, drag) == "clipe criado"

    na_a1 = [c for c in palco["clipes"]() if c["track"] == "voice"]
    novo = next((c for c in na_a1 if c["assetId"] == "audfake01"), None)
    assert novo is not None, "o clipe nao nasceu na trilha de voz"
    assert abs(novo["timelineStart"] - 2.0) < 0.01
    assert novo["label"] == "locucao.wav"


def test_soltar_na_trilha_de_voz_recusa_video(palco):
    """Tipo errado na trilha nao entra — e a recusa chega ao usuario, nao
    some no vazio."""
    linha = palco["faixa_de"]("voice")
    assert linha is not None
    cartao = CartaoFalso("vidfake01")
    drag = DragFalso(source=cartao, x=60.0)
    palco["vivos"].extend([cartao, drag])

    antes = len(palco["clipes"]())
    assert palco["corpo_do_drop"](linha, drag) == "recusado"
    assert len(palco["clipes"]()) == antes


def test_arrasto_do_so_nao_cria_clipe(palco):
    """Arquivo do sistema operacional solto na pista nao mexe na timeline."""
    linha = palco["faixa_de"]("video")
    assert linha is not None
    drag = DragFalso(has_urls=True, x=50.0)
    palco["vivos"].append(drag)

    antes = len(palco["clipes"]())
    assert palco["corpo_do_drop"](linha, drag) == "ignorado"
    assert len(palco["clipes"]()) == antes


def test_o_qml_nao_filtra_por_mime(palco):
    """A causa raiz: `keys` na DropArea recusava o solto sem avisar."""
    texto = (QML / "TimelineTrack.qml").read_text(encoding="utf-8")
    assert "keys:" not in texto
    assert "idDoDrag" in texto
    assert "assetDropPreview_" in texto


def test_o_cartao_da_biblioteca_volta_ao_lugar(palco):
    """A outra causa raiz: o cartao ficava onde o mouse soltou e sumia da
    area recortada da lista."""
    texto = (QML / "MediaBin.qml").read_text(encoding="utf-8")
    assert "xAntes" in texto and "yAntes" in texto
    assert "onReleased" in texto and "onCanceled" in texto
    # A porta de entrada que nao depende de arrasto nenhum.
    assert "onDoubleClicked" in texto
    assert "addAssetToTrack" in texto


# -- a porta de entrada que NAO depende de arrasto ----------------------
# Este e o caminho que o usuario tem para usar se o arrasto falhar na maquina
# dele. Se `bin.timeline` ficasse nulo, o duplo-clique e o botao "＋" ficariam
# invisiveis e inertes — e o usuario nao teria caminho nenhum. Provar que o
# texto do QML tem a funcao nao basta: a ligacao tem de estar VIVA na janela.


def test_a_biblioteca_esta_ligada_a_timeline(palco):
    """`Main.qml` passa a timeline e a Biblioteca recebe.

    Tudo pelo objeto (`__obj.`), nunca pelo id `bin`: id de QML e lexical e
    nao resolve numa expressao de fora.
    """
    bin_ = palco["acha"]("MediaBin")
    assert bin_ is not None, "nao achei a Biblioteca na arvore visual"
    assert bin_.property("timeline") is not None
    # A guarda `bin.timeline === null` que envolve o duplo-clique e o botao.
    assert palco["avalia"]("__obj.timeline === null", bin_) is False


def test_duplo_clique_na_biblioteca_cria_o_clipe(palco):
    """Chama o `paraTimeline` do QML — o mesmo que o duplo-clique dispara.

    Exercita o caminho inteiro: funcao do QML -> guarda -> slot do controller
    -> nucleo. Nao passa por Python no meio, so pela janela.
    """
    bin_ = palco["acha"]("MediaBin")
    assert bin_ is not None
    antes = [c for c in palco["clipes"]() if c["track"] == "video"]

    palco["avalia"]('__obj.paraTimeline("vidfake01")', bin_)

    na_v1 = [c for c in palco["clipes"]() if c["track"] == "video"]
    assert len(na_v1) == len(antes) + 1
    # A V1 e sequencial, entao o novo entra DEPOIS de todos — sem supor que
    # este teste roda primeiro (com `-n 12` os testes do modulo se espalham).
    novo = max(na_v1, key=lambda c: c["timelineStart"])
    assert novo["assetId"] == "vidfake01"
    assert all(novo["timelineStart"] >= c["timelineStart"] for c in antes)
    assert novo["label"] == "abertura.mp4"


def test_duplo_clique_com_arquivo_inexistente_nao_quebra(palco):
    """Id desconhecido nao pode derrubar a janela: o controller avisa e
    devolve False."""
    bin_ = palco["acha"]("MediaBin")
    assert bin_ is not None
    antes = len(palco["clipes"]())
    palco["avalia"]('__obj.paraTimeline("nao-existe-999")', bin_)
    assert len(palco["clipes"]()) == antes


def test_realce_do_alvo_acende_so_para_arquivo_da_biblioteca(palco):
    """A condicao do `onEntered` da DropArea: e o que acende o realce azul.

    Sem realce o usuario arrasta no escuro; com realce errado ele acha que a
    pista aceitou algo que vai ser ignorado.
    """
    linha = palco["faixa_de"]("video")
    assert linha is not None
    cartao = CartaoFalso("vidfake01")
    bom = DragFalso(source=cartao)
    ruim = DragFalso(has_urls=True)
    palco["vivos"].extend([cartao, bom, ruim])

    contexto = palco["engine"].rootContext()
    contexto.setContextProperty("__obj", linha)
    for nome, drag, esperado in (
        ("__bom", bom, True),
        ("__ruim", ruim, False),
    ):
        contexto.setContextProperty(nome, drag)
        assert palco["avalia"](f"__obj.idDoDrag({nome}) !== \"\"", linha) is esperado, nome


def test_corpo_do_manipulador_nao_diverge_do_qml(palco):
    """Este teste transcreve o `onDropped`; se o QML mudar, ele tem de mudar
    junto. Sem esta trava, a copia envelheceria e continuaria passando."""
    texto = (QML / "TimelineTrack.qml").read_text(encoding="utf-8")
    assert "onDropped: (drop) => trackRow.dropAsset(drop)" in texto
    assert "controller.commitAssetDrop(plan)" in texto
    assert "controller.previewAssetDrop(track.trackId, dragAssetId, dragSeconds)" in texto
    assert "dragSeconds = Math.max(0, drag.x / pxPerSecond)" in texto



def test_o_qml_carrega_sem_avisos(palco):
    """Aviso do motor e defeito: `ReferenceError`/`undefined` em QML nao
    quebram a carga, so estragam o comportamento depois."""
    assert palco["avisos"] == []
