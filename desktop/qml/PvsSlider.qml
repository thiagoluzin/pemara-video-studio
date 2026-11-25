import QtQuick
import QtQuick.Controls

// Navigation keys belong to the focused parameter, before app shortcuts.
Slider {
    Keys.onShortcutOverride: (event) => {
        var modified = event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier);
        if (!modified && [Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down,
                Qt.Key_Home, Qt.Key_End].indexOf(event.key) >= 0)
            event.accepted = true;
    }
}
