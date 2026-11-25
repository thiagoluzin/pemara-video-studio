import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var workspace
    required property var uiState
    modal: true
    title: "Painéis e layouts"
    width: 560
    standardButtons: Dialog.Close
    background: Rectangle { color: Theme.surface; border.color: Theme.line; radius: Theme.radius }
    ColumnLayout {
        anchors.fill: parent
        Repeater {
            model: [{key:"library",name:"Biblioteca"},{key:"monitors",name:"Monitores"},{key:"tools",name:"Ferramentas"},{key:"timeline",name:"Timeline"}]
            RowLayout {
                required property var modelData
                Layout.fillWidth: true
                CheckBox { text: modelData.name; checked: dialog.workspace.panels[modelData.key].visible; onClicked: dialog.workspace.setPanelVisible(modelData.key,checked) }
                Item { Layout.fillWidth: true }
                PvsButton { objectName: "detach-" + modelData.key; text: dialog.workspace.panels[modelData.key].detached ? "Reencaixar" : "Destacar"; onClicked: dialog.workspace.setDetached(modelData.key,!dialog.workspace.panels[modelData.key].detached) }
            }
        }
        Label { text: "Fechar uma janela destacada reencaixa o painel. Layouts não alteram o projeto."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        RowLayout {
            ComboBox { id: saved; Layout.fillWidth: true; model: dialog.workspace.layouts }
            PvsButton { text: "Aplicar"; enabled: saved.currentIndex >= 0; onClicked: dialog.workspace.applyLayout(saved.currentText) }
            PvsButton { objectName:"deleteDesktopLayout"; text:"Excluir"; enabled:saved.currentIndex >= 0 && dialog.workspace.isCustomLayout(saved.currentText); onClicked:removeLayoutDialog.open() }
        }
        RowLayout {
            TextField { id: layoutName; objectName: "layoutName"; Layout.fillWidth: true; placeholderText: "Nome do layout"; maximumLength: 60 }
            PvsButton { objectName: "saveDesktopLayout"; text: "Salvar"; enabled: layoutName.text.trim() !== ""; onClicked: dialog.workspace.saveLayout(layoutName.text,dialog.uiState) }
        }
        PvsButton { text: "Restaurar todos os painéis"; onClicked: dialog.workspace.resetLayout() }
    }
    Dialog {
        id: removeLayoutDialog
        title: "Excluir layout salvo?"
        modal: true
        standardButtons: Dialog.Yes | Dialog.Cancel
        anchors.centerIn: parent
        Label { text: "O layout de fábrica é preservado. Os projetos não serão alterados."; color:Theme.text }
        onAccepted: dialog.workspace.removeLayout(saved.currentText)
    }
}
