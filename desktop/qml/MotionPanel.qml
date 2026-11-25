import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var timeline
    readonly property var ctl: timeline.motion
    property bool expanded: false
    Layout.fillWidth: true
    function configure() {
        if (!ctl.configure(mode.currentIndex === 1 ? "fixed" : mode.currentIndex === 2 ? "rolling" : "smooth", Number(smoothing.text.replace(",", ".")), autoScale.checked, Number(zoom.text.replace(",", ".")))) return false;
        return ctl.configureRolling(rolling.checked, Number(readout.text.replace(",", ".")), ["top-bottom", "bottom-top", "left-right", "right-left"][scan.currentIndex]);
    }
    PvsButton { objectName: "motionToggle"; text: panel.expanded ? "▾ Movimento e estabilização" : "▸ Movimento e estabilização"; onClicked: panel.expanded = !panel.expanded }
    ColumnLayout {
        visible: panel.expanded
        Layout.fillWidth: true
        Label { text: "Análise CPU reutilizável de até 10 min. Translação, rotação e escala; saída normalizada a 30 quadros/s antes do retiming. Escolha uma região com textura estável."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        RowLayout {
            Label { text: "Região X/Y/L/A (0–1)"; color: Theme.muted }
            TextField { id: rx; text: "0.1"; Layout.preferredWidth: 48 }
            TextField { id: ry; text: "0.1"; Layout.preferredWidth: 48 }
            TextField { id: rw; text: "0.8"; Layout.preferredWidth: 48 }
            TextField { id: rh; text: "0.8"; Layout.preferredWidth: 48 }
        }
        RowLayout {
            PvsButton { objectName: "motionAnalyze"; text: "Analisar movimento"; enabled: !panel.ctl.busy && !!panel.ctl.target.clipId; onClicked: panel.ctl.analyze(Number(rx.text.replace(",", ".")), Number(ry.text.replace(",", ".")), Number(rw.text.replace(",", ".")), Number(rh.text.replace(",", "."))) }
            PvsButton { objectName: "motionCancel"; text: "Cancelar"; enabled: panel.ctl.busy; onClicked: panel.ctl.cancel() }
        }
        ProgressBar { visible: panel.ctl.busy; Layout.fillWidth: true; from: 0; to: 100; value: panel.ctl.progress }
        Label { text: panel.ctl.message; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        ComboBox { id: mode; objectName: "motionMode"; model: ["Suavizar câmera", "No Motion · fixar no primeiro quadro", "Apenas reparar rolling shutter"] }
        RowLayout {
            CheckBox { id: rolling; objectName: "rollingEnabled"; text: "Rolling shutter · leitura linear" }
            Label { text: "Leitura (0–33,333 ms)"; color: Theme.muted }
            TextField { id: readout; objectName: "rollingReadout"; text: "16"; Layout.preferredWidth: 65 }
        }
        ComboBox { id: scan; objectName: "rollingDirection"; model: ["Leitura de cima para baixo", "Leitura de baixo para cima", "Leitura da esquerda para direita", "Leitura da direita para esquerda"] }
        Label { text: "Calibração manual: informe o tempo de leitura do sensor e a direção. Usa a velocidade de câmera medida por quadro; não estima movimentos rápidos dentro do quadro, oclusões ou gelatina complexa. Compare linhas e reduza a leitura se piorar."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        RowLayout {
            Label { text: "Suavização (0–5 s)"; color: Theme.muted }
            TextField { id: smoothing; text: "0.5"; Layout.preferredWidth: 65 }
            Label { text: "Maior = mais estabilidade e recorte"; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        }
        RowLayout {
            CheckBox { id: autoScale; text: "Auto Scale"; checked: true }
            Label { text: "Teto de ampliação (1–2×)"; color: Theme.muted }
            TextField { id: zoom; text: "1.3"; Layout.preferredWidth: 60 }
            PvsButton { objectName: "motionReview"; text: "Revisar ajustes"; enabled: panel.ctl.ready; onClicked: panel.configure() }
        }
        Label {
            text: panel.ctl.summary.error || (panel.ctl.ready ? "Ampliação: " + Number(panel.ctl.summary.zoom || 1).toFixed(3) + "×; necessária: " + Number(panel.ctl.summary.zoomNeeded || 1).toFixed(3) + "×. " + (panel.ctl.summary.borderRisk ? "Teto insuficiente: bordas repetidas podem aparecer. Reduza suavização ou aumente o teto." : "Recorte cobre as bordas analisadas.") : "")
            wrapMode: Text.Wrap; Layout.fillWidth: true; color: panel.ctl.summary.borderRisk ? Theme.accent : Theme.muted
        }
        RowLayout {
            PvsButton { objectName: "motionApply"; text: "Aplicar"; enabled: panel.ctl.ready && !panel.ctl.summary.error; onClicked: if (panel.configure()) panel.ctl.apply() }
            PvsButton { objectName: "motionEdit"; text: "Editar aplicado"; enabled: !panel.ctl.busy; onClicked: if (panel.ctl.loadApplied()) { mode.currentIndex = panel.ctl.summary.mode === "fixed" ? 1 : panel.ctl.summary.mode === "rolling" ? 2 : 0; smoothing.text = String(panel.ctl.summary.smoothing || 0); zoom.text = String(panel.ctl.summary.maxZoom); autoScale.checked = panel.ctl.summary.autoScale; rolling.checked = panel.ctl.summary.rollingShutter.enabled; readout.text = String(panel.ctl.summary.rollingShutter.readoutMs); scan.currentIndex = ["top-bottom", "bottom-top", "left-right", "right-left"].indexOf(panel.ctl.summary.rollingShutter.direction); } }
            PvsButton { objectName: "motionRemove"; text: "Remover"; enabled: !panel.ctl.busy && !!panel.ctl.target.clipId; onClicked: panel.ctl.remove() }
        }
    }
}
