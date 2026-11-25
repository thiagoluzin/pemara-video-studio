import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Exclusao permanente de projeto. Exigir o nome completo reduz cliques
// acidentais; a operacao nao tem undo e remove os arquivos do projeto.
Dialog {
    id: dialog
    required property var controller
    property string projectId: ""
    property string projectName: ""
    property string typedName: ""

    title: "Excluir projeto permanentemente?"
    modal: true
    standardButtons: Dialog.NoButton
    width: 520
    height: 310
    padding: Theme.pad

    readonly property bool canConfirm: projectId !== ""
        && projectName !== "" && typedName === projectName

    function request(id, name) {
        dialog.projectId = String(id || "");
        dialog.projectName = String(name || "");
        dialog.typedName = "";
        confirmationInput.clear();
        dialog.open();
    }

    function confirmDelete() {
        if (!dialog.canConfirm)
            return false;
        var deleted = dialog.controller.deleteProject(dialog.projectId);
        if (deleted)
            dialog.close();
        return deleted;
    }

    onOpened: confirmationInput.forceActiveFocus()
    onClosed: {
        dialog.projectId = "";
        dialog.projectName = "";
        dialog.typedName = "";
        confirmationInput.clear();
    }

    background: Rectangle {
        color: Theme.surface
        radius: Theme.radius
        border.width: 1
        border.color: Theme.dangerLine
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 12

        Label {
            text: "Esta ação apaga o projeto e os arquivos guardados dentro dele. Não é possível desfazer."
            color: Theme.text
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Label {
            text: "Para confirmar, digite exatamente: " + dialog.projectName
            color: Theme.muted
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        TextField {
            id: confirmationInput
            objectName: "confirmarExclusaoCampo"
            Layout.fillWidth: true
            placeholderText: dialog.projectName
            selectByMouse: true
            onTextChanged: dialog.typedName = text
            onAccepted: dialog.confirmDelete()
        }

        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }

            PvsButton {
                objectName: "cancelarExclusaoProjeto"
                text: "Cancelar"
                variant: "ghost"
                onClicked: dialog.close()
            }

            PvsButton {
                objectName: "confirmarExclusaoProjeto"
                text: "Excluir projeto"
                variant: "danger"
                enabled: dialog.canConfirm
                onClicked: dialog.confirmDelete()
            }
        }
    }
}
