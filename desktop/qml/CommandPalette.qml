import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: commandPopup
    required property var controller
    required property var host
    property var previousFocus: null
    property string statusMessage: ""
    title: "Comandos"
    modal: true
    width: Math.min(680, parent ? parent.width - 32 : 680)
    height: Math.min(540, parent ? parent.height - 32 : 540)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    function normalized(value) {
        return String(value).toLowerCase().replace(/[áàâãä]/g, "a")
            .replace(/[éèêë]/g, "e").replace(/[íìîï]/g, "i")
            .replace(/[óòôõö]/g, "o").replace(/[úùûü]/g, "u").replace(/ç/g, "c");
    }
    readonly property var matches: {
        var query = normalized(search.text.trim());
        if (!query) return (controller ? controller.actions : []);
        var tokens = query.split(/\s+/).filter(function(t) { return t.length > 0; });
        return (controller ? controller.actions : []).filter(function(row) {
            var hay = normalized(row.label + " " + row.category + " " + row.shortcut);
            for (var i = 0; i < tokens.length; i++) {
                if (hay.indexOf(tokens[i]) < 0) return false;
            }
            return true;
        });
    }
    function runCurrent() {
        if (results.currentIndex < 0 || results.currentIndex >= matches.length)
            return;
        var action = matches[results.currentIndex].action;
        var why = host.commandReason(action);
        if (why !== "") {
            statusMessage = "Indisponível · " + why;
            return;
        }
        statusMessage = "";
        close();
        host.executeCommand(action);
    }
    onOpened: {
        search.text = "";
        statusMessage = "";
        results.currentIndex = results.count ? 0 : -1;
        search.forceActiveFocus();
    }
    onClosed: {
        if (previousFocus && !host.dialogoAberto)
            previousFocus.forceActiveFocus();
    }
    background: Rectangle { color: Theme.surface; border.color: Theme.line; radius: Theme.radiusSm }
    contentItem: ColumnLayout {
        spacing: 12
        TextField {
            id: search
            objectName: "commandSearch"
            Layout.fillWidth: true
            placeholderText: "Buscar comando, categoria ou atalho…"
            Accessible.name: "Buscar comando"
            onTextChanged: commandPopup.statusMessage = ""
            Keys.onDownPressed: results.currentIndex = Math.min(results.count - 1, results.currentIndex + 1)
            Keys.onUpPressed: results.currentIndex = Math.max(0, results.currentIndex - 1)
            onAccepted: commandPopup.runCurrent()
        }
        ListView {
            id: results
            objectName: "commandResults"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: commandPopup.matches
            onModelChanged: currentIndex = count ? 0 : -1
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                id: commandRow
                required property var modelData
                required property int index
                width: results.width
                height: reason === "" ? 54 : 72
                readonly property string reason: commandPopup.host.commandReason(modelData.action)
                highlighted: results.currentIndex === index
                background: Rectangle {
                    color: commandRow.highlighted ? Theme.surface3 : (commandRow.hovered ? Theme.surface2 : "transparent")
                    border.width: commandRow.highlighted ? 2 : 1
                    border.color: commandRow.highlighted
                        ? (results.activeFocus || search.activeFocus ? Theme.focusRing : Theme.accent)
                        : "transparent"
                    radius: Theme.radiusSm
                }
                Accessible.name: modelData.label + ". " + (reason || modelData.shortcut)
                onClicked: {
                    results.currentIndex = index;
                    commandPopup.runCurrent();
                }
                contentItem: ColumnLayout {
                    spacing: 3
                    RowLayout {
                        Layout.fillWidth: true
                        Label { text: modelData.label; color: reason ? Theme.muted : Theme.text; font.pixelSize: Theme.fontMd; Layout.fillWidth: true; elide: Text.ElideRight }
                        Label { text: modelData.conflict ? "⚠ Atalho em conflito" : modelData.shortcut; color: modelData.conflict ? Theme.yellow : Theme.muted; font.pixelSize: Theme.fontSm }
                    }
                    Label {
                        text: reason ? ("Indisponível · " + reason)
                            : (modelData.conflict ? ("Conflito · " + (modelData.conflictDetail || "Atalho duplicado")) : modelData.category)
                        color: reason || modelData.conflict ? Theme.yellow : Theme.muted
                        font.pixelSize: Theme.fontSm
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                }
            }
        }
        Label { visible: results.count === 0; text: "Nenhum comando encontrado."; color: Theme.muted; font.pixelSize: Theme.fontSm }
        Label {
            objectName: "commandPaletteStatus"
            visible: commandPopup.statusMessage !== ""
            text: commandPopup.statusMessage
            color: Theme.yellow
            font.pixelSize: Theme.fontSm
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label { text: "↑ ↓ navegar    Enter executar    Esc fechar"; color: Theme.muted; font.pixelSize: Theme.fontSm }
    }
}
