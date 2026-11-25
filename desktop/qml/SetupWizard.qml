import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Assistente de instalacao (FASE 3).
//
// Regra desta tela: o cliente ESCOLHE, nao digita. O assistente varre as
// portas locais, lista o que achou e oferece os modelos que o servidor
// informou. Campo de texto livre so aparece como ultimo recurso, escondido
// atras de "informar o endereco manualmente".
//
// Todo o QML fala SOMENTE com `wizard.controller` (secao 120 do plano).
Dialog {
    id: wizard
    required property var controller
    title: "Bem-vindo ao Pemara Video Studio"
    modal: true
    standardButtons: Dialog.NoButton
    closePolicy: Popup.NoAutoClose
    width: 640
    height: 660
    padding: 0

    // ---- Paleta ---------------------------------------------------------
    // Aponta para o tema da marca. Estes nomes ficaram da versao clara; em vez
    // de reescrever o arquivo inteiro, as constantes passaram a ser apelidos.
    readonly property color cText: Theme.text
    readonly property color cMuted: Theme.muted
    readonly property color cLine: Theme.lineSoft
    readonly property color cPanel: Theme.surface2
    readonly property color cAccent: Theme.accent
    readonly property color cAccentSoft: Theme.accentSoft
    readonly property color cOk: Theme.green
    readonly property color cWarn: Theme.yellow
    readonly property color cErr: Theme.red

    // ---- Estado ---------------------------------------------------------
    property string mode: "local"
    property bool busy: false
    property string status: ""
    property string error: ""

    property var servers: []
    property int serverIndex: -1

    property var modelIds: []
    property var modelLabels: []
    property int modelIndex: -1

    property bool manual: false
    property string savedModel: ""

    property var providerList: []
    property int cloudProviderIndex: 0
    property var cloudList: []
    property int cloudIndex: -1

    readonly property var cloudProviders: wizard.providerList.filter(
        function (p) { return p.kind !== "local"; })
    readonly property var currentServer: (wizard.serverIndex >= 0
        && wizard.serverIndex < wizard.servers.length)
        ? wizard.servers[wizard.serverIndex] : null
    readonly property var currentCloud: (wizard.cloudProviderIndex >= 0
        && wizard.cloudProviderIndex < wizard.cloudProviders.length)
        ? wizard.cloudProviders[wizard.cloudProviderIndex] : null

    background: Rectangle {
        color: Theme.surface
        radius: Theme.radius
        border.width: 1
        border.color: Theme.line
    }

    // =====================================================================
    // Funcoes
    // =====================================================================

    // Mesma regra do `_short_model_name` do nucleo: tira pasta e `.gguf`.
    function shortName(raw) {
        var s = String(raw || "").replace(/\\/g, "/");
        var i = s.lastIndexOf("/");
        if (i >= 0)
            s = s.substring(i + 1);
        if (/\.gguf$/i.test(s))
            s = s.substring(0, s.length - 5);
        return s;
    }

    function setMode(novo) {
        wizard.mode = novo;
        wizard.error = "";
        wizard.status = "";
        if (novo !== "local") autoDetectTimer.stop();
        if (novo === "local" && wizard.servers.length === 0)
            autoDetectTimer.start();
    }

    function detect() {
        wizard.busy = true;
        wizard.status = "Procurando servidores de IA nesta máquina…";
        var achados = wizard.controller.detectLocalServers(2500) || [];
        wizard.servers = achados;
        wizard.busy = false;
        // Prefere quem ja tem modelo baixado; so cai no vazio se for o unico.
        var melhor = -1;
        for (var i = 0; i < achados.length; i++) {
            if ((achados[i].models || []).length > 0) { melhor = i; break; }
        }
        if (melhor < 0 && achados.length > 0)
            melhor = 0;
        if (melhor < 0) {
            wizard.selectServer(-1);
            wizard.status = "Nenhum servidor respondeu. Se você usa o Ollama, "
                + "instale e baixe um modelo (`ollama pull qwen3:4b`); se usa "
                + "llama.cpp ou LM Studio, abra o programa e clique em "
                + "\"Procurar de novo\".";
        } else {
            wizard.selectServer(melhor);
        }
    }

    function selectServer(i) {
        wizard.serverIndex = i;
        var s = (i >= 0 && i < wizard.servers.length) ? wizard.servers[i] : null;
        wizard.manual = false;
        wizard.modelIds = s ? (s.models || []) : [];
        wizard.modelLabels = s ? (s.modelLabels || s.models || []) : [];
        var idx = -1;
        if (wizard.modelIds.length > 0) {
            idx = 0;
            if (wizard.savedModel) {
                var k = wizard.modelIds.indexOf(wizard.savedModel);
                if (k >= 0)
                    idx = k;
            }
        }
        wizard.modelIndex = idx;
        if (!s)
            return;
        if (wizard.modelIds.length === 0)
            wizard.status = s.label + " respondeu, mas ainda não tem nenhum modelo baixado.";
        else
            wizard.status = "";
    }

    // Ultimo recurso: o cliente informa o endereco e a gente busca os modelos.
    function searchManual() {
        var base = manualField.text.trim();
        if (base === "") {
            wizard.error = "Informe o endereço do servidor.";
            return;
        }
        wizard.error = "";
        wizard.busy = true;
        var achados = wizard.controller.listModels("local-openai", base, "") || [];
        wizard.busy = false;
        wizard.modelIds = achados;
        wizard.modelLabels = achados.map(wizard.shortName);
        wizard.modelIndex = achados.length > 0 ? 0 : -1;
        wizard.status = achados.length > 0
            ? achados.length + " modelo(s) encontrado(s)."
            : "O servidor respondeu, mas não devolveu nenhum modelo.";
    }

    function refreshCloud() {
        var p = wizard.currentCloud;
        if (!p)
            return;
        wizard.busy = true;
        var achados = wizard.controller.listModels(p.id, p.baseUrl || "", keyField.text) || [];
        wizard.busy = false;
        if (achados.length > 0) {
            wizard.cloudList = achados;
            wizard.cloudIndex = 0;
            wizard.modelIds = achados;
            wizard.modelLabels = achados;
            wizard.status = achados.length + " modelo(s) encontrado(s).";
        } else {
            wizard.status = "O provedor não devolveu modelos. Confira a chave.";
        }
    }

    function loadCloudModels() {
        var p = wizard.currentCloud;
        var lista = p ? (p.models || []) : [];
        wizard.cloudList = lista;
        wizard.cloudIndex = lista.length > 0 ? 0 : -1;
        wizard.modelIds = lista;
        wizard.modelLabels = lista;
        wizard.modelIndex = lista.length > 0 ? 0 : -1;
    }

    function save() {
        wizard.error = "";
        var provider = "ollama";
        var base = "";
        var model = "";

        if (wizard.mode === "local") {
            if (wizard.manual) {
                provider = "local-openai";
                base = manualField.text.trim();
            } else if (wizard.currentServer) {
                provider = wizard.currentServer.provider;
                base = wizard.currentServer.baseUrl;
            }
            if (base === "") {
                wizard.error = "Escolha um servidor encontrado ou informe o endereço.";
                return;
            }
            if (wizard.modelIndex >= 0 && wizard.modelIndex < wizard.modelIds.length)
                model = wizard.modelIds[wizard.modelIndex];
        } else if (wizard.mode === "cloud") {
            var p = wizard.currentCloud;
            if (!p) {
                wizard.error = "Escolha um provedor.";
                return;
            }
            provider = p.id;
            base = p.baseUrl || "";
            if (wizard.modelIndex >= 0 && wizard.modelIndex < wizard.cloudList.length)
                model = wizard.cloudList[wizard.modelIndex];
        }

        if (wizard.controller.saveAi(wizard.mode, provider, base, keyField.text, model)) {
            wizard.close();
        } else if (wizard.error === "") {
            wizard.error = "Não foi possível salvar. Confira os campos.";
        }
    }

    // Roda depois do primeiro quadro, senao o dialogo congela sem aparecer.
    Timer {
        id: autoDetectTimer
        interval: 80
        onTriggered: if (wizard.visible && wizard.mode === "local") wizard.detect()
    }
    onClosed: autoDetectTimer.stop()

    onOpened: {
        wizard.error = "";
        wizard.status = "";
        wizard.manual = false;
        wizard.servers = [];
        wizard.serverIndex = -1;
        wizard.modelIds = [];
        wizard.modelLabels = [];
        wizard.modelIndex = -1;

        var cur = wizard.controller.currentSettings() || {};
        var ai = cur.ai || {};
        wizard.mode = ai.mode || "local";
        wizard.savedModel = ai.model || "";

        wizard.providerList = wizard.controller.providerCatalog() || [];
        var lista = wizard.cloudProviders;
        var alvo = 0;
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].id === ai.provider)
                alvo = i;
        }
        wizard.cloudProviderIndex = alvo;
        if (wizard.mode === "cloud") {
            wizard.loadCloudModels();
            if (wizard.cloudIndex < 0)
                wizard.refreshCloud();
        } else if (wizard.mode === "local") {
            autoDetectTimer.start();
        }
    }

    Connections {
        target: wizard.controller
        function onErrorOccurred(message) { wizard.error = message; }
    }

    // =====================================================================
    // Cabecalho
    // =====================================================================
    header: Rectangle {
        implicitHeight: 76
        color: "transparent"

        Rectangle {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 1
            color: wizard.cLine
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 24
            anchors.rightMargin: 24
            spacing: 12
            Rectangle {
                Layout.preferredWidth: 36
                Layout.preferredHeight: 36
                radius: 10
                color: wizard.cAccent
                Label {
                    anchors.centerIn: parent
                    text: "P"
                    color: Theme.accentInk
                    font.pixelSize: 19
                    font.bold: true
                }
            }
            ColumnLayout {
                spacing: 0
                Label {
                    text: "Pemara Video Studio"
                    color: wizard.cText
                    font.pixelSize: 16
                    font.bold: true
                }
                Label {
                    text: "Vamos escolher a inteligência artificial"
                    color: wizard.cMuted
                    font.pixelSize: 11
                }
            }
            Item { Layout.fillWidth: true }
            Label {
                visible: wizard.busy
                text: "procurando…"
                color: wizard.cMuted
                font.pixelSize: 11
            }
        }
    }

    // =====================================================================
    // Conteudo
    // =====================================================================
    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 24
        anchors.rightMargin: 24
        anchors.topMargin: 18
        anchors.bottomMargin: 18
        spacing: 12

        Label {
            text: "Onde a IA deve rodar?"
            color: wizard.cText
            font.pixelSize: 13
            font.bold: true
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Repeater {
                model: [
                    { id: "local", titulo: "Neste computador",
                      sub: "Grátis. Usa a sua placa de vídeo." },
                    { id: "cloud", titulo: "Nuvem",
                      sub: "Mais rápido. Precisa de uma chave." },
                    { id: "none", titulo: "Sem IA",
                      sub: "Só edição manual." }
                ]
                delegate: Rectangle {
                    id: modeCard
                    required property var modelData
                    objectName: "setupMode-" + modelData.id
                    readonly property bool selecionado: wizard.mode === modelData.id
                    Layout.fillWidth: true
                    implicitHeight: 86
                    radius: 10
                    color: modeCard.selecionado ? wizard.cAccentSoft : wizard.cPanel
                    border.width: modeCard.selecionado ? 2 : 1
                    border.color: modeCard.selecionado ? wizard.cAccent : wizard.cLine

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 3
                        Label {
                            text: modeCard.modelData.titulo
                            color: modeCard.selecionado ? wizard.cAccent : wizard.cText
                            font.pixelSize: 13
                            font.bold: true
                        }
                        Label {
                            text: modeCard.modelData.sub
                            color: wizard.cMuted
                            font.pixelSize: 10
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                        Item { Layout.fillHeight: true }
                    }
                    TapHandler { onTapped: wizard.setMode(modeCard.modelData.id) }
                }
            }
        }

        // ---- Painel do modo escolhido ----------------------------------
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 10
            color: wizard.cPanel
            border.width: 1
            border.color: wizard.cLine

            ScrollView {
                id: painel
                anchors.fill: parent
                anchors.margins: 14
                clip: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                ColumnLayout {
                    width: painel.availableWidth
                    spacing: 10

                    // ============ IA local ==============================
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: wizard.mode === "local"
                        spacing: 10

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Label {
                                text: "Servidores encontrados nesta máquina"
                                color: wizard.cText
                                font.pixelSize: 12
                                font.bold: true
                            }
                            Item { Layout.fillWidth: true }
                            BusyIndicator {
                                running: wizard.busy
                                visible: wizard.busy
                                implicitWidth: 22
                                implicitHeight: 22
                            }
                            Button {
                                text: "Procurar de novo"
                                flat: true
                                implicitHeight: 28
                                enabled: !wizard.busy
                                onClicked: wizard.detect()
                                contentItem: Label {
                                    text: parent.text
                                    color: wizard.cMuted
                                    font.pixelSize: 11
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                                background: Rectangle {
                                    radius: 6
                                    color: parent.hovered ? Theme.surface3 : "transparent"
                                    border.width: 1
                                    border.color: wizard.cLine
                                }
                            }
                        }

                        ListView {
                            id: listaServidores
                            Layout.fillWidth: true
                            implicitHeight: Math.min(contentHeight, 186)
                            visible: wizard.servers.length > 0
                            clip: true
                            spacing: 6
                            model: wizard.servers
                            delegate: Rectangle {
                                id: cartao
                                required property var modelData
                                required property int index
                                readonly property bool selecionado: wizard.serverIndex === index
                                readonly property int qtd: (modelData.models || []).length
                                width: listaServidores.width
                                height: 58
                                radius: 8
                                color: Theme.surface2
                                border.width: cartao.selecionado ? 2 : 1
                                border.color: cartao.selecionado ? wizard.cAccent : wizard.cLine

                                Rectangle {
                                    anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                                    width: 4
                                    radius: 2
                                    color: cartao.qtd > 0 ? wizard.cOk : wizard.cWarn
                                }
                                ColumnLayout {
                                    anchors {
                                        left: parent.left; leftMargin: 14
                                        right: parent.right; rightMargin: 12
                                        verticalCenter: parent.verticalCenter
                                    }
                                    spacing: 1
                                    Label {
                                        text: cartao.modelData.label
                                        color: wizard.cText
                                        font.pixelSize: 12
                                        font.bold: true
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                    Label {
                                        text: cartao.modelData.baseUrl
                                        color: wizard.cMuted
                                        font.pixelSize: 10
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                }
                                Label {
                                    anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                                    text: cartao.qtd > 0 ? (cartao.qtd + " modelo" + (cartao.qtd > 1 ? "s" : ""))
                                                         : "sem modelos"
                                    color: cartao.qtd > 0 ? wizard.cOk : wizard.cWarn
                                    font.pixelSize: 10
                                }
                                TapHandler { onTapped: wizard.selectServer(cartao.index) }
                            }
                        }

                        Label {
                            text: "Modelo"
                            color: wizard.cMuted
                            font.pixelSize: 11
                            visible: wizard.mode === "local" && !wizard.manual
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: wizard.mode === "local" && !wizard.manual
                            spacing: 8
                            ComboBox {
                                id: modeloLocal
                                Layout.fillWidth: true
                                enabled: wizard.modelLabels.length > 0 && !wizard.busy
                                model: wizard.modelLabels
                                currentIndex: Math.max(0, wizard.modelIndex)
                                onActivated: (i) => wizard.modelIndex = i
                            }
                            Button {
                                text: "Buscar modelos"
                                implicitHeight: 30
                                enabled: !wizard.busy && wizard.currentServer !== null
                                onClicked: wizard.selectServer(wizard.serverIndex)
                                contentItem: Label {
                                    text: parent.text
                                    color: wizard.cText
                                    font.pixelSize: 11
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                                background: Rectangle {
                                    radius: 6
                                    color: parent.hovered ? Theme.surface3 : Theme.surface2
                                    border.width: 1
                                    border.color: wizard.cLine
                                }
                            }
                        }

                        // Ultimo recurso, escondido por padrao.
                        CheckBox {
                            id: manualBox
                            visible: wizard.mode === "local"
                            checked: wizard.manual
                            text: "Informar o endereço manualmente"
                            onToggled: {
                                wizard.manual = checked;
                                wizard.status = "";
                                wizard.error = "";
                            }
                            contentItem: Label {
                                leftPadding: manualBox.indicator.width + 6
                                text: manualBox.text
                                color: wizard.cMuted
                                font.pixelSize: 11
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: wizard.mode === "local" && wizard.manual
                            spacing: 8
                            TextField {
                                id: manualField
                                Layout.fillWidth: true
                                placeholderText: "http://127.0.0.1:8080/v1"
                                text: wizard.currentServer ? wizard.currentServer.baseUrl : ""
                                onAccepted: wizard.searchManual()
                            }
                            Button {
                                text: "Buscar modelos"
                                implicitHeight: 30
                                enabled: !wizard.busy
                                onClicked: wizard.searchManual()
                                contentItem: Label {
                                    text: parent.text
                                    color: wizard.cText
                                    font.pixelSize: 11
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                                background: Rectangle {
                                    radius: 6
                                    color: parent.hovered ? Theme.surface3 : Theme.surface2
                                    border.width: 1
                                    border.color: wizard.cLine
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: wizard.mode === "local" && wizard.manual
                            spacing: 8
                            Label { text: "Modelo"; color: wizard.cMuted; font.pixelSize: 11 }
                            ComboBox {
                                Layout.fillWidth: true
                                enabled: wizard.modelLabels.length > 0
                                model: wizard.modelLabels
                                currentIndex: Math.max(0, wizard.modelIndex)
                                onActivated: (i) => wizard.modelIndex = i
                            }
                        }
                    }

                    // ============ Nuvem =================================
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: wizard.mode === "cloud"
                        spacing: 10

                        Label { text: "Provedor"; color: wizard.cMuted; font.pixelSize: 11 }
                        ComboBox {
                            id: provedorNuvem
                            Layout.fillWidth: true
                            model: wizard.cloudProviders.map(function (p) { return p.label; })
                            currentIndex: Math.max(0, wizard.cloudProviderIndex)
                            onActivated: (i) => {
                                wizard.cloudProviderIndex = i;
                                wizard.loadCloudModels();
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: wizard.currentCloud && wizard.currentCloud.note
                            text: wizard.currentCloud ? (wizard.currentCloud.note || "") : ""
                            color: wizard.cMuted
                            font.pixelSize: 10
                            wrapMode: Text.WordWrap
                        }
                        Label { text: "Chave de API"; color: wizard.cMuted; font.pixelSize: 11 }
                        TextField {
                            id: keyField
                            Layout.fillWidth: true
                            echoMode: TextInput.Password
                            placeholderText: "sk-… (fica só nesta máquina)"
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: wizard.currentCloud && wizard.currentCloud.keyUrl
                            text: wizard.currentCloud
                                ? ("Obtenha a chave em " + (wizard.currentCloud.keyUrl || ""))
                                : ""
                            color: wizard.cAccent
                            font.pixelSize: 10
                            wrapMode: Text.WrapAnywhere
                        }
                        Label { text: "Modelo"; color: wizard.cMuted; font.pixelSize: 11 }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            ComboBox {
                                Layout.fillWidth: true
                                enabled: wizard.cloudList.length > 0 && !wizard.busy
                                model: wizard.cloudList
                                currentIndex: Math.max(0, wizard.cloudIndex)
                                onActivated: (i) => wizard.cloudIndex = i
                            }
                            Button {
                                text: "Atualizar"
                                implicitHeight: 30
                                enabled: !wizard.busy && wizard.currentCloud !== null
                                onClicked: wizard.refreshCloud()
                                contentItem: Label {
                                    text: parent.text
                                    color: wizard.cText
                                    font.pixelSize: 11
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                                background: Rectangle {
                                    radius: 6
                                    color: parent.hovered ? Theme.surface3 : Theme.surface2
                                    border.width: 1
                                    border.color: wizard.cLine
                                }
                            }
                        }
                    }

                    // ============ Sem IA ================================
                    Label {
                        Layout.fillWidth: true
                        visible: wizard.mode === "none"
                        text: "Tudo bem — o editor funciona sem IA. Você pode configurar "
                            + "depois em Configurações."
                        color: wizard.cMuted
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }

                    Label {
                        Layout.fillWidth: true
                        visible: wizard.status !== ""
                        text: wizard.status
                        color: wizard.cMuted
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }
                    Label {
                        Layout.fillWidth: true
                        visible: wizard.error !== ""
                        text: wizard.error
                        color: wizard.cErr
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }
                }
            }
        }
    }

    // =====================================================================
    // Rodape
    // =====================================================================
    footer: Rectangle {
        implicitHeight: 68
        color: "transparent"

        Rectangle {
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: 1
            color: wizard.cLine
        }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 24
            anchors.rightMargin: 24
            spacing: 10
            Item { Layout.fillWidth: true }
            Button {
                id: pular
                text: "Continuar sem configurar"
                flat: true
                implicitHeight: 34
                onClicked: wizard.close()
                contentItem: Label {
                    text: pular.text
                    color: wizard.cMuted
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 8
                    color: pular.hovered ? Theme.surface3 : "transparent"
                }
            }
            Button {
                id: salvar
                objectName: "setupSaveButton"
                text: "Salvar e começar"
                implicitHeight: 34
                implicitWidth: 156
                enabled: !wizard.busy
                onClicked: wizard.save()
                contentItem: Label {
                    text: salvar.text
                    color: Theme.accentInk
                    font.pixelSize: 12
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 8
                    color: !salvar.enabled ? Theme.surface3
                        : (salvar.pressed ? Theme.accentPressed : (salvar.hovered ? Theme.accentHover : wizard.cAccent))
                }
            }
        }
    }
}
