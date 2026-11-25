"""SetupWizard — deteccao automatica da IA local (suite rapida, sem rede).

O assistente nao pode pedir para o cliente DIGITAR o nome do modelo: ele
varre as portas locais, lista o que achou e deixa ESCOLHER. Este modulo
instancia o QML de verdade (num QQuickWindow offscreen) com um controller
falso e confere o que sai salvo.

Cobre tambem o contrato de `_probe_port`, que e a fonte desses dados:
`models` traz o id CRU (o que o servidor aceita em `chat/completions`) e
`modelLabels` traz o nome bonito para a tela. Num llama.cpp o id e o
caminho completo do `.gguf` — salvar o nome curto quebraria o chat.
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

QtCore = pytest.importorskip("PySide6.QtCore")
QtGui = pytest.importorskip("PySide6.QtGui")
QtQml = pytest.importorskip("PySide6.QtQml")
QtQuick = pytest.importorskip("PySide6.QtQuick")
QtQuickControls2 = pytest.importorskip("PySide6.QtQuickControls2")

# Igual ao app real (`desktop/window.py`), e no IMPORT de proposito: o style e
# travado no primeiro engine que carrega QtQuick.Controls, e o pytest importa
# todos os modulos antes de rodar o primeiro teste. Com o style nativo do
# Windows o `background`/`contentItem` customizado e simplesmente ignorado —
# o QML compila, o teste "passa" e a tela sai descaracterizada no EXE.
QtQuickControls2.QQuickStyle.setStyle("Fusion")

QML_WIZARD = REPO_ROOT / "desktop" / "qml" / "SetupWizard.qml"

# O id real que o llama.cpp da maquina do usuario devolve em `/v1/models`.
CAMINHO_GGUF = (
    r"C:\ARMS_Models\Gemma-4-26B-A4B-Abliterated-IQ3_S"
    r"\Gemma-4-26B-A4B-Abliterated.i1-IQ3_S.gguf"
)
ROTULO_GGUF = "Gemma-4-26B-A4B-Abliterated.i1-IQ3_S"


# ---------------------------------------------------------------------------
# Controller falso: mesma superficie do SettingsController, sem tocar em disco.
# ---------------------------------------------------------------------------
def _fazer_fake(servers=None, catalogo=None, modelos_livres=None, ai=None):
    QtCore_ = QtCore

    class FakeSettings(QtCore_.QObject):
        errorOccurred = QtCore_.Signal(str)
        settingsChanged = QtCore_.Signal()

        def __init__(self):
            super().__init__()
            self.servers = list(servers or [])
            self.catalogo = list(catalogo or [])
            self.modelos_livres = list(modelos_livres or ["m1", "m2"])
            self.ai = dict(ai or {"mode": "local", "provider": "ollama", "model": ""})
            self.salvo = None
            self.detect_calls = 0

        @QtCore_.Slot(result="QVariantMap")
        def currentSettings(self):
            return {"ai": dict(self.ai)}

        @QtCore_.Slot(result="QVariantList")
        def providerCatalog(self):
            return list(self.catalogo)

        @QtCore_.Slot(result="QVariantMap")
        def storageInfo(self):
            return {"editorData": "C:/dados", "config": "C:/config.json", "logs": "C:/logs"}

        @QtCore_.Slot(str, str, str, float, result=bool)
        def saveMedia(self, container, encoder, resolution, fps):
            return True

        @QtCore_.Slot(int, result="QVariantList")
        def detectLocalServers(self, timeout_ms=2000):
            self.detect_calls += 1
            return list(self.servers)

        @QtCore_.Slot(str, str, str, result="QVariantList")
        def listModels(self, provider, base_url, api_key):
            return list(self.modelos_livres)

        @QtCore_.Slot(str, str, str, str, str, result=bool)
        def saveAi(self, mode, provider, base_url, api_key, model):
            self.salvo = {
                "mode": mode,
                "provider": provider,
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
            }
            return True

    return FakeSettings()


def _catalogo_falso():
    return [
        {
            "id": "ollama",
            "label": "Ollama (local, na sua placa de vídeo)",
            "kind": "local",
            "baseUrl": "http://127.0.0.1:11434",
            "models": [],
            "needsKey": False,
            "note": "Roda na sua GPU.",
            "free": False,
            "freeNote": "",
            "keyUrl": "",
        },
        {
            "id": "local-openai",
            "label": "Servidor local (llama.cpp / Hermes / KoboldCpp)",
            "kind": "local",
            "baseUrl": "http://127.0.0.1:8080/v1",
            "models": [],
            "needsKey": False,
            "note": "Qualquer servidor local com a API da OpenAI.",
            "free": False,
            "freeNote": "",
            "keyUrl": "",
        },
        {
            "id": "groq",
            "label": "Groq — grátis e o mais rápido",
            "kind": "cloud",
            "baseUrl": "https://api.groq.com/openai/v1",
            "models": ["llama-3.3-70b-versatile"],
            "needsKey": True,
            "note": "Rápido e com tier gratuito.",
            "free": True,
            "freeNote": "Tier gratuito generoso.",
            "keyUrl": "https://console.groq.com/keys",
        },
    ]


def _servidor_8080():
    return {
        "provider": "local-openai",
        "baseUrl": "http://127.0.0.1:8080/v1",
        "models": [CAMINHO_GGUF],
        "modelLabels": [ROTULO_GGUF],
        "label": "Servidor OpenAI-compatível na porta 8080",
    }


def _servidor_ollama_vazio():
    return {
        "provider": "ollama",
        "baseUrl": "http://127.0.0.1:11434",
        "models": [],
        "modelLabels": [],
        "label": "Ollama na porta 11434",
    }


# ---------------------------------------------------------------------------
# Infra do teste: app Qt + janela offscreen (o Dialog precisa de uma janela).
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def app_qt():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])


@pytest.fixture(scope="module")
def motor(app_qt):
    return QtQml.QQmlApplicationEngine()


class Bancada:
    """Wizard instanciado, com o controller falso a mao."""

    def __init__(self, motor, ctl, qml="SetupWizard.qml"):
        self.ctl = ctl
        self.avisos = []
        motor.warnings.connect(lambda lista: self.avisos.extend(w.toString() for w in lista))

        self.janela = QtQuick.QQuickWindow()
        self.janela.resize(900, 800)
        self.janela.show()

        caminho = REPO_ROOT / "desktop" / "qml" / qml
        # O componente PRECISA ficar vivo: e ele que mantem o objeto criado.
        self.componente = QtQml.QQmlComponent(motor, QtCore.QUrl.fromLocalFile(str(caminho)))
        assert self.componente.status() == QtQml.QQmlComponent.Status.Ready, [
            e.toString() for e in self.componente.errors()
        ]
        self.wizard = self.componente.createWithInitialProperties({"controller": ctl})
        assert self.wizard is not None, [e.toString() for e in self.componente.errors()]
        self.wizard.setProperty("parent", self.janela.contentItem())
        self.wizard.open()
        self.rodar(400)

    def rodar(self, ms):
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def esperar(self, predicado, timeout_ms=5000):
        """Processa eventos ate o predicado valer.

        Sob carga (xdist), 400 ms fixos no __init__ nao bastam para o QML
        popular a lista de modelos; a espera determinista evita o flake.
        """
        import time

        limite = time.monotonic() + timeout_ms / 1000.0
        while time.monotonic() < limite:
            if predicado():
                return True
            self.rodar(50)
        return predicado()

    def prop(self, nome):
        valor = self.wizard.property(nome)
        if isinstance(valor, QtQml.QJSValue):
            return valor.toVariant()
        return valor

    def chamar(self, nome, *args):
        """Chama uma funcao JS declarada no QML."""
        meta = self.wizard.metaObject()
        for i in range(meta.methodOffset(), meta.methodCount()):
            m = meta.method(i)
            if m.name() == nome:
                ret = QtCore.QMetaObject.invokeMethod(self.wizard, nome, QtCore.Qt.DirectConnection)
                return ret
        raise AssertionError(f"funcao {nome} nao existe no wizard")

    def fechar(self):
        self.wizard.setProperty("visible", False)
        self.janela.close()


@pytest.fixture
def bancada(motor):
    abertas = []

    def abrir(ctl, qml="SetupWizard.qml"):
        b = Bancada(motor, ctl, qml)
        abertas.append(b)
        return b

    yield abrir
    for b in abertas:
        b.fechar()


# ---------------------------------------------------------------------------
# QML: a tela em si
# ---------------------------------------------------------------------------
def test_qml_compila(app_qt):
    """Erro de QML derruba a janela inteira: tem de compilar limpo."""
    motor = QtQml.QQmlApplicationEngine()
    for nome in ("SetupWizard.qml", "Settings.qml"):
        caminho = REPO_ROOT / "desktop" / "qml" / nome
        componente = QtQml.QQmlComponent(motor, QtCore.QUrl.fromLocalFile(str(caminho)))
        erros = [e.toString() for e in componente.errors()]
        assert componente.status() == QtQml.QQmlComponent.Status.Ready, (nome, erros)


def test_settings_tambem_detecta_e_escolhe(bancada):
    """A tela de Configuracoes tinha o mesmo defeito: provedor/modelo digitados."""
    ctl = _fazer_fake(
        servers=[_servidor_8080()],
        catalogo=_catalogo_falso(),
        ai={"mode": "local", "provider": "local-openai", "model": CAMINHO_GGUF},
    )
    b = bancada(ctl, qml="Settings.qml")
    assert b.esperar(lambda: b.prop("modelIndex") == 0), b.prop("modelLabels")
    assert b.prop("serverIndex") == 0
    assert b.prop("modelLabels") == [ROTULO_GGUF]
    assert b.prop("modelIndex") == 0
    b.chamar("salvarIa")
    assert ctl.salvo["model"] == CAMINHO_GGUF
    assert ctl.salvo["provider"] == "local-openai"
    assert b.avisos == [], b.avisos


def test_detecta_servidores_e_prefere_o_que_tem_modelo(bancada):
    """Abre ja procurando: sem isso o cliente teria de saber a porta de cor."""
    ctl = _fazer_fake(
        servers=[_servidor_ollama_vazio(), _servidor_8080()],
        catalogo=_catalogo_falso(),
    )
    b = bancada(ctl)
    assert ctl.detect_calls >= 1
    assert b.esperar(lambda: len(b.prop("servers")) == 2 and b.prop("modelIndex") == 0)
    assert len(b.prop("servers")) == 2
    # O Ollama vazio vem primeiro na lista, mas a escolha cai no 8080.
    assert b.prop("serverIndex") == 1
    assert b.prop("modelLabels") == [ROTULO_GGUF]
    assert b.prop("modelIndex") == 0
    assert b.avisos == [], b.avisos


def test_salva_o_id_cru_do_servidor(bancada):
    """O que vai para o config e o id do servidor, nao o rotulo da tela."""
    ctl = _fazer_fake(servers=[_servidor_8080()], catalogo=_catalogo_falso())
    b = bancada(ctl)
    b.chamar("save")
    assert ctl.salvo is not None
    assert ctl.salvo["mode"] == "local"
    assert ctl.salvo["provider"] == "local-openai"
    assert ctl.salvo["base_url"] == "http://127.0.0.1:8080/v1"
    assert ctl.salvo["model"] == CAMINHO_GGUF
    assert ctl.salvo["model"] != ROTULO_GGUF


def test_servidor_vazio_explica_o_que_falta(bancada):
    """Ollama vivo e sem modelo e o caso mais comum — nao pode ser 'nada achado'."""
    ctl = _fazer_fake(servers=[_servidor_ollama_vazio()], catalogo=_catalogo_falso())
    b = bancada(ctl)
    assert b.prop("serverIndex") == 0
    assert b.prop("modelIndex") == -1
    assert "modelo" in b.prop("status").lower()


def test_sem_servidor_ensina_o_caminho(bancada):
    ctl = _fazer_fake(servers=[], catalogo=_catalogo_falso())
    b = bancada(ctl)
    assert b.prop("servers") == []
    assert b.prop("serverIndex") == -1
    texto = b.prop("status").lower()
    assert "ollama" in texto and "llama.cpp" in texto


def test_nao_salva_sem_servidor(bancada):
    ctl = _fazer_fake(servers=[], catalogo=_catalogo_falso())
    b = bancada(ctl)
    b.chamar("save")
    assert ctl.salvo is None
    assert b.prop("error") != ""


def test_modo_nuvem_so_lista_provedor_de_nuvem(bancada):
    ctl = _fazer_fake(
        servers=[],
        catalogo=_catalogo_falso(),
        ai={"mode": "cloud", "provider": "groq", "model": ""},
    )
    b = bancada(ctl)
    nuvem = b.prop("cloudProviders")
    assert [p["id"] for p in nuvem] == ["groq"]
    assert b.prop("cloudProviderIndex") == 0
    assert b.prop("cloudList") == ["llama-3.3-70b-versatile"]
    assert ctl.detect_calls == 0  # em nuvem nao varre porta local


def test_modo_sem_ia_nao_sonda_nada(bancada):
    ctl = _fazer_fake(servers=[], catalogo=_catalogo_falso(), ai={"mode": "none"})
    b = bancada(ctl)
    assert ctl.detect_calls == 0
    assert b.prop("error") == ""


def test_switching_to_no_ai_cancels_the_pending_local_probe(bancada):
    ctl = _fazer_fake(servers=[], catalogo=_catalogo_falso(), ai={"mode": "local"})
    b = bancada(ctl)
    b.wizard.close()
    b.rodar(250)
    before = ctl.detect_calls
    def choose_none():
        expression = QtQml.QQmlExpression(QtQml.QQmlEngine.contextForObject(b.wizard), b.wizard, "setMode('none')")
        expression.evaluate()
        assert not expression.hasError()
    b.wizard.opened.connect(choose_none)
    try:
        b.wizard.open()
        b.rodar(450)
        assert b.prop('mode') == 'none'
        assert ctl.detect_calls == before
    finally:
        b.wizard.opened.disconnect(choose_none)


def test_restaura_modelo_ja_salvo(bancada):
    """Reabrir o assistente nao pode perder o modelo que ja estava funcionando."""
    ctl = _fazer_fake(
        servers=[_servidor_8080()],
        catalogo=_catalogo_falso(),
        ai={"mode": "local", "provider": "local-openai", "model": CAMINHO_GGUF},
    )
    b = bancada(ctl)
    assert b.prop("modelIndex") == 0
    b.chamar("save")
    assert ctl.salvo["model"] == CAMINHO_GGUF


# ---------------------------------------------------------------------------
# Backend: o contrato de `_probe_port`
# ---------------------------------------------------------------------------
def _fake_http(rotas):
    """`rotas` mapeia sufixo -> payload; sufixo ausente levanta OFFLINE."""
    import providers

    chamadas = []

    def fake(url, payload=None, headers=None, method=None, timeout=2):
        chamadas.append(url)
        for sufixo, resposta in rotas.items():
            if url.endswith(sufixo):
                return resposta
        raise providers.ProviderError("OFFLINE", "nao respondeu", url)

    return fake, chamadas


def test_probe_port_separa_id_cru_de_rotulo(monkeypatch):
    import providers

    fake, _ = _fake_http({"/v1/models": {"data": [{"id": CAMINHO_GGUF}]}})
    monkeypatch.setattr(providers, "_http_json", fake)
    s = providers._probe_port(8080, 2)
    assert s["provider"] == "local-openai"
    assert s["baseUrl"] == "http://127.0.0.1:8080/v1"
    assert s["models"] == [CAMINHO_GGUF]
    assert s["modelLabels"] == [ROTULO_GGUF]


def test_ollama_vazio_nao_vira_local_openai(monkeypatch):
    """O Ollama tambem atende `/v1/models`; rotular a porta como local-openai seria falso."""
    import providers

    fake, chamadas = _fake_http({"/api/tags": {"models": []}, "/v1/models": {"data": [{"id": "x"}]}})
    monkeypatch.setattr(providers, "_http_json", fake)
    assert providers._probe_port(11434, 2) is None
    assert not any(u.endswith("/v1/models") for u in chamadas)


def test_ollama_vazio_aparece_com_include_empty(monkeypatch):
    import providers

    fake, _ = _fake_http({"/api/tags": {"models": []}})
    monkeypatch.setattr(providers, "_http_json", fake)
    s = providers._probe_port(11434, 2, include_empty=True)
    assert s["provider"] == "ollama"
    assert s["models"] == []
    assert s["modelLabels"] == []
    assert "11434" in s["label"]


def test_ollama_com_modelo_usa_o_proprio_nome(monkeypatch):
    """No Ollama o id ja e legivel: rotulo e id coincidem."""
    import providers

    fake, _ = _fake_http({"/api/tags": {"models": [{"name": "qwen3:4b"}, {"name": "llama3:8b"}]}})
    monkeypatch.setattr(providers, "_http_json", fake)
    s = providers._probe_port(11434, 2)
    assert s["models"] == ["llama3:8b", "qwen3:4b"]
    assert s["modelLabels"] == s["models"]


def test_probe_port_sem_servidor(monkeypatch):
    import providers

    fake, _ = _fake_http({})
    monkeypatch.setattr(providers, "_http_json", fake)
    assert providers._probe_port(9999, 2) is None
