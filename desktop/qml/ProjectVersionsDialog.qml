import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var controller
    readonly property var info: controller.versions || ({})
    readonly property var rows: info.items || []
    property int selectedRevision: 0
    property bool reviewing: false
    readonly property var selected: rows.find(function(row) { return row.revision === selectedRevision; }) || null
    readonly property bool canRestore: !!selected && selected.revision !== info.currentRevision
        && info.projectId === controller.currentProjectId

    objectName: "projectVersionsDialog"
    title: "Versões salvas do projeto"
    modal: true
    width: Math.min(620, parent ? parent.width - 2 * Theme.pad : 620)
    height: Math.min(500, parent ? parent.height - 2 * Theme.pad : 500)
    padding: Theme.pad
    closePolicy: Popup.CloseOnEscape

    function resetChoice() {
        reviewing = false;
        selectedRevision = 0;
        versionSelector.currentIndex = -1;
    }
    onOpened: resetChoice()
    onClosed: resetChoice()
    onInfoChanged: resetChoice()
    background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.line; border.width: 1 }

    ColumnLayout {
        anchors.fill: parent
        spacing: 12
        Label {
            text: (dialog.info.name || "Projeto") + " · versão atual " + (dialog.info.currentRevision || "")
            color: Theme.text
            font.bold: true
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        ComboBox {
            id: versionSelector
            objectName: "savedVersionSelector"
            Layout.fillWidth: true
            model: dialog.rows
            textRole: "label"
            currentIndex: -1
            enabled: !dialog.reviewing && dialog.rows.length > 0
            displayText: currentIndex < 0 ? "Escolha uma versão salva" : currentText
            onActivated: {
                dialog.selectedRevision = dialog.rows[currentIndex].revision;
                dialog.reviewing = false;
            }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true
            Column {
                width: parent.width
                spacing: 12
                Label {
                    objectName: "savedVersionDetails"
                    width: parent.width
                    text: !dialog.selected ? (dialog.rows.length ? "As versões inválidas não são oferecidas. Escolha uma versão para conferir os detalhes."
                        : "Nenhuma versão válida foi salva no histórico ainda.")
                        : (dialog.selected.name + "\nVersão " + dialog.selected.revision + " · " + dialog.selected.savedAt
                            + "\n" + dialog.selected.clipCount + " clipe(s) · " + dialog.selected.assetCount + " mídia(s)"
                            + (dialog.selected.revision === dialog.info.currentRevision ? "\nEsta é a versão atual." : ""))
                    color: Theme.text
                    wrapMode: Text.Wrap
                }
                Label {
                    objectName: "savedVersionDisclosure"
                    width: parent.width
                    text: dialog.reviewing ? "Confirmar restaura a versão escolhida e substitui a edição aberta. A versão atual será guardada na pasta recovery do projeto antes da troca. Desfazer/refazer será reiniciado; os arquivos de mídia serão mantidos."
                        : "Restaurar pode retirar alterações posteriores à versão escolhida. Você poderá revisar antes de confirmar."
                    color: Theme.muted
                    wrapMode: Text.Wrap
                }
                Label {
                    objectName: "savedVersionFailure"
                    width: parent.width
                    text: dialog.info.error || ""
                    visible: text !== ""
                    color: Theme.red
                    wrapMode: Text.Wrap
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            PvsButton {
                objectName: "refreshSavedVersions"
                text: "Atualizar"
                enabled: !dialog.reviewing
                onClicked: dialog.controller.refreshVersions()
            }
            Item { Layout.fillWidth: true }
            PvsButton {
                objectName: "cancelSavedVersions"
                text: "Cancelar"
                variant: "ghost"
                onClicked: dialog.close()
            }
            PvsButton {
                text: "Voltar"
                visible: dialog.reviewing
                onClicked: dialog.reviewing = false
            }
            PvsButton {
                objectName: "reviewSavedVersion"
                text: "Revisar restauração"
                visible: !dialog.reviewing
                enabled: dialog.canRestore
                variant: "primary"
                onClicked: dialog.reviewing = true
            }
            PvsButton {
                objectName: "confirmRestoreSavedVersion"
                text: "Restaurar versão " + dialog.selectedRevision
                visible: dialog.reviewing
                enabled: dialog.canRestore
                variant: "primary"
                onClicked: {
                    if (dialog.controller.restoreSavedVersion(dialog.selectedRevision))
                        dialog.close();
                }
            }
        }
    }
}
