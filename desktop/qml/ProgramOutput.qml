import QtQuick
import QtMultimedia

Window {
    id: outputWindow
    objectName: "programOutputWindow"
    required property var controller
    property var commandHost: null
    property var hostWindow: null
    readonly property var router: controller ? controller.programOutput : null
    property var previousFocus: null
    property string activeScreenName: ""
    title: "Pemara · Saída limpa do Programa"
    color: "black"
    visible: false
    transientParent: hostWindow

    function syncOutput() {
        if (!router) return;
        if (!router.active) { activeScreenName = ""; hide(); return; }
        var index = router.screenIndex;
        var geometry = router.screenGeometry;
        if (index < 0 || geometry.width === undefined) {
            router.close(); return;
        }
        var target = index < Qt.application.screens.length ? Qt.application.screens[index] : null;
        var targetName = target ? target.name : String(index);
        if (visible && activeScreenName === targetName
                && x === geometry.x && y === geometry.y
                && width === geometry.width && height === geometry.height)
            return;
        if (!visible && hostWindow) previousFocus = hostWindow.activeFocusItem;
        hide();
        activeScreenName = targetName;
        if (target) screen = target;
        // Alterar screen sozinho não move uma janela no mesmo desktop virtual.
        x = geometry.x; y = geometry.y;
        width = geometry.width; height = geometry.height;
        showFullScreen();
        requestActivate();
        keyboardSurface.forceActiveFocus();
        router.setFocused(true);
    }

    onActiveChanged: { if (router) router.setFocused(active); }
    // Aceitar o fechamento também quando a janela já está oculta: o Qt
    // consulta as janelas de saída ao encerrar a aplicação. Um veto aqui
    // mantém o processo vivo depois de fechar a janela principal.
    onClosing: { if (router) router.close(); }
    Component.onCompleted: {
        router.attachSink(cleanVideo.videoSink);
        syncOutput();
    }
    Component.onDestruction: { if (router) router.attachSink(null); }

    Connections {
        target: outputWindow.router
        function onChanged() { outputWindow.syncOutput(); }
        function onClosed() {
            if (outputWindow.hostWindow && outputWindow.hostWindow.visible) {
                outputWindow.hostWindow.requestActivate();
                if (outputWindow.previousFocus) outputWindow.previousFocus.forceActiveFocus();
            }
        }
    }

    VideoOutput {
        id: cleanVideo
        objectName: "cleanProgramVideoOutput"
        anchors.fill: parent
        visible: outputWindow.controller ? outputWindow.controller.composedActive : false
        fillMode: VideoOutput.PreserveAspectFit
        endOfStreamPolicy: VideoOutput.KeepLastFrame
    }

    Item {
        id: keyboardSurface
        anchors.fill: parent
        focus: true
        Keys.onPressed: function(event) {
            if (event.key === Qt.Key_Escape) outputWindow.router.close();
            // A saída não executa comandos de edição da timeline.
            event.accepted = true;
        }
        TapHandler { onDoubleTapped: outputWindow.router.close() }
    }

    Instantiator {
        model: outputWindow.commandHost && outputWindow.commandHost.commands
               ? outputWindow.commandHost.commands.actions : []
        delegate: Shortcut {
            required property var modelData
            sequence: modelData.shortcut
            context: Qt.WindowShortcut
            autoRepeat: false
            enabled: !!outputWindow.router && outputWindow.router.focused && !modelData.conflict
                && modelData.shortcut !== ""
                && (modelData.action.indexOf("playback.") === 0
                    || modelData.action === "view.fullscreen"
                    || modelData.action === "view.clean_feed")
            onActivated: {
                if (modelData.action.indexOf("view.") === 0) outputWindow.router.close();
                else outputWindow.commandHost.executeCommand(modelData.action);
            }
        }
    }
}
