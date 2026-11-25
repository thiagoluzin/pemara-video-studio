import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var timeline
    required property var clip
    readonly property string clipId: panel.clip ? panel.clip.clipId : ""
    readonly property var entries: panel.clip ? panel.timeline.audioEffectStack(panel.clipId) : []
    property string status: ""
    Layout.fillWidth: true
    function spec(type) {
        var catalog = panel.timeline.audioEffectCatalog || [];
        for (var i=0;i<catalog.length;i++) if (catalog[i].id === type) return catalog[i];
        return {label:type, params:[]};
    }
    Connections {
        target: panel.timeline
        function onInfoOccurred(message) { panel.status = message; }
    }
    Label { color: Theme.text; font.bold: true; text: "Efeitos de áudio · " + panel.entries.length + "/" + panel.timeline.audioEffectLimit }
    Label { text: "A ordem da cadeia altera o resultado."; color: Theme.muted; font.pixelSize: Theme.fontXs }
    Repeater {
        model: panel.entries
        delegate: ColumnLayout {
            id: row
            required property var modelData
            required property int index
            readonly property var entry: modelData
            Layout.fillWidth: true
            RowLayout {
                Layout.fillWidth: true
                PvsButton {
                    objectName: "audioFxEnable_" + row.entry.id
                    small: true; checkable: true; checked: row.entry.enabled !== false
                    text: checked ? "Ligado" : "Desligado"
                    onClicked: panel.timeline.setAudioEffectEnabled(panel.clipId, row.entry.id, checked)
                }
                Label { text: panel.spec(row.entry.type).label; color: Theme.text; Layout.fillWidth: true; elide: Text.ElideRight }
                PvsButton {
                    objectName: "audioFxUp_" + row.entry.id
                    text: "▲"; small: true; enabled: row.index > 0
                    onClicked: panel.timeline.moveAudioEffect(panel.clipId, row.entry.id, -1)
                }
                PvsButton {
                    objectName: "audioFxDown_" + row.entry.id
                    text: "▼"; small: true; enabled: row.index + 1 < panel.entries.length
                    onClicked: panel.timeline.moveAudioEffect(panel.clipId, row.entry.id, 1)
                }
                PvsButton {
                    objectName: "audioFxRemove_" + row.entry.id
                    text: "✕"; small: true
                    onClicked: panel.timeline.removeAudioEffect(panel.clipId, row.entry.id)
                }
            }
            Label {
                text: panel.spec(row.entry.type).descricao || ""
                visible: text !== ""; wrapMode: Text.WordWrap; Layout.fillWidth: true
                color: Theme.muted; font.pixelSize: Theme.fontXs
            }
            Repeater {
                model: panel.spec(row.entry.type).params || []
                delegate: ColumnLayout {
                    id: parameter
                    required property var modelData
                    Layout.fillWidth: true
                    Label { text: parameter.modelData.label + (parameter.modelData.unit ? " (" + parameter.modelData.unit + ")" : ""); color: Theme.muted; font.pixelSize: Theme.fontXs }
                    EditGestureSlider {
                        objectName: "audioFxParam_" + row.entry.id + "_" + parameter.modelData.key
                        Layout.fillWidth: true
                        gestureController: panel.timeline
                        gestureKey: "audio:" + panel.clipId + ":" + row.entry.id + ":" + parameter.modelData.key
                        from: parameter.modelData.min; to: parameter.modelData.max; stepSize: parameter.modelData.step || 0.01
                        value: (row.entry.params || {})[parameter.modelData.key] === undefined ? parameter.modelData.default : row.entry.params[parameter.modelData.key]
                        enabled: row.entry.enabled !== false
                        onMoved: panel.timeline.setAudioEffectParam(panel.clipId, row.entry.id, parameter.modelData.key, value)
                    }
                }
            }
        }
    }
    ComboBox {
        objectName: "audioFxAdd"
        Layout.fillWidth: true
        model: [{id:"", label:"Adicionar efeito de áudio…"}].concat(panel.timeline.audioEffectCatalog || [])
        textRole: "label"
        enabled: panel.entries.length < panel.timeline.audioEffectLimit
        onActivated: {
            if (currentIndex > 0) panel.timeline.addAudioEffect(panel.clipId, model[currentIndex].id);
            currentIndex = 0;
        }
    }
    RowLayout {
        Layout.fillWidth: true
        TextField { id: presetName; objectName: "audioPresetName"; placeholderText: "Nome do preset de áudio"; Layout.fillWidth: true }
        PvsButton {
            objectName: "audioPresetSave"; text: "Salvar cadeia"; small: true
            enabled: panel.entries.length > 0 && presetName.text.trim() !== ""
            onClicked: if (panel.timeline.saveAudioPresetFromClip(panel.clipId, presetName.text)) presetName.text = "";
        }
    }
    Label { objectName: "audioFxStatus"; text: panel.status; visible: text !== ""; wrapMode: Text.WordWrap; Layout.fillWidth: true; color: Theme.muted }
}
