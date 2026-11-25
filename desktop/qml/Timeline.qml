import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

// Timeline — a VIEW. Desenha pixels; nenhuma regra de edicao mora aqui.
//
// O que o QML faz: converter posicao de mouse em tempo (dividindo pelo zoom),
// mostrar a previa do gesto e desenhar o feedback (linha do ima, retangulo de
// selecao, playhead). O que ele NAO faz: decidir se uma operacao acontece,
// guardar posicao de clipe ou aplicar ima por conta propria.
//
// Recebe drops do Media Bin via `idDoDrag` (TimelineTrack.qml).
Item {
    id: tl

    FileDialog {
        id: markersSaveDialog
        objectName: "markersSaveCsvDialog"
        title: "Exportar marcadores e notas de revisão"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Relatório CSV (*.csv)"]
        defaultSuffix: "csv"
        property string sourceProjectId: ""
        onAccepted: if (tl.controller.projectId === sourceProjectId)
            tl.controller.exportMarkersCsv(selectedFile.toString(), true)
    }
    required property var controller
    property var commandHost: null
    property string contextClipId: ""
    property string contextTrackId: ""
    property real contextTime: 0
    readonly property var contextClip: tl.controller && tl.controller.revision >= 0 && tl.contextClipId !== ""
        ? tl.controller.clipInfo(tl.contextClipId) : ({})
    readonly property var contextTrack: {
        var tracks = tl.controller ? (tl.controller.displayTracks || []) : [];
        for (var i = 0; i < tracks.length; ++i)
            if (tracks[i].trackId === tl.contextTrackId)
                return tracks[i];
        return null;
    }
    readonly property bool modalOpen: markersSaveDialog.visible
        || clipContextMenu.visible || trackContextMenu.visible || emptyAreaContextMenu.visible

    function catalogRow(action) {
        var rows = (tl.commandHost && tl.commandHost.commands) ? (tl.commandHost.commands.actions || []) : [];
        for (var i = 0; i < rows.length; ++i)
            if (rows[i].action === action)
                return rows[i];
        return null;
    }
    function catalogLabel(action) {
        var row = catalogRow(action);
        return row ? String(row.label || action) : action;
    }
    function catalogShortcut(action) {
        var row = catalogRow(action);
        return row ? String(row.shortcut || "") : "";
    }
    function catalogReason(action) {
        return (tl.commandHost && tl.commandHost.commandReason)
            ? String(tl.commandHost.commandReason(action) || "") : "Comando indisponível.";
    }
    function toolbarReason(action, fallbackReason) {
        return tl.commandHost ? tl.catalogReason(action) : (fallbackReason || "");
    }
    function runCatalog(action) {
        if (tl.commandHost && tl.commandHost.executeCommand)
            return tl.commandHost.executeCommand(action);
        return false;
    }
    function _popupInTimeline(menu, sourceItem, x, y) {
        var pt = sourceItem ? sourceItem.mapToItem(tl, x, y) : Qt.point(x, y);
        var px = Math.max(0, Math.min(pt.x, Math.max(0, tl.width - 200)));
        var py = Math.max(0, Math.min(pt.y, Math.max(0, tl.height - 40)));
        menu.popup(tl, px, py);
    }
    function openClipContextMenu(sourceItem, x, y, clipData) {
        tl.contextClipId = String((clipData && clipData.clipId) || "");
        tl.contextTrackId = String((clipData && clipData.trackId) || "");
        if (!tl.contextClipId) return;
        _popupInTimeline(clipContextMenu, sourceItem, x, y);
    }
    function openTrackContextMenu(sourceItem, x, y, trackData) {
        tl.contextTrackId = String((trackData && trackData.trackId) || "");
        if (!tl.contextTrackId) return;
        _popupInTimeline(trackContextMenu, sourceItem, x, y);
    }
    function openEmptyAreaContextMenu(sourceItem, x, y, trackData, atSeconds) {
        tl.contextTrackId = String((trackData && trackData.trackId) || "");
        tl.contextTime = Math.max(0, Number(atSeconds || 0));
        if (!tl.contextTrackId) return;
        _popupInTimeline(emptyAreaContextMenu, sourceItem, x, y);
    }

    component CatalogMenuItem: MenuItem {
        id: catalogMenuItem
        required property string actionId
        property string objectPrefix: ""
        property var targetMenu: null
        readonly property string reason: tl.catalogReason(actionId)
        readonly property string shortcutText: tl.catalogShortcut(actionId)
        objectName: objectPrefix + actionId
        text: tl.catalogLabel(actionId) + (shortcutText ? "    " + shortcutText : "")
        enabled: reason === ""
        Accessible.name: tl.catalogLabel(actionId)
        Accessible.description: reason || shortcutText
        ToolTip.text: reason
        ToolTip.visible: catalogMenuItem.hovered && reason !== ""
        onTriggered: {
            if (targetMenu) targetMenu.close();
            tl.runCatalog(actionId);
        }
    }

    Menu {
        id: clipContextMenu
        objectName: "clipContextMenu"
        popupType: Popup.Item
        property var previousFocus: null
        onAboutToShow: previousFocus = tl.commandHost ? tl.commandHost.activeFocusItem : null
        onClosed: Qt.callLater(function() {
            if (clipContextMenu.previousFocus && (!tl.commandHost || !tl.commandHost.dialogoAberto))
                clipContextMenu.previousFocus.forceActiveFocus();
        })
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.split_selected"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.copy"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.duplicate"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.delete"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.ripple_delete"; targetMenu: clipContextMenu }
        MenuSeparator {}
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.group"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.ungroup"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.join"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.nest"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.flatten"; targetMenu: clipContextMenu }
        MenuSeparator {}
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.trim_monitor"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.slip"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.roll"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.slide"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.extend"; targetMenu: clipContextMenu }
        CatalogMenuItem { objectPrefix: "clipContext_"; actionId: "timeline.rate_stretch"; targetMenu: clipContextMenu }
        MenuSeparator {}
        MenuItem {
            id: clipContextToggleLock
            objectName: "clipContext_toggleLock"
            readonly property bool clipValid: !!(tl.contextClip && tl.contextClip.clipId)
            readonly property string reason: clipValid ? "" : "Selecione um clipe na timeline."
            text: "Travar clipe"
            checkable: true
            checked: !!(tl.contextClip && tl.contextClip.locked)
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: clipContextToggleLock.hovered && reason !== ""
            onTriggered: {
                var cid = tl.contextClipId;
                clipContextMenu.close();
                if (cid) tl.controller.toggleClipLock(cid);
            }
        }
        MenuItem {
            id: clipContextUnlinkAV
            objectName: "clipContext_unlinkAV"
            readonly property string reason: (tl.controller && tl.controller.revision >= 0 && tl.contextClipId !== "")
                ? tl.controller.unlinkAVUnavailableReason(tl.contextClipId) : "Selecione um clipe na timeline."
            text: "Desvincular áudio e vídeo"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: clipContextUnlinkAV.hovered && reason !== ""
            onTriggered: {
                var cid = tl.contextClipId;
                clipContextMenu.close();
                if (cid) tl.controller.unlinkSourceAV(cid);
            }
        }
    }

    Menu {
        id: trackContextMenu
        objectName: "trackContextMenu"
        popupType: Popup.Item
        property var previousFocus: null
        onAboutToShow: previousFocus = tl.commandHost ? tl.commandHost.activeFocusItem : null
        onClosed: Qt.callLater(function() {
            if (trackContextMenu.previousFocus && (!tl.commandHost || !tl.commandHost.dialogoAberto))
                trackContextMenu.previousFocus.forceActiveFocus();
        })
        MenuItem {
            id: trackContextToggleLock
            objectName: "trackContext_toggleLock"
            readonly property var track: tl.contextTrack
            readonly property string reason: !track ? "Faixa não encontrada."
                : (track.inheritedLocked ? "A composição pai está travada." : "")
            text: "Travar faixa"
            checkable: true
            checked: !!(track && track.locked)
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: trackContextToggleLock.hovered && reason !== ""
            onTriggered: {
                var tid = tl.contextTrackId;
                trackContextMenu.close();
                if (tid) tl.controller.toggleTrackLocked(tid);
            }
        }
        MenuItem {
            id: trackContextToggleSyncLock
            objectName: "trackContext_toggleSyncLock"
            readonly property var track: tl.contextTrack
            readonly property string reason: !track ? "Faixa não encontrada."
                : (track.inheritedLocked ? "A composição pai está travada." : "")
            text: "Sync Lock"
            checkable: true
            checked: !!(track && track.syncLock)
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: trackContextToggleSyncLock.hovered && reason !== ""
            onTriggered: {
                var tid = tl.contextTrackId;
                trackContextMenu.close();
                if (tid) tl.controller.toggleTrackSyncLock(tid);
            }
        }
        MenuItem {
            id: trackContextToggleMuted
            objectName: "trackContext_toggleMuted"
            readonly property var track: tl.contextTrack
            readonly property string reason: !track ? "Faixa não encontrada."
                : (track.inheritedLocked ? "A composição pai está travada." : "")
            text: "Silenciar faixa"
            checkable: true
            checked: !!(track && track.muted)
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: trackContextToggleMuted.hovered && reason !== ""
            onTriggered: {
                var tid = tl.contextTrackId;
                trackContextMenu.close();
                if (tid) tl.controller.toggleTrackMuted(tid);
            }
        }
        MenuItem {
            id: trackContextToggleSolo
            objectName: "trackContext_toggleSolo"
            readonly property var track: tl.contextTrack
            readonly property string reason: !track ? "Faixa não encontrada."
                : (track.inheritedLocked ? "A composição pai está travada." : "")
            text: "Solo da faixa"
            checkable: true
            checked: !!(track && track.solo)
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: trackContextToggleSolo.hovered && reason !== ""
            onTriggered: {
                var tid = tl.contextTrackId;
                trackContextMenu.close();
                if (tid) tl.controller.toggleTrackSolo(tid);
            }
        }
        MenuSeparator {}
        MenuItem {
            id: trackContextSelectClips
            objectName: "trackContext_selectClips"
            readonly property var track: tl.contextTrack
            readonly property string reason: !track ? "Faixa não encontrada."
                : (((track.clips || []).length === 0) ? "A faixa não tem clipes." : "")
            text: "Selecionar clipes da faixa"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: trackContextSelectClips.hovered && reason !== ""
            onTriggered: {
                var tid = tl.contextTrackId;
                trackContextMenu.close();
                if (tid) tl.controller.selectTrackClips(tid);
            }
        }
        MenuItem {
            id: trackContextCloseGap
            objectName: "trackContext_closeGap"
            readonly property string reason: (tl.controller && tl.controller.revision >= 0 && tl.contextTrackId !== "")
                ? tl.controller.gapUnavailableReason(tl.contextTrackId, tl.controller.playhead) : "Faixa não encontrada."
            text: "Fechar vazio no playhead desta faixa"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: trackContextCloseGap.hovered && reason !== ""
            onTriggered: {
                var tid = tl.contextTrackId;
                trackContextMenu.close();
                if (tid) tl.controller.rippleDeleteGapAt(tid, tl.controller.playhead);
            }
        }
    }

    Menu {
        id: emptyAreaContextMenu
        objectName: "emptyAreaContextMenu"
        popupType: Popup.Item
        property var previousFocus: null
        onAboutToShow: previousFocus = tl.commandHost ? tl.commandHost.activeFocusItem : null
        onClosed: Qt.callLater(function() {
            if (emptyAreaContextMenu.previousFocus && (!tl.commandHost || !tl.commandHost.dialogoAberto))
                emptyAreaContextMenu.previousFocus.forceActiveFocus();
        })
        MenuItem {
            id: emptyContextCloseGapHere
            objectName: "emptyContext_closeGapHere"
            readonly property string reason: (tl.controller && tl.controller.revision >= 0 && tl.contextTrackId !== "")
                ? tl.controller.gapUnavailableReason(tl.contextTrackId, tl.contextTime) : "Faixa não encontrada."
            text: "Fechar este vazio"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: emptyContextCloseGapHere.hovered && reason !== ""
            onTriggered: {
                var tid = tl.contextTrackId;
                var at = tl.contextTime;
                emptyAreaContextMenu.close();
                if (tid) tl.controller.rippleDeleteGapAt(tid, at);
            }
        }
        MenuItem {
            id: emptyContextPasteHere
            objectName: "emptyContext_pasteHere"
            readonly property string reason: tl.catalogReason("timeline.paste")
            text: "Colar aqui (" + tl.fmtTime(tl.contextTime) + ")"
            enabled: reason === ""
            Accessible.name: text
            Accessible.description: reason
            ToolTip.text: reason
            ToolTip.visible: emptyContextPasteHere.hovered && reason !== ""
            onTriggered: {
                var at = tl.contextTime;
                emptyAreaContextMenu.close();
                tl.controller.pasteAt(at);
            }
        }
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "timeline.paste"; targetMenu: emptyAreaContextMenu }
        MenuSeparator {}
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "timeline.add_text"; targetMenu: emptyAreaContextMenu }
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "timeline.marker"; targetMenu: emptyAreaContextMenu }
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "timeline.region_in"; targetMenu: emptyAreaContextMenu }
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "timeline.region_out"; targetMenu: emptyAreaContextMenu }
        MenuSeparator {}
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "timeline.clear_selection"; targetMenu: emptyAreaContextMenu }
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "edit.undo"; targetMenu: emptyAreaContextMenu }
        CatalogMenuItem { objectPrefix: "emptyContext_"; actionId: "edit.redo"; targetMenu: emptyAreaContextMenu }
    }
    function requestMarkerExport() {
        if (!tl.controller.projectId || tl.controller.markers.length === 0) return false;
        markersSaveDialog.sourceProjectId = tl.controller.projectId;
        markersSaveDialog.open();
        return true;
    }
    function adjustZoom(factor) {
        tl.pxPerSecond = Math.max(15, Math.min(240, tl.pxPerSecond * factor));
    }
    readonly property var selectedInfo: {
        // Reading revision makes edits and history refresh the selected values.
        return tl.controller.revision >= 0
            ? tl.controller.clipInfo(tl.controller.selectedClipId) : ({});
    }
    // PlayerController da previa. Opcional para o QML nao morrer num arnes
    // que monte a timeline sem player — mas quando existe, e ele que toca.
    property var player: null

    property real pxPerSecond: 60
    property real laneHeight: 58
    property real rulerHeight: 26
    property real labelWidth: 92
    property bool showDebug: false
    property bool panning: false
    function cancelPan() { tl.panning = false; }
    function cancelHandNavigation() {
        if (!tl.panning && !tl.controller.handTool) return false;
        tl.cancelPan(); tl.controller.setHandTool(false); return true;
    }
    function toggleHandTool() {
        if (!tl.controller.projectId) return false;
        tl.controller.setHandTool(!tl.controller.handTool); return true;
    }
    // O modelo de IDs muda apenas com a estrutura. Atualizar valores da
    // faixa não destrói foco, sliders ou um gesto em andamento.
    property var trackIds: []
    function refreshTrackIds() {
        var tracks = tl.controller ? tl.controller.displayTracks : [];
        var ids = tracks.map(function(track) { return track.trackId; });
        if (JSON.stringify(ids) !== JSON.stringify(tl.trackIds))
            tl.trackIds = ids;
    }
    onControllerChanged: refreshTrackIds()
    Connections {
        target: tl.controller
        function onTimelineChanged() { tl.refreshTrackIds(); }
        function onHandToolChanged() {
            tl.cancelPan();
            tl.marqueeActive = false; tl.marqueeX1 = tl.marqueeX2 = -1;
        }
        function onProjectChanged() {
            tl.cancelPan();
            if (timelineScroll.contentItem) { timelineScroll.contentItem.contentX = 0; timelineScroll.contentItem.contentY = 0; }
        }
    }
    property real contentW: Math.max(tl.width, (tl.controller.duration + 15) * tl.pxPerSecond + labelWidth + 40)

    // ---- previa: o QML nao decide o que toca ---------------------------
    // `toggleSequence` pergunta ao PlayerController, que consulta o
    // `Sequence` (nucleo puro). Aqui so mora o botao.
    function tocar() {
        if (tl.player)
            tl.player.toggleSequence();
    }
    function irPara(segundos) {
        tl.controller.setPlayhead(segundos);
        if (tl.player)
            tl.player.seekSequence(tl.controller.playhead);
    }
    // Regua/playhead: o ima resolve o tempo e a previa mostra o quadro.
    function moverPlayhead(segundos) {
        tl.controller.setPlayheadSnapped(segundos);
        if (tl.player)
            tl.player.seekSequence(tl.controller.playhead);
    }

    // Retangulo de selecao, em coordenadas do conteudo (com o recuo do rotulo).
    property real marqueeX1: -1
    property real marqueeY1: -1
    property real marqueeX2: -1
    property real marqueeY2: -1
    property bool marqueeActive: false

    // O zoom e uma propriedade do TimeMapper (controlador): o QML so informa
    // o valor do slider. A tolerancia do ima e em PIXELS e e convertida la.
    onPxPerSecondChanged: tl.controller.setPxPerSecond(tl.pxPerSecond)
    Component.onCompleted: {
        tl.controller.setPxPerSecond(tl.pxPerSecond);
        tl.refreshTrackIds();
    }

    // ---- retangulo de selecao (secao 13) ------------------------------
    function beginMarquee(laneIndex, laneX, laneY) {
        tl.marqueeX1 = tl.labelWidth + laneX;
        tl.marqueeY1 = tl.rulerHeight + laneIndex * tl.laneHeight + laneY;
        tl.marqueeX2 = tl.marqueeX1;
        tl.marqueeY2 = tl.marqueeY1;
        tl.marqueeActive = true;
    }
    function updateMarquee(laneIndex, laneX, laneY) {
        if (!tl.marqueeActive)
            return;
        tl.marqueeX2 = tl.labelWidth + laneX;
        tl.marqueeY2 = tl.rulerHeight + laneIndex * tl.laneHeight + laneY;
    }
    function endMarquee() {
        if (!tl.marqueeActive)
            return;
        tl.marqueeActive = false;
        tl.controller.selectInRect(
            tl.marqueeX1, tl.marqueeY1 - tl.rulerHeight, tl.marqueeX2, tl.marqueeY2 - tl.rulerHeight,
            tl.labelWidth, tl.laneHeight, false);
        tl.marqueeX1 = tl.marqueeX2 = -1;
    }

    PvsPanel {
        anchors.fill: parent
        padding: 12
        spacing: 8
        title: "Timeline"
        subtitle: fmtTime(tl.controller.playhead) + " / " + fmtTime(tl.controller.duration)
                  + "  ·  " + tl.controller.displayTracks.length + " trilha(s)"
                  + "  ·  " + Math.round(tl.controller.fps) + " fps"
                  + "  ·  " + (tl.controller.snapEnabled ? "ímã ON" : "ímã OFF")
                  + (tl.player && tl.player.sequencePlaying ? "  ·  ▶ tocando" : "")

        // ---- transporte da previa (tempo real) -----------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            PvsButton {
                id: btTocar
                readonly property string unavailableReason: tl.toolbarReason("playback.play",
                    tl.controller.duration > 0 ? "" : "Adicione um clipe à timeline.")
                small: true
                variant: "primary"
                text: tl.player && tl.player.sequencePlaying ? "⏸ Pausar" : "▶ Reproduzir"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("playback.play") : tl.tocar()
                Accessible.description: unavailableReason || "Toca a timeline do playhead para a frente (Espaço)"
                ToolTip.visible: btTocar.hovered
                ToolTip.text: unavailableReason || "Toca a timeline do playhead para a frente (Espaço)"
            }
            PvsButton {
                id: btInicio
                readonly property string unavailableReason: tl.toolbarReason("playback.start",
                    tl.controller.duration > 0 ? "" : "Adicione um clipe à timeline.")
                small: true
                text: "⏮"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("playback.start") : tl.irPara(0)
                Accessible.name: "Ir ao início"
                Accessible.description: unavailableReason || "Volta ao começo (Home)"
                ToolTip.visible: btInicio.hovered
                ToolTip.text: unavailableReason || "Volta ao começo (Home)"
            }
            Label {
                text: fmtTime(tl.controller.playhead)
                color: Theme.text
                font.pixelSize: Theme.fontSm
                font.family: "Consolas"
            }
            Label {
                Layout.fillWidth: true
                text: tl.player && tl.player.sequencePlaying
                      ? "Prévia da timeline em tempo real"
                      : "Playhead: clique na régua para posicionar"
                color: Theme.muted
                font.pixelSize: Theme.fontSm
                elide: Text.ElideRight
            }
        }

        // ---- barra de ferramentas ------------------------------------
        Flow {
            Layout.fillWidth: true
            spacing: 6

            PvsButton {
                id: handButton
                objectName: "timelineHandButton"
                readonly property string unavailableReason: tl.toolbarReason("timeline.hand",
                    tl.controller.projectId ? "" : "Abra um projeto para usar este comando.")
                small: true
                text: tl.controller.handTool ? "✋ Mão ativa" : "✋ Mão"
                checkable: true
                checked: tl.controller.handTool
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.hand") : tl.toggleHandTool()
                ToolTip.visible: handButton.hovered
                ToolTip.text: unavailableReason || "H: alternar Mão; botão central: arrastar temporariamente. Esc sai sem limpar a seleção."
                Accessible.name: "Ferramenta Mão"
                Accessible.description: unavailableReason || "H: alternar Mão; botão central: arrastar temporariamente."
            }

            PvsButton {
                id: btDividir
                objectName: "toolbarSplitSelected"
                readonly property string unavailableReason: tl.toolbarReason("timeline.split_selected",
                    tl.controller.selectionCount > 0 ? "" : "Selecione um clipe na timeline.")
                small: true
                text: "✂ Dividir"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.split_selected") : tl.controller.splitSelectedAtPlayhead()
                Accessible.description: unavailableReason || "Divide o clipe selecionado no playhead (S)"
                ToolTip.visible: btDividir.hovered
                ToolTip.text: unavailableReason || "Divide o clipe selecionado no playhead (S)"
            }
            PvsButton {
                id: btDividirTudo
                objectName: "toolbarSplitAll"
                readonly property string unavailableReason: tl.toolbarReason("timeline.split",
                    tl.controller.duration > 0 ? "" : "Adicione um clipe à timeline.")
                small: true
                text: "✂✂ Dividir tudo"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.split") : tl.controller.splitAllAtPlayhead()
                Accessible.description: unavailableReason || "Divide todos os clipes sob o playhead (Ctrl+K)"
                ToolTip.visible: btDividirTudo.hovered
                ToolTip.text: unavailableReason || "Divide todos os clipes sob o playhead (Ctrl+K)"
            }
            PvsButton {
                id: btExcluir
                objectName: "toolbarDelete"
                readonly property string unavailableReason: tl.toolbarReason("timeline.delete",
                    tl.controller.selectionCount > 0 ? "" : "Selecione um clipe na timeline.")
                small: true
                text: "🗑 Excluir"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.delete") : tl.controller.deleteSelected()
                Accessible.description: unavailableReason || "Remove só o clipe; o resto fica onde está (DEL)"
                ToolTip.visible: btExcluir.hovered
                ToolTip.text: unavailableReason || "Remove só o clipe; o resto fica onde está (DEL)"
            }
            PvsButton {
                id: btRipple
                objectName: "rippleDeleteSelection"
                readonly property string unavailableReason: tl.toolbarReason("timeline.ripple_delete",
                    (tl.controller.selectionCount > 0 || !!tl.controller.selectedCompositionId) ? "" : "Selecione um clipe na timeline.")
                small: true
                text: "⇤ Ripple delete"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.ripple_delete") : tl.controller.rippleDeleteSelected()
                Accessible.description: unavailableReason || "Remove e fecha o buraco (Shift+DEL)"
                ToolTip.visible: btRipple.hovered
                ToolTip.text: unavailableReason || "Remove e fecha o buraco (Shift+DEL)"
            }
            PvsButton {
                id: btRippleTrim
                objectName: "rippleTrimMode"
                small: true
                text: "Ripple trim"
                checkable: true
                checked: tl.controller.rippleTrimEnabled
                Keys.onShortcutOverride: (event) => {
                    if (event.key === Qt.Key_Space || event.key === Qt.Key_Return
                            || event.key === Qt.Key_Enter)
                        event.accepted = true;
                }
                onClicked: tl.commandHost ? tl.runCatalog("timeline.toggle_ripple_trim")
                    : (tl.controller.rippleTrimEnabled = !tl.controller.rippleTrimEnabled)
                Accessible.description: "Ao aparar uma borda, deslocar o restante da faixa e as faixas com Sync Lock"
                ToolTip.visible: btRippleTrim.hovered
                ToolTip.text: "Ao aparar uma borda, deslocar o restante da faixa e as faixas com Sync Lock"
            }
            PvsButton {
                id: btFecharVazio
                objectName: "toolbarCloseGap"
                readonly property string unavailableReason: tl.toolbarReason("timeline.close_gap",
                    tl.controller.duration > 0 ? "" : "Adicione um clipe à timeline.")
                small: true
                text: "⤳ Fechar vazio"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.close_gap") : tl.controller.rippleDeleteGapUnderPlayhead()
                Accessible.description: unavailableReason || "Fecha o vazio sob o playhead"
                ToolTip.visible: btFecharVazio.hovered
                ToolTip.text: unavailableReason || "Fecha o vazio sob o playhead"
            }
            PvsButton {
                id: btJuntar
                objectName: "toolbarJoin"
                readonly property string unavailableReason: tl.toolbarReason("timeline.join",
                    tl.controller.selectionCount > 1 ? "" : "Selecione pelo menos dois trechos contíguos.")
                small: true
                text: "🔗 Juntar"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.join") : tl.controller.joinSelected()
                Accessible.description: unavailableReason || "Junta trechos do mesmo arquivo e contínuos"
                ToolTip.visible: btJuntar.hovered
                ToolTip.text: unavailableReason || "Junta trechos do mesmo arquivo e contínuos"
            }
            PvsButton {
                id: btAninhar
                objectName: "nestSelected"
                readonly property string unavailableReason: tl.toolbarReason("timeline.nest",
                    tl.controller.selectionCount > 0 ? "" : "Selecione um clipe na timeline.")
                small: true
                text: "Aninhar"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.nest") : tl.controller.nestSelected()
                Accessible.description: unavailableReason || "Agrupa a seleção em uma sequência aninhada"
                ToolTip.visible: btAninhar.hovered
                ToolTip.text: unavailableReason || "Agrupa a seleção em uma sequência aninhada"
            }
            PvsButton {
                id: btAchatar
                objectName: "flattenSelected"
                readonly property string unavailableReason: tl.toolbarReason("timeline.flatten",
                    (tl.controller.selectionCount === 1
                     && !!tl.controller.clipInfo(tl.controller.selectedClipId).sequenceId)
                    ? "" : "Selecione uma sequência aninhada para achatar.")
                small: true
                text: "Achatar"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.flatten") : tl.controller.flattenSelected()
                Accessible.description: unavailableReason || "Traz os clipes da sequência aninhada para a faixa atual"
                ToolTip.visible: btAchatar.hovered
                ToolTip.text: unavailableReason || "Traz os clipes da sequência aninhada para a faixa atual"
            }
            PvsButton {
                id: btDuplicar
                objectName: "toolbarDuplicate"
                readonly property string unavailableReason: tl.toolbarReason("timeline.duplicate",
                    tl.controller.selectionCount > 0 ? "" : "Selecione um clipe na timeline.")
                small: true
                variant: "ghost"
                text: "⧉ Duplicar"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.duplicate") : tl.controller.duplicateSelected()
                Accessible.description: unavailableReason || "Duplica o clipe selecionado"
                ToolTip.visible: btDuplicar.hovered
                ToolTip.text: unavailableReason || "Duplica o clipe selecionado"
            }
            PvsButton {
                id: btDesfazer
                objectName: "toolbarUndo"
                readonly property string unavailableReason: tl.toolbarReason("edit.undo",
                    tl.controller.historyIndex > 0 ? "" : "Nenhuma edição para desfazer.")
                small: true
                variant: "ghost"
                text: "↩ Desfazer"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("edit.undo") : tl.controller.undoLast()
                Accessible.description: unavailableReason || "Desfaz a última edição (Ctrl+Z)"
                ToolTip.visible: btDesfazer.hovered
                ToolTip.text: unavailableReason || "Desfaz a última edição (Ctrl+Z)"
            }
            PvsButton {
                id: btRefazer
                objectName: "toolbarRedo"
                readonly property string unavailableReason: tl.toolbarReason("edit.redo",
                    tl.controller.historyIndex < tl.controller.historyItems.length ? "" : "Nenhuma edição para refazer.")
                small: true
                variant: "ghost"
                text: "↪ Refazer"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("edit.redo") : tl.controller.redoLast()
                Accessible.description: unavailableReason || "Refaz a edição desfeita (Ctrl+Shift+Z)"
                ToolTip.visible: btRefazer.hovered
                ToolTip.text: unavailableReason || "Refaz a edição desfeita (Ctrl+Shift+Z)"
            }
            PvsButton {
                id: btTexto
                objectName: "toolbarAddText"
                readonly property string unavailableReason: tl.toolbarReason("timeline.add_text",
                    tl.controller.projectId ? "" : "Abra um projeto para usar este comando.")
                small: true
                text: "+ Texto"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.add_text")
                    : tl.controller.addTextClip("Novo cartão", tl.controller.playhead, 3.0)
                Accessible.description: unavailableReason || "Insere um cartão de texto no playhead"
                ToolTip.visible: btTexto.hovered
                ToolTip.text: unavailableReason || "Insere um cartão de texto no playhead"
            }
            PvsButton {
                id: btMarcador
                objectName: "toolbarAddMarker"
                readonly property string unavailableReason: tl.toolbarReason("timeline.marker",
                    tl.controller.projectId ? "" : "Abra um projeto para usar este comando.")
                small: true
                variant: "ghost"
                text: "⚑ Marcador"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.marker") : tl.controller.addMarkerAtPlayhead()
                Accessible.description: unavailableReason || "Marca o tempo do playhead (M)"
                ToolTip.visible: btMarcador.hovered
                ToolTip.text: unavailableReason || "Marca o tempo do playhead (M)"
            }
            PvsButton {
                id: btExportarMarcadores
                objectName: "exportMarkersCsvButton"
                readonly property string unavailableReason: tl.toolbarReason("timeline.export_marker_csv",
                    (tl.controller.projectId !== "" && tl.controller.markers.length > 0)
                    ? "" : "Adicione um marcador para exportar.")
                small: true
                variant: "ghost"
                text: "CSV Marcadores"
                enabled: unavailableReason === ""
                onClicked: tl.commandHost ? tl.runCatalog("timeline.export_marker_csv") : tl.requestMarkerExport()
                Accessible.description: unavailableReason || "Salva tempos, descrições e estados de revisão em uma planilha"
                ToolTip.visible: btExportarMarcadores.hovered
                ToolTip.text: unavailableReason || "Salva tempos, descrições e estados de revisão em uma planilha"
            }
            PvsButton {
                id: botaoIma
                small: true
                text: "🧲 Ímã"
                checkable: true
                checked: tl.controller.snapEnabled
                onClicked: tl.controller.setSnapEnabled(checked)
                // Qualificado: dentro de um `ToolTip` o `hovered` solto nao
                // resolve (ReferenceError medido no motor).
                ToolTip.visible: botaoIma.hovered
                ToolTip.text: "Encaixa em bordas de clipe, playhead, marcadores e região"
            }
            PvsButton {
                id: btDebug
                small: true
                variant: "ghost"
                text: "🐞 Debug"
                checkable: true
                checked: tl.showDebug
                onClicked: tl.showDebug = checked
                ToolTip.visible: btDebug.hovered
                ToolTip.text: "Painel TIMELINE DEBUG"
            }
        }

        // Controles que so fazem sentido com clipe selecionado.
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: tl.controller.selectionCount > 0

            Label {
                text: tl.controller.selectionCount > 1
                      ? (tl.controller.selectionCount + " selecionados")
                      : "Volume"
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
            PvsSlider {
                objectName: "timelineSelectionVolume"
                from: 0; to: 2; stepSize: 0.05
                value: tl.selectedInfo.volume === undefined ? 1 : tl.selectedInfo.volume
                Layout.preferredWidth: 90
                onMoved: tl.controller.setClipVolume(tl.controller.selectedClipId, value)
            }
            Label {
                text: "Velocidade"
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
            SpinBox {
                objectName: "timelineSelectionSpeed"
                from: 10; to: 1600; stepSize: 25
                value: Math.round((tl.selectedInfo.speed === undefined ? 1 : tl.selectedInfo.speed) * 100)
                editable: true
                Layout.preferredWidth: 90
                textFromValue: function (v) { return (v / 100).toFixed(2) + "x"; }
                valueFromText: function (t) { return Math.round(parseFloat(t) * 100); }
                onValueModified: tl.controller.setClipSpeed(tl.controller.selectedClipId, value / 100)
            }
            PvsButton {
                id: btLink
                objectName: "timelineAudioLink"
                small: true
                variant: "ghost"
                text: tl.controller.clipInfo(tl.controller.selectedClipId).hasAVRelation
                      ? "Desvincular A/V" : tl.controller.clipInfo(tl.controller.selectedClipId).audioLinked
                      ? "🔗 A/V" : "⛓ A/V solto"
                onClicked: {
                    if (tl.controller.clipInfo(tl.controller.selectedClipId).hasAVRelation)
                        tl.controller.unlinkSourceAV(tl.controller.selectedClipId);
                    else tl.controller.toggleAudioLinked(tl.controller.selectedClipId);
                }
                ToolTip.visible: btLink.hovered
                ToolTip.text: tl.controller.clipInfo(tl.controller.selectedClipId).hasAVRelation
                    ? "Permite editar vídeo e áudio separadamente; preserva os dois clipes."
                    : "LINKED: o áudio acompanha o vídeo. UNLINKED: só a imagem."
            }
            Item { Layout.fillWidth: true }
            Label {
                text: "Zoom"
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
            PvsSlider {
                from: 15; to: 240; value: tl.pxPerSecond
                Layout.preferredWidth: 120
                onMoved: tl.pxPerSecond = value
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: (tl.controller.compositionOwners || []).length > 0
            Label { text: "Composições"; color: Theme.muted }
            ComboBox {
                id: ownerChoice
                objectName: "compositionOwnerSelector"
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                model: tl.controller.compositionOwners || []
                textRole: "name"
                currentIndex: {
                    var id = tl.controller.selectedCompositionId;
                    for (var i=0;i<model.length;i++) if (model[i].groupId === id) return i;
                    return -1;
                }
                displayText: currentIndex < 0 ? "Selecionar composição…" : model[currentIndex].name
                onActivated: function(index) { tl.controller.selectComposition(model[index].groupId); }
                Accessible.name: "Selecionar composição inteira"
            }
            Label {
                color: Theme.muted
                text: tl.controller.selectedCompositionId
                    ? ((tl.controller.selectedComposition.memberCount || 0) + " membro(s) · "
                       + fmtTime(tl.controller.selectedComposition.outputDuration || 0)) : ""
            }
        }

        // ---- trilhas ---------------------------------------------------
        Item {
            id: navigationViewport
            objectName: "timelineNavigationViewport"
            Layout.fillWidth: true
            Layout.fillHeight: true
        ScrollView {
            id: timelineScroll
            objectName: "timelineScroll"
            anchors.fill: parent
            clip: true
            contentWidth: tl.contentW
            contentHeight: tl.rulerHeight + tl.controller.displayTracks.length * tl.laneHeight
            ScrollBar.horizontal.policy: ScrollBar.AsNeeded

            Item {
                // Content unico: regua + faixas alinhadas + playhead absoluto.
                width: tl.contentW
                height: tl.rulerHeight + tl.controller.displayTracks.length * tl.laneHeight

                Column {
                    anchors.fill: parent
                    // regua (com o mesmo recuo das faixas)
                    Row {
                        width: parent.width
                        height: tl.rulerHeight
                        Item { width: tl.labelWidth; height: tl.rulerHeight }
                        Item {
                            id: rulerArea
                            width: parent.width - tl.labelWidth
                            height: tl.rulerHeight
                            Canvas {
                                anchors.fill: parent
                                onWidthChanged: requestPaint()
                                onPaint: {
                                    var ctx = getContext("2d");
                                    ctx.clearRect(0, 0, width, height);
                                    ctx.strokeStyle = Theme.lineSoft;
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
                            // Regiao In/Out (secao 4): faixa na regua.
                            Rectangle {
                                visible: tl.controller.region["in"] !== undefined
                                         && tl.controller.region["out"] !== undefined
                                x: (tl.controller.region["in"] || 0) * tl.pxPerSecond
                                width: Math.max(1,
                                    ((tl.controller.region["out"] || 0)
                                     - (tl.controller.region["in"] || 0)) * tl.pxPerSecond)
                                height: parent.height
                                color: Theme.regionBand
                            }
                            Repeater {
                                model: Math.ceil(rulerArea.width / tickPx())
                                delegate: Item {
                                    x: index * tickPx(); width: tickPx(); height: tl.rulerHeight
                                    Rectangle {
                                        width: 1; height: 7
                                        color: Theme.muted
                                        anchors.bottom: parent.bottom
                                        anchors.bottomMargin: 1
                                    }
                                    Label {
                                        text: fmtTime(index * tickSec())
                                        font.pixelSize: 10
                                        font.family: "Consolas"
                                        color: Theme.muted
                                        x: 4
                                        anchors.top: parent.top
                                        anchors.topMargin: 4
                                    }
                                }
                            }
                            // Marcadores: alvo de encaixe e referencia visual.
                            Repeater {
                                model: tl.controller.markers
                                delegate: Rectangle {
                                    x: (modelData.time || 0) * tl.pxPerSecond
                                    y: 0
                                    width: 2
                                    height: tl.rulerHeight
                                    color: Theme.marker
                                    MouseArea {
                                        anchors.fill: parent
                                        anchors.margins: -4
                                        acceptedButtons: Qt.RightButton
                                        onClicked: tl.controller.removeMarker(modelData.markerId)
                                    }
                                }
                            }
                            MouseArea {
                                id: areaRegua
                                anchors.fill: parent
                                // Clique/arrasto na regua posiciona o playhead
                                // E mostra o quadro: a previa segue o dedo.
                                onPressed: (m) => tl.moverPlayhead(m.x / tl.pxPerSecond)
                                onPositionChanged: (m) => {
                                    if (pressed)
                                        tl.moverPlayhead(m.x / tl.pxPerSecond);
                                }
                            }
                        }
                    }
                    // faixas (Item inline: o contexto modelData/index do
                    // Repeater so existe aqui; o componente recebe por prop)
                    Repeater {
                        model: tl.trackIds
                        delegate: Item {
                            // modelData/index NAO existem em bindings da raiz do
                            // delegate (Qt 6.11: ReferenceError). Atribuicao no
                            // onCompleted roda com o contexto instalado: funciona.
                            property var lane: ({})
                            property int laneIndex: -1
                            // O `Column` posiciona os filhos pela altura DELES.
                            // Sem estas duas linhas o wrapper mede 0x0 e todas as
                            // pistas caem em y=0, uma em cima da outra.
                            width: tl.contentW
                            height: tl.laneHeight
                            Component.onCompleted: {
                                laneIndex = index;
                                lane = Qt.binding(function() {
                                    return tl.controller.displayTracks[laneIndex] || ({});
                                });
                                objectName = "lane_" + ((lane && lane.trackId) || "none");
                            }
                            TimelineTrack {
                                track: lane
                                trackIndex: laneIndex
                                contentW: tl.contentW
                                pxPerSecond: tl.pxPerSecond
                                laneHeight: tl.laneHeight
                                labelWidth: tl.labelWidth
                                controller: tl.controller
                                selectedClipId: tl.controller.selectedClipId
                                timelineRoot: tl
                            }
                        }
                    } // Repeater de faixas
                } // Column regua + faixas

                // Linha do IMA (secao 6): aparece no ponto de encaixe e some
                // assim que o mouse sai da tolerancia -- sem linha fantasma.
                Rectangle {
                    objectName: "snapLine"
                    visible: tl.controller.snapIndicatorVisible
                    x: tl.labelWidth + tl.controller.snapIndicatorTime * tl.pxPerSecond
                    y: 0
                    width: 1
                    height: parent.height
                    color: Theme.snap
                    z: 9
                }

                // Retangulo de selecao (secao 13).
                Rectangle {
                    objectName: "marquee"
                    visible: tl.marqueeActive
                    x: Math.min(tl.marqueeX1, tl.marqueeX2)
                    y: Math.min(tl.marqueeY1, tl.marqueeY2)
                    width: Math.abs(tl.marqueeX2 - tl.marqueeX1)
                    height: Math.abs(tl.marqueeY2 - tl.marqueeY1)
                    color: Theme.marqueeFill
                    border.color: Theme.marqueeLine
                    border.width: 1
                    z: 11
                }

                // linha do playhead (absoluta sobre regua + faixas)
                Rectangle {
                    objectName: "playhead"
                    x: tl.labelWidth + tl.controller.playhead * tl.pxPerSecond
                    y: 0
                    width: 2
                    height: parent.height
                    color: Theme.accent
                    z: 10
                    // Cabeca do playhead: da o que agarrar sem disputar
                    // espaco com os clipes.
                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 11
                        height: 11
                        radius: 2
                        color: Theme.accent
                        MouseArea {
                            anchors.fill: parent
                            anchors.margins: -3
                            cursorShape: Qt.SizeHorCursor
                            onPressed: tl.controller.dragCancel()
                            onPositionChanged: (m) => {
                                if (!pressed)
                                    return;
                                var laneX = tl.controller.playhead * tl.pxPerSecond + m.x;
                                tl.moverPlayhead(laneX / tl.pxPerSecond);
                            }
                        }
                    }
                }
            }
        }

            MouseArea {
                id: panSurface
                objectName: "timelinePanSurface"
                anchors.left: parent.left
                anchors.top: parent.top
                width: Math.max(0, timelineScroll.width - timelineScroll.effectiveScrollBarWidth)
                height: Math.max(0, timelineScroll.height - timelineScroll.effectiveScrollBarHeight)
                z: 100
                enabled: !!tl.controller.projectId
                acceptedButtons: tl.controller.handTool ? Qt.LeftButton | Qt.MiddleButton : Qt.MiddleButton
                hoverEnabled: tl.controller.handTool
                preventStealing: true
                cursorShape: tl.panning ? Qt.ClosedHandCursor : tl.controller.handTool && mouseX + timelineScroll.contentItem.contentX >= tl.labelWidth ? Qt.OpenHandCursor : undefined
                property real pressX: 0
                property real pressY: 0
                property real startX: 0
                property real startY: 0
                property int panButton: Qt.NoButton
                onPressed: function(mouse) {
                    var flick = timelineScroll.contentItem;
                    if (!flick || (mouse.button === Qt.LeftButton && mouse.x + flick.contentX < tl.labelWidth)) { mouse.accepted = false; return; }
                    if (tl.panning) return;
                    tl.controller.dragCancel();
                    tl.marqueeActive = false; tl.marqueeX1 = tl.marqueeX2 = -1;
                    forceActiveFocus();
                    pressX = mouse.x; pressY = mouse.y;
                    startX = flick.contentX; startY = flick.contentY; panButton = mouse.button;
                    tl.panning = true;
                }
                onPositionChanged: function(mouse) {
                    if (!tl.panning) return;
                    var flick = timelineScroll.contentItem;
                    flick.contentX = Math.max(0, Math.min(Math.max(0, flick.contentWidth - flick.width), startX + pressX - mouse.x));
                    flick.contentY = Math.max(0, Math.min(Math.max(0, flick.contentHeight - flick.height), startY + pressY - mouse.y));
                }
                onReleased: function(mouse) { if (mouse.button === panButton) { tl.cancelPan(); panButton = Qt.NoButton; } }
                onCanceled: { tl.cancelPan(); panButton = Qt.NoButton; }
                onWheel: function(wheel) { wheel.accepted = false; }
            }
        } // navigation viewport

        // ---- TIMELINE DEBUG (secao 24) --------------------------------
        Rectangle {
            objectName: "debugPanel"
            Layout.fillWidth: true
            visible: tl.showDebug
            implicitHeight: visible ? debugGrid.implicitHeight + 16 : 0
            color: Theme.surface2
            radius: Theme.radiusSm
            border.color: Theme.lineSoft
            border.width: 1

            GridLayout {
                id: debugGrid
                anchors.fill: parent
                anchors.margins: 8
                columns: 4
                columnSpacing: 14
                rowSpacing: 2
                Repeater {
                    model: [
                        ["mouseTime", num(tl.controller.debug.mouseTime)],
                        ["candidateTime", num(tl.controller.debug.candidateTime)],
                        ["resolvedTime", num(tl.controller.debug.resolvedTime)],
                        ["snapEnabled", tl.controller.debug.snapEnabled ? "true" : "false"],
                        ["snapTarget", tl.controller.debug.snapTarget || "-"],
                        ["selectedClip", short(tl.controller.debug.selectedClip)],
                        ["clipStart", num(tl.controller.debug.clipStart)],
                        ["clipEnd", num(tl.controller.debug.clipEnd)],
                        ["sourceIn", num(tl.controller.debug.sourceIn)],
                        ["sourceOut", num(tl.controller.debug.sourceOut)],
                        ["playheadTime", fmtTime(tl.controller.debug.playheadTime)],
                        ["playheadFrame", tl.controller.debug.playheadFrame],
                        ["zoom", tl.controller.debug.zoom],
                        ["trackId", tl.controller.debug.trackId || "-"],
                        ["edge", tl.controller.debug.edge || "-"],
                        ["revision", tl.controller.debug.revision],
                        // Previa: qual clipe o player carregou e se o instante
                        // e vazio. "tela preta" deixa de ser misterio.
                        ["previa", tl.player ? tl.player.mode : "-"],
                        ["previaClipe", tl.player ? short(tl.player.sequenceDebug.activeClipId) : "-"],
                        ["previaVazio", tl.player ? (tl.player.sequenceDebug.gap ? "true" : "false") : "-"]
                    ]
                    delegate: RowLayout {
                        spacing: 4
                        Label {
                            text: modelData[0] + ":"
                            color: Theme.muted
                            font.pixelSize: 10
                            font.family: "Consolas"
                        }
                        Label {
                            text: "" + modelData[1]
                            color: Theme.text
                            font.pixelSize: 10
                            font.family: "Consolas"
                        }
                    }
                }
            }
        }
    }

    function num(v) {
        return (v === undefined || v === null) ? "-" : (Math.round(v * 1000) / 1000);
    }
    function short(v) {
        return v ? String(v).slice(0, 6) : "-";
    }
    function tickSec() {
        if (tl.pxPerSecond > 120) return 1;
        if (tl.pxPerSecond > 40) return 5;
        return 15;
    }
    function tickPx() { return tickSec() * tl.pxPerSecond; }

    function fmtTime(s) {
        s = Math.max(0, s || 0);
        var m = Math.floor(s / 60);
        var sec = (s % 60).toFixed(1);
        return m + ":" + (sec < 10 ? "0" + sec : sec);
    }
}
