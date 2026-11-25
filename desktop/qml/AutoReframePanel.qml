import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtMultimedia

ColumnLayout {
    id: panel
    required property var timeline
    readonly property var ctl: timeline.autoReframe
    readonly property var target: ctl.target
    property bool expanded: false
    property real rx: 0.25
    property real ry: 0.2
    property real rw: 0.3
    property real rh: 0.5
    property int frameIndex: 0
    function syncPoint() {
        var p = panel.ctl.points[points.currentIndex];
        if (p) { panel.frameIndex = points.currentIndex; centerX.text = String(p.x); centerY.text = String(p.y); source.position = Number(p.t) * 1000; }
    }
    Connections { target: panel.ctl; function onChanged() { panel.syncPoint(); } }
    Layout.fillWidth: true
    PvsButton { objectName: "autoReframeToggle"; text: panel.expanded ? "▾ Auto Reframe" : "▸ Auto Reframe"; onClicked: panel.expanded = !panel.expanded }
    ColumnLayout {
        visible: panel.expanded
        Layout.fillWidth: true
        Label { text: "Marque um alvo com textura no primeiro quadro da fonte. Até 10 min / 64 amostras. A sequência muda de proporção ao aplicar; revise os demais trechos."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        Item {
            id: viewport
            Layout.fillWidth: true
            Layout.preferredHeight: 140
            MediaPlayer {
        Component.onCompleted: playerController.observeDecoderPlayer(this)
                id: source
                source: panel.expanded ? (panel.target.source || "") : ""
                videoOutput: video
                onMediaStatusChanged: if (mediaStatus === MediaPlayer.LoadedMedia) position = Number(panel.target.sourceStart || 0) * 1000
                // Sem AudioOutput: esta superfície só mostra o quadro do alvo.
            }
            VideoOutput { id: video; anchors.fill: parent; fillMode: VideoOutput.PreserveAspectFit }
            Item {
                id: imageArea
                x: video.contentRect.x; y: video.contentRect.y
                width: video.contentRect.width; height: video.contentRect.height
                Rectangle { x: panel.rx * imageArea.width; y: panel.ry * imageArea.height; width: panel.rw * imageArea.width; height: panel.rh * imageArea.height; color: "transparent"; border.color: Theme.accent; border.width: 2 }
                MouseArea {
                    anchors.fill: parent
                    enabled: !panel.ctl.busy
                    property real sx: 0
                    property real sy: 0
                    onPressed: function(mouse) { sx = mouse.x / width; sy = mouse.y / height; }
                    onPositionChanged: function(mouse) {
                        if (!pressed) return;
                        var ex = Math.max(0, Math.min(1, mouse.x / width));
                        var ey = Math.max(0, Math.min(1, mouse.y / height));
                        panel.rx = Math.min(sx, ex); panel.ry = Math.min(sy, ey);
                        panel.rw = Math.max(0.02, Math.abs(ex - sx)); panel.rh = Math.max(0.02, Math.abs(ey - sy));
                    }
                }
            }
        }
        RowLayout {
            ComboBox { id: aspect; model: ["9:16", "16:9"] }
            PvsButton { objectName: "autoReframeAnalyze"; text: "Analisar alvo"; enabled: !panel.ctl.busy && !!panel.target.clipId; onClicked: panel.ctl.start(panel.rx, panel.ry, panel.rw, panel.rh, aspect.currentText) }
            PvsButton { text: "Cancelar"; enabled: panel.ctl.busy; onClicked: panel.ctl.cancel() }
        }
        ProgressBar { visible: panel.ctl.busy; Layout.fillWidth: true; from: 0; to: 100; value: panel.ctl.progress }
        Label { text: panel.ctl.message; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.muted }
        RowLayout {
            PvsButton { objectName: "autoReframeApply"; text: "Aplicar"; enabled: panel.ctl.ready; onClicked: panel.ctl.apply() }
            PvsButton { text: "Editar aplicado"; enabled: !panel.ctl.busy; onClicked: panel.ctl.loadApplied() }
            PvsButton { text: "Remover"; enabled: !!panel.target.clipId && !panel.ctl.busy; onClicked: panel.ctl.remove() }
        }
        ColumnLayout {
            visible: panel.ctl.ready
            Layout.fillWidth: true
            ComboBox {
                id: points
                Layout.fillWidth: true
                model: panel.ctl.points.map(function(p) { return Number(p.t).toFixed(2) + " s · " + Number(p.x).toFixed(3) + ", " + Number(p.y).toFixed(3); })
                onActivated: panel.syncPoint()
            }
            RowLayout {
                Label { text: "Centro X/Y (0–1)"; color: Theme.muted }
                TextField { id: centerX; Layout.preferredWidth: 65; text: "0.5" }
                TextField { id: centerY; Layout.preferredWidth: 65; text: "0.5" }
                PvsButton { text: "Ajustar"; onClicked: panel.ctl.editPoint(panel.frameIndex, Number(centerX.text.replace(",", ".")), Number(centerY.text.replace(",", "."))) }
            }
        }
    }
}
