import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Biblioteca de midia (Fase 2, secao 91): importar video, audio e foto,
// arrastar arquivos do SO para dentro, arrastar assets para fora.
// Fala SOMENTE com o MediaController via `controller`.
//
// Espelha `.editor-library-panel` do frontend web: cartao com titulo, selo de
// tipo colorido por kind e o mesmo esquema de arrasto.
PvsPanel {
    id: bin
    required property var controller
    // Player opcional: quando presente, cada asset ganha botao de preview.
    property var player: null
    // Timeline opcional: habilita o caminho SEM arrasto (duplo-clique e o
    // botao "+"). O arrasto do Qt falha calado quando o tipo MIME nao casa,
    // entao a Biblioteca precisa de uma porta de entrada que nao dependa
    // dele.
    property var timeline: null
    property var projects: null
    property var host: null
    property var sourceMonitor: null
    property string contextAssetId: ""
    readonly property var contextAsset: {
        var list = bin.controller ? (bin.controller.assets || []) : [];
        for (var i = 0; i < list.length; ++i)
            if (list[i].assetId === bin.contextAssetId)
                return list[i];
        return null;
    }

    property bool importing: false
    property string lastError: ""
    property string importFile: ""
    property string importPhase: ""
    property string importStatus: ""
    property int importPercent: 0
    property bool cancelRequested: false
    // Asset aguardando escolha do arquivo de proxy externo (item 249).
    property string attachAssetId: ""
    property string relinkAssetId: ""
    property string relinkProjectId: ""
    property var removal: ({})
    property string folderAction: "create"
    property string folderProjectId: ""
    property string folderId: ""
    property int folderRevision: 0
    property var activeFolderPopup: null
    readonly property bool modalOpen: proxyToolsDialog.visible || folderDialog.visible || removeDialog.visible
        || relinkDialog.visible || attachDialog.visible || conversionFolderDialog.visible || fileDialog.visible
        || folderFilter.popup.visible || mediaSortBox.popup.visible || presetBox.popup.visible || autoBox.popup.visible
        || assetContextMenu.visible || (activeFolderPopup !== null && activeFolderPopup.visible)

    function openAssetContextMenu(sourceItem, x, y, assetId) {
        bin.contextAssetId = String(assetId || "");
        if (!bin.contextAsset) return;
        var pt = sourceItem ? sourceItem.mapToItem(bin, x, y) : Qt.point(x, y);
        var px = Math.max(0, Math.min(pt.x, Math.max(0, bin.width - 180)));
        var py = Math.max(0, Math.min(pt.y, Math.max(0, bin.height - 40)));
        assetContextMenu.popup(bin, px, py);
    }

    Menu {
        id: assetContextMenu
        objectName: "assetContextMenu"
        popupType: Popup.Item
        property var previousFocus: null
        onAboutToShow: previousFocus = bin.host ? bin.host.activeFocusItem : null
        onClosed: Qt.callLater(function() {
            if (assetContextMenu.previousFocus && (!bin.host || !bin.host.dialogoAberto))
                assetContextMenu.previousFocus.forceActiveFocus();
        })
        MenuItem {
            id: assetContextOpenSource
            objectName: "assetContext_openSource"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset ? "Nenhuma mídia selecionada."
                : (bin.sourceMonitor === null ? "Monitor Fonte indisponível."
                : (asset.offline ? "Arquivo ausente no disco; religue antes de abrir." : ""))
            text: "Abrir no monitor Fonte"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextOpenSource.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (!a || !bin.sourceMonitor) return;
                bin.sourceMonitor.openAsset(a.assetId);
                if (bin.host) bin.host.abaMonitor = 1;
            }
        }
        MenuItem {
            id: assetContextAddTimeline
            objectName: "assetContext_addTimeline"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset ? "Nenhuma mídia selecionada."
                : (bin.timeline === null ? "Timeline indisponível."
                : (bin.importing ? "Aguarde o fim da importação."
                : (asset.offline ? "Arquivo ausente no disco; religue antes de adicionar." : "")))
            text: "Adicionar à timeline no playhead"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextAddTimeline.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (a) bin.paraTimeline(a.assetId);
            }
        }
        MenuItem {
            id: assetContextPreview
            objectName: "assetContext_preview"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset ? "Nenhuma mídia selecionada."
                : (bin.player === null ? "Player indisponível."
                : (asset.kind === "image" ? "Imagens não têm pré-visualização contínua."
                : (asset.offline ? "Arquivo ausente no disco; religue antes de reproduzir." : "")))
            text: "Pré-visualizar mídia"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextPreview.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (a && bin.player) bin.player.playFile(bin.controller.playablePath(a.assetId));
            }
        }
        MenuSeparator {}
        MenuItem {
            id: assetContextFavorite
            objectName: "assetContext_favorite"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset ? "Nenhuma mídia selecionada."
                : ((bin.importing || bin.controller.relink.busy) ? "Aguarde a operação atual." : "")
            text: "Favorito"
            checkable: true
            checked: !!asset && !!asset.favorite
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextFavorite.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (a) bin.controller.library.setFavorite(a.assetId, !a.favorite);
            }
        }
        MenuItem {
            id: assetContextPreviews
            objectName: "assetContext_previews"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset ? "Nenhuma mídia selecionada."
                : ((bin.controller.tasks.active || bin.importing) ? "Aguarde a tarefa atual terminar." : "")
            text: "Gerar/atualizar prévias"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextPreviews.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (a) bin.controller.tasks.startPreviews(a.assetId);
            }
        }
        MenuItem {
            id: assetContextGenerateProxy
            objectName: "assetContext_generateProxy"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset || asset.kind !== "video" ? "Disponível apenas para vídeo."
                : (asset.hasProxy ? "Este vídeo já usa proxy."
                : ((bin.controller.tasks.active || bin.importing) ? "Aguarde a tarefa atual terminar." : ""))
            text: "Gerar proxy (" + bin.presetAtual() + ")"
            visible: !!asset && asset.kind === "video" && !asset.hasProxy
            height: visible ? implicitHeight : 0
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextGenerateProxy.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (a) bin.controller.createProxyWithPreset(a.assetId, bin.presetAtual());
            }
        }
        MenuItem {
            id: assetContextAttachProxy
            objectName: "assetContext_attachProxy"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset || asset.kind !== "video" ? "Disponível apenas para vídeo."
                : (asset.hasProxy ? "Desanexe o proxy atual antes de anexar outro."
                : ((bin.importing || bin.controller.relink.busy) ? "Aguarde a operação atual." : ""))
            text: "Anexar proxy externo…"
            visible: !!asset && asset.kind === "video" && !asset.hasProxy
            height: visible ? implicitHeight : 0
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextAttachProxy.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (!a) return;
                bin.attachAssetId = a.assetId;
                attachDialog.open();
            }
        }
        MenuItem {
            id: assetContextDetachProxy
            objectName: "assetContext_detachProxy"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset || !asset.hasProxy ? "Nenhum proxy anexado a esta mídia."
                : ((bin.importing || bin.controller.relink.busy) ? "Aguarde a operação atual." : "")
            text: "Desanexar proxy"
            visible: !!asset && !!asset.hasProxy
            height: visible ? implicitHeight : 0
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextDetachProxy.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (a && bin.controller.detachProxy(a.assetId) && bin.player)
                    bin.player.invalidatePaths();
            }
        }
        MenuSeparator {}
        MenuItem {
            id: assetContextRelink
            objectName: "assetContext_relink"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset ? "Nenhuma mídia selecionada."
                : ((bin.importing || bin.controller.relink.busy) ? "Aguarde a operação atual." : "")
            text: "Religar arquivo…"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextRelink.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (!a) return;
                bin.lastError = "";
                bin.relinkAssetId = a.assetId;
                bin.relinkProjectId = bin.controller.projectId;
                relinkDialog.open();
            }
        }
        MenuItem {
            id: assetContextRemove
            objectName: "assetContext_remove"
            readonly property var asset: bin.contextAsset
            readonly property string reason: !asset ? "Nenhuma mídia selecionada."
                : ((bin.importing || bin.controller.relink.busy) ? "Aguarde a operação atual." : "")
            text: "Remover da biblioteca…"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: assetContextRemove.hovered && reason !== ""
            onTriggered: {
                var a = asset;
                assetContextMenu.close();
                if (!a) return;
                bin.removal = bin.controller.removalInfo(a.assetId);
                if (bin.removal.assetId) removeDialog.open();
            }
        }
    }

    function folderEntries(includeAll) {
        var rows = includeAll ? [{ binId: "*", name: "Todas as pastas" }] : [];
        rows.push({ binId: "", name: "Sem pasta" });
        var folders = bin.controller.library.bins;
        for (var i = 0; i < folders.length; ++i) rows.push(folders[i]);
        return rows;
    }

    function folderIndex(folderId, includeAll) {
        var rows = folderEntries(includeAll);
        for (var i = 0; i < rows.length; ++i)
            if (rows[i].binId === folderId) return i;
        return 0;
    }

    function openFolderDialog(action) {
        bin.lastError = "";
        bin.folderAction = action;
        bin.folderProjectId = bin.controller.projectId;
        bin.folderRevision = bin.controller.library.revision;
        bin.folderId = bin.controller.library.currentBin;
        folderName.text = action === "create" ? ""
            : folderFilter.model[folderFilter.currentIndex].name;
        folderDialog.open();
    }
    // Seleção para a fila sequencial de entrega TV Box.
    property var tvBoxSelection: []

    // Proxy Manager (plano Premiere, itens 247-251): preset padrao, toggle
    // [ ORIGINAL ] <-> [ PROXY ] e modo automatico. Valores espelham
    // `media.proxySettings` (o controller avisa via proxySettingsChanged).
    function presetAtual() {
        return String(bin.controller.proxySettings
                      ? bin.controller.proxySettings.proxyPreset || "720p" : "720p");
    }

    title: "Biblioteca"
    subtitle: bin.controller.assets.length === 0
        ? "Nenhuma mídia importada"
        : bin.controller.library.visibleAssets.length + " de " + bin.controller.assets.length + " arquivo(s)"

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        TextField {
            objectName: "mediaSearch"
            Layout.fillWidth: true
            Layout.minimumWidth: 40
            placeholderText: "Buscar nome, tags ou descrição"
            text: bin.controller.library.query
            onTextEdited: bin.controller.library.query = text
        }
        CheckBox {
            id: favoritesOnlyBox
            objectName: "mediaFavoritesOnly"
            text: "★"
            checked: bin.controller.library.favoritesOnly
            onToggled: bin.controller.library.favoritesOnly = checked
            ToolTip.text: "Mostrar apenas favoritos"
            ToolTip.visible: favoritesOnlyBox.hovered
        }
        ComboBox {
            id: mediaSortBox
            objectName: "mediaSort"
            Layout.preferredWidth: 100
            Layout.minimumWidth: 70
            model: ["Ordem de importação", "Nome A–Z", "Maior duração", "Tipo e nome"]
            currentIndex: Math.max(0, ["import", "name", "duration", "kind"].indexOf(bin.controller.library.sort))
            onActivated: bin.controller.library.sort = ["import", "name", "duration", "kind"][currentIndex]
        }
    }

    ContentSearchPanel {
        Layout.fillWidth: true
        controller: bin.controller.contentSearch
        media: bin.controller
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 4
        ComboBox {
            id: folderFilter
            objectName: "mediaBinFilter"
            Layout.fillWidth: true
            Layout.minimumWidth: 50
            textRole: "name"
            model: bin.folderEntries(true)
            currentIndex: bin.folderIndex(bin.controller.library.currentBin, true)
            onActivated: bin.controller.library.currentBin = model[currentIndex].binId
        }
        PvsButton {
            objectName: "mediaNewBin"
            text: "Nova pasta"
            small: true
            enabled: bin.controller.projectId !== "" && !bin.importing && !bin.controller.relink.busy
            onClicked: bin.openFolderDialog("create")
        }
        PvsButton {
            id: renameFolderButton
            objectName: "mediaRenameBin"
            text: "✎"
            small: true
            enabled: bin.controller.library.currentBin !== "*" && bin.controller.library.currentBin !== ""
                     && !bin.importing && !bin.controller.relink.busy
            ToolTip.text: "Renomear pasta"
            ToolTip.visible: renameFolderButton.hovered
            onClicked: bin.openFolderDialog("rename")
        }
        PvsButton {
            id: deleteFolderButton
            objectName: "mediaDeleteBin"
            text: "−"
            small: true
            enabled: renameFolderButton.enabled
            ToolTip.text: "Excluir pasta virtual; mídias voltam para Sem pasta"
            ToolTip.visible: deleteFolderButton.hovered
            onClicked: bin.openFolderDialog("delete")
        }
    }


    Dialog {
        id: folderDialog
        objectName: "mediaBinDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: 440
        height: 260
        title: bin.folderAction === "create" ? "Nova pasta virtual"
             : bin.folderAction === "rename" ? "Renomear pasta" : "Excluir pasta virtual?"
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: bin.folderAction === "delete"
                    ? "As mídias desta pasta voltam para Sem pasta. Os arquivos permanecem no projeto."
                    : "Pastas organizam a biblioteca sem mover os arquivos no disco."
                color: Theme.text
            }
            TextField {
                id: folderName
                objectName: "mediaBinName"
                Layout.fillWidth: true
                visible: bin.folderAction !== "delete"
                placeholderText: "Nome da pasta"
                maximumLength: 60
            }
            Label {
                objectName: "mediaBinError"
                Layout.fillWidth: true
                visible: bin.lastError !== ""
                text: bin.lastError
                wrapMode: Text.Wrap
                color: Theme.red
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                PvsButton {
                    objectName: "mediaBinCancel"
                    text: "Cancelar"
                    onClicked: folderDialog.close()
                }
                PvsButton {
                    objectName: "mediaBinConfirm"
                    text: bin.folderAction === "delete" ? "Excluir pasta" : "Salvar"
                    enabled: bin.folderAction === "delete" || folderName.text.trim() !== ""
                    onClicked: {
                        if (bin.controller.library.changeBin(bin.folderAction, bin.folderId,
                                folderName.text, bin.folderProjectId, bin.folderRevision))
                            folderDialog.close();
                    }
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Label {
            visible: bin.importing
            text: (bin.importPhase === "preview" ? "Preparando prévia: " : (bin.importPhase === "proxy" ? "Gerando proxy: " : "Importando: ")) + bin.importFile + " · " + bin.importPercent + "%"
            color: Theme.accent
            font.pixelSize: Theme.fontSm
            Layout.fillWidth: true
        }
        Item { Layout.fillWidth: true; visible: !bin.importing }
        PvsButton {
            objectName: "mediaProxySettings"
            text: "Proxies…"
            small: true
            visible: !bin.importing
            onClicked: proxyToolsDialog.open()
        }
        PvsButton {
            visible: true
            enabled: (!bin.importing || !bin.cancelRequested)
                     && !bin.controller.relink.busy
            text: !bin.importing ? "Importar"
                 : bin.cancelRequested ? "Cancelando…" : "Cancelar"
            variant: bin.importing ? "ghost" : "primary"
            onClicked: {
                if (bin.importing)
                    bin.controller.cancelImport();
                else
                    fileDialog.open();
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth:true
        visible:bin.controller.tasks.status !== "idle"
        Label {Layout.fillWidth:true;wrapMode:Text.Wrap;text:bin.controller.tasks.message;color:bin.controller.tasks.status === "failed" ? Theme.red : Theme.muted}
        ProgressBar {objectName:"mediaTaskProgress";Layout.fillWidth:true;from:0;to:100;value:bin.controller.tasks.progress;visible:bin.controller.tasks.active}
        RowLayout {
            PvsButton {objectName:"mediaTaskCancel";text:"Cancelar processamento";small:true;visible:bin.controller.tasks.active;enabled:bin.controller.tasks.status !== "canceling";onClicked:bin.controller.tasks.cancel()}
            PvsButton {objectName:"mediaTaskRetry";text:"Tentar novamente";small:true;visible:bin.controller.tasks.canRetry;onClicked:bin.controller.tasks.retry()}
        }
    }
    Connections {
        target:bin.controller.tasks
        function onChanged() { if (bin.controller.tasks.status === "running") bin.lastError=""; }
    }

    RowLayout {
        visible: bin.tvBoxSelection.length > 0 || bin.controller.tvBoxConversionActive
        Layout.fillWidth: true
        spacing: 8
        Label {
            Layout.fillWidth: true
            text: bin.tvBoxSelection.length > 0
                  ? bin.tvBoxSelection.length + " vídeo(s) na fila · original preservado · todas as faixas de áudio"
                  : "Marque vídeos para converter um por vez em 480p · mantém as faixas de áudio"
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            elide: Text.ElideRight
        }
        PvsButton {
            text: "Converter 480p"
            small: true
            variant: "primary"
            enabled: bin.tvBoxSelection.length > 0 && !bin.controller.tvBoxConversionActive
            onClicked: conversionFolderDialog.open()
        }
    }

    FolderDialog {
        id: conversionFolderDialog
        title: "Salvar conversões 480p"
        onAccepted: {
            if (bin.controller.startTvBoxConversionQueue(
                    bin.tvBoxSelection, selectedFolder.toLocalFile()))
                bin.tvBoxSelection = [];
        }
    }

    RowLayout {
        visible: bin.controller.tvBoxConversionMessage !== ""
        Layout.fillWidth: true
        spacing: 8
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 3
            Label {
                Layout.fillWidth: true
                text: bin.controller.tvBoxConversionMessage
                color: bin.controller.tvBoxConversionActive ? Theme.accent : Theme.muted
                font.pixelSize: Theme.fontXs
                wrapMode: Text.Wrap
            }
            ProgressBar {
                Layout.fillWidth: true
                visible: bin.controller.tvBoxConversionActive
                from: 0
                to: 100
                value: bin.controller.tvBoxConversionProgress
            }
        }
        PvsButton {
            visible: bin.controller.tvBoxConversionActive
            text: "Cancelar"
            small: true
            variant: "ghost"
            onClicked: bin.controller.cancelTvBoxConversionQueue()
        }
        PvsButton {
            visible: !bin.controller.tvBoxConversionActive
                     && bin.controller.tvBoxConversionOutputs.length > 0
            text: "Abrir pasta"
            small: true
            variant: "ghost"
            onClicked: bin.controller.openTvBoxOutputFolder()
        }
    }

    ProgressBar {
        visible: bin.importing
        Layout.fillWidth: true
        from: 0
        to: 100
        value: bin.importPercent
        indeterminate: false
    }

    Label {
        visible: !bin.importing && bin.importStatus !== ""
        text: bin.importStatus
        color: Theme.muted
        font.pixelSize: Theme.fontSm
        wrapMode: Text.Wrap
        Layout.fillWidth: true
    }

    FileDialog {
        id: fileDialog
        objectName: "mediaImportFileDialog"
        title: "Importar mídia"
        fileMode: FileDialog.OpenFiles
        nameFilters: [
            "Vídeo e áudio (*.mp4 *.mov *.mkv *.webm *.m4v *.avi *.wav *.mp3 *.flac *.ogg *.m4a *.aac *.opus)",
            "Imagens (*.png *.jpg *.jpeg *.webp *.bmp)",
            "Todos (*)"
        ]
        onAccepted: bin.importSelection(selectedFiles)
    }

    Dialog {
        id: removeDialog
        objectName: "mediaRemoveDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: 440
        height: 350
        title: bin.removal.inUse ? "Mídia em uso" : "Remover da biblioteca?"
        onClosed: bin.removal = ({})
        contentItem: ColumnLayout {
            spacing: 10
            Label {
                Layout.fillWidth: true
                text: String(bin.removal.name || "")
                wrapMode: Text.Wrap
                font.bold: true
                color: Theme.text
            }
            Label {
                objectName: "mediaRemoveExplanation"
                Layout.fillWidth: true
                text: bin.removal.inUse
                    ? "Usada por " + bin.removal.clipCount + " clipe(s) em "
                      + bin.removal.sequenceCount + " sequência(s). Abra cada sequência e remova esses clipes primeiro."
                    : "A mídia sai da biblioteca. A cópia interna permanece para recuperar versões salvas e operações anteriores. O arquivo externo é preservado."
                wrapMode: Text.Wrap
                color: Theme.muted
            }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !!bin.removal.inUse
                clip: true
                model: bin.removalSequences()
                spacing: 4
                delegate: PvsButton {
                    required property var modelData
                    objectName: "mediaUsageSequence_" + modelData.sequenceId
                    width: ListView.view.width
                    text: "Abrir: " + modelData.sequenceName
                    variant: "ghost"
                    enabled: bin.projects !== null
                    onClicked: {
                        if (bin.controller.projectId === bin.removal.projectId
                                && bin.projects.openSequence(modelData.sequenceId))
                            removeDialog.close();
                    }
                }
            }
            Item { Layout.fillHeight: true; visible: !bin.removal.inUse }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                PvsButton {
                    objectName: "mediaRemoveCancel"
                    text: bin.removal.inUse ? "Fechar" : "Cancelar"
                    variant: "ghost"
                    onClicked: removeDialog.close()
                }
                PvsButton {
                    objectName: "mediaRemoveConfirm"
                    text: "Remover"
                    visible: !bin.removal.inUse
                    enabled: !bin.importing && !bin.controller.relink.busy
                    onClicked: {
                        if (bin.controller.projectId !== bin.removal.projectId) {
                            bin.lastError = "O projeto mudou. Selecione a mídia novamente.";
                            removeDialog.close();
                            return;
                        }
                        if (bin.controller.removeAsset(bin.removal.assetId, bin.removal.revision))
                            removeDialog.close();
                    }
                }
            }
        }
    }

    FileDialog {
        id: attachDialog
        title: "Anexar proxy pronto"
        fileMode: FileDialog.OpenFile
        nameFilters: ["Vídeo (*.mp4 *.mov *.mkv *.m4v *.avi *.webm)", "Todos (*)"]
        onAccepted: {
            if (bin.attachAssetId !== "" && selectedFile !== undefined)
                bin.controller.attachProxyFile(bin.attachAssetId, selectedFile);
            bin.attachAssetId = "";
        }
        onRejected: bin.attachAssetId = ""
    }

    FileDialog {
        id: relinkDialog
        objectName: "mediaRelinkFileDialog"
        title: "Religar arquivo — manter cortes e efeitos"
        fileMode: FileDialog.OpenFile
        nameFilters: ["Vídeo, áudio e imagens (*.mp4 *.mov *.mkv *.webm *.m4v *.avi *.wav *.mp3 *.flac *.ogg *.m4a *.aac *.opus *.png *.jpg *.jpeg *.webp *.bmp)", "Todos (*)"]
        onAccepted: {
            if (bin.relinkProjectId !== bin.controller.projectId)
                bin.lastError = "O projeto mudou. Escolha novamente a mídia que deseja religar.";
            else if (bin.relinkAssetId !== "")
                bin.controller.relink.start(bin.relinkAssetId, selectedFile);
            bin.relinkAssetId = "";
            bin.relinkProjectId = "";
        }
        onRejected: {
            bin.relinkAssetId = "";
            bin.relinkProjectId = "";
        }
    }

    RowLayout {
        visible: bin.timeline !== null
        Layout.fillWidth: true
        Label {
            text: "Imagens (s)"
            font.pixelSize: Theme.fontXs
        }
        SpinBox {
            id: stillDurationSpin
            objectName: "defaultStillImageDuration"
            Layout.fillWidth: true
            from: 1; to: 864000; stepSize: 5
            editable: true
            value: bin.timeline ? Math.round(bin.timeline.defaultImageDuration * 10) : 40
            textFromValue: (value, locale) => Number(value / 10).toLocaleString(locale, 'f', 1)
            valueFromText: (text, locale) => Math.round(Number.fromLocaleString(locale, text) * 10)
            onValueModified: if (bin.timeline) bin.timeline.setDefaultImageDuration(value / 10)
            ToolTip.visible: stillDurationSpin.hovered
            ToolTip.text: "Duração padrão das próximas imagens nesta sequência"
        }
    }

    RowLayout {
        visible: bin.controller.relink.message !== ""
        Layout.fillWidth: true
        ColumnLayout {
            Layout.fillWidth: true
            Label {
                objectName: "mediaRelinkMessage"
                Layout.fillWidth: true
                text: bin.controller.relink.message
                color: bin.controller.relink.busy ? Theme.accent : Theme.muted
                font.pixelSize: Theme.fontXs
                wrapMode: Text.Wrap
            }
            ProgressBar {
                visible: bin.controller.relink.busy
                Layout.fillWidth: true
                from: 0; to: 100
                value: bin.controller.relink.progress
            }
        }
        PvsButton {
            objectName: "mediaRelinkCancel"
            visible: bin.controller.relink.busy
            text: "Cancelar religação"
            small: true
            onClicked: bin.controller.relink.cancel()
        }
    }

    // ---- Proxy Manager (itens 247-251) --------------------------------
    // Toggle global + preset padrao + automatico. Quando o toggle muda, o
    // player esquece os caminhos resolvidos e reabre o quadro atual no
    // arquivo certo (senao o clipe atual ficava no arquivo antigo).
    function proxyLigado() {
        var cfg = bin.controller.proxySettings;
        return !(cfg && !cfg.proxyEnabled);
    }

    function alternarProxy(ligado) {
        if (bin.controller.setProxyEnabled(ligado) && bin.player)
            bin.player.invalidatePaths();
    }

    Dialog {
        id: proxyToolsDialog
        objectName: "mediaProxySettingsDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        width: 440
        height: 210
        title: "Proxies da biblioteca"
        standardButtons: Dialog.Close
        contentItem: ColumnLayout {
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: "Escolha original ou proxy na edição, a resolução dos próximos proxies e a geração automática."
                color: Theme.text
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                PvsButton {
                    id: btProxy
                    objectName: "mediaProxyToggle"
                    small: true
                    text: bin.proxyLigado() ? "[ PROXY ]" : "[ ORIGINAL ]"
                    ToolTip.text: "Alternar edição entre proxy leve e original"
                    ToolTip.visible: btProxy.hovered
                    onClicked: bin.alternarProxy(!bin.proxyLigado())
                }
                ComboBox {
                    id: presetBox
                    objectName: "mediaProxyPreset"
                    Layout.preferredWidth: 92
                    Layout.preferredHeight: Theme.controlHeight
                    model: ["540p", "720p", "1080p"]
                    currentIndex: Math.max(0, ["540p", "720p", "1080p"].indexOf(bin.presetAtual()))
                    ToolTip.text: "Preset dos próximos proxies"
                    ToolTip.visible: presetBox.hovered
                    onActivated: bin.controller.setProxyPreset(currentText)
                }
                ComboBox {
                    id: autoBox
                    objectName: "mediaAutoProxy"
                    Layout.fillWidth: true
                    Layout.preferredHeight: Theme.controlHeight
                    model: ["Auto: off", "Auto: 720p+", "Auto: 1080p+"]
                    currentIndex: {
                        var modo = bin.controller.proxySettings
                            ? String(bin.controller.proxySettings.autoProxy || "off") : "off";
                        return Math.max(0, ["off", "720p+", "1080p+"].indexOf(modo));
                    }
                    displayText: currentIndex >= 0 ? currentText : "Auto: off"
                    ToolTip.text: "Gerar proxy sozinho ao importar (item 251)"
                    ToolTip.visible: autoBox.hovered
                    onActivated: {
                        var modos = ["off", "720p+", "1080p+"];
                        bin.controller.setAutoProxy(modos[currentIndex]);
                    }
                }
            }
        }
    }

    Connections {
        target: bin.controller
        function onImportStarted(total) {
            bin.importing = true;
            bin.importStatus = "";
            bin.lastError = "";
            bin.cancelRequested = false;
        }
        function onImportProgress(file, percent, phase) {
            bin.importFile = file;
            bin.importPercent = percent;
            bin.importPhase = phase;
        }
        function onImportCancelRequested() { bin.cancelRequested = true; }
        function onImportCancelled() {
            bin.importStatus = "Importação cancelada; cópias parciais removidas e arquivos concluídos mantidos.";
        }
        function onImportFinished(ok, failed) {
            bin.importing = false;
            bin.cancelRequested = false;
            if (!bin.importStatus)
                bin.importStatus = failed > 0 ? failed + " arquivo(s) não puderam ser importados." : "";
        }
        function onErrorOccurred(message) { bin.lastError = message; }
    }

    Label {
        visible: bin.lastError !== ""
        text: bin.lastError
        color: Theme.red
        font.pixelSize: Theme.fontSm
        wrapMode: Text.Wrap
        Layout.fillWidth: true
    }

    DropArea {
        id: dropZone
        objectName: "mediaImportDropArea"
        // Reserve the usable viewport as well as the list's inner margins.
        Layout.minimumHeight: 80 + 2 * assetList.anchors.margins
        enabled: !bin.importing && !bin.controller.relink.busy
        Layout.fillWidth: true
        Layout.fillHeight: true
        onDropped: (drop) => {
            bin.importDropped(drop);
        }

        Rectangle {
            anchors.fill: parent
            color: "transparent"
            border.color: dropZone.containsDrag ? Theme.accent : Theme.lineSoft
            border.width: dropZone.containsDrag ? 2 : 1
            radius: Theme.radiusSm

            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 24
                spacing: 4
                visible: bin.controller.assets.length === 0 && !bin.importing
                Label {
                    Layout.fillWidth: true
                    text: "Arraste vídeos, áudios ou fotos para cá"
                    color: Theme.text
                    font.pixelSize: Theme.fontMd
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                }
                Label {
                    Layout.fillWidth: true
                    text: "ou clique em Importar"
                    color: Theme.muted
                    font.pixelSize: Theme.fontSm
                    horizontalAlignment: Text.AlignHCenter
                }
            }

            ListView {
                id: assetList
                objectName: "mediaAssetList"
                anchors.fill: parent
                anchors.margins: 6
                clip: true
                spacing: 4
                ScrollBar.vertical: ScrollBar {}
                model: bin.controller.library.visibleAssets
                delegate: Rectangle {
                    id: assetCard
                    objectName: "assetCard_" + modelData.assetId
                    required property var modelData
                    // Exposto para o DropArea da pista ler via `drop.source`
                    // (ver TimelineTrack.qml): assim o arrasto nao depende de
                    // o mapa MIME chegar intacto do outro lado.
                    property string assetId: modelData.assetId
                    // Posicao guardada no aperto do botao. O `ListView`
                    // reposiciona os delegates; sem devolver o cartao ao lugar
                    // ele fica onde o mouse soltou — fora da area recortada da
                    // lista — e o usuario ve o arquivo SUMIR da Biblioteca.
                    property real xAntes: 0
                    property real yAntes: 0

                    width: assetList.width
                    height: Math.max(148,cardContent.implicitHeight+8)
                    radius: Theme.radiusXs
                    color: dragArea.containsMouse ? Theme.surface2 : "transparent"
                    border.width: 1
                    border.color: Theme.lineSoft

                    // Origem de arrasto para a timeline (Fase 6).
                    // Declarado ANTES do conteudo: botoes continuam clicaveis e
                    // o arrasto nasce no restante do cartao.
                    Drag.active: dragArea.drag.active
                    Drag.hotSpot: Qt.point(assetCard.width / 2, assetCard.height / 2)
                    Drag.supportedActions: Qt.CopyAction
                    // `text/plain` alem do formato proprio: e o que o frontend
                    // web usava (`asset:<id>`, ver editor-nle.js) e serve de
                    // reserva se o mapa MIME nao chegar como o alvo espera.
                    Drag.mimeData: ({
                        "application/x-pvs-asset": assetCard.assetId,
                        "text/plain": "asset:" + assetCard.assetId
                    })
                    MouseArea {
                        id: dragArea
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton
                        hoverEnabled: true
                        drag.target: assetCard
                        onPressed: {
                            assetCard.xAntes = assetCard.x;
                            assetCard.yAntes = assetCard.y;
                        }
                        onReleased: {
                            assetCard.x = assetCard.xAntes;
                            assetCard.y = assetCard.yAntes;
                        }
                        onCanceled: {
                            assetCard.x = assetCard.xAntes;
                            assetCard.y = assetCard.yAntes;
                        }
                        // Caminho sem arrasto: duplo-clique manda para a trilha
                        // do tipo do arquivo, no playhead.
                        onDoubleClicked: bin.paraTimeline(assetCard.assetId)
                        ToolTip.text: "Duplo-clique insere na timeline"
                        // `containsMouse` (e nao `hovered`): o `MouseArea` do
                        // Qt 6 nao tem mais `hovered`, e dentro de um `ToolTip`
                        // o acesso solto nao resolve de qualquer forma.
                        ToolTip.visible: dragArea.containsMouse && bin.timeline !== null
                    }
                    TapHandler {
                        objectName: "assetContextHandler_" + modelData.assetId
                        acceptedButtons: Qt.RightButton
                        gesturePolicy: TapHandler.WithinBounds
                        onTapped: (eventPoint) => bin.openAssetContextMenu(
                            assetCard, eventPoint.position.x, eventPoint.position.y, modelData.assetId)
                    }

                    ColumnLayout {
                        id: cardContent
                        anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top
                        anchors.leftMargin:6;anchors.rightMargin:4;anchors.topMargin:4
                        spacing:4
                        RowLayout {
                            Layout.fillWidth:true;Layout.minimumWidth:0;spacing:4
                        // Thumb do cache (FASE 13); sem thumb, o selo de kind.
                        Item {
                            Layout.preferredWidth: 56
                            Layout.preferredHeight: 34
                            Rectangle {
                                anchors.fill: parent
                                radius: 4
                                color: Theme.kindColor(modelData.kind)
                                visible: modelData.thumbUrl === ""
                                Label {
                                    anchors.centerIn: parent
                                    text: modelData.kind
                                    color: Theme.bg
                                    font.pixelSize: 10
                                    font.bold: true
                                }
                            }
                            Image {
                                anchors.fill: parent
                                source: modelData.thumbUrl
                                visible: modelData.thumbUrl !== ""
                                fillMode: Image.PreserveAspectCrop
                                asynchronous: true
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 0
                            Label {
                                objectName: "assetName"
                                text: modelData.name
                                color: Theme.text
                                font.pixelSize: Theme.fontMd
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                            Label {
                                text: bin.assetMeta(modelData)
                                color: Theme.muted
                                font.pixelSize: 10
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                            }
                        }
                        }
                        Flow {
                            Layout.fillWidth:true;Layout.minimumWidth:0;Layout.preferredWidth:0
                            spacing:4
                        // Caminho sem arrasto, explicito no cartao: o mesmo do
                        // duplo-clique. E o que o usuario tem em maos quando o
                        // drag-and-drop nao colabora.
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            id: botaoTimeline
                            objectName: "mediaAddToTimeline_" + modelData.assetId
                            visible: bin.timeline !== null
                            text: "＋"
                            small: true
                            variant: "ghost"
                            ToolTip.text: "Adicionar à timeline no playhead"
                            ToolTip.visible: botaoTimeline.hovered
                            onClicked: bin.paraTimeline(modelData.assetId)
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            visible: bin.player !== null && modelData.kind !== "image"
                            text: "▶"
                            small: true
                            variant: "ghost"
                            onClicked: bin.player.playFile(bin.controller.playablePath(modelData.assetId))
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            id: tvBoxSelectButton
                            visible: modelData.kind === "video"
                            text: bin.isTvBoxSelected(modelData.assetId) ? "✓" : "TV"
                            small: true
                            variant: bin.isTvBoxSelected(modelData.assetId) ? "primary" : "ghost"
                            enabled: !bin.controller.tvBoxConversionActive
                            ToolTip.text: bin.isTvBoxSelected(modelData.assetId)
                                          ? "Remover da fila 480p"
                                          : "Selecionar para conversão 480p"
                            ToolTip.visible: tvBoxSelectButton.hovered
                            onClicked: bin.toggleTvBoxSelection(modelData.assetId)
                        }
                        Label {
                            objectName:"assetProxyState_"+modelData.assetId
                            visible: modelData.kind === "video"
                            text: ({active:"Proxy ",disabled:"Proxy desligado ",missing:"Proxy ausente",none:"Original"}[modelData.proxyState || "none"] || "Original") + (modelData.hasProxy ? modelData.proxyPreset : "")
                            color: modelData.hasProxy ? Theme.green : Theme.muted
                            font.pixelSize: 10
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            id: botaoProxy
                            visible: modelData.kind === "video" && !modelData.hasProxy
                            text: "⚡"
                            small: true
                            enabled:!bin.controller.tasks.active && !bin.importing
                            variant: "ghost"
                            ToolTip.text: "Gerar proxy (" + bin.presetAtual() + ")"
                            ToolTip.visible: botaoProxy.hovered
                            onClicked: bin.controller.createProxyWithPreset(
                                modelData.assetId, bin.presetAtual())
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            objectName:"mediaAssetPreviews_"+modelData.assetId
                            text:"Prévias";small:true
                            enabled:!bin.controller.tasks.active && !bin.importing
                            ToolTip.text:"Gerar ou tentar novamente miniatura e forma de onda"
                            onClicked:bin.controller.tasks.startPreviews(modelData.assetId)
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            id: botaoAnexar
                            visible: modelData.kind === "video" && !modelData.hasProxy
                            text: "⛓"
                            small: true
                            variant: "ghost"
                            ToolTip.text: "Anexar proxy pronto de fora"
                            ToolTip.visible: botaoAnexar.hovered
                            onClicked: {
                                bin.attachAssetId = modelData.assetId;
                                attachDialog.open();
                            }
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            id: botaoDesanexar
                            visible: modelData.hasProxy
                            text: "⊗"
                            small: true
                            variant: "ghost"
                            ToolTip.text: "Desanexar proxy (volta ao original)"
                            ToolTip.visible: botaoDesanexar.hovered
                            onClicked: {
                                if (bin.controller.detachProxy(modelData.assetId) && bin.player)
                                    bin.player.invalidatePaths();
                            }
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            id: removeAssetButton
                            objectName: "mediaRemoveButton_" + modelData.assetId
                            text: "✕"
                            small: true
                            variant: "ghost"
                            enabled: !bin.importing && !bin.controller.relink.busy
                            ToolTip.text: "Remover mídia da biblioteca"
                            ToolTip.visible: removeAssetButton.hovered
                            onClicked: {
                                bin.removal = bin.controller.removalInfo(modelData.assetId);
                                if (bin.removal.assetId) removeDialog.open();
                            }
                        }
                        }
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            objectName: "mediaRelinkButton_" + modelData.assetId
                            Layout.fillWidth: true
                            Layout.minimumWidth:0
                            text: modelData.offline ? "Arquivo ausente · Religar…" : "Religar arquivo…"
                            small: true
                            enabled: !bin.importing && !bin.controller.relink.busy
                            onClicked: {
                                bin.lastError = "";
                                bin.relinkAssetId = modelData.assetId;
                                bin.relinkProjectId = bin.controller.projectId;
                                relinkDialog.open();
                            }
                        }
                        RowLayout {
                            Layout.fillWidth:true;Layout.minimumWidth:0;spacing:4
                        PvsButton {
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            id: favoriteButton
                            objectName: "mediaFavorite_" + modelData.assetId
                            text: modelData.favorite ? "★" : "☆"
                            small: true
                            enabled: !bin.importing && !bin.controller.relink.busy
                            ToolTip.text: modelData.favorite ? "Remover dos favoritos" : "Marcar como favorito"
                            ToolTip.visible: favoriteButton.hovered
                            onClicked: bin.controller.library.setFavorite(modelData.assetId, !modelData.favorite)
                        }
                        ComboBox {
                            id: moveFolderBox
                            onActiveFocusChanged:if (activeFocus) {Qt.callLater(bin.ensureAssetControlVisible,this);}
                            objectName: "mediaMoveBin_" + modelData.assetId
                            Layout.fillWidth: true
                            Layout.minimumWidth: 30
                            textRole: "name"
                            model: bin.folderEntries(false)
                            currentIndex: bin.folderIndex(modelData.binId, false)
                            enabled: !bin.importing && !bin.controller.relink.busy
                            onActivated: bin.controller.library.moveToBin(modelData.assetId, model[currentIndex].binId)
                            Connections {
                                target: moveFolderBox.popup
                                function onVisibleChanged() {
                                    if (moveFolderBox.popup.visible) bin.activeFolderPopup = moveFolderBox.popup;
                                    else if (bin.activeFolderPopup === moveFolderBox.popup) bin.activeFolderPopup = null;
                                }
                            }
                            Component.onDestruction: {
                                if (bin.activeFolderPopup === moveFolderBox.popup) bin.activeFolderPopup = null;
                            }
                        }
                        }
                    }

                }
            }
            Label {
                objectName: "mediaNoResults"
                anchors.centerIn: parent
                width: parent.width - 24
                visible: bin.controller.assets.length > 0 && bin.controller.library.visibleAssets.length === 0
                text: "Nenhuma mídia corresponde aos filtros."
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                color: Theme.muted
            }
        }
    }

    // Manda um arquivo da Biblioteca para a timeline SEM arrasto.
    // A trilha vai vazia de proposito: quem decide pelo tipo do arquivo e o
    // `addAssetToTrack` no controller (uma regra so, no Python).
    function paraTimeline(assetId) {
        if (bin.timeline === null)
            return;
        bin.timeline.addAssetToTrack(assetId, "", -1.0);
    }

    function removalSequences() {
        var refs = bin.removal.references || [];
        var seen = {};
        var result = [];
        for (var i = 0; i < refs.length; ++i) {
            var ref = refs[i];
            if (!seen[ref.sequenceId]) {
                seen[ref.sequenceId] = true;
                result.push(ref);
            }
        }
        return result;
    }

    function isTvBoxSelected(assetId) {
        return bin.tvBoxSelection.indexOf(String(assetId)) >= 0;
    }

    function toggleTvBoxSelection(assetId) {
        var id = String(assetId);
        var next = bin.tvBoxSelection.slice();
        var index = next.indexOf(id);
        if (index >= 0)
            next.splice(index, 1);
        else
            next.push(id);
        bin.tvBoxSelection = next;
    }

    function importSelection(urls) { bin.controller.importFiles(urls); }
    function importDropped(drop) {
        if (!drop || !drop.hasUrls) return false;
        bin.importSelection(drop.urls);return true;
    }
    function ensureAssetControlVisible(item) {
        if (!item || !item.mapToItem) return;
        var p=item.mapToItem(assetList.contentItem,0,0);
        var top=assetList.contentY;
        if (p.y<top) top=p.y;
        else if (p.y+item.height>top+assetList.height) top=p.y+item.height-assetList.height;
        assetList.contentY=Math.max(0,Math.min(top,assetList.contentHeight-assetList.height));
    }
    function assetMeta(item) {
        var status = (item.offline ? "Ausente · " : "") + ({video:"Vídeo",audio:"Áudio",image:"Imagem"}[item.kind] || item.kind) + " · ";
        var rate = Number(item.fps || 0);
        var fps = rate > 0 ? " · " + rate.toFixed(2) + " fps" : "";
        if (item.kind === "video" && item.width > 0)
            return status + item.width + "×" + item.height + fps + " · " + item.duration.toFixed(1) + "s";
        if (item.kind === "audio")
            return status + item.duration.toFixed(1) + "s";
        if (item.kind === "image" && item.width > 0)
            return status + item.width + "×" + item.height;
        return status + Math.round(item.size / 1024) + " KB";
    }
}
