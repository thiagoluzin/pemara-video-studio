import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: dialog
    required property var controller
    property string operation: ""
    property string contextToken: ""
    property string valueText: ""
    property string reason: ""
    property bool compositionMode: false
    property bool ownerMode: false
    property bool ownerSourceClock: false
    property bool memberRateMode: false
    property bool compositionRollMode: false
    property bool compositionSlideMode: false
    readonly property var captions: ({roll: "Roll — mover corte", slide: "Slide — deslizar trecho",
        extend: "Estender borda", rate_stretch: "Ajustar duração e velocidade", hold_duration: "Duração da espera"})
    readonly property real value: {
        var text = valueText.trim().replace(",", ".");
        return /[0-9]/.test(text) && isFinite(Number(text)) ? Number(text) : NaN;
    }
    readonly property bool validValue: value === value && Math.abs(value) <= 86400
        && (operation === "extend" ? value >= 0 : operation === "rate_stretch" || operation === "hold_duration" ? value > 0 : Math.abs(value) > 1e-9)
    readonly property bool canApply: contextToken !== "" && reason === "" && validValue
    title: compositionMode ? "Aparar borda da composição" : captions[operation] || "Editar tempo"
    modal: true
    standardButtons: Dialog.NoButton
    width: 560
    height: operation === "extend" ? 380 : 340
    padding: Theme.pad

    function request(mode) {
        compositionSlideMode = false;
        compositionRollMode = false;
        memberRateMode = false;
        ownerMode = false;
        compositionMode = false;
        if (contextToken)
            controller.endTemporalEdit(contextToken);
        operation = mode;
        contextToken = String(controller.beginTemporalEdit(mode) || "");
        if (!contextToken) {
            close();
            return;
        }
        valueText = "";
        temporalValueField.clear();
        edgeChoice.currentIndex = 0;
        refresh();
        open();
    }
    function requestComposition(clipId, viewId, viewToken) {
        compositionSlideMode = false;
        compositionRollMode = false;
        memberRateMode = false;
        ownerMode = false;
        if (contextToken)
            controller.endTemporalEdit(contextToken);
        var captured = controller.beginCompositionTrimDialog(clipId, viewId, viewToken);
        if (!captured.ok) { close(); return; }
        compositionMode = true;
        operation = "extend";
        contextToken = String(captured.token);
        valueText = "";
        temporalValueField.clear();
        edgeChoice.currentIndex = 0;
        refresh();
        open();
    }
    function requestOwner(groupId, mode) {
        compositionSlideMode = false;
        compositionRollMode = false;
        memberRateMode = false;
        if (contextToken) controller.endTemporalEdit(contextToken);
        var captured = controller.beginCompositionOwnerTemporal(groupId, mode);
        if (!captured.ok) { close(); return; }
        ownerMode = true; compositionMode = false; operation = mode;
        ownerSourceClock = captured.clockDomain === "source";
        contextToken = String(captured.token); valueText = ""; temporalValueField.clear();
        edgeChoice.currentIndex = 0; reason = ""; open();
    }
    function requestCompositionRate(clipId, viewId, viewToken) {
        compositionSlideMode = false;
        compositionRollMode = false;
        if (contextToken) controller.endTemporalEdit(contextToken);
        var captured = controller.beginCompositionRateDialog(clipId, viewId, viewToken);
        if (!captured.ok) { close(); return; }
        memberRateMode = true; ownerMode = false; compositionMode = false;
        operation = "rate_stretch"; contextToken = String(captured.token);
        valueText = ""; temporalValueField.clear(); reason = ""; open();
    }
    function requestCompositionRoll(clipId, viewId, viewToken) {
        compositionSlideMode = false;
        if (contextToken) controller.endTemporalEdit(contextToken);
        var captured = controller.beginCompositionRollDialog(clipId, viewId, viewToken);
        if (!captured.ok) { close(); return; }
        compositionRollMode = true; memberRateMode = false; ownerMode = false; compositionMode = false;
        operation = "roll"; contextToken = String(captured.token);
        valueText = ""; temporalValueField.clear(); reason = ""; open();
    }
    function requestCompositionSlide(clipId, viewId, viewToken) {
        if (contextToken) controller.endTemporalEdit(contextToken);
        var captured = controller.beginCompositionSlideDialog(clipId, viewId, viewToken);
        if (!captured.ok) { close(); return; }
        compositionSlideMode = true; compositionRollMode = false; memberRateMode = false;
        ownerMode = false; compositionMode = false; operation = "slide";
        contextToken = String(captured.token); valueText = ""; temporalValueField.clear(); reason = ""; open();
    }
    function refresh() {
        reason = String(controller.temporalRefusalReason(operation) || "");
    }
    function apply() {
        if (!canApply || !controller.applyTemporalEdit(contextToken, value, edgeChoice.currentIndex === 0 ? "end" : "start"))
            return false;
        close();
        return true;
    }
    onOpened: temporalValueField.forceActiveFocus()
    onClosed: {
        compositionSlideMode = false;
        controller.endTemporalEdit(contextToken);
        contextToken = "";
        ownerMode = false; compositionMode = false;
        memberRateMode = false;
        compositionRollMode = false;
        valueText = "";
        compositionMode = false;
        temporalValueField.clear();
    }
    Component.onDestruction: {
        if (contextToken && controller)
            controller.endTemporalEdit(contextToken);
    }
    background: Rectangle { color: Theme.surface; radius: Theme.radius; border.width: 1; border.color: Theme.line }
    ColumnLayout {
        anchors.fill: parent
        spacing: Theme.gap
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Theme.text
            text: dialog.compositionSlideMode ? "Desloca a entrada real deste trecho pelo tempo informado na sequência principal. O trecho mantém sua fonte e duração interna; os dois vizinhos e os pares de áudio acompanham, preservando a duração do conjunto."
                : dialog.compositionRollMode ? "Move o corte na saída deste trecho pelo deslocamento informado na sequência principal. O vizinho e os pares de áudio acompanham; o conjunto mantém sua duração. Pais reversos escolhem o vizinho correspondente na fonte."
                : dialog.memberRateMode ? "Ajusta a duração do membro inteiro na fonte da composição, incluindo suas outras vistas e o áudio vinculado. O tempo usa o relógio interno da fonte, antes da velocidade e do recorte do pai. A janela do conjunto permanece igual."
                : dialog.ownerMode ? (dialog.operation === "extend"
                    ? (dialog.ownerSourceClock ? "Ajusta a janela do conjunto interno. Informe o tempo absoluto na fonte da composição que o contém, antes do recorte e da velocidade dos pais."
                       : "Ajusta a janela da composição inteira. O destino usa o relógio da sequência principal e os membros continuam nas posições relativas da fonte.")
                    : dialog.operation === "hold_duration" ? "Sustenta o mesmo quadro pelo tempo informado, preservando os membros da fonte."
                    : "Muda a duração da composição inteira e sua velocidade. Os membros da fonte permanecem editáveis e suas posições não mudam.")
                : dialog.compositionMode ? "Ajusta a borda do membro inteiro, incluindo suas outras vistas. O destino usa o relógio da sequência principal; pais reversos invertem a borda editada."
                : dialog.operation === "roll" ? "Move o corte entre o trecho selecionado e o seguinte, preservando a duração total."
                : dialog.operation === "slide" ? "Desloca o trecho na sequência e ajusta os vizinhos contíguos. O par A/V acompanha a edição."
                : dialog.operation === "extend" ? "Escolha uma borda e o tempo absoluto de destino na sequência. O par A/V acompanha a edição."
                : "Informe a duração desejada na sequência. A velocidade do vídeo e do áudio vinculado muda em conjunto, de 0,1× a 16×."
        }
        ComboBox {
            id: edgeChoice
            objectName: "temporalEdgeChoice"
            Layout.fillWidth: true
            visible: dialog.operation === "extend"
            model: dialog.compositionMode ? ["Borda de saída na composição", "Borda de entrada na composição"] : ["Borda de saída", "Borda de entrada"]
        }
        Label {
            color: Theme.muted
            text: dialog.memberRateMode ? "Duração do membro na fonte (segundos)"
                : dialog.ownerMode && dialog.ownerSourceClock && dialog.operation === "extend" ? "Destino na fonte do pai (segundos)"
                : dialog.operation === "extend" ? "Destino na sequência (segundos)"
                : dialog.operation === "rate_stretch" || dialog.operation === "hold_duration" ? "Duração desejada (segundos)" : "Deslocamento na sequência (segundos)"
        }
        TextField {
            id: temporalValueField
            objectName: "temporalValueField"
            Layout.fillWidth: true
            placeholderText: dialog.operation === "roll" || dialog.operation === "slide" ? "Ex.: 0,2 ou -0,2" : "Ex.: 1,5"
            selectByMouse: true
            onTextChanged: dialog.valueText = text
            onAccepted: dialog.apply()
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Theme.dangerLine
            visible: text !== ""
            text: dialog.reason !== "" ? dialog.reason : dialog.valueText !== "" && !dialog.validValue ? "Informe um tempo válido, com vírgula ou ponto." : ""
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            PvsButton { objectName: "cancelTemporalEdit"; text: "Cancelar"; variant: "ghost"; onClicked: dialog.close() }
            PvsButton { objectName: "applyTemporalEdit"; text: "Aplicar"; variant: "primary"; enabled: dialog.canApply; onClicked: dialog.apply() }
        }
    }
}
