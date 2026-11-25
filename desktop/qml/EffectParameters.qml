import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ColumnLayout {
    id: parameters
    required property var timeline
    required property var effect
    required property string scope
    required property string reference
    readonly property var specs: {
        if (!parameters.effect || parameters.effect.params === undefined) return [];
        var catalog = parameters.timeline.effectCatalog;
        for (var i=0;i<catalog.length;i++)
            if (catalog[i].id === parameters.effect.type) return catalog[i].params || [];
        return [];
    }
    visible: specs.length > 0
    Layout.fillWidth: true
    Repeater {
        model: parameters.specs
        delegate: ColumnLayout {
            id: parameter
            required property var modelData
            Layout.fillWidth: true
            Label { text: parameter.modelData.label; color: Theme.muted; font.pixelSize: Theme.fontXs }
            EditGestureSlider {
                objectName: "effectParam_" + parameters.scope + "_" + parameters.effect.id + "_" + parameter.modelData.key
                Layout.fillWidth: true
                gestureController: parameters.timeline
                gestureKey: (parameters.scope === "clip" ? "effect:" : "stack:" + parameters.scope + ":") + parameters.reference + ":" + parameters.effect.id + ":" + parameter.modelData.key
                from: parameter.modelData.min
                to: parameter.modelData.max
                stepSize: 0.01
                value: parameters.effect.params[parameter.modelData.key] === undefined ? parameter.modelData.default : parameters.effect.params[parameter.modelData.key]
                enabled: parameters.effect.enabled !== false
                onMoved: {
                    if (parameters.scope === "clip")
                        parameters.timeline.setEffectParam(parameters.reference, parameters.effect.id, parameter.modelData.key, value);
                    else
                        parameters.timeline.setStackEffectParam(parameters.scope, parameters.reference, parameters.effect.id, parameter.modelData.key, value);
                }
            }
        }
    }
}
