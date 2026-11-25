"""Item 76: o navegador de efeitos na UI REAL.

Os testes de controller provam que a biblioteca chega; este prova que o
USUARIO TEM O PAINEL -- os seis separadores do plano, a busca instantanea, o
clique que aplica no clipe e a estrela que marca favorito.

Mesmo padrao de `test_effect_stack_qml.py`: janela de verdade, itens achados
na arvore VISUAL, e os manipuladores acionados EMITINDO os proprios sinais
(`__alvo.clicked(null)` no MouseArea, `__alvo.clicked()` no Button).

Custa segundos: fica na suite COMPLETA.
"""

from __future__ import annotations

import json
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
QtQml = pytest.importorskip("PySide6.QtQml")
QtQuick = pytest.importorskip("PySide6.QtQuick")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402

QQuickStyle.setStyle("Fusion")

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from desktop.controllers.copilot_controller import CopilotController  # noqa: E402
from desktop.controllers.export_controller import ExportController  # noqa: E402
from desktop.controllers.grade_controller import GradeController  # noqa: E402
from desktop.controllers.jobs_controller import JobsController  # noqa: E402
from desktop.controllers.media_controller import MediaController  # noqa: E402
from desktop.controllers.multicam_controller import MulticamController  # noqa: E402
from desktop.controllers.player_controller import PlayerController  # noqa: E402
from desktop.controllers.project_controller import ProjectController  # noqa: E402
from desktop.controllers.settings_controller import SettingsController  # noqa: E402
from desktop.controllers.timeline_controller import TimelineController  # noqa: E402
from editor_core.grade_graph import GRADE_PRESETS  # noqa: E402
from editor_suite import ProjectCreate  # noqa: E402

ABAS = ("videoEffects", "audioEffects", "transitions", "presets", "favorites", "custom")


def _esperar(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _asset_id(apelido):
    """`_safe_id` exige 8..80 caracteres em [A-Za-z0-9_-]."""
    return f"fake{apelido}".ljust(8, "0")


def _injetar_video(suite, project_id, apelido="vidnav", duration=6.0):
    """Poe um video no projeto sem passar pelo FFmpeg (nao ha arquivo real).

    O teste de transicao precisa de um clipe de VIDEO: a ponte recusa
    transicao em clipe de texto ("Transicao so vale em clipe de video"), e
    com o clipe de texto o teste acusaria o produto por uma regra que esta
    certa.
    """
    asset_id = _asset_id(apelido)
    caminho = suite.projects_root / project_id / "project.json"
    projeto = json.loads(caminho.read_text(encoding="utf-8"))
    projeto.setdefault("assets", []).append(
        {"assetId": asset_id, "kind": "video", "duration": duration, "name": "fake.mp4"}
    )
    caminho.write_text(json.dumps(projeto), encoding="utf-8")
    return asset_id


@pytest.fixture()
def palco(tmp_path):
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
    suite = create_suite(tmp_path / "editor_suite")
    projeto = suite.create_project(ProjectCreate(name="NAV"))
    projects = ProjectController(suite)
    projects.openProject(projeto["projectId"])
    media = MediaController(suite)
    media.setProjectId(projeto["projectId"])
    timeline = TimelineController(suite)
    timeline.setProjectId(projeto["projectId"])
    grade = GradeController(suite)
    grade.setProjectId(projeto["projectId"])
    # DOIS clipes de video: o segundo e o que fica selecionado. Transicao no
    # primeiro clipe da faixa e recusada (nao ha o que misturar antes), e o
    # navegador tem de funcionar no caso que o usuario ve.
    asset = _injetar_video(suite, projeto["projectId"])
    assert timeline.addClipFromAsset("video", asset, 0.0) is True
    assert timeline.addClipFromAsset("video", asset, 6.0) is True
    clipes = [
        c
        for t in timeline.property("tracks")
        if t["trackId"] == "video"
        for c in t["clips"]
    ]
    assert len(clipes) == 2, clipes
    clip_id = clipes[-1]["clipId"]
    timeline.selectClip(clip_id)

    engine = QtQml.QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("projectController", projects)
    ctx.setContextProperty("mediaController", media)
    ctx.setContextProperty("playerController", PlayerController())
    ctx.setContextProperty("timelineController", timeline)
    ctx.setContextProperty("gradeController", grade)
    ctx.setContextProperty("multicamController", MulticamController(suite))
    ctx.setContextProperty("exportController", ExportController(suite))
    ctx.setContextProperty("copilotController", CopilotController(suite))
    ctx.setContextProperty("jobsController", JobsController(suite))
    ctx.setContextProperty("settingsController", SettingsController())
    engine.load(str(REPO_ROOT / "desktop" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        shutdown_suite(suite)
        pytest.fail("Main.qml nao carregou (o navegador de efeitos quebrou o QML)")
    win = engine.rootObjects()[0]
    _esperar(900)
    dados = {
        "app": app, "suite": suite, "engine": engine, "win": win,
        "timeline": timeline, "grade": grade, "clip_id": clip_id,
        "pid": projeto["projectId"],
    }
    _abrir_navegador(dados)
    yield dados
    shutdown_suite(suite)


# ---------------------------------------------------------------------------
# Achar itens na arvore VISUAL (Repeater/ListView nao sao alcancados por
# findChildren, e `Repeater.itemAt(i)` devolve None no PySide6).
# ---------------------------------------------------------------------------


def _visuais(item):
    achados = []
    try:
        filhos = item.childItems()
    except AttributeError:
        return achados
    for filho in filhos:
        achados.append(filho)
        achados.extend(_visuais(filho))
    return achados


def _achar(palco, nome):
    for filho in _visuais(palco["win"].contentItem()):
        try:
            if filho.objectName() == nome:
                return filho
        except RuntimeError:
            continue
    return None


def _tem_clicked(item):
    """Tipo de QML nao carrega o nome da classe C++: comparar assinatura."""
    mo = item.metaObject()
    for i in range(mo.methodOffset(), mo.methodCount()):
        assinatura = bytes(mo.method(i).methodSignature()).decode(errors="replace")
        if assinatura.startswith("clicked("):
            return True
    return False


def _area_de_clique(alvo):
    """O MouseArea do PROPRIO alvo, nao o de dentro dele.

    A linha do navegador tem dois: o da estrela (dentro do RowLayout) e o da
    linha (filho direto do delegate). Procurar em profundidade acha a estrela
    primeiro e o clique marcaria favorito em vez de aplicar o efeito -- o
    teste acusaria o produto por um erro do proprio teste.
    """
    try:
        filhos = list(alvo.childItems())
    except AttributeError:
        return None
    for filho in filhos:  # filhos DIRETOS primeiro
        if _tem_clicked(filho):
            return filho
    for filho in filhos:  # so depois a descendencia
        achado = _area_de_clique(filho)
        if achado is not None:
            return achado
    return None


def _avaliar(palco, item, expr):
    ctx = palco["engine"].rootContext()
    ctx.setContextProperty("__alvo", item)
    expressao = QtQml.QQmlExpression(ctx, item, expr)
    valor = expressao.evaluate()
    if isinstance(valor, tuple):
        valor = valor[0]
    assert not expressao.hasError(), expressao.error().toString()
    return valor


def _abrir_navegador(palco):
    """A 4a aba do painel de Ferramentas. Sem isto o StackLayout nao a dispoe."""
    _avaliar(palco, palco["win"], "abaFerramentas = 3")
    _esperar(300)


def _painel(palco):
    painel = _achar(palco, "navegadorEfeitos")
    assert painel is not None, "o navegador nao esta na janela"
    return painel


def _buscar(palco, termo):
    painel = _painel(palco)
    _avaliar(palco, painel, f"busca = {termo!r}")
    _esperar(250)


def _ir_para(palco, aba):
    painel = _painel(palco)
    _avaliar(palco, painel, f"aba = {aba!r}")
    _esperar(250)


def _contagem(palco):
    lista = _achar(palco, "browserLista")
    assert lista is not None
    return lista.property("count")


# ---------------------------------------------------------------------------
# O painel existe e tem os seis separadores do plano
# ---------------------------------------------------------------------------


def test_o_navegador_esta_na_janela(palco):
    assert _painel(palco) is not None
    assert _achar(palco, "browserBusca") is not None
    assert _achar(palco, "browserLista") is not None


def test_os_seis_separadores_do_plano_existem(palco):
    for aba in ABAS:
        assert _achar(palco, f"browserAba_{aba}") is not None, f"falta o separador {aba}"


def test_o_catalogo_de_efeitos_chega_a_lista(palco):
    assert _contagem(palco) == 64, "a lista de efeitos de video nao esta completa"


def test_as_transicoes_chegam_a_lista(palco):
    _ir_para(palco, "transitions")
    assert _contagem(palco) == 41


def test_os_presets_de_fabrica_chegam_a_lista(palco):
    _ir_para(palco, "presets")
    assert _contagem(palco) == 21


def test_a_aba_de_audio_tem_os_dezoito_do_plano(palco):
    """Item 61: a aba deixou de estar vazia -- os dezoito efeitos chegaram."""
    _ir_para(palco, "audioEffects")
    assert _contagem(palco) == 18


def test_a_aba_de_audio_ainda_avisa_o_que_falta(palco):
    """Os itens 62-67 nao entraram: sem a nota o usuario procuraria o que nao existe."""
    _ir_para(palco, "audioEffects")
    nota = _achar(palco, "browserNota")
    assert nota is not None
    assert nota.property("visible") is True
    assert "62-67" in nota.property("text")


def test_clicar_num_efeito_de_audio_poe_na_cadeia_do_clipe(palco):
    _ir_para(palco, "audioEffects")
    _buscar(palco, "compressor multibanda")
    linha = _achar(palco, "browserItem_multiband_compressor")
    assert linha is not None, "a linha do efeito de audio nao esta na lista"
    area = _area_de_clique(linha)
    _avisar = _achar(palco, "browserAviso")
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    cadeia = palco["timeline"].audioEffectStack(palco["clip_id"])
    assert [e["type"] for e in cadeia] == ["multiband_compressor"], (_avisar.property("text"), cadeia)
    # E o efeito ja entra com os parametros padrao preenchidos.
    assert cadeia[0]["params"]["corte"] == 500


def test_a_estrela_de_um_efeito_de_audio_guarda_na_gaveta_certa(palco):
    _ir_para(palco, "audioEffects")
    _buscar(palco, "limitador")
    estrela = _achar(palco, "browserFav_limiter")
    assert estrela is not None
    area = _area_de_clique(estrela)
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    favoritos = palco["suite"].list_favorites()
    assert favoritos["audioEffect"] == ["limiter"], favoritos
    assert favoritos["effect"] == [], favoritos


# ---------------------------------------------------------------------------
# Busca instantanea
# ---------------------------------------------------------------------------


def test_a_busca_filtra_na_hora(palco):
    assert _contagem(palco) == 64
    _buscar(palco, "pixelate")
    assert _contagem(palco) == 1
    # A busca vale pelo rotulo tambem, nao so pelo id.
    _buscar(palco, "desfoque")
    assert _contagem(palco) >= 1
    _buscar(palco, "")
    assert _contagem(palco) == 64


def test_busca_sem_resultado_avisa(palco):
    _buscar(palco, "zzzznaoexiste")
    assert _contagem(palco) == 0
    vazio = _achar(palco, "browserVazio")
    assert vazio is not None
    assert vazio.property("visible") is True


# ---------------------------------------------------------------------------
# Aplicar no clipe
# ---------------------------------------------------------------------------


def test_clicar_num_efeito_aplica_no_clipe(palco):
    _buscar(palco, "pixelate")
    linha = _achar(palco, "browserItem_pixelate")
    assert linha is not None, "a linha do efeito nao esta na lista"
    area = _area_de_clique(linha)
    assert area is not None
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    pilha = palco["timeline"].effectStack(palco["clip_id"])
    assert [e["type"] for e in pilha] == ["pixelate"]


def test_clicar_numa_transicao_aplica_no_clipe(palco):
    _ir_para(palco, "transitions")
    _buscar(palco, "cross_dissolve")
    linha = _achar(palco, "browserItem_cross_dissolve")
    assert linha is not None
    area = _area_de_clique(linha)
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    guardada = palco["timeline"].clipTransition(palco["clip_id"])
    assert guardada["type"] == "cross_dissolve"


def test_clicar_num_preset_de_efeito_aplica_no_clipe(palco):
    _ir_para(palco, "presets")
    _buscar(palco, "pixelizar")
    linha = _achar(palco, "browserItem_pixelizar")
    assert linha is not None
    area = _area_de_clique(linha)
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    pilha = palco["timeline"].effectStack(palco["clip_id"])
    assert [e["type"] for e in pilha] == ["pixelate"]


def test_preset_de_cor_vai_para_a_camada_de_cor(palco):
    """O preset de cor e do PROJETO: o navegador tem de saber a que porta bater.

    Nao ha chave "preset" guardada: escolher um preset EXPANDE os valores nos
    campos e liga a camada. Afirmar sobre os campos prova o efeito real, nao
    um rotulo.
    """
    _ir_para(palco, "presets")
    _buscar(palco, "Cinema")
    linha = _achar(palco, "browserItem_cor_cinema")
    assert linha is not None
    area = _area_de_clique(linha)
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    camada = palco["suite"].get_project(palco["pid"])["grade"]
    assert camada["enabled"] is True
    for campo, valor in GRADE_PRESETS["cinema"].items():
        assert camada[campo] == pytest.approx(valor), campo


def test_sem_clipe_selecionado_o_navegador_avisa(palco):
    palco["timeline"].clearSelection()
    _esperar(200)
    _buscar(palco, "pixelate")
    linha = _achar(palco, "browserItem_pixelate")
    area = _area_de_clique(linha)
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(250)
    aviso = _achar(palco, "browserAviso")
    assert aviso is not None
    assert aviso.property("visible") is True
    assert "clipe" in aviso.property("text")


# ---------------------------------------------------------------------------
# Favoritos
# ---------------------------------------------------------------------------


def test_a_estrela_marca_e_desmarca(palco):
    _buscar(palco, "pixelate")
    estrela = _achar(palco, "browserFav_pixelate")
    assert estrela is not None
    area = _area_de_clique(estrela)
    assert area is not None
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    assert palco["suite"].list_favorites()["effect"] == ["pixelate"]
    # Desmarcar pelo mesmo botao.
    estrela = _achar(palco, "browserFav_pixelate")
    area = _area_de_clique(estrela)
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    assert palco["suite"].list_favorites()["effect"] == []


def test_a_estrela_de_um_preset_guarda_na_gaveta_de_preset(palco):
    """A estrela tem de usar o TIPO do item, nao "effect" fixo.

    Se ela chamasse `toggleFavorite("effect", id)` o preset cairia na gaveta
    errada -- e o favorito apareceria como efeito orfao, com a mesma
    contagem na lista. Contagem nao pega isso; a gaveta pega.
    """
    _ir_para(palco, "presets")
    _buscar(palco, "pixelizar")
    estrela = _achar(palco, "browserFav_pixelizar")
    assert estrela is not None
    area = _area_de_clique(estrela)
    _avaliar(palco, area, "(function(){ __alvo.clicked(null); return 1; })()")
    _esperar(300)
    favoritos = palco["suite"].list_favorites()
    assert favoritos["preset"] == ["pixelizar"], favoritos
    assert favoritos["effect"] == [], favoritos


def test_a_aba_de_favoritos_mostra_o_que_foi_marcado(palco):
    _ir_para(palco, "favorites")
    assert _contagem(palco) == 0
    # Pelo CONTROLADOR, nao pela suite: e o controlador que emite o aviso de
    # mudanca que faz o QML reler a biblioteca.
    palco["timeline"].toggleFavorite("effect", "pixelate")
    palco["timeline"].toggleFavorite("transition", "cross_dissolve")
    _esperar(300)
    assert _contagem(palco) == 2


def test_a_aba_de_favoritos_separa_os_tipos(palco):
    """Favoritos mistura efeito, transicao e preset: o item diz qual e."""
    palco["timeline"].toggleFavorite("effect", "pixelate")
    palco["timeline"].toggleFavorite("preset", "pixelizar")
    _ir_para(palco, "favorites")
    assert _contagem(palco) == 2
    assert _achar(palco, "browserItem_pixelate") is not None
    assert _achar(palco, "browserItem_pixelizar") is not None


def test_favorito_que_nao_existe_mais_aparece_riscado(palco):
    """Some-lo seria pior: o usuario veria o favorito evaporar sem explicacao."""
    palco["timeline"].toggleFavorite("effect", "efeito_que_sumiu")
    _ir_para(palco, "favorites")
    assert _contagem(palco) == 1
    linha = _achar(palco, "browserItem_efeito_que_sumiu")
    assert linha is not None, "o favorito orfao sumiu da lista"
    assert linha.property("opacity") < 1.0, "nao esta marcado como indisponivel"


# ---------------------------------------------------------------------------
# Salvar a pilha como preset pelo painel
# ---------------------------------------------------------------------------


def test_salvar_a_pilha_como_preset_pelo_painel(palco):
    timeline = palco["timeline"]
    timeline.addRegistryEffect(palco["clip_id"], "pixelate")
    _esperar(250)
    painel = _painel(palco)
    # Escreve na FONTE do texto (nomePreset), nao no TextField: atribuir ao
    # `text` de um campo ligado a um binding QUEBRA o binding.
    _avaliar(palco, painel, "nomePreset = 'Meu look do painel'")
    _esperar(200)
    botao = _achar(palco, "browserSalvar")
    assert botao is not None
    _avaliar(palco, botao, "(function(){ __alvo.clicked(); return 1; })()")
    _esperar(400)
    nomes = [p["label"] for p in palco["suite"].list_presets()["presets"]]
    assert "Meu look do painel" in nomes, nomes
    # E o painel ja leva o usuario para "Meus".
    assert painel.property("aba") == "custom"


def test_os_botoes_de_compartilhar_estao_no_painel(palco):
    assert _achar(palco, "browserExportar") is not None
    assert _achar(palco, "browserImportar") is not None

