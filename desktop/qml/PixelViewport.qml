import QtQuick
import QtQuick.Controls
import QtMultimedia

// Geometry is in logical coordinates. At 100%, one presentation-image pixel
// occupies one device pixel. Qt's implicit size includes SAR and rotation.
Item {
    id: viewport
    objectName: "programPixelViewport"
    clip: true
    property string zoomMode: "Ajustar"
    property bool keepLastFrame: false
    property bool videoVisible: true
    property alias videoSink: video.videoSink
    readonly property real deviceScale: Screen.devicePixelRatio || 1
    readonly property real imageWidth: video.implicitWidth
    readonly property real imageHeight: video.implicitHeight
    readonly property real offsetX: scroll.contentX
    readonly property real offsetY: scroll.contentY
    readonly property real imageX: video.x
    readonly property real imageY: video.y
    readonly property real displayWidth: video.width
    readonly property real displayHeight: video.height
    property real centerU: 0.5
    property real centerV: 0.5
    property bool layingOut: false
    property real settledViewportWidth: 0
    property real settledViewportHeight: 0
    property var inspected: ({})

    function clearOutput() { video.clearOutput(); inspected = ({}); }
    function rememberCenter() {
        if (layingOut || layoutTimer.running || video.width <= 0 || video.height <= 0) return;
        centerU = Math.max(0, Math.min(1, (scroll.contentX + settledViewportWidth / 2 - video.x) / video.width));
        centerV = Math.max(0, Math.min(1, (scroll.contentY + settledViewportHeight / 2 - video.y) / video.height));
    }
    function updateInspection() {
        inspected = pixelHover.hovered ? pixelAt(pixelHover.point.position.x, pixelHover.point.position.y) : ({});
    }
    function panTo(x, y) {
        scroll.contentX = Math.max(0, Math.min(Math.max(0, scroll.contentWidth - scroll.width), x));
        scroll.contentY = Math.max(0, Math.min(Math.max(0, scroll.contentHeight - scroll.height), y));
        rememberCenter();
    }
    function centerImage() { centerU = 0.5; centerV = 0.5; layoutTimer.restart(); }
    function relayout() {
        layingOut = true;
        var factor = zoomMode === "200%" ? 2 : 1;
        var fit = zoomMode === "Ajustar" || imageWidth <= 0 || imageHeight <= 0;
        var scale = fit ? Math.min(width / Math.max(1, imageWidth), height / Math.max(1, imageHeight))
                        : factor / Math.max(0.01, deviceScale);
        video.width = Math.max(0, imageWidth * scale);
        video.height = Math.max(0, imageHeight * scale);
        scroll.contentWidth = Math.max(scroll.width, video.width);
        scroll.contentHeight = Math.max(scroll.height, video.height);
        video.x = (scroll.contentWidth - video.width) / 2;
        video.y = (scroll.contentHeight - video.height) / 2;
        scroll.contentX = Math.max(0, Math.min(scroll.contentWidth - scroll.width,
                                           video.x + centerU * video.width - scroll.width / 2));
        scroll.contentY = Math.max(0, Math.min(scroll.contentHeight - scroll.height,
                                           video.y + centerV * video.height - scroll.height / 2));
        settledViewportWidth = scroll.width; settledViewportHeight = scroll.height;
        layingOut = false;
        inspected = ({});
    }
    // Coordinates describe the displayed, orientation/SAR-corrected image,
    // not unrotated encoded samples. Bars and off-image points are excluded.
    function pixelAt(x, y) {
        if (imageWidth <= 0 || imageHeight <= 0 || video.width <= 0 || video.height <= 0
                || x < 0 || y < 0 || x >= width || y >= height) return ({});
        var u = (x + scroll.contentX - video.x) / video.width;
        var v = (y + scroll.contentY - video.y) / video.height;
        if (u < 0 || v < 0 || u >= 1 || v >= 1) return ({});
        return {x: Math.min(Math.ceil(imageWidth) - 1, Math.floor(u * imageWidth)),
                y: Math.min(Math.ceil(imageHeight) - 1, Math.floor(v * imageHeight)),
                width: imageWidth, height: imageHeight};
    }
    onZoomModeChanged: layoutTimer.restart()
    onWidthChanged: layoutTimer.restart()
    onHeightChanged: layoutTimer.restart()
    onDeviceScaleChanged: layoutTimer.restart()
    onImageWidthChanged: { centerU = 0.5; centerV = 0.5; layoutTimer.restart(); }
    onImageHeightChanged: { centerU = 0.5; centerV = 0.5; layoutTimer.restart(); }
    Component.onCompleted: layoutTimer.restart()
    Timer { id: layoutTimer; interval: 0; onTriggered: viewport.relayout() }

    Flickable {
        id: scroll
        objectName: "programPixelScroll"
        anchors.fill: parent
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: viewport.zoomMode !== "Ajustar"
        onContentXChanged: { viewport.rememberCenter(); viewport.updateInspection(); }
        onContentYChanged: { viewport.rememberCenter(); viewport.updateInspection(); }
        ScrollBar.horizontal: ScrollBar { policy: viewport.zoomMode === "Ajustar" ? ScrollBar.AlwaysOff : ScrollBar.AsNeeded }
        ScrollBar.vertical: ScrollBar { policy: viewport.zoomMode === "Ajustar" ? ScrollBar.AlwaysOff : ScrollBar.AsNeeded }
        VideoOutput {
            id: video
            objectName: "programVideoOutput"
            visible: viewport.videoVisible
            fillMode: VideoOutput.PreserveAspectFit
            endOfStreamPolicy: viewport.keepLastFrame ? VideoOutput.KeepLastFrame : VideoOutput.ClearOutput
        }
    }
    HoverHandler {
        id: pixelHover
        onPointChanged: viewport.inspected = viewport.pixelAt(point.position.x, point.position.y)
        onHoveredChanged: { if (!hovered) viewport.inspected = ({}); }
    }
}
