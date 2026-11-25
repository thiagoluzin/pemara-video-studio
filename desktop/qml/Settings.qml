import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Dialogs

// Configuracoes (FINAL): IA + midia (salva via SettingsController) e
// caminhos de armazenamento (leitura). Chave de API nunca volta cheia.
//
// Mesma regra do assistente de instalacao: provedor e modelo se ESCOLHE numa
// lista. O assistente ja sondou as portas locais, entao aqui nao se digita
// nome de modelo — no maximo se ajusta o endereco.
Dialog {
    id: settings
    required property var controller
    property var cacheController: null
    property var diagnosticsController: null
    property string projectId: ""
    function saveDiagnostics(url) {
        if (!diagnosticsController) return false;
        var result = diagnosticsController.exportDiagnostics(String(url));
        savedLabel.text = result.message || "";
        savedLabel.color = result.ok ? settings.cOk : Theme.red;
        return result.ok;
    }
    Dialogs.FileDialog {
        id: diagnosticFile
        objectName: "diagnosticsSaveDialog"
        title: "Salvar diagnóstico do editor"
        fileMode: Dialogs.FileDialog.SaveFile
        nameFilters: ["Diagnóstico (*.zip)"]
        defaultSuffix: "zip"
        onAccepted: settings.saveDiagnostics(selectedFile)
    }
    property var cacheInfo: ({})
    function refreshCache() {
        if (cacheController) {
            cacheInfo = cacheController.info(projectId);
            if (cacheInfo.ok) {
                cacheBudget.value = cacheInfo.budgetMiB;
                totalCacheBudget.value = cacheInfo.totalBudgetMiB;
            }
        }
    }
    function cacheResult(result) {
        cacheMessage.text = result.message || "";
        cacheMessage.color = result.ok ? settings.cOk : Theme.red;
        refreshCache();
    }
    title: "Configurações"
    modal: true
    // Botao proprio, nao `standardButtons`: sem tradutor instalado o Qt
    // desenha "Close" em ingles numa tela toda em portugues.
    standardButtons: Dialog.NoButton
    width: 520
    height: 700

    footer: RowLayout {
        spacing: 8
        Item { Layout.fillWidth: true }
        Button {
            id: btnFechar
            text: "Fechar"
            implicitHeight: 32
            implicitWidth: 96
            onClicked: settings.close()
            contentItem: Label {
                text: btnFechar.text
                color: settings.cText
                font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                radius: 8
                color: btnFechar.hovered ? Theme.surface3 : Theme.surface2
                border.width: 1
                border.color: settings.cLine
            }
        }
    }

    readonly property var scaleOptions: [1.0, 1.15, 1.3]
    function scaleIndex(val) {
        var n = Number(val || 1.0);
        var best = 0;
        var diff = 999;
        for (var i = 0; i < scaleOptions.length; i++) {
            var d = Math.abs(scaleOptions[i] - n);
            if (d < diff) { diff = d; best = i; }
        }
        return best;
    }

    // Paleta da marca. Estes nomes ficaram da versao clara; agora sao apelidos
    // para o tema, entao o arquivo inteiro segue o tema sem reescrita.
    readonly property color cText: Theme.text
    readonly property color cMuted: Theme.muted
    readonly property color cLine: Theme.lineSoft
    readonly property color cPanel: Theme.surface2
    readonly property color cAccent: Theme.accent
    readonly property color cOk: Theme.green

    background: Rectangle {
        color: Theme.surface
        radius: Theme.radius
        border.width: 1
        border.color: Theme.line
    }

    property var cur: ({ ai: {}, media: {} })
    property var paths: ({})

    property var servers: []
    property int serverIndex: -1
    property var modelIds: []
    property var modelLabels: []
    property int modelIndex: -1
    property var providerList: []
    property int cloudProviderIndex: 0
    property bool busy: false
    property var verification: ({state:"unknown", ok:false, busy:false, message:"Conexão ainda não verificada."})
    function invalidateDraft() {
        if (controller && controller.invalidateAiVerification) {
            controller.invalidateAiVerification();
            verification = controller.aiVerification();
        }
    }
    function verifyDraft() {
        var provider = modo === "cloud" ? (currentCloud ? currentCloud.id : "")
            : (currentServer ? currentServer.provider : "local-openai");
        controller.verifyAi(modo, provider, baseField.text, keyField.text, modelIds[modelIndex] || "");
        verification = controller.aiVerification();
    }
    onModoChanged: invalidateDraft()
    onServerIndexChanged: invalidateDraft()
    onCloudProviderIndexChanged: invalidateDraft()
    onModelIndexChanged: invalidateDraft()
    onModelIdsChanged: invalidateDraft()
    onClosed: invalidateDraft()

    readonly property string modo: ["local", "cloud", "none"][modeBox.currentIndex] || "local"
    readonly property var currentServer: (settings.serverIndex >= 0
        && settings.serverIndex < settings.servers.length)
        ? settings.servers[settings.serverIndex] : null
    readonly property var cloudProviders: settings.providerList.filter(
        function (p) { return p.kind !== "local"; })
    readonly property var currentCloud: (settings.cloudProviderIndex >= 0
        && settings.cloudProviderIndex < settings.cloudProviders.length)
        ? settings.cloudProviders[settings.cloudProviderIndex] : null

    function shortName(raw) {
        var s = String(raw || "").replace(/\\/g, "/");
        var i = s.lastIndexOf("/");
        if (i >= 0)
            s = s.substring(i + 1);
        if (/\.gguf$/i.test(s))
            s = s.substring(0, s.length - 5);
        return s;
    }

    function modelLabel(raw, provider) {
        return provider === "dsh" ? String(raw || "") : shortName(raw);
    }

    function detectar() {
        settings.busy = true;
        settings.servers = settings.controller.detectLocalServers(2500) || [];
        settings.busy = false;
        var melhor = -1;
        for (var i = 0; i < settings.servers.length; i++) {
            if ((settings.servers[i].models || []).length > 0) { melhor = i; break; }
        }
        if (melhor < 0 && settings.servers.length > 0)
            melhor = 0;
        settings.escolherServidor(melhor);
    }

    function escolherServidor(i) {
        settings.serverIndex = i;
        var s = (i >= 0 && i < settings.servers.length) ? settings.servers[i] : null;
        if (!s) {
            settings.modelIds = [];
            settings.modelLabels = [];
            settings.modelIndex = -1;
            return;
        }
        baseField.text = s.baseUrl;
        settings.modelIds = s.models || [];
        settings.modelLabels = s.modelLabels || s.models || [];
        var idx = -1;
        if (settings.modelIds.length > 0) {
            idx = 0;
            var atual = settings.cur.ai ? (settings.cur.ai.model || "") : "";
            var k = settings.modelIds.indexOf(atual);
            if (k >= 0)
                idx = k;
        }
        settings.modelIndex = idx;
    }

    function escolherProvedorNuvem() {
        var p = settings.currentCloud;
        if (!p)
            return;
        baseField.text = p.baseUrl || "";
        settings.modelIds = p.models || [];
        settings.modelLabels = p.models || [];
        settings.modelIndex = settings.modelIds.length > 0 ? 0 : -1;
    }

    function atualizarModelos() {
        var provider = settings.modo === "cloud"
            ? (settings.currentCloud ? settings.currentCloud.id : "")
            : (settings.currentServer ? settings.currentServer.provider : "local-openai");
        if (provider === "")
            return;
        settings.busy = true;
        var previousModel = settings.modelIds[settings.modelIndex] || "";
        var achados = settings.controller.listModels(provider, baseField.text, keyField.text) || [];
        settings.busy = false;
        if (achados.length > 0) {
            settings.modelIds = achados;
            settings.modelLabels = achados.map(function (id) { return settings.modelLabel(id, provider); });
            var previousIndex = provider === "dsh" ? achados.indexOf(previousModel) : -1;
            settings.modelIndex = previousIndex >= 0 ? previousIndex : 0;
            savedLabel.text = achados.length + " modelo(s) para selecionar; conexão ainda não verificada.";
            savedLabel.color = settings.cOk;
        } else {
            savedLabel.text = "O provedor não devolveu nenhum modelo.";
            savedLabel.color = Theme.red;
        }
    }

    function salvarIa() {
        var provider = "ollama";
        var model = "";
        if (settings.modo === "cloud") {
            if (settings.currentCloud)
                provider = settings.currentCloud.id;
        } else if (settings.modo === "local") {
            if (settings.currentServer)
                provider = settings.currentServer.provider;
            else
                provider = "local-openai";
        }
        if (settings.modelIndex >= 0 && settings.modelIndex < settings.modelIds.length)
            model = settings.modelIds[settings.modelIndex];
        settings.controller.saveAi(settings.modo, provider, baseField.text, keyField.text, model);
    }

    Timer {
        id: detectarTimer
        interval: 80
        onTriggered: settings.detectar()
    }

    onOpened: {
        refreshCache();
        cacheMessage.text = "";
        settings.cur = settings.controller.currentSettings();
        textScaleBox.currentIndex = settings.scaleIndex(settings.cur.ui ? settings.cur.ui.text_scale : 1.0);
        settings.paths = settings.controller.storageInfo();
        settings.busy = false;
        savedLabel.text = "";
        savedLabel.color = settings.cOk;

        var ai = settings.cur.ai || {};
        modeBox.currentIndex = Math.max(0, ["local", "cloud", "none"].indexOf(ai.mode || "local"));
        baseField.text = ai.base_url || "";
        settings.modelIds = ai.model ? [ai.model] : [];
        settings.modelLabels = ai.model ? [settings.modelLabel(ai.model, ai.provider)] : [];
        settings.modelIndex = ai.model ? 0 : -1;

        settings.providerList = settings.controller.providerCatalog() || [];
        var lista = settings.cloudProviders;
        var alvo = 0;
        for (var i = 0; i < lista.length; i++) {
            if (lista[i].id === ai.provider)
                alvo = i;
        }
        settings.cloudProviderIndex = alvo;

        if ((ai.mode || "local") === "local")
            detectarTimer.start();
        else if ((ai.mode || "local") === "cloud" && !ai.base_url)
            settings.escolherProvedorNuvem();
    }

    Connections {
        target: settings.controller
        ignoreUnknownSignals: true
        function onVerificationChanged() { settings.verification = settings.controller.aiVerification(); }
        function onSettingsChanged() {
            settings.cur = settings.controller.currentSettings();
            savedLabel.text = "Salvo.";
            savedLabel.color = settings.cOk;
        }
        function onErrorOccurred(message) {
            savedLabel.text = message;
            savedLabel.color = Theme.red;
        }
    }

    ScrollView {
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        ColumnLayout {
            width: settings.width - 60
            spacing: 10

            ColumnLayout {
                visible: settings.cacheController !== null
                Layout.fillWidth: true
                Label { text: "Cache de prévia"; color: settings.cText; font.pixelSize: 14; font.bold: true }
                Label {
                    text: "O limite por projeto vale para trechos reutilizáveis. O limite global soma prévias prontas, trechos, miniaturas, formas de onda e pastas de trabalho de renders."
                    color: settings.cMuted; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
                RowLayout {
                    Label { text: "Limite (MiB)"; color: settings.cMuted }
                    SpinBox { id: cacheBudget; objectName: "cacheBudget"; from: 0; to: 65536; stepSize: 256; editable: true }
                    Button {
                        objectName: "saveCacheBudget"
                        text: "Salvar limite"
                        onClicked: settings.cacheResult(settings.cacheController.saveBudget(cacheBudget.value))
                    }
                }
                Label {
                    text: "0 descarta os trechos após cada composição. O uso temporário pode ultrapassar o limite durante o processamento."
                    color: settings.cMuted; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
                RowLayout {
                    Label { text: "Limite global (MiB)"; color: settings.cMuted }
                    SpinBox { id: totalCacheBudget; objectName: "totalCacheBudget"; from: 0; to: 65536; stepSize: 256; editable: true }
                    Button {
                        objectName: "saveTotalCacheBudget"
                        text: "Salvar limite global"
                        onClicked: settings.cacheResult(settings.cacheController.saveTotalBudget(totalCacheBudget.value, settings.projectId))
                    }
                }
                Label {
                    text: "Inclui miniaturas e formas de onda regeneráveis, além de temporários dos renders. Renders ativos e caches de mídia do projeto aberto são preservados; pastas antigas de tarefas encerradas podem ser limpas. Proxies (inclusive anexados) e temporários de exportação ficam fora. O uso pode ultrapassar o teto enquanto um render está ativo."
                    color: settings.cMuted; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
                Label {
                    objectName: "cacheUsage"
                    text: settings.cacheInfo.ok ? "Total global: " + ((settings.cacheInfo.totalBytes || 0) / 1048576).toFixed(1) + " / " + (settings.cacheInfo.totalBudgetMiB || 0) + " MiB — prévias: " + ((settings.cacheInfo.previewBytes || 0) / 1048576).toFixed(1) + " MiB; trechos: " + ((settings.cacheInfo.segmentBytes || 0) / 1048576).toFixed(1) + " MiB; miniaturas: " + ((settings.cacheInfo.thumbnailBytes || 0) / 1048576).toFixed(1) + " MiB; formas de onda: " + ((settings.cacheInfo.waveformBytes || 0) / 1048576).toFixed(1) + " MiB; trabalho temporário: " + ((settings.cacheInfo.workingBytes || 0) / 1048576).toFixed(1) + " MiB."
                        + (settings.projectId === "" ? "" : " Trechos deste projeto: " + ((settings.cacheInfo.bytes || 0) / 1048576).toFixed(1) + " MiB.")
                        : settings.cacheInfo.message || "Cache indisponível."
                    color: settings.cMuted; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
                RowLayout {
                    Button {
                        objectName: "clearPreviewCache"
                        text: "Limpar trechos do projeto"
                        enabled: settings.projectId !== ""
                        onClicked: settings.cacheResult(settings.cacheController.clear(settings.projectId))
                    }
                    Button { text: "Atualizar uso"; onClicked: settings.refreshCache() }
                }
                Label { text: "A limpeza dos trechos mantém a prévia do projeto; o limite global pode remover prévias antigas de outros projetos."; color: settings.cMuted; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                Label { id: cacheMessage; objectName: "cacheMessage"; Layout.fillWidth: true; wrapMode: Text.WordWrap; visible: text !== "" }
                Rectangle { Layout.fillWidth: true; height: 1; color: settings.cLine }
            }

            Label { text: "Inteligência artificial"; color: settings.cText; font.pixelSize: 14; font.bold: true }

            Label { text: "Onde a IA roda"; color: settings.cMuted; font.pixelSize: 11 }
            ComboBox {
                id: modeBox
                Layout.fillWidth: true
                model: ["Neste computador", "Nuvem", "Sem IA"]
                onActivated: {
                    if (currentIndex === 0 && settings.servers.length === 0)
                        detectarTimer.start();
                    else if (currentIndex === 1)
                        settings.escolherProvedorNuvem();
                }
            }

            // ---- Local ---------------------------------------------------
            ColumnLayout {
                Layout.fillWidth: true
                visible: modeBox.currentIndex === 0
                spacing: 8

                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Servidor"; color: settings.cMuted; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    BusyIndicator {
                        running: settings.busy
                        visible: settings.busy
                        implicitWidth: 18
                        implicitHeight: 18
                    }
                    Button {
                        id: btnProcurar
                        text: "Procurar"
                        flat: true
                        implicitHeight: 26
                        enabled: !settings.busy
                        onClicked: settings.detectar()
                        contentItem: Label {
                            text: btnProcurar.text
                            color: settings.cMuted
                            font.pixelSize: 11
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
                ComboBox {
                    id: servidorBox
                    Layout.fillWidth: true
                    enabled: settings.servers.length > 0
                    model: settings.servers.map(function (s) {
                        var n = (s.models || []).length;
                        return s.label + (n > 0 ? ("  ·  " + n + " modelo" + (n > 1 ? "s" : "")) : "  ·  sem modelos");
                    })
                    currentIndex: Math.max(0, settings.serverIndex)
                    onActivated: (i) => settings.escolherServidor(i)
                }
                Label {
                    Layout.fillWidth: true
                    visible: settings.servers.length === 0 && !settings.busy
                    text: "Nenhum servidor encontrado. Abra o Ollama / llama.cpp / LM Studio e clique em Procurar."
                    color: settings.cMuted
                    font.pixelSize: 10
                    wrapMode: Text.WordWrap
                }
            }

            // ---- Nuvem ---------------------------------------------------
            ColumnLayout {
                Layout.fillWidth: true
                visible: modeBox.currentIndex === 1
                spacing: 8
                Label { text: "Provedor"; color: settings.cMuted; font.pixelSize: 11 }
                ComboBox {
                    id: nuvemBox
                    Layout.fillWidth: true
                    model: settings.cloudProviders.map(function (p) { return p.label; })
                    currentIndex: Math.max(0, settings.cloudProviderIndex)
                    onActivated: (i) => {
                        settings.cloudProviderIndex = i;
                        settings.escolherProvedorNuvem();
                    }
                }
                Label {
                    Layout.fillWidth: true
                    visible: settings.currentCloud && settings.currentCloud.keyUrl
                    text: settings.currentCloud ? ("Chave em " + (settings.currentCloud.keyUrl || "")) : ""
                    color: settings.cAccent
                    font.pixelSize: 10
                    wrapMode: Text.WrapAnywhere
                }
            }

            // ---- Endereco e chave ---------------------------------------
            Button {
                objectName: "connectManagedDshButton"
                text: "Iniciar / conectar Our Free Model"
                visible: settings.modo === "cloud" && settings.currentCloud
                         && settings.currentCloud.id === "dsh"
                enabled: !settings.busy
                onClicked: {
                    settings.busy = true;
                    var result = settings.controller.connectManagedDsh();
                    settings.busy = false;
                    if (result.ok) {
                        baseField.text = result.baseUrl;
                        keyField.text = "";
                        savedLabel.text = "Ponte conectada. Clique em Atualizar para listar os modelos e depois em Salvar IA.";
                        savedLabel.color = settings.cOk;
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                visible: settings.modo === "cloud" && settings.currentCloud
                         && settings.currentCloud.id === "dsh"
                text: settings.currentCloud ? settings.currentCloud.note : ""
                color: settings.cMuted
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: modeBox.currentIndex !== 2
                spacing: 8
                Label { text: "Endereço do servidor"; color: settings.cMuted; font.pixelSize: 11 }
                TextField {
                    id: baseField
                    objectName: "providerBaseField"
                    onTextChanged: settings.invalidateDraft()
                    Layout.fillWidth: true
                    placeholderText: "http://127.0.0.1:8080/v1"
                }
                Label {
                    Layout.fillWidth: true
                    visible: modeBox.currentIndex === 1
                    text: "Chave de API (vazio = manter a atual)"
                    color: settings.cMuted
                    font.pixelSize: 11
                }
                TextField {
                    id: keyField
                    onTextChanged: settings.invalidateDraft()
                    Layout.fillWidth: true
                    visible: modeBox.currentIndex === 1
                    echoMode: TextInput.Password
                    placeholderText: settings.cur.ai && settings.cur.ai.has_api_key
                        ? "•••••••• (configurada)" : "sk-…"
                }

                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Modelo"; color: settings.cMuted; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    Button {
                        id: btnAtualizar
                        text: "Atualizar"
                        flat: true
                        implicitHeight: 26
                        enabled: !settings.busy
                        onClicked: settings.atualizarModelos()
                        contentItem: Label {
                            text: btnAtualizar.text
                            color: settings.cMuted
                            font.pixelSize: 11
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
                ComboBox {
                    id: modeloBox
                    objectName: "providerModelBox"
                    Layout.fillWidth: true
                    enabled: settings.modelLabels.length > 0
                    model: settings.modelLabels
                    currentIndex: Math.max(0, settings.modelIndex)
                    onActivated: (i) => settings.modelIndex = i
                }
                Label {
                    Layout.fillWidth: true
                    visible: settings.modelLabels.length === 0
                    text: "Nenhum modelo listado ainda — clique em Atualizar."
                    color: settings.cMuted
                    font.pixelSize: 10
                    wrapMode: Text.WordWrap
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: settings.modo !== "none"
                Button {
                    objectName: "verifyProviderButton"
                    text: settings.verification.busy ? "Verificando…" : "Verificar conexão e modelo"
                    enabled: !settings.verification.busy && !settings.busy
                    onClicked: settings.verifyDraft()
                }
                Label {
                    objectName: "providerVerificationStatus"
                    Layout.fillWidth: true
                    text: settings.verification.message || "Conexão ainda não verificada."
                    color: settings.verification.ok ? settings.cOk : settings.cMuted
                    wrapMode: Text.WordWrap
                }
                Label {
                    Layout.fillWidth: true
                    text: "A verificação envia apenas uma mensagem de teste ao provedor escolhido, sem projeto ou mídia. Não comprova visão nem geração de imagem, vídeo ou voz."
                    color: settings.cMuted
                    wrapMode: Text.WordWrap
                    font.pixelSize: 10
                }
            }

            Button {
                id: btnSalvarIa
                text: "Salvar IA"
                implicitHeight: 32
                implicitWidth: 130
                enabled: !settings.busy
                onClicked: settings.salvarIa()
                contentItem: Label {
                    text: btnSalvarIa.text
                    color: Theme.accentInk
                    font.pixelSize: 12
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 8
                    color: !btnSalvarIa.enabled ? Theme.surface3
                        : (btnSalvarIa.pressed ? Theme.accentPressed : (btnSalvarIa.hovered ? Theme.accentHover : settings.cAccent))
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: settings.cLine }

            Label { text: "Interface e legibilidade"; color: settings.cText; font.pixelSize: Theme.fontMd; font.bold: true }
            RowLayout {
                Layout.fillWidth: true
                Label { text: "Escala de texto"; color: settings.cMuted; font.pixelSize: Theme.fontSm }
                ComboBox {
                    id: textScaleBox
                    objectName: "uiTextScaleBox"
                    Layout.fillWidth: true
                    model: ["100% (Padrão)", "115% (Grande)", "130% (Muito grande)"]
                    currentIndex: settings.scaleIndex(settings.cur.ui ? settings.cur.ui.text_scale : 1.0)
                    Accessible.name: "Escala de texto da interface"
                }
                PvsButton {
                    objectName: "saveUiButton"
                    small: true
                    text: "Aplicar escala"
                    onClicked: {
                        if (settings.controller.saveUi(settings.scaleOptions[textScaleBox.currentIndex])) {
                            savedLabel.color = settings.cOk;
                            savedLabel.text = "Confirmado: escala de texto salva.";
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: settings.cLine }

            Label { text: "Mídia / exportação"; color: settings.cText; font.pixelSize: 14; font.bold: true }
            RowLayout {
                Label { text: "Container"; color: settings.cMuted; font.pixelSize: 11 }
                ComboBox {
                    id: contBox
                    Layout.fillWidth: true
                    model: ["mp4", "mkv", "mov"]
                    currentIndex: Math.max(0, ["mp4", "mkv", "mov"].indexOf(settings.cur.media ? settings.cur.media.default_container : "mp4"))
                }
                Label { text: "Encoder"; color: settings.cMuted; font.pixelSize: 11 }
                ComboBox {
                    id: encBox
                    Layout.preferredWidth: 110
                    model: ["cpu", "nvenc"]
                    currentIndex: (settings.cur.media && settings.cur.media.default_encoder === "nvenc") ? 1 : 0
                }
            }
            RowLayout {
                Label { text: "Resolução"; color: settings.cMuted; font.pixelSize: 11 }
                TextField { id: resField; Layout.fillWidth: true; text: settings.cur.media ? (settings.cur.media.default_resolution || "") : "" }
                Label { text: "FPS"; color: settings.cMuted; font.pixelSize: 11 }
                TextField { id: fpsField; Layout.preferredWidth: 70; text: settings.cur.media ? String(settings.cur.media.default_fps || 30) : "30" }
            }
            Button {
                text: "Salvar mídia"
                onClicked: settings.controller.saveMedia(contBox.currentText, encBox.currentText, resField.text, parseFloat(fpsField.text) || 30.0)
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: settings.cLine }

            Label { text: "Armazenamento"; color: settings.cText; font.pixelSize: 14; font.bold: true }
            Label { text: "Dados: " + (settings.paths.editorData || ""); color: settings.cMuted; font.pixelSize: 11; wrapMode: Text.WrapAnywhere; Layout.fillWidth: true }
            Label { text: "Config: " + (settings.paths.config || ""); color: settings.cMuted; font.pixelSize: 11; wrapMode: Text.WrapAnywhere; Layout.fillWidth: true }
            Label { text: "Logs: " + (settings.paths.logs || ""); color: settings.cMuted; font.pixelSize: 11; wrapMode: Text.WrapAnywhere; Layout.fillWidth: true }
            Button {
                objectName: "exportDiagnosticsButton"
                text: "Exportar diagnóstico…"
                enabled: settings.diagnosticsController !== null
                onClicked: diagnosticFile.open()
            }
            Label {
                Layout.fillWidth: true
                text: "Salva logs com credenciais removidas e um resumo técnico. Projetos, mídias e configurações não são incluídos."
                color: settings.cMuted
                font.pixelSize: 11
                wrapMode: Text.WordWrap
            }
            Label { id: savedLabel; color: settings.cOk; font.pixelSize: 11; wrapMode: Text.Wrap; Layout.fillWidth: true }
        }
    }
}
