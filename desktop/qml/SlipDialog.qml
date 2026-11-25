import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Item 323 (Slip): desloca a JANELA DE FONTE do trecho selecionado sem mexer
// na posicao nem na duracao da timeline. O valor e em segundos DA FONTE -- o
// oposto do trim, que trabalha no tempo de saida -- e aceita negativo.
//
// Esse numero NAO passa pelo arredondamento de frame da timeline: o alvo aqui
// e a midia, nao o relogio da sequencia. Um gesto "por quadro de fonte" so
// poderia existir com o contrato de FPS/PTS e VFR resolvido.
//
// O alvo e capturado ao abrir. Se a selecao, o projeto ou a sequencia mudarem
// com o dialogo aberto, a aplicacao recusa em vez de editar outro clipe.
Dialog {
    id: dialog
    required property var controller

    property string alvoId: ""
    property string contextToken: ""
    property string motivo: ""
    property string deltaText: ""
    property bool compositionMode: false

    title: "Slip — deslocar a fonte"
    modal: true
    standardButtons: Dialog.NoButton
    width: 540
    height: 340
    padding: Theme.pad

    // Aceita virgula ou ponto. Recusa vazio, texto e infinito.
    function parseDelta(texto) {
        var t = String(texto === undefined || texto === null ? "" : texto).trim().replace(",", ".");
        if (!/[0-9]/.test(t))
            return NaN;
        var v = Number(t);
        return isFinite(v) ? v : NaN;
    }

    readonly property real deltaValue: parseDelta(deltaText)
    readonly property bool deltaValido: deltaValue === deltaValue && Math.abs(deltaValue) > 1e-9
    readonly property bool canApply: contextToken !== "" && motivo === "" && deltaValido && !controller.slipAdmission.busy

    function request() {
        compositionMode = false;
        if (dialog.contextToken)
            dialog.controller.endSlipDialog(dialog.contextToken);
        dialog.contextToken = String(dialog.controller.beginSlipDialog() || "");
        if (!dialog.contextToken) {
            dialog.close();
            return;
        }
        dialog.alvoId = String(dialog.controller.slipLogicalTargetId() || "");
        dialog.refresh();
        dialog.deltaText = "";
        slipDeltaField.clear();
        dialog.open();
    }

    function requestComposition(clipId, viewId, viewToken) {
        if (contextToken)
            controller.endSlipDialog(contextToken);
        var captured = controller.beginCompositionSlipDialog(clipId, viewId, viewToken);
        if (!captured.ok) {
            close();
            return;
        }
        compositionMode = true;
        contextToken = String(captured.token);
        alvoId = String(captured.targetId);
        deltaText = "";
        slipDeltaField.clear();
        refresh();
        open();
    }

    function refresh() {
        dialog.motivo = String(dialog.controller.slipRefusalReason() || "");
    }

    function apply() {
        if (!dialog.canApply)
            return false;
        return dialog.controller.slipAdmission.request(dialog.deltaValue, dialog.alvoId, dialog.contextToken);
    }

    Connections {
        target: dialog.controller.slipAdmission
        function onFinished(token, ok) {
            if (token === dialog.contextToken && ok)
                dialog.close();
        }
    }

    onOpened: {
        refresh();
        slipDeltaField.forceActiveFocus();
    }
    onClosed: {
        dialog.controller.endSlipDialog(dialog.contextToken);
        dialog.contextToken = "";
        dialog.alvoId = "";
        dialog.motivo = "";
        dialog.deltaText = "";
        compositionMode = false;
        slipDeltaField.clear();
    }

    Component.onDestruction: {
        if (dialog.contextToken && dialog.controller)
            dialog.controller.endSlipDialog(dialog.contextToken);
    }

    background: Rectangle {
        color: Theme.surface
        radius: Theme.radius
        border.width: 1
        border.color: Theme.line
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Theme.gap

        Label {
            text: (dialog.compositionMode ? "Edita a fonte do membro inteiro, incluindo suas outras vistas na composição. " : "")
                + "O Slip troca o trecho da mídia sem mudar a posição nem a duração na timeline. O valor é em segundos da fonte: positivo adianta, negativo atrasa."
            color: Theme.text
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Label {
            text: "Deslocamento (segundos da fonte)"
            color: Theme.muted
            Layout.fillWidth: true
        }

        TextField {
            id: slipDeltaField
            objectName: "slipDeltaField"
            Layout.fillWidth: true
            placeholderText: "Ex.: 1,5 ou -0,25"
            selectByMouse: true
            enabled: dialog.motivo === "" && !dialog.controller.slipAdmission.busy
            onTextChanged: dialog.deltaText = text
            onAccepted: dialog.apply()
        }

        Label {
            objectName: "slipRefusal"
            visible: text !== ""
            text: dialog.motivo !== ""
                ? dialog.motivo
                : (dialog.deltaText !== "" && !dialog.deltaValido
                    ? "Informe um número diferente de zero (vírgula ou ponto)." : "")
            color: Theme.dangerLine
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }

            PvsButton {
                objectName: "cancelSlip"
                text: "Cancelar"
                variant: "ghost"
                onClicked: dialog.close()
            }

            PvsButton {
                objectName: "applySlip"
                text: dialog.controller.slipAdmission.busy ? "Buscando quadro…" : "Aplicar Slip"
                variant: "primary"
                enabled: dialog.canApply
                onClicked: dialog.apply()
            }
        }
    }
}
