import QtQuick
import QtQuick.Controls

// Pilula de status do cabecalho (`.ai-chip` / `.editor-api-status` no
// frontend web): fundo `surface`, borda de 1px na cor do tom, raio total.
//
// `tone`: neutral | ok | error | warn
Button {
    id: chip

    property string tone: "neutral"
    property bool interactive: true
    activeFocusOnTab: chip.interactive

    readonly property color _tom: tone === "ok" ? Theme.green
        : tone === "error" ? Theme.red
        : tone === "warn" ? Theme.yellow
        : Theme.line
    readonly property color _tinta: tone === "ok" ? Theme.green
        : tone === "error" ? Theme.red
        : tone === "warn" ? Theme.yellow
        : Theme.muted
    readonly property string _statusIcon: tone === "ok" ? "✓"
        : tone === "warn" ? "!"
        : tone === "error" ? "✕"
        : ""
    readonly property string _statusWord: tone === "ok" ? "Ativo"
        : tone === "warn" ? "Atenção"
        : tone === "error" ? "Inativo"
        : ""

    Accessible.role: Accessible.Button
    Accessible.name: chip.text + (chip._statusWord ? " (" + chip._statusWord + ")" : "")

    implicitHeight: Math.round(32 * Math.max(1.0, Theme.textScale))
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
                            implicitContentWidth + leftPadding + rightPadding)
    leftPadding: 12
    rightPadding: 12
    enabled: interactive

    contentItem: Row {
        spacing: 4
        Label {
            objectName: "chipStatusIcon"
            visible: chip._statusIcon !== ""
            text: chip._statusIcon
            color: chip.enabled ? chip._tinta : Theme.muted
            font.pixelSize: Theme.fontSm
            font.bold: true
            anchors.verticalCenter: parent.verticalCenter
        }
        Label {
            text: chip.text
            color: chip.enabled ? chip._tinta : Theme.muted
            font.pixelSize: Theme.fontSm
            verticalAlignment: Text.AlignVCenter
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    background: Rectangle {
        radius: height / 2
        color: chip.hovered && chip.interactive ? Theme.surface2 : Theme.surface
        border.width: 1
        border.color: chip.enabled ? chip._tom : Theme.lineSoft
        Rectangle {
            objectName: "focusRing"
            anchors.fill: parent
            anchors.margins: -2
            radius: height / 2
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: chip.activeFocus || chip.visualFocus
        }
    }
}
