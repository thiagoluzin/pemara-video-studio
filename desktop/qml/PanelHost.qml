import QtQuick
import QtQuick.Controls
import QtQuick.Window

Item {
    id: host
    required property var workspace
    required property string panelKey
    required property string panelTitle
    property bool available: true
    property real minimumContentWidth: 260
    readonly property var panelState: workspace.panels[panelKey] || ({})
    readonly property bool detached: !!panelState.detached
    property bool restoring: false
    default property alias panelContent: body.data
    visible: available && panelState.visible !== false && !detached

    property Item body: Item {
        id: body
        parent: host.detached ? floating.contentItem : host
        anchors.fill: parent
    }
    property Window detachedWindow: ApplicationWindow {
        id: floating
        objectName: host.panelKey + "FloatingWindow"
        title: "Pemara · " + host.panelTitle + " — feche para reencaixar"
        color: Theme.bg
        palette.window: Theme.bg
        palette.windowText: Theme.text
        palette.base: Theme.surface
        palette.text: Theme.text
        palette.placeholderText: Theme.muted
        palette.button: Theme.surface2
        palette.buttonText: Theme.text
        palette.highlight: Theme.accent
        palette.highlightedText: Theme.accentInk
        minimumWidth: host.minimumContentWidth
        minimumHeight: 180
        visible: host.detached && host.available && host.panelState.visible !== false && !host.workspace.closing
        onClosing: function(event) {
            if (host.workspace.closing) { event.accepted = true; return; }
            event.accepted = false;
            host.workspace.setDetached(host.panelKey, false);
            host.forceActiveFocus();
        }
        onXChanged: host.queueSave()
        onYChanged: host.queueSave()
        onWidthChanged: host.queueSave()
        onHeightChanged: host.queueSave()
    }
    property Timer saveTimer: Timer {
        interval: 180
        onTriggered: if (floating.visible && !host.restoring) host.workspace.saveWindow(host.panelKey, floating.x, floating.y, floating.width, floating.height)
    }
    function queueSave() { if (!restoring && floating.visible) saveTimer.restart(); }
    function restoreWindow() {
        var rect = workspace.windowGeometry(panelKey);
        if (rect.width === undefined) return;
        restoring = true;
        floating.x = rect.x; floating.y = rect.y; floating.width = rect.width; floating.height = rect.height;
        restoring = false;
    }
    property Connections stateConnections: Connections {
        target: host.workspace
        function onPanelsChanged() { host.restoreWindow(); }
        function onClosingChanged() {
            if (host.detached) host.workspace.saveWindow(host.panelKey, floating.x, floating.y, floating.width, floating.height);
        }
    }
    Component.onCompleted: restoreWindow()
    Component.onDestruction: { saveTimer.stop(); floating.visible = false; }
}
