import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: editor
    required property var controller
    property string selectedAction: ""
    property string feedback: ""
    property bool failed: false
    readonly property var selectedRow: {
        var rows = controller ? controller.actions : [];
        for (var i = 0; i < rows.length; i++)
            if (rows[i].action === selectedAction)
                return rows[i];
        return null;
    }
    readonly property var conflictedRows: {
        var rows = controller ? controller.actions : [];
        return rows.filter(function(r) { return !!r.conflict; });
    }
    title: "Atalhos de teclado"
    modal: true
    width: Math.min(700, parent ? parent.width - 32 : 700)
    height: Math.min(590, parent ? parent.height - 32 : 590)
    standardButtons: Dialog.Close
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: Theme.surface; border.color: Theme.line; radius: Theme.radiusSm }

    function selectAction(action) {
        selectedAction = action;
        keys.text = selectedRow ? selectedRow.shortcut : "";
        feedback = "";
    }
    function save(value) {
        failed = false;
        if (controller.saveShortcut(selectedAction, value)) {
            keys.text = selectedRow ? selectedRow.shortcut : "";
            feedback = "Confirmado: atalho salvo e ativo na janela.";
        }
    }
    onOpened: {
        controller.refresh();
        if (!selectedRow && controller.actions.length)
            selectedAction = controller.actions[0].action;
        selectAction(selectedAction);
    }
    Connections {
        target: editor.controller
        function onErrorOccurred(message) {
            editor.failed = true;
            editor.feedback = "Erro: " + message;
        }
    }
    contentItem: ColumnLayout {
        spacing: 12
        Rectangle {
            objectName: "shortcutConflictSummary"
            visible: editor.conflictedRows.length > 0
            Layout.fillWidth: true
            implicitHeight: conflictSummaryLabel.implicitHeight + 12
            radius: Theme.radiusXs
            color: Theme.warnSurface
            border.width: 1
            border.color: Theme.yellow
            Label {
                id: conflictSummaryLabel
                anchors.fill: parent
                anchors.margins: 6
                text: "⚠ Conflito de atalhos: " + editor.conflictedRows.map(function(r) {
                    return r.label + " (" + r.shortcut + ")";
                }).join(" · ")
                color: Theme.yellow
                font.pixelSize: Theme.fontSm
                wrapMode: Text.Wrap
            }
        }
        ListView {
            id: shortcuts
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: editor.controller ? editor.controller.actions : []
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                id: shortcutRow
                required property var modelData
                width: shortcuts.width
                height: 40
                activeFocusOnTab: true
                highlighted: modelData.action === editor.selectedAction
                Accessible.name: modelData.label + " · " + (modelData.conflict ? "Conflito · " : "") + (modelData.shortcut || "Sem atalho")
                background: Rectangle {
                    color: shortcutRow.highlighted ? Theme.surface3 : (shortcutRow.hovered ? Theme.surface2 : "transparent")
                    border.width: shortcutRow.activeFocus ? 2 : 1
                    border.color: shortcutRow.activeFocus ? Theme.focusRing
                        : (shortcutRow.highlighted ? Theme.accent : "transparent")
                    radius: Theme.radiusSm
                }
                onClicked: editor.selectAction(modelData.action)
                contentItem: RowLayout {
                    Label { text: modelData.label; color: Theme.text; font.pixelSize: Theme.fontMd; Layout.fillWidth: true; elide: Text.ElideRight }
                    Label { text: (modelData.conflict ? "⚠ Conflito · " : "") + (modelData.shortcut || "Sem atalho"); color: modelData.conflict ? Theme.yellow : Theme.muted; font.pixelSize: Theme.fontSm }
                }
            }
        }
        Label { text: editor.selectedRow ? editor.selectedRow.label : "Selecione um comando"; color: Theme.text; font.pixelSize: Theme.fontMd }
        Label {
            objectName: "shortcutSelectedConflict"
            visible: !!(editor.selectedRow && editor.selectedRow.conflictDetail)
            text: "⚠ " + (editor.selectedRow ? editor.selectedRow.conflictDetail : "")
            color: Theme.yellow
            font.pixelSize: Theme.fontSm
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        RowLayout {
            Layout.fillWidth: true
            TextField {
                id: keys
                objectName: "shortcutKeys"
                Layout.fillWidth: true
                placeholderText: "Ex.: Ctrl+Alt+K"
                Accessible.name: "Combinação de teclas"
                onAccepted: editor.save(text)
            }
            PvsButton { objectName: "saveShortcut"; text: "Salvar"; enabled: !!editor.selectedRow; onClicked: editor.save(keys.text) }
            PvsButton { text: "Padrão"; enabled: !!editor.selectedRow; onClicked: editor.save("") }
        }
        Label { text: "Digite uma combinação. Padrão restaura o atalho original do comando."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted; font.pixelSize: Theme.fontSm }
        Label { objectName: "shortcutFeedback"; text: editor.feedback; visible: text !== ""; color: editor.failed ? Theme.red : Theme.green; font.pixelSize: Theme.fontSm; wrapMode: Text.Wrap; Layout.fillWidth: true }
        PvsButton {
            text: "Restaurar todos os atalhos"
            onClicked: {
                if (editor.controller.resetShortcuts()) {
                    editor.selectAction(editor.selectedAction);
                    editor.failed = false;
                    editor.feedback = "Confirmado: atalhos originais restaurados.";
                }
            }
        }
    }
}
