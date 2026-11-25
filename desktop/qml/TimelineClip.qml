import QtQuick
import QtQuick.Controls

// Clipe da timeline — SO DESENHO.
//
// A posicao e o tamanho vem do nucleo (`timelineStart`, `outputDuration`), o
// QML nao guarda posicao propria. Durante um gesto existe uma PREVIA
// (`previewX`/`previewW`) para o arrasto responder na hora; ela e descartada
// no fim, e o valor que sobra e o que o controlador gravou. Gravar a cada
// passo do mouse era o defeito antigo: uma revisao, um grupo de desfazer e
// uma gravacao em disco por pixel andado.
//
// O ima NAO decide se o clipe se move: `dragTo` devolve onde ele cai, e o
// movimento acontece igual com o ima ligado ou desligado.
Rectangle {
    id: clipItem
    // clipData vem do wrapper inline (TimelineTrack.qml): prop plana com
    // binding estavel. `selected` e live sobre props do componente.
    property var clipData: ({})
    required property var controller
    required property real pxPerSecond
    required property real laneHeight
    property var timelineRoot: null
    // -1 = sem previa: o binding do modelo manda.
    property real previewX: -1
    property real previewW: -1
    property real grabDx: 0
    property real rightEdgePx: 0
    property bool gestureStarted: false
    readonly property bool projectedMoving: controller.projectedDragActive
        && controller.projectedDragIds.indexOf(clipData.clipId) >= 0
    readonly property bool mapped: !!clipData.compositionViewId
    property bool selected: clipItem.clipData.clipId !== undefined
        && clipItem.controller.selectedClipIds.indexOf(clipItem.clipData.clipId) >= 0
    property bool primary: clipItem.clipData.clipId !== undefined
        && clipItem.controller.selectedClipId === clipItem.clipData.clipId

    objectName: "clip_" + ((clipData && clipData.clipId) || "") + (mapped ? "_" + clipData.compositionViewId : "")
    property var peaks: []
    Component.onCompleted: {
        // Waveform do cache: so trilhas de audio; leitura de JSON, sem FFmpeg.
        if (!clipItem.mapped && clipItem.clipData && (clipItem.clipData.track === "voice"
                || clipItem.clipData.track === "music"
                || clipItem.clipData.track === "sfx")) {
            clipItem.peaks = clipItem.controller.peaksForClip(clipItem.clipData.clipId);
            wave.requestPaint();
        }
    }
    readonly property var groupPositions: controller.dragPositions || ({})
    readonly property real groupPreviewX: !mapped && groupPositions[clipData.clipId] !== undefined
        ? Number(groupPositions[clipData.clipId]) * pxPerSecond : -1
    x: clipItem.groupPreviewX >= 0 ? clipItem.groupPreviewX : clipItem.previewX >= 0 ? clipItem.previewX
                              : (clipData.timelineStart || 0) * pxPerSecond
    y: 5
    width: clipItem.previewW >= 0 ? clipItem.previewW
                                  : Math.max(10, (clipData.outputDuration || 0) * pxPerSecond)
    height: laneHeight - 10
    radius: Theme.radiusXs
    color: Theme.clipBg(clipData.track)
    border.color: clipItem.selected ? Theme.accent : Theme.clipLine(clipData.track)
    border.width: clipItem.primary ? 2 : (clipItem.selected ? 2 : 1)
    clip: true
    opacity: projectedMoving ? 0.35 : 1

    function resetPreview() {
        clipItem.previewX = -1;
        clipItem.previewW = -1;
        clipItem.gestureStarted = false;
    }

    Canvas {
        id: wave
        anchors.fill: parent
        visible: clipItem.peaks.length > 0
        onPaint: {
            var ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);
            ctx.fillStyle = Theme.clipText(clipItem.clipData.track);
            ctx.globalAlpha = 0.34;
            var n = clipItem.peaks.length;
            var bw = width / Math.max(1, n);
            for (var i = 0; i < n; i++) {
                var h = Math.max(1, clipItem.peaks[i] * (height - 10));
                ctx.fillRect(i * bw, (height - h) / 2, Math.max(1, bw - 1), h);
            }
            ctx.globalAlpha = 1.0;
        }
    }

    Column {
        anchors.fill: parent
        anchors.margins: 6
        spacing: 2
        Label {
            width: parent.width
            text: (clipItem.mapped ? "↳ " : "") + (clipItem.clipData.label || (clipItem.clipData.clipId || "").slice(0, 6))
            elide: Text.ElideRight
            color: Theme.clipText(clipItem.clipData.track)
            font.pixelSize: Theme.fontXs
            font.bold: true
        }
        Label {
            width: parent.width
            visible: clipItem.height > 34
            text: fmtDur(clipItem.clipData.outputDuration)
            elide: Text.ElideRight
            color: Theme.clipText(clipItem.clipData.track)
            opacity: 0.76
            font.pixelSize: 10
        }
        // LINKED/UNLINKED explicito (secao 22): o estado do par A/V e dado,
        // nao adivinhado pela interface.
        Label {
            width: parent.width
            visible: clipItem.height > 44 && clipItem.clipData.assetId !== ""
            objectName: "avRelationLabel_" + clipItem.clipData.clipId
            text: clipItem.clipData.avLinkId ? "VÍDEO/ÁUDIO VINCULADOS"
                  : clipItem.clipData.mediaComponent === "audio" ? "ÁUDIO SEPARADO"
                  : clipItem.clipData.audioLinked ? "A/V LINKED" : "A/V UNLINKED"
            elide: Text.ElideRight
            color: Theme.clipText(clipItem.clipData.track)
            opacity: 0.55
            font.pixelSize: 9
        }
    }

    // ---- corpo: selecionar e mover ----------------------------------
    MouseArea {
        id: corpo
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        // Arrastar o clipe edita; o Flickable pai não deve tomar o gesto
        // para rolar a timeline depois do primeiro movimento.
        preventStealing: true
        cursorShape: Qt.OpenHandCursor
        onPressed: (m) => {
            if (m.button === Qt.RightButton) {
                clipItem.gestureStarted = false;
                if (!clipItem.selected)
                    clipItem.controller.selectClip(clipItem.clipData.clipId);
                else if (!clipItem.primary)
                    clipItem.controller.makePrimary(clipItem.clipData.clipId);
                if (clipItem.timelineRoot)
                    clipItem.timelineRoot.openClipContextMenu(clipItem, m.x, m.y, clipItem.clipData);
                return;
            }
            if (m.modifiers & Qt.ControlModifier)
                clipItem.controller.toggleClipSelection(clipItem.clipData.clipId);
            else if (!clipItem.selected)
                clipItem.controller.selectClip(clipItem.clipData.clipId);
            else if (!clipItem.primary)
                clipItem.controller.makePrimary(clipItem.clipData.clipId);
            clipItem.grabDx = m.x;
            // Travado nao inicia gesto: o clique so seleciona. Sem esta
            // guarda o arrasto andaria na previa e o core recusaria no commit
            // (CLIP_LOCKED) — o clipe pularia e voltaria.
            clipItem.gestureStarted = false;
            if (clipItem.selected && !(clipItem.clipData && clipItem.clipData.locked))
                clipItem.gestureStarted = clipItem.mapped
                    ? clipItem.controller.compositionDragBegin(clipItem.clipData.clipId, clipItem.clipData.compositionViewId,
                        clipItem.clipData.compositionViewToken, "move", Math.max(clipItem.clipData.timelineStart,
                            Math.min(clipItem.clipData.timelineEnd, (clipItem.x + m.x) / clipItem.pxPerSecond)))
                    : clipItem.controller.dragBegin(clipItem.clipData.clipId);
        }
        onDoubleClicked: (m) => {
            if (m.button === Qt.LeftButton && clipItem.mapped)
                clipItem.controller.revealCompositionView(clipItem.clipData.clipId,
                    clipItem.clipData.compositionViewId, clipItem.clipData.compositionViewToken);
        }
        onPositionChanged: (m) => {
            if (!pressed || (m.buttons & Qt.LeftButton) === 0 || !clipItem.gestureStarted)
                return;
            // `clipItem.x + m.x` e a posicao do mouse na pista: o item anda
            // junto com o mouse, entao a soma continua sendo o ponteiro.
            var lanePx = clipItem.x + m.x;
            var candidato = (lanePx - clipItem.grabDx) / clipItem.pxPerSecond;
            var resolvido = clipItem.controller.dragTo(candidato, "move");
            if (!clipItem.controller.projectedDragActive)
                clipItem.previewX = Math.max(0, resolvido * clipItem.pxPerSecond);
        }
        onReleased: (m) => {
            if (m.button !== Qt.LeftButton)
                return;
            var editor = clipItem.controller;
            clipItem.resetPreview();
            editor.dragCommit();
        }
        onCanceled: {
            var editor = clipItem.controller;
            clipItem.resetPreview();
            editor.dragCancel();
        }
    }

    // ---- alcas de aparar (secao 9) ----------------------------------
    // Aparar nao depende do ima: com ele ligado a borda encaixa, com ele
    // desligado a borda segue o mouse normalmente.
    Rectangle {
        id: alcaEsq
        objectName: "trim_left_" + ((clipData && clipData.clipId) || "") + (mapped ? "_" + clipData.compositionViewId : "")
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 7
        color: alcaEsqArea.pressed ? Theme.accent : "transparent"
        z: 5
        MouseArea {
            id: alcaEsqArea
            anchors.fill: parent
            preventStealing: true
            cursorShape: Qt.SizeHorCursor
            onPressed: (m) => {
                clipItem.controller.selectClip(clipItem.clipData.clipId);
                clipItem.grabDx = m.x;
                clipItem.rightEdgePx = clipItem.x + clipItem.width;
                // Alca nao apara clipe travado (mesma guarda do corpo).
                clipItem.gestureStarted = false;
                if (!(clipItem.clipData && clipItem.clipData.locked))
                    clipItem.gestureStarted = clipItem.mapped
                        ? clipItem.controller.compositionDragBegin(clipItem.clipData.clipId, clipItem.clipData.compositionViewId,
                            clipItem.clipData.compositionViewToken, "start", clipItem.clipData.timelineStart)
                        : clipItem.controller.dragBegin(clipItem.clipData.clipId, "start");
            }
            onPositionChanged: (m) => {
                if (!pressed || !clipItem.gestureStarted)
                    return;
                var lanePx = clipItem.x + m.x - clipItem.grabDx;
                var candidato = lanePx / clipItem.pxPerSecond;
                var resolvido = clipItem.controller.dragTo(candidato, "start");
                var novoX = Math.max(0, resolvido * clipItem.pxPerSecond);
                clipItem.previewX = novoX;
                clipItem.previewW = Math.max(10, clipItem.rightEdgePx - novoX);
            }
            onReleased: {
                var editor = clipItem.controller;
                clipItem.resetPreview();
                editor.dragCommit();
            }
            onCanceled: {
                var editor = clipItem.controller;
                clipItem.resetPreview();
                editor.dragCancel();
            }
        }
    }

    Rectangle {
        id: alcaDir
        objectName: "trim_right_" + ((clipData && clipData.clipId) || "") + (mapped ? "_" + clipData.compositionViewId : "")
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 7
        color: alcaDirArea.pressed ? Theme.accent : "transparent"
        z: 5
        MouseArea {
            id: alcaDirArea
            anchors.fill: parent
            preventStealing: true
            cursorShape: Qt.SizeHorCursor
            onPressed: (m) => {
                clipItem.controller.selectClip(clipItem.clipData.clipId);
                clipItem.grabDx = alcaDir.width - m.x;
                // Alca nao apara clipe travado (mesma guarda do corpo).
                clipItem.gestureStarted = false;
                if (!(clipItem.clipData && clipItem.clipData.locked))
                    clipItem.gestureStarted = clipItem.mapped
                        ? clipItem.controller.compositionDragBegin(clipItem.clipData.clipId, clipItem.clipData.compositionViewId,
                            clipItem.clipData.compositionViewToken, "end", clipItem.clipData.timelineEnd)
                        : clipItem.controller.dragBegin(clipItem.clipData.clipId, "end");
            }
            onPositionChanged: (m) => {
                if (!pressed || !clipItem.gestureStarted)
                    return;
                // A alca esta colada na borda direita: a posicao dela dentro
                // do clipe e `width - larguraDaAlca`.
                var lanePx = clipItem.x + clipItem.width - alcaDir.width + m.x + clipItem.grabDx;
                var candidato = lanePx / clipItem.pxPerSecond;
                var resolvido = clipItem.controller.dragTo(candidato, "end");
                clipItem.previewW = Math.max(
                    10, resolvido * clipItem.pxPerSecond - clipItem.x);
            }
            onReleased: {
                var editor = clipItem.controller;
                clipItem.resetPreview();
                editor.dragCommit();
            }
            onCanceled: {
                var editor = clipItem.controller;
                clipItem.resetPreview();
                editor.dragCancel();
            }
        }
    }

    // Selo do cadeado: clipe travado mostra "Travado" no canto. Sem
    // emoji nem cor literal — so tokens do Theme (regra do projeto).
    Rectangle {
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: 4
        visible: !!(clipItem.clipData && clipItem.clipData.locked)
        width: selo.width + 12
        height: selo.height + 6
        radius: Theme.radiusXs
        color: Theme.surface3
        border.color: Theme.yellow
        border.width: 1
        Label {
            id: selo
            anchors.centerIn: parent
            text: "Travado"
            color: Theme.yellow
            font.pixelSize: Theme.fontXs
            font.bold: true
        }
    }

    function fmtDur(s) {
        s = Math.max(0, s || 0);
        var m = Math.floor(s / 60);
        var sec = (s % 60).toFixed(1);
        return m + ":" + (sec < 10 ? "0" + sec : sec);
    }
}
