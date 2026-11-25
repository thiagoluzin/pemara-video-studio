import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Cabecalho da janela: marca + acoes globais.
//
// Espelha `.editor-app-head` do frontend web: marca laranja com a letra,
// "Pemara" em negrito + "Video Studio" em tom muted, subtitulo embaixo, e as
// acoes como pilulas alinhadas a direita. Sem logica de negocio.
Item {
    id: topbar
    required property var projects
    required property var exportDialog
    required property var captionDialog
    required property var settingsDialog
    required property var settings
    property var commandHost: null
    readonly property bool commandMenuOpen: commandMenu.visible

    CommandMenu {
        id: commandMenu
        controller: topbar.commandHost ? topbar.commandHost.commands : null
        host: topbar.commandHost
    }

    implicitHeight: 68

    property var ai: ({})

    function shortName(raw) {
        var s = String(raw || "").replace(/\\/g, "/");
        var i = s.lastIndexOf("/");
        if (i >= 0)
            s = s.substring(i + 1);
        if (/\.gguf$/i.test(s))
            s = s.substring(0, s.length - 5);
        return s;
    }

    function recarregarIa() {
        var cur = (topbar.settings && topbar.settings.currentSettings()) || {};
        topbar.ai = cur.ai || {};
    }

    readonly property bool iaLigada: !!topbar.ai.mode && topbar.ai.mode !== "none"
    readonly property string iaTexto: {
        if (!topbar.iaLigada)
            return "IA desligada";
        var modelo = topbar.shortName(topbar.ai.model || "");
        var provedor = String(topbar.ai.provider || "");
        if (provedor === "local-openai")
            provedor = "local";
        return modelo === "" ? provedor : provedor + " · " + modelo;
    }

    Component.onCompleted: topbar.recarregarIa()

    Connections {
        target: topbar.settings
        function onSettingsChanged() { topbar.recarregarIa(); }
    }

    Rectangle {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 1
        color: Theme.lineSoft
    }

    RowLayout {
        anchors.fill: parent
        spacing: 12

        Rectangle {
            Layout.preferredWidth: 36
            Layout.preferredHeight: 36
            radius: 10
            color: Theme.accent
            Label {
                anchors.centerIn: parent
                text: "P"
                color: Theme.accentInk
                font.pixelSize: 19
                font.bold: true
            }
        }

        ColumnLayout {
            spacing: 0
            RowLayout {
                spacing: 6
                Label {
                    text: "Pemara"
                    color: Theme.text
                    font.pixelSize: Theme.fontTitle
                    font.bold: true
                }
                Label {
                    text: "Video Studio"
                    color: Theme.muted
                    font.pixelSize: Theme.fontLg
                }
            }
            Label {
                text: "Seu estúdio de edição local"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
            }
        }

        Item { Layout.fillWidth: true }

        PvsButton {
            objectName: "btnMenu"
            text: "Menu"
            small: true
            visible: !!topbar.commandHost
            onClicked: commandMenu.popup(this, 0, height)
        }
        PvsButton {
            objectName: "btnComandos"
            text: "Comandos"
            visible: !!topbar.commandHost
            onClicked: topbar.commandHost.executeCommand("view.command_palette")
        }
        PvsButton {
                objectName: "btnLayout"
                text: "Layout"
                small: true
                onClicked: if (topbar.commandHost) topbar.commandHost.executeCommand("view.layouts")
            }
            PvsButton {
            objectName: "btnAtalhos"
            text: "Atalhos"
            visible: !!topbar.commandHost
            onClicked: topbar.commandHost.executeCommand("view.shortcuts")
        }

        PvsChip {
            text: topbar.iaTexto
            tone: topbar.iaLigada ? "ok" : "error"
            interactive: true
            onClicked: topbar.commandHost ? topbar.commandHost.executeCommand("view.settings") : topbar.settingsDialog.open()
        }

        PvsChip {
            objectName: "topBarCaptionsChip"
            readonly property string reason: topbar.commandHost
                ? topbar.commandHost.commandReason("view.captions")
                : (topbar.projects.currentProjectId === "" ? "Abra um projeto para usar este comando." : "")
            text: "CC"
            enabled: reason === ""
            interactive: true
            Accessible.description: reason || "Abrir editor de legendas"
            ToolTip.visible: hovered
            ToolTip.text: reason || "Abrir editor de legendas"
            onClicked: topbar.commandHost ? topbar.commandHost.executeCommand("view.captions") : topbar.captionDialog.open()
        }

        PvsChip {
            text: "⚙"
            interactive: true
            Accessible.name: "Configurações"
            ToolTip.visible: hovered
            ToolTip.text: "Configurações e escala de texto"
            onClicked: topbar.commandHost ? topbar.commandHost.executeCommand("view.settings") : topbar.settingsDialog.open()
        }

        PvsButton {
            objectName: "topBarExportButton"
            readonly property string reason: topbar.commandHost
                ? topbar.commandHost.commandReason("export.start")
                : (topbar.projects.currentProjectId === "" ? "Abra um projeto para usar este comando." : "")
            text: "EXPORTAR"
            variant: "primary"
            enabled: reason === ""
            Accessible.description: reason || "Exportar vídeo do projeto"
            ToolTip.visible: hovered
            ToolTip.text: reason || "Exportar vídeo do projeto"
            onClicked: topbar.commandHost ? topbar.commandHost.executeCommand("export.start") : topbar.exportDialog.open()
        }
    }
}
