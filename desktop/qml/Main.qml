import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQml.Models

// Pemara Video Studio — janela principal.
// Regra (secao 120): o QML fala SOMENTE com controllers.
//
// Estrutura copiada do frontend web (`editor.html`):
//   1. cabecalho            -> TopBar
//   2. barra de projeto     -> seletor + Atualizar/Renomear/Excluir/Novo
//   3. workspace em 3 colunas: Biblioteca | Previa | Ferramentas
//   4. Timeline em largura total
ApplicationWindow {
    id: root
    visible: true
    width: 1360
    height: 880
    minimumWidth: 1000
    minimumHeight: 720
    title: "Pemara Video Studio"
    color: Theme.bg

    // A QQuickWindow NAO herda a paleta de `QGuiApplication` — ela nasce com a
    // paleta do tema da plataforma. Sem este bloco, todo controle do Fusion que
    // le a paleta (ComboBox, SpinBox, TextField, ScrollBar) sai CLARO, e todo
    // Label sem `color` explicito sai PRETO sobre o fundo escuro.
    // `desktop/theme.py` continua valendo para o que fica fora do QML.
    palette.window: Theme.bg
    palette.windowText: Theme.text
    palette.base: Theme.surface
    palette.alternateBase: Theme.surface2
    palette.text: Theme.text
    palette.placeholderText: Theme.muted
    palette.button: Theme.surface2
    palette.buttonText: Theme.text
    palette.brightText: Theme.red
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.accentInk
    palette.light: Theme.surface3
    palette.midlight: Theme.lineSoft
    palette.mid: Theme.line
    palette.dark: Theme.lineSoft
    palette.shadow: Theme.shadow
    palette.toolTipBase: Theme.surface2
    palette.toolTipText: Theme.text
    palette.link: Theme.accent2
    palette.linkVisited: Theme.accent2

    property string lastError: ""
    readonly property var mediaDependencies: appController.mediaDependencies || ({})
    onClosing: {
        workspace.saveUiState({tools:root.abaFerramentas,monitor:root.abaMonitor});
        workspace.beginShutdown(); playerController.programOutput.close();
    }
    // "" | "novo" | "renomear" — controla a linha de nome que aparece sob a
    // barra de projeto (o web usa um prompt; aqui e inline para nao abrir
    // modal por um campo de texto).
    property string modoProjeto: ""
    property int abaFerramentas: 0
    // 0 = Programa (timeline), 1 = Fonte (asset antes da timeline).
    property int abaMonitor: 0
    onAbaMonitorChanged: {
        if (abaMonitor !== 0) playerController.pauseSequence();
    }
    // Estado do transporte ANTES de entrar no monitor de trim (P328). A saida
    // do modo devolve o programa como o usuario deixou.
    property bool trimMonitorWasPlaying: false
    property real trimMonitorPlayhead: 0

    // ---- Monitor de trim (P328) ---------------------------------------
    // Entrar: o programa para e o monitor assume o trecho selecionado.
    // Sair: o transporte e o foco voltam para a timeline.
    function abrirMonitorTrim() {
        if (!root.temProjeto) {
            root.lastError = "Abra um projeto para usar o monitor de trim.";
            return false;
        }
        var clipId = timelineController.enterTrimMonitor();
        if (clipId === "") return false;
        root.trimMonitorWasPlaying = playerController.playing;
        root.trimMonitorPlayhead = timelineController.playhead;
        playerController.pauseSequence();
        root.abaMonitor = 3;
        root.lastError = "";
        return true;
    }

    function fecharMonitorTrim() {
        timelineController.exitTrimMonitor();
        var t = root.trimMonitorPlayhead;
        timelineController.setPlayhead(t);
        playerController.seekSequence(t);
        if (root.trimMonitorWasPlaying) playerController.playSequence();
        root.trimMonitorWasPlaying = false;
        root.abaMonitor = 0;
        // O foco volta para a timeline: o monitor era um desvio.
        timelinePane.forceActiveFocus();
    }
    readonly property var commands: projectController.commands
    readonly property var workspace: projectController.workspace
    readonly property var voice: typeof voiceController !== "undefined" ? voiceController : null

    readonly property bool temProjeto: projectController.currentProjectId !== ""
    property bool preservarFonteNoRefresh: false
    property bool libraryHistoryRefresh: false
    property real libraryHistoryPlayhead: 0

    // Os atalhos de tecla da timeline so valem com a janela "limpa": com um
    // dialogo aberto, ou com o cursor dentro de um campo de texto, a mesma
    // tecla tem de fazer o que o usuario esta fazendo ali. Sem estas duas
    // guardas, digitar "s" no nome do projeto dividiria um clipe.
    readonly property bool dialogoAberto: headerBar.commandMenuOpen || timelinePane.modalOpen || mediaDependenciesDialog.visible || exportDialog.visible || captionDialog.visible
        || settingsDialog.visible || recoveryDialog.visible || setupWizard.visible || projectRepairDialog.visible
        || deleteProjectDialog.visible || duplicateProjectDialog.visible || commandPalette.visible || shortcutEditor.visible
        || projectVersionsDialog.visible || libraryPane.modalOpen || sourceMonitor.modalOpen || multicamMonitor.modalOpen
        || slipDialog.visible || temporalDialog.visible || layoutDialog.visible

    readonly property bool campoDeTextoAtivo: {
        if (workspace.textInputActive) return true;
        var item = root.activeFocusItem;
        while (item) {
            if (item.consumesTimelineKeys === true)
                return true;
            var nome = String(item);
            if (nome.indexOf("QQuickTextInput") >= 0
                    || nome.indexOf("QQuickTextField") >= 0
                    || nome.indexOf("QQuickTextEdit") >= 0
                    || nome.indexOf("QQuickSpinBox") >= 0
                    || nome.indexOf("QQuickComboBox") >= 0)
                return true;
            item = item.parent;
        }
        return false;
    }

    readonly property bool atalhosDaTimeline: temProjeto && !dialogoAberto
        && !campoDeTextoAtivo

    function projetoAtual() {
        var ps = projectController.projects || [];
        for (var i = 0; i < ps.length; i++) {
            if (ps[i].projectId === projectController.currentProjectId)
                return ps[i];
        }
        return null;
    }

    function confirmarProjeto() {
        var nome = campoNome.text.trim();
        if (nome === "") {
            root.lastError = "Informe um nome para o projeto.";
            return;
        }
        if (root.modoProjeto === "novo") {
            var fps = Number(projectFps.text.replace(",", "."));
            if (!projectWidth.acceptableInput || !projectHeight.acceptableInput
                    || !projectFps.acceptableInput || !isFinite(fps) || fps < 1 || fps > 120) {
                root.lastError = "Informe largura de 320 a 7680, altura de 240 a 4320 e FPS de 1 a 120.";
                return;
            }
            var criado = projectController.createProjectWithSettings(nome,
                Number(projectWidth.text), Number(projectHeight.text), fps);
            if (criado === "") return;
            if (!projectController.openProject(criado)) return;
        } else {
            var atual = root.projetoAtual();
            if (!atual || !projectController.renameProject(atual.projectId, nome, atual.revision)) return;
        }
        root.modoProjeto = "";
        root.lastError = "";
    }

    function aplicarFormatoProjeto() {
        if (projectResolution.currentIndex === 4) return;
        var sizes = [[1920, 1080], [3840, 2160], [1280, 720], [854, 480]];
        var size = sizes[projectResolution.currentIndex];
        var vertical = projectFormat.currentIndex === 1;
        projectWidth.text = String(size[vertical ? 1 : 0]);
        projectHeight.text = String(size[vertical ? 0 : 1]);
    }

    Connections {
        target: projectController
        function onErrorOccurred(message) {
            root.lastError = message;
        }
        function onProjectRestored() {
            // Reabrir o mesmo ID não atualiza controllers com guarda de identidade.
            // A troca de versão exige limpar seleção, transporte e dados do estado anterior.
            var pid = projectController.currentProjectId;
            var panels = [mediaController, playerController, statusBarController,
                timelineController, exportController, copilotController, jobsController,
                captionController, gradeController, multicamController];
            if (root.voice) panels.push(root.voice);
            panels.forEach(function(panel) { panel.setProjectId(""); panel.setProjectId(pid); });
            root.abaMonitor = 0;
        }
        function onCurrentProjectChanged() {
            root.lastError = "";
            if (projectVersionsDialog.visible && projectController.versions.projectId !== projectController.currentProjectId)
                projectVersionsDialog.close();
            // Todos os paineis seguem o projeto aberto.
            mediaController.setProjectId(projectController.currentProjectId);
            playerController.setProjectId(projectController.currentProjectId);
            statusBarController.setProjectId(projectController.currentProjectId);
            timelineController.setProjectId(projectController.currentProjectId);
            exportController.setProjectId(projectController.currentProjectId);
            copilotController.setProjectId(projectController.currentProjectId);
            jobsController.setProjectId(projectController.currentProjectId);
            captionController.setProjectId(projectController.currentProjectId);
            gradeController.setProjectId(projectController.currentProjectId);
            if (root.voice) root.voice.setProjectId(projectController.currentProjectId);
            multicamController.setProjectId(projectController.currentProjectId);
            appController.setCurrentProject(projectController.currentProjectId);
        }
    }

    Connections {
        target: appController
        function onErrorOccurred(message) { root.lastError = message; }
    }

    Connections {
        target: mediaController
        function onImportFinished(imported, failed) {
            if (imported > 0)
                timelineController.refresh();
        }
        function onPreviewCachesRestored() {
            if (root.temProjeto) {
                root.preservarFonteNoRefresh = true;
                timelineController.refresh();
                root.preservarFonteNoRefresh = false;
            }
        }
        function onAssetRemoved(projectId, assetId) {
            projectController.refresh();
            if (projectController.currentProjectId !== projectId) return;
            var fileOpen = playerController.mode === "file";
            var source = playerController.source;
            var position = playerController.position;
            var resume = playerController.playing;
            var playhead = timelineController.playhead;
            playerController.invalidatePaths();
            timelineController.refresh();
            playerController.seekSequence(playhead);
            timelineController.setPlayhead(playhead);
            statusBarController.refresh();
            if (fileOpen)
                playerController.reloadRelinkedFile(source, position, resume);
        }
    }

    Connections {
        target: mediaController.library
        function onProjectEdited(projectId) {
            projectController.refresh();
            if (projectController.currentProjectId !== projectId) return;
            var playhead = timelineController.playhead;
            var fileOpen = playerController.mode === "file";
            root.preservarFonteNoRefresh = true;
            timelineController.refresh();
            root.preservarFonteNoRefresh = false;
            if (!fileOpen) playerController.seekSequence(playhead);
            timelineController.setPlayhead(playhead);
            statusBarController.refresh();
        }
    }

    Connections {
        target: mediaController.relink
        function onFinished(projectId, assetId, oldPaths, newPath) {
            projectController.refresh();
            if (projectController.currentProjectId !== projectId) return;
            var fileOpen = playerController.mode === "file"
                    && oldPaths.indexOf(playerController.source) >= 0;
            var position = playerController.position;
            var resume = playerController.playing;
            var playhead = timelineController.playhead;
            playerController.invalidatePaths();
            timelineController.refresh();
            playerController.seekSequence(playhead);
            timelineController.setPlayhead(playhead);
            statusBarController.refresh();
            if (fileOpen)
                playerController.reloadRelinkedFile(newPath, position, resume);
        }
    }

    Connections {
        target: root.voice
        function onAssetReady(assetId) {
            mediaController.refresh();
            timelineController.refresh();
            projectController.refresh();
            jobsController.refresh();
        }
        function onErrorOccurred(message) { root.lastError = message; }
    }

    Connections {
        // O Copiloto edita via core: a UI relê o estado (secao 109).
        target: copilotController
        function onProjectChangedExternally() {
            projectController.refresh();
            timelineController.refresh();
            mediaController.refresh();
        }
        function onErrorOccurred(message) {
            root.lastError = message;
        }
    }

    Connections {
        // Cortes multicam aplicados: a timeline mudou por fora (item 20).
        target: multicamController
        function onProjectChangedExternally() {
            timelineController.refresh();
            mediaController.refresh();
        }
        function onErrorOccurred(message) {
            root.lastError = message;
        }
    }

    Connections {target:timelineController;function onHistoryRestored() {multicamController.refresh();}}

    // A previa toca a TIMELINE (nao um arquivo solto): a cada mudanca na
    // timeline o player recebe a lista de clipes — o mesmo dado que o QML
    // desenha. Quem decide o que toca em cada instante e o `Sequence`, no
    // nucleo; aqui so ha a ligacao.
    Connections {
        target: timelineController
        function onErrorOccurred(message) { root.lastError = message; }
        function onCompositionViewSeekRequested(seconds) {
            root.abaMonitor = 0;
            playerController.seekSequence(seconds);
        }
        function onHistoryRefreshStarted(libraryOnly) {
            root.libraryHistoryRefresh = libraryOnly;
            if (libraryOnly) {
                root.libraryHistoryPlayhead = timelineController.playhead;
                root.preservarFonteNoRefresh = true;
            }
        }
        function onHistoryRestored() {
            projectController.refresh();
            mediaController.refresh();
            if (root.libraryHistoryRefresh) {
                if (playerController.mode !== "file")
                    playerController.seekSequence(root.libraryHistoryPlayhead);
                timelineController.setPlayhead(root.libraryHistoryPlayhead);
                root.preservarFonteNoRefresh = false;
                root.libraryHistoryRefresh = false;
            }
        }
        function onTimelineChanged() {
            projectController.refreshSequences();
            playerController.setSequence(
                timelineController.tracks, timelineController.duration, timelineController.fps,
                root.preservarFonteNoRefresh);
        }
    }

    Connections {
        target: gradeController
        function onGradeChanged() { playerController.refreshPreview(); }
    }

    Connections {
        // O playhead anda junto com a reproducao: o relogio e o do proprio
        // decodificador, entao imagem, som e cursor ficam casados.
        target: playerController
        function onSequenceTimeChanged() {
            if (playerController.mode === "sequence")
                timelineController.setPlayhead(playerController.sequenceTime);
        }
        function onErrorOccurred(message) {
            root.lastError = message;
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ---- 1. Cabecalho -----------------------------------------------
        // O pai nao tem margem: a borda inferior do cabecalho tem de
        // atravessar a janela inteira, como no `.editor-app-head` do web.
        TopBar {
            id: headerBar
            Layout.fillWidth: true
            Layout.leftMargin: Theme.pad
            Layout.rightMargin: Theme.pad
            projects: projectController
            exportDialog: exportDialog
            captionDialog: captionDialog
            settingsDialog: settingsDialog
            settings: settingsController
            commandHost: root
        }

        // Area de conteudo: esta sim com o padding do tema.
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: Theme.pad
            spacing: Theme.gap

            PvsPanel {
                objectName: "mediaDependenciesBanner"
                Layout.fillWidth: true
                visible: root.mediaDependencies.checked && !root.mediaDependencies.ready
                padding: 8
                RowLayout {
                    Layout.fillWidth: true
                    Label {
                        text: root.mediaDependencies.message || ""
                        color: Theme.yellow
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                    PvsButton {
                        objectName: "showMediaDependencies"
                        text: "Como resolver"
                        onClicked: mediaDependenciesDialog.open()
                    }
                }
            }

            // ---- 2. Barra de projeto ------------------------------------
            PvsPanel {
                Layout.fillWidth: true
                padding: 12
                spacing: 8

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    ComboBox {
                        id: seletorProjeto
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.controlHeight
                        model: projectController.projects
                        textRole: "name"
                        currentIndex: {
                            var ps = projectController.projects || [];
                            for (var i = 0; i < ps.length; i++) {
                                if (ps[i].projectId === projectController.currentProjectId)
                                    return i;
                            }
                            return -1;
                        }
                        displayText: currentIndex >= 0
                                     ? currentText
                                     : "Selecione ou crie um projeto"
                        onActivated: {
                            var ps = projectController.projects || [];
                            if (currentIndex >= 0 && currentIndex < ps.length)
                                projectController.openProject(ps[currentIndex].projectId);
                        }
                    }
                    PvsButton {
                        text: "Atualizar"
                        onClicked: projectController.refresh()
                    }
                    PvsButton {
                        objectName: "btnVersoesProjeto"
                        text: "Versões"
                        enabled: root.temProjeto
                        onClicked: root.executeCommand("view.project_versions")
                    }
                    PvsButton {
                        text: "Renomear"
                        enabled: root.temProjeto
                        onClicked: {
                            var atual = root.projetoAtual();
                            campoNome.text = atual ? atual.name : "";
                            root.modoProjeto = "renomear";
                        }
                    }
                    PvsButton {
                        objectName: "btnDuplicarProjeto"
                        text: "Duplicar"
                        enabled: root.temProjeto && !projectController.duplicationActive
                        onClicked: {
                            var atual = projectController.getProject(projectController.currentProjectId);
                            if (atual.projectId) duplicateProjectDialog.request(atual);
                        }
                    }
                    PvsButton {
                        objectName: "btnExcluirProjeto"
                        text: "Excluir"
                        variant: "danger"
                        enabled: root.temProjeto
                        onClicked: {
                            var atual = root.projetoAtual();
                            if (atual)
                                deleteProjectDialog.request(atual.projectId, atual.name);
                        }
                    }
                    PvsButton {
                        text: "Novo projeto"
                        variant: "primary"
                        onClicked: {
                            campoNome.text = "";
                            projectFormat.currentIndex = 0;
                            projectResolution.currentIndex = 0;
                            projectFps.text = "30";
                            root.aplicarFormatoProjeto();
                            root.lastError = "";
                            root.modoProjeto = "novo";
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    visible: root.modoProjeto !== ""

                    TextField {
                        id: campoNome
                        objectName: "newProjectName"
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.controlHeight
                        placeholderText: root.modoProjeto === "novo"
                                         ? "Nome do novo projeto"
                                         : "Novo nome do projeto"
                        onAccepted: root.confirmarProjeto()
                    }
                    PvsButton {
                        objectName: "confirmProject"
                        text: root.modoProjeto === "novo" ? "Criar" : "Salvar"
                        variant: "primary"
                        onClicked: root.confirmarProjeto()
                    }
                    PvsButton {
                        text: "Cancelar"
                        variant: "ghost"
                        onClicked: {
                            root.modoProjeto = "";
                            root.lastError = "";
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    visible: root.modoProjeto === "novo"
                    ColumnLayout {
                        Label { text: "Formato"; color: Theme.muted }
                        ComboBox {
                            id: projectFormat
                            objectName: "newProjectFormat"
                            model: ["Horizontal 16:9", "Vertical 9:16", "Personalizado"]
                            Layout.preferredWidth: 180
                            onActivated: {
                                if (currentIndex === 2) projectResolution.currentIndex = 4;
                                else if (projectResolution.currentIndex === 4) projectResolution.currentIndex = 0;
                                root.aplicarFormatoProjeto();
                            }
                        }
                    }
                    ColumnLayout {
                        Label { text: "Resolução"; color: Theme.muted }
                        ComboBox {
                            id: projectResolution
                            objectName: "newProjectResolution"
                            model: ["Full HD", "4K", "HD", "480p", "Personalizada"]
                            Layout.preferredWidth: 160
                            onActivated: {
                                if (currentIndex === 4) projectFormat.currentIndex = 2;
                                else if (projectFormat.currentIndex === 2) projectFormat.currentIndex = 0;
                                root.aplicarFormatoProjeto();
                            }
                        }
                    }
                    ColumnLayout {
                        Label { text: "Largura (px)"; color: Theme.muted }
                        TextField {
                            id: projectWidth
                            objectName: "newProjectWidth"
                            text: "1920"
                            Layout.preferredWidth: 110
                            validator: IntValidator { bottom: 320; top: 7680 }
                            onTextEdited: { projectResolution.currentIndex = 4; projectFormat.currentIndex = 2; }
                            onAccepted: root.confirmarProjeto()
                        }
                    }
                    ColumnLayout {
                        Label { text: "Altura (px)"; color: Theme.muted }
                        TextField {
                            id: projectHeight
                            objectName: "newProjectHeight"
                            text: "1080"
                            Layout.preferredWidth: 110
                            validator: IntValidator { bottom: 240; top: 4320 }
                            onTextEdited: { projectResolution.currentIndex = 4; projectFormat.currentIndex = 2; }
                            onAccepted: root.confirmarProjeto()
                        }
                    }
                    ColumnLayout {
                        Label { text: "FPS"; color: Theme.muted }
                        TextField {
                            id: projectFps
                            objectName: "newProjectFps"
                            text: "30"
                            Layout.preferredWidth: 100
                            validator: RegularExpressionValidator { regularExpression: /^\d+([.,]\d{1,6})?$/ }
                            onAccepted: root.confirmarProjeto()
                        }
                    }
                    Item { Layout.fillWidth: true }
                }

                RowLayout {
                    Layout.fillWidth: true
                    visible: projectController.duplicationActive || projectController.duplicationMessage !== ""
                    Label {
                        text: projectController.duplicationMessage
                        wrapMode: Text.Wrap
                        color: Theme.text
                        Layout.fillWidth: true
                    }
                    ProgressBar {
                        visible: projectController.duplicationActive
                        from: 0
                        to: 100
                        value: projectController.duplicationPercent
                        Layout.preferredWidth: 140
                    }
                    PvsButton {
                        objectName: "cancelProjectDuplication"
                        text: "Cancelar cópia"
                        visible: projectController.duplicationActive
                        onClicked: projectController.cancelDuplication()
                    }
                }
                Label {
                    visible: root.lastError !== ""
                    text: root.lastError
                    color: Theme.red
                    font.pixelSize: Theme.fontSm
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }

            // ---- 3. Workspace: Biblioteca | Previa | Ferramentas ---------
            SplitView {
                id: editorSplit
                objectName: "editorSplit"
                orientation: Qt.Vertical
                Layout.fillWidth: true
                Layout.fillHeight: true
                onResizingChanged: { if (!resizing) root.savePanelGeometry(); }
                handle: Rectangle {
                    implicitHeight: 8
                    color: SplitHandle.hovered || SplitHandle.pressed ? Theme.accent : Theme.bg
                }

            SplitView {
                id: workspaceSplit
                objectName: "workspaceSplit"
                visible: libraryHost.visible || monitorsHost.visible || toolsHost.visible
                SplitView.fillHeight: true
                // F14.05: o conteudo da biblioteca nao pode empurrar a timeline
                // para fora da janela em 1366x768. O piso vertical do workspace
                // deixa espaco para o minimo da timeline (MIN_PANEL_PX.timeline).
                SplitView.minimumHeight: Math.min(
                    Math.max(230, libraryPane.implicitHeight,
                        sourceMonitor.visible ? sourceMonitor.minimumUsableHeight + 52 : 0),
                    Math.max(230, editorSplit.height - 180))
                onResizingChanged: { if (!resizing) root.savePanelGeometry(); }
                handle: Rectangle {
                    implicitWidth: 8
                    color: SplitHandle.hovered || SplitHandle.pressed ? Theme.accent : Theme.bg
                }

                PanelHost {
                    id: libraryHost
                    objectName: "libraryHost"
                    workspace: root.workspace
                    panelKey: "library"
                    panelTitle: "Biblioteca"
                    minimumContentWidth: 320

                    SplitView.minimumWidth: Math.max(minimumContentWidth, workspaceSplit.width * 0.12)
                    SplitView.maximumWidth: workspaceSplit.width * 0.4
                    SplitView.preferredWidth: root.workspace.geometry.library * workspaceSplit.width
                    MediaBin {
                    anchors.fill: parent
                    id: libraryPane
                    objectName: "libraryPane"



                    controller: mediaController
                    player: playerController
                    timeline: timelineController
                    projects: projectController
                    host: root
                    sourceMonitor: sourceMonitor
                }
                }

                PanelHost {
                    id: monitorsHost
                    objectName: "monitorsHost"
                    workspace: root.workspace
                    panelKey: "monitors"
                    panelTitle: "Monitores"

                    SplitView.fillWidth: true
                    SplitView.minimumWidth: Math.max(260, workspaceSplit.width * 0.22)
                    ColumnLayout {
                    anchors.fill: parent


                    spacing: 8

                    // Monitores Fonte | Programa (itens 145/152): o Fonte
                    // mostra o asset antes da timeline; o Programa, a
                    // timeline. Cada um tem seu player independente.
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                                PvsButton {
                            small: true
                            checkable: true
                            text: "Programa"
                            visible: root.workspace.legacyPanels.program !== false
                            checked: root.abaMonitor === 0
                            onClicked: root.abaMonitor = 0
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Fonte"
                            visible: root.workspace.legacyPanels.source !== false
                            checked: root.abaMonitor === 1
                            onClicked: root.abaMonitor = 1
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Multicam"
                            checked: root.abaMonitor === 2
                            onClicked: root.abaMonitor = 2
                        }
                        PvsButton {
                            objectName: "trimMonitorTab"
                            small: true
                            checkable: true
                            text: "Trim"
                            checked: root.abaMonitor === 3
                            onClicked: {
                                if (root.abaMonitor === 3) root.fecharMonitorTrim();
                                else root.abrirMonitorTrim();
                            }
                        }
                    }

                    Player {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: root.temProjeto && root.abaMonitor === 0
                        controller: playerController
                        commandHost: root
                        captionController: captionController
                    }
                    SourceMonitor {
                        id: sourceMonitor
                        onContentOpened: root.abaMonitor = 1
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: root.temProjeto && root.abaMonitor === 1
                        media: mediaController
                        timeline: timelineController
                    }
                    MulticamMonitor {
                        id: multicamMonitor
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: root.temProjeto && root.abaMonitor === 2
                        controller: multicamController
                        media: mediaController
                        timeline: timelineController
                    }
                    TrimMonitor {
                        id: trimMonitor
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: root.temProjeto && root.abaMonitor === 3
                        controller: timelineController
                        media: mediaController
                        player: playerController
                    }
                    Welcome {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        visible: !root.temProjeto
                        controller: projectController
                    }
                }
                }

                PanelHost {
                    id: toolsHost
                    objectName: "toolsHost"
                    workspace: root.workspace
                    panelKey: "tools"
                    panelTitle: "Ferramentas"

                    SplitView.minimumWidth: Math.max(260, workspaceSplit.width * 0.12)
                    SplitView.maximumWidth: workspaceSplit.width * 0.4
                    SplitView.preferredWidth: root.workspace.geometry.inspector * workspaceSplit.width
                    PvsPanel {
                    anchors.fill: parent
                    id: toolsPane
                    objectName: "toolsPane"



                    title: "Ferramentas"
                    subtitle: "Edição não destrutiva"

                    // Abas em pilula, como a grade de botoes do `.editor-tools`
                    // do web. O StackLayout abaixo troca o painel.
                    Flow {
                        Layout.fillWidth: true
                        spacing: 6
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Clipe"
                            visible: root.workspace.legacyPanels.inspector !== false
                            checked: root.abaFerramentas === 0
                            onClicked: root.abaFerramentas = 0
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Copiloto"
                            visible: root.workspace.legacyPanels.copilot !== false
                            checked: root.abaFerramentas === 1
                            onClicked: root.abaFerramentas = 1
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Trabalhos"
                            checked: root.abaFerramentas === 2
                            onClicked: root.abaFerramentas = 2
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Efeitos"
                            visible: root.workspace.legacyPanels.effects !== false
                            checked: root.abaFerramentas === 3
                            onClicked: root.abaFerramentas = 3
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Curvas"
                            visible: root.workspace.legacyPanels.inspector !== false
                            checked: root.abaFerramentas === 4
                            onClicked: root.abaFerramentas = 4
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "QC"
                            visible: root.workspace.legacyPanels.qc !== false
                            checked: root.abaFerramentas === 5
                            onClicked: root.abaFerramentas = 5
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Sequências"
                            checked: root.abaFerramentas === 6
                            onClicked: root.abaFerramentas = 6
                        }
                        PvsButton {
                            small: true
                            checkable: true
                            text: "Histórico"
                            checked: root.abaFerramentas === 7
                            onClicked: root.abaFerramentas = 7
                        }
                        PvsButton {
                            objectName: "voiceTab"
                            small: true
                            checkable: true
                            text: "Voz"
                            visible: root.workspace.legacyPanels.audio !== false
                            checked: root.abaFerramentas === 8
                            onClicked: root.abaFerramentas = 8
                        }
                        PvsButton {
                            objectName: "mixTab"
                            small: true; checkable: true; text: "Mixagem"
                            checked: root.abaFerramentas === 9
                            onClicked: root.abaFerramentas = 9
                        }
                    }

                    StackLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        currentIndex: root.abaFerramentas

                        Inspector {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            embutido: true
                            timeline: timelineController
                            audio: audioController
                            media: mediaController
                            grade: gradeController
                            projectId: projectController.currentProjectId
                            onCompositionSlipRequested: function(clipId, viewId, contextToken) {
                                slipDialog.requestComposition(clipId, viewId, contextToken);
                            }
                            onCompositionTrimRequested: function(clipId, viewId, contextToken) {
                                temporalDialog.requestComposition(clipId, viewId, contextToken);
                            }
                            onCompositionRateRequested: function(clipId, viewId, contextToken) {
                                temporalDialog.requestCompositionRate(clipId, viewId, contextToken);
                            }
                            onCompositionRollRequested: function(clipId, viewId, contextToken) {
                                temporalDialog.requestCompositionRoll(clipId, viewId, contextToken);
                            }
                            onCompositionSlideRequested: function(clipId, viewId, contextToken) {
                                temporalDialog.requestCompositionSlide(clipId, viewId, contextToken);
                            }
                            onCompositionOwnerTemporalRequested: function(groupId, operation) {
                                temporalDialog.requestOwner(groupId, operation);
                            }
                        }
                        CopilotPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            controller: copilotController
                        }
                        JobsPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            controller: jobsController
                        }
                        EffectsBrowser {
                            objectName: "navegadorEfeitos"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            timeline: timelineController
                            grade: gradeController
                        }
                        KeyframeGraphEditor {
                            objectName: "editorDeCurvas"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            timeline: timelineController
                        }
                        QcPanel {
                            objectName: "painelQC"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            media: mediaController
                        }
                        SequencesPanel {
                            objectName: "painelSequencias"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            controller: projectController
                        }
                        HistoryPanel {
                            objectName: "painelHistorico"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            timeline: timelineController
                        }
                        VoicePanel {
                            objectName: "voicePanel"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            controller: root.voice
                            media: mediaController
                            timeline: timelineController
                            player: playerController
                        }
                        AudioMixPanel {
                            objectName: "audioMixPanel"
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            timeline: timelineController
                        }
                    }
                }
                }
            }

            // ---- 4. Timeline (faixa inferior, largura total) ------------
            PanelHost {
                    id: timelineHost
                    objectName: "timelineHost"
                    workspace: root.workspace
                    panelKey: "timeline"
                    panelTitle: "Timeline"
                    available: root.temProjeto
                    SplitView.minimumHeight: 180
                    SplitView.maximumHeight: editorSplit.height * 0.7
                    SplitView.preferredHeight: root.workspace.geometry.timeline * editorSplit.height
                    Timeline {
                    anchors.fill: parent
                id: timelinePane
                objectName: "timeline"



                controller: timelineController
                player: playerController
                commandHost: root
            }
                }
            }
        }

        // ---- 5. Barra de estado (item 412) -----------------------------
        // Ultima faixa da janela: fps, resolucao, proxy, render, GPU e
        // cache. So aparece com projeto aberto; os textos vem dos
        // controllers (QML nao calcula).
        PvsStatusBar {
            objectName: "barraDeEstado"
            Layout.fillWidth: true
            visible: root.temProjeto
            controller: statusBarController
            exportCtl: exportController
        }
    }

    ExportDialog {
        id: exportDialog
        objectName: "exportDialog"
        controller: exportController
        anchors.centerIn: parent
    }

    CaptionDialog {
        id: captionDialog
        objectName: "captionDialog"
        controller: captionController
        timeline: timelineController
        anchors.centerIn: parent
    }

    Settings {
        id: settingsDialog
        objectName: "settingsDialog"
        controller: settingsController
        cacheController: projectController.cache
        diagnosticsController: appController
        projectId: projectController.currentProjectId
        anchors.centerIn: parent
    }

    RecoveryDialog {
        id: recoveryDialog
        objectName: "recoveryDialog"
        controller: appController
        projects: projectController
        anchors.centerIn: parent
    }

    ProjectRepairDialog {
        id: projectRepairDialog
        controller: projectController
        anchors.centerIn: parent
    }

    Connections {
        target: projectController
        function onRepairRequested() { projectRepairDialog.open(); }
        function onVersionsRequested() { projectVersionsDialog.open(); }
    }

    ProjectVersionsDialog {
        id: projectVersionsDialog
        controller: projectController
        anchors.centerIn: parent
    }

    CommandPalette {
        id: commandPalette
        objectName: "commandPalette"
        controller: root.commands
        host: root
        anchors.centerIn: parent
    }

    ShortcutEditor {
        id: shortcutEditor
        objectName: "shortcutEditor"
        controller: root.commands
        anchors.centerIn: parent
    }

    Connections {
        target: root.commands
        function onErrorOccurred(message) { root.lastError = message; }
    }

    Connections {
        target: audioController
        function onErrorOccurred(message) { root.lastError = message; }
    }

    Connections {
        target: root.workspace
        function onErrorOccurred(message) { root.lastError = message; }
        function onGeometryChanged() { root.restorePanelGeometry(); }
    }

    ProjectDuplicateDialog {
        id: duplicateProjectDialog
        controller: projectController
        anchors.centerIn: parent
    }

    ProjectDeleteDialog {
        id: deleteProjectDialog
        objectName: "deleteProjectDialog"
        controller: projectController
        anchors.centerIn: parent
    }

    // Item 323: o Slip precisa de um delta numerico, que nao cabe num atalho
    // de tecla. O dialogo e o caminho da acao; a paleta usa o mesmo comando.
    TemporalEditDialog {
        id: temporalDialog
        objectName: "temporalDialog"
        controller: timelineController
        anchors.centerIn: parent
    }

    SlipDialog {
        id: slipDialog
        objectName: "slipDialog"
        controller: timelineController
        anchors.centerIn: parent
    }

    Connections {
        // "Ir para frase" posiciona o playhead (FASE 17).
        target: captionController
        function onProjectChangedExternally() {
            projectController.refresh();
            var playhead = timelineController.playhead;
            var fileOpen = playerController.mode === "file";
            root.preservarFonteNoRefresh = true;
            timelineController.refresh();
            root.preservarFonteNoRefresh = false;
            if (!fileOpen) playerController.seekSequence(playhead);
            timelineController.setPlayhead(playhead);
            mediaController.refresh();
            jobsController.refresh();
        }
        function onPhraseFound(seconds) {
            timelineController.setPlayhead(seconds);
        }
    }

    SetupWizard {
        id: setupWizard
        objectName: "setupWizard"
        controller: settingsController
        anchors.centerIn: parent
    }

    function passoFrame(n) {
        playerController.pauseSequence();
        timelineController.stepPlayhead(n);
        playerController.seekSequence(timelineController.playhead);
    }
    function irParaTempo(t) {
        timelineController.setPlayhead(t);
        playerController.seekSequence(timelineController.playhead);
    }

    function commandCheckable(action) {
        return action === "timeline.hand" || action === "timeline.toggle_snap" || action === "timeline.toggle_ripple_trim" || action.indexOf("multicam.angle_") === 0;
    }
    function commandChecked(action) {
        if (action.indexOf("multicam.angle_") === 0) {
            var angle=multicamController.angles[Number(action.split("_")[1])-1];
            return !!angle && angle.angleId === multicamController.activeAngleId;
        }
        if (action === "timeline.toggle_snap") return timelineController.snapEnabled;
        if (action === "timeline.hand") return timelineController.handTool;
        if (action === "timeline.toggle_ripple_trim") return timelineController.rippleTrimEnabled;
        return false;
    }
    function commandReason(action) {
        // Refresh availability when the selected clip changes without selection.
        var revision = timelineController.revision;
        if (action === "view.fullscreen" || action === "view.clean_feed")
            return playerController.composedActive ? "" : "Aguarde uma prévia composta do Programa.";
        if (action.indexOf("view.") === 0 && action !== "view.captions" && action !== "view.project_versions")
            return "";
        if (!temProjeto)
            return "Abra um projeto para usar este comando.";
        if (abaMonitor === 2 && action.indexOf("playback.") === 0) {
            if (action === "playback.pause") return "";
            return multicamMonitor.transport.available ? "" : "Aguarde o carregamento do multicam.";
        }
        if (action.indexOf("multicam.angle_") === 0)
            return abaMonitor === 2 && Number(action.split("_")[1]) <= multicamController.angles.length ? "" : "Escolha um ângulo no monitor Multicam.";
        if (abaMonitor === 1 && action.indexOf("playback.") === 0) {
            if (action === "playback.pause") return "";
            return sourceMonitor.canTransport ? "" : "Aguarde o carregamento da fonte.";
        }
        if (abaMonitor === 1 && (action === "timeline.region_in" || action === "timeline.region_out"))
            return sourceMonitor.canMark ? "" : "Aguarde o carregamento da fonte.";
        var selected = timelineController.selectionCount;
        if (action.indexOf("timeline.nudge_") === 0)
            return timelineController.nudgeUnavailableReason();
        if (timelineController.selectedCompositionId &&
                ["timeline.copy", "timeline.duplicate", "timeline.delete", "timeline.ripple_delete", "timeline.clear_selection"].indexOf(action) >= 0)
            selected = 1;
        if (action === "timeline.clear_selection" && (timelinePane.panning || timelineController.handTool)) return "";
        if (["timeline.delete", "timeline.ripple_delete", "timeline.split_selected",
             "timeline.copy", "timeline.duplicate", "timeline.clear_selection", "timeline.nest"].indexOf(action) >= 0
                && selected === 0)
            return "Selecione um clipe na timeline.";
        if (action === "timeline.flatten" && (selected !== 1
                || !timelineController.clipInfo(timelineController.selectedClipId).sequenceId))
            return "Selecione uma sequência aninhada para achatar.";
        if (action === "timeline.paste" && !timelineController.hasClipboard)
            return "Copie um clipe antes de colar.";
        if (action === "timeline.export_marker_csv" && timelineController.markers.length === 0)
            return "Adicione um marcador para exportar.";
        if (action === "timeline.close_gap" && timelineController.duration <= 0)
            return "Adicione um clipe à timeline.";
        if (action === "timeline.group" && selected < 2)
            return "Selecione pelo menos dois clipes para agrupar.";
        if (action === "timeline.ungroup" && selected < 1)
            return "Selecione um grupo para desagrupar.";
        if (action === "timeline.join" && selected < 2)
            return "Selecione pelo menos dois trechos contíguos.";
        if (["timeline.delete", "timeline.ripple_delete", "timeline.split_selected",
             "timeline.group", "timeline.ungroup", "timeline.join", "timeline.nest", "timeline.flatten"].indexOf(action) >= 0) {
            var lockedReason = timelineController.selectionLockedReason();
            if (lockedReason !== "") return lockedReason;
        }
        // Item 323: o Slip depende do alvo ser um unico trecho de midia (ou um
        // par A/V) e de nenhum cadeado no caminho. O motivo vem do controller.
        if (["timeline.roll", "timeline.slide", "timeline.extend", "timeline.rate_stretch"].indexOf(action) >= 0)
            return timelineController.temporalRefusalReason(action.split(".")[1]);
        if (action === "timeline.slip")
            return timelineController.slipRefusalReason();
        // Item 328: o monitor de trim depende de um alvo valido (o motivo vem
        // do controller). Com o modo aberto, o comando serve para SAIR.
        if (action === "timeline.trim_monitor")
            return timelineController.trimMonitorActive ? "" : timelineController.trimMonitorRefusalReason();
        // A propriedade mantém a disponibilidade ligada ao histórico.
        var historyIndex = timelineController.historyIndex;
        var historyItems = timelineController.historyItems;
        if (action === "edit.undo" && historyIndex === 0)
            return "Nenhuma edição para desfazer.";
        if (action === "edit.redo" && historyIndex >= Math.max(0, historyItems.length - 1))
            return "Nenhuma edição para refazer.";
        if ((action.indexOf("playback.") === 0 || action === "timeline.split")
                && timelineController.duration <= 0)
            return "Adicione um clipe à timeline.";
        return "";
    }

    function executeCommand(action) {
        var reason = commandReason(action);
        if (reason) { lastError = reason; return false; }
        if (action.indexOf("multicam.angle_") === 0) {
            multicamController.activateAngleIndex(Number(action.split("_")[1])-1);return true;
        }
        if (abaMonitor === 2 && action.indexOf("playback.") === 0) {
            var transport=multicamMonitor.transport;
            switch (action) {
            case "playback.play":return transport.toggle();
            case "playback.pause":return transport.pause();
            case "playback.start":return transport.boundary(false);
            case "playback.end":return transport.boundary(true);
            case "playback.jkl_reverse":return transport.jkl(-1,false);
            case "playback.jkl_forward":return transport.jkl(1,false);
            case "playback.shuttle_reverse":return transport.jkl(-1,true);
            case "playback.shuttle_forward":return transport.jkl(1,true);
            case "playback.previous_frame":return transport.step(-1);
            case "playback.next_frame":return transport.step(1);
            case "playback.previous_ten":return transport.step(-10);
            case "playback.next_ten":return transport.step(10);
            }
        }
        if (abaMonitor === 1 && action.indexOf("playback.") === 0) {
            switch (action) {
            case "playback.play": return sourceMonitor.togglePlayback();
            case "playback.pause": return sourceMonitor.pausePlayback();
            case "playback.start": return sourceMonitor.seekBoundary(false);
            case "playback.end": return sourceMonitor.seekBoundary(true);
            case "playback.jkl_reverse": return sourceMonitor.jkl(-1, false);
            case "playback.jkl_forward": return sourceMonitor.jkl(1, false);
            case "playback.shuttle_reverse": return sourceMonitor.jkl(-1, true);
            case "playback.shuttle_forward": return sourceMonitor.jkl(1, true);
            case "playback.previous_frame": return sourceMonitor.stepFrames(-1);
            case "playback.next_frame": return sourceMonitor.stepFrames(1);
            case "playback.previous_ten": return sourceMonitor.stepFrames(-10);
            case "playback.next_ten": return sourceMonitor.stepFrames(10);
            }
        }
        switch (action) {
        case "view.command_palette":
            commandPalette.previousFocus = root.activeFocusItem;
            commandPalette.open(); break;
        case "view.shortcuts": shortcutEditor.open(); break;
        case "view.reset_layout": return workspace.resetLayout();
        case "view.layouts": layoutDialog.open(); break;
        case "view.settings": settingsDialog.open(); break;
        case "view.captions": captionDialog.open(); break;
        case "view.project_versions": return projectController.showVersions();
        case "view.fullscreen": return playerController.programOutput.toggleScreenName(root.screen.name);
        case "view.clean_feed": return playerController.programOutput.toggleSelected();
        case "export.start": exportDialog.open(); break;
        case "playback.play":
            if (abaMonitor === 1) return sourceMonitor.togglePlayback();
            playerController.toggleSequence(); break;
        case "playback.jkl_reverse":
            // Item 330: no modo JKL trim a tecla mexe na BORDA do trecho; fora
            // dele, e transporte (como sempre).
            if (timelineController.jklTrimEnabled) return timelineController.jklTrimStep(-1);
            return playerController.jklReverse();
        case "playback.jkl_forward":
            if (timelineController.jklTrimEnabled) return timelineController.jklTrimStep(1);
            return playerController.jklForward();
        case "playback.pause":
            if (timelineController.jklTrimEnabled) { timelineController.jklTrimStop(); break; }
            if (abaMonitor === 1) return sourceMonitor.pausePlayback();
            playerController.pauseSequence(); break;
        case "playback.shuttle_reverse": return playerController.shuttleReverse();
        case "playback.shuttle_forward": return playerController.shuttleForward();
        case "playback.previous_frame": passoFrame(-1); break;
        case "playback.next_frame": passoFrame(1); break;
        case "playback.previous_ten": passoFrame(-10); break;
        case "playback.next_ten": passoFrame(10); break;
        case "playback.start":
            if (abaMonitor === 1) return sourceMonitor.seekBoundary(false);
            irParaTempo(0); break;
        case "playback.end":
            if (abaMonitor === 1) return sourceMonitor.seekBoundary(true);
            irParaTempo(timelineController.duration); break;
        case "timeline.split": return timelineController.splitAllAtPlayhead();
        case "timeline.split_selected": return timelineController.splitSelectedAtPlayhead();
        case "timeline.delete": return timelineController.deleteSelected();
        case "timeline.ripple_delete": return timelineController.rippleDeleteSelected();
        case "timeline.clear_selection": if (!timelinePane.cancelHandNavigation()) timelineController.clearSelection(); break;
        case "timeline.copy": return timelineController.copySelected();
        case "timeline.paste": return timelineController.pasteAtPlayhead();
        case "timeline.duplicate": return timelineController.duplicateSelected();
        case "timeline.group": return timelineController.groupSelected();
        case "timeline.ungroup": return timelineController.ungroupSelected();
        case "timeline.join": return timelineController.joinSelected();
        case "timeline.nudge_left": return timelineController.nudgeSelectedFrames(-1);
        case "timeline.nudge_right": return timelineController.nudgeSelectedFrames(1);
        case "timeline.nudge_left_ten": return timelineController.nudgeSelectedFrames(-10);
        case "timeline.nudge_right_ten": return timelineController.nudgeSelectedFrames(10);
        case "timeline.toggle_ripple_trim": timelineController.rippleTrimEnabled = !timelineController.rippleTrimEnabled; break;
        case "timeline.toggle_snap": timelineController.setSnapEnabled(!timelineController.snapEnabled); break;
        case "timeline.close_gap": return timelineController.rippleDeleteGapUnderPlayhead();
        case "timeline.nest": return timelineController.nestSelected();
        case "timeline.flatten": return timelineController.flattenSelected();
        case "timeline.add_text": return timelineController.addTextClip("Novo cartão", timelineController.playhead, 3.0);
        case "timeline.export_marker_csv": return timelinePane.requestMarkerExport();
        case "timeline.zoom_in": timelinePane.adjustZoom(1.25); break;
        case "timeline.zoom_out": timelinePane.adjustZoom(0.8); break;
        case "timeline.hand": return timelinePane.toggleHandTool();
        case "timeline.slip": slipDialog.request(); break;
        case "timeline.roll": temporalDialog.request("roll"); break;
        case "timeline.slide": temporalDialog.request("slide"); break;
        case "timeline.extend": temporalDialog.request("extend"); break;
        case "timeline.rate_stretch": temporalDialog.request("rate_stretch"); break;
        case "timeline.trim_monitor":
            if (timelineController.trimMonitorActive) root.fecharMonitorTrim();
            else root.abrirMonitorTrim();
            break;
        case "timeline.marker": return timelineController.addMarkerAtPlayhead();
        case "timeline.region_in": return abaMonitor === 1 ? sourceMonitor.marcarIn() : timelineController.setRegionIn();
        case "timeline.region_out": return abaMonitor === 1 ? sourceMonitor.marcarOut() : timelineController.setRegionOut();
        case "edit.undo": return timelineController.undoLast();
        case "edit.redo": return timelineController.redoLast();
        default: lastError = "Comando desconhecido."; return false;
        }
        return true;
    }

    Instantiator {
        model: root.commands ? root.commands.actions : []
        delegate: Shortcut {
            required property var modelData
            context: Qt.ApplicationShortcut
            sequence: modelData.shortcut
            autoRepeat: false
            enabled: modelData.shortcut !== "" && !modelData.conflict
                && !playerController.programOutput.focused
                && !root.dialogoAberto && !root.campoDeTextoAtivo
                && root.commandReason(modelData.action) === ""
            onActivated: root.executeCommand(modelData.action)
        }
    }

    function savePanelGeometry() {
        if (workspaceSplit.width <= 0 || editorSplit.height <= 0) return;
        workspace.saveDockSizes({library:libraryHost.visible ? libraryHost.width : 0,
            inspector:toolsHost.visible ? toolsHost.width : 0,monitor:monitorsHost.visible ? monitorsHost.width : 0},
            {timeline:timelineHost.visible ? timelineHost.height : 0,workspace:workspaceSplit.visible ? workspaceSplit.height : 0});
    }
    function restorePanelGeometry() {
        if (workspaceSplit.width <= 0 || editorSplit.height <= 0) return;
        var dpr = (root.Screen && root.Screen.devicePixelRatio > 0) ? root.Screen.devicePixelRatio : 1;
        var rawDpi = (root.Screen && root.Screen.pixelDensity > 0) ? root.Screen.pixelDensity * 25.4 : 96;
        var dpi = Math.max(rawDpi, 96 * dpr);
        var docked = workspace.dockedSizes(workspaceSplit.width, editorSplit.height, dpi);
        var sizes = workspace.geometry;
        libraryHost.SplitView.preferredWidth = (docked.library > 0) ? docked.library : (sizes.library * workspaceSplit.width);
        toolsHost.SplitView.preferredWidth = (docked.inspector > 0) ? docked.inspector : (sizes.inspector * workspaceSplit.width);
        timelineHost.SplitView.preferredHeight = (docked.timeline > 0) ? docked.timeline : (sizes.timeline * editorSplit.height);
    }

    LayoutDialog {
        id: layoutDialog
        workspace: root.workspace
        uiState: ({tools: root.abaFerramentas, monitor: root.abaMonitor})
        anchors.centerIn: parent
    }
    Connections {
        target: root.workspace
        function onLayoutApplied(ui) { root.applyWorkspaceTabs(ui); Qt.callLater(root.restorePanelGeometry); }
    }
    Connections {
        target: settingsController
        function onSettingsChanged() { Theme.textScale = settingsController.textScale; }
    }

    function applyWorkspaceTabs(ui) {
        var tool = Math.max(0, Math.min(9, Number(ui.tools || 0)));
        var flags = ({0:"inspector",1:"copilot",3:"effects",4:"inspector",5:"qc",8:"audio"});
        if (flags[tool] && !workspace.legacyVisible(flags[tool])) tool = 2;
        root.abaFerramentas = tool;
        var monitor = Math.max(0, Math.min(3, Number(ui.monitor || 0)));
        if (monitor === 0 && !workspace.legacyVisible("program")) monitor = workspace.legacyVisible("source") ? 1 : 2;
        if (monitor === 1 && !workspace.legacyVisible("source")) monitor = workspace.legacyVisible("program") ? 0 : 2;
        root.abaMonitor = monitor;
    }
    Component.onCompleted: {
        Theme.textScale = settingsController.textScale;
        root.applyWorkspaceTabs(workspace.uiState);
        appController.refreshMediaDependencies();
        Qt.callLater(root.restorePanelGeometry);
        // Primeira execução: assistente antes de tudo (equivale ao setup.html).
        if (!settingsController.isConfigured())
            setupWizard.open();
        else if (appController.needsRecovery())
            recoveryDialog.open();
    }
    MediaDependenciesDialog {
        id: mediaDependenciesDialog
        controller: appController
        anchors.centerIn: parent
    }
}
