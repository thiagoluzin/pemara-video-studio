import QtQuick
import QtQuick.Controls

// The pointer lifetime, rather than disk/timer speed, identifies one undo step.
PvsSlider {
    id: slider
    required property var gestureController
    required property string gestureKey
    property string gestureToken: ""
    function finishGesture() {
        if (gestureToken && gestureController)
            gestureController.endParameterGesture(gestureToken);
        gestureToken = "";
    }
    onPressedChanged: {
        if (pressed && gestureController)
            gestureToken = gestureController.beginParameterGesture(gestureKey);
        else finishGesture();
    }
    Component.onDestruction: finishGesture()
}
