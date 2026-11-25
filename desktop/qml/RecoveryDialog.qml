import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Recovery (autosave/recovery): fechamento irregular detectado.
// [RECUPERAR] reabre o ultimo projeto; [DESCARTAR] segue limpo.
Dialog {
    id: recovery
    required property var controller
    required property var projects
    title: "Sessão anterior"
    modal: true
    standardButtons: Dialog.NoButton
    width: 460
    height: 240
    padding: Theme.pad

    // `recovery` e nulo quando nao ha sessao a recuperar. O binding do texto
    // avalia mesmo com o dialogo fechado, entao sem o guarda toda abertura do
    // app registrava um TypeError no log.
    readonly property var info: (recovery.controller && recovery.controller.recovery)
                                ? recovery.controller.recovery : ({})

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
            text: "Foi encontrada uma versão recuperável"
            color: Theme.text
            font.pixelSize: Theme.fontLg
            font.bold: true
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label {
            text: (recovery.info.name || "") + " — salvo em " + (recovery.info.savedAt || "")
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Label {
            text: "Recuperar reabre o último projeto com o que foi salvo automaticamente."
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            spacing: 8
            Item { Layout.fillWidth: true }
            PvsButton {
                text: "Descartar"
                variant: "ghost"
                onClicked: {
                    recovery.controller.discardRecovery();
                    recovery.close();
                }
            }
            PvsButton {
                text: "Recuperar"
                variant: "primary"
                onClicked: {
                    var pid = recovery.controller.recoverProject();
                    recovery.close();
                    if (pid !== "")
                        recovery.projects.openProject(pid);
                }
            }
        }
    }
}
