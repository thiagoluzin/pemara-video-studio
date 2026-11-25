import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: repairDialog
    required property var controller
    readonly property var info: controller.repair || ({})
    objectName: "projectRepairDialog"
    title: "Recuperar projeto"
    modal: true
    width: 500
    height: Math.min(420, parent ? parent.height - 2 * Theme.pad : 420)
    padding: Theme.pad
    closePolicy: Popup.CloseOnEscape
    onClosed: controller.dismissRepair()
    background: Rectangle {
        color: Theme.surface
        radius: Theme.radius
        border.width: 1
        border.color: Theme.line
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 12
        Label {
            text: "O projeto salvo não pôde ser aberto"
            color: Theme.text
            font.bold: true
            font.pixelSize: Theme.fontLg
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label {
            objectName: "repairCandidateDetails"
            text: repairDialog.info.available
                ? (repairDialog.info.name + "\nVersão " + repairDialog.info.revision
                    + " · " + repairDialog.info.savedAt + "\n"
                    + repairDialog.info.clipCount + " clipe(s)")
                : (repairDialog.info.message || "Não há versão válida disponível.")
            color: Theme.text
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label {
            objectName: "repairDisclosure"
            text: repairDialog.info.available
                ? "Restaurar abre esta versão salva. Alterações posteriores podem não estar nela. O arquivo danificado será guardado antes da restauração; a mídia será mantida."
                : "O arquivo original e a mídia serão mantidos."
            color: Theme.muted
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label {
            objectName: "repairFailure"
            text: repairDialog.info.error || ""
            visible: text !== ""
            color: Theme.red
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            PvsButton {
                objectName: "cancelProjectRepair"
                text: repairDialog.info.available ? "Cancelar" : "Fechar"
                variant: "ghost"
                onClicked: repairDialog.close()
            }
            PvsButton {
                objectName: "restoreProjectBackup"
                text: "Restaurar versão"
                variant: "primary"
                visible: !!repairDialog.info.available
                onClicked: {
                    if (repairDialog.controller.restoreDamagedProject())
                        repairDialog.close()
                }
            }
        }
    }
}
