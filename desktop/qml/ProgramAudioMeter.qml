import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: meter
    required property var levels
    objectName: "programAudioMeter"
    spacing: 8
    Label {
        text: "PCM Programa"
        color: Theme.muted
        font.pixelSize: Theme.fontSm
        ToolTip.text: meter.levels.scope + ". Pico e RMS em dBFS; não mede a saída física."
        ToolTip.visible: scopeHover.hovered
        HoverHandler { id: scopeHover }
    }
    Repeater {
        model: meter.levels.channels || []
        delegate: RowLayout {
            required property var modelData
            spacing: 3
            Label {
                text: (meter.levels.channels.length === 2 ? (modelData.channel === 1 ? "L" : "R") : String(modelData.channel))
                      + " " + (modelData.peakDb <= -120 ? "−∞" : modelData.peakDb.toFixed(1))
                color: modelData.clipping ? "#ff6060" : Theme.muted
                font.pixelSize: Theme.fontSm
            }
            Rectangle {
                implicitWidth: 48; implicitHeight: 9
                color: "#292e38"
                Rectangle {
                    width: parent.width * Math.max(0, Math.min(1, (modelData.rmsDb + 60) / 60))
                    height: parent.height
                    color: modelData.clipping ? "#ff6060" : "#55b98b"
                }
                Rectangle {
                    x: (parent.width - 2) * Math.max(0, Math.min(1, (modelData.peakDb + 60) / 60))
                    width: 2; height: parent.height; color: "#e8dd9b"
                }
                ToolTip.text: "Canal " + modelData.channel + ": pico " + modelData.peakDb.toFixed(2)
                              + " dBFS · RMS " + modelData.rmsDb.toFixed(2) + " dBFS"
                ToolTip.visible: barHover.hovered
                HoverHandler { id: barHover }
            }
        }
    }
    Label {
        visible: !meter.levels.active
        text: "Sem medição"
        color: Theme.muted
        font.pixelSize: Theme.fontSm
    }
}
