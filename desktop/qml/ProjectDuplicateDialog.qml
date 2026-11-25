import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    objectName: "duplicateProjectDialog"
    required property var controller
    property string projectId: ""
    property int revision: 0
    title: "Duplicar projeto"
    modal: true
    standardButtons: Dialog.NoButton
    closePolicy: Popup.CloseOnEscape
    width: Math.min(540, parent.width - 32)
    height: 340
    padding: 16
    function request(project) {
        dialog.projectId = project.projectId;
        dialog.revision = project.revision;
        duplicateName.text = project.name.substring(0, 111) + " — cópia";
        dialog.open();
    }
    onOpened: duplicateName.forceActiveFocus()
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
            text: "Copia a edição atual e os arquivos de mídia para um projeto independente. O histórico da cópia começa nesta edição; exportações anteriores ficam no original."
            wrapMode: Text.Wrap
            color: Theme.text
            Layout.fillWidth: true
        }
        TextField {
            id: duplicateName
            objectName: "duplicateProjectName"
            Layout.fillWidth: true
            maximumLength: 120
            selectByMouse: true
            placeholderText: "Nome da cópia"
        }
        Label {
            text: "A cópia usa espaço em disco. Você pode continuar trabalhando e cancelar a cópia enquanto a mídia é copiada."
            wrapMode: Text.Wrap
            color: Theme.muted
            Layout.fillWidth: true
        }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            PvsButton {
                objectName: "cancelDuplicateProject"
                text: "Cancelar"
                variant: "ghost"
                onClicked: dialog.close()
            }
            PvsButton {
                objectName: "confirmDuplicateProject"
                text: "Duplicar"
                variant: "primary"
                enabled: duplicateName.text.trim() !== "" && !dialog.controller.duplicationActive
                onClicked: {
                    if (dialog.controller.duplicateProject(dialog.projectId, duplicateName.text, dialog.revision))
                        dialog.close();
                }
            }
        }
    }
}
