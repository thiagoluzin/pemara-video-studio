import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    property var controller: null
    property var timeline: null
    property bool allowStart: true
    readonly property bool working: controller ? controller.busy : false
    spacing: 8
    Label { text: "Gravar narração pelo microfone"; color: Theme.text; font.bold: true }
    ComboBox {
        id: input
        objectName: "recordingInput"
        Layout.fillWidth: true
        model: panel.controller ? panel.controller.inputs : []
        textRole: "name"; valueRole: "id"
        enabled: !panel.working
        displayText: count ? currentText : "Nenhuma entrada de áudio disponível"
    }
    RowLayout {
        Layout.fillWidth: true
        Label { text: "Contagem (s)"; color: Theme.muted }
        SpinBox { id: before; objectName: "recordingPreroll"; from: 0; to: 10; value: 3; enabled: !panel.working }
        Label { text: "Cauda (s)"; color: Theme.muted }
        SpinBox { id: after; objectName: "recordingPostroll"; from: 0; to: 10; value: 0; enabled: !panel.working }
    }
    RowLayout {
        Label { text: "Ajuste de sincronização (ms)"; color: Theme.muted }
        SpinBox { id: alignment; objectName: "recordingAlignment"; from: -2000; to: 2000; editable: true; enabled: !panel.working }
    }
    CheckBox { id: monitor; objectName: "recordingMonitor"; text: "Ouvir entrada (use fones)"; enabled: !panel.working }
    Label { text: "Nível de entrada"; color: Theme.muted }
    ProgressBar { objectName: "recordingLevel"; Layout.fillWidth: true; from: 0; to: 1; value: panel.controller ? panel.controller.level : 0 }
    Label {
        Layout.fillWidth: true
        text: panel.controller ? (panel.controller.countdown > 0 ? "Começa em " + panel.controller.countdown + "…" : panel.controller.message) : ""
        color: Theme.muted; wrapMode: Text.WordWrap
    }
    Label { text: panel.controller ? panel.controller.duration.toFixed(1) + " s" : ""; color: Theme.text; visible: panel.working }
    Flow {
        Layout.fillWidth: true; spacing: 6
        PvsButton {
            objectName: "recordingStart"
            text: "Gravar no playhead"
            enabled: panel.controller && panel.timeline && !panel.working && panel.allowStart && input.count > 0
            onClicked: panel.controller.startRecording(String(input.currentValue),panel.timeline.playhead,before.value,after.value,monitor.checked,alignment.value)
        }
        PvsButton {
            objectName: "recordingStop"; text: "Parar e adicionar"
            enabled: panel.working && panel.controller.phase !== "finalizing"
            onClicked: panel.controller.stopRecording()
        }
        PvsButton {
            objectName: "recordingCancel"; text: "Cancelar"
            enabled: panel.working && panel.controller.phase !== "finalizing"
            onClicked: panel.controller.cancelRecording()
        }
        PvsButton {
            objectName: "recordingRecover"; text: "Recuperar tomada"
            enabled: panel.controller && !panel.working && panel.allowStart
            onClicked: panel.controller.recoverRecordings()
        }
        PvsButton {
            text: "Atualizar entradas"
            enabled: panel.controller && !panel.working
            onClicked: panel.controller.refreshInputs()
        }
    }
}
