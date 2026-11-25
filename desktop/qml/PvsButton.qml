import QtQuick
import QtQuick.Controls

// Botao do Pemara Video Studio.
//
// Variantes espelhadas no `.btn` do frontend web (`legacy/web_frontend/
// assets/editor-base.css`): `primary` laranja com tinta escura, `secondary`
// cinza-azulado, `danger` vinho. `ghost` e para acao terciaria (o web nao
// tem, mas as telas nativas pedem).
//
// Existe para nao repetir `background:` escrito a mao em cada tela: o Fusion
// ignora o acento em botao `highlighted`, entao sem isto cada botao primario
// viraria um Rectangle copiado.
Button {
    id: control
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.checked: control.checked
    Keys.onShortcutOverride: (event) => {
        var modified = event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier);
        if (!modified && (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter))
            event.accepted = true;
    }

    Keys.onReleased: (event) => {
        var modified = event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier);
        if (!modified && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
            event.accepted = true;
            if (control.enabled && !event.isAutoRepeat) control.click();
        }
    }

    // primary | secondary | danger | ghost
    property string variant: "secondary"
    property bool small: false

    readonly property bool _ghost: variant === "ghost"

    implicitHeight: small ? Theme.buttonHeightSm : Theme.buttonHeight
    implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
                            implicitContentWidth + leftPadding + rightPadding)
    leftPadding: small ? 9 : 13
    rightPadding: small ? 9 : 13

    function _fundo() {
        if (!control.enabled)
            return control.variant === "primary" ? Theme.accentDisabled : Theme.surface;
        // Botao de alternancia ligado veste o laranja, como a aba ativa do
        // web (`.editor-mode-tab[aria-pressed="true"]`).
        if (control.checked)
            return control.pressed ? Theme.accentPressed : (control.hovered ? Theme.accentHover : Theme.accent);
        switch (control.variant) {
        case "primary":
            return control.pressed ? Theme.accentPressed : (control.hovered ? Theme.accentHover : Theme.accent);
        case "danger":
            return control.pressed ? Theme.dangerPressed : (control.hovered ? Theme.dangerHover : Theme.danger);
        case "ghost":
            return control.pressed ? Qt.rgba(1, 1, 1, 0.12)
                 : (control.hovered ? Qt.rgba(1, 1, 1, 0.08) : "transparent");
        default:
            return control.pressed ? Theme.surfacePressed : (control.hovered ? Theme.surface3 : Theme.surface2);
        }
    }

    function _borda() {
        if (!control.enabled)
            return Theme.lineSoft;
        if (control.checked || control.variant === "primary")
            return Theme.accent;
        if (control.variant === "danger")
            return Theme.dangerLine;
        return Theme.line;
    }

    function _texto() {
        if (!control.enabled)
            return Theme.muted;
        if (control.checked || control.variant === "primary")
            return Theme.accentInk;
        if (control.variant === "danger")
            return Theme.dangerInk;
        return Theme.text;
    }

    contentItem: Label {
        text: control.text
        color: control._texto()
        font.pixelSize: control.small ? Theme.fontSm : Theme.fontMd
        font.bold: control.variant === "primary" || control.checked
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    background: Rectangle {
        radius: Theme.radiusSm
        color: control._fundo()
        border.width: control._ghost ? 0 : 1
        border.color: control._borda()
        Rectangle {
            objectName: "focusRing"
            anchors.fill: parent
            anchors.margins: -2
            radius: Theme.radiusSm + 2
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: control.activeFocus || control.visualFocus
        }
    }
}
