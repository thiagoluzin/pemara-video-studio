import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Faixa da timeline (FASE 6): rotulo + pista com drops do Bin e clipes.
// Regras de posicionamento no nucleo; aqui so pixels.
//
// A pista copia o `.editor-track` do web: fundo quase preto com uma grade
// vertical a cada 40 px (no CSS e um `repeating-linear-gradient`; aqui um
// Canvas, que desenha as linhas de uma vez em vez de criar um item por
// linha — a pista pode passar de 20 mil px de largura com o zoom aberto).
Row {
    id: trackRow
    objectName: "timelineTrack_" + String(track.trackId || "")
    // `track` e PLANA (nao required): required avalia na criacao, antes
    // do Repeater instalar modelData/index no contexto (FASE 6: provado
    // em teste — ReferenceError caso contrario).
    property var track: ({})
    required property int trackIndex
    required property real contentW
    required property real pxPerSecond
    required property real laneHeight
    required property real labelWidth
    required property var controller
    required property string selectedClipId
    // Referencia para a raiz da Timeline: o retangulo de selecao e desenhado
    // la (ele atravessa pistas), entao a pista so avisa onde o mouse esta.
    property var timelineRoot: null
    property var clipIds: []
    function refreshClipIds() {
        var clips = (trackRow.track && trackRow.track.clips) || [];
        var ids = clips.map(function(clip) { return clip.clipId + (clip.compositionViewId ? ":" + clip.compositionViewId : ""); });
        if (JSON.stringify(ids) !== JSON.stringify(trackRow.clipIds))
            trackRow.clipIds = ids;
    }
    onTrackChanged: refreshClipIds()
    Component.onCompleted: refreshClipIds()

    width: contentW
    height: laneHeight

    // De onde sai o id do arquivo que esta sendo arrastado. Tres fontes, em
    // ordem de confiabilidade:
    //   1. `drag.source` — o proprio cartao da Biblioteca. E referencia de
    //      objeto, entao NAO depende de serializacao nenhuma: e o caminho que
    //      continua funcionando mesmo se o mapa MIME chegar vazio;
    //   2. o formato proprio `application/x-pvs-asset`;
    //   3. `text/plain` no formato `asset:<id>` — o mesmo do frontend web
    //      (`editor-nle.js`), mantido como ultima reserva.
    // Devolve "" quando o arrasto nao traz arquivo da Biblioteca (arquivo do
    // SO, texto, etc.), e ai a pista simplesmente ignora.
    function idDoDrag(drag) {
        if (!drag)
            return "";
        var fonte = drag.source;
        if (fonte && fonte.assetId)
            return String(fonte.assetId);
        if (drag.hasUrls)
            return "";
        var direto = drag.getDataAsString("application/x-pvs-asset");
        if (direto)
            return String(direto);
        var texto = drag.text || "";
        if (texto.indexOf("asset:") === 0)
            return texto.slice(6);
        return "";
    }

    property var dropPlan: ({})
    property string dragAssetId: ""
    property real dragSeconds: 0
    function updateDrop(drag) {
        dragAssetId = idDoDrag(drag);
        dragSeconds = Math.max(0, drag.x / pxPerSecond);
        dropPlan = dragAssetId === "" ? ({})
            : controller.previewAssetDrop(track.trackId, dragAssetId, dragSeconds);
    }
    function clearDrop() { dragAssetId = ""; dropPlan = ({}); }
    function dropAsset(drop) {
        var assetId = idDoDrag(drop);
        if (assetId === "") { clearDrop(); return false; }
        if (dragAssetId !== assetId) updateDrop(drop);
        var plan = dropPlan;
        clearDrop();
        return controller.commitAssetDrop(plan);
    }
    Connections {
        target: trackRow.controller
        function onTimelineChanged() {
            if (trackRow.dragAssetId !== "")
                trackRow.dropPlan = trackRow.controller.previewAssetDrop(
                    trackRow.track.trackId, trackRow.dragAssetId, trackRow.dragSeconds);
        }
    }

    // ---- rotulo da trilha + mesa de audio (itens 58/59) --------------
    // O cabecalho da faixa e a mesa: mudo, solo, ganho e pan moram aqui,
    // do lado do nome, porque e onde o usuario ja olha quando mexe na faixa.
    // 92 px de largura (a geometria da timeline depende dela) -> tres linhas
    // curtas em vez de uma linha longa.
    property real volumeFaixa: (trackRow.track && typeof trackRow.track.volume === "number")
        ? trackRow.track.volume : 1.0
    property real panFaixa: (trackRow.track && typeof trackRow.track.pan === "number")
        ? trackRow.track.pan : 0.0
    property bool mudoFaixa: !!(trackRow.track && trackRow.track.muted)
    property bool soloFaixa: !!(trackRow.track && trackRow.track.solo)

    Rectangle {
        id: trackHeaderRect
        objectName: "trackHeader_" + String(trackRow.track.trackId || "")
        width: trackRow.labelWidth
        height: trackRow.laneHeight
        color: Theme.trackLabelBg
        TapHandler {
            objectName: "trackHeaderContextHandler_" + String(trackRow.track.trackId || "")
            acceptedButtons: Qt.RightButton
            gesturePolicy: TapHandler.WithinBounds
            onTapped: (eventPoint) => {
                if (trackRow.timelineRoot)
                    trackRow.timelineRoot.openTrackContextMenu(
                        trackHeaderRect, eventPoint.position.x, eventPoint.position.y, trackRow.track);
            }
        }
        Column {
            anchors.fill: parent
            anchors.leftMargin: 6
            anchors.rightMargin: 6
            anchors.topMargin: 3
            anchors.bottomMargin: 3
            spacing: 2

            Row {
                width: parent.width
                height: 16
                spacing: 4
                Label {
                    width: parent.width - 22
                    height: 14
                    text: (trackRow.track.compositionPath ? "↳ " : "") + (trackRow.track.name || "").toUpperCase()
                    font.pixelSize: Theme.fontXs
                    font.bold: true
                    font.letterSpacing: 0.5
                    color: Theme.trackLabel
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    ToolTip.visible: trackNameHover.hovered
                    ToolTip.text: trackRow.track.name || ""
                    HoverHandler { id: trackNameHover }
                }
                Button {
                    id: syncLockButton
                    objectName: "trackSyncLock_" + trackRow.track.trackId
                    width: 18; height: 16
                    padding: 0
                    text: "↔"
                    checkable: true
                    checked: !!trackRow.track.syncLock
                    Accessible.name: "Sync Lock " + trackRow.track.name
                    Keys.onShortcutOverride: (event) => {
                        if (event.key === Qt.Key_Space || event.key === Qt.Key_Return
                                || event.key === Qt.Key_Enter)
                            event.accepted = true;
                    }
                    ToolTip.visible: hovered
                    ToolTip.text: "Sync Lock " + (checked ? "ativado" : "desativado")
                        + ": acompanhar inserções e ripple de outras faixas"
                    onClicked: trackRow.controller.toggleTrackSyncLock(trackRow.track.trackId)
                    background: Rectangle {
                        radius: 3
                        color: syncLockButton.checked ? Theme.accent : Theme.surface2
                        border.color: syncLockButton.activeFocus ? Theme.text : Theme.lineSoft
                    }
                    contentItem: Label {
                        text: syncLockButton.text
                        font.pixelSize: 12
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        color: syncLockButton.checked ? "#ffffff" : Theme.muted
                    }
                }
            }

            // M | S + fader de ganho (0..2; acima de 1 o nucleo amplifica).
            Row {
                width: parent.width
                height: 18
                spacing: 4
                Rectangle {
                    id: trackMuteBtn
                    objectName: "trackMute_" + trackRow.track.trackId
                    width: 15; height: 15
                    radius: 3
                    activeFocusOnTab: true
                    color: trackRow.mudoFaixa ? Theme.red : Theme.surface2
                    border.width: trackMuteBtn.activeFocus || trackRow.mudoFaixa ? 2 : 1
                    border.color: trackMuteBtn.activeFocus ? Theme.focusRing
                        : (trackRow.mudoFaixa ? Theme.red : Theme.lineSoft)
                    Accessible.role: Accessible.CheckBox
                    Accessible.checked: trackRow.mudoFaixa
                    Accessible.name: "Silenciar " + (trackRow.track.name || trackRow.track.trackId)
                        + (trackRow.mudoFaixa ? " (ativo)" : " (desativado)")
                    ToolTip.visible: trackMuteHover.hovered
                    ToolTip.text: Accessible.name
                    Keys.onSpacePressed: (event) => {
                        event.accepted = true;
                        trackRow.controller.toggleTrackMuted(trackRow.track.trackId);
                    }
                    Keys.onReturnPressed: (event) => {
                        event.accepted = true;
                        trackRow.controller.toggleTrackMuted(trackRow.track.trackId);
                    }
                    Label {
                        anchors.centerIn: parent
                        text: "M"
                        font.pixelSize: 9
                        font.bold: true
                        font.underline: trackRow.mudoFaixa
                        color: trackRow.mudoFaixa ? "#ffffffff" : Theme.muted
                    }
                    HoverHandler { id: trackMuteHover }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: trackRow.controller.toggleTrackMuted(
                            trackRow.track.trackId)
                    }
                }
                Rectangle {
                    id: trackSoloBtn
                    objectName: "trackSolo_" + trackRow.track.trackId
                    width: 15; height: 15
                    radius: 3
                    activeFocusOnTab: true
                    color: trackRow.soloFaixa ? Theme.yellow : Theme.surface2
                    border.width: trackSoloBtn.activeFocus || trackRow.soloFaixa ? 2 : 1
                    border.color: trackSoloBtn.activeFocus ? Theme.focusRing
                        : (trackRow.soloFaixa ? Theme.yellow : Theme.lineSoft)
                    Accessible.role: Accessible.CheckBox
                    Accessible.checked: trackRow.soloFaixa
                    Accessible.name: "Solo " + (trackRow.track.name || trackRow.track.trackId)
                        + (trackRow.soloFaixa ? " (ativo)" : " (desativado)")
                    ToolTip.visible: trackSoloHover.hovered
                    ToolTip.text: Accessible.name
                    Keys.onSpacePressed: (event) => {
                        event.accepted = true;
                        trackRow.controller.toggleTrackSolo(trackRow.track.trackId);
                    }
                    Keys.onReturnPressed: (event) => {
                        event.accepted = true;
                        trackRow.controller.toggleTrackSolo(trackRow.track.trackId);
                    }
                    Label {
                        anchors.centerIn: parent
                        text: "S"
                        font.pixelSize: 9
                        font.bold: true
                        font.underline: trackRow.soloFaixa
                        color: trackRow.soloFaixa ? "#ff151007" : Theme.muted
                    }
                    HoverHandler { id: trackSoloHover }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: trackRow.controller.toggleTrackSolo(
                            trackRow.track.trackId)
                    }
                }
                EditGestureSlider {
                    id: fader
                    gestureController: trackRow.controller
                    gestureKey: "track-volume:" + trackRow.track.trackId
                    objectName: "trackFader_" + trackRow.track.trackId
                    width: parent.width - 38
                    height: 18
                    anchors.verticalCenter: parent.verticalCenter
                    from: 0.0; to: 2.0; stepSize: 0.01
                    value: trackRow.volumeFaixa
                    // Arrasto continuo: o nucleo funde os passos num so
                    // item do desfazer (chave por faixa).
                    onMoved: trackRow.controller.setTrackVolume(
                        trackRow.track.trackId, value)
                    background: Rectangle {
                        x: fader.leftPadding
                        y: fader.topPadding + fader.availableHeight / 2 - 2
                        width: fader.availableWidth
                        height: 4
                        radius: 2
                        color: Theme.surface3
                    }
                    handle: Rectangle {
                        x: fader.leftPadding + fader.visualPosition
                            * (fader.availableWidth - width)
                        y: fader.topPadding + fader.availableHeight / 2 - height / 2
                        width: 8; height: 12
                        radius: 2
                        color: fader.pressed ? Theme.accentPressed : Theme.accent
                    }
                }
            }

            // Pan: -1 esquerda, 0 centro, +1 direita.
            Row {
                width: parent.width
                height: 16
                spacing: 3
                Label {
                    width: 9
                    height: 16
                    text: "L"
                    font.pixelSize: 8
                    color: Theme.muted
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignHCenter
                }
                EditGestureSlider {
                    id: panSlider
                    gestureController: trackRow.controller
                    gestureKey: "track-pan:" + trackRow.track.trackId
                    objectName: "trackPan_" + trackRow.track.trackId
                    width: parent.width - 30
                    height: 16
                    anchors.verticalCenter: parent.verticalCenter
                    from: -1.0; to: 1.0; stepSize: 0.01
                    value: trackRow.panFaixa
                    onMoved: trackRow.controller.setTrackPan(
                        trackRow.track.trackId, value)
                    background: Rectangle {
                        x: panSlider.leftPadding
                        y: panSlider.topPadding + panSlider.availableHeight / 2 - 2
                        width: panSlider.availableWidth
                        height: 4
                        radius: 2
                        color: Theme.surface3
                        // Marca do centro: sem ela o usuario nao ve onde e 0.
                        Rectangle {
                            anchors.centerIn: parent
                            width: 1; height: 8
                            color: Theme.line
                        }
                    }
                    handle: Rectangle {
                        x: panSlider.leftPadding + panSlider.visualPosition
                            * (panSlider.availableWidth - width)
                        y: panSlider.topPadding + panSlider.availableHeight / 2 - height / 2
                        width: 7; height: 11
                        radius: 2
                        color: panSlider.pressed ? Theme.accentPressed : Theme.accent2
                    }
                }
                Label {
                    width: 9
                    height: 16
                    text: "R"
                    font.pixelSize: 8
                    color: Theme.muted
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
        // `.editor-track-row { border-bottom: 1px solid var(--line-soft) }`
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.lineSoft
        }
    }

    // ---- pista -------------------------------------------------------
    Item {
        id: lane
        objectName: "trackLane_" + String(trackRow.track.trackId || "")
        width: parent.width - labelWidth
        height: laneHeight

        Canvas {
            id: grade
            anchors.fill: parent
            // Repinta no zoom: a largura muda e a grade tem de acompanhar.
            onWidthChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);
                ctx.fillStyle = Theme.laneBg;
                ctx.fillRect(0, 0, width, height);
                ctx.strokeStyle = Theme.laneLine;
                ctx.lineWidth = 1;
                for (var x = 40; x < width; x += 40) {
                    ctx.beginPath();
                    ctx.moveTo(x + 0.5, 0);
                    ctx.lineTo(x + 0.5, height);
                    ctx.stroke();
                }
                ctx.beginPath();
                ctx.moveTo(0, height - 0.5);
                ctx.lineTo(width, height - 0.5);
                ctx.stroke();
            }
        }

        // Clique/arrasto na AREA VAZIA da pista move o playhead (secao 11).
        // Fica antes do Repeater de clipes de proposito: o clipe tem
        // prioridade no seu proprio retangulo.
        MouseArea {
            id: areaPista
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onPressed: (m) => {
                if (m.button === Qt.RightButton) {
                    if (trackRow.timelineRoot) {
                        var clickedTime = Math.max(0, m.x / trackRow.pxPerSecond);
                        trackRow.timelineRoot.openEmptyAreaContextMenu(
                            lane, m.x, m.y, trackRow.track, clickedTime);
                    }
                    return;
                }
                if (m.modifiers & Qt.ShiftModifier) {
                    // SHIFT + arrasto = retangulo de selecao (secao 13).
                    if (trackRow.timelineRoot)
                        trackRow.timelineRoot.beginMarquee(
                            trackRow.trackIndex, m.x, m.y);
                    return;
                }
                trackRow.controller.clearSelection();
                trackRow.controller.setPlayheadSnapped(m.x / trackRow.pxPerSecond);
            }
            onPositionChanged: (m) => {
                if (!pressed || (m.buttons & Qt.LeftButton) === 0)
                    return;
                if (m.modifiers & Qt.ShiftModifier) {
                    if (trackRow.timelineRoot)
                        trackRow.timelineRoot.updateMarquee(
                            trackRow.trackIndex, m.x, m.y);
                    return;
                }
                trackRow.controller.setPlayheadSnapped(m.x / trackRow.pxPerSecond);
            }
            onReleased: (m) => {
                if (m.button === Qt.RightButton)
                    return;
                if (trackRow.timelineRoot)
                    trackRow.timelineRoot.endMarquee();
            }
        }
        Rectangle {
            objectName: "trackLockedBadge_" + String(trackRow.track.trackId || "")
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: 4
            z: 15
            visible: !!(trackRow.track && (trackRow.track.locked || trackRow.track.inheritedLocked))
            width: trackLockedLabel.width + 12
            height: trackLockedLabel.height + 6
            radius: Theme.radiusXs
            color: Theme.surface3
            border.color: Theme.yellow
            border.width: 1
            Label {
                id: trackLockedLabel
                anchors.centerIn: parent
                text: "Travada"
                color: Theme.yellow
                font.pixelSize: Theme.fontXs
                font.bold: true
            }
        }

        DropArea {
            id: dropPista
            anchors.fill: parent
            // Sem `keys`: filtrar por tipo MIME era ponto unico de falha. Se o
            // mapa MIME do cartao nao chegasse exatamente como o Qt espera, a
            // area recusava o arrasto EM SILENCIO — nenhum aviso, nenhum erro,
            // e o usuario arrastava o arquivo e nao acontecia nada. Agora a
            // area aceita o arrasto e quem decide e o `onDropped`, olhando o
            // cartao de origem (ver `idDoDrag`).
            onEntered: (drag) => {
                trackRow.updateDrop(drag);
            }
            onPositionChanged: (drag) => trackRow.updateDrop(drag)
            onExited: trackRow.clearDrop()
            onDropped: (drop) => trackRow.dropAsset(drop)
        }

        // Realce do alvo. Sem isto o usuario arrasta no escuro: nao havia
        // nenhum sinal de que a pista aceitava o arquivo, e o silencio do
        // drop recusado parecia bug do programa inteiro.
        Rectangle {
            objectName: "assetDropPreview_" + trackRow.track.trackId
            x: Number(trackRow.dropPlan.timelineStart || 0) * trackRow.pxPerSecond
            y: 2
            width: Math.max(3, Number(trackRow.dropPlan.duration || 0) * trackRow.pxPerSecond)
            height: parent.height - 4
            color: Theme.accent
            opacity: 0.18
            visible: trackRow.dragAssetId !== "" && !!trackRow.dropPlan.valid
            z: 20
        }
        Rectangle {
            x: Number(trackRow.dropPlan.timelineStart || 0) * trackRow.pxPerSecond
            y: 2
            width: Math.max(3, Number(trackRow.dropPlan.duration || 0) * trackRow.pxPerSecond)
            height: parent.height - 4
            color: "transparent"
            border.color: Theme.accent
            border.width: 2
            visible: trackRow.dragAssetId !== "" && !!trackRow.dropPlan.valid
            z: 21
            Label {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.margins: 4
                text: Number(trackRow.dropPlan.timelineStart || 0).toFixed(2) + " s · "
                    + Number(trackRow.dropPlan.duration || 0).toFixed(2) + " s"
                    + (trackRow.dropPlan.audioLinked ? " · A/V" : "")
                color: Theme.text
                font.pixelSize: Theme.fontXs
            }
        }
        Label {
            objectName: "assetDropError_" + trackRow.track.trackId
            visible: trackRow.dragAssetId !== "" && !trackRow.dropPlan.valid
            x: Math.max(0, Math.min(trackRow.dragSeconds * trackRow.pxPerSecond, parent.width - width))
            y: 4
            text: String(trackRow.dropPlan.message || "Destino indisponível")
            color: Theme.red
            z: 22
        }

        Repeater {
            id: clipsRep
            model: trackRow.clipIds
            delegate: Item {
                // Mesmo motivo do wrapper de faixas: modelData so existe
                // no onCompleted do delegate inline (FASE 6: provado).
                property var clipDatum: ({})
                property int clipIndex: -1
                z: Number(clipDatum.displayZ || 0)
                Component.onCompleted: {
                    clipIndex = index;
                    clipDatum = Qt.binding(function() {
                        return ((trackRow.track && trackRow.track.clips) || [])[clipIndex] || ({});
                    });
                }
                TimelineClip {
                    clipData: clipDatum
                    controller: trackRow.controller
                    pxPerSecond: trackRow.pxPerSecond
                    laneHeight: trackRow.laneHeight
                    timelineRoot: trackRow.timelineRoot
                }
            }
        }
        Repeater {
            model: trackRow.controller.projectedDragClips.filter(function(c) { return c.trackId === trackRow.track.trackId; })
            delegate: Rectangle {
                required property var modelData
                objectName: "projectedMovePreview_" + modelData.clipId + "_" + (modelData.compositionViewId || "")
                x: modelData.timelineStart * trackRow.pxPerSecond
                y: 5
                width: Math.max(10, modelData.outputDuration * trackRow.pxPerSecond)
                height: trackRow.laneHeight - 10
                z: 30
                color: Theme.clipBg(modelData.track)
                border.color: Theme.accent
                border.width: 2
                radius: Theme.radiusXs
                opacity: 0.8
                Label {
                    anchors.fill: parent
                    anchors.margins: 6
                    text: parent.modelData.label || "Mover seleção"
                    color: Theme.clipText(parent.modelData.track)
                    elide: Text.ElideRight
                    font.pixelSize: Theme.fontXs
                }
            }
        }
    }
}
